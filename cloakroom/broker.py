"""The broker: holds secrets in memory, serves the check-in page, runs commands.

Two listeners:
  * a Unix socket (0600, peer-uid checked) for the CLI / MCP client. No
    operation on it ever returns a secret value.
  * an HTTP server on 127.0.0.1 for the browser page, gated by a one-shot
    login nonce that the broker hands straight to xdg-open.
"""

from __future__ import annotations

import collections
import http.server
import json
import logging
import os
import re
import secrets as pysecrets
import shutil
import signal
import socket
import socketserver
import struct
import subprocess
import threading
import time
import urllib.parse
from dataclasses import dataclass, field

from . import __version__, paths, policy, web
from .hardening import SecretBytes, harden_process
from .redact import MARK, Redactor

log = logging.getLogger("cloakroom")

PLACEHOLDER_RE = re.compile(r"\{\{(file:)?([A-Z_][A-Z0-9_]{0,63})\}\}")
ENV_VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_OUTPUT = 256 * 1024
MAX_SECRET = 60 * 1024  # must fit in one pipe buffer for {{file:...}}
APPROVAL_TIMEOUT = 120
NONCE_TTL = 120
TTL_CHOICES = {"15m": 900, "1h": 3600, "4h": 14400, "8h": 28800, "24h": 86400}


@dataclass
class Entry:
    name: str
    value: SecretBytes
    allow: list[str]
    ticket: int
    created: float
    expires_at: float
    mode: str = "auto"  # "auto" | "ask"
    max_uses: int | None = None
    uses: int = 0
    note: str = ""
    # Restricted programs (shells, interpreters…) the user explicitly overrode,
    # and whether runs through them skip the per-use approval.
    restricted: list[str] = field(default_factory=list)
    restricted_auto: bool = False

    def public(self) -> dict:
        return {
            "name": self.name,
            "ticket": self.ticket,
            "allow": self.allow,
            "created": self.created,
            "expires_at": self.expires_at,
            "mode": self.mode,
            "max_uses": self.max_uses,
            "uses": self.uses,
            "note": self.note,
            "restricted": self.restricted,
            "restricted_auto": self.restricted_auto,
        }


@dataclass
class Approval:
    id: str
    names: list[str]
    command: list[str]
    program: str
    cwd: str
    created: float
    restricted: bool = False
    event: threading.Event = field(default_factory=threading.Event)
    approved: bool | None = None

    def public(self) -> dict:
        return {
            "id": self.id,
            "names": self.names,
            "command": self.command,
            "program": self.program,
            "cwd": self.cwd,
            "created": self.created,
            "deadline": self.created + APPROVAL_TIMEOUT,
            "restricted": self.restricted,
        }


class BrokerError(Exception):
    pass


class Broker:
    def __init__(self, open_browser: bool = True, port: int = 0):
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.vault: dict[str, Entry] = {}
        self.requests: dict[str, dict] = {}
        self.approvals: dict[str, Approval] = {}
        self.audit: collections.deque = collections.deque(maxlen=200)
        self.nonces: dict[str, tuple[float, str]] = {}
        self.sessions: set[str] = set()
        self.started = time.time()
        self.next_ticket = 100 + pysecrets.randbelow(800)
        self.browser_enabled = open_browser
        self.hardening: list[str] = []
        self.stopping = threading.Event()
        self.http = _HTTPServer(("127.0.0.1", port), _WebHandler)
        self.http.broker = self
        self.port = self.http.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.unix: _UnixServer | None = None

    # ------------------------------------------------------------------ life
    def serve(self, sock_path: str) -> None:
        self.hardening = harden_process()
        paths.ensure_private_dir(os.path.dirname(sock_path))
        if os.path.exists(sock_path):
            if _socket_alive(sock_path):
                raise SystemExit("cloakroom: a broker is already running")
            os.unlink(sock_path)
        self.unix = _UnixServer(sock_path, _UnixHandler)
        self.unix.broker = self
        os.chmod(sock_path, 0o600)
        self.sock_path = sock_path
        for target in (self.http.serve_forever, self.unix.serve_forever, self._reaper):
            threading.Thread(target=target, daemon=True).start()
        log.info("broker %s up: pid=%d web=127.0.0.1:%d hardening=%s",
                 __version__, os.getpid(), self.port, self.hardening)
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, lambda *_: self.stopping.set())
        self.stopping.wait()
        self.shutdown()

    def shutdown(self) -> None:
        with self.lock:
            for e in self.vault.values():
                e.value.clear()
            self.vault.clear()
            for a in self.approvals.values():
                a.approved = False
                a.event.set()
            self.changed.notify_all()
        for srv in (self.http, self.unix):
            if srv is not None:
                threading.Thread(target=srv.shutdown, daemon=True).start()
        try:
            os.unlink(self.sock_path)
        except (OSError, AttributeError):
            pass
        log.info("broker stopped; vault wiped")

    def _reaper(self) -> None:
        while not self.stopping.wait(2):
            now = time.time()
            with self.lock:
                for name in [n for n, e in self.vault.items() if e.expires_at <= now]:
                    self._drop(name, "expired")
                for nonce in [n for n, (t, _) in self.nonces.items() if t + NONCE_TTL < now]:
                    del self.nonces[nonce]
                for a in list(self.approvals.values()):
                    if now > a.created + APPROVAL_TIMEOUT and not a.event.is_set():
                        a.approved = False
                        a.event.set()

    # --------------------------------------------------------------- helpers
    def _audit(self, kind: str, **kw) -> None:
        entry = {"t": time.time(), "kind": kind, **kw}
        self.audit.append(entry)
        log.info("%s %s", kind, json.dumps(kw, default=str))

    def _drop(self, name: str, why: str) -> None:
        e = self.vault.pop(name, None)
        if e:
            e.value.clear()
            self._audit("forgot", names=[name], why=why)
            self.changed.notify_all()

    def notify(self, title: str, body: str) -> None:
        if shutil.which("notify-send"):
            subprocess.Popen(
                ["notify-send", "-a", "Cloakroom", "-i", "dialog-password", title, body],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

    def open_browser(self, fragment: str = "") -> bool:
        """Open the page with a fresh one-shot login nonce. The URL is handed
        to xdg-open only; it is never returned over the socket."""
        if not self.browser_enabled:
            return False
        nonce = pysecrets.token_urlsafe(24)
        with self.lock:
            self.nonces[nonce] = (time.time(), fragment)
        opener = shutil.which("xdg-open") or shutil.which("open")
        if not opener:
            return False
        subprocess.Popen([opener, f"{self.origin}/login?n={nonce}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True

    # ------------------------------------------------------- vault mutations
    def store(self, name: str, value: bytes, allow: list[str], ttl: int,
              mode: str = "auto", max_uses: int | None = None, note: str = "",
              allow_restricted: bool = False, restricted_auto: bool = False) -> Entry:
        """Check a secret in. `allow_restricted` is only ever set from the
        browser page: no socket or MCP operation can store a secret, so an
        agent cannot grant itself a shell or interpreter."""
        if not policy.valid_name(name):
            raise BrokerError("name must be UPPERCASE letters, digits and _ (e.g. GH_TOKEN)")
        value = value.strip()  # pasted tokens often carry a trailing newline or space
        if not value:
            raise BrokerError("secret is empty")
        if len(value) > MAX_SECRET:
            raise BrokerError("secret is too large (60 KiB max)")
        if mode not in ("auto", "ask"):
            raise BrokerError("mode must be auto or ask")
        try:
            resolved, restricted = policy.resolve_allowlist(allow, allow_restricted)
        except policy.PolicyError as exc:
            raise BrokerError(str(exc)) from None
        with self.lock:
            if name in self.vault:
                self._drop(name, "replaced")
            self.next_ticket += 1
            e = Entry(name=name, value=SecretBytes(value), allow=resolved,
                      ticket=self.next_ticket, created=time.time(),
                      expires_at=time.time() + ttl, mode=mode,
                      max_uses=max_uses or None, note=note[:200],
                      restricted=restricted, restricted_auto=bool(restricted and restricted_auto))
            self.vault[name] = e
            for rid in [r for r, req in self.requests.items() if req["name"] == name]:
                del self.requests[rid]
            self._audit("checked-in", names=[name], allow=resolved, ttl=ttl, mode=mode,
                        **({"restricted": restricted, "why": "restricted override: "
                            + ", ".join(os.path.basename(r) for r in restricted)} if restricted else {}))
            self.changed.notify_all()
            return e

    def forget(self, name: str | None = None, all_: bool = False) -> int:
        with self.lock:
            names = list(self.vault) if all_ else [name] if name in self.vault else []
            for n in names:
                self._drop(n, "forgotten")
            return len(names)

    def request(self, name: str, purpose: str = "", allow: list[str] | None = None,
                wait: float = 0) -> dict:
        if not policy.valid_name(name):
            raise BrokerError("name must be UPPERCASE letters, digits and _ (e.g. GH_TOKEN)")
        with self.lock:
            if name in self.vault:
                return {"status": "present", "secret": self.vault[name].public()}
            existing = next((r for r in self.requests.values() if r["name"] == name), None)
            if existing is None:
                rid = pysecrets.token_urlsafe(6)
                existing = {"id": rid, "name": name, "purpose": purpose[:300],
                            "allow": [a for a in (allow or []) if a][:10], "created": time.time()}
                self.requests[rid] = existing
                self._audit("requested", names=[name], purpose=purpose[:300])
                self.changed.notify_all()
        opened = self.open_browser(f"request={existing['id']}")
        self.notify(f"Claude is asking for {name}", purpose or "Open Cloakroom to check it in.")
        if wait > 0:
            deadline = time.time() + wait
            with self.lock:
                while name not in self.vault and not self.stopping.is_set():
                    left = deadline - time.time()
                    if left <= 0:
                        break
                    self.changed.wait(min(left, 5))
                if name in self.vault:
                    return {"status": "present", "secret": self.vault[name].public()}
                if not any(r["name"] == name for r in self.requests.values()):
                    return {"status": "dismissed"}
        return {"status": "pending", "browser_opened": opened}

    def decide(self, approval_id: str, approve: bool) -> None:
        with self.lock:
            a = self.approvals.get(approval_id)
            if not a:
                raise BrokerError("no such approval (it may have timed out)")
            a.approved = bool(approve)
            a.event.set()

    def dismiss_request(self, rid: str) -> None:
        with self.lock:
            req = self.requests.pop(rid, None)
            if req:
                self._audit("request-dismissed", names=[req["name"]])
                self.changed.notify_all()

    def state(self) -> dict:
        with self.lock:
            return {
                "version": __version__,
                "now": time.time(),
                "started": self.started,
                "pid": os.getpid(),
                "hardening": self.hardening,
                "secrets": [e.public() for e in sorted(self.vault.values(), key=lambda e: e.ticket)],
                "requests": list(self.requests.values()),
                "approvals": [a.public() for a in self.approvals.values() if not a.event.is_set()],
                "audit": list(self.audit)[::-1][:100],
                "ttl_choices": list(TTL_CHOICES),
            }

    # ------------------------------------------------------------------ run
    def run(self, req: dict) -> dict:
        argv = req.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
            raise BrokerError("argv must be a non-empty list of strings")
        if PLACEHOLDER_RE.search(argv[0]):
            raise BrokerError("the program itself cannot be a secret")
        env_map = req.get("env") or {}
        stdin_name = req.get("stdin") or None
        client_env = {str(k): str(v) for k, v in (req.get("client_env") or {}).items()}
        cwd = req.get("cwd") or os.path.expanduser("~")
        timeout = max(1, min(int(req.get("timeout") or 120), 3600))

        for var in env_map:
            if not ENV_VAR_RE.match(var) or policy.scrub_env({var: ""}) == {} or var == "PATH":
                raise BrokerError(f"refusing to inject into environment variable {var!r}")

        names: list[str] = []
        for arg in argv[1:]:
            for m in PLACEHOLDER_RE.finditer(arg):
                names.append(m.group(2))
        names += list(env_map.values())
        if stdin_name:
            names.append(stdin_name)
        names = list(dict.fromkeys(names))
        if not names:
            raise BrokerError("no secret referenced: use {{NAME}}, {{file:NAME}}, --env or --stdin "
                              "(or just run the command directly)")
        if not os.path.isdir(cwd):
            raise BrokerError(f"cwd does not exist: {cwd}")

        try:
            program = policy.resolve(argv[0], client_env.get("PATH"))
        except policy.PolicyError as exc:
            raise BrokerError(str(exc)) from None

        with self.lock:
            missing = [n for n in names if n not in self.vault]
            if missing:
                raise BrokerError(
                    f"not checked in: {', '.join(missing)}. Ask the user for it with "
                    f"`cloakroom ask {missing[0]} --allow {os.path.basename(program)} --wait`"
                )
            for n in names:
                if program not in self.vault[n].allow:
                    raise BrokerError(
                        f"{n} may only be used by: {', '.join(self.vault[n].allow)} "
                        f"(you asked for {program})"
                    )
            restricted_run = any(program in self.vault[n].restricted for n in names)
            needs_ok = any(
                self.vault[n].mode == "ask"
                or (program in self.vault[n].restricted and not self.vault[n].restricted_auto)
                for n in names
            )

        if needs_ok:
            self._await_approval(names, argv, program, cwd, restricted_run)

        with self.lock:
            entries = []
            for n in names:
                e = self.vault.get(n)
                if e is None:
                    raise BrokerError(f"{n} was forgotten or expired while waiting")
                entries.append(e)
            values = {e.name: e.value.get() for e in entries}
            for e in entries:
                e.uses += 1

        redactor = Redactor(list(values.values()))
        read_fds: list[int] = []

        def sub(m: re.Match) -> str:
            val = values[m.group(2)]
            if m.group(1):
                r, w = os.pipe()
                os.write(w, val)
                os.close(w)
                read_fds.append(r)
                return f"/dev/fd/{r}"
            return os.fsdecode(val)

        try:
            real_argv = [program] + [PLACEHOLDER_RE.sub(sub, a) for a in argv[1:]]
            env = policy.scrub_env(client_env)
            for var, n in env_map.items():
                env[var] = os.fsdecode(values[n])
            started = time.time()
            timed_out = False
            try:
                proc = subprocess.Popen(
                    real_argv, cwd=cwd, env=env,
                    stdin=subprocess.PIPE if stdin_name else subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    pass_fds=tuple(read_fds), start_new_session=True,
                )
            except OSError as exc:
                raise BrokerError(f"could not start {program}: {exc.strerror}") from None
            finally:
                for fd in read_fds:
                    os.close(fd)
            try:
                out, err = proc.communicate(values[stdin_name] if stdin_name else None, timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                out, err = proc.communicate()
        finally:
            values.clear()

        out, n1 = redactor(out)
        err, n2 = redactor(err)
        result = {
            "exit_code": proc.returncode,
            "timed_out": timed_out,
            "duration": round(time.time() - started, 3),
            "redactions": n1 + n2,
            "stdout": _clip(out),
            "stderr": _clip(err),
            "truncated": len(out) > MAX_OUTPUT or len(err) > MAX_OUTPUT,
        }
        shown_cmd = [redactor(a.encode())[0].decode("utf-8", "replace") for a in argv]
        with self.lock:
            self._audit("ran", names=names, command=shown_cmd, program=program,
                        exit_code=proc.returncode, redactions=result["redactions"],
                        duration=result["duration"], timed_out=timed_out,
                        **({"restricted": True} if restricted_run else {}))
            for e in entries:
                if e.max_uses and e.uses >= e.max_uses and self.vault.get(e.name) is e:
                    self._drop(e.name, "use limit reached")
            self.changed.notify_all()
        return result

    def _await_approval(self, names, argv, program, cwd, restricted=False) -> None:
        a = Approval(id=pysecrets.token_urlsafe(6), names=names, command=list(argv),
                     program=program, cwd=cwd, created=time.time(), restricted=restricted)
        with self.lock:
            self.approvals[a.id] = a
            self.changed.notify_all()
        self.notify("Cloakroom: approve command?",
                    f"{' '.join(argv)[:180]}\nuses {', '.join(names)}")
        self.open_browser(f"approval={a.id}")
        a.event.wait(APPROVAL_TIMEOUT + 5)
        with self.lock:
            self.approvals.pop(a.id, None)
            self._audit("approved" if a.approved else "denied", names=names, command=list(argv))
        if not a.approved:
            raise BrokerError("the user denied this command (or did not answer within "
                              f"{APPROVAL_TIMEOUT}s)")

    # -------------------------------------------------------- socket dispatch
    def handle(self, msg: dict) -> dict:
        op = msg.get("op")
        if op == "ping":
            return {"pong": True, "version": __version__}
        if op == "status":
            s = self.state()
            return {k: s[k] for k in ("version", "pid", "started", "hardening")} | {
                "secrets": len(s["secrets"]), "pending_requests": len(s["requests"])}
        if op == "list":
            return {"secrets": self.state()["secrets"], "requests": self.state()["requests"]}
        if op == "audit":
            return {"audit": self.state()["audit"][: int(msg.get("limit") or 20)]}
        if op == "request":
            return self.request(msg.get("name", ""), msg.get("purpose", ""),
                                msg.get("allow"), float(msg.get("wait") or 0))
        if op == "open":
            return {"opened": self.open_browser()}
        if op == "run":
            return self.run(msg)
        if op == "forget":
            return {"forgotten": self.forget(msg.get("name"), bool(msg.get("all")))}
        if op == "stop":
            self.stopping.set()
            return {"stopping": True}
        raise BrokerError(f"unknown op {op!r}")


def _clip(data: bytes) -> str:
    text = data[:MAX_OUTPUT].decode("utf-8", "replace")
    return text + ("\n[cloakroom: output truncated]" if len(data) > MAX_OUTPUT else "")


def _socket_alive(path: str) -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(1)
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


# ============================================================== Unix socket
class _UnixServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    broker: Broker


class _UnixHandler(socketserver.StreamRequestHandler):
    server: _UnixServer

    def handle(self) -> None:
        try:
            creds = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            _pid, uid, _gid = struct.unpack("3i", creds)
            if uid != os.getuid():
                return
        except OSError:
            return
        line = self.rfile.readline(1024 * 1024)
        if not line.strip():  # liveness probe: connect, then close
            return
        try:
            msg = json.loads(line)
            resp = {"ok": True, **self.server.broker.handle(msg)}
        except BrokerError as exc:
            resp = {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 — never kill the broker on a bad request
            log.exception("socket request failed")
            resp = {"ok": False, "error": f"internal error: {type(exc).__name__}"}
        self.wfile.write(json.dumps(resp).encode() + b"\n")


# ================================================================= HTTP / UI
class _HTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    broker: Broker


class _WebHandler(http.server.BaseHTTPRequestHandler):
    server: _HTTPServer
    server_version = "cloakroom"
    sys_version = ""

    def log_message(self, fmt, *args):  # keep nonces out of logs
        pass

    @property
    def broker(self) -> Broker:
        return self.server.broker

    def _cookie_name(self) -> str:
        return f"cloakroom_{self.broker.port}"

    def _session(self) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == self._cookie_name() and v in self.broker.sessions:
                return v
        return None

    def _host_ok(self) -> bool:
        return self.headers.get("Host") in (f"127.0.0.1:{self.broker.port}",)

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None, csp_nonce: str = ""):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; script-src 'nonce-{csp_nonce}'; style-src 'nonce-{csp_nonce}'; "
            "connect-src 'self'; img-src data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        if not self._host_ok():
            return self._send(421, b"bad host", "text/plain")
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/login":
            nonce = urllib.parse.parse_qs(url.query).get("n", [""])[0]
            with self.broker.lock:
                entry = self.broker.nonces.pop(nonce, None)
            if not entry or entry[0] + NONCE_TTL < time.time():
                return self._page(web.EXPIRED_HTML)
            sid = pysecrets.token_urlsafe(32)
            self.broker.sessions.add(sid)
            location = "/" + (f"#{entry[1]}" if entry[1] else "")
            return self._send(303, b"", "text/plain", {
                "Location": location,
                "Set-Cookie": f"{self._cookie_name()}={sid}; HttpOnly; SameSite=Strict; Path=/",
            })
        if not self._session():
            return self._page(web.EXPIRED_HTML)
        if url.path == "/":
            return self._page(web.APP_HTML)
        if url.path == "/api/state":
            return self._json(200, self.broker.state())
        return self._send(404, b"not found", "text/plain")

    def _page(self, template: str):
        nonce = pysecrets.token_urlsafe(16)
        body = template.replace("__NONCE__", nonce).encode()
        self._send(200, body, "text/html; charset=utf-8", csp_nonce=nonce)

    def do_POST(self):
        if not self._host_ok():
            return self._send(421, b"bad host", "text/plain")
        if self.headers.get("Origin") != self.broker.origin or not self._session():
            return self._json(403, {"error": "forbidden"})
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._json(415, {"error": "json only"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_SECRET * 2 + 4096:
            return self._json(413, {"error": "too large"})
        raw = bytearray(self.rfile.read(length))
        try:
            body = json.loads(raw)
        except ValueError:
            return self._json(400, {"error": "bad json"})
        finally:
            raw[:] = b"\0" * len(raw)
        b = self.broker
        path = urllib.parse.urlsplit(self.path).path
        try:
            if path == "/api/secret":
                value = body.pop("value", "")
                ttl = TTL_CHOICES.get(body.get("ttl"), 3600)
                max_uses = int(body.get("max_uses") or 0) or None
                e = b.store(body.get("name", "").strip(), value.encode("utf-8"),
                            body.get("allow") or [], ttl, body.get("mode", "auto"),
                            max_uses, body.get("note", ""),
                            allow_restricted=body.get("allow_restricted") is True,
                            restricted_auto=body.get("restricted_auto") is True)
                del value
                return self._json(200, {"ok": True, "ticket": e.ticket})
            if path == "/api/forget":
                return self._json(200, {"forgotten": b.forget(body.get("name"), bool(body.get("all")))})
            if path == "/api/approval":
                b.decide(body.get("id", ""), bool(body.get("approve")))
                return self._json(200, {"ok": True})
            if path == "/api/dismiss":
                b.dismiss_request(body.get("id", ""))
                return self._json(200, {"ok": True})
            if path == "/api/extend":
                with b.lock:
                    e = b.vault.get(body.get("name"))
                    if not e:
                        raise BrokerError("not found")
                    e.expires_at = time.time() + TTL_CHOICES.get(body.get("ttl"), 3600)
                    b._audit("extended", names=[e.name])
                return self._json(200, {"ok": True})
            if path == "/api/shutdown":
                b.stopping.set()
                return self._json(200, {"ok": True})
        except BrokerError as exc:
            return self._json(400, {"error": str(exc)})
        return self._json(404, {"error": "not found"})


def serve(open_browser: bool = True, foreground_log: bool = False) -> None:
    handlers: list[logging.Handler] = []
    if foreground_log:
        handlers.append(logging.StreamHandler())
    else:
        lp = paths.log_path()
        paths.ensure_private_dir(os.path.dirname(lp))
        handlers.append(logging.FileHandler(lp))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    port = int(os.environ.get("CLOAKROOM_PORT") or 0)
    Broker(open_browser=open_browser, port=port).serve(paths.socket_path())

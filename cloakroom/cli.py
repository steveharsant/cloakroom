"""Cloakroom: lend Claude a secret without showing it."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import __version__
from .client import ClientError, call

EPILOG = """\
examples:
  cloakroom ask GH_TOKEN --allow gh --purpose "list PRs" --wait
  cloakroom run -e GH_TOKEN -- gh pr list
  cloakroom run -e GITHUB_TOKEN=GH_TOKEN -- gh api /user
  cloakroom run -- curl -H "Authorization: Bearer {{API_KEY}}" https://api.example.com
  cloakroom run -- curl -H @{{file:AUTH_HEADER}} https://api.example.com
  cloakroom run --stdin DB_PASS -- psql-login-helper

placeholders (in any argument after the program):
  {{NAME}}        replaced by the secret's value (visible in `ps` while running)
  {{file:NAME}}   replaced by /dev/fd/N, a pipe holding the value (never on disk)
"""


def _ago(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60:02d}s"
    return f"{s // 3600}h{s % 3600 // 60:02d}m"


def cmd_serve(a) -> int:
    from .broker import serve

    if not a.log_file and not a.no_open:
        import threading

        def opener():
            time.sleep(0.6)
            try:
                call({"op": "open"}, autostart=False)
            except ClientError:
                pass

        threading.Thread(target=opener, daemon=True).start()
    serve(open_browser=not a.no_browser, foreground_log=not a.log_file)
    return 0


def cmd_open(a) -> int:
    r = call({"op": "open"})
    print("opened the cloakroom in your browser" if r.get("opened")
          else "could not open a browser (no xdg-open, or --no-browser)", file=sys.stderr)
    return 0 if r.get("opened") else 1


def cmd_ask(a) -> int:
    allow = [x for x in (a.allow or "").replace(",", " ").split() if x]
    r = call({"op": "request", "name": a.name, "purpose": a.purpose or "", "allow": allow,
              "wait": a.wait if a.wait is not None else 0})
    st = r["status"]
    if st == "present":
        s = r["secret"]
        print(f"{a.name} is checked in (ticket {s['ticket']}, expires in "
              f"{_ago(s['expires_at'] - time.time())}, allowed: "
              f"{', '.join(os.path.basename(p) for p in s['allow'])})")
        return 0
    if st == "dismissed":
        print(f"the user dismissed the request for {a.name}", file=sys.stderr)
        return 3
    print(f"waiting for the user to check in {a.name} in the browser"
          + (" (timed out)" if a.wait else ""), file=sys.stderr)
    return 2


def cmd_list(a) -> int:
    r = call({"op": "list"}, autostart=False)
    if a.json:
        print(json.dumps(r["secrets"], indent=2))
        return 0
    if not r["secrets"]:
        print("the rack is empty")
    for s in r["secrets"]:
        allow = ",".join(os.path.basename(p) for p in s["allow"])
        uses = f"{s['uses']}/{s['max_uses']}" if s["max_uses"] else str(s["uses"])
        print(f"#{s['ticket']}  {s['name']:<24} allow={allow:<16} expires={_ago(s['expires_at'] - time.time()):<8} "
              f"uses={uses:<5} {'ask-first' if s['mode'] == 'ask' else 'auto'}")
    for q in r["requests"]:
        print(f"(pending request) {q['name']}: {q['purpose']}")
    return 0


def cmd_run(a) -> int:
    command = list(a.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("cloakroom run: give a command after --", file=sys.stderr)
        return 2
    env = {}
    for spec in a.env or []:
        var, _, name = spec.partition("=")
        env[var] = name or var
    try:
        r = call({"op": "run", "argv": command, "env": env, "stdin": a.stdin,
                  "cwd": os.path.abspath(a.cwd or os.getcwd()),
                  "client_env": dict(os.environ), "timeout": a.timeout})
    except ClientError as exc:
        print(f"cloakroom: {exc}", file=sys.stderr)
        return 125
    sys.stdout.write(r["stdout"])
    sys.stdout.flush()
    sys.stderr.write(r["stderr"])
    if r["redactions"]:
        print(f"[cloakroom] redacted {r['redactions']} occurrence(s) of a secret from the output",
              file=sys.stderr)
    if r["timed_out"]:
        print(f"[cloakroom] killed after {a.timeout}s timeout", file=sys.stderr)
        return 124
    code = r["exit_code"]
    return code if code >= 0 else 128 - code


def cmd_forget(a) -> int:
    if not a.name and not a.all:
        print("cloakroom forget: give a NAME or --all", file=sys.stderr)
        return 2
    r = call({"op": "forget", "name": a.name, "all": a.all}, autostart=False)
    print(f"forgot {r['forgotten']} secret(s)")
    return 0


def cmd_log(a) -> int:
    r = call({"op": "audit", "limit": a.n}, autostart=False)
    for e in reversed(r["audit"]):
        t = time.strftime("%H:%M:%S", time.localtime(e["t"]))
        extra = ""
        if e["kind"] == "ran":
            extra = f" $ {' '.join(e['command'])} -> exit {e['exit_code']}"
            if e.get("redactions"):
                extra += f" ({e['redactions']} redacted)"
        print(f"{t} {e['kind']:<18} {','.join(e.get('names', []))}{extra}")
    return 0


def cmd_status(a) -> int:
    try:
        r = call({"op": "status"}, autostart=False)
    except ClientError:
        print("cloakroom is not running")
        return 1
    print(f"cloakroom {r['version']} pid={r['pid']} up {_ago(time.time() - r['started'])} "
          f"secrets={r['secrets']} pending={r['pending_requests']}")
    for h in r["hardening"]:
        print(f"  hardening: {h}")
    return 0


def cmd_stop(a) -> int:
    try:
        call({"op": "stop"}, autostart=False)
    except ClientError:
        print("cloakroom is not running")
        return 0
    print("cloakroom closed; every secret wiped from memory")
    return 0


def cmd_mcp(a) -> int:
    from .mcp import serve_stdio

    return serve_stdio()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cloakroom", description=__doc__,
                                epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"cloakroom {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the broker in this terminal")
    s.add_argument("--no-browser", action="store_true", help="never open a browser")
    s.add_argument("--no-open", action="store_true", help="don't open the page at start")
    s.add_argument("--log-file", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_serve)

    sub.add_parser("open", help="open the check-in page").set_defaults(fn=cmd_open)

    s = sub.add_parser("ask", help="ask the user to check a secret in")
    s.add_argument("name")
    s.add_argument("--allow", help="suggested programs, e.g. gh,curl")
    s.add_argument("--purpose", help="why it is needed (shown to the user)")
    s.add_argument("--wait", type=float, nargs="?", const=300, default=None,
                   help="block until it is checked in (default 300s)")
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("run", help="run a command with secrets injected; output is redacted",
                       epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    s.add_argument("-e", "--env", action="append", metavar="VAR[=NAME]",
                   help="inject secret NAME as env var VAR (NAME defaults to VAR)")
    s.add_argument("--stdin", metavar="NAME", help="feed secret NAME on stdin")
    s.add_argument("--timeout", type=int, default=120)
    s.add_argument("--cwd")
    s.add_argument("command", nargs=argparse.REMAINDER)
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("list", help="show checked-in secrets (names only)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("forget", help="wipe a secret now")
    s.add_argument("name", nargs="?")
    s.add_argument("--all", action="store_true")
    s.set_defaults(fn=cmd_forget)

    s = sub.add_parser("log", help="show the ledger")
    s.add_argument("-n", type=int, default=20)
    s.set_defaults(fn=cmd_log)

    sub.add_parser("status", help="is the broker running?").set_defaults(fn=cmd_status)
    sub.add_parser("stop", help="stop the broker and wipe everything").set_defaults(fn=cmd_stop)
    sub.add_parser("mcp", help="run as an MCP server on stdio").set_defaults(fn=cmd_mcp)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except ClientError as exc:
        print(f"cloakroom: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

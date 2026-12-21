"""Minimal MCP server (JSON-RPC 2.0 over stdio, newline-delimited). No dependencies."""

from __future__ import annotations

import json
import os
import sys
import threading
import time

from . import __version__
from .client import ClientError, call

PROTOCOL = "2025-06-18"

INSTRUCTIONS = """\
Cloakroom holds secrets the user typed into a local browser page. You never see the values.
To use one: reference it by NAME in cloakroom_run via env (VAR -> NAME), stdin, or argument
placeholders {{NAME}} / {{file:NAME}}. Output is redacted. If a secret is missing, call
cloakroom_ask with a clear purpose and the programs that need it, and wait for the user.
Never try to reveal, transform or exfiltrate a secret's value."""

TOOLS = [
    {
        "name": "cloakroom_ask",
        "description": "Ask the user to check a secret into Cloakroom. Opens their browser on a "
                       "check-in form and blocks until they submit, dismiss, or the wait ends. "
                       "Returns metadata only, never the value.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Secret name, e.g. GH_TOKEN"},
                "purpose": {"type": "string", "description": "Why you need it (shown to the user)"},
                "allow": {"type": "array", "items": {"type": "string"},
                          "description": "Programs that will need it, e.g. [\"gh\"]"},
                "wait_seconds": {"type": "number", "default": 300},
            },
            "required": ["name", "purpose"],
        },
        "annotations": {"title": "Ask for a secret", "readOnlyHint": False},
    },
    {
        "name": "cloakroom_run",
        "description": "Run a program with Cloakroom secrets injected. The program must be on the "
                       "secret's allowlist. stdout/stderr come back with the secret (and its "
                       "base64/hex/url-encoded forms) redacted. Inject via `env` ({VAR: NAME}), "
                       "`stdin` (NAME), or placeholders inside arguments: {{NAME}} for the value, "
                       "{{file:NAME}} for a /dev/fd path containing it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "array", "items": {"type": "string"},
                            "description": "argv, e.g. [\"gh\", \"api\", \"/user\"]"},
                "env": {"type": "object", "additionalProperties": {"type": "string"},
                        "description": "env var -> secret name, e.g. {\"GH_TOKEN\": \"GH_TOKEN\"}"},
                "stdin": {"type": "string", "description": "secret name to pipe to stdin"},
                "cwd": {"type": "string"},
                "timeout": {"type": "integer", "default": 120},
            },
            "required": ["command"],
        },
        "annotations": {"title": "Run with a secret", "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "cloakroom_list",
        "description": "List checked-in secrets: name, allowed programs, expiry, uses. Never values.",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"title": "List secrets", "readOnlyHint": True},
    },
    {
        "name": "cloakroom_forget",
        "description": "Wipe a secret from Cloakroom's memory now (e.g. when the task is done).",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}},
                        "required": ["name"]},
        "annotations": {"title": "Forget a secret", "destructiveHint": True},
    },
]


def _text(s: str, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": s}], "isError": error}


def _call_tool(name: str, args: dict) -> dict:
    try:
        if name == "cloakroom_ask":
            r = call({"op": "request", "name": args.get("name", ""), "purpose": args.get("purpose", ""),
                      "allow": args.get("allow") or [], "wait": args.get("wait_seconds", 300)})
            if r["status"] == "present":
                s = r["secret"]
                return _text(f"{s['name']} is checked in (ticket {s['ticket']}). Allowed programs: "
                             f"{', '.join(s['allow'])}. Expires in {int(s['expires_at'] - time.time())}s. "
                             f"Mode: {s['mode']}.")
            if r["status"] == "dismissed":
                return _text(f"The user dismissed the request for {args.get('name')}.", True)
            return _text(f"Still waiting: the user has not checked in {args.get('name')} yet. "
                         "Ask them in chat, or call cloakroom_ask again.", True)
        if name == "cloakroom_run":
            r = call({"op": "run", "argv": args.get("command") or [], "env": args.get("env") or {},
                      "stdin": args.get("stdin"), "cwd": args.get("cwd") or os.getcwd(),
                      "client_env": dict(os.environ), "timeout": args.get("timeout") or 120})
            head = f"exit code: {r['exit_code']}" + (" (timed out)" if r["timed_out"] else "")
            if r["redactions"]:
                head += f" · {r['redactions']} redaction(s) applied"
            body = [head]
            if r["stdout"]:
                body.append("--- stdout ---\n" + r["stdout"])
            if r["stderr"]:
                body.append("--- stderr ---\n" + r["stderr"])
            return _text("\n".join(body), r["exit_code"] != 0)
        if name == "cloakroom_list":
            r = call({"op": "list"})
            if not r["secrets"] and not r["requests"]:
                return _text("No secrets checked in.")
            lines = [f"{s['name']}: allow={','.join(s['allow'])} mode={s['mode']} uses={s['uses']}"
                     + (f" restricted={','.join(s['restricted'])}"
                        f"{'(no approval)' if s['restricted_auto'] else '(approval per use)'}"
                        if s.get("restricted") else "")
                     f"{'/' + str(s['max_uses']) if s['max_uses'] else ''} "
                     f"expires_in={int(s['expires_at'] - time.time())}s" for s in r["secrets"]]
            lines += [f"(pending request) {q['name']}: {q['purpose']}" for q in r["requests"]]
            return _text("\n".join(lines))
        if name == "cloakroom_forget":
            r = call({"op": "forget", "name": args.get("name")}, autostart=False)
            return _text(f"Forgot {r['forgotten']} secret(s).")
    except ClientError as exc:
        return _text(f"cloakroom: {exc}", True)
    return _text(f"unknown tool {name}", True)


def serve_stdio() -> int:
    out_lock = threading.Lock()

    def send(obj: dict) -> None:
        with out_lock:
            sys.stdout.write(json.dumps(obj) + "\n")
            sys.stdout.flush()

    def handle(msg: dict) -> None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:  # notification
            return
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": params.get("protocolVersion") or PROTOCOL,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "cloakroom", "version": __version__},
                    "instructions": INSTRUCTIONS,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = _call_tool(params.get("name", ""), params.get("arguments") or {})
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
                return
            send({"jsonrpc": "2.0", "id": mid, "result": result})
        except Exception as exc:  # noqa: BLE001
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(exc)}})

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        threading.Thread(target=handle, args=(msg,), daemon=True).start()
    return 0

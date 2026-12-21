# Changelog

## 0.2.0 — 2026-12-21

- **Restricted-program override.** On the check-in page, *Allow restricted programs* lets you
  allowlist shells, interpreters and text tools (`bash`, `python3`, `cat`…) for a single secret.
  Each use of them needs approval (with a red warning) unless you also tick *Don't ask me before
  each use of them*. The override can only be set on the page, never by the agent.
- Tickets, approval cards and the ledger mark restricted programs and runs.

## 0.1.0 — 2026-12-18

First release.

- In-memory broker with a Unix socket (peer-uid checked) and a localhost check-in page.
- Injection via environment variables, stdin, `{{NAME}}` and `{{file:NAME}}` placeholders.
- Per-secret program allowlists pinned to real paths, plus a hard denylist of shells, interpreters and text tools.
- Environment scrubbing of code-injection variables.
- Output redaction of literal, reversed, hex, URL-encoded, JSON-escaped and base64 forms.
- Expiry, use limits, *Ask me each time* approvals with desktop notifications, and an in-memory ledger.
- `ask` flow: the agent requests a secret with a purpose; the page opens pre-filled.
- Process hardening: non-dumpable, no core dumps, `mlock`ed and zeroed buffers.
- CLI (`open`, `ask`, `run`, `list`, `log`, `forget`, `status`, `stop`, `serve`) and a stdio MCP server.

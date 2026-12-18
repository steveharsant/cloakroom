# Architecture

## Components

| Module | Role |
|---|---|
| `cloakroom/broker.py` | The daemon. Holds the vault, serves the Unix socket and the HTTP page, runs commands, keeps the ledger. |
| `cloakroom/web.py` | The single self-contained HTML/CSS/JS page (no external resources). |
| `cloakroom/redact.py` | Builds redaction patterns for a secret and scrubs output. |
| `cloakroom/policy.py` | Name rules, allowlist resolution, program denylist, environment scrubbing. |
| `cloakroom/hardening.py` | `prctl(PR_SET_DUMPABLE, 0)`, core limit, umask; `SecretBytes` (mlocked, zeroable buffer). |
| `cloakroom/client.py` | Socket client; starts the broker on demand. |
| `cloakroom/cli.py` | The `cloakroom` command. |
| `cloakroom/mcp.py` | A dependency-free MCP server (JSON-RPC 2.0 over stdio) that wraps the client. |

## Process model

```
            ┌─────────────────────────── broker process (non-dumpable) ───────────────────────────┐
            │                                                                                      │
 browser ──▶│ HTTP 127.0.0.1:<port> ──┐                                                            │
            │                         ├──▶ vault {NAME: Entry(SecretBytes, allow, ttl, mode, …)}   │
 cli/mcp ──▶│ Unix socket (0600) ─────┘        requests · approvals · ledger                       │
            │                                                                                      │
            │  run ──▶ fork/exec allowed program (new session, scrubbed env, value injected)       │
            │      ◀── stdout/stderr ──▶ Redactor ──▶ reply to caller                              │
            │  reaper thread: expiry, nonce cleanup, approval timeouts (every 2s)                  │
            └──────────────────────────────────────────────────────────────────────────────────────┘
```

The broker is one Python process with threads: the HTTP server, the Unix socket server (a thread
per connection), and a reaper. All vault state is behind a single re-entrant lock, with a
condition variable that wakes waiting `ask` calls when something changes.

## Flows

### Ask → check in

```
agent                 broker                         browser / you
  │ request(NAME,purpose) │                                │
  │──────────────────────▶│ record request, notify-send     │
  │                       │ xdg-open /login?n=<nonce>#request=<id> ─▶│
  │        (blocks)       │                                │ form pre-filled
  │                       │◀──── POST /api/secret ─────────│
  │                       │ resolve allowlist, store, wake waiters
  │◀── {status: present}──│                                │
```

### Run

1. Validate the argv and find every secret it references (`{{NAME}}`, `{{file:NAME}}`, `env`, `stdin`).
2. Resolve `argv[0]` using the **caller's** `PATH`, then `realpath`. It must equal an entry on
   **every** referenced secret's allowlist.
3. If any referenced secret is in `ask` mode, create an approval, notify, open the page, and wait
   (2-minute limit).
4. Copy the values out under the lock and increment the use counts.
5. Build the child: substitute placeholders (one pipe per `{{file:…}}`), scrub the caller's
   environment, add `env` injections, then exec with `start_new_session=True`. Only the pipe
   read ends are passed through; all other fds are closed.
6. `communicate()` with the timeout. On timeout, `SIGKILL` the whole process group.
7. Redact stdout and stderr (and the argv shown in the ledger), cap each stream at 256 KiB, record
   in the ledger, and enforce the use limit.

## Socket protocol

One JSON object per line in each direction, one request per connection. The peer's uid is checked
with `SO_PEERCRED` and must match the broker's.

| `op` | Fields | Returns |
|---|---|---|
| `ping` | | `{pong, version}` |
| `status` | | `{version, pid, started, hardening, secrets, pending_requests}` |
| `list` | | `{secrets: [meta…], requests: […]}` |
| `audit` | `limit` | `{audit: [events…]}` (newest first) |
| `request` | `name, purpose, allow[], wait` | `{status: present \| pending \| dismissed, secret?}` |
| `open` | | `{opened}`. The URL is never returned. |
| `run` | `argv[], env{VAR:NAME}, stdin, cwd, client_env{}, timeout` | `{exit_code, timed_out, duration, redactions, stdout, stderr, truncated}` |
| `forget` | `name` or `all` | `{forgotten}` |
| `stop` | | `{stopping}` |

Every reply has `ok: true`, or `ok: false` with an `error` message. **No operation returns a secret
value.** Secret metadata includes `name, ticket, allow, created, expires_at, mode, max_uses, uses, note`.

## HTTP API (browser only)

Every request must carry `Host: 127.0.0.1:<port>`. Everything except `/login` needs a valid
session cookie. POSTs also need `Origin: http://127.0.0.1:<port>` and a JSON content type.

| Method & path | Purpose |
|---|---|
| `GET /login?n=<nonce>` | Exchange a single-use nonce (valid 2 min) for an HttpOnly SameSite=Strict session cookie. |
| `GET /` | The page. |
| `GET /api/state` | Vault metadata, requests, approvals, ledger. |
| `POST /api/secret` | `{name, value, allow[], ttl, mode, max_uses, note}` |
| `POST /api/forget` | `{name}` or `{all: true}` |
| `POST /api/approval` | `{id, approve}` |
| `POST /api/dismiss` | `{id}` (a request) |
| `POST /api/extend` | `{name, ttl}` |
| `POST /api/shutdown` | Stop the broker and wipe the vault. |

Responses are `no-store`, `nosniff`, `X-Frame-Options: DENY`, with a CSP that allows only
same-origin `fetch` and nonce'd inline script and style.

## Limits

| Limit | Value |
|---|---|
| Secret size | 60 KiB (it must fit in one pipe buffer) |
| Output per stream | 256 KiB (then truncated, with a marker) |
| Command timeout | 120 s by default, 3600 s maximum |
| Approval wait | 120 s, then denied |
| Login nonce lifetime | 120 s, single use |
| Ledger | last 200 events, in memory only |
| Expiry choices | 15m, 1h, 4h, 8h, 24h |

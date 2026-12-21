# 🧥 Cloakroom

**Check a secret in through your browser. Your AI agent gets the ticket, never the coat.**

Cloakroom is a small local broker that lets an AI coding agent (Claude Code, or anything that can
run a command or speak MCP) **use** a credential without ever **seeing** it.

You type the secret into a local web page. It lives only in the broker's memory. The agent runs
commands that refer to the secret *by name*; Cloakroom injects the real value into that one
process, runs it, and scrubs the value (and its common encodings) out of the output before the
agent reads it.

- **Zero dependencies**: Python 3.10+ standard library only.
- **Nothing on disk**: secrets live in RAM, are `mlock`ed where possible, and are zeroed on expiry.
- **Per-secret allowlist**: a token for `gh` can only ever be handed to `gh`. Shells and
  interpreters are blocked unless you explicitly override, per secret, on the page.
- **Human in the loop when you want it**: optional approve/deny for every use, with desktop notifications.
- **CLI and MCP**: use it from a shell, or register it as an MCP server so the agent gets native tools.

```
 you ──browser──▶ 127.0.0.1:<random port>  ┐
                                           │   Cloakroom broker
 agent ──CLI / MCP──▶ unix socket (0600)   ┘   (RAM only, non-dumpable)
                                                    │  injects value
                                                    ▼
                                    gh / curl / aws / psql …
                                                    │
                        stdout/stderr ──redacted──▶ agent
```

---

## Contents

- [Why](#why)
- [Install](#install)
- [Quick start](#quick-start)
- [Using a secret](#using-a-secret)
- [The check-in page](#the-check-in-page)
- [Using it with Claude Code (MCP)](#using-it-with-claude-code-mcp)
- [Security model](#security-model-read-this)
- [Configuration](#configuration)
- [Documentation](#documentation)
- [Development](#development)
- [License](#license)

---

## Why

Agents are useful for operational work: listing PRs, poking an API, checking a CI server. All of
that needs credentials. The usual options are bad:

| Option | Problem |
|---|---|
| Paste the token into chat | It is now in the transcript, the provider's logs, and your scrollback. |
| `export TOKEN=…` in the agent's shell | One `env`, `set -x` or verbose log away from the transcript. |
| Let the agent read `~/.config/…` | The agent can `cat` it. |

Cloakroom moves the secret out of the agent's reach. The agent can ask for it, can use it
through approved programs, and can see that it worked. It cannot read the value.

## Install

Linux only. It relies on `SO_PEERCRED`, `prctl` and `/dev/fd`.

```bash
git clone https://github.com/steveharsant/cloakroom.git
cd cloakroom
ln -s "$PWD/bin/cloakroom" ~/.local/bin/cloakroom   # or: pip install --user .
cloakroom --version
```

Optional but recommended: `xdg-open` (opens the page) and `notify-send` (desktop notifications).

## Quick start

```bash
cloakroom open          # starts the broker if needed and opens the check-in page
```

1. On the page, enter a name (`GH_TOKEN`), paste the value, allow `gh`, pick an expiry, click **Check in**.
2. Use it:

   ```bash
   cloakroom run -e GH_TOKEN -- gh pr list
   ```

3. Done with it? `cloakroom forget GH_TOKEN`, or let it expire.

Or let the agent drive the whole thing:

```bash
cloakroom ask GH_TOKEN --allow gh --purpose "list your open PRs" --wait
```

That opens your browser on a pre-filled form, sends a desktop notification, and blocks until you
check the secret in, so the agent's next command just works.

## Using a secret

Secrets are referenced by **UPPERCASE** name. There are four ways to hand one to a program:

| Syntax | The program receives | Notes |
|---|---|---|
| `-e NAME` | env var `NAME` = value | Most common. |
| `-e VAR=NAME` | env var `VAR` = value of `NAME` | When the program expects a different variable name. |
| `--stdin NAME` | the value on stdin | For `--password-stdin` style flags. |
| `{{NAME}}` inside an argument | the value spliced into the argument | Visible in `ps` to your own user while it runs. |
| `{{file:NAME}}` inside an argument | `/dev/fd/N`, a pipe holding the value | Never touches disk. For `--token-file` style flags. |

Only UPPERCASE `{{NAME}}` is treated as a placeholder, so template syntax such as Go's
`{{range .}}…{{end}}` passes through to the program untouched.

```bash
cloakroom run -e GH_TOKEN -- gh pr list
cloakroom run -e GITHUB_TOKEN=GH_TOKEN -- gh api /user
cloakroom run -- curl -u "me:{{JENKINS_TOKEN}}" https://ci.example.com/whoAmI/api/json
cloakroom run -- curl -H @{{file:AUTH_HEADER}} https://api.example.com/v1/things
cloakroom run --stdin REGISTRY_PASS -- docker login -u me --password-stdin registry.example.com
cloakroom run -e GH_TOKEN -- gh search prs --author=@me --template '{{range .}}{{.title}}{{"\n"}}{{end}}'
```

Exit codes pass straight through, with two reserved: **125** means Cloakroom refused (secret not
checked in, program not allowed, use denied) and **124** means the command timed out.

### All commands

| Command | What it does |
|---|---|
| `cloakroom open` | Open the check-in page (starts the broker if needed). |
| `cloakroom ask NAME [--allow P,…] [--purpose TEXT] [--wait [SECS]]` | Ask the user to check a secret in. |
| `cloakroom run [-e VAR[=NAME]]… [--stdin NAME] [--timeout S] [--cwd DIR] -- CMD …` | Run with secrets injected; output redacted. |
| `cloakroom list [--json]` | Names, allowed programs, expiry, uses. Never values. |
| `cloakroom log [-n N]` | The ledger of requests, check-ins, runs, approvals, expiries. |
| `cloakroom forget NAME` / `--all` | Wipe now. |
| `cloakroom status` | Is the broker up, and what hardening applied. |
| `cloakroom stop` | Stop the broker; every secret is zeroed. |
| `cloakroom serve [--no-browser] [--no-open]` | Run the broker in the foreground with logs on stderr. |
| `cloakroom mcp` | Run as an MCP server on stdio. |

There is deliberately **no command to add a secret from the terminal**. Values typed on a command
line end up in shell history and in the agent's transcript. Secrets go in through the browser only.

See [docs/usage.md](docs/usage.md) for recipes (GitHub, Jenkins, AWS, Postgres, Docker) and troubleshooting.

## The check-in page

The page runs on `127.0.0.1` on a random port and opens with a single-use login link.

- **Check in**: name, value (with show/hide), allowed programs, expiry (15m / 1h / 4h / 8h / 24h),
  approval mode, optional max uses, and a note.
- **Restricted-program override**: tick *Allow restricted programs* to allowlist `bash`,
  `python3`, `cat` and other programs that are normally refused. Each use of them then needs your
  approval, unless you also tick *Don't ask me before each use of them*. The override can only be
  set on the page; the agent cannot grant it.
- **On the rack**: every secret as a ticket with its allowlist, a live expiry bar, its use count,
  a copy-ready usage example, **Reset to 1h** and **Forget**.
- **Requests**: when the agent calls `ask`, a card shows what it wants and *why*. **Check it in**
  pre-fills the form.
- **Approvals**: secrets set to *Ask me each time* raise a red card with the exact command,
  program path and working directory. Unanswered requests are denied after 2 minutes.
- **Ledger**: every event with timestamps, exit codes and redaction counts.
- **Forget everything** and **Close the cloakroom** for when you're done.

## Using it with Claude Code (MCP)

```bash
claude mcp add --scope user cloakroom -- /path/to/cloakroom/bin/cloakroom mcp
```

Restart Claude Code. The agent gets four tools:

| Tool | Purpose |
|---|---|
| `cloakroom_ask` | Ask you for a secret, with a purpose and suggested programs; blocks until you answer. |
| `cloakroom_run` | Run a command with secrets injected via `env`, `stdin`, or `{{NAME}}` / `{{file:NAME}}`. |
| `cloakroom_list` | See what is checked in (names and metadata only). |
| `cloakroom_forget` | Wipe a secret when the task is done. |

The server also sends usage instructions to the agent. To make it the default habit, add this to
your `CLAUDE.md`:

```markdown
## Secrets
Never ask me to paste a credential into chat. Use Cloakroom: `cloakroom_ask` with a clear
purpose and the programs that need it, then `cloakroom_run`. Call `cloakroom_forget` when done.
```

The CLI works the same way for any agent that can run shell commands.

## Security model (read this)

Cloakroom keeps secrets **out of the agent's context**: out of transcripts, provider logs, tool
output and accidental `echo`s. It does that in layers:

| Layer | Defends against |
|---|---|
| No socket operation ever returns a value | The agent simply asking for it |
| Allowlist pinned to real, symlink-free paths, plus a denylist of shells, interpreters and text tools (overridable only by you, on the page) | `printenv`, `bash -c 'echo $X'`, `rev`, `base64`, a fake `gh` earlier on `PATH` |
| Environment scrubbing (`LD_*`, `PYTHON*`, `BASH_ENV`, `NODE_OPTIONS`, `GIT_SSH_COMMAND`, pagers…) | Injecting code into an allowed program |
| Output redaction: literal, reversed, hex, URL-encoded, JSON-escaped, and base64 at every byte alignment | Verbose logs, echoed headers, basic-auth blobs |
| `PR_SET_DUMPABLE=0`, core dumps off, `mlock`, zeroing | Reading broker memory via ptrace or `/proc/<pid>/mem`; swap |
| Socket in a `0700` dir, mode `0600`, `SO_PEERCRED` uid check | Other users on the machine |
| Single-use login nonce, HttpOnly SameSite=Strict cookie, Host and Origin checks, strict CSP | Other local web pages, DNS rebinding, CSRF |

**What it is not:** a sandbox against a hostile process running as your own user. While an
allowed program runs, the value sits in its environment, arguments or pipe, and anything running
as you can read `/proc/<pid>/environ`. A program that runs code you control (`git` with hooks,
`make`, `docker run`, `kubectl exec`) can hand the secret to that code. The same goes for any
restricted program you override. **Allowlist narrow, single-purpose tools**, and use *Ask me each
time* when in doubt. Redaction is a safety net; the
allowlist is the boundary.

The full threat model is in [SECURITY.md](SECURITY.md).

## Configuration

| Variable | Default | Effect |
|---|---|---|
| `CLOAKROOM_RUNTIME_DIR` | `$XDG_RUNTIME_DIR/cloakroom` | Where the socket lives. |
| `CLOAKROOM_PORT` | random | Fix the web UI port. |
| `XDG_STATE_HOME` | `~/.local/state` | Broker log at `$XDG_STATE_HOME/cloakroom/broker.log` (contains no values). |

## Documentation

- [docs/usage.md](docs/usage.md): recipes, injection modes in depth, troubleshooting
- [docs/architecture.md](docs/architecture.md): components, request flows, socket protocol, HTTP API
- [SECURITY.md](SECURITY.md): threat model, guarantees, non-guarantees, reporting issues
- [CHANGELOG.md](CHANGELOG.md)

## Development

```bash
python3 -m unittest discover -s tests -v
```

The suite runs a real broker in-process and exercises injection, redaction, allowlisting, approval,
expiry, use limits and wiping, using dummy values only. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[GPL-3.0](LICENSE) © Steve Harsant

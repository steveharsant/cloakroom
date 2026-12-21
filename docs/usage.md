# Usage guide

- [Lifecycle of a secret](#lifecycle-of-a-secret)
- [Injection modes in depth](#injection-modes-in-depth)
- [Choosing an allowlist](#choosing-an-allowlist)
- [Recipes](#recipes)
- [Approval mode and use limits](#approval-mode-and-use-limits)
- [Running the broker](#running-the-broker)
- [Troubleshooting](#troubleshooting)

## Lifecycle of a secret

```
 ask (optional) ──▶ check in (browser) ──▶ run, run, run… ──▶ forget / expire / use limit / stop
```

1. **Ask.** The agent runs `cloakroom ask NAME --purpose … --allow … --wait`. You get a desktop
   notification and the page opens on a request card. Asking is optional: you can check secrets
   in up front.
2. **Check in.** On the page you choose the name, value, allowed programs, expiry, approval mode
   and an optional use limit. Allowed programs are resolved to absolute real paths at this moment.
3. **Run.** Each `cloakroom run` (or the `cloakroom_run` MCP tool) is checked against the
   allowlist, approved if needed, executed, and its output redacted.
4. **Gone.** The value is overwritten with zeros when it expires, hits its use limit, is
   forgotten, is replaced by a new value under the same name, or the broker stops.

Names are UPPERCASE letters, digits and `_`, up to 64 characters. The page upper-cases what you
type. Leading and trailing whitespace in the value is trimmed, because pasted tokens often carry
a newline.

## Injection modes in depth

### Environment variable: `-e VAR[=NAME]`

```bash
cloakroom run -e GH_TOKEN -- gh repo list
cloakroom run -e AWS_SECRET_ACCESS_KEY=AWS_SECRET -e AWS_ACCESS_KEY_ID=AWS_KEY_ID -- aws s3 ls
```

The best default for tools that read credentials from the environment. Variables that could
inject code (`LD_PRELOAD`, `PYTHONPATH`, `BASH_ENV`, …) and `PATH` cannot be targets.

### Standard input: `--stdin NAME`

```bash
cloakroom run --stdin REGISTRY_PASS -- docker login -u me --password-stdin registry.example.com
```

The value is written to the program's stdin and stdin is then closed.

### Inline placeholder: `{{NAME}}`

```bash
cloakroom run -- curl -u "me:{{JENKINS_TOKEN}}" https://ci.example.com/api/json
```

The value is spliced into the argument. Simple and universal, but arguments are visible in
`/proc/<pid>/cmdline` (and `ps`) to processes running as you, for as long as the command runs.
Prefer one of the other modes where the program supports it.

### File placeholder: `{{file:NAME}}`

```bash
cloakroom run -- curl -H @{{file:AUTH_HEADER}} https://api.example.com
cloakroom run -- some-cli --token-file {{file:API_TOKEN}}
```

Replaced by `/dev/fd/N`, the read end of a pipe that already holds the value. Nothing is written
to disk. The pipe can be read **once**, and values are limited to 60 KiB. Store the value in the
exact shape the program expects (for `curl -H @file`, the whole header line, e.g.
`Authorization: Bearer abc123`).

### Template-heavy commands

Only UPPERCASE names count as placeholders, so this works as expected:

```bash
cloakroom run -e GH_TOKEN -- gh pr list --json number,title \
  --template '{{range .}}#{{.number}} {{.title}}{{"\n"}}{{end}}'
```

## Choosing an allowlist

Each secret has its own list of programs. A run is allowed only if the program, resolved through
the caller's `PATH` and then `realpath`, is exactly one of the paths fixed at check-in.

Good candidates are single-purpose clients that do not execute user-supplied code: `gh`, `curl`,
`aws`, `gcloud`, `az`, `psql`, `mysql`, `helm`, `terraform` (if you trust the configuration).

**Refused outright**: shells, `env`/`printenv`/`xargs`/`timeout` and other launchers,
language interpreters (`python*`, `node`, `perl`, `ruby`, …), `awk`/`sed`/`jq`, debuggers, and
text tools that would just reprint input (`cat`, `tee`, `rev`, `base64`, `xxd`, `od`, editors…).

### Overriding the restriction

Sometimes the right tool *is* a script: a `python3 deploy.py` or a `bash` wrapper you trust. On
the check-in page, tick **Allow restricted programs** and list them as usual (`python3, curl`).

- The override applies to that one secret only, and the ticket marks each restricted program with ⚠.
- Each run through a restricted program raises an approval card with a red warning, even if the
  secret is in *Automatic* mode. Other programs on the same ticket keep running without asking.
- Tick **Don't ask me before each use of them** to skip those approvals. Only do this for
  short-lived, low-value secrets: the agent can then print the value in any form it likes.
- The override exists only on the page. No CLI flag, socket operation or MCP tool can set it, so
  an agent can suggest `--allow bash`, but only you can grant it.

**Allowed, but think twice**: anything that runs code from the working directory or from its
arguments. Examples: `git` (hooks, `core.sshCommand`, aliases), `make`, `npm`, `docker run`,
`kubectl exec`, `ssh` with a remote command. These could pass the secret to code the caller
controls. If you need them, use *Ask me each time* so you see every command.

## Recipes

**GitHub CLI**

```bash
cloakroom ask GH_TOKEN --allow gh --purpose "triage PRs" --wait
cloakroom run -e GH_TOKEN -- gh pr list --search "review-requested:@me"
```

**Jenkins (basic auth with an API token)**

```bash
cloakroom ask JENKINS_TOKEN --allow curl --purpose "check build status" --wait
cloakroom run -- curl -sS -u "myuser:{{JENKINS_TOKEN}}" https://ci.example.com/whoAmI/api/json
```

**Bearer token API, keeping the token out of `ps`**: check in `API_AUTH` as the full header line
`Authorization: Bearer …`, then:

```bash
cloakroom run -- curl -sS -H @{{file:API_AUTH}} https://api.example.com/v1/me
```

**AWS**

```bash
cloakroom run -e AWS_ACCESS_KEY_ID=AWS_KEY_ID -e AWS_SECRET_ACCESS_KEY=AWS_SECRET -- aws sts get-caller-identity
```

**PostgreSQL**

```bash
cloakroom run -e PGPASSWORD=DB_PASS -- psql -h db.example.com -U app -c 'select 1'
```

**Docker registry**

```bash
cloakroom run --stdin REGISTRY_PASS -- docker login -u me --password-stdin registry.example.com
```

## Approval mode and use limits

- **Automatic** (default): allowed programs may use the secret until it expires.
- **Ask me each time**: each run raises an approval card on the page and a desktop notification,
  showing the exact command, resolved program path and working directory. The run blocks until
  you click Approve or Deny; after 2 minutes with no answer it is denied.
- **Max uses**: the secret is wiped after N runs. Use 1 for one-shot codes.

## Running the broker

The CLI and the MCP server start the broker automatically on first use. It runs in the
background, logs to `~/.local/state/cloakroom/broker.log`, and lives until `cloakroom stop`, the
page's *Close the cloakroom* button, or logout.

To watch it live, run it yourself in a terminal before anything else starts it:

```bash
cloakroom serve
```

Run `cloakroom status` to see the PID, uptime and which hardening was applied.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `not checked in: NAME` (exit 125) | Check it in, or run the suggested `cloakroom ask` command. |
| `NAME may only be used by: …` | The program isn't on that secret's allowlist, or resolves to a different path (a wrapper or another install). Check it in again with the right program. |
| `'bash' … is restricted` on check-in | Allow the real tool instead of a shell wrapper, or tick *Allow restricted programs* if you mean it. |
| `refusing to inject into environment variable` | You targeted `PATH`, `LD_*`, `PYTHON*` or similar. |
| `the user denied this command` | Denied on the page, or nobody answered within 2 minutes. |
| Page says *The cloakroom door is locked* | Login links are single-use and expire after 2 minutes. Run `cloakroom open`. |
| `cloakroom open` can't open a browser | No `xdg-open` in that environment. Run `cloakroom serve` in a desktop terminal. |
| Output shows `***REDACTED***` unexpectedly | Something in the output matched the secret or one of its encodings. That's working as intended. |
| `{{file:NAME}}` works once, then the program errors | Pipes can only be read once; the program re-opened the path. Use `-e` or `--stdin`. |
| Exit 124 | Hit `--timeout` (default 120s, maximum 3600s). |

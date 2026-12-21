# Security

## Goal

Let an AI agent **use** a credential without the value ever entering the agent's context: its
prompt, its tool results, its transcript, or anything it can print.

The adversary in this model is **the agent itself**, which may be confused, prompt-injected, or
simply careless. It can run arbitrary commands as your user and can call every Cloakroom operation.

## What Cloakroom guarantees

Assuming the agent only interacts through ordinary commands and Cloakroom's interfaces:

1. **No interface returns a value.** No socket operation, MCP tool or HTTP endpoint returns a
   secret. The page never displays one after check-in.
2. **Values reach only the programs you named.** A run is allowed only if the program's real path
   matches the allowlist fixed at check-in. Path tricks (a fake `gh` earlier on `PATH`, symlinks)
   don't match.
3. **Programs that would simply print the value are refused unless you override.** Shells,
   launchers, interpreters and text-munging tools are refused at check-in. You can override
   this per secret, but only on the page (no socket, CLI or MCP path can set it). Each use of an
   overridden program then needs your approval, unless you opt out of that too.
4. **Code injection through the environment is stripped**: `LD_*`, `DYLD_*`, `PYTHON*`,
   `BASH_ENV`, `ENV`, `NODE_OPTIONS`, `PERL5*`, `RUBY*`, `GIT_SSH*`, `GIT_CONFIG_*`, `GIT_ASKPASS`,
   pagers and editors are removed from the child's environment and cannot be injection targets.
5. **Output is redacted.** The literal value and its reversed, hex, URL-encoded, JSON-escaped and
   base64 (standard and URL-safe, at every byte alignment) forms are replaced with
   `***REDACTED***`. The redaction count is reported and logged.
6. **The broker's memory is off-limits to your other processes.** `PR_SET_DUMPABLE=0` blocks
   ptrace and `/proc/<pid>/mem`, core dumps are disabled, and value buffers are `mlock`ed where
   possible (to stay out of swap) and overwritten with zeros when wiped.
7. **Other local users are shut out.** The socket sits in a `0700` directory with mode `0600`,
   and the peer uid is checked with `SO_PEERCRED`.
8. **The web page resists local web attacks.** It binds to `127.0.0.1` only, on a random port.
   Login links carry a single-use 2-minute nonce handed directly to `xdg-open` (never returned
   to callers). Sessions use an HttpOnly SameSite=Strict cookie. The `Host` check defeats DNS
   rebinding, the `Origin` check defeats CSRF, and a strict CSP blocks external resources.
9. **Nothing is written to disk.** Values never touch the filesystem. The log and ledger hold
   names and commands only; commands are shown with placeholders, and are redacted as well.

## What Cloakroom does not guarantee

Be clear-eyed about these:

- **Same-user process inspection.** While an allowed program runs, the value is in its
  environment (`/proc/<pid>/environ`), its arguments (`/proc/<pid>/cmdline`, for `{{NAME}}`), or a
  pipe (`/proc/<pid>/fd`). A process running as you can read those during that window.
  `{{file:NAME}}` and `--stdin` narrow the window; nothing closes it without OS-level sandboxing.
- **Allowed programs that run caller-controlled code.** If you allow `git`, `make`, `npm`,
  `docker`, `kubectl exec`, `ssh` and the like, the caller can route the value into code it
  controls (hooks, Makefiles, containers, remote shells) and print it in a form redaction does
  not recognise. Allow narrow tools, or use *Ask me each time*.
- **Exfiltration through allowed programs.** `curl` is allowed to send the value to whatever URL
  it is given. Cloakroom keeps the value out of the agent's context; it does not police where
  allowed programs send it. Use *Ask me each time* for high-value secrets so you can see each
  destination.
- **Overridden restricted programs.** If you allowlist `bash`, `python3` and the like, the
  caller can print the value in any form. With per-use approval on (the default), you are the
  control: read each command before approving it. With it off, assume the agent can see the value.
- **Arbitrary transformations.** Redaction catches common encodings, not encryption, hashing,
  splitting or bespoke encodings performed by an allowed program.
- **Root or kernel compromise.** Out of scope.
- **Python's own copies.** Python may hold short-lived copies of a value (e.g. while building
  redaction patterns or decoding the HTTP body) outside the locked buffer. These are released
  promptly but not zeroed.
- **Browser and clipboard.** Whatever your browser, password manager or clipboard history
  retains is outside Cloakroom's control.

## Recommended practice

- Prefer short-lived, narrowly scoped tokens (fine-grained PATs, read-only API tokens).
- Use the shortest expiry that fits the task, and `forget` when done.
- Use *Ask me each time* for anything that can write, deploy, or reach the internet.
- Prefer `-e`, `--stdin` or `{{file:NAME}}` over inline `{{NAME}}`.
- Review the ledger (`cloakroom log` or the page) after a session.

## Reporting a vulnerability

Please open a private security advisory on GitHub
(**Security → Report a vulnerability** on this repository) rather than a public issue. Include
the version (`cloakroom --version`), your OS and Python version, and steps to reproduce.

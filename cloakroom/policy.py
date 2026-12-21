"""What may touch a secret: allowlisted executables and a scrubbed environment."""

from __future__ import annotations

import os
import re
import shutil

# UPPERCASE only, so {{NAME}} placeholders never collide with template syntax
# like Go's {{end}} or {{.title}}.
NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")

# Programs that can run arbitrary code or trivially reprint their input or
# environment. Allowlisting any of these would let the caller read the secret,
# so they are refused outright.
DENIED_BASENAMES = {
    # shells and launchers
    "sh", "bash", "zsh", "dash", "ksh", "mksh", "fish", "csh", "tcsh", "busybox",
    "env", "printenv", "xargs", "nohup", "timeout", "nice", "setsid", "stdbuf",
    "script", "expect", "watch", "parallel", "sudo", "su", "doas", "pkexec",
    "make", "just",
    # interpreters
    "python", "perl", "ruby", "node", "nodejs", "deno", "bun", "php", "lua",
    "luajit", "tclsh", "wish", "R", "Rscript", "julia", "osascript", "pwsh",
    "gawk", "awk", "mawk", "nawk", "sed", "jq", "yq", "gdb", "lldb",
    "strace", "ltrace",
    # text munging that would reprint stdin / files
    "cat", "tac", "rev", "tee", "head", "tail", "cut", "tr", "od", "xxd", "hexdump",
    "base64", "base32", "basenc", "dd", "strings", "fold", "paste", "sort", "uniq",
    "less", "more", "vi", "vim", "nvim", "nano", "emacs", "echo", "printf",
}
DENIED_RE = re.compile(r"^(python|perl|ruby|php|lua|node)[0-9.]*$")

# Variables that let a caller inject code into an otherwise-safe program.
SCRUB_EXACT = {
    "BASH_ENV", "ENV", "PROMPT_COMMAND", "NODE_OPTIONS", "PERL5OPT", "PERL5LIB",
    "RUBYOPT", "RUBYLIB", "GCONV_PATH", "MALLOC_CHECK_", "HOSTALIASES",
    "GIT_SSH", "GIT_SSH_COMMAND", "GIT_EXEC_PATH", "GIT_ASKPASS", "SSH_ASKPASS",
    "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
    "GIT_EXTERNAL_DIFF", "GIT_PAGER", "PAGER", "EDITOR", "VISUAL",
    "CURL_HOME",
}
SCRUB_PREFIXES = ("LD_", "DYLD_", "PYTHON", "GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")


class PolicyError(Exception):
    pass


def valid_name(name: str) -> bool:
    return bool(NAME_RE.match(name or ""))


def is_denied(path: str) -> bool:
    base = os.path.basename(path)
    return base in DENIED_BASENAMES or bool(DENIED_RE.match(base))


def resolve(program: str, path_env: str | None = None) -> str:
    """Absolute, symlink-free path of `program`, looked up on `path_env`."""
    if os.sep in program:
        found = program if os.access(program, os.X_OK) else None
    else:
        found = shutil.which(program, path=path_env if path_env is not None else os.environ.get("PATH"))
    if not found:
        raise PolicyError(f"'{program}' not found on PATH")
    real = os.path.realpath(found)
    if not os.path.isfile(real):
        raise PolicyError(f"'{program}' is not a regular file")
    return real


class RestrictedError(PolicyError):
    """A restricted program was listed without the user's explicit override."""


def resolve_allowlist(entries: list[str], allow_restricted: bool = False) -> tuple[list[str], list[str]]:
    """Turn what the user typed ('gh', 'curl') into vetted absolute paths.

    Returns (allowed, restricted): `restricted` is the subset that is normally
    refused (shells, interpreters, text tools) and was let through only because
    the user ticked the override on the check-in page."""
    out: list[str] = []
    restricted: list[str] = []
    for raw in entries:
        entry = raw.strip()
        if not entry:
            continue
        real = resolve(entry)
        if is_denied(entry) or is_denied(real):
            if not allow_restricted:
                raise RestrictedError(
                    f"'{entry}' ({real}) is restricted: it can run arbitrary code or reprint "
                    "its input, so it could expose the secret. Allow a specific tool instead, "
                    "or tick 'Allow restricted programs' to override."
                )
            if real not in restricted:
                restricted.append(real)
        if real not in out:
            out.append(real)
    if not out:
        raise PolicyError("allow at least one program")
    return out, restricted


def scrub_env(env: dict[str, str]) -> dict[str, str]:
    return {
        k: v
        for k, v in env.items()
        if k not in SCRUB_EXACT and not k.startswith(SCRUB_PREFIXES)
    }

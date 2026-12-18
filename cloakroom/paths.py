from __future__ import annotations

import os


def runtime_dir() -> str:
    base = os.environ.get("CLOAKROOM_RUNTIME_DIR")
    if not base:
        xdg = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/cloakroom-{os.getuid()}"
        base = os.path.join(xdg, "cloakroom")
    return base


def socket_path() -> str:
    return os.path.join(runtime_dir(), "broker.sock")


def log_path() -> str:
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(state, "cloakroom", "broker.log")


def ensure_private_dir(path: str) -> None:
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.stat(path)
    if st.st_uid != os.getuid():
        raise SystemExit(f"cloakroom: {path} is not owned by you; refusing to use it")
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)

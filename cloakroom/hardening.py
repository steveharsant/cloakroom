"""Best-effort process hardening and in-memory secret storage (Linux)."""

from __future__ import annotations

import ctypes
import ctypes.util
import os

_libc = None
try:
    _libc = ctypes.CDLL(ctypes.util.find_library("c") or None, use_errno=True)
except OSError:
    pass

PR_SET_DUMPABLE = 4


def harden_process() -> list[str]:
    """Stop same-user processes from ptrace-ing us or reading /proc/<pid>/mem,
    and disable core dumps. Returns a list of what was applied."""
    applied = []
    if _libc is not None:
        try:
            if _libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0:
                applied.append("non-dumpable (no ptrace, no /proc/pid/mem)")
        except AttributeError:
            pass
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        applied.append("core dumps off")
    except (ImportError, ValueError, OSError):
        pass
    os.umask(0o077)
    return applied


class SecretBytes:
    """A mutable buffer that is mlock()ed where possible and wiped on clear().

    Python can still leave transient copies (e.g. while encoding for redaction),
    so this lowers exposure rather than eliminating it."""

    __slots__ = ("_buf", "_locked")

    def __init__(self, data: bytes | bytearray):
        self._buf = bytearray(data)
        self._locked = False
        if _libc is not None and self._buf:
            try:
                addr = ctypes.addressof((ctypes.c_char * len(self._buf)).from_buffer(self._buf))
                self._locked = _libc.mlock(ctypes.c_void_p(addr), ctypes.c_size_t(len(self._buf))) == 0
            except (AttributeError, ValueError, TypeError):
                pass

    def get(self) -> bytes:
        return bytes(self._buf)

    def __len__(self) -> int:
        return len(self._buf)

    def clear(self) -> None:
        for i in range(len(self._buf)):
            self._buf[i] = 0
        self._buf = bytearray()

    def __repr__(self) -> str:  # never print the value by accident
        return "SecretBytes(***)"

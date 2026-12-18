"""Talks to the broker over its Unix socket, starting it if needed."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time

from . import paths


class ClientError(Exception):
    pass


def _connect(path: str) -> socket.socket:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(path)
    return s


def start_broker() -> None:
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ)
    env["PYTHONPATH"] = pkg_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    subprocess.Popen(
        [sys.executable, "-m", "cloakroom", "serve", "--log-file", "--no-open"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True, cwd="/",
    )
    deadline = time.time() + 8
    while time.time() < deadline:
        try:
            _connect(paths.socket_path()).close()
            return
        except OSError:
            time.sleep(0.1)
    raise ClientError(f"broker did not start; see {paths.log_path()}")


def call(msg: dict, autostart: bool = True) -> dict:
    path = paths.socket_path()
    try:
        s = _connect(path)
    except OSError:
        if not autostart:
            raise ClientError("cloakroom is not running") from None
        start_broker()
        s = _connect(path)
    with s:
        s.sendall(json.dumps(msg).encode() + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    if not buf:
        raise ClientError("broker closed the connection")
    resp = json.loads(buf)
    if not resp.get("ok"):
        raise ClientError(resp.get("error", "unknown error"))
    return resp

# SPDX-License-Identifier: GPL-3.0-or-later
"""Whom does a program want to reach? It runs where every name leads back to this computer, and the names that
it asks for are written down. Nothing gets out."""

import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

AT, HOME = "127.0.0.53", b"\x7f\0\0\x09"


def reached(program, env=None, wait=2):
    """the names that it asks for until it has ended, and `wait` s longer"""
    with tempfile.NamedTemporaryFile("r") as said:
        alone = [
            "unshare",
            "--map-root-user",
            "--net",
            "--mount",
            sys.executable,
            __file__,
            said.name,
            str(wait),
        ]
        subprocess.run([*alone, *program], env=env, check=True)
        return set(json.loads(said.read()))


def answer(asked, names):
    """a name server that knows only one address"""
    at, parts = 12, []
    while asked[at]:
        parts.append(asked[at + 1 : at + 1 + asked[at]].decode())
        at += asked[at] + 1
    names.append(".".join(parts))
    question, [kind] = asked[12 : at + 5], struct.unpack(">H", asked[at + 1 : at + 3])
    found = b"\xc0\x0c\0\x01\0\x01\0\0\0\x05\0\x04" + HOME if kind == 1 else b""
    return asked[:2] + b"\x81\x80\0\x01" + struct.pack(">H", bool(found)) + b"\0\0\0\0" + question + found


def main(said, wait, *program):
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    where = Path("/etc/resolv.conf").resolve()
    if where.is_relative_to("/run"):
        subprocess.run(["mount", "-t", "tmpfs", "none", where.parent], check=True)
        where.write_text(f"nameserver {AT}\n")
    else:
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write(f"nameserver {AT}\n")
        subprocess.run(["mount", "--bind", f.name, where], check=True)
    line, names = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), []
    line.bind((AT, 53))

    def serve():
        while True:
            asked, who = line.recvfrom(4096)
            line.sendto(answer(asked, names), who)

    threading.Thread(target=serve, daemon=True).start()
    ended = subprocess.run(program).returncode
    time.sleep(float(wait))
    Path(said).write_text(json.dumps(names))
    sys.stdout.flush()
    os._exit(ended)


if __name__ == "__main__":
    main(*sys.argv[1:])

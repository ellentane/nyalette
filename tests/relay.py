# SPDX-License-Identifier: GPL-3.0-or-later
"""What a throwaway Krita needs from out here, where the network and your sign-in are: codex, and an image
model if codex knows one on this computer. Their other ends in there are bin/codex and bin/with-pictures."""

import contextlib
import json
import os
import socket
import subprocess
import tempfile
import threading
import tomllib
import urllib.parse
from pathlib import Path

import sandbox

ENV = {"PATH": f"{sandbox.REPO}/tests/bin:/usr/bin:/bin"}  # for the Krita that uses it
STARTS = ["app-server"], ["app-server", "--disable", "plugins"]  # nothing else is started for it


def image_model(source, env=os.environ):
    """where the pictures for a painting come from, as (host, port), if that is on this computer. source: the
    worker's own way to find out"""
    file = Path(env.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    url = urllib.parse.urlsplit(source({}, tomllib.loads(file.read_text()))[0] if file.exists() else "")
    here = url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")
    return (url.hostname, url.port or 80) if here else None


def join(a, b):
    """whatever one end says, the other one hears, until one of them hangs up"""

    def pass_on(a, b):
        with contextlib.suppress(OSError):
            while data := a.recv(1 << 16):
                b.sendall(data)
        for end in (a, b):
            with contextlib.suppress(OSError):
                end.shutdown(socket.SHUT_RDWR)

    for ends in ((a, b), (b, a)):
        threading.Thread(target=pass_on, args=ends, daemon=True).start()


class Relay:
    def __init__(self, home, program="codex", env=None, pictures=None):
        """home: the home folder of that Krita. env: more for codex, like a CODEX_HOME for tests. pictures:
        host and port of an image model"""
        self.program, self.env = program, os.environ | (env or {})
        self.empty = tempfile.TemporaryDirectory(prefix="codex-")
        self.running, self.started, self.pictures = [], [], pictures
        self.lines = [self._listen(home / "codex", self._codex)]
        if pictures:
            self.lines.append(self._listen(home / "pictures", self._pictures))

    def _listen(self, file, answer):
        line = socket.socket(socket.AF_UNIX)
        line.bind(str(file))
        line.listen()

        def serve():
            with contextlib.suppress(OSError):  # it has been closed
                while True:
                    answer(line.accept()[0])

        threading.Thread(target=serve, daemon=True).start()
        return line

    def _codex(self, there):
        with there:
            line = b""
            while not line.endswith(b"\n") and (byte := there.recv(1)):  # what follows is for codex
                line += byte
            options = json.loads(line or "[]")
            if options in STARTS:
                self.started.append(options)
                command = [self.program, *options]
                p = subprocess.Popen(command, stdin=there, stdout=there, cwd=self.empty.name, env=self.env)
                self.running.append(p)

    def _pictures(self, there):
        try:
            model = socket.create_connection(self.pictures, 10)
        except OSError:
            there.close()  # which is what in there looks as if nobody was at home
            return
        model.settimeout(None)
        join(there, model)

    def close(self):
        for line in self.lines:
            line.shutdown(socket.SHUT_RDWR)
            line.close()
        for p in self.running:
            try:
                p.wait(2)  # it ends when the worker has hung up
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        self.empty.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

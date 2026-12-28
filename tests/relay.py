# SPDX-License-Identifier: GPL-3.0-or-later
"""codex for a throwaway Krita. It runs out here, where the network and your sign-in are. Its other end in
there is bin/codex."""

import os
import socket
import subprocess
import tempfile
import threading

import sandbox

ENV = {"PATH": f"{sandbox.REPO}/tests/bin:/usr/bin:/bin"}  # for the Krita that uses it


class Relay:
    def __init__(self, home, program="codex", env=None):
        """home: the home folder of that Krita. env: more for codex, like a CODEX_HOME for tests"""
        self.command, self.env = [program, "app-server"], os.environ | (env or {})
        self.empty = tempfile.TemporaryDirectory(prefix="codex-")
        self.running = []
        self.line = socket.socket(socket.AF_UNIX)
        self.line.bind(str(home / "codex"))
        self.line.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                there, _ = self.line.accept()
            except OSError:
                return
            with there:
                self.running.append(
                    subprocess.Popen(
                        self.command, stdin=there, stdout=there, cwd=self.empty.name, env=self.env
                    )
                )

    def close(self):
        self.line.shutdown(socket.SHUT_RDWR)
        self.line.close()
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

# SPDX-License-Identifier: GPL-3.0-or-later
"""What a throwaway Krita needs from out here, where the network and your sign-in are: codex and claude, and
an image model if there is one on this computer. Their other ends in there are bin/assistant and
bin/with-pictures."""

import contextlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import urllib.parse

import sandbox

STARTS = ["app-server"], ["app-server", "--disable", "plugins"]  # nothing else is started for codex


def on_this_computer(address):
    """host and port, or nothing if it is somewhere else"""
    url = urllib.parse.urlsplit(address)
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


def for_claude(options):
    """is it how Kriter starts it? Only the rules, the shape of answers, the model and the effort are free"""
    from kriter_worker import claude  # not above, because bin/with-pictures has only the Python of the system

    free = "--system-prompt", "--json-schema", "--model", "--effort"
    try:
        rules, shape, model, effort = (options[options.index(x) + 1] for x in free)
        return options == claude.options(rules, json.loads(shape), model, effort)
    except (ValueError, IndexError):
        return False


class Relay:
    def __init__(self, home, env=None, pictures=None):
        """home: the home folder of that Krita. env: more for the assistants, like a CODEX_HOME for tests.
        pictures: host and port of an image model"""
        self.env = os.environ | (env or {})
        self.empty = tempfile.TemporaryDirectory(prefix="codex-")
        self.running, self.started, self.pictures = [], [], pictures
        self.lines, there = [], home / ".local/bin"
        there.mkdir(parents=True, exist_ok=True)
        for name, start in (("codex", self._codex), ("claude", self._claude)):
            if shutil.which(name):  # in there it is only found if there is one out here
                (there / name).unlink(missing_ok=True)
                (there / name).symlink_to(sandbox.REPO / "tests/bin/assistant")
                self.lines.append(self._listen(home / name, self._first(start)))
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

    def _first(self, start):
        """the first line says how it is started. What follows is for the assistant"""

        def answer(there):
            line = b""
            while not line.endswith(b"\n") and (byte := there.recv(1)):
                line += byte
            with there:
                start(there, json.loads(line or "[]"))

        return answer

    def _run(self, *command, **how):
        self.started.append(list(command))
        self.running.append(subprocess.Popen(command, **how))
        return self.running[-1]

    def _codex(self, there, options):
        if options in STARTS:
            self._run("codex", *options, stdin=there, stdout=there, cwd=self.empty.name, env=self.env)

    def _claude(self, there, options):
        from kriter_worker import claude

        if not for_claude(options):
            return
        # pipes of its own: it switches its ends to not waiting, and at the shared one we have to wait
        how = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "cwd": claude.FOLDER, "bufsize": 0}
        line, p = there.dup(), self._run("claude", *options, env=self.env | claude.QUIET, **how)

        def hear():
            """when nobody in there listens any more, it would still think its answer through"""
            with contextlib.suppress(OSError):
                while data := line.recv(1 << 16):
                    p.stdin.write(data)
            p.terminate()

        def say():
            with line, contextlib.suppress(OSError):
                while data := p.stdout.read(1 << 16):
                    line.sendall(data)
                line.shutdown(socket.SHUT_RDWR)

        for f in (hear, say):
            threading.Thread(target=f, daemon=True).start()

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

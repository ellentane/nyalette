# SPDX-License-Identifier: GPL-3.0-or-later
"""What a throwaway Krita needs from out here, where the network and your sign-in are: codex and claude, and
for paintings agy or an image model on this computer. Their other ends in there are bin/assistant, bin/agy and
bin/with-pictures."""

import base64
import contextlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import urllib.parse
from pathlib import Path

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
    """is it how Nyalette starts it? Only the rules, the shape of answers, the model and effort are free"""
    # not above, because bin/with-pictures has only the Python of the system
    from nyalette_worker import claude

    free = "--system-prompt", "--json-schema", "--model", "--effort"
    try:
        rules, shape, model, effort = (options[options.index(x) + 1] for x in free)
        return options == claude.options(rules, json.loads(shape), model, effort)
    except (ValueError, IndexError):
        return False


def for_agy(asked):
    """the words, the shape and the model, if Nyalette starts it like this. Nothing else is free, only the
    canvas"""
    from nyalette_worker import gemini

    try:
        want, model = asked["wanted"]["overwrite"], gemini.MODEL if "--model" in asked["options"] else ""
        shape = tuple(int(x) for x in want["AspectRatio"].split(":"))
        if asked["options"] == gemini.options(Path(asked["folder"]), model) and shape in gemini.SHAPES:
            return str(want["Prompt"]), shape, model
    except (KeyError, TypeError, ValueError):
        pass
    return None


class Relay:
    def __init__(self, home, env=None, pictures=None, gemini=False):
        """home: the home folder of that Krita. env: more for the assistants, like a CODEX_HOME for tests.
        pictures: host and port of an image model. gemini: whether it may be asked, with your sign-in"""
        self.env = os.environ | (env or {})
        self.empty = tempfile.TemporaryDirectory(prefix="codex-")
        self.running, self.started, self.pictures, self.making = [], [], pictures, []
        self.lines, there = [], home / ".local/bin"
        there.mkdir(parents=True, exist_ok=True)
        for name, start in (("codex", self._codex), ("claude", self._claude)):
            if shutil.which(name):  # in there it is only found if there is one out here
                (there / name).unlink(missing_ok=True)
                (there / name).symlink_to(sandbox.REPO / "tests/bin/assistant")
                self.lines.append(self._listen(home / name, self._first(start)))
        if pictures:
            self.lines.append(self._listen(home / "pictures", self._pictures))
        if gemini:
            (there / "agy").unlink(missing_ok=True)
            (there / "agy").symlink_to(sandbox.REPO / "tests/bin/agy")
            self.lines.append(self._listen(home / "agy", self._first(self._agy)))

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
        from nyalette_worker import claude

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

    def _agy(self, there, asked):
        from nyalette_worker.gemini import Gemini

        if not (wanted := for_agy(asked)):
            return
        words, shape, model = wanted
        with there.makefile("rb") as f:
            canvas = f.read(asked["size"])
        line, gone = there.dup(), threading.Event()

        def wait():
            """when nobody in there listens any more"""
            with contextlib.suppress(OSError):
                line.recv(1)
            gone.set()

        def make():
            with line, tempfile.TemporaryDirectory(prefix="agy-") as folder, contextlib.suppress(Exception):
                gemini = Gemini(Path(folder) / "pictures")
                picture, why = gemini.ask(words, shape, canvas, gone, model)
                said = {"picture": base64.b64encode(picture).decode()} if picture else {"why": why}
                line.sendall(json.dumps(said).encode())
                line.shutdown(socket.SHUT_RDWR)

        self.started.append(["agy", *asked["options"]])
        self.making.append(threading.Thread(target=make, daemon=True))
        self.making[-1].start()
        threading.Thread(target=wait, daemon=True).start()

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
        for t in self.making:
            t.join(3)  # or agy goes on, and what was asked for stays in the list of your conversations
        self.empty.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

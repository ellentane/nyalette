# SPDX-License-Identifier: GPL-3.0-or-later
"""What Nyalette thinks with: a program that you have installed and signed in to, like codex or claude. Each
has a module of its own. Here is what they have in common: both sides write one JSON message per line, and
whatever goes wrong is told in a sentence.
"""

import contextlib
import json
import os
import queue
import subprocess
import tempfile
import threading

from .talk import Stopped, Unable

EFFORT = "medium"
LIMIT = 240  # seconds for one answer; the longest one that was any good took 57

OURS = "PYTHONPATH", "NYALETTE_FOLDER"  # what only the worker needs to know

QUOTA = "Your quota for {name} is used up. It says: {text}"
BUSY = "The model has too much to do right now. Send it again in a minute."
NO_MODEL = "{name} can't use the model {model} with your account."
TOO_LONG = "The model took too long, so I stopped it. Try a smaller step."
DIED = "{name} ended by itself. Send it again to start over."
OTHER = "{name} had a problem: {text}"


class Line:
    """the pipe to one running program, with one JSON message per line in both directions"""

    def __init__(self, command, folder, env=None, errors=None):
        self.process = subprocess.Popen(
            command,
            cwd=folder,
            env={k: v for k, v in os.environ.items() if k not in OURS} | (env or {}),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
        )
        self.coming = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            with contextlib.suppress(ValueError):
                self.coming.put(json.loads(line))
        self.coming.put(None)

    def send(self, **message):
        # if the program is gone, the end of what it says tells
        with contextlib.suppress(OSError, ValueError):
            self.process.stdin.write(json.dumps(message).encode() + b"\n")
            self.process.stdin.flush()

    def close(self):
        """ends it, also in the middle of an answer"""
        end = threading.Timer(1, self.process.kill)  # if it hangs, even closing the pipe can take forever
        end.start()
        self.hang_up()
        self.process.wait()
        end.cancel()

    def hang_up(self):
        with contextlib.suppress(OSError):
            self.process.stdin.close()


class Pipe(Line):
    """the same to a program that works on alone when nobody listens any more, so it has to be told"""

    def __init__(self, command, folder, env=None):
        self.errors = tempfile.TemporaryFile()  # noqa: SIM115
        super().__init__(command, folder, env, self.errors)

    def complaints(self):
        """what it has said beside the messages"""
        self.errors.seek(0)
        return self.errors.read(2000).decode(errors="replace").strip()

    def hang_up(self):
        self.process.terminate()
        super().hang_up()


class Assistant:
    """begin(rules, shape, model, effort) starts a conversation in which nothing of an earlier one is known,
    and ask(text, pictures, words) goes on with it. shape: a JSON schema that every answer has to fit.
    pictures: [(what it shows, a PNG)]. words(so far) is called while the model writes"""

    name = ""  # for people
    setting = ""  # where another model of it stands in Nyalette's settings

    def __init__(self):
        self.line = self.first = None  # first: the one that this one is beside
        self.model = self.effort = ""
        self.settings = {}  # what stands in its own settings, as far as Nyalette can use it
        self.calls, self.tokens = 0, {}  # for the last answer
        self.stopped = threading.Event()
        self.beside = []  # the conversations next to this one

    def open(self):
        """what takes a moment, while somebody is still typing"""

    def done(self):
        """this conversation is over"""
        if self.first is not None:  # then no other one follows
            self._end(self.line)

    def aside(self):
        """another one like this, for a conversation next to it. Whatever stops this one stops that, too"""
        other = self._another()
        other.stopped, other.first = self.stopped, self
        self.beside.append(other)
        return other

    def close(self):
        """ends this conversation at once, from any thread"""
        self._end(self.line)

    def _another(self):
        return type(self)()

    def _anew(self):
        """before a conversation begins"""
        if self.first is None:
            self.stopped, self.beside = threading.Event(), []
        elif self.stopped.is_set():
            raise Stopped

    @property
    def used(self):
        """for the log"""
        return {"model": self.model, "effort": self.effort, "calls": self.calls, "tokens": self.tokens}

    def stop(self):
        """ends whatever is going on, from any thread. The next conversation starts a new program"""
        self.stopped.set()
        for x in (self, *self.beside):
            x._end(x.line)

    def _end(self, line):
        if line:
            if self.line is line:
                self.line = None
            line.close()

    def _hear(self, line):
        """the next message, or {} if there is none for a moment"""
        try:
            message = line.coming.get(timeout=0.25)
        except queue.Empty:
            message = {}
        if self.stopped.is_set():
            raise Stopped
        if message is None:
            self._end(line)
            raise Unable(self._died(line))
        return message

    def _died(self, line):
        return DIED.format(name=self.name)

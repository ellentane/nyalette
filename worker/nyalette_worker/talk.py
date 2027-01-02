# SPDX-License-Identifier: GPL-3.0-or-later
"""Speaks with Krita: one JSON object per line, in on the standard input, out on the standard output.

Krita asks for something, and while the worker is on it, the worker sends orders for the hidden copy and waits
for each answer. A person can stop it at any time.
"""

import ctypes
import functools
import json
import os
import queue
import shutil
import sys
import threading
import traceback
from contextlib import contextmanager
from pathlib import Path


class Stopped(Exception):
    """somebody pressed Stop, or closed the drawing"""


class Sorry(Exception):
    """something that a person has to know, in words made for them"""


class Unable(Sorry):
    """there is no answer, and that isn't because of the question. Another assistant may have one"""


class Refused(Exception):
    """an order that Krita couldn't carry out; the text says why"""


def from_threads(tell):
    """Krita.tell for the threads that a job starts, so that it still counts as the job's"""
    number = getattr(threading.current_thread(), "number", None)
    return tell if number is None else functools.partial(tell, job=number)


def give_back():
    """What a job has worked with is free when it is over, but the C library keeps it for the next one. After
    112 edits that were 1.8 GB, of which 133 MB were in use"""
    trim = getattr(ctypes.CDLL(None), "malloc_trim", None)  # not every C library has it
    if trim:
        trim(0)


class Job(threading.Thread):
    """one thing that Krita has asked for"""

    def __init__(self, krita, do, message):
        super().__init__(daemon=True)
        self.number = message.pop("job", None)  # every answer carries it, so that Krita can tell a late one
        self.krita, self.what, self.message = krita, do, message
        self.answers = queue.Queue()
        self.stopped = threading.Event()

    def run(self):
        tell = self.krita.tell
        try:
            self.what(self.krita, self.message)
        except Stopped:
            tell("stopped")
        except Unable as e:
            tell("sorry", why=str(e), unable=True)
        except (Sorry, Refused) as e:
            tell("sorry", why=str(e))
        except Exception as e:
            traceback.print_exc()
            why = "Something in Nyalette went wrong. Your drawing is as it was."
            tell("sorry", why=why, error=repr(e))
        finally:
            give_back()


class Krita:
    def __init__(self, coming=None, going=None):
        if going is None:
            # whatever a library prints must not end up between the messages
            going = os.fdopen(os.dup(1), "w", encoding="utf-8")
            os.dup2(2, 1)
        self.coming, self.going = coming or sys.stdin, going
        self.folder = Path(os.environ.get("NYALETTE_FOLDER", "/nonexistent"))
        self.at_stop = []  # functions that end what is going on right now
        self.at_end = []  # functions that end what would outlive this program
        self.writing = threading.Lock()
        self.orders = 0
        self.job = None

    # ---- to Krita
    def tell(self, what, **details):
        job = getattr(threading.current_thread(), "number", None)
        if job is not None:
            details["job"] = job
        with self.writing:
            self.going.write(json.dumps({"what": what, **details}) + "\n")
            self.going.flush()

    def do(self, order, **details):
        """an order for the hidden copy; returns what Krita answers"""
        self.check()
        self.orders += 1
        n = self.orders
        self.tell("do", n=n, order=order, details=details)
        answer = None
        while not answer or answer["n"] != n:
            answer = threading.current_thread().answers.get()
            self.check()
        if not answer["ok"]:
            raise Refused(answer["why"])
        return answer

    def check(self):
        """raises if somebody pressed Stop"""
        if threading.current_thread().stopped.is_set():
            raise Stopped

    # ---- from Krita
    def serve(self, jobs, beside=()):
        """jobs: what Krita can ask for, as functions of (krita, message). A new one stops the one before.
        beside: the same for what goes on while those come and go. Never returns: when Krita is gone, this
        program ends"""
        for line in self.coming:
            message = json.loads(line)
            do = message.pop("do")
            if do == "did":
                if self.job:
                    self.job.answers.put(message)
            elif do == "stop":
                self.stop()
            elif do in jobs:
                self.stop()
                self.job = Job(self, jobs[do], message)
                self.job.start()
            elif do in beside:
                Job(self, beside[do], message).start()
            else:
                self.tell("sorry", why=f"This worker doesn't know {do!r}. Is it older than the plugin?")
        self.goodbye()

    def stop(self):
        job, self.job = self.job, None
        if job and job.is_alive():
            job.stopped.set()
            job.answers.put(None)
            for f in self.at_stop:
                f()
            job.join(5)  # it may still be computing, and ends when it wants something from Krita

    def goodbye(self):
        """Krita has closed or crashed: leave nothing behind, whatever is going on"""
        for f in self.at_end:
            try:
                f()
            except Exception:
                traceback.print_exc()
        if self.folder.name.startswith("nyalette-"):
            shutil.rmtree(self.folder, ignore_errors=True)
        sys.stderr.flush()
        os._exit(0)


class Steps:
    """tells the person what is going on, line by line"""

    def __init__(self, krita):
        self.krita, self.n = krita, 0

    @contextmanager
    def on(self, text, more=""):
        """a line that gets its tick when the block is over. A block that fails takes its line away"""
        n, self.n = self.n, self.n + 1
        line = {"n": n, "text": text, "more": more}
        self.show(line)
        try:
            yield line
        except BaseException:
            self.back(n)
            raise
        self.show(line, done=True)

    def show(self, line, done=False):
        self.krita.tell("step", **line, done=done)

    def back(self, n):
        self.n = n
        self.krita.tell("steps", n=n)

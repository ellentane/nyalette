# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs a step-by-step function inside Krita's event loop, so that Krita never has to wait for it.

The function is a generator. It yields milliseconds, or something with done(), which says None as long as
it isn't finished. What done() says in the end is what the generator gets back.
"""

import time
import traceback
from contextlib import contextmanager

from PyQt6.QtCore import QObject, QTimer


class Until:
    """a condition that should come true within some seconds; the answer is whether it did"""

    def __init__(self, test, seconds=30.0, every=5):
        self.test, self.end, self.every = test, time.monotonic() + seconds, every

    def done(self):
        if self.test():
            return True
        return False if time.monotonic() > self.end else None


@contextmanager
def otherwise(clean):
    """calls clean() if the block doesn't get to its end, because something failed or the flow was stopped"""
    try:
        yield
    except BaseException:
        clean()
        raise


ALIVE = set()  # Python would throw away a flow that nobody holds, and it would silently never run


class Flow(QObject):
    def __init__(self, steps, failed=None, parent=None):
        """failed(error) is called when the function raises something"""
        super().__init__(parent)
        self.steps, self.failed, self.waiting, self.stopping = steps, failed, None, False
        ALIVE.add(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._go)
        self.timer.start(0)

    @property
    def running(self):
        return self.steps is not None

    def stop(self):
        """ends it where it waits; its own finally blocks still run. A job in the background can't be ended,
        so a flow that waits for one ends right after it"""
        busy = getattr(self.waiting, "job", False) and self.waiting.done() is None
        if busy or getattr(self.steps, "gi_running", False):
            self.stopping = True  # in the second case the function itself has called this
            return
        self.timer.stop()
        steps = self.steps
        self._end()
        if steps:
            steps.close()

    def _end(self):
        self.steps = None
        ALIVE.discard(self)

    def _go(self):
        answer = error = None
        while self.steps:
            if self.waiting:
                try:
                    answer = self.waiting.done()
                except Exception as e:
                    error = e  # the function gets to know it where it waits
                if answer is None and error is None:
                    self.timer.start(getattr(self.waiting, "every", 3))
                    return
                self.waiting = None
                if self.stopping:
                    self.stop()
                    return
            try:
                wait = self.steps.throw(error) if error else self.steps.send(answer)
            except StopIteration:
                self._end()
            except Exception as e:
                self._end()
                traceback.print_exc()
                if self.failed:
                    self.failed(e)
            else:
                answer = error = None
                if self.stopping and not getattr(wait, "job", False):
                    self.stop()
                elif hasattr(wait, "done"):
                    self.waiting = wait
                else:
                    self.timer.start(int(wait or 0))
                    return

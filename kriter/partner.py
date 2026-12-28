# SPDX-License-Identifier: GPL-3.0-or-later
"""The one Kriter that all windows of Krita share. It has the helper and the worker, and does one thing at a
time. Every drawing has a request of its own."""

import time

from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer
from PyQt6.sip import isdeleted

from . import store
from .flow import ALIVE
from .helper import Helper
from .link import Link
from .ontop import OnTop
from .request import Request


class Kriter(QObject):
    def __init__(self):
        super().__init__()
        self.helper, self.link, self.log = Helper(), Link(self), store.Log()
        self.link.said.connect(self._said)
        self.link.broke.connect(self._broke)
        self.requests, self.panels = [], []
        self.busy = None  # the request that the worker is on
        self.jobs = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._look_after)
        self.timer.start(250)
        QCoreApplication.instance().aboutToQuit.connect(self.close)

    def of(self, doc):
        """the request of a drawing"""
        for r in self.requests:
            if r.doc == doc:
                return r
        self.requests.append((Request if self.helper.on else OnTop)(self, doc))
        return self.requests[-1]

    def switch_on(self):
        """the helper again, after a crash. What is going on without it is over; what was said stays"""
        self.helper.switch_on()
        if not self.helper.on:
            return
        old, self.requests = self.requests, []
        for r in old:
            r.stop()  # each of the two does something only in its own state
            r.discard()
            self.of(r.doc).turns = r.turns
        for p in self.panels:
            if not isdeleted(p):
                p.attend(p.request and p.request.doc)

    def ask(self, request, **message):
        self.jobs += 1
        request.job = self.jobs
        self.link.wake()
        request.host = request.new_host(self.link.folder)
        self.link.send("ask", job=self.jobs, **store.settings(), **message)

    def free(self, request, stop=False):
        """the worker has finished with this request, or has to stop"""
        if self.busy is request:
            self.busy = None
            if stop and self.link.open:
                self.link.send("stop")

    def close(self):
        """Krita ends"""
        self.timer.stop()
        end = time.monotonic() + 10
        while store.saving() and time.monotonic() < end:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 20)
        self.helper.finish()
        for r in self.requests:
            r.closed()
        self.link.close()
        for f in list(ALIVE):
            f.stop()

    def _said(self, message):
        # an order from a request that was stopped can still be on its way
        if self.busy and message.get("job") == self.busy.job:
            self.busy.hear(message)

    def _broke(self, why):
        if self.busy:
            self.busy.hear({"what": "sorry", "why": why})

    def _look_after(self):
        for r in list(self.requests):
            if r.open:
                r.look()
            else:
                self.requests.remove(r)
                r.closed()


_one = None


def kriter():
    global _one
    _one = _one or Kriter()
    return _one

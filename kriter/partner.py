# SPDX-License-Identifier: GPL-3.0-or-later
"""The one Kriter that all windows of Krita share. It has the helper and the worker, and does one thing at a
time. Every drawing has a request of its own."""

import os
import subprocess
import time

from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer
from PyQt6.sip import isdeleted

from . import store
from .flow import ALIVE
from .helper import DATA, FOLDER, MISSING, UPDATED, Helper
from .link import Link
from .ontop import OnTop
from .request import Request

BUILD, BUILD_LOG = DATA / "source/helper/build.py", DATA / "log/helper.txt"
PATIENCE = "This takes about a minute. You can go on drawing."
FAILED = f"That didn't work. Perhaps this Krita needs a newer Kriter. What went wrong is in {BUILD_LOG}"
RESTART = "It is ready, but for the Krita that was installed in the meantime. Start Krita again to use it."


class Kriter(QObject):
    def __init__(self):
        super().__init__()
        self.helper, self.link, self.log = Helper(), Link(self), store.Log()
        self.link.said.connect(self._said)
        self.link.broke.connect(self._broke)
        self.requests, self.panels = [], []
        self.busy = None  # the request that the worker is on
        self.jobs = 0
        self.building, self.news = None, ""  # the helper, and what there is to say about that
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
        """the helper again, after a crash or when it has been built"""
        self.helper.switch_on()
        self._use_helper()
        for p in self._panels():
            p.show_request()

    @property
    def can_build(self):
        """doesn't it fit, and does its source code lie here? Not if Kriter is only being tried"""
        return self.helper.why in (MISSING, UPDATED) and BUILD.exists()

    def build(self):
        """the helper for the Krita that is installed now. That goes on even if this one is closed"""
        around = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}  # Krita's own
        BUILD_LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(BUILD_LOG, "w") as log:
            try:
                self.building = subprocess.Popen(
                    [DATA / "env/bin/python", BUILD, FOLDER],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    env=around,
                )
                self.news = PATIENCE
            except OSError as e:
                log.write(f"{e}\n")
                self.news = FAILED

    def ask(self, request, **message):
        self.jobs += 1
        request.job = self.jobs
        self.link.wake()
        request.host = request.new_host(self.link.folder)
        self.link.send("ask", job=self.jobs, **store.settings(), **message)

    def free(self, request, stop=False):
        """the worker has finished with this request, or has to stop"""
        if self.busy is request:
            self.busy, request.job = None, 0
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
        # what a stopped request had still sent can arrive when the next one has already begun
        if self.busy and message.get("job") == self.busy.job:
            self.busy.hear(message)

    def _broke(self, why):
        if self.busy:
            self.busy.hear({"what": "sorry", "why": why})

    def _look_after(self):
        for r in list(self.requests):
            if r.open:
                r.look()
                r.stay_private()
            else:
                self.requests.remove(r)
                r.closed()
        if self.building and self.building.poll() is not None:
            worked, self.building = self.building.returncode == 0, None
            if worked:
                self.switch_on()
            self.news = FAILED if not worked else "" if self.helper.on else RESTART
        self._use_helper()

    def _use_helper(self):
        """a drawing in which something goes on without the helper gets it when that is decided"""
        for r in self.requests if self.helper.on else []:
            if isinstance(r, OnTop) and r.state == "idle" and r.open:
                new = Request(self, r.doc)
                new.turns, new.layer, new.kept_in = r.turns, r.layer, r.kept_in
                self.requests[self.requests.index(r)] = new
                for p in self._panels():
                    if p.request is r:
                        p.attend(r.doc)

    def _panels(self):
        return [p for p in self.panels if not isdeleted(p)]


_one = None


def kriter():
    global _one
    _one = _one or Kriter()
    return _one

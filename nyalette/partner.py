# SPDX-License-Identifier: GPL-3.0-or-later
"""The one Nyalette that all windows of Krita share. It has the helper and the worker, and does one thing at a
time. Every drawing has a request of its own."""

import os
import subprocess
import time

from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer
from PyQt6.sip import isdeleted

from . import assistants, store
from .flow import ALIVE
from .helper import DATA, FOLDER, MISSING, UPDATED, Helper
from .link import Link
from .ontop import OnTop
from .request import Request

BUILD, BUILD_LOG = DATA / "source/helper/build.py", DATA / "log/helper.txt"
PATIENCE = "This takes about a minute. You can go on drawing."
FAILED = f"That didn't work. Perhaps this Krita needs a newer Nyalette. What went wrong is in {BUILD_LOG}"
LATEST = 10  # seconds after Stop. A worker that hasn't come to an end by then hangs
RESTART = "It is ready, but for the Krita that was installed in the meantime. Start Krita again to use it."


class Nyalette(QObject):
    def __init__(self):
        super().__init__()
        self.helper, self.link, self.log = Helper(), Link(self), store.Log()
        self.link.said.connect(self._said)
        self.link.broke.connect(self._broke)
        self.requests, self.panels = [], []
        self.busy, self.asked = None, {}  # the request that the worker is on, and what it was told
        self.jobs, self.ending = 0, {}  # those that you have stopped, and until when they may take for that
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
        """doesn't it fit, and does its source code lie here? Not if Nyalette is only being tried"""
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
        request.job, self.asked = self.jobs, message
        request.thinks = assistants.chosen()
        self.link.wake()
        request.host = request.new_host(self.link.folder)
        who = {"thinks_with": request.thinks, "pictures_from": assistants.pictures_from()}
        self.link.send("ask", job=self.jobs, **store.settings() | who, **message)

    def free(self, request, stop=False):
        """the worker has finished with this request, or has to stop"""
        if self.busy is request:
            if stop and self.link.open:
                self.link.send("stop")
                self.ending[request.job] = time.monotonic() + LATEST
            self.busy, request.job = None, 0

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
        job = message.get("job")
        if message["what"] in ("done", "sorry", "stopped"):
            self.ending.pop(job, None)
        # what a stopped request had still sent can arrive when the next one has already begun
        if self.busy and job == self.busy.job:
            self.ending.clear()  # it is on the next thing already
            self.busy.hear(message)

    def _broke(self, why):
        self.ending.clear()
        if self.busy:
            self.busy.hear({"what": "sorry", "why": why})

    def _replace(self):
        """the worker hangs. If you have already asked for something else, a new one gets to hear that"""
        self.ending.clear()
        self.link.close(patience=0)
        if self.busy and self.busy.job:
            self.ask(self.busy, **self.asked)

    def _look_after(self):
        if any(end < time.monotonic() for end in self.ending.values()):
            self._replace()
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


def nyalette():
    global _one
    _one = _one or Nyalette()
    return _one

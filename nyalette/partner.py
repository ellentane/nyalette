# SPDX-License-Identifier: GPL-3.0-or-later
"""The one Nyalette that all windows of Krita share. It has the helper and the worker, and does one thing at a
time. Every drawing has a request of its own."""

import os
import subprocess
import time
from pathlib import Path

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
SAVED = "The film is in {file}"
NO_FILM = "The film couldn't be saved, because Nyalette's worker had to start again."
FILMS = 30  # seconds that Krita waits for a film that is being saved, before it closes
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
        self.wants_her = store.settings()["her"] != "hidden"  # in every window
        self.film = ""  # the key of the one that the worker has, that of the last painting
        self.saving = None  # the job that makes a file of it, for which request, and where
        self.about_film = {}  # {request: what came of that}. None: for everybody, its drawing is closed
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
        for x in (request, None):
            self.about_film.pop(x, None)
        request.job, self.asked = self.jobs, message
        request.thinks = assistants.chosen()
        self.link.wake()
        request.host = request.new_host(self.link.folder)
        who = {"thinks_with": request.thinks, "pictures_from": assistants.pictures_from()}
        self.link.send("ask", job=self.jobs, **store.settings() | who, **message)

    def save_film(self, request, film, file, over_her=False):
        """how a painting came about. That goes on beside everything else. over_her: what she saw"""
        self.jobs += 1
        self.about_film.clear()
        self.saving = self.jobs, request, file
        if self.link.open:
            self.link.send("film", job=self.jobs, film=film.key, file=file, over_her=over_her)
        else:
            self._saved(NO_FILM)

    def _saved(self, problem=""):
        (_, request, file), self.saving = self.saving, None
        who = request if request in self.requests else None
        self.about_film[who] = problem or SAVED.format(file=file.replace(str(Path.home()), "~", 1))

    def forget(self, film):
        """nobody can want this one any more"""
        if film and film.key == self.film:
            self.film = ""
            if self.link.open:
                self.link.send("forget", film=film.key)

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
        end = time.monotonic() + FILMS
        while self.saving and time.monotonic() < end:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 20)
        self.helper.finish()
        for r in self.requests:
            r.closed()
        self.link.close()
        for f in list(ALIVE):
            f.stop()

    def _said(self, message):
        job = message.get("job")
        if self.saving and job == self.saving[0]:
            self._saved(message.get("why", ""))
            return
        if message["what"] in ("done", "sorry", "stopped"):
            self.ending.pop(job, None)
        # what a stopped request had still sent can arrive when the next one has already begun
        if self.busy and job == self.busy.job:
            self.ending.clear()  # it is on the next thing already
            self.busy.hear(message)

    def _broke(self, why):
        self._lose_film(why)
        self.ending.clear()
        if self.busy:
            self.busy.hear({"what": "sorry", "why": why})

    def _replace(self):
        """the worker hangs. If you have already asked for something else, a new one gets to hear that"""
        self._lose_film(NO_FILM)
        self.ending.clear()
        self.link.close(patience=0)
        if self.busy and self.busy.job:
            self.ask(self.busy, **self.asked)

    def _lose_film(self, why):
        """it was in the worker's memory"""
        self.film = ""
        if self.saving:
            self._saved(why)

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
                new.turns, new.layer, new.kept_in, new.filmed = r.turns, r.layer, r.kept_in, r.filmed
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

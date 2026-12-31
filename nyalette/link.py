# SPDX-License-Identifier: GPL-3.0-or-later
"""The line to the worker, a program of its own that thinks, looks and paints outside Krita. If it breaks,
Krita doesn't notice, and the next message starts a new one.

Both sides write one JSON object per line.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, pyqtSignal

from . import assistants
from .helper import DATA

MEMORY = Path("/dev/shm")
MISSING = "Nyalette's worker isn't installed. Run install.py again."
BROKE = "Nyalette's worker stopped by itself. Your drawing is as it was. Send it again to start over."


def command():
    """the worker's own Python, and where its code lies"""
    return [str(DATA / "env/bin/python"), "-m", "nyalette_worker"], str(DATA / "worker")


class Link(QObject):
    said = pyqtSignal(dict)
    broke = pyqtSignal(str)

    def __init__(self, parent=None, start=command, log=DATA / "log/worker.txt"):
        super().__init__(parent)
        self.start, self.log = start, Path(log)
        self.process = self.folder = None
        self.rest = b""

    @property
    def open(self):
        return self.process is not None

    def wake(self):
        """starts the worker if there is none, so that it is ready when you have finished typing"""
        if not self.process:
            self._start()

    def send(self, do, **details):
        self.wake()
        if self.process:  # otherwise broke() has already said why
            self.process.write(json.dumps({"do": do, **details}).encode() + b"\n")

    def close(self, patience=300):
        """patience: how many milliseconds the worker has to say goodbye"""
        process, self.process = self.process, None
        if process:
            process.finished.disconnect()
            process.errorOccurred.disconnect()
            process.closeWriteChannel()  # the worker takes that as a goodbye
            if not process.waitForFinished(patience):
                process.kill()
                process.waitForFinished(300)
        self._tidy()

    def _start(self):
        clean()
        self.folder = Path(tempfile.mkdtemp(prefix=f"nyalette-{os.getpid()}-", dir=MEMORY))
        self.log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        (program, *rest), code = self.start()
        around = QProcessEnvironment.systemEnvironment()
        around.remove("PYTHONHOME")
        around.insert("PYTHONPATH", code)  # Krita puts its own Python folders here
        around.insert("PATH", assistants.path())
        around.insert("NYALETTE_FOLDER", str(self.folder))
        p = self.process = QProcess(self)
        p.setProcessEnvironment(around)
        p.setStandardErrorFile(str(self.log))
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(lambda *_: self._ended(BROKE))
        p.errorOccurred.connect(lambda e: e == p.ProcessError.FailedToStart and self._ended(MISSING))
        self.rest = b""
        p.start(program, [*rest, assistants.chosen()])

    def _read(self):
        if not self.process:  # the last words of a worker that nobody listens to any more
            return
        *lines, self.rest = (self.rest + bytes(self.process.readAllStandardOutput())).split(b"\n")
        for line in lines:
            try:
                message = json.loads(line)
            except ValueError:
                print(f"Nyalette's worker wrote something strange: {line[:200]!r}", file=sys.stderr)
                continue
            self.said.emit(message)
            if not self.process:
                return

    def _ended(self, why):
        if self.process:
            self.process.deleteLater()
            self.process = None
            self._tidy()
            self.broke.emit(why)

    def _tidy(self):
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None


def clean():
    """pixels that a Krita left in the memory when it ended in the middle"""
    for f in MEMORY.glob("nyalette-*-*"):
        pid = f.name.split("-")[1]
        if pid.isdigit() and not Path(f"/proc/{pid}").exists() and f.stat().st_uid == os.getuid():
            shutil.rmtree(f, ignore_errors=True)

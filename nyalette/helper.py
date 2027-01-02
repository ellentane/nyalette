# SPDX-License-Identifier: GPL-3.0-or-later
"""The C++ library. A mistake in it can take all of Krita down, so it is loaded only into the very Krita it
was built for, and after a crash it stays off until you switch it on again."""

import contextlib
import ctypes
import json
import os
import sys
import time
from ctypes import POINTER, c_char_p, c_double, c_int, c_void_p
from pathlib import Path

from PyQt6 import sip

from krita import Document

from .elf import build_number, checksum

DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nyalette"
FOLDER, STATE = DATA / "helper", DATA / "state"

MISSING = "Nyalette's helper isn't installed. Without it Nyalette can only add new layers."
UPDATED = (
    "Krita was updated, and Nyalette's helper has to be built again to fit. "
    "Until then Nyalette can only add new layers."
)
CRASHED = (
    "Last time, Krita ended while Nyalette was working in it. "
    "To be safe, Nyalette only adds new layers until you switch her helper on again."
)

DOC, ID, NAME = c_void_p, c_char_p, c_char_p
INTS, NUMBERS = POINTER(c_int), POINTER(c_double)
FUNCTIONS = {
    "ny_ready": [],
    "ny_job": [c_int],
    "ny_report": [c_int, c_char_p, c_int],
    "ny_idle": [DOC],
    "ny_settle": [DOC, c_int],
    "ny_lock": [DOC],
    "ny_unlock": [DOC],
    "ny_fits": [DOC, DOC],
    "ny_here": [DOC, DOC],
    "ny_squares": [],
    "ny_changed": [DOC, DOC],
    "ny_keep": [DOC, DOC, DOC, NAME, ID],
    "ny_top": [DOC, c_char_p, c_int],
    "ny_step": [DOC, NAME],
    "ny_active": [DOC, c_char_p, c_int],
    "ny_layers": [DOC, DOC],
    "ny_plain": [DOC, ID],
    "ny_read": [DOC, ID, c_int, c_int, c_int, c_int, c_int, NAME],
    "ny_write": [DOC, ID, c_int, c_int, c_int, c_int, NAME],
    "ny_add": [DOC, NAME, ID, ID, c_char_p],
    "ny_put": [DOC, ID, ID, ID],
    "ny_set": [DOC, ID, NAME, c_int, c_int, c_int],
    "ny_brush": [NAME],
    "ny_strokes": [
        *(DOC, ID, NAME, c_double, INTS, NUMBERS, NUMBERS, INTS, c_int),
        *(c_int, c_int, c_int, c_int, NAME),
    ],
    "ny_guides": [DOC, DOC, NUMBERS, c_int],
    "ny_guided": [DOC, NUMBERS, c_int],
    "ny_snap": [DOC, c_int],
    "ny_save": [DOC, NAME],
    "ny_saved": [DOC, c_char_p, c_int],
    "ny_watch": [DOC],
    "ny_updates": [DOC],
    "ny_compare": [DOC, DOC, DOC, c_int],
    "ny_show": [DOC, c_int],
    "ny_shown": [DOC],
    "ny_veil": [DOC, c_int],
    "ny_hide": [DOC],
}


def krita_library() -> Path | None:
    """the part of Krita that is loaded right now, which can differ from the one on the disk"""
    for line in Path("/proc/self/maps").read_text().splitlines():
        if "/libkritaui.so" in line:
            return Path(line.split(maxsplit=5)[5])
    return None


class Job:
    """something that runs in the background; done() says None, then whether it worked"""

    every = 1  # as long as it could be a short one, such as a stroke
    job = True  # it has to be waited for, because only then its name comes off the disk

    def __init__(self, helper, name, number, docs):
        self.helper, self.name, self.number, self.docs = helper, name, number, docs
        self.result, self.asked = None, 0

    def done(self):
        if self.result is None:
            self.asked += 1
            self.every = 1 if self.asked < 50 else 5
            state = self.helper.library.ny_job(self.number)
            if state:
                self.result = state == 1
                self.helper.jobs.discard(self)
                self.helper._forget(self.name)
        return self.result

    def report(self):
        size = 1 << 16
        while True:
            text = ctypes.create_string_buffer(size)
            needed = self.helper.library.ny_report(self.number, text, size) + 1
            if needed <= size:
                return json.loads(text.value or b"{}")
            size = needed


class Helper:
    def __init__(self, folder=FOLDER, state=STATE):
        self.folder, self.state = Path(folder), Path(state)
        self.library, self.why, self.running, self.file = None, "", [], None
        self.jobs, self.over = set(), False  # what still runs, and whether Krita is about to end
        self.state.mkdir(parents=True, exist_ok=True)
        if left := self._left_behind():
            (self.state / "off").write_text(left)
        if (self.state / "off").exists():
            self.why = CRASHED
        else:
            self._load()

    @property
    def on(self):
        return self.library is not None

    def switch_on(self):
        (self.state / "off").unlink(missing_ok=True)
        self.why = ""
        self._load()

    def call(self, name, *args):
        """one function of the library. Its name stays on the disk until it has returned. That takes a few
        millionths of a second"""
        f = getattr(self.library, name)
        args = [self._plain(a) for a in args]
        self._note(name)
        try:
            return f(*args)
        finally:
            self._forget(name)

    def start(self, name, *args) -> Job:
        """the same for something that goes on in the background"""
        if self.over:
            raise RuntimeError("Krita is about to end")
        self._note(name)
        number = 0
        try:
            number = getattr(self.library, name)(*[self._plain(a) for a in args])
        finally:
            if number <= 0:
                self._forget(name)
        if number <= 0:
            raise RuntimeError(f"{name} did not start ({number})")
        job = Job(self, name, number, [a for a in args if isinstance(a, Document)])
        self.jobs.add(job)
        return job

    def reads(self, doc):
        """is something in the background still at work on this drawing?"""
        return any(j.done() is None for j in list(self.jobs) if any(d is doc for d in j.docs))

    def finish(self, seconds=30):
        """Krita is about to end. Waits for what still runs, or the next start would take it for a crash"""
        self.over, end = True, time.monotonic() + seconds
        while any(j.done() is None for j in list(self.jobs)) and time.monotonic() < end:
            time.sleep(0.005)

    @staticmethod
    def _plain(a):
        if isinstance(a, Document):
            return sip.unwrapinstance(a)
        return a.encode() if isinstance(a, str) else os.fsencode(a) if isinstance(a, Path) else a

    def _load(self):
        try:
            about = json.loads((self.folder / "nyalette-helper.json").read_text())
        except (OSError, ValueError):
            self.why = MISSING
            return
        krita = krita_library()
        # if Krita was updated while it is open, the file that it has loaded doesn't exist any more
        if not krita or not krita.exists() or build_number(krita) != about.get("krita_build"):
            self.why = UPDATED
            return
        try:
            file = self.folder / "nyalette-helper.so"
            if checksum(file) != about.get("sha256"):
                raise OSError("the file is damaged")
            library = ctypes.CDLL(str(file))
            for name, arguments in FUNCTIONS.items():
                getattr(library, name).argtypes = arguments
        except (OSError, AttributeError) as e:  # a function is missing on one of the two sides
            print(f"Nyalette's helper doesn't load: {e}", file=sys.stderr)
            self.why = UPDATED
            return
        library.ny_ready()
        self.library = library
        self.file = os.open(self.state / f"busy-{os.getpid()}", os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)

    def _note(self, name):
        self.running.append(name)
        self._write()

    def _forget(self, name):
        self.running.remove(name)
        self._write()

    def _write(self):
        text = " ".join(self.running).encode()
        with contextlib.suppress(OSError):  # a full disk is no reason to stop in the middle of something
            os.pwrite(self.file, text, 0)
            os.ftruncate(self.file, len(text))

    def _left_behind(self):
        """what an earlier Krita was in the middle of when it ended"""
        found = ""
        for f in self.state.glob("busy-*"):
            pid = int(f.name.removeprefix("busy-"))
            if pid != os.getpid() and self._is_krita(pid):
                continue  # another Krita that is still open
            found = found or f.read_text()
            f.unlink()
        return found

    @staticmethod
    def _is_krita(pid):
        try:
            return "krita" in Path(f"/proc/{pid}/comm").read_text()
        except OSError:
            return False

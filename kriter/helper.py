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

DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "kriter"
FOLDER, STATE = DATA / "helper", DATA / "state"

MISSING = "Kriter's helper isn't installed. Without it Kriter can only add new layers."
UPDATED = (
    "Krita was updated, and Kriter's helper has to be built again to fit. "
    "Until then Kriter can only add new layers."
)
CRASHED = (
    "Last time, Krita ended while Kriter was working in it. "
    "To be safe, Kriter only adds new layers until you switch its helper on again."
)

DOC, ID, NAME = c_void_p, c_char_p, c_char_p
INTS, NUMBERS = POINTER(c_int), POINTER(c_double)
FUNCTIONS = {
    "kr_job": [c_int],
    "kr_report": [c_int, c_char_p, c_int],
    "kr_idle": [DOC],
    "kr_settle": [DOC, c_int],
    "kr_lock": [DOC],
    "kr_unlock": [DOC],
    "kr_fits": [DOC, DOC],
    "kr_here": [DOC, DOC],
    "kr_squares": [],
    "kr_changed": [DOC, DOC],
    "kr_keep": [DOC, DOC, DOC, NAME, ID],
    "kr_top": [DOC, c_char_p, c_int],
    "kr_step": [DOC, NAME],
    "kr_active": [DOC, c_char_p, c_int],
    "kr_layers": [DOC, DOC],
    "kr_plain": [DOC, ID],
    "kr_read": [DOC, ID, c_int, c_int, c_int, c_int, c_int, NAME],
    "kr_write": [DOC, ID, c_int, c_int, c_int, c_int, NAME],
    "kr_add": [DOC, NAME, ID, ID, c_char_p],
    "kr_put": [DOC, ID, ID, ID],
    "kr_set": [DOC, ID, NAME, c_int, c_int, c_int],
    "kr_brush": [NAME],
    "kr_strokes": [DOC, ID, NAME, c_double, INTS, NUMBERS, NUMBERS, INTS, c_int],
    "kr_guides": [DOC, DOC, NUMBERS, c_int],
    "kr_guided": [DOC, NUMBERS, c_int],
    "kr_snap": [DOC, c_int],
    "kr_save": [DOC, NAME],
    "kr_saved": [DOC, c_char_p, c_int],
    "kr_watch": [DOC],
    "kr_updates": [DOC],
    "kr_compare": [DOC, DOC, DOC, c_int],
    "kr_show": [DOC, c_int],
    "kr_shown": [DOC],
    "kr_veil": [DOC, c_int],
    "kr_hide": [DOC],
}
# harmless, and asked many times a second
QUESTIONS = {
    "kr_job",
    "kr_report",
    "kr_idle",
    "kr_lock",
    "kr_unlock",
    "kr_fits",
    "kr_here",
    "kr_squares",
    "kr_plain",
    "kr_brush",
    "kr_guided",
    "kr_top",
    "kr_step",
    "kr_active",
    "kr_saved",
    "kr_updates",
    "kr_shown",
}


def krita_library() -> Path | None:
    """the part of Krita that is loaded right now, which can differ from the one on the disk"""
    for line in Path("/proc/self/maps").read_text().splitlines():
        if "/libkritaui.so" in line:
            return Path(line.split(maxsplit=5)[5])
    return None


class Job:
    """something that runs in the background; done() says None, then whether it worked"""

    every = 3
    job = True  # it has to be waited for, because only then its name comes off the disk

    def __init__(self, helper, name, number, docs):
        self.helper, self.name, self.number, self.docs, self.result = helper, name, number, docs, None

    def done(self):
        if self.result is None:
            state = self.helper.library.kr_job(self.number)
            if state:
                self.result = state == 1
                self.helper.jobs.discard(self)
                self.helper._forget(self.name)
        return self.result

    def report(self):
        size = 1 << 16
        while True:
            text = ctypes.create_string_buffer(size)
            needed = self.helper.library.kr_report(self.number, text, size) + 1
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
        """one function of the library. Its name stays on the disk until it has returned"""
        f = getattr(self.library, name)
        args = [self._plain(a) for a in args]
        if name in QUESTIONS:
            return f(*args)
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

    def finish(self, seconds=5):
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
            about = json.loads((self.folder / "kriter-helper.json").read_text())
        except (OSError, ValueError):
            self.why = MISSING
            return
        krita = krita_library()
        # if Krita was updated while it is open, the file that it has loaded doesn't exist any more
        if not krita or not krita.exists() or build_number(krita) != about.get("krita_build"):
            self.why = UPDATED
            return
        try:
            file = self.folder / "kriter-helper.so"
            if checksum(file) != about.get("sha256"):
                raise OSError("the file is damaged")
            library = ctypes.CDLL(str(file))
            for name, arguments in FUNCTIONS.items():
                getattr(library, name).argtypes = arguments
        except (OSError, AttributeError) as e:  # a function is missing on one of the two sides
            print(f"Kriter's helper doesn't load: {e}", file=sys.stderr)
            self.why = UPDATED
            return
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

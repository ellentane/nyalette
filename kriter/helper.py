# SPDX-License-Identifier: GPL-3.0-or-later
"""The C++ library. A mistake in it can take all of Krita down, so it is loaded only into the very Krita it
was built for, and after a crash it stays off until you switch it on again."""

import ctypes
import json
import os
from ctypes import POINTER, c_char_p, c_double, c_int, c_void_p
from pathlib import Path

from PyQt6 import sip

from krita import Document

from .elf import build_number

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

ID, FILE, NAME = c_char_p, c_char_p, c_char_p
INTS, DOUBLES = POINTER(c_int), POINTER(c_double)
FUNCTIONS = {
    "kr_job": [c_int],
    "kr_report": [c_int, c_char_p, c_int],
    "kr_idle": [c_void_p],
    "kr_finish": [],
}
QUESTIONS = {"kr_job", "kr_report", "kr_idle"}  # harmless, and asked many times a second


def krita_library() -> Path | None:
    """the part of Krita that is loaded right now, which can differ from the one on the disk"""
    for line in Path("/proc/self/maps").read_text().splitlines():
        if "/libkritaui.so" in line:
            return Path(line.split(maxsplit=5)[5])
    return None


class Job:
    """something that runs in the background; done() says None, then whether it worked"""

    every = 3

    def __init__(self, helper, name, number):
        self.helper, self.name, self.number, self.result = helper, name, number, None

    def done(self):
        if self.result is None:
            state = self.helper.library.kr_job(self.number)
            if state:
                self.result = state == 1
                self.helper._forget(self.name)
        return self.result

    def report(self):
        text = ctypes.create_string_buffer(1 << 20)
        size = self.helper.library.kr_report(self.number, text, len(text))
        return json.loads(text.value) if size > 0 else {}


class Helper:
    def __init__(self, folder=FOLDER, state=STATE):
        self.folder, self.state = Path(folder), Path(state)
        self.library, self.why, self.running, self.file = None, "", [], None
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
        self._note(name)
        number = 0
        try:
            number = getattr(self.library, name)(*[self._plain(a) for a in args])
        finally:
            if number <= 0:
                self._forget(name)
        if number <= 0:
            raise RuntimeError(f"{name} did not start ({number})")
        return Job(self, name, number)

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
        if not krita or build_number(krita) != about.get("krita_build"):
            self.why = UPDATED
            return
        try:
            library = ctypes.CDLL(str(self.folder / "kriter-helper.so"))
            for name, arguments in FUNCTIONS.items():
                getattr(library, name).argtypes = arguments
        except (OSError, AttributeError):  # a function is missing on one of the two sides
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

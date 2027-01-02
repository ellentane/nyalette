# SPDX-License-Identifier: GPL-3.0-or-later
"""What Nyalette keeps on this computer, in a folder of its own: safety copies of your drawings, a log of what
was asked, and settings. Nothing of it is sent anywhere."""

import contextlib
import ctypes
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from krita import Krita

from .copies import close, copy, top_step
from .flow import Flow, Until
from .helper import DATA, STATE

SAFETY, LOG, SETTINGS = DATA / "safety", DATA / "log", DATA / "settings.json"
INTRODUCED = STATE / "introduced"  # has the panel been there before?

# ---- safety copies
EVERY = 300  # seconds of painting that a crash may cost at most
COPIES, SPACE = 10, 2_000_000_000  # so many are kept, unless they need more bytes than that together
OURS = re.compile(r".+ \d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d\.kra")
SAVING = set()  # a drawing can be closed while its copy is still being written
NOT_SAVED = "Nyalette couldn't save a safety copy of your drawing in {folder}. {why}"


class Safety:
    """copies of one drawing from before Nyalette changed it, in case Krita ends in the middle of that"""

    def __init__(self, helper, doc, folder=SAFETY):
        self.helper, self.doc, self.folder = helper, doc, Path(folder)
        self.last, self.step = float("-inf"), None  # when the last copy began, and at which undo step
        self.flow, self.problem = None, ""

    @property
    def running(self):
        return bool(self.flow) and self.flow.running

    def begin(self, of):
        """saves `of`, which is like the drawing, unless there is a copy that will do. Nobody has to wait"""
        old, now = time.monotonic() - self.last > EVERY, top_step(self.helper, self.doc)
        if old and not self.running and (now is None or now != self.step):
            self.last, self.step = time.monotonic(), now
            SAVING.difference_update([f for f in SAVING if not f.running])
            self.flow = Flow(self._save(of), self._failed)
            SAVING.add(self.flow)

    def _save(self, of):
        # a copy of its own, because `of` may be closed at any moment
        [own] = yield from copy(self.helper, of, 1)
        name = re.sub(r"[^\w .-]", "_", Path(self.doc.fileName()).stem or self.doc.name())[:60].strip(" .")
        file = self.folder / f"{name or 'Unnamed'} {datetime.now():%Y-%m-%d %H.%M.%S}.kra"
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        why = ctypes.create_string_buffer(400)
        self.helper.call("ny_save", own, file)
        yield Until(lambda: self.helper.call("ny_saved", own, why, len(why)), float("inf"), every=20)
        saved = self.helper.call("ny_saved", own, why, len(why)) == 1
        yield from close(self.helper, own)
        if not saved:
            raise OSError(why.value.decode(errors="replace"))
        self.problem = ""
        file.chmod(0o400)  # if you open it with Krita's own menu, saving asks for another name
        self._thin_out()

    def _failed(self, error):
        self.last, self.step = float("-inf"), None  # the next time it is tried again
        why = getattr(error, "strerror", None) or error
        self.problem = NOT_SAVED.format(folder=self.folder, why=why).strip()

    def _thin_out(self):
        size = 0
        for i, f in enumerate(copies(self.folder)):
            size += f.stat().st_size
            yours = f.stat().st_mode & 0o200  # Nyalette's can't be written to
            if i and (i >= COPIES or size > SPACE) and not yours:
                f.unlink()


def saving():
    return any(f.running for f in SAVING)


def copies(folder=SAFETY):
    """the safety copies of all drawings, the newest first"""
    ours = [f for f in Path(folder).glob("*.kra") if OURS.fullmatch(f.name)]
    return sorted(ours, key=lambda f: f.stat().st_mtime_ns, reverse=True)


def open_copy(file):
    """as a new drawing without a name, so that saving it asks where"""
    krita = Krita.instance()
    doc = krita.openDocument(str(file))
    if doc:
        doc.setFileName("")
        doc.setModified(True)
        krita.activeWindow().addView(doc)
    return doc


# ---- private drawings
# a mark inside the drawing says so, and it stays when you rename the file or give it away
PRIVATE, HOLD_IT = "nyalette-private", (".kra", ".krz")
# Krita saves the mark only in those files. Of all others Nyalette remembers where they lie
FILES = DATA / "private.json"
OLD_PRIVATE = "kriter-private"  # until version 1.1 it was called Kriter, and what was private then still is
NOT_NOTED = "Nyalette can't remember that this file is private. {why}"


def marked(doc):
    return any(doc.annotation(x) for x in (PRIVATE, OLD_PRIVATE))


def holds_mark(doc):
    """will it still be there when the drawing is opened again? One without a file can become anything"""
    name = doc.fileName()
    return not name or name.lower().endswith(HOLD_IT)


def private(doc):
    return marked(doc) or _place(doc) in _private_files()


def set_private(doc, on):
    """returns what went wrong, if anything did"""
    if on:
        doc.setAnnotation(PRIVATE, "Nyalette sends nothing of this drawing", b"yes")
    else:
        for mark in (PRIVATE, OLD_PRIVATE):
            doc.removeAnnotation(mark)
    place, files = _place(doc), _private_files()
    if not place or (place in files) == on:
        return ""
    try:
        _write(FILES, sorted(files ^ {place}))
    except OSError as e:
        return NOT_NOTED.format(why=e.strerror or e)
    return ""


def _write(file, what):
    """all of it or nothing, and nobody else can read it"""
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new = file.with_suffix(f".{os.getpid()}")
    new.touch(mode=0o600)
    new.write_text(json.dumps(what, ensure_ascii=False, indent=1) + "\n")
    new.replace(file)


def _place(doc):
    name = doc.fileName()
    return os.path.realpath(name) if name else ""


def _private_files():
    try:
        return set(json.loads(FILES.read_text()))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError) as e:
        print(f"Nyalette can't read {FILES}: {e}", file=sys.stderr)
    return set()


# ---- the log
LONGEST = 1_000_000  # bytes, a few hundred requests


class Log:
    """what was asked and what came of it, as words. There is never a picture in it"""

    def __init__(self, folder=LOG):
        self.file, self.rest = Path(folder) / "requests.jsonl", Path(folder) / "worker.txt"

    def add(self, what, **more):
        when = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
        row = json.dumps({"when": when, "what": what, **more}, ensure_ascii=False)
        with contextlib.suppress(OSError):  # a full disk is no reason to stop
            self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if self.file.exists() and self.file.stat().st_size > LONGEST:
                rows = self.file.read_text().splitlines(keepends=True)
                self.file.write_text("".join(rows[len(rows) // 2 :]))
            with open(self.file, "a") as f:
                f.write(row + "\n")

    @property
    def empty(self):
        return not any(f.exists() and f.stat().st_size for f in (self.file, self.rest))

    def delete(self):
        self.file.unlink(missing_ok=True)
        if self.rest.exists():
            self.rest.write_text("")  # the worker may still be writing into it


# ---- settings
TESTED = {
    "thinks_with": "",  # see assistants.py
    "model": "",  # of codex; without one it is the one that Nyalette was tested with
    "claude_model": "",  # the same for claude
    "effort": "medium",
    "pictures_from": "",  # see assistants.py as well
    "pictures": "",  # the address of an image model; without one it is the provider that codex uses
    "pictures_key": "",
    "paints": "carefully",  # like a person, where she can do that, or "quickly"
    "follows": "yes",  # or "no": the canvas goes where she looks while she paints like a person
    "her": "shown",  # or "hidden": Nyalette in the panel
}
NOT_CHANGED = "Nyalette can't change her settings in {file}. {why}"


def settings(file=SETTINGS):
    """what stands in settings.json; what isn't there stays as it was tested"""
    try:
        yours = json.loads(Path(file).read_text())
        return {name: str(yours.get(name) or tested) for name, tested in TESTED.items()}
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError) as e:
        print(f"Nyalette can't read {file}: {e}", file=sys.stderr)
    return dict(TESTED)


def change(name, value, file=SETTINGS):
    """one of them; the others stay as you have written them. Returns what went wrong, if anything did"""
    try:
        yours = json.loads(Path(file).read_text()) if Path(file).exists() else {}
        _write(Path(file), {**yours, name: value})
    except (OSError, ValueError, TypeError) as e:
        return NOT_CHANGED.format(file=file, why=getattr(e, "strerror", None) or e)
    return ""

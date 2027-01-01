# SPDX-License-Identifier: GPL-3.0-or-later
"""What Nyalette keeps on the computer: safety copies, the log and the mark of a private drawing."""

import json
import os

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from cases import case, run_cases
from inside import OUT, Pauses, app, close, open_drawing, paint, state, until
from nyalette import her, request, store
from person import LEFT, Person

EVER = store.EVERY + 1


def saved():
    return until(lambda: not store.saving(), 60)


def loaded(state):
    """a file doesn't know which layer you were on, and the root gets a new name in every drawing"""
    ids = [x["id"] for x in state["layers"]]
    layers = [{**x, "parent": x["parent"] if x["parent"] in ids else "root"} for x in state["layers"]]
    return {**state, "active": None, "layers": layers}


def contents(file):
    """what is in a safety copy"""
    doc = app.openDocument(str(file))
    found = loaded(state(doc))
    doc.close()
    return found


def rows():
    return [json.loads(x) for x in store.Log().file.read_text().splitlines()]


def forget():
    """as if Nyalette had never saved anything"""
    for f in store.copies():
        f.unlink()


def grow(t):
    """makes the drawing so large that saving it takes a while"""
    t.doc.scaleImage(6400, 4800, 300, 300, "Box")
    yield t.idle()
    yield 500


def decide(t, button):
    t.click(button)
    yield from t.becomes("idle", 60)
    yield t.idle()


def private(t):
    """the entry in the menu"""
    t.panel.more.menu().aboutToShow.emit()
    t.panel.private.trigger()


@case
def before_an_edit(t):
    forget()
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield saved()
    first = store.copies()
    t.check(len(first) == 1, f"there are {len(first)} safety copies")
    t.same(loaded(t.before), contents(first[0]), "the safety copy")
    t.check(not os.access(first[0], os.W_OK), "it can be overwritten by accident")
    yield from decide(t, t.panel.keep)
    yield from t.ask("copy the bee")
    yield saved()
    t.check(store.copies() == first, "it saves again after a moment")
    yield from decide(t, t.panel.discard)

    t.request.safety.last -= EVER
    yield from t.ask("copy the bee")
    yield saved()
    t.check(len(store.copies()) == 2, "after five minutes there is no new copy")
    yield from decide(t, t.panel.discard)
    t.request.safety.last -= EVER
    yield from t.ask("what is it?", then="idle")
    yield saved()
    t.check(len(store.copies()) == 2, "it saves what it has saved already")


@case
def before_an_old_edit_arrives(t):
    """you have looked at it for long, and gone on painting"""
    forget()
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield saved()
    paint(t.view, t.doc.nodeByName("Colour"), [(200, 1000), (420, 1100)], size=30, colour="#20a040")
    yield t.idle()
    yield until(lambda: not t.request.preview.old, 5)
    yield 300
    yours = loaded(state(t.doc))
    t.request.safety.last -= EVER
    yield from decide(t, t.panel.keep)
    t.check("+ Saving a safety copy" in t.reads(), f"{t.reads()}")
    t.check(t.reads()[-1] == request.KEPT, f"{t.reads()[-1]}")
    t.same(yours, contents(store.copies()[0]), "the newest safety copy")


@case
def never_more_than_ten(t):
    forget()
    store.SAFETY.mkdir(parents=True, exist_ok=True)
    for i in range(12):
        f = store.SAFETY / f"old {2026 - i}-01-01 00.00.00.kra"
        f.write_text("old")
        f.chmod(0o400)
        os.utime(f, (1e9 - i, 1e9 - i))
    yours = [store.SAFETY / "mine.kra", store.SAFETY / "mine 2001-01-01 00.00.00.kra"]
    for f in yours:
        f.write_text("not from Nyalette")
        os.utime(f, (1e8, 1e8))
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield saved()
    names = [f.name[:8] for f in store.copies()]
    t.check(names == ["drawing ", *(f"old {2026 - i}" for i in range(9)), "mine 200"], f"{names}")
    yield from decide(t, t.panel.discard)
    space, store.SPACE = store.SPACE, 10
    t.request.safety.last -= EVER
    t.request.safety.step = None
    yield from t.ask("copy the bee")
    yield saved()
    store.SPACE = space
    t.check(len(store.copies()) == 2, "it takes more space than it may")
    for f in yours:
        t.check(f.exists(), f"it has deleted {f.name}, which isn't its own")
        f.unlink(missing_ok=True)


@case
def the_pen_goes_on(t):
    """nothing stands still while a large drawing is being saved, not even when you press Stop"""
    forget()
    yield from grow(t)
    yield from t.ready()
    pauses = Pauses()
    t.type("think for long")
    yield until(store.saving, 5, every=1)
    n = 0
    while store.saving():
        at = 400 + 90 * (n % 50)
        paint(t.view, t.doc.nodeByName("Colour"), [(at, 600), (at + 200, 900)], size=30, colour="#20a040")
        n += 1
        if n == 5:
            t.click(t.panel.go)
        yield 40
        window = QApplication.activeModalWidget()
        t.check(not window, f"{window} is in the way")
    t.notes["longest pause"], t.notes["strokes"] = pauses.longest(), n
    t.check(n > 5, f"only {n} strokes while it was saving, that proves nothing")
    t.check(t.notes["longest pause"] < 250, f"Krita stood still for {t.notes['longest pause']} ms")
    t.check(t.request.state == "idle", "it hasn't stopped")
    t.same(loaded(t.before), contents(store.copies()[0]), "the safety copy")


@case
def closed_while_it_saves(t):
    forget()
    yield from grow(t)
    yield from t.ready()
    t.type("think for long")
    yield until(store.saving, 5, every=1)
    yield from close(t.doc)
    t.check(store.saving(), "it was saved already, that proves nothing")
    yield saved()
    t.same(loaded(t.before), contents(store.copies()[0]), "the safety copy")
    t.end = lambda: iter(())


@case
def it_cant_be_saved(t):
    """you hear about it before you decide, and the rest works"""
    forget()
    yield from t.ready()
    (OUT / "a file").write_text("")
    for where in ("a file", "closed"):
        t.request.safety.folder = OUT / where
        if where == "closed":
            t.request.safety.folder.mkdir(mode=0o500)
        yield from t.ask("copy the bee")
        note = t.reads()[-1]
        t.notes[where] = note
        t.check(note.startswith("Nyalette couldn't save a safety copy"), f"{where}: {note!r}")
        yield from decide(t, t.panel.keep)
        t.check(t.reads()[-1] == request.KEPT, f"{where}: {t.reads()[-1]!r}")
    # what goes wrong at the last moment has to be said afterwards, and it doesn't get a tick
    t.request.safety.folder = OUT / "copies"
    yield from t.ask("copy the bee")
    yield saved()
    t.request.safety.folder = OUT / "closed"
    t.request.safety.last -= EVER
    paint(t.view, t.doc.nodeByName("Colour"), [(200, 1000), (420, 1100)], size=30, colour="#20a040")
    yield t.idle()
    yield until(lambda: not t.request.preview.old, 5)
    yield 300
    seen = []
    t.request.changed.connect(lambda: seen.extend(x for x in t.reads() if "safety copy" in x))
    yield from decide(t, t.panel.keep)
    t.check("+ Saving a safety copy" not in seen, f"{seen}")
    note = t.reads()[-1]
    t.check(note.startswith(request.KEPT) and "Nyalette couldn't save a safety copy" in note, note)
    yield from t.undo(4)
    t.same(t.before, state(t.doc), "after undo")


@case
def a_private_drawing(t):
    yield from t.ready()
    asked = OUT / "asked.jsonl"
    before = asked.read_text() if asked.exists() else ""
    jobs = t.nyalette.jobs
    t.panel.more.menu().aboutToShow.emit()
    t.check(not t.panel.private.isChecked(), "it is private from the start")
    t.type("think for long")
    yield until(lambda: asked.exists() and asked.read_text() != before, 15)
    private(t)
    yield 300
    t.check(t.request.state == "idle", "it goes on with a drawing that is private now")
    t.panel.look()
    t.check(t.panel.her.mood == her.AWAY, f"she looks at a private drawing: {t.panel.her.mood}")
    QTest.mouseClick(t.panel.her, LEFT)
    t.check(t.panel.her.mood == her.AWAY, f"after a click she looks at it: {t.panel.her.mood}")
    t.check(not t.panel.field.isEnabled() and not t.panel.go.isEnabled(), "you can still type something")
    heard = asked.read_text()
    t.check(heard.count("\n") == before.count("\n") + 1, "the test began with something else")
    t.check(t.request.ask("copy the bee") == request.PRIVATE, "it takes the request")
    yield 500
    t.check(asked.read_text() == heard and t.nyalette.jobs == jobs + 1, "something was sent")

    file = OUT / "private.kra"
    t.doc.saveAs(str(file))
    again, _ = open_drawing(file)
    yield 500
    t.check(t.request.doc == again and t.request.private, "it isn't private any more")
    t.check(t.panel.talk.invitation.text() == request.PRIVATE, f"{t.panel.talk.invitation.text()}")
    private(t)
    t.check(not t.request.private and t.panel.field.isEnabled(), "it stays private")
    yield from t.ask("copy the bee")
    yield from decide(t, t.panel.discard)
    yield from close(again)


@case
def a_private_picture(t):
    """only Krita's own files can hold the mark. Of all others Nyalette remembers that they are private"""
    yield from t.ready()
    files = [OUT / f"private.{x}" for x in ("png", "ora")]
    for file in files:
        t.doc.setBatchmode(True)
        t.doc.saveAs(str(file))
    yield 500
    private(t)
    t.check(t.request.private, "it isn't private")
    t.check(t.panel.talk.invitation.text().endswith(request.ONLY_HERE), t.panel.talk.invitation.text())
    moved = OUT / "elsewhere.png"
    t.doc.saveAs(str(moved))  # it is private under its new name, too
    yield 600
    for file, hidden in ((files[1], True), (moved, True), (files[0], False)):
        again, _ = open_drawing(file)
        yield 400
        t.check(t.request.doc == again, f"Nyalette doesn't know {file.name}")
        t.check(t.request.private is hidden, f"{file.name}: private is {t.request.private}")
        if hidden:
            t.check(t.request.ask("copy the bee") == request.PRIVATE, f"{file.name}: it takes the request")
            private(t)
            t.check(not t.request.private, f"{file.name}: it stays private")
        yield from close(again)
    again, _ = open_drawing(moved)
    yield 400
    t.check(not t.request.private, "it is private again")
    yield from close(again)


@case
def private_under_the_old_name(t):
    """until version 1.1 it was called Kriter, and what was private then still is"""
    yield from t.ready()
    file = OUT / "old.kra"
    t.doc.setBatchmode(True)
    t.doc.setAnnotation("kriter-private", "Kriter sends nothing of this drawing", b"yes")
    t.doc.saveAs(str(file))
    yield 500
    for hidden in (True, False):
        again, _ = open_drawing(file)
        yield 400
        t.check(t.request.doc == again, "Nyalette doesn't know it")
        t.check(t.request.private is hidden, f"private is {t.request.private}")
        if hidden:
            t.check(t.request.ask("copy the bee") == request.PRIVATE, "it is sent")
            private(t)
            again.setBatchmode(True)
            again.save()
            again.waitForDone()
        yield from close(again)


@case
def a_private_drawing_goes_back(t):
    """Krita's snapshots bring back what was in the drawing, and there was no mark then"""
    yield from t.ready()
    private(t)
    t.doc.removeAnnotation(store.PRIVATE)
    yield 600
    t.check(store.marked(t.doc) and t.request.private, "the mark is lost")
    private(t)
    yield 600
    t.check(not store.marked(t.doc) and not t.request.private, "the mark comes back")


@case
def nothing_is_written_down_about_a_private_drawing(t):
    t.nyalette.log.delete()
    yield from t.ready()
    t.type("think for long")
    yield 600
    known = len(rows())
    private(t)
    yield 600
    t.check(len(rows()) == known, f"{rows()[known:]}")
    private(t)
    yield from t.ask("copy the bee")
    known = len(rows())
    private(t)
    yield from decide(t, t.panel.keep)
    yield 300
    yield from t.undo()
    yield 600
    t.check(len(rows()) == known, f"{rows()[known:]}")


@case
def the_log(t):
    t.nyalette.log.delete()
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield from decide(t, t.panel.keep)
    yield from t.undo()
    yield 600
    yield from t.ask("copy the moon", then="idle")
    found = [(r["what"], r.get("how")) for r in rows()]
    want = [("asked", None), ("answered", None), ("ended", "they kept it"), ("ended", "they took it back")]
    want += [("asked", None), ("answered", None), ("answered", None), ("ended", "it did not work")]
    t.check(found == want, f"{found}")
    first, second = rows()[:2]
    t.check(first["words"] == "copy the bee" and first["drawing"] == "drawing.ora", f"{first}")
    t.check(json.loads(second["answer"])["message"] == "I copied the bee." and second["model"], f"{second}")
    longest = max(len(json.dumps(r)) for r in rows())
    t.check(longest < 1000, f"a line with {longest} characters could hold a picture")
    t.panel.more.menu().aboutToShow.emit()
    t.check(t.panel.unlog.isEnabled(), "the log can't be deleted")
    t.panel.unlog.trigger()
    t.panel.more.menu().aboutToShow.emit()
    t.check(t.nyalette.log.empty and not t.panel.unlog.isEnabled(), "the log is still there")


@case
def opened_from_the_menu(t):
    forget()
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield saved()
    yield from decide(t, t.panel.keep)
    t.panel.more.menu().aboutToShow.emit()
    entries = t.panel.saved.actions()
    t.check(len(entries) == 1 and entries[0].text().startswith("drawing "), f"{[x.text() for x in entries]}")
    [file] = store.copies()
    was = file.read_bytes()
    entries[0].trigger()
    yield 500
    doc = app.activeDocument()
    t.same(loaded(t.before), loaded(state(doc)), "what has opened")
    t.check(doc.fileName() == "" and doc.modified(), "Ctrl+S would write into the safety copy")
    t.check(t.request.doc == doc, "Nyalette doesn't know the new drawing")
    yield from close(doc)
    t.check(file.read_bytes() == was, "the safety copy has changed")


class NothingPrivate(Person):
    def __init__(self, name):
        store.FILES.unlink(missing_ok=True)  # all cases use the same file
        super().__init__(name)


def run():
    yield from run_cases(NothingPrivate)

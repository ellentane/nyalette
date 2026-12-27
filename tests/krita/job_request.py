# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole way with the real panel and the real worker: typed, pressed and looked at as a person would.
Only the model's answers are prepared, see worker_script.py."""

import gc
import json
import os
import random
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from cases import Case, case, run_cases, seen
from inside import (
    OUT,
    app,
    canvas,
    close,
    kids,
    look,
    open_drawing,
    outdated,
    paint,
    press,
    state,
    tabs,
    until,
)
from kriter import request as r
from kriter.copies import Copies, Shown, top_step
from kriter.request import kriter

REPO = Path(os.environ["KRITER_TESTS"]).parent
LEFT = Qt.MouseButton.LeftButton


def worker():
    return [str(REPO / ".venv/bin/python"), str(REPO / "tests/krita/worker_script.py")], str(REPO / "worker")


def hidden():
    """how many sets of hidden copies there are"""
    return sum(isinstance(x, Copies | Shown) for x in gc.get_objects())


class Person(Case):
    """somebody who sees t.panel and the canvas"""

    def __init__(self, name):
        kriter().link.start = worker
        self.squares = kriter().helper.call("kr_squares")
        super().__init__(name)
        self.panel = next(d for d in app.dockers() if d.objectName() == "kriter")
        self.panel.show()
        app.activeWindow().qwindow().move(0, 0)  # or a part of it lies outside the screen

    @property
    def request(self):
        return self.panel.request

    def ready(self):
        """remembers how everything is before"""
        yield self.idle()
        yield 250
        self.before, self.was, self.top = state(self.doc), look(), top_step(self.helper, self.doc)

    def make_room(self):
        """at first the panel is low. Somebody who uses it makes it taller, and then nothing in it moves"""
        window = app.activeWindow().qwindow()
        window.resizeDocks([self.panel], [430], Qt.Orientation.Vertical)
        yield 300

    def idle(self):
        return until(lambda: self.helper.call("kr_idle", self.doc) == 1)

    def type(self, words, enter=True):
        QTest.mouseClick(self.panel.field.viewport(), LEFT)
        QTest.keyClicks(self.panel.field, words)
        if enter:
            QTest.keyClick(self.panel.field, Qt.Key.Key_Return)

    def click(self, button):
        self.check(button.isVisible() and button.isEnabled(), f"{button.text()!r} can't be pressed")
        QTest.mouseClick(button, LEFT)

    def becomes(self, state, seconds=20):
        yield until(lambda: self.request.state == state, seconds)
        self.check(self.request.state == state, f"it is {self.request.state}, not {state}: {self.reads()}")
        yield 200
        old = outdated(self.panel.widget()) if self.panel.isVisible() else 0
        self.notes["outdated"] = max(old, self.notes.get("outdated", 0))
        self.check(old < 40, f"{old} pixels of the panel weren't drawn again")  # the text cursor blinks

    def ask(self, words, then="showing"):
        self.type(words)
        self.check(self.request.state == "working", f"it doesn't work on {words!r}")
        yield from self.becomes(then)

    def keys(self):
        """where in the window the keys go"""
        return app.activeWindow().qwindow().focusWidget()

    def reads(self):
        """what can be read in the panel, line by line"""
        rows = []
        for v in self.panel.talk.views:
            rows += [f"> {v.you.text()}"]
            rows += [f"{'+' if x.step.done else '.'} {x.step.text}" for x in v.lines]
            rows += [x.text() for x in (v.words, v.note) if x.isVisible()]
        return rows

    def in_view(self, words):
        """can this text be seen without scrolling?"""
        inside = self.panel.talk.viewport()
        top = words.mapTo(inside, words.rect().topLeft()).y()
        return words.isVisible() and top >= 0 and top + min(words.height(), 20) <= inside.height()

    def layers(self):
        return [n.name() for n in kids(self.doc.rootNode())]

    def did(self, text):
        """has the last request got a tick at this line?"""
        views = self.panel.talk.views
        return bool(views) and any(x.step.done and x.step.text == text for x in views[-1].lines)

    def end(self):
        """afterwards nothing is left in the memory, neither of any hidden copy nor of the drawing"""
        if self.panel.discard.isVisible():
            self.click(self.panel.discard)
        yield until(lambda: not hidden(), 5, every=100)
        self.check(not hidden(), f"{hidden()} sets of hidden copies are still there")
        yield from close(self.doc)
        yield until(lambda: not self.kriter.busy and self.doc not in [q.doc for q in self.kriter.requests], 5)
        yield until(lambda: self.helper.call("kr_squares") <= self.squares, 5)
        left = self.helper.call("kr_squares") - self.squares
        self.check(left <= 0, f"{left} squares of hidden copies are still in the memory")


def asked():
    return [json.loads(x) for x in (OUT / "asked.jsonl").read_text().splitlines()]


@case
def ask_see_keep(t):
    yield from t.ready()
    start = time.monotonic()
    t.type("copy the bee")
    yield until(lambda: t.panel.talk.views and t.panel.talk.views[-1].lines, 5)
    t.notes["sign of life"] = round(time.monotonic() - start, 3)
    t.check(t.notes["sign of life"] < 1, "the first sign of life took too long")
    t.check(t.panel.field.toPlainText() == "", "the field isn't empty")
    t.check(t.keys() is canvas(), f"the keys go to {t.keys()}")
    yield from t.becomes("showing")
    t.notes["seconds"] = round(time.monotonic() - start, 1)
    want = [
        "> copy the bee",
        "+ Looking at the drawing",
        "+ Thinking",
        "+ Copying the bee",
        "I copied the bee.",
    ]
    t.check(t.reads() == want, f"{t.reads()}")
    shown = look()
    t.check(seen(t.was, shown) > 0.002, "nothing can be seen of it")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.check(top_step(t.helper, t.doc) == t.top, "there is a new undo step before Keep")
    t.check(not t.doc.modified(), "Krita would ask about saving before Keep")
    t.check(t.in_view(t.panel.talk.views[-1].words), "you have to scroll to see the answer")
    t.panel.grab().save(str(OUT / "panel-showing.png"))
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.like(shown, look(), "the preview and what was kept")
    t.check(t.reads()[-1] == r.KEPT, f"{t.reads()}")
    t.check(t.layers()[-1] == "Copy of bee", f"{t.layers()}")
    t.check(t.in_view(t.panel.talk.views[-1].note), "you have to scroll to see that it was kept")
    t.panel.grab().save(str(OUT / "panel-kept.png"))
    t.check(t.doc.modified(), "Krita wouldn't ask about saving after Keep")
    kept = state(t.doc)
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")
    t.check(not t.doc.modified(), "Krita would ask about saving although all is as it was")
    yield until(lambda: t.reads()[-1] == r.TAKEN, 2)
    t.check(t.reads()[-1] == r.TAKEN, f"after Ctrl+Z it still says {t.reads()[-1]!r}")
    yield t.idle()
    press("edit_redo")
    yield t.idle()
    t.same(kept, state(t.doc), "after redo")
    yield until(lambda: t.reads()[-1] == r.KEPT, 2)
    t.check(t.reads()[-1] == r.KEPT, f"after redo it says {t.reads()[-1]!r}")


@case
def discard(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    t.same(t.before, state(t.doc), "after Discard")
    t.check(top_step(t.helper, t.doc) == t.top, "there is a new undo step")
    t.like(look(), t.was, "the canvas after Discard", most=0)
    t.check(t.reads()[-1] == "Discarded.", f"{t.reads()}")
    t.check(not t.panel.choice.isVisible(), "the buttons are still there")


@case
def change(t):
    yield from t.make_room()
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.check("different" in t.panel.field.placeholderText(), "the field doesn't ask what should be different")
    one = look()
    yield from t.ask("one more")
    two = look()
    t.check(seen(one, two) > 0.002, "the change can't be seen")
    t.check("already contain your last edit" in asked()[-1], "the model wasn't told about the first edit")
    t.check("They asked: copy the bee" in asked()[-1], "the model wasn't told what you asked first")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    t.check(t.layers().count("Copy of bee") == 2, f"{t.layers()}")
    t.like(two, look(), "the preview and what was kept")
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")


@case
def change_that_comes_to_nothing(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    one = look()
    yield from t.ask("copy the moon")
    t.check("tried it twice" in t.reads()[-1], f"{t.reads()}")
    t.like(one, look(), "what you see after a change that didn't work", most=0)
    yield from t.ask("copy both")
    t.check("tried it twice" in t.reads()[-1], f"{t.reads()}")
    t.like(one, look(), "what you see after a change of which one half worked", most=0)
    t.type("two more")
    yield until(lambda: t.did("Copying the bee"), 20, every=1)
    t.click(t.panel.go)
    yield from t.becomes("showing", 3)
    t.like(one, look(), "what you see after Stop between two steps", most=0)
    t.type("one more")
    yield until(lambda: t.did("Copying the bee") and not t.kriter.busy, 20, every=1)
    t.check(t.request.state == "working", "the test came too late")
    t.click(t.panel.go)
    yield from t.becomes("showing", 3)
    t.like(one, look(), "what you see after Stop at the last moment", most=0)
    t.type("think for long")
    yield 600
    t.click(t.panel.go)
    yield from t.becomes("showing", 3)
    t.check(t.reads()[-1] == "Stopped.", f"{t.reads()}")
    t.like(one, look(), "what you see after Stop", most=0)
    yield from t.ask("what is it?")
    t.check(t.reads()[-1] == "It is a flower with a bee.", f"{t.reads()}")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    t.check(t.layers().count("Copy of bee") == 1, f"{t.layers()}")


@case
def before(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    shown = look()
    QTest.mousePress(t.panel.was, LEFT)
    yield 200
    t.like(look(), t.was, "while Before is held", most=0)
    paint(t.view, t.doc.nodeByName("Lines"), [(100, 100), (180, 140)], colour="#e01010")
    yield 900
    t.check(seen(t.was) < 0.02, "the edit came back while Before was held")
    QTest.mouseRelease(t.panel.was, LEFT)
    yield 200
    t.check(seen(shown) < 0.02, "it isn't back after letting go")


@case
def you_drew_there(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    paint(t.view, t.doc.nodeByName("Lines"), [(100, 900), (300, 1000)], size=20, colour="#e01010")
    yield until(lambda: t.request.preview.old, 3)
    yield until(lambda: not t.request.preview.old, 5)
    yield 200
    t.check(t.reads()[-1] == "I copied the bee.", f"{t.reads()}")
    # the copy lies on a layer of its own, so even here nothing of yours is in its way
    paint(t.view, t.doc.nodeByName("Lines"), [(1300, 900), (1400, 960)], size=20, colour="#e01010")
    yield until(lambda: t.request.preview.old, 3)
    yield until(lambda: not t.request.preview.old, 5)
    yield 200
    shown = look()
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.like(shown, look(), "the preview with your strokes and what was kept")
    yield t.idle()
    press("edit_undo")
    yield t.idle()
    red = np.frombuffer(bytes(t.doc.nodeByName("Lines").pixelData(200, 950, 1, 1)), np.uint8)
    t.check(red[2] > 180, f"your stroke is gone: {red}")


@case
def stop(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.click(t.panel.discard)
    yield 1500
    squares = t.helper.call("kr_squares")
    for wait in (0, 30, 120, 700):
        t.type("think for long")
        yield wait
        t.click(t.panel.go)
        t.check(t.request.state == "idle", f"it is still {t.request.state} after Stop")
        t.check(t.reads()[-1] == "Stopped.", f"{t.reads()}")
        yield 50
    yield from t.ask("copy the bee")
    t.click(t.panel.discard)
    yield 1500
    t.same(t.before, state(t.doc), "after Stop")
    left = t.helper.call("kr_squares") - squares
    t.check(left == 0, f"{left} squares of hidden copies are still in the memory")


@case
def stop_a_change(t):
    """also in the short moments in which the hidden copies are being made"""
    yield from t.ready()
    yield from t.ask("copy the bee")
    one = look()
    for wait in [*range(0, 200, 8), 400]:
        t.type("think for long")
        yield wait
        t.click(t.panel.go)
        yield wait % 40
        t.check(t.request.state in ("working", "showing"), f"it is {t.request.state} after Stop at {wait} ms")
    yield from t.becomes("showing", 5)
    t.like(one, look(), "what you see after all this", most=0)
    for wait in range(0, 120, 8):
        paint(t.view, t.doc.nodeByName("Lines"), [(40, 1100), (90, 1150)], colour="#2060d0")
        yield 300 + wait
        t.type("think for long")
        yield 5
        t.click(t.panel.go)
    yield from t.becomes("showing", 5)
    t.click(t.panel.discard)


@case
def closing_the_panel(t):
    """nothing may lie over the canvas while you can't see the buttons for it"""
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.panel.close()
    yield 300
    was = look()  # the canvas is wider now
    t.check(t.helper.call("kr_shown", t.doc) == 1, "the result is gone for good")
    t.panel.show()
    yield 300
    t.check(seen(t.was) > 0.002, "it isn't there after opening the panel again")
    t.click(t.panel.discard)
    yield 100
    t.panel.close()
    yield 300
    t.like(look(), was, "the canvas while the panel was closed", most=0)
    t.panel.show()
    yield 300
    t.type("copy the bee")
    t.panel.close()
    yield from t.becomes("showing")
    yield 300
    t.like(look(), was, "the canvas when a result comes while the panel is closed", most=0)
    t.panel.show()
    yield 300
    t.check(seen(t.was) > 0.002, "the result isn't there after opening the panel")
    only_canvas = app.action("view_show_canvas_only")
    only_canvas.trigger()
    yield 600
    with_it = look()
    t.panel.discard.click()
    yield 300
    t.check(seen(with_it) > 0.002, "the result can't be seen when Krita shows only the canvas")
    only_canvas.trigger()
    yield 600


@case
def another_drawing(t):
    yield from t.ready()
    mine, tab = t.doc, tabs().activeSubWindow()
    t.type("copy the bee")
    other, _ = open_drawing(OUT / "drawing.ora")
    yield 300
    t.check(t.request.doc == other and t.reads() == [], f"the other drawing shows {t.reads()}")
    t.type("copy the bee")
    t.check("busy with drawing.ora" in t.panel.hint.text(), f"it says {t.panel.hint.text()!r}")
    t.check(t.panel.field.toPlainText() == "copy the bee", "what you typed is gone")
    t.panel.field.clear()
    empty = look()
    first = t.kriter.of(mine)
    yield until(lambda: first.state == "showing", 20)
    yield 300
    t.like(look(), empty, "the other drawing", most=0)
    t.check(t.request.state == "idle", "the other drawing has the buttons")
    there = tabs().activeSubWindow()
    tabs().setActiveSubWindow(tab)
    yield 300
    t.check(t.request is first and t.panel.choice.isVisible(), "the buttons aren't back")
    t.check(seen(t.was) > 0.002, "the preview isn't back")
    tabs().setActiveSubWindow(there)
    yield 300
    yield from t.ask("copy the bee")
    yield from close(mine)
    yield until(lambda: first not in t.kriter.requests, 3)
    t.check(first.state == "idle" and not first.copies, "the request of the closed drawing goes on")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    t.check([n.name() for n in kids(other.rootNode())][-1] == "Copy of bee", "Keep in the other drawing")
    t.doc = other


@case
def closed_in_the_middle(t):
    yield from t.ready()
    t.type("think for long")
    yield 500
    first = t.request
    yield from close(t.doc)
    yield until(lambda: first.state == "idle", 3)
    t.check(first.state == "idle" and not t.kriter.busy, "it goes on without the drawing")
    t.check(t.panel.request is None and not t.panel.field.isEnabled(), "you can ask without a drawing")
    t.doc, t.view = open_drawing(OUT / "drawing.ora")
    yield 300
    t.check(t.panel.isVisible(), "Krita didn't bring the panel back")
    yield from t.ask("copy the bee")


@case
def words_only_and_mistakes(t):
    yield from t.ready()
    yield from t.ask("what is it?", then="idle")
    t.check(t.reads()[-1] == "It is a flower with a bee.", f"{t.reads()}")
    yield from t.ask("copy the moon", then="idle")
    t.check("tried it twice" in t.reads()[-1], f"{t.reads()}")
    t.check("Done." not in t.reads(), f"it says that it has done what it hasn't: {t.reads()}")
    yield from t.ask("go wrong", then="idle")
    t.check("went wrong" in t.reads()[-1], f"{t.reads()}")
    yield from t.ask("die", then="idle")
    t.check("stopped by itself" in t.reads()[-1], f"{t.reads()}")
    t.panel.grab().save(str(OUT / "panel-mistakes.png"))
    yield from t.ask("copy the bee")
    t.check(t.reads()[-1] == "I copied the bee.", f"{t.reads()}")
    t.same(t.before, state(t.doc), "after all this")


@case
def undo_button(t):
    yield from t.ready()
    t.check(not t.panel.back.isVisible(), "there is nothing to take back yet")
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield until(lambda: t.panel.back.isVisible(), 2)
    t.click(t.panel.back)
    yield until(lambda: t.reads()[-1] == r.TAKEN, 3)
    yield t.idle()
    t.same(t.before, state(t.doc), "after Take it back")
    t.check(not t.panel.back.isVisible(), "it can't be taken back twice")
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    paint(t.view, t.doc.nodeByName("Lines"), [(100, 100), (180, 140)])
    yield t.idle()
    yield 400
    t.check(not t.panel.back.isVisible(), "it would take back your stroke")
    t.check(t.reads()[-1] == r.KEPT, f"{t.reads()}")


@case
def typing(t):
    yield from t.ready()
    buttons = app.activeWindow().qwindow().findChildren(type(t.panel.go))

    def tool():
        return [b.objectName() for b in buttons if b.isChecked() and "Tool" in b.objectName()]

    was = tool()
    t.type("b e g", enter=False)
    t.check(tool() == was and t.panel.field.toPlainText() == "b e g", "the keys went to Krita")
    height = t.panel.field.height()
    QTest.keyClick(t.panel.field, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(t.panel.field, "second line")
    t.check(t.panel.field.toPlainText() == "b e g\nsecond line", t.panel.field.toPlainText())
    t.check(t.panel.field.height() > height, "the field didn't grow")
    QTest.keyClick(t.panel.field, Qt.Key.Key_Escape)
    t.check(t.keys() is canvas(), "Escape doesn't lead back to the drawing")
    t.panel.field.clear()
    t.type("think for long")
    t.type("copy the bee")
    t.check(t.panel.field.toPlainText() == "copy the bee", "words typed in the meantime are gone")
    t.click(t.panel.go)
    t.click(t.panel.go)
    yield from t.becomes("showing")


@case
def anything_at_any_moment(t):
    """somebody who never waits. Whatever comes of it, everything can be taken back and nothing is left"""
    seed = int(os.environ.get("SEED", "1"))
    dice, done = random.Random(seed), []
    words = [
        "copy the bee",
        "copy the bee",
        "one more",
        "two more",
        "copy both",
        "what is it?",
        "think for long",
    ]
    p = t.panel

    def ask():
        p.field.clear()
        t.type(dice.choice(words))

    def stroke():
        x, y = dice.randrange(1600), dice.randrange(1200)
        there = x + dice.randrange(-300, 300), y + dice.randrange(-300, 300)
        paint(t.view, t.doc.nodeByName(dice.choice(["Lines", "Bee"])), [(x, y), there], colour="#2060d0")

    def push(button):
        return lambda: button.isVisible() and button.isEnabled() and QTest.mouseClick(button, LEFT)

    def peek():
        if p.was.isVisible():
            (QTest.mouseRelease if p.was.isDown() else QTest.mousePress)(p.was, LEFT)

    things = [ask] * 5 + [stroke] * 3 + [push(p.go), push(p.discard), push(p.back), peek]
    things += [push(p.keep)] * 3 + [lambda: app.action("edit_undo").trigger()]
    yield from t.ready()
    for _ in range(45):
        thing = dice.choice(things)
        done.append(t.request.state)
        thing()
        yield dice.choice([0, 0, 5, 30, 100, 300, 900, 1500])
    QTest.mouseRelease(p.was, LEFT)
    t.notes["states"] = {s: done.count(s) for s in sorted(set(done))}
    push(p.go)()
    yield until(lambda: t.request.state in ("idle", "showing"), 10)
    push(p.discard)()
    t.check(t.request.state == "idle", f"it is {t.request.state} at the end")
    steps = 0
    while top_step(t.helper, t.doc) != t.top and steps < 100:
        yield t.idle()
        app.action("edit_undo").trigger()
        yield t.idle()
        steps += 1
    t.notes["steps"] = steps
    t.same(t.before, state(t.doc), "after taking everything back")
    yield 250
    t.like(t.was, look(), "the canvas after taking everything back", most=0)
    p.field.clear()
    yield from t.ask("copy the bee")
    t.check(t.reads()[-1] == "I copied the bee.", f"{t.reads()[-6:]}")


@case
def sixteen_bits(t):
    t.doc.setColorSpace("RGBA", "U16", t.doc.colorProfile())
    yield from t.ready()
    t.type("copy the bee")
    t.check("RGBA in 16 bits" in t.panel.hint.text(), f"it says {t.panel.hint.text()!r}")
    t.check(t.request.state == "idle" and t.panel.field.toPlainText() == "copy the bee", "it began anyway")
    t.panel.field.clear()


def run():
    return run_cases(Person)

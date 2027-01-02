# SPDX-License-Identifier: GPL-3.0-or-later
"""Somebody draws without a break on a page for print while Nyalette works on it. Run by tests/pauses.py.

Measures in every phase of an edit how long Krita stands still, and how long the pen has to wait until its
line is in the picture.
"""

import json
import os
import time
from collections import deque

from PyQt6.QtCore import QEvent, QObject, QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QEnterEvent, QTabletEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from inside import OUT, Pauses, app, canvas, log, press, until
from krita import ManagedColor
from nyalette import store
from nyalette.copies import top_step
from person import LEFT, Person
from tablet import PEN

BEE, FLOWER = [0.657, 0.176, 0.765, 0.331], [0.235, 0.122, 0.56, 0.892]
ALL = [[0, 0], [1, 0], [1, 1], [0, 1]]
BELOW = {"under": "Notes"}  # or the pen's own lines disappear
INK = {"brush": "ink", "size": 0.004, "colour": "#203040"}
HOUSE = {"picture": "a house", "layer": "House", "alone": False, **BELOW}
EDITS = {
    "copy": ["copy", {"what": "the bee", "box": BEE, "places": [{"by": [0.1, 0.45]}]}],
    "remove": ["remove", {"what": "the bee", "box": BEE}],
    "move": ["move", {"what": "the flower", "layer": "Colour", "by": [0.03, 0.02]}],
    "recolour": ["recolour", {"what": "the petals", "box": FLOWER, "colour": "#3060d0"}],
    "paint": ["paint", {"layer": "Evening", "points": ALL, "colour": "#402060", "opacity": 0.4, **BELOW}],
    "draw": [
        "draw",
        {"layer": "Ink", "strokes": ["100,950,1 500,970,9 900,950,1", "100,60,9 900,80,2"], **INK},
    ],
    "perspective": ["perspective", {"points": [[-0.4, 0.25], [1.5, 0.25]]}],
    "layer": ["layer", {"layer": "Shading", "opacity": 0.8}],
    "speedpaint": ["speedpaint", HOUSE],
    "anime": ["speedpaint", {**HOUSE, "style": "anime"}],  # it has the most layers
    "watercolour": ["speedpaint", {**HOUSE, "style": "watercolour"}],  # its paper is as large as the page
}


class Pen(QObject):
    """draws short lines on fresh ground, a point every 8 ms. waits: how long each point took to get into the
    picture, counted from when it was due: a real pen doesn't wait for Krita either"""

    EVERY, POINTS, REST, STEP = 0.008, 25, 0.12, 12
    COLOUR = 0x20, 0x40, 0xFF

    def __init__(self, person):
        super().__init__()
        self.doc, self.view = person.doc, person.view
        self.on, self.at, self.lines = False, None, 0
        self.open, self.waits = deque(), []
        self.due = 0.0
        places = [(x, y) for y in range(40, 560, 44) for x in range(1300, 6600, 360)]
        self.places = places + [(x, y) for y in range(4260, 4900, 44) for x in range(4100, 6600, 360)]
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(2)

    def take(self):
        """the brush, and the layer to draw on"""
        self.view.setCurrentBrushPreset(app.resources("preset")["b) Basic-1"])
        self.view.setBrushSize(24)
        self.view.setForeGroundColor(ManagedColor.fromQColor(QColor(*self.COLOUR), self.view.canvas()))
        self.doc.setActiveNode(self.doc.nodeByName("Notes"))

    def draw(self):
        if not self.on:
            self.on, self.due = True, max(self.due, time.perf_counter())

    def rest(self):
        """after the end of this line. Returns something to wait for"""
        self.on = False
        return until(lambda: self.at is None and not self.open, 30, every=2)

    def longest(self):
        now = time.perf_counter()
        found = self.waits + [(now - due) * 1000 for due, *_ in self.open]
        self.waits = []
        return round(max(found), 1) if found else None

    def tick(self):
        now = time.perf_counter()
        while self.open and self.there(*self.open[0][1:]):
            self.waits.append((now - self.open.popleft()[0]) * 1000)
        while now >= self.due and (self.on or self.at is not None):
            self.go_on()

    def there(self, x, y):
        blue, green, red, _ = bytes(self.doc.pixelData(x, y, 1, 1))
        return max(abs(a - b) for a, b in zip((red, green, blue), self.COLOUR, strict=True)) < 24

    def go_on(self):
        kind, left, none = QEvent.Type, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        begins = self.at is None
        if begins:
            self.at, self.place = 0, self.places[self.lines % len(self.places)]
            self.lines += 1
        x, y = self.place[0] + self.STEP * self.at, self.place[1]
        if begins:
            self.send(kind.TabletMove, x, y, 0, none, none, enter=True)
            self.send(kind.TabletPress, x, y, 0.8, left, left)
        elif self.at < self.POINTS:
            self.send(kind.TabletMove, x, y, 0.8, none, left)
        else:
            self.send(kind.TabletRelease, x - self.STEP, y, 0, left, none)
            self.at, self.due = None, self.due + self.REST
            return
        self.open.append((self.due, x, y))
        self.at, self.due = self.at + 1, self.due + self.EVERY

    def send(self, what, x, y, pressure, button, buttons, enter=False):
        c = canvas()
        pixels = self.view.flakeToImageTransform().inverted()[0]
        at = self.view.flakeToCanvasTransform().map(pixels.map(QPointF(x, y)))
        far = QPointF(c.mapToGlobal(at.toPoint()))
        if enter:  # Krita ignores a pen that hasn't come in
            QApplication.sendEvent(c, QEnterEvent(at, at, far))
        keys = Qt.KeyboardModifier.NoModifier
        QApplication.sendEvent(
            c, QTabletEvent(what, PEN, at, far, pressure, 0, 0, 0, 0, 0, keys, button, buttons)
        )


class Watch:
    """what happens from one mark to the next"""

    def __init__(self, pen):
        self.pen, self.pauses, self.rows = pen, Pauses(), {}

    def begin(self):
        self.pauses.reset()
        self.pen.longest()
        self.began = time.perf_counter()

    def mark(self, phase):
        took = round(time.perf_counter() - self.began, 2)
        self.rows[phase] = [self.pauses.longest(), self.pen.longest(), took]
        self.begin()


def edit(t, pen, name, step):
    """from the question to the undo, with the pen going on wherever a person could draw"""
    r, w = t.request, Watch(pen)
    lost = name == "perspective"  # once it is kept, the pen snaps to the guides, and its lines are elsewhere
    (OUT / "steps.json").write_text(json.dumps([step]))
    r.safety.last -= store.EVERY + 1  # every time as if the last safety copy were old
    t.type("carry it out", enter=False)
    yield 300
    w.begin()
    QTest.keyClick(t.panel.field, Qt.Key.Key_Return)
    yield until(lambda: r.host is not None, 60, every=1)
    w.mark("asking")
    pen.draw()
    yield until(lambda: r.end is not None or r.state != "working", 400, every=1)
    w.mark("working")
    yield pen.rest()
    yield until(lambda: r.state == "showing" and not r.preview.old, 60, every=1)
    w.mark("showing it")
    if r.state != "showing":
        log(name, wrong=f"it is {r.state}: {t.reads()}")
        return
    pen.draw()
    yield 1000
    yield pen.rest()
    w.mark("drawing over it")
    yield until(lambda: not r.preview.old, 60, every=1)
    w.mark("showing it again")
    QTest.mousePress(t.panel.was, LEFT)
    yield 150
    QTest.mouseRelease(t.panel.was, LEFT)
    yield 150
    w.mark("before")
    yield until(lambda: not store.saving(), 120)
    w.begin()
    QTest.mouseClick(t.panel.keep, LEFT)
    lost or pen.draw()
    yield until(lambda: r.state == "idle", 60, every=1)
    yield 400
    yield pen.rest()
    yield t.idle()
    w.mark("keeping")
    for _ in range(20):  # the lines that have come after it
        if top_step(t.helper, t.doc) == r.kept:
            break
        press("edit_undo")
        yield 30
        yield t.idle()
    yield 300
    w.begin()
    press("edit_undo")
    lost or pen.draw()
    yield 700
    yield pen.rest()
    yield t.idle()
    w.mark("undoing")
    log(name, phases=w.rows, note=r.turn.note, steps=[s.text for s in r.turn.steps], lines=pen.lines)
    press("edit_undo")
    yield 300
    yield t.idle()


def watched(t, pen):
    """she paints like a person and the canvas goes with her, until you begin to draw"""
    r, w = t.request, Watch(pen)
    (OUT / "steps.json").write_text(json.dumps([EDITS["speedpaint"]]))
    t.type("carry it out")
    yield until(lambda: r.follow is not None, 120, every=1)
    w.begin()
    yield until(lambda: r.state != "working", 8, every=1)
    w.mark("the canvas follows")
    still = r.follow is not None and not r.follow.theirs
    pen.draw()
    yield 2000
    yield pen.rest()
    w.mark("your pen comes")
    log("watching her", phases=w.rows, lines=pen.lines, **({} if still else {"wrong": "it didn't follow"}))
    if r.state == "working":
        QTest.mouseClick(t.panel.go, LEFT)
    elif r.state == "showing":
        QTest.mouseClick(t.panel.discard, LEFT)
    yield until(lambda: r.state == "idle", 60)
    yield t.idle()


def itself(t, pen):
    """to compare with: Krita alone, when you hide a layer as large as the page and show it again"""
    lowest, yours, w = t.doc.rootNode().childNodes()[0], t.doc.nodeByName("Notes"), Watch(pen)
    for phase in "hiding a layer", "showing it again":
        t.doc.setActiveNode(lowest)
        yield 300
        yield t.idle()
        w.begin()
        press("toggle_layer_visibility")
        t.doc.setActiveNode(yours)  # the pen draws there
        pen.draw()
        yield 1000
        yield pen.rest()
        yield t.idle()
        w.mark(phase)
    log("Krita itself", phases=w.rows, visible=lowest.visible())


def run():
    began = time.perf_counter()
    t = Person("pauses")
    yield from t.make_room()
    pen = Pen(t)
    pen.take()
    yield 3000
    yield t.idle()
    c = canvas()
    log(
        "ready",
        took=round(time.perf_counter() - began, 1),
        canvas=[c.width(), c.height()],
        size=[t.doc.width(), t.doc.height()],
    )
    w = Watch(pen)
    w.begin()
    pen.draw()
    yield 2000
    yield pen.rest()
    w.mark("only the pen")
    log("without Nyalette", phases=w.rows)
    yield from itself(t, pen)
    yield from watched(t, pen)
    for name in os.environ.get("ONLY", "").split() or EDITS:
        yield from edit(t, pen, name, EDITS[name])
    log("done", squares=t.helper.call("ny_squares"))

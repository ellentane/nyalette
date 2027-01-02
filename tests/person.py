# SPDX-License-Identifier: GPL-3.0-or-later
"""For jobs in which somebody uses Nyalette: types, presses and looks."""

import gc
import json
import os
from pathlib import Path

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QEnterEvent, QInputDevice, QPointingDevice, QPointingDeviceUniqueId, QTabletEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from cases import Case, helper
from inside import OUT, app, canvas, close, kids, look, nodes, outdated, press, state, until
from nyalette.copies import Copies, Shown, top_step
from nyalette.ontop import Still
from nyalette.partner import nyalette

REPO = Path(os.environ["NYALETTE_TESTS"]).parent
LEFT = Qt.MouseButton.LeftButton
CAN = QInputDevice.Capability
PEN = QPointingDevice(
    "test pen",
    77,
    QInputDevice.DeviceType.Stylus,
    QPointingDevice.PointerType.Pen,
    CAN.Position | CAN.Pressure | CAN.Hover,
    1,
    3,
    "",
    QPointingDeviceUniqueId.fromNumericId(77),
)


def worker(*program):
    """how Krita starts it"""
    return lambda: ([str(REPO / ".venv/bin/python"), *program], str(REPO / "worker"))


INSTALLED = worker("-m", "nyalette_worker")
PREPARED = worker(str(REPO / "tests/krita/worker_script.py"))  # with answers of its own, instead of a model


def hidden():
    """how many sets of hidden copies there are"""
    return sum(isinstance(x, Copies | Shown | Still) for x in gc.get_objects())


class Person(Case):
    """somebody who sees t.panel and the canvas"""

    def __init__(self, name, start=PREPARED):
        nyalette().link.start = start
        self.squares = helper().call("ny_squares")
        super().__init__(name)
        self.panel = next(d for d in app.dockers() if d.objectName() == "nyalette")
        self.panel.show()
        app.activeWindow().qwindow().move(0, 0)  # or a part of it lies outside the screen

    @property
    def request(self):
        return self.panel.request

    def ready(self, on=None):
        """remembers how everything is before. on: the layer you are on"""
        if on:
            self.doc.setActiveNode(self.layer(on))
        yield self.idle()
        yield 250
        self.before, self.was, self.top = state(self.doc), look(), top_step(self.helper, self.doc)

    def make_room(self, high=430):
        """at first the panel is low. Somebody who uses it makes it taller, and then nothing in it moves"""
        window = app.activeWindow().qwindow()
        window.resizeDocks([self.panel], [high], Qt.Orientation.Vertical)
        yield 300

    def idle(self):
        return until(lambda: self.helper.call("ny_idle", self.doc) == 1)

    def type(self, words, enter=True):
        QTest.mouseClick(self.panel.field.viewport(), LEFT)
        QTest.keyClicks(self.panel.field, words)
        if enter:
            QTest.keyClick(self.panel.field, Qt.Key.Key_Return)

    def pen(self, points, idle=True):
        """draws on the canvas. points: in pixels of the drawing. idle: some tools keep something open"""
        c, kind = canvas(), QEvent.Type
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        send, at = self.pen_event, self.on_canvas(points[0])  # Krita ignores a pen that hasn't come in
        QApplication.sendEvent(c, QEnterEvent(at, at, QPointF(c.mapToGlobal(at.toPoint()))))
        send(kind.TabletMove, points[0], 0, none, none)
        yield 30
        send(kind.TabletPress, points[0], 0.7, left, left)
        for p in points[1:]:
            yield 5
            send(kind.TabletMove, p, 0.7, none, left)
        yield 5
        send(kind.TabletRelease, points[-1], 0, left, none)
        yield 200
        if idle:
            yield self.idle()

    def on_canvas(self, point):
        """where a pixel of the drawing is at the moment"""
        pixel = self.view.flakeToImageTransform().inverted()[0].map(QPointF(*point))
        return self.view.flakeToCanvasTransform().map(pixel)

    def pen_event(self, what, point, pressure, button, buttons):
        c, at, keys = canvas(), self.on_canvas(point), Qt.KeyboardModifier.NoModifier
        far = QPointF(c.mapToGlobal(at.toPoint()))
        e = QTabletEvent(what, PEN, at, far, pressure, 0, 0, 0, 0, 0, keys, button, buttons)
        QApplication.sendEvent(c, e)

    def click(self, button):
        self.check(button.isVisible() and button.isEnabled(), f"{button.text()!r} can't be pressed")
        QTest.mouseClick(button, LEFT)

    def becomes(self, state, seconds=20):
        yield until(lambda: self.request.state == state, seconds)
        self.check(self.request.state == state, f"it is {self.request.state}, not {state}: {self.reads()}")
        yield 200
        if self.panel.isVisible():  # a busy computer needs longer to draw it
            yield until(lambda: outdated(self.panel.widget()) < 40, 3)
            old = outdated(self.panel.widget())
            self.notes["outdated"] = max(old, self.notes.get("outdated", 0))
            self.check(old < 40, f"{old} pixels of the panel weren't drawn again")  # the text cursor blinks

    def ask(self, words, then="showing"):
        self.type(words)
        self.check(self.request.state == "working", f"it doesn't work on {words!r}")
        yield from self.becomes(then)

    def have(self, *steps, keep=True, then="showing"):
        """asks for something and keeps it. steps: the plan that the model would make of it"""
        (OUT / "steps.json").write_text(json.dumps(steps))
        yield from self.ask("carry it out", then)
        if keep:
            self.click(self.panel.keep)
            yield from self.becomes("idle")
            yield self.idle()

    def keys(self):
        """where in the window the keys go"""
        return app.activeWindow().qwindow().focusWidget()

    def undo(self, times=1):
        for _ in range(times):
            yield self.idle()  # Krita ignores the keys while it is busy
            press("edit_undo")
        yield self.idle()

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

    def layer(self, name):
        return next(n for n in nodes(self.doc.rootNode()) if n.name() == name)

    def bounds(self, name):
        """where something is painted on a layer: left, top, width, height"""
        return self.layer(name).bounds().getRect()

    def group(self, name, *inside):
        """puts layers into a new group, above the first of them"""
        group = self.doc.createGroupLayer(name)
        layers = [self.layer(x) for x in inside]
        layers[0].parentNode().addChildNode(group, layers[0])
        for x in layers:
            x.remove()
            group.addChildNode(x, (kids(group) or [None])[-1])
        self.doc.refreshProjection()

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
        yield until(
            lambda: not self.nyalette.busy and self.doc not in [q.doc for q in self.nyalette.requests], 5
        )
        yield until(lambda: self.helper.call("ny_squares") <= self.squares, 5)
        left = self.helper.call("ny_squares") - self.squares
        self.check(left <= 0, f"{left} squares of hidden copies are still in the memory")

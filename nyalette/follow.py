# SPDX-License-Identifier: GPL-3.0-or-later
"""While Nyalette paints, the canvas goes where she looks: near for an eye, back for the whole, turned for a
long line, mirrored to find what is crooked.

It is only lent to her. As soon as a pen comes near or you press something, it is yours again and lies as you
had left it. If you zoom or scroll, it stays where that takes you. She doesn't get it back for this painting.
"""

import math
import time
from typing import NamedTuple

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtWidgets import QMdiArea, QWidget
from PyQt6.sip import isdeleted

from krita import Krita

EVERY = 25  # milliseconds between two steps
SOFT = 0.11  # seconds in which the canvas comes two thirds of the way
LARGEST = 16777215  # Qt's own limit for a widget
CANVASES = "KisOpenGLCanvas2", "KisQPainterCanvas"
Kind = QEvent.Type
PEN = {Kind.TabletMove, Kind.TabletPress}  # also when it only hovers
PRESSED = {Kind.TabletPress, Kind.MouseButtonPress, Kind.MouseButtonDblClick, Kind.TouchBegin}
REST = {Kind.TabletMove, Kind.MouseMove, Kind.TouchUpdate}
RELEASED = {Kind.TabletRelease, Kind.MouseButtonRelease, Kind.TouchEnd, Kind.TouchCancel}


class Lies(NamedTuple):
    """how the canvas lies: what is in its middle, in pixels of the drawing, how large, and how turned"""

    x: float
    y: float
    zoom: float
    turned: float
    mirrored: bool

    def near(self, other):
        size = max(self.zoom, other.zoom)
        return (
            math.hypot(self.x - other.x, self.y - other.y) * size < 1.5
            and abs(math.log(self.zoom / other.zoom)) < 0.004
            and abs(around(self.turned - other.turned)) < 0.2
            and self.mirrored == other.mirrored
        )


def around(angle):
    """the same angle, the short way"""
    return (angle + 180) % 360 - 180


class Follow(QObject):
    """for one painting in one drawing"""

    def __init__(self, doc):
        super().__init__()
        self.doc, self.widget = doc, None
        self.view = self._view()
        self.before = self.goal = self.at = None  # your own view, where she looks, and where it is by now
        self.middle = None  # of your own view, as Krita counts it
        self.theirs, self.eaten, self.ends, self.then = False, False, False, time.monotonic()
        self.timer = QTimer(self)
        self.timer.setInterval(EVERY)
        self.timer.timeout.connect(self._step)

    # ---- what happens to it
    def look(self, x, y, wide, high, turned, mirrored):
        """she looks somewhere else. x, y: at the middle of her screen, wide, high: what fits on it, all as
        parts of the drawing"""
        if self.theirs or self.ends or not self._there():
            return
        if self.before is None:
            self.widget = self._widget()
            if not self.widget:
                self.theirs = True
                return
            self.before = self.at = self._lies()
            self.middle = self.view.canvas().preferredCenter()
            self.widget.installEventFilter(self)
        w, h = self.doc.width(), self.doc.height()
        size = min(self.widget.width() / (wide * w), self.widget.height() / (high * h))
        m = self._shown()  # where everything is shown larger, the size of a pixel isn't the zoom
        zoom = self.view.canvas().zoomLevel() * size / math.hypot(m.m11(), m.m12())
        # Krita counts the angle from the other side when the canvas is mirrored
        self.goal = Lies(x * w, y * h, zoom, -turned if mirrored else turned, mirrored)
        self._start()

    def end(self):
        """the painting is done, so the canvas glides back"""
        if self.before is None or self.theirs or not self._there():
            self._leave()
            return
        self.goal, self.ends = self.before, True
        self._start()

    def let_go(self, back=True):
        """it is yours at once. back: as you had left it"""
        if self.before is not None and not self.theirs and back and self._there():
            self._put(self.before)
        self._leave()

    # ---- you
    def eventFilter(self, _, e):
        kind = e.type()
        if self.eaten:  # all of a stroke that began while the canvas lay as she wanted it
            self.eaten = kind not in RELEASED
            if not self.eaten:
                self.widget.removeEventFilter(self)
            return self._eat(e) if kind in REST | RELEASED | PRESSED else False
        if self.theirs:
            return False
        if kind in PRESSED:  # where would that go? You have aimed at something that isn't there any more
            self.let_go()
            self.eaten = True
            self.widget.installEventFilter(self)
            return self._eat(e)
        if kind in PEN:
            self.let_go()
        elif kind in (Kind.Wheel, Kind.NativeGesture):
            self.let_go(back=False)
        return False

    def _eat(self, e):
        e.accept()  # or Qt makes a mouse of the pen and tries it once more
        return True

    # ---- the canvas
    def _view(self):
        window = Krita.instance().activeWindow()
        view = window.activeView() if window else None
        return view if view and view.document() == self.doc else None

    def _there(self):
        """is the drawing still in front? If you look at another one, this view is none of her business"""
        return self.view is not None and self._view() is not None

    def _widget(self):
        area = Krita.instance().activeWindow().qwindow().findChild(QMdiArea)
        inside = area.activeSubWindow() if area else None
        all_ = inside.findChildren(QWidget) if inside else []
        return next((w for w in all_ if w.metaObject().className() in CANVASES), None)

    def _messages(self):
        """what Krita says over the canvas: "Zoom: 133 %", again and again"""
        near = self.widget.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
        return [x for x in near if x.metaObject().className() == "KisFloatingMessage"]

    def _shown(self):
        """from a pixel of the drawing to its place on the canvas"""
        return self.view.flakeToImageTransform().inverted()[0] * self.view.flakeToCanvasTransform()

    def _lies(self):
        c = self.view.canvas()
        middle = self._shown().inverted()[0].map(QPointF(self.widget.width() / 2, self.widget.height() / 2))
        return Lies(middle.x(), middle.y(), c.zoomLevel(), c.rotation(), c.mirror())

    def _centre(self, x, y):
        """this pixel of the drawing as the centre that Krita wants to have: it counts from the corner of the
        frame around the turned page, and only then divides by the zoom"""
        shown, size = self._shown(), self.view.flakeToImageTransform().m11()
        frame = shown.mapRect(QRectF(0, 0, self.doc.width(), self.doc.height()))
        return (shown.map(QPointF(x, y)) - frame.topLeft()) * size

    def _put(self, to):
        c = self.view.canvas()
        if to.mirrored != c.mirror():
            c.setMirror(to.mirrored)
        if abs(around(to.turned - c.rotation())) > 0.01:
            c.setRotation(to.turned)
        if abs(to.zoom / c.zoomLevel() - 1) > 1e-5:
            c.setZoomLevel(to.zoom)
        c.setPreferredCenter(self.middle if to is self.before else self._centre(to.x, to.y))
        self.at = self._lies()
        for message in self._messages():  # hiding it isn't enough: Krita shows it again with the next number
            message.setMaximumSize(1, 1)

    def _start(self):
        if not self.timer.isActive():
            self.then = time.monotonic()
            self.timer.start()

    def _step(self):
        if not self._there():
            self._leave()
            return
        if not self._lies().near(self.at):  # somebody has used the keys or the slider for it
            self.let_go(back=False)
            return
        now = time.monotonic()
        k, self.then = 1 - math.exp(-(now - self.then) / SOFT), now
        a, b = self.at, self.goal
        turned = a.turned + k * around(b.turned - a.turned) if a.mirrored == b.mirrored else b.turned
        new = Lies(
            a.x + k * (b.x - a.x),
            a.y + k * (b.y - a.y),
            a.zoom * (b.zoom / a.zoom) ** k,
            turned,
            b.mirrored,
        )
        there = new.near(b)
        self._put(b if there else new)
        if there:
            self.timer.stop()
            if self.ends:
                self._leave()

    def _leave(self):
        self.timer.stop()
        self.theirs = True
        if not self.widget or isdeleted(self.widget):
            return
        for message in self._messages():
            message.hide()
            message.setMaximumSize(LARGEST, LARGEST)
        if not self.eaten:
            self.widget.removeEventFilter(self)

# SPDX-License-Identifier: GPL-3.0-or-later
"""The preview over the canvas looks exactly like the drawing after Keep, and gives way where you paint."""

import numpy as np
from PyQt6.QtGui import QColor, QImage

from cases import Case, case, run_cases
from inside import OUT, app, close, differences, look, paint, state, tabs, until
from kriter.copies import Copies, idle
from kriter.preview import Preview


def save(name, pixels):
    p = np.ascontiguousarray(pixels.clip(0, 255).astype(np.uint8))
    QImage(p.tobytes(), p.shape[1], p.shape[0], p.shape[1] * 3, QImage.Format.Format_RGB888).save(
        str(OUT / name)
    )


def box(node, colour, x, y, w, h):
    c = QColor(colour)
    node.setPixelData(bytes([c.blue(), c.green(), c.red(), c.alpha()]) * (w * h), x, y, w, h)


class Over(Case):
    """an edit that is shown over the canvas"""

    def settle(self):
        yield idle(self.helper, self.doc)
        yield 250

    def begin(self, edit):
        """an edit on the hidden copy, shown over the canvas"""
        yield from self.settle()
        self.before, self.was = state(self.doc), look()
        self.copies = yield from Copies.make(self.helper, self.doc)
        edit(self.copies.work)
        self.copies.work.refreshProjection()
        self.preview = Preview(self.helper, self.doc)
        yield from self.show()

    def show(self):
        self.shown = yield from self.copies.show()
        self.check((yield from self.preview.show(self.shown)), "it should have been shown")
        yield 150

    def keep(self):
        yield from self.copies.keep("Kriter: a test")
        self.preview.close()
        yield from self.settle()

    def end(self):
        yield from self.shown.close()
        yield from self.copies.close()
        yield from close(self.doc)


def an_edit(doc):
    """something new, something gone and something see-through"""
    by = doc.nodeByName
    box(by("Lines"), "#000000", 300, 700, 211, 77)
    box(by("Lines"), "#00000000", 500, 300, 240, 260)
    box(by("Colour"), "#803060e0", 900, 640, 500, 300)
    new = doc.createNode("New", "paintlayer")
    doc.rootNode().addChildNode(new, None)
    box(new, "#40a020", 1300, 60, 130, 150)
    by("Bee").setVisible(False)


VIEWS = {
    "whole": lambda c: None,
    "actual size": lambda c: c.setZoomLevel(1.0),
    "large": lambda c: c.setZoomLevel(3.0),
    "small": lambda c: c.setZoomLevel(0.21),
    "a third": lambda c: c.setZoomLevel(0.33),
    "turned": lambda c: (c.setZoomLevel(0.7), c.setRotation(33)),
    "mirrored": lambda c: (c.setZoomLevel(0.5), c.setMirror(True)),
}


@case
def the_same_as_kept(t):
    yield from t.begin(an_edit)
    seen = {}
    for name, turn in VIEWS.items():
        turn(t.view.canvas())
        yield 250
        seen[name] = look()
    t.check(differences(t.before, state(t.doc)) == [], "the drawing changed before it was kept")
    yield from t.keep()
    c = t.view.canvas()
    c.setMirror(False), c.resetRotation(), c.setZoomLevel(0.5)
    yield 100
    for name, turn in VIEWS.items():
        if name == "whole":
            continue
        turn(c)
        yield 250
        # where the picture is made smaller, edges are smoothed a little differently
        t.like(seen[name], look(), name, most=2 if name in ("actual size", "large") else 24, share=0.001)
    save("shown.png", seen["whole"])


@case
def something_to_see(t):
    yield from t.begin(an_edit)
    d = np.abs(look() - t.was).max(-1) > 12
    t.check(0.02 < d.mean() < 0.5, f"{d.mean():.1%} of the canvas changed")
    t.check(all(x + w <= 1600 and y + h <= 1200 for x, y, w, h in t.preview.rects), f"{t.preview.rects}")
    t.preview.before(True)
    yield 150
    t.like(look(), t.was, "before")
    t.preview.before(False)
    yield 150
    t.check((np.abs(look() - t.was).max(-1) > 12).mean() == d.mean(), "it should be back")
    t.preview.close()
    yield 150
    t.like(look(), t.was, "discarded")
    t.check(differences(t.before, state(t.doc)) == [], "the drawing changed")


@case
def nothing_behind(t):
    t.doc.nodeByName("Paper").setVisible(False)
    t.doc.refreshProjection()
    yield from t.begin(an_edit)
    t.view.canvas().setZoomLevel(1.0)
    yield 250
    shown = look()
    yield from t.keep()
    t.like(shown, look(), "chequered")


@case
def you_paint_there(t):
    yield from t.begin(an_edit)
    t.view.canvas().setZoomLevel(0.5)
    yield 250
    whole = look()
    node = t.doc.nodeByName("Lines")
    paint(t.view, node, [(320, 720), (480, 760)], size=30, colour="#e01010")
    yield until(lambda: t.preview.old, 5)
    yield from t.settle()
    now = look()
    red = (now[..., 0] > 180) & (now[..., 1] < 90) & (now[..., 2] < 90)
    t.check(red.sum() > 300, f"your stroke can't be seen: {red.sum()}")
    ys, xs = np.nonzero(np.abs(now - whole).max(-1) > 12)
    t.check(np.ptp(xs) < 200 and np.ptp(ys) < 200, "more disappeared than the part in which you paint")
    old = t.shown
    yield from t.show()
    yield from old.close()
    t.check(not t.preview.old, "it should be up to date")
    again = look()
    t.check(
        ((again[..., 0] > 180) & (again[..., 1] < 90)).sum() > 300, "your stroke is missing in the new one"
    )
    yield from t.keep()
    t.like(again, look(), "after both", most=24, share=0.002)


@case
def you_paint_while_it_is_prepared(t):
    yield from t.settle()
    t.copies = yield from Copies.make(t.helper, t.doc)
    an_edit(t.copies.work)
    t.copies.work.refreshProjection()
    t.preview = Preview(t.helper, t.doc)
    t.shown = yield from t.copies.show()
    paint(t.view, t.doc.nodeByName("Lines"), [(320, 720), (480, 760)], size=30)
    yield from t.settle()
    t.check(not (yield from t.preview.show(t.shown)), "it would have hidden your stroke")
    t.check(t.helper.call("kr_shown", t.doc) == 0, "nothing may be shown")


@case
def two_windows_and_closing(t):
    tab = tabs().activeSubWindow()
    other = app.activeWindow().addView(t.doc)
    app.activeWindow().showView(other)
    yield from t.begin(an_edit)
    first = look()
    tabs().setActiveSubWindow(tab)
    yield 300
    t.check((np.abs(look() - t.was).max(-1) > 12).mean() > 0.02, "it is missing in the other window")
    t.check((np.abs(first - t.was).max(-1) > 12).mean() > 0.02, "it is missing in the window in front")


def run():
    return run_cases(Over)

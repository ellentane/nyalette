# SPDX-License-Identifier: GPL-3.0-or-later
"""The preview over the canvas looks exactly like the drawing after Keep, and gives way where you paint."""

from itertools import pairwise

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QGroupBox, QLineEdit, QTableView, QWidget

from cases import Case, case, run_cases, seen
from inside import (
    OUT,
    app,
    box,
    canvas,
    close,
    differences,
    look,
    open_drawing,
    paint,
    save,
    state,
    tabs,
    until,
)
from krita import Document
from nyalette.copies import Copies, idle
from nyalette.preview import Preview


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

    def grow(self, *where, colour="#3060c0"):
        """one more thing on the hidden copy, while the edit is still being made"""
        box(self.copies.work.nodeByName("Lines"), colour, *where)
        self.copies.work.refreshProjection()
        yield idle(self.helper, self.copies.work)
        self.preview.grow(self.copies)
        yield until(lambda: not self.preview.growing.running, 5)
        yield 150

    def show(self):
        self.shown = yield from self.copies.show()
        self.check((yield from self.preview.show(self.shown)), "it should have been shown")
        yield 150

    def again(self):
        yield from self.shown.close()
        yield from self.show()

    def keep(self):
        yield from self.copies.keep("Nyalette: a test")
        self.preview.close()
        yield from self.settle()

    def end(self):
        if self.doc:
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


def opengl():
    return canvas().metaObject().className() == "KisOpenGLCanvas2"


def edges():
    """how much of the canvas may differ where the picture is made smaller: edges are smoothed a little
    differently. The plain canvas does that in a way of its own"""
    return 0.001 if opengl() else 0.005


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
        most = 2 if name in ("actual size", "large") else 24
        t.like(seen[name], look(), name, most, share=edges())
    save("shown.png", seen["whole"])


def dock(name):
    return next(d for d in app.dockers() if d.objectName() == name)


def as_printed(on):
    """and what can't be printed is marked"""
    for name in "softProof", "gamutCheck":
        if app.action(name).isChecked() != on:
            app.action(name).trigger()


def only_red(on):
    rows = dock("ChannelDocker").findChild(QTableView).model()
    for i in range(2):
        rows.setData(rows.index(i, 0), 0 if on else 2, Qt.ItemDataRole.CheckStateRole)


COLOURS = """ocio_profile_version: 1
strictparsing: true
luma: [0.2126, 0.7152, 0.0722]
roles: {default: screen, reference: linear, scene_linear: linear}
displays:
  Screen:
    - !<View> {name: Plain, colorspace: screen}
colorspaces:
  - !<ColorSpace>
    name: screen
    bitdepth: 8ui
    isdata: false
    to_reference: !<ExponentTransform> {value: [2.2, 2.2, 2.2, 1]}
  - !<ColorSpace>
    name: linear
    bitdepth: 32f
    isdata: false
"""


def lut(on, **values):
    """the docker for people who work with colours of their own"""
    panel = dock("LutDocker")
    panel.findChild(QGroupBox, "m_chkUseOcio").setChecked(on)
    for name, value in values.items():
        panel.findChild(QWidget, name).setProperty("value", value)
    if not opengl():  # this one only looks at the docker when some setting changes
        app.action("enable_sap").trigger()
        app.action("enable_sap").trigger()


def brighter(on):
    (OUT / "colours.ocio").write_text(COLOURS)
    panel = dock("LutDocker")
    lut(on)
    panel.findChild(QLineEdit, "m_txtConfigurationPath").setText(str(OUT / "colours.ocio"))
    panel.findChild(QComboBox, "m_colorManagement").setCurrentIndex(1 if on else 0)
    lut(on, m_exposureDoubleWidget=0.8 if on else 0.0)


def green_as_grey(on):
    lut(on)
    dock("LutDocker").findChild(QComboBox, "m_cmbComponents").setCurrentIndex(3 if on else 1)


@case
def as_on_your_screen(t):
    """what your canvas makes of the colours, the preview makes of them as well"""
    ways = {"only red": only_red, "brighter": brighter, "green as grey": green_as_grey}
    if opengl():  # the other one can't do this
        ways["as printed"] = as_printed
    for name in "ChannelDocker", "LutDocker":
        dock(name).show()
    yield 500
    yield from t.begin(an_edit)
    t.view.canvas().setZoomLevel(1.0)
    yield 400
    plain, shown = look(), {}
    for name, switch in ways.items():
        switch(True)
        yield 800
        t.check(t.preview.old, f"{name}: the preview doesn't notice it")
        yield from t.again()
        shown[name] = look()
        save(f"{name}.png", shown[name])
        switch(False)
        yield 800
    yield from t.again()
    t.like(look(), plain, "as it was", most=0)
    brighter(True)
    yield 800
    yield from t.again()
    t.check(not t.preview.old, "it should be up to date")
    lut(True, m_exposureDoubleWidget=0.7)
    yield 400
    t.check(t.preview.old, "the preview doesn't notice a little less light")
    brighter(False)
    yield 800
    yield from t.keep()
    for name, switch in ways.items():
        switch(True)
        yield 800
        t.like(shown[name], look(), name, most=2)
        switch(False)
        yield 800
        t.check(seen(plain[: len(shown[name])], shown[name][: len(plain)]) > 0.001, f"{name} does nothing")


@case
def it_grows(t):
    """you can watch it, and in the end it looks as if it had been shown all at once"""
    yield from t.begin(lambda doc: None)
    t.view.canvas().setZoomLevel(0.5)
    yield 250
    was, much = look(), [0]
    for where in ((100, 100, 200, 150), (700, 500, 220, 300), (180, 160, 240, 100), (1250, 900, 200, 150)):
        yield from t.grow(*where)
        much.append(seen(was))
    t.check(all(b > a + 0.002 for a, b in pairwise(much)), f"it doesn't grow: {much}")
    yield from t.grow(700, 500, 220, 300, colour="#00000000")
    yield from t.grow(0, 0, 60, 60, colour="#c03030")
    grown, old = look(), t.shown
    t.check(differences(t.before, state(t.doc)) == [], "the drawing changed")
    yield from t.show()
    yield from old.close()
    t.like(grown, look(), "grown and all at once", most=0, share=0)


@case
def it_grows_while_you_change_the_colours(t):
    """nothing stays in the colours from before"""
    dock("ChannelDocker").show()
    yield 300
    yield from t.begin(lambda doc: None)
    t.view.canvas().setZoomLevel(0.5)
    yield 250
    yield from t.grow(100, 100, 200, 150)
    only_red(True)
    yield 600
    yield from t.grow(700, 500, 220, 300)
    grown, old = look(), t.shown
    yield from t.show()
    yield from old.close()
    t.like(grown, look(), "grown and all at once", most=0, share=0)
    only_red(False)
    yield 600


@case
def you_paint_while_it_grows(t):
    """the preview keeps away from there, and in the end the edit is around what you have painted"""

    def much(red, blue):
        c = look()
        return int((((c[..., 0] > 180) == red) & ((c[..., 2] > 150) == blue) & (c[..., 1] < 110)).sum())

    yield from t.begin(lambda doc: None)
    t.view.canvas().setZoomLevel(0.5)
    yield 250
    yield from t.grow(1250, 900, 200, 150)
    paint(t.view, t.doc.nodeByName("Lines"), [(320, 720), (480, 760)], size=30, colour="#e01010")
    yield from t.settle()
    yours = much(red=True, blue=False)
    t.check(yours > 300, f"your stroke can't be seen: {yours}")
    yield from t.grow(280, 680, 260, 140)
    yield from t.grow(900, 100, 200, 150)
    now, edit = much(red=True, blue=False), much(red=False, blue=True)
    t.check(now == yours, f"the edit covers what you have painted: {now} of {yours}")
    old = t.shown
    yield from t.show()
    yield from old.close()
    now, whole = much(red=True, blue=False), much(red=False, blue=True)
    # its soft edge lies on blue now instead of white
    t.check(
        abs(now / yours - 1) < 0.05, f"in the end the edit covers what you have painted: {now} of {yours}"
    )
    t.check(whole > edit + 3000, f"the edit isn't around it in the end: {whole}, before that {edit}")


@case
def you_paint_while_it_is_about_to_grow(t):
    yield from t.begin(lambda doc: None)
    t.view.canvas().setZoomLevel(0.5)
    yield 250
    box(t.copies.work.nodeByName("Lines"), "#3060c0", 280, 680, 260, 140)
    t.copies.work.refreshProjection()
    yield idle(t.helper, t.copies.work)
    # what grow() does, only that preparing it takes longer than your stroke
    job = t.helper.start("ny_compare", t.doc, t.copies.start, t.copies.work, 1)
    paint(t.view, t.doc.nodeByName("Lines"), [(320, 720), (480, 760)], size=30, colour="#e01010")
    yield from t.settle()
    yield job
    t.helper.call("ny_show", t.doc, t.helper.call("ny_updates", t.doc))
    yield 150
    now = look()
    red = (now[..., 0] > 180) & (now[..., 1] < 90) & (now[..., 2] < 90)
    t.check(red.sum() > 300, f"your stroke can't be seen: {red.sum()}")


@case
def closed_while_it_is_read(t):
    """Krita takes a drawing apart when it is closed, and a job in the background would read what is gone"""
    yield from t.begin(lambda doc: box(doc.nodeByName("Lines"), "#3060c0", 0, 0, 1600, 1200))
    for _ in range(20):  # they wait for each other, so the last one takes a while
        job = t.helper.start("ny_compare", t.doc, t.copies.start, t.copies.work, 0)
    running = []
    for d in (t.copies.start, t.copies.work):
        d.close = lambda d=d: (running.append(t.helper.library.ny_job(job.number) == 0), Document.close(d))
    yield from t.copies.close()
    t.check(running == [False, False], f"closed while a job was reading it: {running}")


@case
def nothing_left_in_memory(t):
    """also if you close the drawing while a result lies over it"""
    yield from t.begin(an_edit)
    yield from t.shown.close()
    yield from t.copies.close()
    yield from close(t.doc)
    yield 500
    t.preview.close()
    left = t.helper.call("ny_squares")
    t.doc, _ = open_drawing(OUT / "drawing.ora")
    t.helper.call("ny_watch", t.doc)  # with this, Nyalette looks at another drawing
    yield 500
    yield from close(t.doc)
    t.doc = None
    yield 500
    now = t.helper.call("ny_squares")
    t.check(left == now, f"{left - now} squares were still there")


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
    t.like(again, look(), "after both", most=24, share=2 * edges())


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
    t.check(t.helper.call("ny_shown", t.doc) == 0, "nothing may be shown")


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


@case
def another_window(t):
    """you open it while a result is shown"""
    yield from t.begin(an_edit)
    app.activeWindow().showView(app.activeWindow().addView(t.doc))
    yield 500
    there = look()
    t.preview.before(True)
    yield 200
    t.check(seen(there) > 0.02, "it is missing in the new window")


def run():
    return run_cases(Over)

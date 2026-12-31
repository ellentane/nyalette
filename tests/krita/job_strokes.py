# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines are drawn by Krita's brushes, but never by yours, and none of them has holes."""

import hashlib
import os

import numpy as np
from PyQt6.QtGui import QColor

from cases import case, run_cases
from inside import app
from krita import ManagedColor, Selection
from nyalette.host import BRUSHES
from orders import Orders


def wave(x, y, points=30, step=20.0):
    """a wavy line that gets stronger"""
    i = np.arange(points)
    return np.stack([x + step * i, y + 15.0 * (i % 7), 0.2 + 0.75 * i / points, 12.0 * i], 1)


def drawn(t):
    """what each brush makes of two lines that cross each other"""
    found = {}
    for brush in BRUSHES:
        new = (yield from t.host.carry("add", name=brush, above=t.id("Bee")))["id"]
        yield from t.draw(new, brush, wave(150, 500))
        yield from t.draw(new, brush, wave(150, 540), colour=0x30A0E0)
        found[brush] = yield from t.read(new, [0, 0, 1600, 1200])
    return found


def outline(pixels):
    """how much ink there is, where its middle is and how far it spreads"""
    ink = pixels[..., 3].astype(float)
    much, out = ink.sum(), []
    for axis in (0, 1):
        along, at = ink.sum(axis), np.arange(ink.shape[1 - axis])
        middle = (along * at).sum() / max(much, 1)
        out += [middle, np.sqrt((along * (at - middle) ** 2).sum() / max(much, 1))]
    return much, np.array(out)


def like(brush, a, b):
    """the grain of the pencil is different every time. Among 60 equal lines the ink differed by 0.4% and
    the middle and the spread by 0.4 pixels"""
    if brush != "pencil":
        return (a == b).all()
    (much, where), (now, there) = outline(a), outline(b)
    return abs(now / much - 1) < 0.02 and np.abs(where - there).max() < 2


@case
def your_brush_has_no_say(t):
    """not even if it is the same one that Nyalette draws with"""
    view, canvas = t.view, t.view.canvas()
    view.setCurrentBrushPreset(app.resources("preset")[BRUSHES["soft"]])
    menu = lambda name: lambda: app.action(name).trigger()  # noqa: E731

    def select():
        s = Selection()
        s.select(0, 0, 300, 1200, 255)
        t.doc.setSelection(s)

    red = ManagedColor.fromQColor(QColor("red"), canvas)
    you = {
        "eraser": (lambda: view.setEraserMode(True), lambda: view.setEraserMode(False)),
        "mirrored": (menu("hmirror_action"), menu("hmirror_action")),
        "upside down": (menu("vmirror_action"), menu("vmirror_action")),
        "alpha lock": (lambda: view.setGlobalAlphaLock(True), lambda: view.setGlobalAlphaLock(False)),
        "multiply": (
            lambda: view.setCurrentBlendingMode("multiply"),
            lambda: view.setCurrentBlendingMode("normal"),
        ),
        "opacity": (lambda: view.setPaintingOpacity(0.3), lambda: view.setPaintingOpacity(1.0)),
        "flow": (lambda: view.setPaintingFlow(0.3), lambda: view.setPaintingFlow(1.0)),
        "no pressure": (lambda: view.setDisablePressure(True), lambda: view.setDisablePressure(False)),
        "red": (lambda: view.setForeGroundColor(red), None),
        "repeating": (lambda: canvas.setWrapAroundMode(True), lambda: canvas.setWrapAroundMode(False)),
        "instant preview": (
            lambda: canvas.setLevelOfDetailMode(True),
            lambda: canvas.setLevelOfDetailMode(False),
        ),
        "far away": (lambda: canvas.setZoomLevel(0.25), lambda: canvas.setZoomLevel(1.0)),
        "turned": (lambda: canvas.setRotation(30), lambda: canvas.setRotation(0)),
        "selection": (select, lambda: t.doc.setSelection(None)),
    }

    def yours():
        colours = [c.toXML() for c in (view.foregroundColor(), view.backgroundColor())]
        brush = view.currentBrushPreset().name(), view.brushSize(), view.currentBlendingMode()
        return colours, brush, view.paintingOpacity(), view.paintingFlow(), view.eraserMode()

    yield from t.begin()
    first = yield from drawn(t)
    for brush, pixels in first.items():
        t.check((pixels[..., 3] > 100).sum() > 2000, f"{brush} draws almost nothing")
    yield from t.over()
    for name, (on, off) in you.items():
        on()
        yield 100
        mine = yours()
        yield from t.begin()
        for brush, pixels in (yield from drawn(t)).items():
            t.check(like(brush, first[brush], pixels), f"{brush} is different with {name}")
        t.check(yours() == mine, f"your brush changed: {mine} {yours()}")
        yield from t.over()
        if off:
            off()
        yield 50


@case
def no_holes(t):
    """2000 lines. When several threads painted on the same layer, one or two of them lost a piece, so a proof
    takes more ROUNDS"""
    yield from t.begin()
    rows = [wave(20 + 780 * a, 15 + 45 * b, 36) for b in range(25) for a in range(2)]
    first, different, rounds = None, 0, int(os.environ.get("ROUNDS", 40))
    for _ in range(rounds):
        yield from t.host.carry("mark")
        yield from t.draw(t.id("Bee"), "soft", *rows)
        now = hashlib.sha1((yield from t.read(t.id("Bee"), [0, 0, 1600, 1200]))).hexdigest()
        first = first or now
        different += now != first
        yield from t.host.carry("back")
    t.check(different == 0, f"{different} of {rounds} pictures with 50 lines each are different")


@case
def each_line_has_its_own(t):
    """many lines at once look like the same lines one after the other, each with its own size and colour, and
    some of them take paint away"""
    yield from t.begin()
    lines = [wave(60 + 25 * i, 60 + 80 * i, 40) for i in range(12)]
    sizes = [6.0 + 5 * i for i in range(12)]
    colours = [-1 if i % 4 == 3 else 0x30A0E0 - 0x020905 * i for i in range(12)]
    for brush in BRUSHES:
        ids = []
        for name in ("at once", "one by one"):
            new = yield from t.host.carry("add", name=f"{brush} {name}", above=t.id("Bee"))
            ids.append(new["id"])
        yield from t.draw(ids[0], brush, *lines, size=sizes, colour=colours)
        for line, size, colour in zip(lines, sizes, colours, strict=True):
            yield from t.draw(ids[1], brush, line, size=size, colour=colour)
        a = yield from t.read(ids[0], [0, 0, 1600, 1200])
        b = yield from t.read(ids[1], [0, 0, 1600, 1200])
        t.check(like(brush, a, b), f"{brush} makes something else of many lines")


@case
def it_takes_paint_away(t):
    yield from t.begin()
    level = np.array([[x, 600.0, 1.0, x] for x in np.linspace(200, 1400, 25)])
    yield from t.draw(t.id("Bee"), "round", level, size=80, colour=0xC02040)
    before = yield from t.read(t.id("Bee"), [0, 0, 1600, 1200])
    yield from t.draw(t.id("Bee"), "round", level, size=24, colour=-1)
    after = yield from t.read(t.id("Bee"), [0, 0, 1600, 1200])
    t.check((before[600, 300:1300, 3] == 255).all(), "there was no paint")
    t.check((after[594:606, 300:1300, 3] == 0).all(), "some paint is left")
    rest = np.r_[0:586, 614:1200]
    t.check((after[rest] == before[rest]).all(), "it took more than the line")


@case
def which_brushes_there_are(t):
    yield from t.begin()
    BRUSHES["gone"] = "one that you have deleted"
    try:
        there = (yield from t.host.carry("brushes"))["there"]
    finally:
        del BRUSHES["gone"]
    t.check(there == list(BRUSHES), f"{there}")


@case
def refused(t):
    group = t.doc.createGroupLayer("Group")
    t.doc.rootNode().addChildNode(group, None)
    yield 200
    yield from t.begin()
    how = {"brush": "ink", "size": 9.0, "opacity": 1.0, "colour": 0, "counts": [2]}
    for id, points in ((t.id("Group"), 2), (t.id("Bee"), 3)):
        wave(0, 0, points).tofile(t.folder / "points")
        t.check((yield from t.refused("strokes", id=id, file="points", **how)), "no reason given")


def run():
    return run_cases(Orders)

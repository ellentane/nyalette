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


# Krita draws no line with them twice
SHAKY = (
    "pencil",
    "blender",
    "thick",
    "wash",
    "fringe",
    "sumi",
    "rough",
    "wetrough",
    "wet",
    "knife",
    "wetpaint",
    "crumble",
    "eroded",
    "chalk",
    "fuzz",
    "splat",
    "leaves",
    "stars",
    "smudge",
)
EMPTY = "blender", "smudge"  # they have no paint of their own
FAINT = *EMPTY, "drybrush", "stars"


def sheet(t, name, brush):
    """a new layer. Where a brush has no paint of its own, there is some to blend"""
    new = (yield from t.host.carry("add", name=name, above=t.id("Bee")))["id"]
    if brush in EMPTY:
        lines = [wave(60, y, 70) for y in range(40, 1100, 60)]
        yield from t.draw(new, "marker", *lines, size=26, colour=0xC02040)
    return new, (yield from t.read(new, [0, 0, 1600, 1200]))


def marks(t, id, before, brush):
    """what has been drawn there. Of a brush without paint, that is how much it has changed"""
    now = yield from t.read(id, [0, 0, 1600, 1200])
    if brush in EMPTY:
        now[..., 3] = np.abs(now.astype(int) - before).max(-1)
    return now


def drawn(t, **how):
    """what each brush makes of two lines that cross each other"""
    found = {}
    for brush in BRUSHES:
        new, before = yield from sheet(t, brush, brush)
        yield from t.draw(new, brush, wave(150, 500), **how)
        yield from t.draw(new, brush, wave(150, 540), colour=0x30A0E0, **how)
        found[brush] = yield from marks(t, new, before, brush)
    return found


def outline(pixels):
    """how much ink there is, where its middle is, how far it spreads, and its colour"""
    rows, columns = (np.flatnonzero(pixels[..., 3].any(axis)) for axis in (1, 0))
    if not len(rows):
        return 0.0, np.zeros(4), np.zeros(3)
    y, x = rows[0], columns[0]
    pixels = pixels[y : rows[-1] + 1, x : columns[-1] + 1]
    ink = pixels[..., 3].astype(float)
    much, out = ink.sum(), []
    for axis, start in ((0, x), (1, y)):
        along, at = ink.sum(axis), start + np.arange(ink.shape[1 - axis])
        middle = (along * at).sum() / max(much, 1)
        out += [middle, np.sqrt((along * (at - middle) ** 2).sum() / max(much, 1))]
    return much, np.array(out), (pixels[..., :3] * ink[..., None]).sum((0, 1)) / max(much, 1)


def like(brush, a, b):
    """Among 40 to 60 equal lines of a shaky brush the ink differed by up to 3%, the middle and the spread by
    4.1 pixels and the colour by 2.3. Sumi falls apart into hairs, and the blender and the smudge only change
    what is there, so those of theirs by up to 4.5%, 7.3 pixels and 6.4. The stars lie far apart: 6.5%, 15.6
    and 10.5"""
    if brush not in SHAKY:
        return (a == b).all()
    (much, where, colour), (now, there, other) = outline(a), outline(b)
    k = {"blender": 2, "smudge": 2, "sumi": 2, "stars": 4}.get(brush, 1)
    near = np.abs(where - there).max() < 5 * k and np.abs(colour - other).max() < 4 * k
    return near and abs(now / much - 1) < 0.06 * k


def clue(a, b):
    """how much and where, as a clue"""
    d = np.abs(a.astype(int) - b).max(-1)
    y, x = np.nonzero(d)
    box = [int(v) for v in (x.min(), y.min(), x.max(), y.max())] if len(x) else None
    return f"{len(x)} pixels by up to {d.max()} in {box}, from {outline(a)} to {outline(b)}"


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
        seen = 10 if brush in FAINT else 100
        t.check((pixels[..., 3] > seen).sum() > 2000, f"{brush} draws almost nothing")
    thinner = yield from drawn(t, size=9.0)
    for brush in SHAKY:
        t.check(not like(brush, first[brush], thinner[brush]), f"nobody would notice a change of {brush}")
    yield from t.over()
    for name, (on, off) in you.items():
        on()
        yield 100
        mine = yours()
        yield from t.begin()
        for brush, pixels in (yield from drawn(t)).items():
            if not like(brush, first[brush], pixels):
                t.check(False, f"{brush} is different with {name}: {clue(first[brush], pixels)}")
            yield 1  # there are many of them, and Krita has to go on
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
        one, before = yield from sheet(t, f"{brush} at once", brush)
        other, _ = yield from sheet(t, f"{brush} one by one", brush)
        yield from t.draw(one, brush, *lines, size=sizes, colour=colours)
        for line, size, colour in zip(lines, sizes, colours, strict=True):
            yield from t.draw(other, brush, line, size=size, colour=colour)
        a = yield from marks(t, one, before, brush)
        b = yield from marks(t, other, before, brush)
        t.check(like(brush, a, b), f"{brush} makes something else of many lines: {clue(a, b)}")


@case
def it_brings_back_what_it_left(t):
    """with the same answer, so that somebody who looks at every stroke needn't ask again"""
    yield from t.begin()
    new, _ = yield from sheet(t, "New", "ink")
    for rect in ([100, 400, 700, 300], [-20, 380, 200, 130], [1500, 1100, 300, 200]):
        seen = yield from t.draw(new, "ink", wave(150, 500), wave(150, 540), then=rect)
        t.check((seen == (yield from t.read(new, rect))).all(), f"{rect} differs")
        t.check(seen.any() or rect[0] > 1000, f"there is nothing in {rect}")
    yield from t.over()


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

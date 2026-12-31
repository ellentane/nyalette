# SPDX-License-Identifier: GPL-3.0-or-later
"""An object lies in front of other things, or behind them. Whatever happens to it, they stay as they are."""

import numpy as np
import pytest
from start import THERE, start

import scene
from nyalette_worker import find

BY = [0.2, -0.2]
BALLOON = [0.4, 0.35, 0.575, 0.71]
TOOLS = {
    "remove": {},
    "move": {"by": BY},
    "copy": {"places": [{"by": BY}]},
    "recolour": {"colour": "#3060d0"},
}


def ground(layer, kind):
    """what lies behind: lines with nothing between them, or paint without any hole"""
    h, w = layer.rgba.shape[:2]
    r = np.random.default_rng(3)
    if kind == "a horizon":
        scene.stroke(layer, [(0, 610), (w, 600)], 5, taper=False)
    if kind == "bricks":
        for row, y in enumerate(range(30, h, 60)):
            scene.stroke(layer, [(0, y), (w, y)], 3, taper=False)
            for x in range(40 + 60 * (row % 2), w, 120):
                scene.stroke(layer, [(x, y), (x, y + 60)], 3, taper=False)
    if kind == "hatching":
        y, x = np.mgrid[:h, :w]
        layer.rgba[(x + y) % 16 < 3] = (40, 40, 40, 255)
    if kind == "grass":
        for x, y in r.integers(0, [w - 40, h - 60], (900, 2)):
            scene.stroke(layer, [(x, y + 40), (x + 6, y)], 3, (60, 120, 50), taper=False)
    if kind == "a meadow":
        layer.rgba[:] = scene.meadow(False).layers[0].rgba
    if kind == "sky":
        layer.rgba[:] = 255
        layer.rgba[..., :3] = np.linspace((110, 170, 230), (232, 240, 240), h).round()[:, None]
    if kind == "leaves":
        layer.rgba[:] = (60, 90, 50, 255)
        for x, y, turn, c in zip(*(r.integers(0, m, 1500) for m in (w, h, 180, 80)), strict=True):
            scene.fill(layer, scene.ring(x, y, 34, 15, turn, 12), (60 + c, 110 + c, 60 + c // 2))


KINDS = ["a horizon", "bricks", "hatching", "grass", "a meadow", "sky", "leaves"]


def before(kind, thing="bee"):
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    ground(d.layer("Ground", locked=True), kind)
    new = d.layer("Thing")
    if thing == "bee":
        scene.bee(new, 780, 610)
    else:
        scene.stroke(new, scene.ring(780, 600, 130, 170), 6, closed=True)
        scene.stroke(new, [(780, 770), (792, 800), (774, 840)], 4)
    return d


def same(krita, *names):
    return all((krita.work[x].rgba == krita.start[x].rgba).all() for x in names)


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("kind", KINDS)
def test_the_ground_stays(eye, kind, tool):
    krita, t = start(eye, before(kind))
    t.run(tool, {"what": "the bee", "box": THERE, **TOOLS[tool]})
    bee, now = krita.start["Thing"].rgba, krita.work["Thing"].rgba
    assert same(krita, "Paper", "Ground")
    if tool == "remove":
        assert not now.any()
        assert t.left == [], "what is behind it was taken for the rest of it"
    if tool == "recolour":
        assert (now != bee).any()
    if tool in ("move", "copy"):
        there = krita.work.layers[-1].rgba
        assert (there == np.roll(bee, (-240, 320), (0, 1))).all()


@pytest.mark.parametrize("kind", KINDS)
def test_behind_something_made_of_lines(eye, kind):
    """you see the ground through it"""
    krita, t = start(eye, before(kind, "balloon"))
    t.run("remove", {"what": "the balloon", "box": BALLOON})
    assert same(krita, "Paper", "Ground")
    assert not krita.work["Thing"].rgba.any()
    assert t.left == []


@pytest.mark.parametrize("kind", KINDS)
def test_its_lines_are_left(eye, kind):
    """they are on a layer that can't be changed, and the ground isn't an excuse"""
    d = before(kind, "balloon")
    d["Thing"].type = "KisShapeLayer"
    scene.fill(d.layer("Colour"), scene.ring(780, 600, 130, 170), (230, 90, 60))
    d.layers.insert(2, d.layers.pop())
    _, t = start(eye, d)
    t.run("remove", {"what": "the balloon", "box": BALLOON})
    assert t.left == ["balloon"]


def test_painted_into_the_ground_with_lines_above(eye):
    d = scene.meadow()
    x = scene.ring(780, 610, 74, 46, 12)
    scene.stroke(d.layer("Lines"), x, 6, closed=True)
    krita, t = start(eye, d)
    said = t.run("remove", {"what": "the bee", "box": THERE})
    assert said == "removed the bee from Painting, Lines"
    assert not krita.work["Lines"].rgba.any()


def test_a_sketch_below_the_paint_goes_along(eye):
    d = before("a horizon")
    d["Ground"].locked = False
    rough = np.random.default_rng(2)
    for ring in ((780, 610, 74, 46, 12), (760, 542, 30, 52, -20), (812, 548, 28, 50, 24)):
        scene.stroke(
            d["Ground"], scene.ring(*ring) + rough.normal(0, 2, (24, 2)), 3, (90, 120, 200), closed=True
        )
    line = scene.Drawing(1600, 1200)
    ground(line.layer("Ground"), "a horizon")
    krita, t = start(eye, d)
    t.run("remove", {"what": "the bee", "box": THERE})
    left, bee = krita.work["Ground"].rgba[..., 3] > 0, krita.start["Thing"].rgba[..., 3] > 0
    away = ~find.wider(bee, 8)
    assert (left[away] == (line["Ground"].rgba[..., 3] > 0)[away]).all()
    assert left[bee].sum() < 0.1 * bee.sum()


def test_colours_that_run_into_each_other_are_cut_at_the_outline(eye):
    """two plums that touch, with their colours on one layer and their lines on another"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    colour, lines = d.layer("Colour"), d.layer("Lines")
    left, right = scene.ring(600, 600, 150, 170), scene.ring(897, 600, 150, 170)
    for ring in (left, right):
        scene.fill(colour, ring, (120, 60, 140))
    for ring in (right, left):
        scene.stroke(lines, ring, 7, closed=True)
    krita, t = start(eye, d)
    t.run("remove", {"what": "the left plum", "box": [0.278, 0.354, 0.472, 0.646]})
    was, now = (x["Colour"].rgba[..., 3] > 0 for x in (krita.start, krita.work))
    y, x = np.mgrid[:1200, :1600]
    one = ((x - 600) / 150) ** 2 + ((y - 600) / 170) ** 2 < 0.9
    assert not now[one].any()
    assert (now == was)[:, 757:].all()


def test_a_shadow_over_two_things_is_cut(eye):
    d = before("a horizon")
    shade = d.layer("Shade", blend="multiply")
    scene.fill(
        shade, [(700, 640), (900, 620), (1300, 640), (1300, 700), (900, 690), (720, 680)], (150, 150, 190)
    )
    krita, t = start(eye, d)
    t.run("remove", {"what": "the bee", "box": THERE})
    was, now = (x["Shade"].rgba[..., 3] > 0 for x in (krita.start, krita.work))
    bee = krita.start["Thing"].rgba[..., 3] > 0
    assert was[bee].sum() > 3000 and now[bee].sum() < 100
    assert (now == was)[:, 900:].all()
    assert same(krita, "Ground")


@pytest.mark.parametrize("kind", ["a horizon", "grass"])
def test_what_is_in_front_stays(eye, kind):
    d = before("sky")
    front = d.layer("Front")
    ground(front, kind)
    krita, t = start(eye, d)
    t.run("remove", {"what": "the bee", "box": THERE})
    assert same(krita, "Paper", "Ground", "Front")
    assert not krita.work["Thing"].rgba.any()


def test_no_line_is_mended_that_is_whole(eye):
    """the model can't see that the line behind the bee is on another layer, and sends strokes to repair it"""
    krita, t = start(eye, before("a horizon"))
    mend = {"brush": "ink", "size": 0.003, "colour": "#222028", "strokes": ["430,508,5 540,506,5"]}
    said = t.run("remove", {"what": "the bee", "box": THERE, "mend": mend})
    assert said == "removed the bee from Thing"
    assert not krita.work["Thing"].rgba.any()


def test_the_layer_that_was_named_is_cut_anyway(eye):
    krita, t = start(eye, before("a horizon"))
    krita.work["Ground"].locked = False
    t.d.refresh()
    t.run("remove", {"what": "the line behind the bee", "box": THERE, "layer": "Ground"})
    assert same(krita, "Paper", "Thing") and not same(krita, "Ground")


TREE = [0.37, 0.213, 0.63, 0.72]
FRONT = {  # how much you see through it, and where it is
    "a red ball": (255, [0.53, 0.507, 0.69, 0.72]),
    "a soap bubble": (85, [0.53, 0.507, 0.69, 0.72]),
    "a board over all of it": (255, [0.3, 0.36, 0.72, 0.6]),
}


def painted_tree(front, by=0, colour=(110, 76, 50), tree=True):
    """a tree in one painting with the room, and something in front of it on another layer"""
    d = scene.Drawing(1000, 750)
    painting = d.layer("Painting").rgba
    painting[:] = 255
    painting[..., :3] = scene.room().round()
    if tree:
        scene.fill(d["Painting"], scene.ring(500 + by, 460, 34, 80), colour)
        scene.fill(d["Painting"], scene.ring(500 + by, 270, 130, 110), (70, 130, 70))
    how_much, box = FRONT[front]
    x0, y0, x1, y1 = np.multiply(box, [1000, 750] * 2)
    new = d.layer("Front")
    if front == "a board over all of it":
        new.rgba[int(y0) : int(y1), int(x0) : int(x1)] = (90, 90, 120, 255)
    else:
        around = scene.ring((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 - 3, (y1 - y0) / 2 - 3)
        scene.fill(new, around, (206, 70, 60) if how_much == 255 else (250, 250, 255))
    new.rgba[..., 3] = new.rgba[..., 3].astype(int) * how_much // 255
    return d


@pytest.mark.parametrize("front", FRONT)
@pytest.mark.parametrize("tool", ["remove", "move", "copy", "recolour"])
def test_what_is_hidden_of_it_goes_along(eye, tool, front):
    """a piece of the trunk stayed behind the ball, and the tree that had been moved lacked it"""
    krita, t = start(eye, painted_tree(front))
    how = {**TOOLS[tool], **({"by": [0.3, 0]} if tool == "move" else {})}
    how |= {"places": [{"by": [0.3, 0]}]} if tool == "copy" else {}
    t.run(tool, {"what": "the tree", "box": TREE, "without": [FRONT[front][1]], **how})
    assert same(krita, "Front")
    now = krita.work["Painting"].rgba
    if tool == "recolour":  # what is hidden isn't to keep the old one
        green = (np.abs(now[..., :3].astype(int) - (70, 130, 70)).max(-1) < 12).sum()
        brown = (np.abs(now[300:560, 470:530, :3].astype(int) - (110, 76, 50)).max(-1) < 12).sum()
        assert green < 100 and brown < 100
        return
    if tool == "copy":
        assert same(krita, "Painting")
        new, right = krita.work.layers[-1].rgba[..., 3] > 128, painted_tree(front, 300)["Painting"].rgba
        it = (right != painted_tree(front, tree=False)["Painting"].rgba).any(-1)
        assert (new ^ it).sum() < 0.01 * it.sum()
        return
    right = painted_tree(front, 300, tree=tool == "move")["Painting"].rgba
    assert (np.abs(now.astype(int) - right).max(-1) > 24).sum() < 1000


def test_what_is_hidden_there_and_something_else_stays(eye):
    """a stone lies behind the ball, too"""
    d = painted_tree("a red ball")
    scene.fill(d["Painting"], scene.ring(620, 480, 40, 36), (90, 94, 110))
    krita, t = start(eye, d)
    ball = FRONT["a red ball"][1]
    t.run("remove", {"what": "the tree", "box": TREE, "without": [ball]})
    y, x = np.mgrid[:750, :1000]
    stone = ((x - 620) / 34) ** 2 + ((y - 480) / 30) ** 2 < 1
    assert (krita.work["Painting"].rgba == krita.start["Painting"].rgba)[stone].all()
    assert same(krita, "Front")


@pytest.mark.parametrize("tool", ["remove", "move", "recolour"])
def test_an_apple_on_the_same_layer_stays(eye, tool):
    """it hangs in the tree, on the same layer, and is named like the ball in front"""
    d = painted_tree("a red ball")
    apple = scene.ring(460, 250, 40, 40)
    scene.fill(d["Painting"], apple, (240, 200, 60))
    scene.stroke(d["Painting"], apple, 5, closed=True, taper=False)
    krita, t = start(eye, d)
    without = [FRONT["a red ball"][1], [0.417, 0.276, 0.503, 0.391]]
    t.run(tool, {"what": "the tree", "box": TREE, "without": without, **TOOLS[tool]})
    y, x = np.mgrid[:750, :1000]
    inside = (x - 460) ** 2 + (y - 250) ** 2 < 38**2
    assert (krita.work["Painting"].rgba == krita.start["Painting"].rgba)[inside].all()
    assert same(krita, "Front")


def test_the_layer_alone_shows_something_else(eye):
    """then nobody knows what is hidden"""

    class Mistaken:
        def outlines(self, rgb, box):
            out = eye.outlines(rgb, box)
            if (rgb[480, 620] == (206, 70, 60)).all():  # with the ball
                return out
            all_of_it = np.zeros_like(out)
            all_of_it[:, 100:700, 200:800] = True
            return all_of_it

    krita, t = start(Mistaken(), painted_tree("a red ball"))
    t.run("remove", {"what": "the tree", "box": TREE, "without": [FRONT["a red ball"][1]]})
    right = painted_tree("a red ball", tree=False)["Painting"].rgba
    changed = (krita.work["Painting"].rgba != krita.start["Painting"].rgba).any(-1)
    assert not changed[:, :350].any() and not changed[:, 700:].any()
    assert (np.abs(krita.work["Painting"].rgba.astype(int) - right).max(-1) > 24)[:380].sum() < 1000


def test_a_bubble_in_front_of_it_stays_whole(eye):
    """the outline of the bubble ended where the balloon behind it began"""
    d = painted_tree("a soap bubble", tree=False)
    balloon, bubble = scene.ring(500, 330, 120, 140), scene.ring(600, 440, 90, 90)
    scene.fill(d["Painting"], balloon, (90, 150, 210))
    scene.stroke(d["Painting"], balloon, 5, closed=True, taper=False)
    d["Front"].rgba[:] = 0
    scene.fill(d["Front"], bubble, (250, 250, 255))
    d["Front"].rgba[..., 3] //= 3
    krita, t = start(eye, d)
    without = [[0.509, 0.466, 0.691, 0.708]]
    t.run("remove", {"what": "the balloon", "box": [0.377, 0.25, 0.623, 0.631], "without": without})
    assert same(krita, "Front")
    room = scene.room().round()
    assert (np.abs(krita.work["Painting"].rgba[..., :3] - room).max(-1) > 24).sum() < 1000

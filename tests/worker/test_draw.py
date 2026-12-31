# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing lines, along others and on their own, and mending those that a removal has interrupted."""

from itertools import product

import numpy as np
import pytest
from scipy import ndimage as ndi
from start import BEE, start, untouched

import scene
from nyalette_worker import drawing
from nyalette_worker.pixels import kept_inside

LINE = {"brush": "ink", "size": 0.005, "colour": "#203040", "strokes": ["200,900,2 500,950,8 800,900,2"]}


def middle(rgba, x):
    """at which height a line crosses a column"""
    alpha = rgba[:, x, 3].astype(float)
    return (alpha * (np.arange(len(alpha)) + 0.5)).sum() / alpha.sum()


def test_on_a_new_layer(eye):
    krita, t = start(eye)
    said = t.run("draw", {"layer": "Ink", **LINE})
    ink = krita.work.layers[-1]
    assert ink.name == "Ink" and untouched(krita)
    assert said == "drew 1 strokes on 'Ink'"
    [drawn] = krita.drawn
    assert (drawn["brush"], drawn["size"], drawn["opacity"]) == ("ink", 8.0, 1.0)
    solid = ink.rgba[ink.rgba[..., 3] == 255]
    assert len(solid) > 1000 and (solid == [0x20, 0x30, 0x40, 255]).all()
    assert middle(ink.rgba, 800) == pytest.approx(1140, abs=0.5)
    assert middle(ink.rgba, 330) == pytest.approx(1080, abs=2)
    thick = (ink.rgba[..., 3] > 127).sum(0)
    assert thick[340] < 5 and 6 <= thick[800] <= 8
    assert not t.area.any(), "a free line says nothing about where an object is"


def test_on_a_layer_that_is_there(eye):
    krita, t = start(eye)
    t.run("draw", {"layer": "lines", **LINE, "opacity": 0.5})
    assert untouched(krita, but="Lines")
    assert len(krita.work.layers) == 4
    old, new = krita.start["Lines"].rgba, krita.work["Lines"].rgba
    assert (new[1140, 800] == [0x20, 0x30, 0x40, 128]).all()
    assert (new[:1000] == old[:1000]).all()


@pytest.mark.parametrize(
    ("wrong", "why"),
    [
        ({"layer": "Paper"}, "'Paper' is locked"),
        ({"size": 5}, "size has to be from 0 to 0.2"),
        ({"brush": "crayon"}, "brush has to be one of"),
        ({"strokes": []}, "there are no strokes"),
        ({"strokes": ["here and there"]}, "every point is x,y,p"),
        ({"colour": "blue"}, "colour has to be like"),
    ],
)
def test_what_does_not_work(eye, wrong, why):
    krita, t = start(eye)
    with pytest.raises(ValueError, match=why):
        t.run("draw", {"layer": "Ink", **LINE, **wrong})
    assert untouched(krita) and len(krita.work.layers) == 4


@pytest.mark.parametrize("times", [1, 2])
def test_inking_a_sketch(eye, times, monkeypatch):
    """also when it is looked at in a smaller version"""
    monkeypatch.setattr(drawing, "LONG", 1600 // times)
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    way = [(200, 700), (500, 420), (900, 520), (1300, 300)]
    scene.stroke(d.layer("Sketch"), way, 5, (120, 120, 130), taper=False)
    krita, t = start(eye, d)
    assert t.d.k == times
    points = scene.curve(way)[::60]
    points = points + np.random.default_rng(5).uniform(-7, 7, points.shape)
    text = " ".join(f"{x / 1.6:.0f},{y / 1.2:.0f},6" for x, y in points)
    t.run("draw", {"layer": "Ink", **LINE, "strokes": [text], "follow": True})
    [line] = krita.drawn[0]["lines"]
    line = line[(line[:, 0] > 205) & (line[:, 0] < 1295), :2]
    off = np.hypot(*(line[:, None] - scene.curve(way)[None]).T).min(0)
    assert off.max() < 1.5


TABLE = [(150, 800), (1450, 812)]
HILL = [(150, 900), (500, 815), (800, 780), (1100, 815), (1450, 900)]


def interrupted(wide=8, way=TABLE):
    """a ball that covers a part of the edge of a table. Both are on the same layer"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    colour, lines = d.layer("Colour"), d.layer("Lines")
    scene.stroke(lines, way, wide, taper=False)
    table = lines.rgba.copy()
    ball = scene.ring(800, 700, 160, 160)
    lines.rgba[np.hypot(*(np.mgrid[:1200, :1600] - np.array([700, 800])[:, None, None])) < 160] = 0
    scene.fill(colour, ball, (220, 90, 80))
    scene.stroke(lines, ball, 7, closed=True)
    return d, table


def test_mending_a_line(eye):
    d, table = interrupted()
    krita, t = start(eye, d)
    line = {**LINE, "strokes": ["380,666,9 500,671,9 620,674,9"], "colour": "#222028"}
    said = t.run("remove", {"what": "the ball", "box": [0.395, 0.445, 0.605, 0.72], "mend": line})
    assert said == "removed the ball from Colour, Lines; drew 1 strokes on 'Lines'"
    assert not krita.work["Colour"].rgba.any()
    lines, hole = krita.work["Lines"].rgba, t.holes[t.d.named("Lines")]
    assert (lines == krita.start["Lines"].rgba)[~hole].all()
    apart = np.abs(lines[..., 3].astype(int) - table[..., 3])
    assert (apart > 128)[:, 600:1000].sum() < 40, "you can see where it was mended"
    assert ((lines[..., 3] > 0).any(0))[160:1440].all(), "there is still a gap"
    assert (t.area | (lines == krita.start["Lines"].rgba).all(-1)).all()


HOWS = ["", "curved", "crossed", "beside another", "too short", "by a later step"]
HOWS += ["in a smaller version", "in one layer"]


@pytest.mark.parametrize("wide, how", [*product((5, 12), HOWS), *product((2,), HOWS[:-2])])
@pytest.mark.parametrize("off", [-6, 4])
def test_a_mended_line_goes_on_where_the_old_one_ends(eye, how, off, wide, monkeypatch):
    """the model writes thousandths of the picture, and guesses how wide the line is and its colour"""
    if how == "in a smaller version":
        monkeypatch.setattr(drawing, "LONG", 800)
    way, ends = (HILL if how == "curved" else TABLE), ((700, 900) if how == "too short" else (610, 990))
    d, table = interrupted(wide, way)
    if how == "crossed":  # by a stripe that goes with the ball
        scene.stroke(d["Lines"], [(790, 560), (800, 700), (790, 850)], 4, taper=False)
    if how == "beside another":
        scene.stroke(d["Lines"], [(690, 788), (910, 790)], wide, taper=False)
    if how == "in one layer":
        flat, d = scene.flat(d), scene.Drawing(1600, 1200)
        d.layer("Lines").rgba[:] = flat
    krita, t = start(eye, d)
    x = np.linspace(*ends, 5)
    y = np.interp(x, *scene.curve(way).T) + off
    points = " ".join(f"{a:.0f},{b:.1f},7" for a, b in zip(x / 1.6, y / 1.2, strict=True))
    line, ball = {**LINE, "strokes": [points], "colour": "#303038"}, [0.395, 0.445, 0.605, 0.72]
    if how == "by a later step":
        t.run("remove", {"what": "the ball", "box": ball})
        t.run("draw", {"layer": "Lines", **line})
    else:
        t.run("remove", {"what": "the ball", "box": ball, "mend": line})
    lines = krita.work["Lines"].rgba.copy()
    if how == "in one layer":
        lines[..., 3] = ((255 - lines[..., 0].astype(float)) * 255 / (255 - 34)).clip(0, 255)
    lines[~ndi.binary_dilation(table[..., 3] > 0, iterations=4)] = 0  # what may be left of the ball itself
    near = 0.6 if how in ("", "too short", "by a later step") else 1
    for x in range(600, 1001, 10):
        assert middle(lines[750:850], x) == pytest.approx(middle(table[750:850], x), abs=near), x
        now, was = (rgba[750:850, x, 3].sum() / 255 for rgba in (lines, table))
        assert now == pytest.approx(was, abs=near + 0.1), x
    solid = lines[750:850][lines[750:850, :, 3] == 255]
    same = (np.abs(solid[:, :3] - np.median(solid[:, :3], 0)) < 1).all(1).mean()
    # in a painting the hole is filled up first, also a little beyond its edge
    assert same > 0.97 if how == "in one layer" else same == 1, "it has another colour"


@pytest.mark.parametrize("ends", [False, True])
def test_a_corner_that_was_hidden(eye, ends):
    """both ends of the line that is left go on past each other. The points of the model know where it turns,
    or where it ends"""
    way = [*zip(np.linspace(150, 820, 40), np.linspace(800, 806, 40), strict=True)]
    way += [] if ends else [*zip(np.linspace(820.5, 826, 20), np.linspace(809, 1150, 20), strict=True)]
    d, table = interrupted(8, way)
    krita, t = start(eye, d)
    strokes = ["380,670,9 440,671,9 512,672,9"] + ([] if ends else ["512,672,9 513,700,9 514,740,9"])
    line = {**LINE, "strokes": strokes, "colour": "#222028"}
    t.run("remove", {"what": "the ball", "box": [0.395, 0.445, 0.605, 0.72], "mend": line})
    now = krita.work["Lines"].rgba[..., 3].astype(int)
    apart, (y, x) = np.abs(now - table[..., 3]) > 128, np.ogrid[:1200, :1600]
    corner = np.hypot(x - 819, y - 806)
    assert apart.sum() < 200 and apart[corner > 40].sum() < 40
    assert (now[corner < 3] > 200).all(), "the corner has a notch"
    assert not now[:, 832:].any(), "it goes on beyond the corner"


def test_a_peak_that_was_hidden(eye):
    """the ends that are left don't show how high it goes, only the points of the model do"""
    way = [(x, 700 + abs(x - 800) * 0.45) for x in range(200, 1401, 10)]
    d, _ = interrupted(8, way)
    krita, t = start(eye, d)
    line = {**LINE, "strokes": ["380,656,9 440,620,9 500,583,9 560,620,9 620,656,9"], "colour": "#222028"}
    t.run("remove", {"what": "the ball", "box": [0.395, 0.445, 0.605, 0.72], "mend": line})
    assert middle(krita.work["Lines"].rgba, 800) == pytest.approx(702, abs=6)


HILL_BELOW = [(150, 920), (500, 835), (800, 800), (1100, 835), (1450, 920)]
WAVES = [(150, 808), (560, 800), (660, 812), (740, 800), (810, 812), (880, 800), (960, 812), (1450, 800)]


@pytest.mark.parametrize("ground", [TABLE, HILL_BELOW, WAVES])
def test_what_is_whole_of_a_line_stays(eye, ground):
    """an apple is drawn with nothing but lines. The one that it stands on goes on below it"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    lines, alone = d.layer("Lines"), scene.Drawing(1600, 1200).layer("Ground")
    for layer in (lines, alone):
        scene.stroke(layer, ground, 9, taper=False)
    left, right = scene.ring(740, 668, 130, 140), scene.ring(880, 670, 130, 140)
    scene.stroke(lines, np.vstack([left[left[:, 0] < 812], right[right[:, 0] > 812]]), 9, closed=True)
    krita, t = start(eye, d)
    x = np.linspace(560, 1060, 5)
    y = np.interp(x, *scene.curve(ground).T) + 2
    points = " ".join(f"{a:.0f},{b:.1f},8" for a, b in zip(x / 1.6, y / 1.2, strict=True))
    line = {**LINE, "strokes": [points], "colour": "#222028"}
    t.run("remove", {"what": "the apple", "box": [0.375, 0.435, 0.635, 0.68], "mend": line})
    now, was, old = krita.work["Lines"].rgba, alone.rgba, krita.start["Lines"].rgba
    close = ndi.binary_dilation(was[..., 3] > 0), ndi.binary_erosion(was[..., 3] == 255)
    changed, touched = ((x != was).any(-1) & close[0] for x in (now, old))
    assert not (changed.any(0) & ~ndi.binary_dilation(touched.any(0), iterations=12)).any(), "it was whole"
    if ground is WAVES:
        return  # where the apple covers a wave, nobody knows how high it was
    assert not now[~close[0]].any() and (now[close[1], 3] == 255).all(), "only its edge may differ a little"
    if ground is TABLE:
        assert not (changed & ~ndi.binary_dilation(touched, iterations=4)).any(), "its other side was whole"


def test_a_painted_thing_on_the_layer_of_the_line(eye):
    """the line weighs little beside it, and is something else all the same"""
    d, _ = interrupted()
    for x in d.layers:
        if x.name == "Lines":
            colour = d["Colour"].rgba
            x.rgba[:] = np.where(x.rgba[..., 3:] > 0, x.rgba, colour)
            colour[:] = 0
    krita, t = start(eye, d)
    line = {**LINE, "strokes": ["380,666,9 500,671,9 620,674,9"], "colour": "#222028"}
    said = t.run("remove", {"what": "the ball", "box": [0.395, 0.445, 0.605, 0.72], "mend": line})
    assert said == "removed the ball from Lines; drew 1 strokes on 'Lines'"
    lines, old = krita.work["Lines"].rgba, krita.start["Lines"].rgba
    away = np.r_[0:620, 980:1600]
    assert (lines == old)[:, away].all()
    assert ((lines[..., 3] > 0).any(0))[160:1440].all(), "there is still a gap"
    assert not lines[500:760].any(), "something of the ball is left"


def test_a_later_step_stays_in_the_hole_as_well(eye):
    """if it goes on with a line that ends there"""
    krita, t = start(eye, interrupted()[0])
    t.run("remove", {"what": "the ball", "box": [0.395, 0.445, 0.605, 0.72]})
    before, hole = krita.work["Lines"].rgba.copy(), t.holes[t.d.named("Lines")]
    line = {**LINE, "strokes": ["340,668,9 500,673,9 660,676,9"], "colour": "#222028"}
    t.run("draw", {"layer": "Lines", **line})
    changed = (krita.work["Lines"].rgba != before).any(-1)
    assert changed[hole].any() and not changed[~hole].any()


@pytest.mark.parametrize("tool", ["remove", "move"])
@pytest.mark.parametrize("place", ["instead", "elsewhere"])
def test_something_new_where_something_was(eye, tool, place):
    """it isn't a repair, and none of it may be missing"""
    krita, t = start(eye)
    t.run(tool, {"what": "the bee", "box": BEE, **({"by": [0.05, 0.4]} if tool == "move" else {})})
    ring = scene.ring(737, 275, 60, 90) if place == "instead" else scene.ring(300, 800, 60, 90)
    ring = np.vstack([ring, ring[:1]])
    line = " ".join(f"{x:.0f},{y:.0f},6" for x, y in ring)
    before = krita.work["Bee"].rgba.copy()
    t.run("draw", {"layer": "Bee", **LINE, "strokes": [line]})
    new = (krita.work["Bee"].rgba != before).any(-1)
    x, y = (scene.curve(ring) * [1.6, 1.2]).round().astype(int).T
    assert new[y, x].mean() > 0.99


def test_a_stroke_of_one_point_is_a_dot(eye):
    """an eye, a freckle, a star"""
    krita, t = start(eye)
    said = t.run(
        "draw", {"layer": "Dots", **LINE, "size": 0.01, "strokes": ["200,500,9", "400,500,9 420,500,9"]}
    )
    assert said == "drew 2 strokes on 'Dots'"
    new = krita.work["Dots"].rgba[..., 3]
    assert new[600, 320] == 255 and 60 < (new[560:640, 280:360] > 127).sum() < 400


def test_only_inside_of_what_is_painted(eye):
    """shading doesn't spill over the edge"""
    krita, t = start(eye)
    t.run("draw", {"layer": "Bee", **LINE, "size": 0.05, "strokes": ["650,280,9 850,280,9"], "inside": True})
    old, new = krita.start["Bee"].rgba, krita.work["Bee"].rgba
    assert (new[..., 3] == old[..., 3]).all(), "it has painted beyond the bee"
    changed = (new != old).any(-1)
    assert (
        changed.sum() > 3000
        and (new[changed & (old[..., 3] == 255)] == [0x20, 0x30, 0x40, 255]).all(-1).mean() > 0.9
    )
    assert untouched(krita, but="Bee")


def test_alpha_lock_on_soft_edges():
    """the same as if every pixel had been mixed on its own"""
    dice = np.random.default_rng(3)
    old = dice.integers(0, 256, (60, 60, 4), np.uint8)
    old[:20, :, 3], old[20:30, :, 3] = 0, 255
    stroke = np.dstack([np.full((60, 60, 3), (200, 30, 90)), dice.integers(0, 256, (60, 60))]).astype(
        np.uint8
    )
    a, s = old[..., 3:] / 255, stroke[..., 3:] / 255
    alpha = s + a * (1 - s)
    mixed = (stroke[..., :3] * s + old[..., :3] * a * (1 - s)) / np.maximum(alpha, 1e-9)
    after = np.dstack([mixed, alpha * 255]).round().astype(np.uint8)
    found, want = kept_inside(after, old), stroke[..., :3] * s + old[..., :3] * (1 - s)
    assert (found[..., 3] == old[..., 3]).all() and (found[:20] == old[:20]).all()
    assert np.abs(found[..., :3] - want)[old[..., 3] > 0].max() <= 3


def test_nothing_to_stay_inside_of(eye):
    krita, t = start(eye)
    with pytest.raises(ValueError, match="nothing on 'Ink' to stay inside of"):
        t.run("draw", {"layer": "Ink", **LINE, "inside": True})
    assert untouched(krita) and len(krita.work.layers) == 4


def test_beyond_the_edge(eye):
    krita, t = start(eye)
    t.run("draw", {"layer": "Ink", **LINE, "strokes": ["-100,500,9 1100,500,9"]})
    assert (krita.work.layers[-1].rgba[600, :, 3] == 255).all()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing lines, along others and on their own, and mending those that a removal has interrupted."""

import numpy as np
import pytest
from start import BEE, start, untouched

import scene
from kriter_worker import drawing
from kriter_worker.pixels import kept_inside

LINE = {"brush": "ink", "size": 0.005, "colour": "#203040", "strokes": ["200,900,2 500,950,8 800,900,2"]}


def middle(layer, x):
    """at which height a line crosses a column"""
    alpha = layer.rgba[:, x, 3].astype(float)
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
    assert middle(ink, 800) == pytest.approx(1140, abs=0.5)
    assert middle(ink, 330) == pytest.approx(1080, abs=2)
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


def interrupted():
    """a ball that covers a part of the edge of a table. Both are on the same layer"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    colour, lines = d.layer("Colour"), d.layer("Lines")
    scene.stroke(lines, [(150, 800), (1450, 812)], 8, taper=False)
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
    assert (apart > 128)[:, 600:1000].sum() < 900  # it is a little thicker or thinner than the old one
    assert ((lines[..., 3] > 0).any(0))[160:1440].all(), "there is still a gap"
    assert (t.area | (lines == krita.start["Lines"].rgba).all(-1)).all()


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

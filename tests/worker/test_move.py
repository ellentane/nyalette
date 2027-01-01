# SPDX-License-Identifier: GPL-3.0-or-later
"""Moving, scaling, turning and mirroring something where it is."""

import numpy as np
import pytest
from start import BEE, FLOWER, THERE, shifted, start, untouched

import scene


def test_it_arrives_unchanged(eye):
    krita, t = start(eye)
    said = t.run("move", {"what": "the bee", "box": BEE, "by": [-0.1, 0.4]})
    assert (krita.work["Bee"].rgba == shifted(krita.start["Bee"].rgba, -160, 480)).all()
    assert untouched(krita, but="Bee")
    assert said == "moved the bee"


def test_over_several_layers_it_stays_together(eye):
    krita, t = start(eye)
    t.run("move", {"what": "flower", "box": FLOWER, "by": [0.05, 0.02]})
    for x in ("Colour", "Lines"):
        assert (krita.work[x].rgba == shifted(krita.start[x].rgba, 80, 24)).all()
    assert untouched(krita, but=("Colour", "Lines"))


def ball(d, x, y, dark="Lines"):
    """one with its colour on one layer and its outline on another"""
    scene.fill(d["Colour"], scene.ring(x, y, 90, 90), (90, 120, 210))
    scene.stroke(d[dark], scene.ring(x, y, 90, 90), 7, closed=True)
    return [(x - 100) / d.w, (y - 100) / d.h, (x + 100) / d.w, (y + 100) / d.h]


def test_it_lies_in_front_of_the_lines_where_it_lands(eye):
    d = scene.read(scene.make("flower"))
    box = ball(d, 1200, 900)
    krita, t = start(eye, d)
    t.run("move", {"what": "the ball", "box": box, "by": [-530 / d.w, -400 / d.h]})
    inside = np.hypot(*np.ogrid[-500 : d.h - 500, -670 : d.w - 670]) < 82
    assert krita.start["Lines"].rgba[inside, 3].any(), "the flower has lines there"
    assert not krita.work["Lines"].rgba[inside, 3].any()
    beside = np.hypot(*np.ogrid[-500 : d.h - 500, -670 : d.w - 670]) > 98
    beside &= np.hypot(*np.ogrid[-900 : d.h - 900, -1200 : d.w - 1200]) > 98
    assert (krita.work["Lines"].rgba == krita.start["Lines"].rgba)[beside].all()


def test_what_was_in_front_of_it_stays_in_front(eye):
    """a cable across the ball runs on to where the ball lands"""
    d = scene.read(scene.make("flower"))
    box = ball(d, 1100, 900, dark="Colour")
    d["Lines"].name = "Colour, lines"
    scene.stroke(d["Colour, lines"], [(900, 905), (1100, 900), (1500, 890)], 8, taper=False)
    krita, t = start(eye, d)
    t.run("move", {"what": "the ball", "box": box, "by": [220 / d.w, 0]})
    assert krita.work["Colour"].rgba[900, 1320, 3] == 255, "the ball is there now"
    assert (krita.work["Colour, lines"].rgba == krita.start["Colour, lines"].rgba).all()


def test_what_is_only_drawn_hides_nothing(eye):
    """through a hoop you see what is behind it"""
    d = scene.read(scene.make("flower"))
    scene.stroke(d["Lines"], scene.ring(1200, 900, 90, 90), 7, closed=True)
    krita, t = start(eye, d)
    t.run("move", {"what": "the hoop", "box": [0.68, 0.66, 0.82, 0.84], "by": [-530 / d.w, -400 / d.h]})
    before, now = (x["Lines"].rgba[410:590, 580:760, 3] > 127 for x in (krita.start, krita.work))
    assert now[before].all()


@pytest.mark.parametrize("more", ["lines", "light"])
def test_it_lies_in_front_of_all_layers_of_its_painting(eye, more):
    """also of one that has nothing of it. But a layer with another name is none of its business"""
    d = scene.read(scene.make("flower"))
    box = ball(d, 1200, 900, dark="Colour")
    d["Lines"].name, d["Bee"].name = f"Colour, {more}", "Notes"
    scene.stroke(d["Notes"], [(640, 480), (700, 520)], 8)
    krita, t = start(eye, d)
    t.run("move", {"what": "the ball", "box": box, "by": [-530 / d.w, -400 / d.h]})
    inside = np.hypot(*np.ogrid[-500 : d.h - 500, -670 : d.w - 670]) < 82
    assert not krita.work[f"Colour, {more}"].rgba[inside, 3].any()
    assert (krita.work["Notes"].rgba == krita.start["Notes"].rgba).all()


def test_everything_on_a_layer(eye):
    d = scene.read(scene.make("flower"))
    scene.bee(d["Bee"], 300, 1000)
    krita, t = start(eye, d)
    t.run("move", {"what": "both bees", "layer": "Bee", "by": [0.1, -0.05]})
    assert (krita.work["Bee"].rgba == shifted(d["Bee"].rgba, 160, -60)).all()
    assert untouched(krita, but="Bee")
    assert not krita.asked["read picture"]  # nobody has to look for it


def test_everything_in_a_group(eye):
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    krita, t = start(eye, d)
    t.run("move", {"what": "the whole flower", "layer": "flower", "by": [0.05, 0]})
    for x in ("Colour", "Lines"):
        assert (krita.work[x].rgba == shifted(krita.start[x].rgba, 80, 0)).all()
    assert untouched(krita, but=("Colour", "Lines"))


def test_a_layer_without_pixels_is_named(eye):
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    d["Lines"].type = "KisShapeLayer"
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match="'Lines' is not a paint layer"):
        t.run("move", {"what": "the whole flower", "layer": "Flower", "by": [0.05, 0]})
    assert untouched(krita)


def test_mirrored_where_it_is(eye):
    krita, t = start(eye)
    t.run("move", {"what": "the bee", "box": BEE, "mirror": True})
    bee = krita.start["Bee"].rgba
    _, xs = np.nonzero(bee[..., 3])
    at = np.s_[:, xs.min() : xs.max() + 1]
    want = np.zeros_like(bee)
    want[at] = bee[at][:, ::-1]
    assert (krita.work["Bee"].rgba == want).all()


@pytest.mark.parametrize(("scale", "turn"), [(1.5, 0), (0.5, 0), (1, 45), (0.8, -90)])
def test_scaled_and_turned_around_its_middle(eye, scale, turn):
    krita, t = start(eye)
    t.run("move", {"what": "the bee", "box": BEE, "scale": scale, "rotate": turn})

    def about(rgba):
        weight = rgba[..., 3].astype(float)
        ys, xs = np.nonzero(weight)
        return weight.sum(), (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2

    (old, x, y), (new, *middle) = about(krita.start["Bee"].rgba), about(krita.work["Bee"].rgba)
    assert new / old == pytest.approx(scale**2, rel=0.02)
    if turn % 90 == 0:
        assert middle == pytest.approx([x, y], abs=1)


def test_within_a_painting(eye):
    before, without = (scene.read(scene.make(x)) for x in ("meadow", "meadow-without"))
    krita, t = start(eye, before)
    t.run("move", {"what": "the bee", "box": THERE, "by": [0.25, 0.3]})
    old, new, right = (d.layers[0].rgba.astype(int) for d in (before, krita.work, without))
    there = np.abs(old - right).max(-1) > 0
    assert (np.abs(new - right).max(-1)[there] > 24).mean() < 0.05  # its old place
    x, y = 400, 360
    core = np.abs(new[y:, x:] - old[:-y, :-x]).max(-1)[there[:-y, :-x]]
    assert np.median(core) == 0  # its new place


@pytest.mark.parametrize(
    ("args", "why"),
    [
        ({"box": BEE}, "how it should change"),
        ({"by": [0.1, 0]}, "a box or a layer"),
        ({"layer": "Empty", "by": [0.1, 0]}, "nothing on 'Empty'"),
        ({"layer": "Paper", "by": [0.1, 0]}, "'Paper' is locked"),
        ({"box": BEE, "scale": 0}, "scale has to be"),
        ({"box": BEE, "scale": -1}, "scale has to be"),
        ({"box": [1075, 198, 1264, 390], "by": [0.1, 0]}, "box has to be in fractions"),
        ({"box": [672, 165, 790, 325], "layer": "Bee", "by": [0.1, 0]}, "box has to be in fractions"),
        ({"box": BEE, "by": [160, 0]}, "by has to be in fractions"),
        ({"layer": "Bee", "by": [160, 0]}, "by has to be in fractions"),
        ({"box": BEE, "by": [0.9, 0]}, "nothing of it would be left in the picture"),
        ({"layer": "Bee", "by": [0, -1]}, "nothing of it would be left in the picture"),
    ],
)
def test_what_makes_no_sense_is_refused(eye, args, why):
    d = scene.read(scene.make("flower"))
    d.layer("Empty")
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match=why):
        t.run("move", {"what": "it", **args})
    assert untouched(krita)

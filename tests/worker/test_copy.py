# SPDX-License-Identifier: GPL-3.0-or-later
"""Copies of the bee and the flower in the test drawing. Which pixels belong to them is known exactly."""

import numpy as np
import pytest
from start import BEE, FLOWER, shifted, start, untouched

import scene
from nyalette_worker.pixels import lay
from nyalette_worker.tools import short


def test_copies_are_exact(eye):
    krita, t = start(eye)
    places = [{"by": [0.1, 0.5]}, {"by": [-0.62, -0.02]}]
    said = t.run("copy", {"what": "the bee", "box": BEE, "places": places})
    new = krita.work.layers[-1]
    bee = krita.start["Bee"].rgba
    want = shifted(bee, 160, 600) + shifted(bee, -992, -24)
    assert (new.rgba == want).all()
    assert new.name == "Copy of bee"
    assert "2 copies" in said and "Copy of bee" in said
    assert untouched(krita)


def test_an_object_on_two_layers(eye):
    krita, t = start(eye)
    t.run("copy", {"what": "the flower", "box": FLOWER, "places": [{"by": [0.4, 0]}]})
    colour, lines = krita.start["Colour"].rgba, krita.start["Lines"].rgba
    d = scene.Drawing(1600, 1200, [scene.Layer("a", colour), scene.Layer("b", lines)])
    want = shifted(scene.flat(d), 640, 0)
    got = krita.work.layers[-1].rgba
    apart = np.abs(got.astype(int) - want).max(-1)
    assert apart.max() <= 1  # two layers became one, which can be rounded differently
    assert untouched(krita)


def test_mirrored_copies_are_exact(eye):
    krita, t = start(eye)
    t.run("copy", {"what": "bee", "box": BEE, "places": [{"by": [0, 0.4], "mirror": True}]})
    bee = krita.start["Bee"].rgba
    _, xs = np.nonzero(bee[..., 3])
    got = krita.work.layers[-1].rgba
    want = np.zeros_like(bee)
    want[480:, xs.min() : xs.max() + 1] = bee[:-480, xs.min() : xs.max() + 1][:, ::-1]
    assert (got == want).all()


@pytest.mark.parametrize("scale", [0.25, 0.6, 1.0, 1.8])
def test_turned_and_scaled_copies_keep_their_weight(eye, scale):
    krita, t = start(eye)
    t.run("copy", {"what": "bee", "box": BEE, "places": [{"by": [-0.1, 0.4], "scale": scale, "rotate": 90}]})
    bee, got = (x[..., 3].astype(float) for x in (krita.start["Bee"].rgba, krita.work.layers[-1].rgba))
    assert got.sum() / bee.sum() == pytest.approx(scale**2, rel=0.02)
    (y0, x0), (y1, x1) = (np.array(np.nonzero(a > 100)).mean(1) for a in (bee, got))
    ys, xs = np.nonzero(bee)
    middle = np.array([(xs.min() + xs.max() + 1) / 2, (ys.min() + ys.max() + 1) / 2])
    # a quarter clockwise around the middle: what was above is now on the right
    want = middle + [-160, 480] + scale * np.array([-(y0 - middle[1]), x0 - middle[0]])
    assert np.abs(want - [x1, y1]).max() < 1.5


def test_large_and_small_agree(eye):
    small = scene.read(scene.make("flower-half"))
    layers = [scene.Layer(x.name, x.rgba.repeat(4, 0).repeat(4, 1)) for x in small.layers]
    krita, t = start(eye, scene.Drawing(3200, 2400, layers))
    assert t.d.k == 2
    t.run("copy", {"what": "bee", "box": BEE, "places": [{"by": [0, 0.5]}]})
    assert (krita.work.layers[-1].rgba == shifted(krita.start["Bee"].rgba, 0, 1200)).all()


def test_a_faint_layer_gives_a_faint_copy(eye):
    d = scene.read(scene.make("flower"))
    d["Bee"].opacity = 0.5
    krita, t = start(eye, d)
    t.run("copy", {"what": "bee", "box": BEE, "places": [{"by": [0, 0.5]}]})
    want = shifted(krita.start["Bee"].rgba, 0, 600)[..., 3] * (128 / 255)
    assert np.abs(krita.work.layers[-1].rgba[..., 3] - want).max() <= 0.51


def test_a_copy_looks_like_the_object(eye):
    """with a shadow that multiplies, and with the settings of the group it is in"""
    d = scene.Drawing(1000, 600)
    d.layer("Paper").rgba[:] = 255
    ball = scene.ring(260, 300, 120, 120)
    scene.fill(d.layer("Ball"), ball, (230, 120, 60))
    scene.fill(d.layer("Shade", blend="multiply", opacity=0.8), scene.ring(300, 340, 60, 50), (150, 140, 200))
    scene.stroke(d.layer("Lines"), ball, 8, closed=True)
    d.layers[2].rgba[200:260, 300:330] = (90, 200, 120, 160)  # half transparent, partly over the edge
    krita, t = start(eye, d)
    t.run("copy", {"what": "ball", "box": [0.13, 0.28, 0.39, 0.72], "places": [{"by": [0.4, 0]}]})
    now = scene.flat(krita.work).astype(int)
    old, new = now[160:440, 120:400], now[160:440, 520:800]
    assert (old[:12] == 255).all()  # there is some paper around it
    assert np.abs(old - new).max() <= 2


@pytest.mark.parametrize(("blend", "shows"), [("multiply", True), ("screen", False)])
def test_what_lies_beside_the_object(blend, shows):
    """on white paper a shadow shows, and light doesn't"""
    piece, below = np.full((1, 2, 4), (100, 50, 0, 0.5), np.float32), np.zeros((1, 2, 4), np.uint8)
    below[0, 0] = 60, 60, 60, 255
    on, beside = lay(piece, below, blend)[0]
    assert (on != below[0, 0]).any() and on[3] == 255
    assert tuple(beside) == ((200, 100, 0, 128) if shows else (0, 0, 0, 0))


def test_a_faint_group_gives_a_faint_copy(eye):
    d = scene.read(scene.make("flower"))
    d.group("Insects", "Bee")
    d["Insects"].opacity = 0.5
    krita, t = start(eye, d)
    t.run("copy", {"what": "the bee", "box": BEE, "places": [{"by": [0.1, 0.4]}]})
    old, new = (x.rgba[..., 3].astype(int) for x in (d["Bee"], krita.work.layers[-1]))
    assert np.abs(new[480:, 160:] - old[:-480, :-160] * 0.5).max() <= 1


def test_hidden_layers_are_not_part_of_it(eye):
    d = scene.read(scene.make("flower"))
    d["Colour"].visible = False
    krita, t = start(eye, d)
    t.run("copy", {"what": "flower", "box": FLOWER, "places": [{"by": [0.4, 0]}]})
    assert (krita.work.layers[-1].rgba == shifted(krita.start["Lines"].rgba, 640, 0)).all()


def test_nothing_there(eye):
    krita, t = start(eye)
    with pytest.raises(ValueError, match="nothing drawn was found"):
        t.run("copy", {"what": "a cat", "box": [0.75, 0.6, 0.95, 0.9], "places": [{"by": [0, 0]}]})
    assert [x.name for x in krita.work.layers] == ["Paper", "Colour", "Lines", "Bee"]


def test_empty_drawing(eye):
    d = scene.Drawing(300, 200)
    d.layer("Layer 1")
    _, t = start(eye, d)
    with pytest.raises(ValueError, match="nothing drawn was found"):
        t.run("copy", {"what": "a cat", "box": [0.2, 0.2, 0.8, 0.8], "places": [{"by": [0, 0]}]})


def test_a_failed_step_changes_nothing(eye):
    krita, t = start(eye)
    t.d.put = None  # breaks in the middle, after the new layer was made
    with pytest.raises(TypeError):
        t.run("copy", {"what": "bee", "box": BEE, "places": [{"by": [0, 0.5]}]})
    assert [x.name for x in krita.work.layers] == ["Paper", "Colour", "Lines", "Bee"]
    assert not t.area.any()


@pytest.mark.parametrize(
    ("args", "why"),
    [
        ({"what": "bee", "box": BEE}, "needs 'places'"),
        ({"what": "bee", "box": BEE[:3], "places": []}, "needs 4 values, not 3"),
        (
            {"what": "bee", "box": BEE, "places": [{"by": [0, "1"]}]},
            r"places\[0\].by\[1\] has to be a number",
        ),
        ({"what": "bee", "box": BEE, "places": [{"by": [0, float("nan")]}]}, "has to be a number"),
        ({"what": "bee", "box": BEE, "places": [], "colour": "red"}, "has no 'colour'"),
        ({"what": 7, "box": BEE, "places": []}, "what has to be a string"),
    ],
)
def test_wrong_arguments_are_explained(args, why):
    krita, t = start(None)
    with pytest.raises(ValueError, match=why):
        t.run("copy", args)
    assert not krita.asked["mark"]


@pytest.mark.parametrize(
    ("by", "why"), [([400, 0], "in fractions"), ([0.8, 0], "nothing of it would be left")]
)
def test_a_copy_that_nobody_would_see(eye, by, why):
    krita, t = start(eye)
    with pytest.raises(ValueError, match=why):
        t.run("copy", {"what": "bee", "box": BEE, "places": [{"by": [0.1, 0]}, {"by": by}]})
    assert untouched(krita) and len(krita.work.layers) == 4


def test_unknown_tools_are_refused():
    _, t = start(None)
    with pytest.raises(ValueError, match="no tool 'explode'"):
        t.run("explode", {})


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("the complete pencil eye, including its eyebrow, lashes", "pencil eye"),
        ("Entire butterfly (left)", "butterfly"),
        ("the bee on the Bee layer", "bee"),
        ("The apple in the bowl (left)", "apple in the bowl"),
        ("entire flower from layer 'Lines'", "flower"),
        ("a very long description of a thing that nobody reads", "very long description of a thing"),
        ("something without any place where it could end", "something without any place where it"),
        ("the layer", "layer"),
        (
            "Only the fabric of the right gnome’s hat, including its shading",
            "fabric of the right gnome’s hat",
        ),
        ("The large sailboat only: its pennant and mast", "large sailboat"),
        ("Apple ink: fruit outline", "apple ink"),
        ("Golden-yellow fabric of the left gnome’s floppy hat. Leave the brim", "golden-yellow fabric"),
        ("Eiffel Tower", "Eiffel Tower"),
        ("Moon", "Moon"),
        ("", ""),
    ],
)
def test_names_are_short(said, name):
    assert short(said) == name

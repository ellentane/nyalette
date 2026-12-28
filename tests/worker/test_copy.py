# SPDX-License-Identifier: GPL-3.0-or-later
"""Copies of the bee and the flower in the test drawing. Which pixels belong to them is known exactly."""

import numpy as np
import pytest

import scene
from fake_krita import FakeKrita
from kriter_worker.drawing import Drawing
from kriter_worker.tools import Tools, short

BEE = [0.672, 0.165, 0.79, 0.325]
FLOWER = [0.21, 0.11, 0.565, 0.905]


def start(eye, d=None):
    krita = FakeKrita(d or scene.read(scene.make("flower")))
    return krita, Tools(Drawing(krita), eye)


def shifted(rgba, x, y):
    """moves a layer by whole pixels; what leaves the picture is gone"""
    out = np.roll(rgba, (y, x), (0, 1))
    out[slice(0, y) if y >= 0 else slice(y, None)] = 0
    out[:, slice(0, x) if x >= 0 else slice(x, None)] = 0
    return out


def untouched(krita):
    now = {x.id: x.rgba for x in krita.work.layers}
    return all((now[x.id] == x.rgba).all() for x in krita.start.layers)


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
        ("a very long description of a thing that nobody reads", "very long description of a thing that"),
        ("the layer", "layer"),
    ],
)
def test_names_are_short(said, name):
    assert short(said) == name

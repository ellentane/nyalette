# SPDX-License-Identifier: GPL-3.0-or-later
"""Taking things away: from layers of their own, and out of a painting, which needs something behind them."""

import numpy as np
import pytest
from start import BEE, FLOWER, THERE, start, untouched

import scene
from nyalette_worker import find


def apart(a, b):
    return np.abs(a.astype(int) - b).max(-1)


def test_nothing_is_left(eye):
    krita, t = start(eye)
    said = t.run("remove", {"what": "the bee", "box": BEE})
    assert not krita.work["Bee"].rgba.any()
    assert untouched(krita, but="Bee")
    assert said == "removed the bee from Bee"


def test_nothing_is_there():
    """the model sees something in every box, but it can be nothing at all"""

    class Blind:
        def outlines(self, rgb, box):
            return np.zeros((3, *rgb.shape[:2]), bool)

    krita, t = start(Blind())
    with pytest.raises(ValueError, match="nothing was found in that box"):
        t.run("remove", {"what": "the bee", "box": BEE})
    assert untouched(krita)


def test_from_every_layer_it_is_on(eye):
    krita, t = start(eye)
    said = t.run("remove", {"what": "flower", "box": FLOWER})
    assert not krita.work["Colour"].rgba.any() and not krita.work["Lines"].rgba.any()
    assert untouched(krita, but=("Colour", "Lines"))
    assert said == "removed flower from Colour, Lines"


def test_from_one_layer_only(eye):
    krita, t = start(eye)
    t.run("remove", {"what": "the colours of the flower", "box": FLOWER, "layer": "colour"})
    assert not krita.work["Colour"].rgba.any()
    assert untouched(krita, but="Colour")


@pytest.mark.parametrize("times", [1, 2])
def test_out_of_a_painting(eye, times):
    before, truth = (scene.read(scene.make(x)) for x in ("meadow", "meadow-without"))
    if times > 1:
        before, truth = scene.large(before, times), scene.large(truth, times)
    krita, t = start(eye, before)
    assert t.d.k == times
    t.run("remove", {"what": "bee", "box": THERE})
    old, new, right = (d.layers[0].rgba for d in (before, krita.work, truth))
    bee = apart(old, right) > 0
    # an outline is right to one dot of the model, here six pixels, and the hole is one wider
    near = find.wider(bee[::times, ::times], 12).repeat(times, 0).repeat(times, 1)
    assert (old == new)[~near].all()
    assert (new[..., 3] == 255).all()
    off = apart(new, right)[bee]
    assert off.mean() < 8
    assert (off > 24).mean() < 0.05


def test_what_it_leaves_may_be_repaired(eye):
    krita, t = start(eye)
    t.run("remove", {"what": "bee", "box": BEE})
    hole = t.holes[t.d.named("Bee")]
    assert (hole | ~(krita.start["Bee"].rgba[..., 3] > 0)).all()
    assert (t.area == hole).all()


def test_locked_layers_stay(eye):
    d = scene.read(scene.make("flower"))
    d["Lines"].locked = True
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match="'Lines' is locked"):
        t.run("remove", {"what": "flower", "box": FLOWER})
    assert untouched(krita)
    t.run("remove", {"what": "flower", "box": FLOWER, "layer": "Colour"})
    assert untouched(krita, but="Colour")


def test_a_box_in_pixels_is_refused(eye):
    """it would have been cut to the corner of the picture"""
    krita, t = start(eye)
    with pytest.raises(ValueError, match="box has to be in fractions of the picture, from 0 to 1"):
        t.run("remove", {"what": "bee", "box": [1075, 198, 1264, 390]})
    assert untouched(krita)


def test_hidden_layers_have_to_be_shown_first(eye):
    d = scene.read(scene.make("flower"))
    d["Bee"].visible = False
    _, t = start(eye, d)
    with pytest.raises(ValueError, match="'Bee' is hidden"):
        t.run("remove", {"what": "bee", "box": BEE, "layer": "Bee"})

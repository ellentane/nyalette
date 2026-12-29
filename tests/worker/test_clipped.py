# SPDX-License-Identifier: GPL-3.0-or-later
"""Many people shade like this: a layer with Krita's Inherit Alpha is only seen on what lies below it in its
group, so nobody has to be careful at the edges. The strokes on it go far beyond them."""

import numpy as np
import pytest
from start import shifted, start, untouched

import scene

BALL, OTHER = [0.21, 0.28, 0.415, 0.555], (1100, 500)


def balls(by=None, there=True):
    """two of them on one layer, each with light and shadow that go beyond its edge. by: how far the left one
    was moved"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    layers = [d.layer(x) for x in ("Colour", "Light", "Shade", "Lines")]
    d["Shade"].blend = "multiply"
    for i, (x, y) in enumerate(((500, 500), OTHER)):
        if i or there or by:
            new = scene.Drawing(1600, 1200)
            parts = [new.layer(str(n)) for n in range(4)]
            scene.fill(parts[0], scene.ring(x, y, 160, 160), (90 + 60 * i, 160, 90))
            scene.fill(parts[1], scene.ring(x - 90, y - 90, 130, 130), (240, 250, 170))
            scene.fill(parts[2], scene.ring(x + 120, y + 130, 120, 120), (150, 130, 190))
            scene.stroke(parts[3], scene.ring(x, y, 160, 160), 8, closed=True)
            for layer, part in zip(layers, parts, strict=True):
                rgba = shifted(part.rgba, *by) if by and not i else part.rgba
                layer.rgba[rgba[..., 3] > 0] = rgba[rgba[..., 3] > 0]
    d["Light"].clipped = d["Shade"].clipped = True
    d.group("Balls", "Colour", "Light", "Shade")
    return d


def off(krita, right):
    """how many pixels of the picture are wrong"""
    seen = scene.flat(krita.work).astype(int)
    return int((np.abs(seen - scene.flat(right)).max(-1) > 2).sum())


def test_it_takes_its_light_and_shadow_along(eye):
    krita, t = start(eye, balls())
    t.run("move", {"what": "the left ball", "box": BALL, "by": [0.02, 0.28]})
    assert off(krita, balls(by=(32, 336))) == 0
    right = balls(by=(32, 336))
    for x in right.layers:  # and nothing stays behind that nobody can see now, but later
        assert (krita.work[x.name].rgba == x.rgba).all(), x.name


def test_nothing_of_it_is_left(eye):
    krita, t = start(eye, balls())
    t.run("remove", {"what": "the left ball", "box": BALL})
    for x in balls(there=False).layers:
        assert (krita.work[x.name].rgba == x.rgba).all(), x.name


def test_a_copy_looks_like_it(eye):
    """on a layer of its own, where nothing hides what goes beyond the edge"""
    krita, t = start(eye, balls())
    t.run("copy", {"what": "the left ball", "box": BALL, "places": [{"by": [0.02, 0.28]}]})
    assert untouched(krita)
    both, moved = balls(), balls(by=(32, 336))
    seen, right = scene.flat(krita.work).astype(int), scene.flat(both)
    new = (scene.flat(moved) != scene.flat(balls(there=False))).any(-1)
    right[new] = scene.flat(moved)[new]
    assert (np.abs(seen - right).max(-1) > 6).sum() < 30


@pytest.mark.parametrize("layer", ["Shade", "Other shade"])
def test_what_was_hidden_stays_hidden(eye, layer):
    """the shadow of the right ball goes far beyond its edge, and that must not be seen on the left one now"""
    d = balls()
    if layer == "Other shade":  # it has nothing that belongs to the left ball
        new = scene.Layer(layer, np.zeros_like(d["Shade"].rgba), depth=2, clipped=True)
        d.layers.insert(d.layers.index(d["Lines"]), new)
    d[layer].rgba[300:1100, 700:1200] = (90, 60, 120, 255)
    krita, t = start(eye, d)
    before = scene.flat(d)
    t.run("move", {"what": "the left ball", "box": BALL, "by": [0.21, 0.3]})  # to 836, 860
    after = scene.flat(krita.work)
    assert np.abs(after[700:1020, 676:996].astype(int) - before[340:660, 340:660]).max() <= 2
    assert (after[300:700, 1000:1300] == before[300:700, 1000:1300]).all()


@pytest.mark.parametrize("group", [False, True])
def test_light_over_the_whole_picture(eye, group):
    """where it lies on the ball, it belongs to it. group: the light is in a group that is clipped"""
    d = balls()
    d["Light"].rgba[:] = np.linspace((255, 250, 170, 90), (190, 120, 90, 160), 1600).round()
    if group:
        at = d.layers.index(d["Light"])
        d["Light"].depth, d["Light"].clipped = 3, False
        d.layers.insert(
            at, scene.Layer("Lights", np.zeros_like(d["Light"].rgba), True, depth=2, clipped=True)
        )
        d["Lights"].type = "KisGroupLayer"
    krita, t = start(eye, d)
    before, other = scene.flat(d)[500, 500].astype(int), scene.flat(d)[300:700, 900:1300]
    t.run("move", {"what": "the left ball", "box": BALL, "by": [0.02, 0.28]})
    after = scene.flat(krita.work)
    assert np.abs(after[836, 532] - before).max() <= 2
    assert (after[300:700, 900:1300] == other).all()
    assert (after[340:660, 340:660] == 255).all()


def test_the_layers_below_count_together(eye):
    """a hidden layer doesn't count, a clipped one neither, and a group as a whole"""
    d = balls()
    d["Light"].clipped = False
    d["Light"].visible = False
    krita, t = start(eye, d)
    for name in ("Shade", "Colour"):
        x = t.d.named(name)
        right = scene.clip(krita.work, krita.work[name])[..., 0]
        clip = t.d.clip(x)
        assert clip is None if name == "Colour" else np.abs(clip - right).max() < 1e-6
    krita.work["Balls"].clipped = True  # below it lies the paper
    t.d.refresh()
    assert (t.d.clip(t.d.named("Colour")) == 1).all()

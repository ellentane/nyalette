# SPDX-License-Identifier: GPL-3.0-or-later
"""Vanishing points that the pen snaps to, and the light lines that show them."""

import numpy as np
import pytest
from start import start, untouched

import scene
from kriter_worker import drawing

LEFT, RIGHT, INSIDE = [-0.4, 0.25], [1.5, 0.25], [0.5, 0.4]


def directions(x, y, w=1600, h=1200):
    """in which the lines through a point outside have to go: from one corner of the picture to another"""
    middle = np.arctan2(h / 2 - y, w / 2 - x)
    corners = [np.arctan2(b - y, a - x) - middle for a in (0, w) for b in (0, h)]
    corners = [(c + np.pi) % (2 * np.pi) - np.pi for c in corners]
    return middle + np.linspace(min(corners), max(corners), 13)


def compare(alpha, lines):
    """how far the most distant painted pixel is from every line, and how faint the lines are at their
    faintest place"""
    h, w = alpha.shape
    ys, xs = np.nonzero(alpha)
    far, faint = np.full(len(xs), np.inf), 255
    along = np.arange(-4 * w, 4 * w, 1.0)
    for x, y, a in lines:
        far = np.minimum(far, np.abs((xs + 0.5 - x) * np.sin(a) - (ys + 0.5 - y) * np.cos(a)))
        px, py = (x + along * np.cos(a)).astype(int), (y + along * np.sin(a)).astype(int)
        there = (px > 0) & (px < w) & (py > 0) & (py < h)
        if there.sum() > 5:  # the outermost lines only touch a corner
            faint = min(faint, alpha[py[there], px[there]].min())
    return far.max(), faint


def guide(krita):
    return krita.work.layers[-1]


def test_two_points_outside(eye):
    krita, t = start(eye)
    said = t.run("perspective", {"points": [LEFT, RIGHT]})
    assert said == "2 vanishing points that the pen snaps to, and a layer with guide lines"
    assert krita.work.guides == [[-640, 300], [2400, 300]]
    layer = guide(krita)
    assert layer.name == "Perspective guide" and layer.locked and len(krita.work.layers) == 5
    assert untouched(krita)
    alpha = layer.rgba[..., 3]
    assert (layer.rgba[alpha > 0][:, :3] == [70, 130, 220]).all()
    assert 180 <= alpha.max() <= 191
    far, faint = compare(alpha, [(x, y, a) for x, y in krita.work.guides for a in directions(x, y)])
    assert far < 1.4 and faint > 60
    assert (t.area == (alpha > 0)).all()


def test_a_point_inside(eye):
    krita, t = start(eye)
    said = t.run("perspective", {"points": [INSIDE]})
    assert said == "a vanishing point that the pen snaps to, and a layer with guide lines"
    far, faint = compare(guide(krita).rgba[..., 3], [(800, 480, np.radians(15 * i)) for i in range(12)])
    assert far < 1.4 and faint > 60


def test_again_in_the_same_edit(eye):
    """the first ones were in the wrong place"""
    krita, t = start(eye)
    t.run("perspective", {"points": [LEFT, RIGHT]})
    t.run("perspective", {"points": [INSIDE]})
    assert krita.work.guides == [[800, 480]]
    assert len(krita.work.layers) == 5 and guide(krita).locked
    other, u = start(eye)
    u.run("perspective", {"points": [INSIDE]})
    assert (guide(krita).rgba == guide(other).rgba).all()


def test_those_from_before_stay(eye):
    d = scene.read(scene.make("flower"))
    d.layer("Perspective guide", locked=True).rgba[:50, :50] = 255
    d.guides = [[10, 20]]
    krita, t = start(eye, d)
    t.run("perspective", {"points": [INSIDE]})
    assert krita.work.guides == [[10, 20], [800, 480]]
    assert untouched(krita) and [x.name for x in krita.work.layers].count("Perspective guide") == 2


def test_a_large_drawing(eye, monkeypatch):
    """looks the same, whether it is seen in full or in a smaller version"""
    krita, t = start(eye)
    t.run("perspective", {"points": [LEFT, INSIDE]})
    monkeypatch.setattr(drawing, "LONG", 800)
    small, u = start(eye)
    assert u.d.k == 2
    u.run("perspective", {"points": [LEFT, INSIDE]})
    assert (guide(krita).rgba == guide(small).rgba).all() and small.work.guides == krita.work.guides
    assert (u.d.enlarge(u.area, u.d.all) | ~t.area).all()


@pytest.mark.parametrize(
    ("points", "why"),
    [
        ([], "the number of points has to be from 1 to 8"),
        ([[0.5, 0.5]] * 9, "the number of points has to be from 1 to 8"),
        ([[0.5]], "needs 2 values"),
        ([[0.5, 20000]], "has to be from -100 to 100"),
    ],
)
def test_what_does_not_work(eye, points, why):
    krita, t = start(eye)
    with pytest.raises(ValueError, match=why):
        t.run("perspective", {"points": points})
    assert len(krita.work.layers) == 4 and not hasattr(krita.work, "guides")

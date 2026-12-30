# SPDX-License-Identifier: GPL-3.0-or-later
"""Light, mist, a night, the grain of paper: many people put such a layer over the whole picture. It lies on
every thing, but it belongs to none. Whatever is done to a thing below it has to look as if the layer had been
put on afterwards."""

import copy

import numpy as np
import pytest
from scipy import ndimage as ndi
from start import BEE, start

import scene

TOOLS = {
    "remove": {},
    "move": {"by": [-0.08, 0.3]},
    "copy": {"places": [{"by": [-0.08, 0.3]}]},
    "recolour": {"colour": "#3060c0"},
}


def over(kind, w=1600, h=1200):
    """a layer that lies over a picture"""
    y, x = np.mgrid[:h, :w]
    layer = scene.Layer(kind, np.zeros((h, w, 4), np.uint8))
    colour, alpha = layer.rgba[..., :3], layer.rgba[..., 3]
    if kind == "night":
        colour[:], alpha[:], layer.blend = (70, 80, 150), 255, "multiply"
    if kind == "evening":
        colour[:], alpha[:] = (255, 150, 60), 110 * x / w
    if kind == "mist":
        colour[:], alpha[:] = (225, 232, 245), 90
    if kind == "fog":
        colour[:], alpha[:] = (225, 232, 245), 165
    if kind == "a lamp":
        near = np.exp(-(((x - 0.74 * w) / 460) ** 2) - ((y - 0.22 * h) / 400) ** 2)
        colour[:], alpha[:] = (255, 240, 190), 150 * near
    if kind == "paper":
        grain = ndi.gaussian_filter(np.random.default_rng(1).normal(size=(h, w)), 2.4)
        colour[:], alpha[:] = 90, 60 * (grain - grain.min()) / np.ptp(grain)
        layer.blend = "multiply"
    if kind == "canvas":
        thread = np.random.default_rng(1).normal(225, 12, (h, w, 1)).clip(0, 255)
        colour[:], alpha[:], layer.blend = thread, 255, "multiply"
    if kind == "a beam":
        colour[:], alpha[:] = (255, 230, 120), 90 * (np.abs(x + 0.4 * y - 0.79 * w) < 0.2 * w)
    return layer


KINDS = ["night", "evening", "mist", "fog", "a lamp", "paper", "canvas", "a beam"]


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("kind", KINDS)
def test_what_lies_over_the_picture_belongs_to_nothing_in_it(eye, kind, tool):
    args = {"what": "the bee", "box": BEE, **TOOLS[tool]}
    plain, t = start(eye)
    t.run(tool, copy.deepcopy(args))
    right = plain.work
    right.layers.append(over(kind))

    d = scene.read(scene.make("flower"))
    d.layers.append(over(kind))
    krita, t = start(eye, d)
    t.run(tool, copy.deepcopy(args))
    assert (krita.layer(kind).rgba == over(kind).rgba).all(), "it was changed"
    off = np.abs(scene.flat(krita.work).astype(int) - scene.flat(right)).max(2) > 12
    assert off.sum() < 60


@pytest.mark.parametrize("points", [[[0.5, 0.4]], [[-0.4, 0.3], [1.5, 0.3]], [[0.73, 0.24]], [[0.5, 40]]])
@pytest.mark.parametrize("tool", TOOLS)
def test_a_perspective_guide_is_in_nobodys_way(eye, tool, points):
    """it is locked, and its lines run across everything"""
    args = {"what": "the bee", "box": BEE, **TOOLS[tool]}
    plain, t = start(eye)
    t.run(tool, copy.deepcopy(args))
    krita, t = start(eye)
    t.run("perspective", {"points": points})
    guide = krita.work["Perspective guide"].rgba.copy()
    krita, t = start(eye, krita.work)
    t.run(tool, copy.deepcopy(args))
    assert (krita.work["Perspective guide"].rgba == guide).all()
    krita.work["Perspective guide"].visible = False
    assert (np.abs(scene.flat(krita.work).astype(int) - scene.flat(plain.work)).max(2) > 12).sum() < 60


def test_a_guide_that_you_name_is_meant(eye):
    """and not everything that lies below it"""
    _, t = start(eye)
    t.run("perspective", {"points": [[0.5, 0.4]]})
    with pytest.raises(ValueError, match="'Perspective guide' is locked"):
        t.run("remove", {"what": "the guide lines", "box": [0, 0, 1, 1]})


def test_a_copy_lies_under_a_whole_group_of_light(eye):
    d = scene.read(scene.make("flower"))
    d.layers += [over("evening"), over("paper")]
    d.group("Mood", "evening", "paper")
    d.layers.append(scene.Layer("Notes", np.zeros_like(d.layers[0].rgba), visible=False))
    krita, t = start(eye, d)
    t.run("copy", {"what": "the bee", "box": BEE, **TOOLS["copy"]})
    names = [x.name for x in krita.work.layers]
    assert names.index("Bee") < names.index("Copy of bee") < names.index("Mood")


def test_a_copy_lies_on_what_is_only_somewhere(eye):
    """or nobody would see it there"""
    d = scene.read(scene.make("flower"))
    d.layer("Hill").rgba[700:] = (90, 150, 90, 255)
    d.layers.append(over("mist"))
    krita, t = start(eye, d)
    t.run("copy", {"what": "the bee", "box": BEE, **TOOLS["copy"]})
    names = [x.name for x in krita.work.layers]
    assert names[-3:] == ["Hill", "Copy of bee", "mist"]


@pytest.mark.parametrize("far", [1.05, 1.2, 1.35])
def test_its_own_shade_still_goes_along(eye, far):
    """soft, on a layer of its own, and not careful at the edge"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper").rgba[:] = 255
    scene.fill(d.layer("Colour"), scene.ring(500, 500, 160, 160), (210, 120, 60))
    scene.stroke(d.layer("Lines"), scene.ring(500, 500, 160, 160), 8, closed=True)
    y, x = np.mgrid[:1200, :1600]
    away = np.hypot(x - 540, y - 550) / 160
    lit = np.hypot(x - 430, y - 420) < 130
    shade = d.layer("Shade", blend="multiply")
    shade.rgba[..., :3] = (120, 110, 170)
    shade.rgba[..., 3] = 110 * np.clip((far - away) / 0.2, 0, 1) * ~lit
    krita, t = start(eye, d)
    t.run("remove", {"what": "the ball", "box": [0.21, 0.28, 0.415, 0.555]})
    ball = np.hypot(x - 500, y - 500) < 155
    assert (shade.rgba[..., 3] > 0)[ball].mean() > 0.4
    assert krita.work["Shade"].rgba[..., 3][ball].max() < 20


def crowd(kind, wide=0, there=True):
    """many balls side by side. What shades them, or colours them, is on one see-through layer for them all.
    wide: by how many pixels it is too large for each of them. there: with the one in the middle"""
    d = scene.Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = 255
    colour, shade, lines = d.layer("Colour"), d.layer("Shade", blend="multiply"), d.layer("Lines")
    y, x = np.mgrid[:1200, :1600]
    for n, (right, down) in enumerate((i, j) for j in range(-2, 3) for i in range(-2, 3)):
        if not there and right == down == 0:
            continue
        left, top = 800 + 164 * right + 82 * (down % 2), 600 + 144 * down
        ball, colours = np.hypot(x - left, y - top) < 80, [(214, 120, 90), (120, 160, 90), (110, 120, 200)]
        its = {
            "a wash": np.hypot(x - left, y - top) < 80 + wide,
            "shade": (np.hypot(x - left, y - top) < 80 + wide) & (np.hypot(x - left + 34, y - top + 40) > 74),
            "hatching": (np.hypot(x - left, y - top) < 76 + wide) & ((x + y) % 14 < 4),
        }[kind]
        if kind != "a wash":
            colour.rgba[ball] = *colours[n % 3], 255
        shade.rgba[its] = *((150, 130, 190) if kind != "a wash" else colours[n % 3]), 120
        scene.stroke(lines, scene.ring(left, top, 80, 80), 5, closed=True)
    return d


@pytest.mark.parametrize("wide", [0, 4])
@pytest.mark.parametrize("kind", ["a wash", "shade", "hatching"])
def test_in_a_crowd_everybody_has_their_own(eye, kind, wide):
    krita, t = start(eye, crowd(kind, wide))
    t.run("remove", {"what": "the ball in the middle", "box": [0.448, 0.43, 0.552, 0.57]})
    now, right = (scene.flat(x).astype(int) for x in (krita.work, crowd(kind, wide, there=False)))
    y, x = np.mgrid[:1200, :1600]
    inside, around = np.hypot(x - 800, y - 600) < 74, np.hypot(x - 800, y - 600) > 86 + wide
    off = np.abs(now - right).max(2) > 12
    assert off[inside].sum() < 60 and off[around].sum() < 60

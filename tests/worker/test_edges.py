# SPDX-License-Identifier: GPL-3.0-or-later
"""Where exactly something ends in a picture that is only one layer. What is right is known from the same
picture with layers."""

import numpy as np
import pytest
from scipy import ndimage as ndi
from start import start

import scene
from nyalette_worker.edges import exact
from nyalette_worker.find import wider
from nyalette_worker.recolour import NewColour

WHITE, CREAM = (255, 255, 255), (250, 232, 190)
BALL, LEAF, PAPER = [0.262, 0.265, 0.578, 0.685], [0.655, 0.535, 0.865, 0.765], [0, 0, 1, 1]


def picture(paper):
    """a ball with a line around it, and a leaf without one"""
    d = scene.Drawing(1000, 800)
    d.layer("Paper").rgba[:] = (*(paper or WHITE), 255)
    if not paper:  # a sky
        down = np.linspace(0, 1, 800)[:, None, None]
        d["Paper"].rgba[..., :3] = ((70, 130, 210) * (1 - down) + (190, 220, 245) * down).round()
    scene.fill(d.layer("Ball"), scene.ring(420, 380, 150, 160), (214, 60, 50))
    scene.stroke(d.layer("Line"), scene.ring(420, 380, 150, 160), 8, closed=True, taper=False)
    scene.fill(d.layer("Leaf"), scene.ring(760, 520, 110, 70, tilt=30), (90, 170, 90))
    return d


def flat(d):
    one = scene.Drawing(d.w, d.h)
    one.layer("Scan").rgba[:] = scene.flat(d)
    return one


def wrong(krita, right):
    """the pixels that a person would see to be wrong"""
    return (np.abs(scene.flat(krita.work).astype(int) - scene.flat(right)).max(-1) > 24).sum()


def coloured(d, name, rgb):
    layer, all_of_it = d[name], np.ones((d.h, d.w), np.float32)
    layer.rgba[:] = NewColour([(layer.rgba, all_of_it)], np.array(rgb, np.float32)).on(layer.rgba, all_of_it)
    return d


@pytest.mark.parametrize("paper", [WHITE, CREAM, None])
@pytest.mark.parametrize(("name", "box"), [("Paper", PAPER), ("Ball", BALL), ("Leaf", LEAF)])
def test_a_new_colour_ends_where_the_thing_ends(eye, name, box, paper):
    """a strip of the old colour stayed along the edge of the picture, and around everything a pale rim"""
    krita, t = start(eye, flat(picture(paper)))
    t.run("recolour", {"what": "it", "box": box, "colour": "#182848"})
    assert wrong(krita, coloured(picture(paper), name, (0x18, 0x28, 0x48))) < 5


def test_a_copy_has_no_rim(eye):
    """what was behind it doesn't come along, and its line does"""
    d = picture(WHITE)
    d["Paper"].rgba[:, 640:] = (40, 60, 110, 255)
    krita, t = start(eye, flat(d))
    t.run("copy", {"what": "ball", "box": BALL, "places": [{"by": [0.38, -0.1]}]})
    for x in ("Ball", "Line"):
        old, new = d[x].rgba, d.layer(f"New {x}")
        new.rgba[:-80, 380:] = old[80:, :-380]
    assert wrong(krita, d) < 5


@pytest.mark.parametrize("wide", [3, 8])
@pytest.mark.parametrize(
    "points", [[(400, 120), (405, 700)], [(330, 560), (520, 610)], [(400, 500), (401, 500)]]
)
def test_something_as_thin_as_a_dot_of_the_outline(eye, points, wide):
    """a pole, a pen or a speck has no inside about which the outline can be sure"""

    def drawn(by=0, colour=(40, 40, 60)):
        d = picture(None)
        d.layers = d.layers[:1]
        scene.stroke(d.layer("It"), [(x + by, y) for x, y in points], wide, colour=colour, taper=False)
        return d

    d, (xs, ys) = drawn(), np.transpose(points)
    del (bare := drawn()).layers[1]
    box = [(xs.min() - 9) / 1000, (ys.min() - 9) / 800, (xs.max() + 9) / 1000, (ys.max() + 9) / 800]
    area = (d["It"].rgba[..., 3] > 128).sum()
    for tool, how, right in (
        ("remove", {}, bare),
        ("move", {"by": [0.3, 0]}, drawn(300)),
        ("recolour", {"colour": "#e0c840"}, drawn(colour=(0xE0, 0xC8, 0x40))),
    ):
        krita, t = start(eye, flat(d))
        t.run(tool, {"what": "it", "box": box, **how})
        assert wrong(krita, right) < 0.1 * area, tool


@pytest.mark.parametrize("size", [40, 400])
@pytest.mark.parametrize("plain", [True, False])
def test_a_few_pixels_are_something_too(size, plain):
    r = np.random.default_rng(size)
    for _ in range(30):
        rgba = np.full((size, size, 4), 255, np.uint8)
        rgba[..., :3] = 180 if plain else r.integers(0, 256, (size, size, 3))
        (y, x), (h, w) = r.integers(5, size - 9, 2), r.integers(1, 5, 2)
        mask = np.zeros((size, size), bool)
        mask[y : y + h, x : x + w] = True
        edge = exact(rgba, mask)
        assert (edge.share > 0).any(), "nothing of it is left"
        assert not edge.share[[0, -1]].any() and not edge.share[:, [0, -1]].any(), "it is cut off"


SCATTERED = [
    [(311, 289), (303, 281), (309, 291), (315, 287), (326, 292), (311, 294), (315, 287)],
    [(332, 299), (311, 285), (307, 291), (303, 299), (311, 290), (314, 290), (321, 299)],
]


@pytest.mark.parametrize("dots", SCATTERED)
def test_an_outline_of_scattered_dots(dots):
    """nothing that anybody could mean, but not nothing at all"""
    d, mask = scene.Drawing(300, 500), np.zeros((500, 300), bool)
    d.layer("Sheet").rgba[:] = 255
    scene.fill(d["Sheet"], scene.ring(292.5, 315, 13, 15), (220, 236, 125))
    mask[tuple(np.transpose(dots))] = True
    assert (exact(d["Sheet"].rgba, wider(mask, 1)).share > 0).any()


def test_a_large_picture(eye):
    """its edges are looked for in a smaller version"""
    d = scene.large(picture(CREAM), 4)
    krita, t = start(eye, flat(d))
    assert t.d.k == 2
    t.run("recolour", {"what": "paper", "box": PAPER, "colour": "#182848"})
    assert wrong(krita, coloured(d, "Paper", (0x18, 0x28, 0x48))) < 800


def outlined(thing):
    """about how the model outlines it: in dots, and here and there one too many or too few"""
    dots = thing[2::4, 2::4]
    waves = ndi.gaussian_filter(np.random.default_rng(3).normal(size=dots.shape), 3)
    waves /= waves.std()
    dots = np.where(waves > 0.8, wider(dots, 1), np.where(waves < -0.8, ~wider(~dots, 1), dots))
    return np.kron(dots, np.ones((4, 4), bool))


def shares(d, thing):
    """how much of each pixel belongs to something that is outlined like this in the finished picture"""
    edge, out = exact(scene.flat(d), outlined(thing)), np.zeros((d.h, d.w))
    out[edge.at] = edge.share
    return out


def busy(d, colours):
    """a background like a photo of a harbour"""
    r = np.random.default_rng(1)
    d.layer("Paper").rgba[:] = (30, 30, 30, 255)
    for _ in range(4000):
        (x, y), (w, h) = r.integers(0, (d.w, d.h)), r.integers(3, 22, 2)
        d["Paper"].rgba[y : y + h, x : x + w, :3] = r.integers(10, 10 + colours, 3)
    return d


def ball(paper=(255, 255, 255), wide=9):
    """with a dark line around it, and where it ends"""
    d = scene.Drawing(1000, 800)
    d.layer("Paper").rgba[:] = (*paper, 255)
    scene.fill(d.layer("Ball"), scene.ring(420, 380, 170, 180), (240, 176, 96))
    scene.stroke(d.layer("Line"), scene.ring(420, 380, 170, 180), wide, closed=True, taper=False)
    d["Line"].rgba[..., :3] = (30, 30, 34)
    line = d["Line"].rgba[..., 3] > 127
    return d, line, line | (d["Ball"].rgba[..., 3] > 127)


def test_the_ground_it_stands_on_does_not_eat_its_line():
    """the two lines are one where they touch, and the ground is no surface that spreads into the ball"""
    d, line, thing = ball()
    d["Paper"].rgba[558:570, :, :3] = (30, 30, 34)
    share = shares(d, thing)
    assert (share[line] > 0.5).mean() > 0.99
    assert (share[~wider(thing, 1)] > 0).sum() < 1500  # a piece of the ground comes along


def test_an_outline_that_cuts_its_line():
    """a line belongs to the thing even if somewhat less than half of it is inside, for a thing without its
    line is worse than one with a stub too many"""
    d, line, thing = ball()
    edge = exact(scene.flat(d), ndi.distance_transform_edt(thing) > 5)
    assert (edge.share[line[edge.at]] > 0.5).mean() > 0.99


def test_its_lower_line_lies_on_that_of_the_ground():
    """the outline ends in the line, and more of an edge can be seen above it than between two dark lines"""
    d = scene.Drawing(1000, 800)
    d.layer("Paper").rgba[:] = (214, 228, 240, 255)
    d["Paper"].rgba[567:575, :, :3] = (70, 70, 80)
    d.layer("Cup").rgba[200:567, 300:700] = (70, 70, 80, 255)
    d["Cup"].rgba[208:559, 308:692, :3] = (214, 228, 240)
    cup = d["Cup"].rgba[..., 3] > 0
    mask = cup.copy()
    mask[561:] = False
    edge = exact(scene.flat(d), mask)
    share = np.zeros(mask.shape)
    share[edge.at] = edge.share
    assert abs(share - cup).sum() < 60


def test_a_small_thing_between_snow_and_sky():
    """most of what is around it is sky, so the snow isn't usual there, but it goes on in all directions"""
    d = scene.Drawing(1000, 800)
    d.layer("Sky").rgba[:] = (176, 181, 185, 255)
    d["Sky"].rgba[420:, :, :3] = (216, 224, 235)
    d.layer("Fox").rgba[360:420, 455:545] = (150, 100, 60, 255)
    fox = d["Fox"].rgba[..., 3] > 0
    edge = exact(scene.flat(d), wider(fox, 8))
    share = np.zeros(fox.shape)
    share[edge.at] = edge.share
    assert abs(share - fox).sum() < 1500


@pytest.mark.parametrize("dark, limit", [((-100, 1100), 1.2), ((450, 560), 0.4)])
def test_a_sky_that_gets_dark_at_the_horizon(dark, limit):
    """as in a photo of a sunset: its dark end looks like something else, and only the outline knows that it
    is the sky"""
    colours = [
        *(
            (0, 245, 175, 40),
            (472, 252, 174, 16),
            (476, 248, 151, 32),
            (480, 250, 130, 47),
            (486, 248, 116, 56),
        ),
        *(
            (490, 227, 102, 65),
            (492, 205, 95, 67),
            (494, 189, 92, 72),
            (496, 177, 83, 68),
            (499, 165, 83, 72),
        ),
        *(
            (500, 160, 107, 100),
            (502, 134, 91, 86),
            (504, 166, 125, 117),
            (506, 192, 146, 130),
            (510, 242, 168, 120),
        ),
    ]
    (row, *rgb), r = np.array(colours).T, np.random.default_rng(5)
    d, y, x = scene.Drawing(1000, 800), np.arange(800), np.arange(1000)
    light = ndi.gaussian_filter(r.normal(0, 1, (800, 1000)), (1, 25))
    light *= np.where(y < 500, 5, 9)[:, None] / light.std()
    here = np.clip((x - dark[0]) / 40, 0, 1) * np.clip((dark[1] - x) / 40, 0, 1)
    d.layer("Lake").rgba[..., 3] = 255
    for i, c in enumerate(rgb):
        full, light_sky = (np.interp(at, row, c)[:, None] for at in (y, np.where(y < 500, y.clip(0, 482), y)))
        d["Lake"].rgba[..., i] = (light_sky + (full - light_sky) * here + light).clip(0, 255)
    thing = y[:, None].repeat(1000, 1) < 500
    share, coarse = shares(d, thing), abs(outlined(thing) * 1.0 - thing).sum()
    assert abs(share - thing).sum() < limit * coarse


@pytest.mark.parametrize("colours", [30, 60])
def test_on_a_busy_background_it_has_no_rim(colours):
    d = busy(scene.Drawing(1000, 800), colours)
    scene.fill(d.layer("Sail"), scene.ring(500, 400, 200, 120, tilt=20), (235, 240, 230))
    sail = d["Sail"].rgba[..., 3] / 255
    share = shares(d, sail > 0.5)
    assert (abs(share - sail) > 0.5).sum() < 60
    # a few patches have a colour between those of the sail and what is behind it
    assert share[~wider(sail > 0, 2)].sum() < 40


def test_what_is_on_it_stays_on_it():
    """on something even everything else looks like what is behind it, but not in the middle of it"""
    d = busy(scene.Drawing(1000, 800), 60)
    scene.fill(d.layer("Sail"), scene.ring(500, 400, 200, 120), (235, 240, 230))
    sail = d["Sail"].rgba[..., 3] > 127
    near = np.argwhere(wider(~sail, 5) ^ wider(~sail, 6))
    for y, x in near[::30]:
        d["Sail"].rgba[y - 1 : y + 2, x - 1 : x + 2, :3] = (90, 40, 40)
    assert (shares(d, sail)[sail] < 0.5).sum() < 40


@pytest.mark.parametrize("size", [40, 180])
def test_two_colours_behind_it(size):
    """the snow on which a fox walks is as much behind it as the sky is, even though there is less of it"""
    d = scene.Drawing(1000, 800)
    d.layer("Sky").rgba[:] = (160, 170, 175, 255)
    d["Sky"].rgba[400 + size // 2 - 1 :, :, :3] = (225, 232, 245)
    r = np.random.default_rng(2)
    scene.fill(d.layer("Fox"), scene.ring(500, 400, size, size / 2), (150, 110, 60))
    fur = d["Fox"].rgba[..., :3]
    fur[:] = (fur + r.normal(0, 22, (d.h, d.w, 1))).clip(0, 140)
    fox = d["Fox"].rgba[..., 3] / 255
    share = shares(d, fox > 0.5)
    assert (abs(share - fox) > 0.5).sum() < 150  # some hairs have a colour between those of fur and sky
    assert not share[~wider(fox > 0, 6)].any()  # where the two meet, the outline is as good as before


def test_a_gap_that_nobody_can_see():
    """one that the model has made up is closed, and one through which the sky can be seen isn't"""
    d = scene.Drawing(1000, 800)
    d.layer("Sky").rgba[:] = (70, 130, 210, 255)
    scene.fill(d.layer("Ring"), scene.ring(500, 400, 250, 250), (200, 90, 60))
    d["Ring"].rgba[((np.mgrid[:800, :1000] - np.array([400, 420])[:, None, None]) ** 2).sum(0) < 60**2] = 0
    ring = d["Ring"].rgba[..., 3] > 127
    mask = ring.copy()
    mask[380:440, 560:640] = False
    share = shares(d, mask)
    assert (share[380:440, 560:640] == 1).all()
    assert (abs(share - ring) > 0.5).sum() < 20


def test_fur_on_cloth_keeps_the_soft_outline():
    """where nothing has an even colour the colours don't know better than the model"""
    d, r = scene.Drawing(1000, 800), np.random.default_rng(4)
    d.layer("Cloth").rgba[:] = 255
    d["Cloth"].rgba[..., :3] = r.integers(0, 120, (800, 1000, 1))
    thing = np.zeros((800, 1000), bool)
    thing[200:600, 300:700] = True
    d["Cloth"].rgba[thing, :3] = r.integers(60, 250, (thing.sum(), 1))
    soft = ndi.gaussian_filter(outlined(thing).astype(np.float32), 0.7)
    assert (abs(shares(d, thing) - soft) < 0.01).mean() > 0.998

# SPDX-License-Identifier: GPL-3.0-or-later
"""Thin parts of painted things that an outline leaves out, like a mast, an antenna or whiskers."""

import itertools

import numpy as np
import pytest
from start import start

import scene
from nyalette_worker import find

W, H, INK = 1000, 750, (40, 30, 40)
BODY, BOX = np.s_[320:500, 400:600], (400, 205, 600, 500)  # of a hut with something on its roof
MAST, BARS = [(560, 208), (560, 330)], [[(530, 222), (590, 222)], [(540, 244), (580, 244)]]
PLAIN = np.full((H, W, 3), (170, 190, 196), np.float32)
STRIPES = PLAIN + 22 * np.sign(np.sin(np.arange(H) / 3))[:, None, None]


def hut(*lines, ground=PLAIN, width=5, colour=INK):
    d = scene.Drawing(W, H)
    layer = d.layer("Scan")
    layer.rgba[..., :3], layer.rgba[..., 3] = ground.round(), 255
    bare = layer.rgba.copy()
    for points in lines:
        scene.stroke(layer, points, width, colour=colour, taper=False)
    ink = (layer.rgba != bare).any(-1)
    layer.rgba[BODY] = (200, 90, 60, 255)
    ink[BODY] = False
    return layer.rgba[..., :3], ink


def missed(rgb, box=BOX):
    body = np.zeros((H, W), bool)
    body[BODY] = True
    return find.feelers(rgb, body, box)


@pytest.mark.parametrize("ground", [PLAIN, STRIPES, scene.room()], ids=["plain", "stripes", "room"])
@pytest.mark.parametrize("width", [3, 5, 9])
def test_an_antenna(ground, width):
    rgb, ink = hut(MAST, *BARS, ground=ground, width=width)
    its = missed(rgb)
    assert (ink & ~its).sum() < 0.03 * ink.sum()
    assert not (its & ~find.wider(ink, 4)).any()


def test_one_that_is_lighter_and_ends_in_a_ball():
    rgb, ink = hut(MAST, [(559, 214), (561, 214)], colour=(250, 246, 236))
    y, x = np.mgrid[:H, :W]
    knob = np.hypot(x - 560, y - 214) < 7.5
    rgb[knob] = (230, 190, 60)
    assert missed(rgb)[(ink | knob)].mean() > 0.97


@pytest.mark.parametrize(
    "lines, width",
    [
        ([[(560, 40), (560, 330)]], 5),  # a wire that it hangs on
        ([[(560, 222), (980, 222)], MAST], 5),  # or that begins there
        ([[(500, 215), (500, 330)]], 40),  # something solid
        ([[(300, 260), (380, 260)]], 5),  # it doesn't touch the hut
        ([], 5),
    ],
)
@pytest.mark.parametrize("ground", [PLAIN, STRIPES], ids=["plain", "stripes"])
def test_what_does_not_belong_to_it(lines, width, ground):
    assert not missed(hut(*lines, ground=ground, width=width)[0]).any()


@pytest.mark.parametrize("foot", [560, H + 9])
def test_a_flower_in_front_of_a_wall_is_not_a_part_of_it(foot):
    """the wall gets a new colour, and the flower may stand at the edge of the picture"""
    d = scene.Drawing(W, H)
    layer = d.layer("Scan")
    layer.rgba[:] = (*PLAIN[0, 0].astype(int), 255)
    scene.stroke(layer, [(500, 300), (508, 440), (500, foot)], 9, colour=(60, 130, 70), taper=False)
    scene.stroke(layer, [(505, 480), (560, 430)], 9, colour=(60, 130, 70), taper=False)
    scene.fill(layer, scene.ring(500, 250, 60, 60), (240, 214, 190))
    wall = (layer.rgba[..., :3] == PLAIN[0, 0].astype(int)).all(-1)
    assert not find.feelers(layer.rgba[..., :3], wall, (0, 0, W, H)).any()


def test_between_two_masts_there_is_only_air():
    rgb, ink = hut([(500, 210), (500, 330)], [(511, 210), (511, 330)], width=4)
    its = missed(rgb)
    assert its[ink].mean() > 0.97
    assert not its[230:300, 505:507].any()


def test_nothing_is_around_it():
    everything = np.ones((H, W), bool)
    assert not find.feelers(PLAIN, everything, (0, 0, W, H)).any()


@pytest.mark.parametrize("times", [1, 3])
def test_on_a_large_picture(times):
    rgb, ink = hut(MAST, *BARS)
    rgb, ink = (x.repeat(times, 0).repeat(times, 1) for x in (rgb, ink))
    body = np.zeros(ink.shape, bool)
    body[tuple(slice(x.start * times, x.stop * times) for x in BODY)] = True
    its = find.feelers(rgb, body, [x * times for x in BOX])
    assert its[ink].mean() > 0.97
    assert not (its & ~find.wider(ink, 4 * times)).any()


def test_gaps_that_are_closed():
    two = np.zeros((200, 300), bool)
    two[40:160, 40:140] = two[40:160, 152:260] = True  # 12 pixels are between them
    assert find.closed(two, 12)[40:160, 40:260].all()
    assert find.closed(two, 12).sum() == 120 * 220
    assert (find.closed(two, 8) == two).all()
    two[:, 200:] = True  # up to the edge of the picture
    assert find.closed(two, 12)[:, 200:].all()


def house(d):
    layer = d.layer("House")
    scene.fill(layer, corners((430, 330), (560, 330), (560, 470), (430, 470)), (232, 172, 60))
    scene.fill(layer, corners((400, 334), (590, 334), (495, 250)), (160, 70, 62))
    scene.stroke(layer, [(545, 180), (545, 300)], 5, colour=INK, taper=False)
    for y, half in ((192, 26), (212, 19)):
        scene.stroke(layer, [(545 - half, y), (545 + half, y)], 4, colour=INK, taper=False)
    return [0.4, 0.235, 0.59, 0.627]


def snail(d):
    layer = d.layer("Snail")
    body = [(350, 470), (420, 452), (520, 440), (556, 380), (590, 372), (600, 400), (570, 460), (480, 484)]
    for x, y in ((566, 306), (600, 318)):
        scene.stroke(layer, [(576, 384), (x, y)], 5, colour=(168, 138, 92), taper=False)
        scene.fill(layer, scene.ring(x, y, 7, 7), (168, 138, 92))
    scene.fill(layer, body, (208, 178, 130))
    scene.fill(layer, scene.ring(460, 384, 78, 78), (84, 168, 110))
    scene.stroke(layer, scene.ring(460, 384, 78, 78), 5, colour=INK, closed=True, taper=False)
    return [0.348, 0.396, 0.61, 0.648]


def boat(d):
    layer = d.layer("Boat")
    scene.fill(layer, corners((350, 420), (650, 420), (610, 474), (390, 474)), (70, 120, 210))
    scene.fill(layer, corners((497, 200), (497, 408), (410, 408)), (226, 188, 116))
    scene.fill(layer, corners((515, 180), (515, 408), (632, 408)), (240, 236, 228))
    scene.stroke(layer, [(506, 150), (506, 424)], 6, colour=(92, 64, 48), taper=False)
    return [0.35, 0.197, 0.65, 0.634]


def corners(*points):
    """a line around a shape that has them, dense enough to stay straight"""
    p = np.array([*points, points[0]], float)
    sides = [np.linspace(a, b, 24, endpoint=False) for a, b in itertools.pairwise(p)]
    return np.concatenate(sides)


@pytest.mark.parametrize("ground", [PLAIN, scene.room()], ids=["plain", "room"])
@pytest.mark.parametrize("thing", [house, snail, boat])
def test_a_painted_thing_goes_as_a_whole(eye, thing, ground):
    d = scene.Drawing(W, H)
    box = thing(d)
    rgba = d.layers[0].rgba.astype(np.float32)
    share = rgba[..., 3:] / 255
    d = scene.Drawing(W, H)
    layer = d.layer("Scan")
    layer.rgba[..., :3], layer.rgba[..., 3] = (ground * (1 - share) + rgba[..., :3] * share).round(), 255
    krita, t = start(eye, d)
    t.run("remove", {"what": thing.__name__, "box": box})
    assert not t.left
    off = np.abs(scene.flat(krita.work)[..., :3].astype(int) - ground).max(-1) > 24
    its = share[..., 0] > 0.1
    assert off[its].mean() < 0.02
    assert off[~its].mean() < 0.001

# SPDX-License-Identifier: GPL-3.0-or-later
"""What is in a picture, where people look, and what they would sketch."""

import itertools

import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from start import BEE, FLOWER

import scene
from nyalette_worker import things
from nyalette_worker.pixels import on_white
from nyalette_worker.talk import Stopped

W, H = 320, 240


def shape(kind):
    y, x = np.mgrid[:H, :W]
    return {
        "square": (abs(x - 160) < 60) & (abs(y - 120) < 60),
        "disc": np.hypot(x - 160, y - 120) < 60,
        "at the edge": (x < 90) & (abs(y - 120) < 50),
        "bean": (np.hypot(x - 160, y - 120) < 70) & (np.hypot(x - 160, y - 60) > 45),
        "with a hole": (np.hypot(x - 160, y - 120) < 60) & (np.hypot(x - 160, y - 120) > 20),
        "a dot": (x == 100) & (y == 50),
        "two": (np.hypot(x - 60, y - 60) < 20) | (np.hypot(x - 260, y - 160) < 30),
    }[kind]


@pytest.mark.parametrize("kind", ["square", "disc", "at the edge", "bean", "with a hole"])
def test_the_outer_edge(kind):
    mask = shape(kind)
    line = things.trace(mask)
    steps = np.abs(np.diff(np.vstack([line, line[:1]]), axis=0)).max(1)
    assert (steps == 1).all(), "from pixel to pixel, all around"
    x, y = line.astype(int).T
    assert mask[y, x].all()
    inside = Image.new("L", (W, H))
    ImageDraw.Draw(inside).polygon([tuple(p) for p in line.tolist()], fill=1, outline=1)
    whole = mask | (shape("disc") if kind == "with a hole" else False)
    assert (np.asarray(inside).astype(bool) == whole).mean() > 0.999


def test_the_outer_edge_of_almost_nothing():
    assert things.trace(shape("a dot")).tolist() == [[100, 50]]
    assert things.outline(shape("a dot"), 277, 0.35) == []


def test_where_an_outline_turns():
    square, disc = (things.trace(shape(kind)) for kind in ("square", "disc"))
    found = square[things.corners(square, 3)]
    assert len(found) == 4
    assert set(map(tuple, np.abs(found - [160, 120]).round().tolist())) == {(59, 59)}
    assert things.corners(disc, 3) == []


def test_a_sketch_goes_from_corner_to_corner():
    side = (W * H) ** 0.5
    lines = things.outline(shape("square"), side, 0.6)
    assert len(lines) == 4
    for line in lines:
        assert np.ptp(line, axis=0).min() < 6, "straight"
        assert np.ptp(line, axis=0).max() > 100
    assert len(things.outline(shape("disc"), side, 0.6)) == 3, "a long way takes more than one line"


def test_what_catches_the_eye():
    rgb = np.full((H, W, 3), 120, np.uint8)
    rgb[100:106, 200:206] = 250, 250, 240
    rgb[40:46, 50:56] = 130, 120, 120
    first, *_ = things.standing_out(rgb, 5)
    assert np.abs(np.array(first) * [W, H] - [203, 103]).max() < 3
    left = np.zeros((H, W), np.float32)
    left[:, :100] = 1
    first, *_ = things.standing_out(rgb, 5, left)
    assert np.abs(np.array(first) * [W, H] - [53, 43]).max() < 3
    assert things.standing_out(np.zeros((H, W, 3), np.uint8), 5) == [], "nothing does in the dark"


@pytest.mark.parametrize("colour", [(255, 255, 255), (236, 224, 200)])
def test_the_paper_that_stays_empty(colour):
    guide, number = scene.balloon(paper=colour)
    paper = np.full_like(guide, colour)
    bare, found = things.paper(guide, paper, number.shape)
    assert np.abs(found - colour).max() < 2
    assert (bare == (number == 0)).mean() > 0.98 and not bare[ndi.binary_erosion(number > 0)].any()
    paper[140:150] = 20  # and something is drawn on it already
    again, found = things.paper(guide, paper, number.shape)
    assert (again == bare).all() and np.abs(found - colour).max() < 2


def test_no_empty_paper():
    guide, number = scene.balloon()
    blue = np.full_like(guide, (90, 120, 160))
    assert things.paper(guide, blue, number.shape) == (None, None), "white has to be painted on blue paper"
    house, _ = scene.house()
    assert things.paper(house, np.full_like(house, 255), number.shape) == (None, None), (
        "it has no empty place"
    )


def cut_out(paper=(255, 255, 255)):
    """a white balloon with a hole in it, from an image model that leaves everything else transparent"""
    guide, number = scene.balloon(paper=paper)
    y, x = np.mgrid[: number.shape[0], : number.shape[1]]
    guide[number == 1] = 253
    number[np.hypot(x - 230, y - 120) < 12] = 0
    return np.dstack([guide, np.where(number > 0, 255, 0).astype(np.uint8)]), number


def test_a_picture_that_says_where_it_is_empty():
    guide, number = cut_out()
    blue = np.full_like(guide[..., :3], (90, 120, 160))
    for under in (np.full_like(blue, 255), blue):
        bare, colour = things.paper(guide, under, number.shape)
        assert (bare == (number == 0)).mean() > 0.995, "even in the hole, and beside white"
        assert np.abs(colour - 255).max() < 2


def test_a_picture_of_nothing(real_eye):
    white = np.full((H, W, 3), 255, np.uint8)
    for picture, alone in ((white, False), (white, True), (np.dstack([white, white[..., 0] * 0]), False)):
        with pytest.raises(ValueError, match="nothing but empty paper"):
            things.look(picture, real_eye, under=white, alone=alone)


def test_nothing_is_meant_to_be_around_it():
    guide, number = scene.balloon(paper=(240, 240, 240))
    blue = np.full_like(guide, (90, 120, 160))
    assert things.paper(guide, blue, number.shape) == (None, None)
    bare, colour = things.paper(guide, blue, number.shape, alone=True)
    assert (bare == (number == 0)).mean() > 0.98 and np.abs(colour - 240).max() < 2
    house, number = scene.house()
    assert things.paper(house, blue, number.shape, alone=True) == (None, None), "but this has a background"


def test_what_stands_on_empty_paper():
    guide, number = scene.balloon()
    bare, _ = things.paper(guide, np.full_like(guide, 255), number.shape)
    speck = np.s_[20:22, 380:382]
    bare[speck] = False
    found = np.where(ndi.binary_erosion(number == 1), 2, 1).astype(np.int32)  # the string has been missed
    assert things.standing_on(bare, found, 2) == 3
    assert (found[number == 2] == 3).mean() > 0.9, "it is a thing of its own"
    assert set(found[~bare].tolist()) == {2, 3} and (found[speck] == 2).all(), "nothing is left over"
    assert (found[bare] == 1).mean() > 0.99


def test_people_look_at_few_places_however_much_there_is_to_see():
    """forty houses, and not one of them is dull"""
    chance = np.random.default_rng(3)
    number = np.arange(40).reshape(5, 8).repeat(40, 0).repeat(40, 1)
    much = chance.uniform(0.5, 1, number.shape).astype(np.float32)
    mains = chance.uniform(0.6, 1, 40)
    street = [things.Thing(number == i, 0.5, 1 / 40, 0.1, main) for i, main in enumerate(mains)]
    focus = things.attention(street, much)
    assert 0.2 < (focus > things.LOOKED_AT).mean() < 0.31
    middle = number[20::40, 20::40].ravel(), focus[20::40, 20::40].ravel()
    assert mains[middle[0][middle[1].argmax()]] > 0.9, "the best of them still count most"
    for t in street[2:]:
        t.main = 0.1
    few = things.attention(street, much)
    assert (few > things.LOOKED_AT).mean() < 0.15, "nor do they look at more than there is"


@pytest.fixture(scope="module")
def flower(real_eye):
    rgb = on_white(scene.flat(scene.read(scene.make("flower"))))
    return rgb, things.look(rgb, real_eye)


def inside(focus, box):
    h, w = focus.shape
    x0, y0, x1, y1 = (round(v * k) for v, k in zip(box, (w, h, w, h), strict=True))
    return focus[y0:y1, x0:x1]


def test_a_real_picture(flower):
    _, s = flower
    assert len(s.things) >= 3
    assert (np.bincount(s.number.ravel(), minlength=len(s.things)) > 0).all()
    seen = np.zeros(s.number.shape, bool)
    for i, t in enumerate(s.things):
        assert 0 <= t.main <= 1 and t.mask.any()
        assert (s.number[t.mask] >= i).all(), "what comes later lies on top"
        seen |= t.mask
        if t.within:
            assert s.things.index(t.within) < i, "a part comes after what it is a part of"
    assert seen.all(), "every place belongs to something"
    assert s.focus.min() >= 0 and s.focus.max() <= 1
    around = np.median(s.focus[:, :20])
    assert inside(s.focus, FLOWER).mean() > 2 * around or inside(s.focus, BEE).mean() > 2 * around


def test_a_real_picture_on_empty_paper(flower, real_eye):
    rgb, _ = flower
    s = things.look(rgb, real_eye, under=np.full_like(rgb, 255))
    assert 0.6 < s.bare.mean() < 0.95 and (s.paper == 255).all()
    empty = np.logical_or.reduce([t.mask for t in s.things if t.bare])
    assert (empty == s.bare).mean() > 0.97
    assert all(t.main == 0 for t in s.things if t.bare) and all(t.main >= 0.5 for t in s.things if not t.bare)
    assert not any(t.within and t.within.bare for t in s.things), "what stands on paper isn't a part of it"


def balloon():
    """a small one in the sky, over hills and fields that have much more to see. with where it is"""
    chance = np.random.default_rng(5)
    h, w = 600, 900
    y, x = np.mgrid[:h, :w].astype(np.float32)
    rgb = np.stack([120 + y / 5, 160 + y / 7, 205 + y / 20], -1)

    def rough(size, much):
        return much * size * ndi.gaussian_filter(chance.normal(size=(h, w)), size)[..., None]

    for top, high, long, colour in ((300, 30, 130, (92, 112, 120)), (370, 40, 190, (74, 92, 52))):
        there = y > top + high * np.sin(x / long + top)
        rgb[there] = (np.float32(colour) + rough(6, 70) + rough(1.5, 50))[there]
    picture = Image.fromarray(rgb.clip(0, 255).astype(np.uint8))
    d = ImageDraw.Draw(picture)
    d.polygon([(596, 188), (664, 188), (638, 232), (622, 232)], fill=(196, 48, 40))
    d.ellipse((585, 95, 675, 205), fill=(196, 48, 40))
    d.ellipse((608, 95, 652, 205), fill=(240, 196, 60))
    d.line([(622, 232), (624, 246)], fill=(40, 34, 30), width=2)
    d.line([(638, 232), (636, 246)], fill=(40, 34, 30), width=2)
    d.rectangle((622, 246, 638, 260), fill=(96, 62, 36))
    return np.asarray(picture), (585 / w, 95 / h, 675 / w, 235 / h)


def test_what_a_picture_is_about_may_be_small(real_eye):
    """and most of what there is to see may be around it"""
    rgb, box = balloon()
    s = things.look(rgb, real_eye)
    there = inside(s.focus, box)
    assert there.size < 0.025 * s.focus.size
    assert np.median(there) > 0.4 and np.median(there) > 1.5 * np.quantile(s.focus, 0.95)
    main, _, _ = things.lines(rgb, s)
    assert main, "it is no part of the sky, and gets an outline of its own"
    for line in main:
        assert (line > np.array(box[:2]) - 0.02).all() and (line < np.array(box[2:]) + 0.02).all()


def test_the_sketch_of_a_real_picture(flower):
    rgb, s = flower
    main, parts, rest = things.lines(rgb, s)
    every = [*main, *parts, *rest]
    assert main and 8 < len(every) < 140
    for line in every:
        assert line.min() >= -0.01 and line.max() <= 1.01 and len(line) > 3
    h, w = s.number.shape
    long = sum(np.hypot(*(np.diff(line, axis=0) * [w, h]).T).sum() > 0.1 * (w * h) ** 0.5 for line in every)
    assert long > 4, "long lines, not only dashes"


def test_stop_while_it_looks(flower, real_eye):
    rgb, _ = flower
    calls = itertools.count()

    def check():
        if next(calls) == 5:
            raise Stopped

    with pytest.raises(Stopped):
        things.look(rgb, real_eye, check)
    assert next(calls) == 6, "and nothing goes on after that"

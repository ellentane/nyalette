# SPDX-License-Identifier: GPL-3.0-or-later
"""The hand that paints: where it puts strokes, how long and how wide they are, and when it is done."""

import numpy as np
import pytest

from nyalette_worker.drawing import Rect
from nyalette_worker.hand import PEN, Area, Hand, Way, seen

W, H, WIDTH = 160, 120, 10.0
RED, BLUE, WHITE = (200, 40, 30), (30, 60, 190), (255, 255, 255)
WAY = Way("bristles")


def area(paint, now=WHITE, angle=0.0, may=None, off=5.0, **more):
    """colours for the whole of it, or for every pixel"""
    paint = np.broadcast_to(np.float32(paint), (H, W, 3)).copy()
    there = np.broadcast_to(np.uint8(now), (H, W, 3))
    may = np.ones((H, W), np.float32) if may is None else may.astype(np.float32)
    turned = np.full((H, W), angle, np.float32)
    off = np.full((H, W), off, np.float32)
    return Area(paint, seen(there), turned, may, off, WIDTH, Rect(0, 0, W, H), 1, (W, H), **more)


def painted(a, way=WAY, most=400, seed=1):
    return list(Hand(np.random.default_rng(seed)).paint(a, way, most))


def test_colours_as_people_see_them():
    known = {
        WHITE: (100, 0, 0),
        (0, 0, 0): (0, 0, 0),
        (255, 0, 0): (62.8, 22.5, 12.6),
        (0, 0, 255): (45.2, -3.2, -31.2),
    }
    for rgb, lab in known.items():  # from Björn Ottosson's page about OKLab
        assert seen(np.uint8([rgb]))[0] == pytest.approx(lab, abs=0.1)


def test_an_area_is_filled_and_then_left_alone():
    a = area(RED)
    strokes = painted(a)
    assert (a.wrong < 6).mean() > 0.999 and a.missing == 0, "up to every edge"
    assert 15 < len(strokes) < 90, "neither a few huge ones nor thousands"
    assert painted(a) == [], "what is good enough needs nothing"


def test_the_next_stroke_starts_beside_the_last_one():
    strokes = painted(area(RED))
    starts, ends = (np.array([line[k, :2] for line, _, _ in strokes]) for k in (0, -1))
    middle = np.array([line[:, :2].mean(0) for line, _, _ in strokes])
    hop = np.linalg.norm(starts[1:] - ends[:-1], axis=1)
    beside = np.linalg.norm(np.diff(middle, axis=0), axis=1)
    assert np.median(hop) < 5.5 * WIDTH and np.median(beside) < 3 * WIDTH
    ways = np.array([line[-1, :2] - line[0, :2] for line, _, _ in strokes])
    turned = np.abs(np.arctan2(ways[:, 1], ways[:, 0]))
    assert (np.minimum(turned, np.pi - turned) < 0.35).mean() > 0.9, "all along the forms"


def test_a_stroke_stays_on_its_side_of_an_edge():
    paint = np.full((H, W, 3), RED, np.float32)
    paint[:, W // 2 :] = BLUE
    strokes = painted(area(paint))
    for line, _, colour in strokes:
        right = line[:, 0] > W / 2
        far = np.abs(line[:, 0] - W / 2) > 1.2 * WIDTH
        assert len(set(right[far])) <= 1
        if far.all():
            want = BLUE if right.all() else RED
            assert np.abs(np.asarray(colour) - want).max() < 12


def beside_paper(edge):
    """the left part of an area is empty paper, the right one is red. Everything has to be put right yet"""
    paint = np.zeros((H, W, 3), np.float32) + RED
    bare = np.zeros((H, W), bool)
    paint[:, :edge], bare[:, :edge] = WHITE, True
    rim = np.abs(np.arange(W) + 0.5 - edge) >= 0.5 * WIDTH
    return paint, bare, np.broadcast_to(rim, (H, W))


def test_the_eraser_on_one_side_and_the_brush_on_the_other():
    paint, bare, rim = beside_paper(70)
    a = area(paint, now=BLUE, angle=np.pi / 2, bare=bare, rim=rim)
    strokes = painted(a)
    assert a.missing == 0
    sides = set()
    for line, _, colour in strokes:
        left = line[:, 0] < 70
        assert left.all() or not left.any(), "no stroke crosses the edge"
        assert (colour is None) == left.all(), "paint is taken away on paper, and put down beside it"
        assert np.abs(line[:, 0] - 70).min() > 0.3 * WIDTH, "only the rim of the brush gets to the edge"
        sides.add(bool(left.all()))
    assert sides == {True, False}


def test_what_is_wrong_on_paper_is_for_the_eraser():
    paint, bare, rim = beside_paper(70)
    there = np.where(bare[..., None], WHITE, RED).astype(np.uint8)
    there[:, 64:70] = BLUE  # paint that has got over the edge
    strokes = painted(area(paint, now=there, angle=np.pi / 2, bare=bare, rim=rim))
    assert strokes and all(colour is None for _, _, colour in strokes)
    assert all((line[:, 0] < 70).all() for line, _, _ in strokes)


def test_one_stroke_goes_along_something_thin():
    y, x = np.mgrid[:H, :W]
    deep = 4 - np.abs(x + 0.5 - 80 - 12 * np.sin(y / 25))  # a stem that sways
    paint = np.where(deep[..., None] > 0, np.float32(RED), np.float32(WHITE))
    a = area(paint, angle=np.pi / 2, bare=deep <= 0, rim=(deep > 3) | (deep < -5))
    way = Way("round", even=4, long=60, like=20, keep=4, reach=4, thin=(0.15, 0.25), taper=0.5)
    strokes = painted(a, way)
    first = next(line for line, _, colour in strokes if colour is not None)
    assert np.ptp(first[:, 1]) > 0.9 * H, "and not a dash here and a dash there"
    assert (a.wrong[deep > 1] < 6).mean() > 0.95 and len(strokes) < 15


def test_the_pen_presses_less_where_a_stem_gets_thinner():
    y, x = np.mgrid[:H, :W]
    half = 4 * (110 - y) / 110  # it ends in a point at the bottom
    deep = half - np.abs(x + 0.5 - 80)
    paint = np.where(deep[..., None] > 0, np.float32(RED), np.float32(WHITE))
    ridge = (deep > 0.9 * half - 0.6) & (deep > 0)
    a = area(paint, angle=np.pi / 2, bare=deep <= 0, rim=ridge | (deep < -5), room=np.abs(deep))
    way = Way("ink", even=4, long=60, like=20, keep=4, reach=4)
    line, size, _ = next(s for s in painted(a, way) if s[2] is not None)
    assert np.ptp(line[:, 1]) > 100, "in one go"
    wide = np.interp(line[:, 2], *PEN) * size
    there = 2 * np.interp(line[:, 1], np.arange(H), half[:, 0])
    assert (wide < there + 0.3).all() and (wide > there - 2.5)[there > 3].all(), (
        "as wide as the stem is there"
    )
    assert wide[line[:, 1].argmax()] < 1.5


def test_hands_off():
    may = np.zeros((H, W), bool)
    may[30:90, 40:120] = True
    for line, _, _ in painted(area(RED, may=may)):
        assert (line[:, 0] > 38).all() and (line[:, 0] < 122).all()  # a hand isn't perfectly steady
        assert (line[:, 1] > 28).all() and (line[:, 1] < 92).all()


def test_only_a_part():
    a = area(RED)
    left = np.zeros((H, W), bool)
    left[:, :50] = True
    a.only(left)
    assert all((line[:, 0] < 53).all() for line, _, _ in painted(a))
    a.only(~left)
    assert painted(a), "and then the other one"


def test_a_first_shape_is_painted_even_if_nothing_is_wrong():
    a = area(RED, now=RED)
    assert painted(a) == []
    a.everywhere()
    assert len(painted(a)) > 10


def test_a_small_light_gets_a_dab():
    paint = np.full((H, W, 3), BLUE, np.float32)
    y, x = np.mgrid[:H, :W]
    spot = np.hypot(x - 80, y - 60) < 5
    paint[spot] = 250, 240, 200
    a = area(paint, now=BLUE)
    strokes = painted(a)
    line, _, colour = strokes[0]
    assert np.abs(line[:, :2] - [80, 60]).max() < 6 and np.ptp(line[:, :2], axis=0).max() < WIDTH
    assert np.abs(np.asarray(colour) - [250, 240, 200]).max() < 6, "its own colour, not mixed with the dark"
    assert len(strokes) < 6, "and what it has covered too much of is mended"


def test_a_dab_is_as_long_as_the_light():
    y, x = np.mgrid[:H, :W]
    long = []
    for reach in (5, 9):
        paint = np.full((H, W, 3), BLUE, np.float32)
        paint[(abs(x - 80) < reach) & (abs(y - 60) < 4)] = 250, 240, 200
        a = area(paint, now=BLUE)
        long.append(np.ptp(Hand._dab(a, 80, 60)[:, 0]))
    assert long == pytest.approx([0.6 * WIDTH, 1.1 * WIDTH])


def test_a_flat_brush_is_wide_one_way_and_thin_the_other():
    flat = Way("flat")
    along, up = flat.wide(0.0), flat.wide(np.pi / 2)
    assert along < 0.45 < 0.9 < up
    assert flat.wide(0.0, 0.5) < flat.wide(0.0, 0.8) == pytest.approx(along, rel=0.1)
    side, down = np.array([[0, 0], [30, 0]]), np.array([[0, 0], [0, 30]])
    assert flat.size(side) > 1.5 * flat.size(down), "whoever turns the brush gets the same width"
    round_ = Way("round")
    assert round_.wide(0.0) == round_.wide(np.pi / 2)


def test_pressure_rises_and_falls():
    line = np.column_stack([np.linspace(0, 100, 40), np.zeros(40)])
    hand = Hand(np.random.default_rng(3))
    pressed = np.array([hand.pressed(line, WAY, 0.05 * WIDTH)[:, 2] for _ in range(20)]).mean(0)
    assert len(pressed) == 16
    assert pressed[0] < 0.7 < 0.9 < pressed[8] and pressed[-1] < 0.7
    assert np.argmax(pressed > 0.9) > np.argmax(pressed[::-1] > 0.9), "it takes longer to press than to lift"


def test_the_same_seed_paints_the_same():
    one, two = (painted(area(RED), seed=7) for _ in range(2))
    assert len(one) == len(two)
    assert all((a[0] == b[0]).all() and a[1] == b[1] for a, b in zip(one, two, strict=True))

# SPDX-License-Identifier: GPL-3.0-or-later
"""Many strokes that are planned at the same time, and seams between strokes that get blended."""

import itertools

import numpy as np
import pytest
from areas import BLUE, RED, WHITE, H, W, area
from scipy import ndimage as ndi

from nyalette_worker import many
from nyalette_worker.hand import Hand, Way, in_order

WAY = Way("round", short=0.7, even=2, long=11, like=7, rough=0.0, slim=True)
SMALL = 4.0  # how wide the brush is
Y, X = np.mgrid[:H, :W]


def planned(a, way=WAY, most=9999, dabs=True, seed=1):
    return many.strokes(a, way, np.random.default_rng(seed), most, dabs)


def covered(strokes, width=SMALL):
    """how many strokes lie on every pixel"""
    count = np.zeros((H, W), int)
    for line, _ in strokes:
        far = np.min([np.hypot(X + 0.5 - x, Y + 0.5 - y) for x, y in dense(line)], axis=0)
        count += far < width / 2
    return count


def dense(line):
    way = np.r_[0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
    return np.column_stack([np.interp(np.arange(0, way[-1] + 1), way, v) for v in line.T])


def test_they_cover_what_is_wrong_and_hardly_each_other():
    a, done, made = area(RED, width=SMALL), [], []
    for _ in range(4):  # after each round somebody looks at the canvas again
        strokes = planned(a)
        count = covered(strokes)
        assert (count > 2).mean() < 0.03
        a.compare(np.where((count > 0)[..., None], a.goal, a.now))
        done.append((a.wrong < 5).mean())
        made.append(len(strokes))
    assert done[0] > 0.45 and done[-1] > 0.97
    assert made[-1] < made[0] / 5, "and then there is hardly anything left to do"
    assert planned(area(RED, now=RED, width=SMALL)) == [], "what is good enough needs nothing"


def test_they_begin_everywhere():
    """also in the last rows and columns, where no whole square is left"""
    x, y = many.places(area(RED, width=14))
    assert x.min() < 11 and y.min() < 11 and x.max() >= 154 and y.max() >= 110


def test_a_stroke_ends_where_the_picture_changes():
    paint = np.where((X < 80)[..., None], np.float32(RED), np.float32(BLUE))
    strokes = planned(area(paint, width=SMALL))
    assert len(strokes) > 20
    for line, colour in strokes:
        side = line[np.abs(line[:, 0] - 80) > SMALL / 2, 0] < 80
        assert side.all() or not side.any()
        if len(side) == len(line):
            assert np.abs(colour - (RED if side[0] else BLUE)).max() < 12


def test_those_that_do_the_most_good_come_first():
    """the whole of it is a little off, and one band is quite wrong"""
    now = np.where((abs(Y - 60) < 6)[..., None], np.uint8(WHITE), np.uint8((190, 60, 50)))
    a = area(RED, now=now, width=SMALL, off=1.0)
    few = planned(a, most=6)
    assert len(few) == 6 and all(abs(line[:, 1] - 60).max() < 8 for line, _ in few)
    assert len(planned(a)) > 20


def test_hands_off():
    may = (X > 40) & (X < 100) & (Y > 30) & (Y < 80)
    strokes = planned(area(RED, may=may, width=SMALL), dabs=False)
    assert len(strokes) > 10
    points = np.concatenate([line for line, _ in strokes])
    assert may[points[:, 1].astype(int), points[:, 0].astype(int)].all()


def test_the_empty_paper_is_not_for_them():
    """a brush stays as far from its edge as its own rim reaches, and none of the paper gets into a colour"""
    bare, deep = X < 70, np.abs(X + 0.5 - 70)
    paint = np.where(bare[..., None], np.float32(WHITE), np.float32(RED))
    a = area(paint, now=BLUE, angle=np.pi / 2, width=SMALL, bare=bare, rim=deep >= 0.4 * SMALL)
    a.only(~bare)
    strokes = planned(a)
    assert len(strokes) > 10
    assert all((line[:, 0] > 71).all() for line, _ in strokes)
    assert all(np.abs(colour - RED).max() < 2 for _, colour in strokes)


@pytest.mark.parametrize(("dabs", "found"), [(True, True), (False, False)])
def test_a_small_light_is_a_dab(dabs, found):
    paint = np.full((H, W, 3), BLUE, np.float32)
    paint[np.hypot(X - 80, Y - 60) < 2.5] = 250, 240, 200
    strokes = planned(area(paint, now=BLUE, width=SMALL), dabs=dabs)
    assert bool(strokes) == found
    for line, _ in strokes:
        assert np.abs(line - (80, 60)).max() < 1.5 * SMALL


def test_the_hand_takes_the_nearest_one_next():
    a = area(RED, width=SMALL)
    strokes = planned(a)
    hand = Hand(np.random.default_rng(1))
    made = [line[:, :2] for line, _, _ in hand.follow(a, WAY, strokes)]
    assert len(made) == len(strokes)
    assert hand.at == pytest.approx(made[-1][-1], abs=SMALL)

    def hops(lines):
        return np.median([np.hypot(*(b[0] - a[-1])) for a, b in itertools.pairwise(lines)])

    assert hops(made) < 0.35 * hops([line for line, _ in strokes])


def test_the_hand_rather_goes_on_than_back():
    """These strokes are the same on every computer. In one plain colour all strokes are equally good, so
    which of them get planned depends on how a processor rounds"""
    chance = np.random.default_rng(1)
    begins, turned = chance.uniform(0, 300, (400, 2)), chance.uniform(0, 2 * np.pi, 400)
    ends = begins + 12 * np.column_stack([np.cos(turned), np.sin(turned)])
    strokes = [(line, RED) for line in np.stack([begins, ends], axis=1)]
    ways = [line[-1] - line[0] for line, _ in in_order(strokes, np.zeros(2))]
    same = [a @ b > 0 for a, b in itertools.pairwise(ways)]
    assert len(ways) == len(strokes)
    assert np.mean(same) > 0.58, "without the rule it is about half"


def test_nothing_to_do():
    assert list(in_order([], np.zeros(2))) == []


def seam(a):
    """how many of the lines run along the edge that lies across the area, and how many elsewhere"""
    lines = list(many.seams(a))
    near = [np.abs(line[:, 1] - 60).max() < a.width for line in lines]
    return sum(near), len(near) - sum(near)


def test_a_seam_that_the_picture_does_not_have():
    now = np.where((Y < 60)[..., None], np.uint8((200, 60, 50)), np.uint8((180, 40, 30)))
    there, elsewhere = seam(area((190, 50, 40), now=now))
    assert there and not elsewhere
    paint = now.astype(np.float32)
    assert seam(area(paint, now=now)) == (0, 0), "an edge that belongs there stays"


def test_blending_stays_where_it_may():
    """beside it something may be finished already"""
    now = np.where((Y < 60)[..., None], np.uint8((200, 60, 50)), np.uint8((180, 40, 30)))
    may = X < 90
    lines = list(many.seams(area((190, 50, 40), now=now, may=may)))
    assert lines and max(line[:, 0].max() for line in lines) < 92


def test_no_seam_twice():
    now = np.where((Y < 60)[..., None], np.uint8((200, 60, 50)), np.uint8((180, 40, 30)))
    a = area((190, 50, 40), now=now)
    on = np.zeros((H, W), int)
    for line in many.seams(a):
        x, y = dense(line).astype(int).T
        one = np.zeros((H, W), bool)
        one[y, x.clip(0, W - 1)] = True
        on += ndi.binary_dilation(one, iterations=2)
    assert on[:, 10:-10].max() <= 2

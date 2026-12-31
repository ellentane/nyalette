# SPDX-License-Identifier: GPL-3.0-or-later
"""Something thin becomes the lines that somebody would draw it with."""

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from nyalette_worker.strands import strands

W, H = 300, 200


def drawn(*lines, wide=3):
    image = Image.new("1", (W, H))
    for line in lines:
        ImageDraw.Draw(image).line(line, 1, wide)
    return np.asarray(image)


@pytest.mark.parametrize("wide", (1, 3, 5))
@pytest.mark.parametrize("end", ((280, 30), (280, 170), (40, 190)))
def test_a_line_from_end_to_end_along_its_middle(wide, end):
    (line,) = strands(drawn([(20, 30), end], wide=wide), 12)
    first, last = sorted(line[[0, -1]], key=lambda p: math.dist(p, (20, 30)))
    assert math.dist(first, (20, 30)) < 3 and math.dist(last, end) < 3
    along = np.subtract(end, (20, 30)) / math.dist(end, (20, 30))
    beside = np.abs((line - (20, 30)) @ [-along[1], along[0]])
    assert beside[4:-4].max() < 0.8, "in the middle, not at one side; its ends have corners"
    assert np.linalg.norm(np.diff(line, axis=0), axis=1).max() < 2, "without a gap"


def test_a_bend_is_no_reason_to_stop():
    (leg,) = strands(drawn([(20, 100), (150, 20), (280, 150)]), 12)
    assert np.linalg.norm(leg - (150, 20), axis=1).min() < 3


def test_a_branch_comes_after_the_longest_way():
    found = strands(drawn([(20, 100), (280, 100)], [(150, 100), (150, 20)]), 12)
    assert [len(line) // 10 for line in found] == [26, 7]
    star = [[(150, 100), (150 + 90 * math.cos(a), 100 + 90 * math.sin(a))] for a in np.arange(6) * 1.047]
    long = [len(line) for line in strands(drawn(*star), 12)]
    assert len(long) in (3, 4, 5) and sum(long) > 5 * 75, "two legs at a time, or one"


@pytest.mark.parametrize("wide", (1, 2, 3))
@pytest.mark.parametrize("apart", (4, 6))
@pytest.mark.parametrize("joined", (False, True))
def test_strings_side_by_side_stay_apart(wide, apart, joined):
    strings = 45 + apart * np.arange(30)
    bar = [[(45, 40), (45 + apart * 29, 40)]] if joined else []
    found = strands(drawn(*([(x, 40), (x, 160)] for x in strings), *bar, wide=wide), 12)
    # the longest way goes down on one side and up on the other, so that one counts twice
    halves = [half for line in found for half in np.array_split(line, 2)]
    for y in (60, 140):
        near = [half[np.abs(half[:, 1] - y).argmin()] for half in halves]
        across = [at[0] for at in near if abs(at[1] - y) < 1]
        assert len(across) == len(strings) and np.abs(np.sort(across) - strings).max() < 0.8


def test_a_dot_is_a_short_line():
    mask = np.zeros((H, W), bool)
    mask[50:54, 50:54] = True
    (dot,) = strands(mask, 12)
    assert np.abs(dot - 51.5).max() < 2.2
    assert strands(mask & False, 12) == []


def test_a_short_branch_is_left_out():
    mask = drawn([(20, 100), (280, 100)], [(150, 100), (150, 93)])
    assert len(strands(mask, 12)) == 1 and len(strands(mask, 2)) == 2


def test_right_up_to_the_rim_and_not_over_it():
    mask = np.zeros((H, W), bool)
    mask[0], mask[:, -1] = True, True
    mask |= drawn([(0, 150), (40, H)], [(100, 60), (W, 90)], wide=5)
    found = np.concatenate(strands(mask, 12))
    assert len(found) > 0.95 * (W + H + 50 + 200)
    assert (found >= 0).all() and (found <= (W - 1, H - 1)).all()

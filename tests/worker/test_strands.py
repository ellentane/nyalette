# SPDX-License-Identifier: GPL-3.0-or-later
"""Something thin becomes the lines that somebody would draw it with."""

import itertools
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from nyalette_worker.strands import between, measured, ridges, strands, traced, widths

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
    assert [len(line) // 10 for line in found] == [26, 8]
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


def light(*lines, below=None, K=8):
    """how light a small picture is: lines on something light, and what is below them may be darker"""
    image = Image.new("L", (W * K, H * K), 90)
    pen = ImageDraw.Draw(image)
    if below is not None:
        pen.polygon([(0, 40 * K), (W * K, 160 * K), (W * K, H * K), (0, H * K)], below)
    for line, wide, tone in lines:
        pen.line([(x * K, y * K) for x, y in line], tone, round(wide * K))
    return np.asarray(image.resize((W, H), Image.Resampling.BOX)).astype(np.float32)


ACROSS = [(20, 48), (280, 152)]


@pytest.mark.parametrize("wide", (1.5, 2, 3, 4))
@pytest.mark.parametrize("below", (None, 60))
def test_how_wide_a_line_is(wide, below):
    picture = light((ACROSS, wide, 25), below=below)
    first, *others = strands(traced(ridges(picture, (1.6, 2.6)), 1.4, 5.4), 60)
    line, found, darker = measured(picture, first)
    x, y = line[(line[:, 0] > 22) & (line[:, 0] < 278)].T  # the edge goes on without it
    assert np.quantile(np.abs(y - 48 - (x - 20) * 0.4), 0.95) < 1, "right through its middle"
    assert found == pytest.approx(wide, abs=0.6)
    assert all(measured(picture, other)[2] < 3 for other in others)
    assert darker == pytest.approx((60 if below else 90) - 25, abs=13)  # a pixel is wider than some of it


@pytest.mark.parametrize("aside", (-1.5, 0, 1.5))
@pytest.mark.parametrize("turned", (1, -1))
def test_it_is_found_from_beside_it(aside, turned):
    """on which side the light is makes no difference"""
    picture = light((ACROSS, 2, 25), below=60)
    x = np.linspace(40, 260, 220)
    beside = np.column_stack([x, 47.5 + (x - 20) * 0.4 + aside])[::turned]
    line, wide, darker = measured(picture, beside)
    assert np.abs(line[:, 1] - 47.5 - (line[:, 0] - 20) * 0.4).max() < 0.8
    assert wide == pytest.approx(2, abs=0.7) and darker == pytest.approx(60 - 25, abs=10)


def test_a_pen_that_is_pressed_more_and_less():
    x = np.linspace(20, 280, 40)
    parts = [([(a, 60), (b, 60)], 1.2 + 3 * (a - 20) / 260, 25) for a, b in itertools.pairwise(x)]
    picture = light(*parts)
    line = np.column_stack([np.arange(24, 276), np.full(252, 59.5)])
    line, wide, darker = widths(picture, line)
    assert np.abs(line[:, 1] - 59.5).max() < 0.6
    assert np.abs(wide - (1.2 + 3 * (line[:, 0] - 20) / 260))[60:-40].max() < 0.6
    assert wide[:20].max() < 0.6 * wide[-40:].min()
    assert darker.min() > 40


def test_lines_close_together_are_not_one_wide_line():
    rows = [([(20, y), (280, y)], 2, 25) for y in (90, 95, 100, 105, 110)]
    _, wide, _ = widths(light(*rows), np.column_stack([np.arange(24, 276), np.full(252, 99.5)]))
    assert np.abs(wide - 2).max() < 0.7


def test_an_edge_is_no_line():
    picture = light(below=30)
    for sign in (1, -1):
        for line in strands(traced(ridges(sign * picture, (1.6, 2.6)), 1.4, 5.4), 60):
            assert measured(sign * picture, line)[2] < 3


def test_a_faint_line_goes_on_if_it_is_clear_somewhere():
    clear = light((ACROSS, 2, 30))
    fading = 90 + (clear - 90) * np.linspace(0.08, 1, W, dtype=np.float32)
    (line,) = strands(traced(ridges(fading, (1.6, 2.6)), 1.4, 5.4), 60)
    assert np.ptp(line[:, 0]) > 240
    assert not strands(traced(ridges(90 + (clear - 90) * 0.12, (1.6, 2.6)), 1.4, 5.4), 60)


def upright(*lines):
    """how light a picture is that has lines from top to bottom. For each: where, how wide and how light"""
    light, k = np.full((H, W * 8), 96.0), 8
    for x, wide, tone in lines:
        light[:, round((x - wide / 2) * k) : round((x + wide / 2) * k)] = tone
    return ndi.gaussian_filter(light.reshape(H, W, k).mean(2), 0.5)


@pytest.mark.parametrize("apart", (6, 8, 10))
def test_what_lies_between_two_lines_is_none(apart):
    """a lock of hair that is darker than what is behind it, with a line on each side"""
    sides = 150 - apart / 2, 150 + apart / 2
    much = ridges(upright((150, apart, 74), *((x, 2, 24) for x in sides)), (0.7, 1, 1.6, 2.4))
    much[between(much, 5 + apart // 10)] = 0
    found = strands(traced(much, 2.2, 3.4), 9)
    assert len(found) == 2
    for line, x in zip(sorted(found, key=lambda line: line[0, 0]), sides, strict=True):
        assert np.abs(line[8:-8, 0] + 0.5 - x).max() < 0.8 and len(line) > H - 10


def test_a_fine_line_beside_a_strong_one_stays():
    much = ridges(upright((100, 2.5, 20), (105, 1.5, 80)), (0.7, 1, 1.6, 2.4))
    assert not between(much, 6)[:, 105].any() and not between(much, 6)[:, 100].any()

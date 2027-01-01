# SPDX-License-Identifier: GPL-3.0-or-later
"""Something thin becomes the lines that somebody would draw it with."""

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from nyalette_worker.strands import measured, ridges, strands, traced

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

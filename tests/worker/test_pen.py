# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines: what the model writes, how it becomes smooth, and how it finds the line that it should follow."""

import numpy as np
import pytest

import scene
from nyalette_worker.pen import darkness, follow, read, smooth


def distance(line, way):
    """of every point of a line to the nearest one of another"""
    return np.hypot(*(line[:, None, :2] - way[None, :, :2]).T).min(0)


@pytest.mark.parametrize(
    "text",
    [
        "100,200,3 500,600,9",
        "100 200 3 500 600 9",
        "100, 200, 3 500, 600, 9",
        "100,200,3; 500,600,9",
        " 100,200,3,\n500,600,9, ",
        "0.1,0.2,3 0.5,0.6,9",
    ],
)
def test_however_it_is_written(text):
    assert read(text, 2000, 1000) == pytest.approx(np.array([[200, 200, 1 / 3], [1000, 600, 1]]))


def test_pressure_can_be_left_out():
    assert read("1,2 3,4,7 5,6", 1000, 1000)[:, 2] * 9 == pytest.approx([5, 7, 7])


@pytest.mark.parametrize("text", ["", "a,b,c", "1,2,3,4 5,6,7,8", "1 2 3 4", "nan,2,3 4,5,6", "1,2 4000,5"])
def test_what_is_no_line(text):
    with pytest.raises(ValueError):
        read(text, 1000, 1000)


def test_a_smooth_line_meets_every_point():
    points = np.array([[10, 10, 0.1], [90, 30, 0.9], [120, 140, 0.5], [125, 145, 1], [300, 100, 0.0]])
    line = smooth(points)
    assert distance(points, line).max() < 1e-6
    assert np.hypot(*np.diff(line[:, :2], axis=0).T).max() < 8
    assert line[:, 2].min() > 0 and line[:, 2].max() <= 1
    straight = smooth(np.array([[0, 0, 0.5], [30, 60, 0.5], [100, 200, 0.5]]))
    assert np.abs(straight[:, 1] - 2 * straight[:, 0]).max() < 1e-6


def drawn(*ways, w=600, h=400, width=5):
    """a picture with these lines, and each of them as a row of points"""
    layer = scene.Layer("x", np.zeros((h, w, 4), np.uint8))
    for way in ways:
        scene.stroke(layer, way, width, taper=False)
    # the middle of the first pixel is at 0
    seen = [scene.curve(way) - 0.5 for way in ways]
    return scene.flat(scene.Drawing(w, h, [scene.Layer("p", np.full((h, w, 4), 255, np.uint8)), layer])), seen


WAY = [(60, 300), (180, 120), (330, 180), (420, 320), (540, 260)]


def wobbly(way, by):
    """somebody draws along a line, but not very well"""
    p = scene.curve(way)[::40]
    p += by * np.random.default_rng(3).uniform(-1, 1, p.shape)
    return smooth(np.column_stack([p, np.full(len(p), 0.7)]))


@pytest.mark.parametrize("width", [2, 5, 9])
def test_it_ends_up_on_the_line(width):
    picture, (way,) = drawn(WAY, width=width)
    line = wobbly(WAY, 6)
    assert distance(line, way).max() > 5
    found = follow(line, darkness(picture[..., :3]), 14)
    assert distance(found, way).max() < 1.5
    assert (found[:, 2] == line[:, 2]).all()


def test_the_nearest_of_two_lines():
    other = [(x, y + 24) for x, y in WAY]
    picture, (way, _) = drawn(WAY, other)
    found = follow(wobbly(WAY, 4), darkness(picture[..., :3]), 14)
    assert distance(found, way).max() < 1.5


def test_nothing_to_follow():
    picture, _ = drawn([(20, 20), (580, 24)])
    line = wobbly(WAY, 6)
    assert (follow(line, darkness(picture[..., :3]), 14) == line).all()


def test_over_a_gap():
    """a line that is interrupted for a short way"""
    picture, (way,) = drawn(WAY)
    picture[100:200, 235:275] = 255
    found = follow(wobbly(WAY, 6), darkness(picture[..., :3]), 14)
    beside = np.abs(found[:, 0] - 255) > 30
    assert distance(found, way)[beside].max() < 1.5
    assert distance(found, way).max() < 5

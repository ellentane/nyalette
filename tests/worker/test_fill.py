# SPDX-License-Identifier: GPL-3.0-or-later
"""What is painted into the place of something that was taken away."""

import numpy as np
import pytest

import remember
import scene


@pytest.mark.parametrize(("size", "most"), [(110, 500), (150, 1000), (180, 4000)])
def test_the_middle_of_a_large_hole(size, most):
    """it had the shimmer of something else when too little of the surroundings was looked at"""
    room = scene.room().round().astype(np.uint8)
    y, x = np.mgrid[:750, :1000]
    hole = (x - 480) ** 2 + (y - 400) ** 2 < size**2
    new = remember.fill(np.where(hole[..., None], np.uint8([190, 60, 50]), room), hole)
    assert (new[~hole] == room[~hole]).all()
    assert (np.abs(new.astype(int) - room).max(-1) > 24).sum() < most


@pytest.mark.parametrize("times", [1, 3])
def test_what_was_there_makes_no_difference(times):
    room = scene.room(1000 * times, 750 * times).round().astype(np.uint8)
    y, x = np.mgrid[: len(room), : room.shape[1]]
    hole = (x - 480 * times) ** 2 + (y - 400 * times) ** 2 < (110 * times) ** 2
    red, blue = (np.where(hole[..., None], np.uint8(c), room) for c in ((190, 60, 50), (40, 90, 220)))
    assert (np.abs(remember.fill(red, hole).astype(int) - remember.fill(blue, hole)) <= 1).all()


def test_nothing_else_is_there():
    all_of_it = np.ones((300, 400), bool)
    assert remember.fill(np.full((300, 400, 3), 90, np.uint8), all_of_it).shape == (300, 400, 3)

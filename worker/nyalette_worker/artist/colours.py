# SPDX-License-Identifier: GPL-3.0-or-later
"""Colours as people see them, for somebody who compares them all the time.

OKLab makes too little of differences in colour next to those in lightness. Counted twice, they agree far
better with what people see (CSS Color 4, "ΔEOK2"). Otherwise a brown passes for a dark blue at night."""

import numpy as np

from ..hand import CONES, LINEAR
from ..hand import OPPOSED as PLAIN

OPPOSED = PLAIN * np.float32([[1], [2], [2]])


BACK = np.linalg.inv(OPPOSED.T.astype(np.float64)), np.linalg.inv(CONES.T.astype(np.float64))


def seen(rgb):
    """colours in units of which one can just be seen"""
    return np.cbrt(LINEAR[rgb] @ CONES.T) @ OPPOSED.T * 100


def rgb_of(lab):
    """the other way round than seen()"""
    line = ((np.asarray(lab, np.float64) / 100 @ BACK[0]) ** 3 @ BACK[1]).clip(0, 1)
    return (np.where(line <= 0.0031308, 12.92 * line, 1.055 * line ** (1 / 2.4) - 0.055) * 255).astype(
        np.float32
    )

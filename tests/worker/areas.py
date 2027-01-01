# SPDX-License-Identifier: GPL-3.0-or-later
"""Small areas to paint, in which it is known what has to become of them."""

import numpy as np

from nyalette_worker.drawing import Rect
from nyalette_worker.hand import Area, bytes_of, seen

W, H, WIDTH = 160, 120, 10.0
RED, BLUE, WHITE = (200, 40, 30), (30, 60, 190), (255, 255, 255)


def area(paint, now=WHITE, angle=0.0, may=None, off=5.0, width=WIDTH, **more):
    """colours for the whole of it, or for every pixel"""
    paint = np.broadcast_to(np.float32(paint), (H, W, 3)).copy()
    there = seen(np.broadcast_to(np.uint8(now), (H, W, 3)))
    may = np.ones((H, W), np.float32) if may is None else may.astype(np.float32)
    turned, off = (np.full((H, W), v, np.float32) for v in (angle, off))
    rect = Rect(0, 0, W, H)
    return Area(paint, seen(bytes_of(paint)), there, turned, may, off, width, rect, 1, (W, H), **more)

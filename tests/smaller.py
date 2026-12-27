# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np


def smaller(rgba, step):
    """as helper/copy.cpp has to do it: averages in which see-through pixels count for less. Alpha is rounded
    up, so that the faintest pixel is still there"""
    if step == 1:
        return rgba
    h, w = rgba.shape[:2]
    rows, columns = -(-h // step), -(-w // step)
    wide = np.zeros((rows * step, columns * step, 5), np.int64)
    alpha = rgba[..., 3:].astype(np.int64)
    wide[:h, :w] = np.dstack([rgba[..., :3] * alpha, alpha, np.ones_like(alpha)])
    total = wide.reshape(rows, step, columns, step, 5).sum((1, 3))
    alpha, count = total[..., 3:4], total[..., 4:]
    colour = np.where(alpha > 0, (total[..., :3] + alpha // 2) // np.maximum(alpha, 1), 0)
    return np.dstack([colour, -(-alpha // count)]).astype(np.uint8)

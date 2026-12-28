# SPDX-License-Identifier: GPL-3.0-or-later
"""Arithmetic with pixels.

Krita keeps 8 bits for red, green, blue and alpha, and a half transparent red is still a full red. For mixing,
each colour is multiplied with its alpha first ("light"), in floating point.
"""

import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import ndimage as ndi

from .drawing import Rect


def light(rgba, weight=1.0):
    """height x width x 4: the colours times alpha (0 to 255), and alpha (0 to 1). weight: how much of each
    pixel to take"""
    alpha = rgba[..., 3].astype(np.float32) / 255 * weight
    return np.dstack([rgba[..., :3] * alpha[..., None], alpha])


def on_white(rgba):
    """what is seen of it on white paper"""
    alpha = rgba[..., 3:].astype(np.float32) / 255
    return (rgba[..., :3] * alpha + 255 * (1 - alpha)).round().astype(np.uint8)


def stretch(small, step, rect):
    """enlarges something of which every pixel stands for step x step others: its part rect, with smooth
    transitions"""
    out = small.astype(np.float32)
    for axis, (start, end) in enumerate(((rect.y0, rect.y1), (rect.x0, rect.x1))):
        at = ((np.arange(start, end) + 0.5) / step - 0.5).clip(0, small.shape[axis] - 1)
        low = at.astype(int)
        high = np.minimum(low + 1, small.shape[axis] - 1)
        share = (at - low).astype(np.float32).reshape([-1 if i == axis else 1 for i in range(small.ndim)])
        out = out.take(low, axis) * (1 - share) + out.take(high, axis) * share
    return out


def lay(piece, below):
    """a piece of light over 8-bit pixels. Where the piece has nothing, the pixels stay exactly as they are"""
    top = piece[..., 3]
    rest = below[..., 3].astype(np.float32) / 255 * (1 - top)
    alpha = top + rest
    colour = (piece[..., :3] + below[..., :3] * rest[..., None]) / np.maximum(alpha, 1e-6)[..., None]
    out = np.dstack([colour, alpha * 255]).round().clip(0, 255).astype(np.uint8)
    nothing = top <= 0.002
    out[nothing] = below[nothing]
    return out


def exact(scale=1.0, rotate=0.0, mirror=False):
    """does every pixel stay what it was?"""
    return scale == 1 and not rotate


def placed(piece, rect, about, to, room, scale=1.0, rotate=0.0, mirror=False):
    """moves a piece of light that lies at rect. The point `about` ends up at `to`, everything else is scaled,
    turned (degrees clockwise) and mirrored around it. Returns its new place, at most as large as room, and
    the piece there. Without scaling and turning every pixel stays exactly what it was, and then there
    may be no room given, which means no limit."""
    if not 0.01 <= scale <= 100:
        raise ValueError(f"scale has to be between 0.01 and 100, not {scale}")
    if exact(scale, rotate):
        x, y = round(to[0] - about[0]), round(to[1] - about[1])
        if mirror:
            piece = piece[:, ::-1]
            rect = Rect(round(2 * about[0]) - rect.x1, rect.y0, round(2 * about[0]) - rect.x0, rect.y1)
        new = rect.moved(x, y)
        seen = new.both(room) if room else new
        return seen, piece[seen.moved(-new.x0, -new.y0).cut]

    a = math.radians(rotate)
    flip = -1 if mirror else 1
    there = np.array([[math.cos(a) * flip, -math.sin(a)], [math.sin(a) * flip, math.cos(a)]]) * scale
    corners = [(x, y) for x in (rect.x0, rect.x1) for y in (rect.y0, rect.y1)]
    corners = (np.array(corners) - about) @ there.T + to
    new = Rect(*np.floor(corners.min(0) - 1).astype(int), *np.ceil(corners.max(0) + 1).astype(int)).both(room)
    if new.empty:
        return new, np.zeros((0, 0, 4), np.float32)
    if scale < 1:  # otherwise thin lines would break into dots
        blur = 0.5 * math.sqrt(1 / scale**2 - 1)
        wide = math.ceil(3 * blur) + 1
        piece = ndi.gaussian_filter(np.pad(piece, ((wide, wide), (wide, wide), (0, 0))), (blur, blur, 0))
        rect = rect.grown(wide)
    else:
        piece = np.pad(piece, ((2, 2), (2, 2), (0, 0)))
        rect = rect.grown(2)
    back = np.linalg.inv(there)
    first = back @ (np.array([new.x0, new.y0]) + 0.5 - to) + about - 0.5 - [rect.x0, rect.y0]

    def turned(c):
        return ndi.affine_transform(piece[..., c], back[::-1, ::-1], first[::-1], (new.h, new.w), order=3)

    with ThreadPoolExecutor(4) as at_once:
        out = np.dstack(list(at_once.map(turned, range(4))))
    alpha = out[..., 3] = out[..., 3].clip(0, 1)
    out[..., :3] = out[..., :3].clip(0, 255 * alpha[..., None])
    return new, out

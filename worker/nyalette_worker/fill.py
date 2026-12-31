# SPDX-License-Identifier: GPL-3.0-or-later
"""Paints what could be behind something that was taken out of a painting.

LaMa goes on with the lines and surfaces around a hole. Of all that was tried it is the one that does this in
drawings, too. It looks at 512 x 512 pixels, so what it paints into a very large hole is soft.
"""

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import models
from .drawing import Rect

SIDE = 512
# It gets to see a square this many times as large as the hole. With less it doesn't know how a large hole
# has to look in the middle, with more it has fewer pixels for the details
AROUND = 2.5


def surroundings(hole):
    """what to look at: the hole in the middle, but nothing beyond the picture"""
    at = Rect.of(hole)
    side = max(SIDE, round(AROUND * max(at.w, at.h)))
    first = []
    for start, end, most in ((at.y0, at.y1, hole.shape[0]), (at.x0, at.x1, hole.shape[1])):
        first.append(max(0, min((start + end - side) // 2, most - side)))
    y, x = first
    return np.s_[y : y + side, x : x + side]


def fill(rgb, hole, front=None):
    """The same picture with something new in the hole. Takes some seconds. front: what lies in front of it
    and stays. The model doesn't get to see that, or else it goes on with it"""
    at = surroundings(hole)
    part = hole[at]

    def fitted(pixels, how):
        return np.asarray(Image.fromarray(pixels).resize((SIDE, SIDE), how), np.float32) / 255

    unseen = part if front is None else part | front[at]
    mask = fitted(unseen.astype(np.uint8) * 255, Image.Resampling.BILINEAR) > 0
    # what is in there would still shine through beside it, because a pixel here is made of several around it
    nearest = ndi.distance_transform_edt(unseen, return_distances=False, return_indices=True)
    seen = fitted(rgb[at][tuple(nearest)], Image.Resampling.LANCZOS) * ~mask[..., None]
    lama = models.start("lama", "inpainting_lama_2025jan.onnx")  # not kept, it is large and seldom needed
    [[new]] = lama.run(
        None, {"image": seen.transpose(2, 0, 1)[None], "mask": mask[None, None].astype(np.float32)}
    )
    new = Image.fromarray(new.transpose(1, 2, 0).round().clip(0, 255).astype(np.uint8))
    out = rgb.copy()
    out[at][part] = np.asarray(new.resize(part.shape[::-1], Image.Resampling.LANCZOS))[part]
    return out

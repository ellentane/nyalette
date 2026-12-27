# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds the exact ink and paint of an object.

A model that sees (SAM 2.1) outlines what is in a box, but only roughly. What really belongs to the object is
decided by the strokes: one that is mostly inside is taken whole, one that only passes by is left alone. All
numbers of pixels here are for the smaller version of a drawing, with at most 3,000 pixels on the longer side.
"""

import threading

import numpy as np
import onnxruntime
from PIL import Image
from scipy import ndimage as ndi

from . import models

EIGHT = np.ones((3, 3), bool)  # a pixel has eight neighbours
THREADS = 4  # more isn't faster when Krita and other programs are busy as well
SIDE = 1024  # the size in which SAM looks at a picture
MEAN, SPREAD = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])


class Eye:
    """SAM 2.1. Looking at a new picture takes about a second, every outline in it a few hundredths. Several
    threads can use it: whoever comes while it looks at a picture waits, and then gets what it saw."""

    def __init__(self):
        self.encoder = self.decoder = None
        self.seen = []  # the last pictures and what the encoder made of them
        self.busy = threading.Lock()

    def open(self):
        """loads the model; the first look does it, too"""
        with self.busy:
            self._open()

    def _open(self):
        if self.encoder:
            return
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        self.decoder, self.encoder = (
            onnxruntime.InferenceSession(
                str(models.path("sam2.1-small", f"{part}.onnx")), options, providers=["CPUExecutionProvider"]
            )
            for part in ("prompt_encoder_mask_decoder", "vision_encoder")
        )

    def look(self, rgb):
        with self.busy:
            self._open()
            return self._look(rgb)

    def _look(self, rgb):
        for picture, inside in self.seen:
            if picture is rgb or np.array_equal(picture, rgb):
                return inside
        small = Image.fromarray(rgb).resize((SIDE, SIDE), Image.Resampling.BILINEAR)
        x = ((np.asarray(small, np.float32) / 255 - MEAN) / SPREAD).transpose(2, 0, 1)[None]
        inside = self.encoder.run(None, {"pixel_values": x.astype(np.float32)})
        self.seen = [*self.seen[-2:], (rgb, inside)]
        return inside

    def outline(self, rgb, box):
        """the thing in the box, as a mask. box: left, top, right, bottom in pixels"""
        inside = self.look(rgb)
        h, w = rgb.shape[:2]
        corners = np.asarray(box, np.float32).reshape(2, 2) * np.array([SIDE / w, SIDE / h])
        good, masks, _ = self.decoder.run(
            None,
            {
                "input_points": np.zeros((1, 1, 0, 2), np.float32),
                "input_labels": np.ones((1, 1, 0), np.int64),
                "input_boxes": corners.reshape(1, 1, 4).astype(np.float32),
                **{f"image_embeddings.{i}": e for i, e in enumerate(inside)},
            },
        )
        best = masks[0, 0, int(good[0, 0].argmax())]
        return np.asarray(Image.fromarray(best).resize((w, h), Image.Resampling.BILINEAR)) > 0


def part_of(mask, more=0):
    """the part of an array that holds everything set in a mask, and some pixels more. None if it is empty"""
    ys, xs = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
    if not len(ys):
        return None
    return np.s_[max(ys[0] - more, 0) : ys[-1] + more + 1, max(xs[0] - more, 0) : xs[-1] + more + 1]


def wider(mask, by):
    """grows a mask by some pixels in all eight directions"""
    out = np.zeros_like(mask)
    if at := part_of(mask, by):
        p = mask[at].astype(np.uint8)
        for axis in (0, 1):
            p = ndi.maximum_filter1d(p, 2 * by + 1, axis, mode="constant")
        out[at] = p > 0
    return out


FAR = 6  # faint pixels further away than this from everything solid are strokes of their own
STEPS = sorted(
    (y * y + x * x, y, x)
    for y in range(-FAR, FAR + 1)
    for x in range(-FAR, FAR + 1)
    if 0 < y * y + x * x <= FAR * FAR
)


def strokes(alpha, solid=0.25):
    """numbers the separate strokes of a layer. They are joined where the ink is solid. Faint pixels go with
    the stroke that they lie next to"""
    number, count = ndi.label(alpha > solid * (float(alpha.max()) or 1), EIGHT)
    ys, xs = np.nonzero((alpha > 0) & (number == 0))
    wide = np.pad(number, FAR)
    out = number
    for _, y, x in STEPS:  # from the nearest neighbour to the furthest
        if not len(ys):
            break
        beside = wide[ys + y + FAR, xs + x + FAR]
        hit = beside > 0
        out[ys[hit], xs[hit]] = beside[hit]
        ys, xs = ys[~hit], xs[~hit]
    if len(ys):
        faint = np.zeros(alpha.shape, bool)
        faint[ys, xs] = True
        more, others = ndi.label(faint, EIGHT)
        out[ys, xs] = more[ys, xs] + count
        count += others
    return out, count


def along(mask, line, reach=4):
    """the share of a mask's edge that has a line beside it"""
    at = part_of(mask, reach + 1)
    mask = mask[at]
    edge = mask & ~ndi.binary_erosion(mask, EIGHT)
    return wider(line[at], reach)[edge].mean()


def strokes_of(alpha, mask, box, *, whole=0.75, share=0.2, graze=0.4, local=0.7, own=0.5):
    """the object's ink on one layer, as a mask.

    A stroke that is at least `whole` inside the outline is taken whole, and so is a separate piece that lies
    in the box and at least `share` under the outline, like a leaf that was outlined badly. A stroke that only
    grazes the object is left whole. Ink that is joined to other things is cut along the outline, and the
    soft edge that the cut leaves behind is taken too.
    """
    out = np.zeros(alpha.shape, bool)
    ink = np.flatnonzero(alpha)  # most of a layer is empty, so everything here goes over the ink only
    if not len(ink) or not mask.any():
        return out
    number, count = strokes(alpha)
    weight = alpha.ravel()[ink].astype(float)
    stroke = number.ravel()[ink]

    def on(m):
        return m.ravel()[ink]

    def amount(where=1.0, of=stroke, n=count):
        return np.bincount(of, weight * where, n + 1)

    near = on(wider(mask, 3))
    inside = amount(near) / np.maximum(amount(), 1e-6)
    take = inside >= whole
    left, top, right, bottom = box
    slack = 0.02 * max(right - left, bottom - top)
    pieces = ndi.find_objects(number)
    for i in np.nonzero(inside >= share)[0]:
        if i and pieces[i - 1]:
            ys, xs = pieces[i - 1]
            fits_x = xs.start >= left - slack and xs.stop <= right + slack
            take[i] |= fits_x and ys.start >= top - slack and ys.stop <= bottom + slack

    depth = np.zeros(alpha.shape)
    at = part_of(mask, 1)
    depth[at] = ndi.distance_transform_edt(mask[at])
    size = max(depth.max(), 1)
    reach = np.zeros(count + 1)
    np.maximum.at(reach, stroke, on(depth))
    # an outline lies at the edge of the object almost entirely, a neighbour mostly beyond it
    around = on(wider(mask, max(8, int(0.5 * size))))
    here = amount(near) / np.maximum(amount(around), 1e-6)
    leave = (inside < whole) & ~take & (reach < graze * size) & (here < local)
    take[0] = leave[0] = False
    for i in np.nonzero(leave)[0]:
        # a line that runs along at least `own` of the edge is the object's own, whatever it is joined to
        leave[i] = along(mask, number == i) < own
    chosen = (on(wider(mask, 1)) & ~leave[stroke]) | take[stroke]

    rest = ~chosen & ~leave[stroke]
    out.ravel()[ink[rest]] = True
    crumb, crumbs = ndi.label(out, EIGHT)
    crumb = on(crumb)
    beside = amount(rest & on(wider(mask, 5)), crumb, crumbs)
    beside = beside / np.maximum(amount(rest, crumb, crumbs), 1e-6) >= 0.97
    beside[0] = False
    out[:] = False
    out.ravel()[ink[chosen | beside[crumb]]] = True
    return out


def painted_into(layer, mask):
    """is the object part of a painted surface, with paint all around it? None if it isn't on this layer"""
    alpha, colour = layer[..., 3], layer[..., :3].astype(np.float32)
    ring = wider(mask, 16) & ~wider(mask, 5)
    if (alpha[mask] > 0).mean() < 0.002:
        return None
    if (alpha[ring] > 245).mean() <= 0.97:
        return False
    plain = colour[mask].std(0).max() < 12
    same = np.abs(colour[mask].mean(0) - colour[ring].mean(0)).max() < 12
    return None if plain and same else True  # a background that goes on behind the object

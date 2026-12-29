# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds the exact ink and paint of an object.

A model that sees (SAM 2.1) outlines what is in a box, but only roughly. What really belongs to the object is
decided by the strokes: one that is mostly inside is taken whole, one that only passes by is left alone. All
numbers of pixels here are for the smaller version of a drawing, with at most 3,000 pixels on the longer side.
"""

import itertools
import threading

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import models
from .pixels import CLEAR, edges, on_white

EIGHT = np.ones((3, 3), bool)  # a pixel has eight neighbours
SIDE = 1024  # the size in which SAM looks at a picture
DOTS = 256  # its outlines have only this many dots on each side, so they can be off by one of them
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
        self.decoder, self.encoder = (
            models.start("sam2.1-small", f"{part}.onnx")
            for part in ("prompt_encoder_mask_decoder", "vision_encoder")
        )

    def look(self, rgb):
        with self.busy:
            self._open()
            return self._look(rgb)

    def _look(self, rgb):
        for i, (picture, inside) in enumerate(self.seen):
            if picture is rgb or np.array_equal(picture, rgb):
                self.seen.append(self.seen.pop(i))  # the one that nobody has asked for is forgotten first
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


def rim(mask):
    """the pixels at the edge of a mask"""
    return mask & ~ndi.binary_erosion(mask, EIGHT)


def along(mask, line, reach=4):
    """the share of a mask's edge that has a line beside it"""
    at = part_of(mask, reach + 1)
    return wider(line[at], reach)[rim(mask[at])].mean()


def has_edge(pixels, outline):
    """Is there an edge along an outline on this layer alone? True or False if that is certain. None if it has
    edges beside the outline too, like a painting full of detail, or if there is no room beside it"""
    reach = max(2, round(max(outline.shape) / DOTS / 2))
    ys, xs = np.nonzero(rim(outline))
    h, w = np.ptp(ys) + 1, np.ptp(xs) + 1
    top, left = max(ys.min() - 2 * h, 0), max(xs.min() - 2 * w, 0)
    p = pixels[top : ys.max() + 2 * h, left : xs.max() + 2 * w]
    there = wider(edges(np.dstack([on_white(p), p[..., 3]])) > CLEAR, reach)

    def share(right, down):
        y, x = ys - top + down, xs - left + right
        inside = (y >= 0) & (y < p.shape[0]) & (x >= 0) & (x < p.shape[1])
        return there[y[inside], x[inside]].mean() if inside.mean() > 0.7 else None

    here = share(0, 0)
    if here < 0.3:
        return False
    steps = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
    beside = [share(int(1.1 * x * w), int(1.1 * y * h)) for x, y in steps]
    beside = [x for x in beside if x is not None]
    return True if len(beside) > 2 and here > max(0.5, max(beside) + 0.3) else None


def alike(a, b):
    """how much two outlines run along the same way, 0 to 1. For 144 objects over photos, textures and lines
    it was above 0.7 if both showed the same thing, but for 3 of them, and else below, but for 3 tiny ones"""
    a, b = ndi.binary_fill_holes(a), ndi.binary_fill_holes(b)
    if not a.any() or not b.any():
        return 0.0
    size = min(x.stop - x.start for x in part_of(a))
    reach = int(np.clip(0.1 * size, 2, max(2, 1.5 * max(a.shape) / DOTS)))
    a, b = rim(a), rim(b)
    there, back = wider(b, reach)[a].mean(), wider(a, reach)[b].mean()
    return 2 * there * back / max(there + back, 1e-6)


def goes_on(alpha, outline):
    """is what is drawn inside an outline just as common right outside of it, like grass or rain?"""
    dot = max(2, round(max(outline.shape) / DOTS))
    beside = wider(outline, 3 * dot) & ~wider(outline, dot)
    return (alpha[beside] > 0).mean() > 0.3 * (alpha[outline] > 0).mean()


def with_hidden(mask, alpha, shown):
    """What is clipped can only be seen in part. When most of what you see of a stroke belongs to the object,
    the whole stroke does. alpha: of the layer. shown: how much of that can be seen"""
    number, count = ndi.label(alpha > 0, EIGHT)
    its, seen = (np.bincount(number[x], minlength=count + 1) for x in (mask & (shown > 0), shown > 0))
    whole = its > 0.75 * seen
    whole[0] = False
    return mask | whole[number]


def filled_in(outline):
    """an outline with everything inside of it. For something that is only drawn with lines it may be nothing
    but these lines, and where the edge of the picture cuts them off, it closes them"""
    full = ndi.binary_fill_holes(outline)
    for down, right in itertools.product((1, -1), repeat=2):
        here = full[::down, ::right]  # one corner after the other is at the top left
        sides = np.r_[here[::-1, 0], here[0, 1:]]
        if (sides & ~np.r_[False, sides[:-1]]).sum() == 2:  # one line goes out there and comes back
            closed = ndi.binary_fill_holes(np.pad(here, ((1, 0), (1, 0)), constant_values=True))[1:, 1:]
            if here.sum() < closed.sum() / 4:
                return closed[::down, ::right]
    return full


def goes_beyond(ink, mask, picture):
    """which ink outside of the picture is joined to an object that the edge of the picture cuts off, and the
    separate pieces that lie there, as numbers. ink: where something is drawn, also outside. mask: what
    belongs to the object inside. picture: where the picture is in it"""
    outside = ink.copy()
    outside[picture] = False
    pieces, count = ndi.label(outside, EIGHT)
    near = ndi.grey_dilation(pieces, footprint=EIGHT)[picture]  # which one touches the edge there
    its, all = (np.bincount(near[x], minlength=count + 1) for x in (mask, ink[picture]))
    joined = its > all / 2
    joined[0] = False
    return joined[pieces], pieces


def strokes_of(alpha, mask, box, *, whole=0.75, share=0.2, graze=0.4, local=0.7, own=0.5):
    """the object's ink on one layer, as a mask, and which of it are whole strokes.

    A stroke that is at least `whole` inside the outline is taken whole, and so is a separate piece that lies
    in the box and at least `share` under the outline, like a leaf that was outlined badly. A stroke that only
    grazes the object is left whole. Ink that is joined to other things is cut along the outline, and the
    soft edge that the cut leaves behind is taken too.
    """
    out, entire = np.zeros((2, *alpha.shape), bool)
    ink = np.flatnonzero(alpha)  # most of a layer is empty, so everything here goes over the ink only
    if not len(ink) or not mask.any():
        return out, entire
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
    long = max(x.stop - x.start for x in part_of(mask))
    around = on(wider(mask, max(8, int(0.5 * size), long // 3)))
    here = amount(near) / np.maximum(amount(around), 1e-6)
    leave = (inside < whole) & ~take & (reach < graze * size) & (here < local)
    take[0] = leave[0] = False
    entire.ravel()[ink[take[stroke]]] = True
    at = part_of(mask, 5)
    for i in np.nonzero(leave & (amount(on(wider(mask, 4))) > 0))[0]:
        # a line that runs along at least `own` of the edge is the object's own, whatever it is joined to
        leave[i] = along(mask[at], number[at] == i) < own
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
    return out, entire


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

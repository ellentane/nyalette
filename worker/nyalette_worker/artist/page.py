# SPDX-License-Identifier: GPL-3.0-or-later
"""The drawing as she has it before her: always about as many pixels, whatever size it really has.

How wide a brush is, how far a hand misses and what can still be seen all depend on that size, and one set of
numbers has to do for a small sketch and for a poster. Here her strokes get their real size. What comes back
from Krita is kept in full, so that a stroke can be taken back to the pixel.
"""

import math
from typing import NamedTuple

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from ..drawing import ERASE, Rect
from ..hand import bytes_of

SIDE = 1800  # the longer side of a page that is half as wide again as it is high
ALIKE = 0.8, 1.25  # a drawing that differs from that by less stays as it is
STEPS = 70  # so many strokes can be taken back


class Patch(NamedTuple):
    """what a part of a layer was before something has changed it, and what it is now"""

    old: np.ndarray
    new: np.ndarray


class Step(NamedTuple):
    """something that can be taken back"""

    layer: object
    rect: Rect  # on her page
    real: Rect  # in the drawing
    old: np.ndarray  # what was there, in full


def fewer(rgb, step):
    """an opaque picture that many times smaller"""
    if step == 1:
        return rgb
    h, w = rgb.shape[:2]
    if h % step or w % step:
        rgb = np.pad(rgb, ((0, -h % step), (0, -w % step), (0, 0)), mode="edge")
    sums = rgb.reshape(rgb.shape[0] // step, step, -1, step, 3).sum((1, 3), dtype=np.uint32)
    return (sums / (step * step) + 0.5).astype(np.uint8)


def fitting(w, h):
    """how wide and high her page is for a drawing of this size"""
    k = math.sqrt(1.5 * w * h) / SIDE
    return (w, h) if ALIKE[0] < k < ALIKE[1] else (max(8, round(w / k)), max(8, round(h / k)))


class Page:
    def __init__(self, drawing, below=None):
        """below: what can be seen where she has painted nothing, red green blue, in any size"""
        self.d = drawing
        self.w, self.h = fitting(drawing.w, drawing.h)
        self.k = math.sqrt(drawing.w * drawing.h / (self.w * self.h))
        self.across = np.array([drawing.w / self.w, drawing.h / self.h])
        self.all = Rect(0, 0, self.w, self.h)
        self.side = math.sqrt(1.5 * self.w * self.h)
        below = np.full((1, 1, 3), 255, np.uint8) if below is None else below
        self.below = np.asarray(Image.fromarray(below).resize((self.w, self.h), Image.Resampling.BOX))
        self.layers, self.pages, self.full = [], {}, {}  # pages: in her size, full: in the drawing's
        self.depth = {}  # which layer lies over which
        self.sight = self.below.copy()  # the picture as it was when somebody last looked,
        self.stale = []  # and where it has changed since
        self.steps = []

    # ---- layers
    def add(self, name, above):
        """a new layer on top of hers. above: what that is, or what the first one goes on"""
        above = max(self.layers, key=lambda x: self.depth[x.id], default=above)
        new = self.d.add(name, "above", above)
        self.have(new)
        return new

    def have(self, layer, below=None):
        """an empty layer that is there already becomes one of hers"""
        self.layers.append(layer)
        self.pages[layer.id] = np.zeros((self.h, self.w, 4), np.uint8)
        full = self.k != 1
        self.full[layer.id] = np.zeros((self.d.h, self.d.w, 4), np.uint8) if full else self.pages[layer.id]
        top = max(self.depth.values(), default=0) + 1
        self.depth[layer.id] = top if below is None else self.depth[below.id] - 0.5

    def in_order(self):
        """her layers, the lowest one first"""
        return sorted(self.layers, key=lambda x: self.depth[x.id])

    def number(self, layer):
        return [x.id for x in self.layers].index(layer.id)

    def flat(self, rect, step=1):
        """the picture as it is now"""
        if sum(r.w * r.h for r in self.stale) > self.w * self.h:
            self.stale = [self.all]
        for r in self.stale:
            self.sight[r.cut] = self.together(r)
        self.stale = []
        part = self.sight[rect.cut]
        return part.copy() if step == 1 else fewer(part, step)

    def together(self, rect):
        """a part of it, put together from her own layers. Krita would need a while for that"""
        over, out = [], self.below[rect.cut]
        for layer in reversed(self.in_order()):
            page = self.pages[layer.id][rect.cut]
            alpha = page[..., 3]
            if alpha.min(initial=255) == 255:  # nothing below it can be seen
                out = page[..., :3]
                break
            if alpha.any():
                over.append((page[..., :3], alpha))
        if over:
            out = out.astype(np.float32)
            for colour, alpha in reversed(over):
                out += (colour - out) * (alpha * np.float32(1 / 255))[..., None]
            out = (out + np.float32(0.5)).astype(np.uint8)
        return out

    # ---- changes
    def stroke(self, layer, rect, brush, line, size, colour, opacity):
        """one line with a brush. rect: all that it can reach. line: x, y and pressure of its points"""
        line = line.astype(float)
        line[:, :2] *= self.across
        rgb = ERASE if colour is None else colour[0] << 16 | colour[1] << 8 | colour[2]
        real, wide = self.real(rect), max(1.0, float(size) * self.k)
        return self.changed(
            layer, rect, real, self.d.draw(layer, brush, [wide], opacity, [rgb], [line], then=real)
        )

    def fill(self, layer, colour):
        """all of a layer in one colour. None: with nothing on it"""
        new, old = np.zeros((self.d.h, self.d.w, 4), np.uint8), self.pages[layer.id].copy()
        new[:] = (0, 0, 0, 0) if colour is None else (*colour, 255)
        self.d.put(layer, self.d.all, new)
        self.pages[layer.id][:] = self.full[layer.id][:] = new[0, 0]
        self.steps, self.stale = [], [self.all]
        return Patch(old, self.pages[layer.id])

    def take_back(self):
        """the last stroke: its layer, where it was, and what has changed there. None if there is none"""
        if not self.steps:
            return None
        layer, rect, real, old = self.steps.pop()
        self.d.put(layer, real, old)
        return layer, rect, self.changed(layer, rect, real, old, keep=False)

    def move(self, layer, rect, inside, m, s):
        """something on a layer goes elsewhere, turned and larger or smaller. rect: all that this changes.
        inside(points) says for places on her page whether they belong to it. m, s: a matrix and a shift"""
        real = self.real(rect)
        page = self.full[layer.id][real.cut].astype(np.float32)
        y, x = np.mgrid[real.y0 : real.y1, real.x0 : real.x1].astype(np.float32)
        here = np.stack([x + 0.5, y + 0.5], -1) / self.across.astype(np.float32)
        page[..., :3] *= page[..., 3:] / 255
        its = inside(here)[..., None]
        part, rest = np.where(its, page, 0), np.where(its, 0, page)
        from_ = (here - s) @ np.linalg.inv(m).T * self.across - (real.x0, real.y0) - 0.5
        moved = sampled(part, np.moveaxis(from_, -1, 0)[::-1], mode="constant")
        out = moved + rest * (1 - moved[..., 3:] / 255)
        out[..., :3] *= 255 / np.maximum(out[..., 3:], 1)
        new = bytes_of(out)
        self.d.put(layer, real, new)
        changed, self.steps = self.changed(layer, rect, real, new, keep=False), []
        return changed

    def real(self, rect):
        """the same part in the drawing"""
        if self.k == 1:
            return rect
        kx, ky = self.across
        x0, y0, x1, y1 = rect
        return Rect(int(x0 * kx), int(y0 * ky), math.ceil(x1 * kx), math.ceil(y1 * ky)).both(self.d.all)

    def changed(self, layer, rect, real, new, keep=True):
        """notes what is there now. keep: it can be taken back"""
        full, page = self.full[layer.id], self.pages[layer.id]
        before = full[real.cut].copy()
        full[real.cut] = new
        self.stale.append(rect)
        if keep:
            self.steps = [*self.steps[1 - STEPS :], Step(layer, rect, real, before)]
        if self.k == 1:
            return Patch(before, new)
        old = page[rect.cut].copy()
        kx, ky = self.across
        box = np.array([rect.x0 * kx, rect.y0 * ky, rect.x1 * kx, rect.y1 * ky])
        box = (box - (real.x0, real.y0) * 2).clip(0, (real.w, real.h) * 2)
        small = Image.fromarray(new).convert("RGBa")  # see-through pixels count for less
        small = small.resize((rect.w, rect.h), Image.Resampling.BOX, box=tuple(map(float, box)))
        page[rect.cut] = np.asarray(small.convert("RGBA"))
        return Patch(old, page[rect.cut].copy())


def sampled(maps, places, mode="nearest"):
    """what stands in some maps between their pixels. maps: height, width, how many. places: row and column"""
    each = [ndi.map_coordinates(maps[..., i], places, order=1, mode=mode) for i in range(maps.shape[-1])]
    return np.stack(each, -1)

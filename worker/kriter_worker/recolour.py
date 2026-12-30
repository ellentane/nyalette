# SPDX-License-Identifier: GPL-3.0-or-later
"""Another colour for a thing."""

import math

import numpy as np
from scipy import ndimage as ndi

from .find import EIGHT, wider
from .pixels import CLEAR

# where most of a thing is pale, a little more colour is at most so many times more in the new one
MOST = 3
ROUNDS = 10
DRAWN = 8  # so many times more does a drawn line differ from what is beside it than from itself


def shades(rgba):
    """of each pixel: how light it is, how vivid its colour, and how much of that colour a person sees: nearly
    black ink can be a vivid blue for a computer. All from 0 to 1"""
    c = rgba[..., :3].astype(np.float32) / 255
    light, least = c.max(-1), c.min(-1)
    vivid = (light - least) / np.maximum(light, 1e-4)
    return light, vivid, (light - least) / np.maximum(light, 0.5) * np.minimum(light / 0.4, 1)


class NewColour:
    """Gives an object another colour, with its light and shadow. What changes is what most of it is: its
    colours, its white and grey, or its black. So a red car keeps its black lines and grey wheels, and a white
    cat its pink nose. But a blue cloth that fades into grey changes as a whole."""

    def __init__(self, parts, rgb):
        """parts: what it has on each layer, as pairs of 8-bit pixels and how much of each belongs to it. They
        are measured together, or else a layer with nothing but lines would become as light as the rest"""
        its = [rgba[(weight > 0.5) & (rgba[..., 3] > 25)] for rgba, weight in parts]
        light, vivid, seen = shades(np.concatenate(its))
        if not len(light):
            raise ValueError("there is too little of it to give it a colour")
        some = seen > 0.04
        if some.mean() < 0.25:
            some &= light > 0.5  # the soft edges of ink don't make it something coloured
        # in something pale, like a face, less is a colour already than in something bright
        self.full = min(0.17, 0.8 * np.median(seen[some])) if some.any() else 0.17

        # from here on it is white or grey, and black is 0.15 darker. A dark grey may lie in between, and if
        # much of the object does, it has to be one of both as a whole
        self.white = 0.425
        plain = light[seen < 0.7 * self.full]
        between = plain[(plain > self.white - 0.15) & (plain < self.white)]
        if len(between) > len(plain) / 4:
            self.white = np.percentile(between, 10)

        shares = self.kinds(light, seen)
        coloured, bright, dark = (x.sum() for x in shares)
        # lines can take up much of something small, and still they aren't what it is
        self.kind = 2 if dark > 3 * (coloured + bright) else int(bright > coloured)
        most = shares[self.kind] > 0.5
        self.as_light, self.as_vivid = max(np.median(light[most]), 1 / 255), np.median(vivid[most])
        new = rgb / 255
        self.top, low = new.max(), new.min()
        self.pure = (new - low) / (self.top - low) if self.top > low else np.ones(3, np.float32)
        self.strong = (self.top - low) / self.top if self.top else 0.0
        self.more = min(self.strong / self.as_vivid, MOST) if self.as_vivid else MOST

    def kinds(self, light, seen):
        """how much each pixel is a colour, white or grey, or black"""
        coloured = ((seen / self.full - 0.4) / 0.6).clip(0, 1)
        bright = ((light - self.white + 0.15) / 0.15).clip(0, 1)
        return coloured, (1 - coloured) * bright, (1 - coloured) * (1 - bright)

    def other_parts(self, rgba, weight):
        """Where are parts of another kind on it? For each kind a mask. A part has an edge that can be seen.
        What has none on most of its border is the same thing in another light"""
        light, _, seen = shades(rgba)
        kind = np.argmax(self.kinds(light, seen), 0)
        thing = (weight > 0.5) & (rgba[..., 3] > CLEAR)
        same = thing & (kind == self.kind)
        # a line around a thing isn't its shadow, even if both are black, and it has edges of its own
        line = lines(np.where(rgba[..., 3] > CLEAR, 255 * light, 255))
        others = [ndi.label(thing & (kind == i) & ~line, EIGHT) for i in range(3) if i != self.kind]
        for _ in range(ROUNDS):
            joins = np.zeros_like(same)
            for number, many in others:
                border, apart = contrast(rgba, (number > 0) & ~same, same & ~line)
                all, soft = (np.bincount(number[border], x, many + 1) for x in (None, apart < CLEAR))
                joins |= (soft > all / 2)[number] & ~same
            if not joins.any():
                break
            same |= joins
        return np.stack([wider(thing & (kind == i) & ~same, 1) for i in range(3)], -1)

    def on(self, rgba, weight, own=None, others=None):
        """a part of it in the new colour. own: how it looks without what is behind it, others: where it has
        parts of another kind, or else everything of another kind is one"""
        own = rgba if own is None else own
        light, vivid, seen = shades(own)
        kinds = np.stack(self.kinds(light, seen), -1)
        share = kinds[..., self.kind] if others is None else 1 - (kinds * others).sum(-1)
        share = (weight * share)[..., None]
        if self.kind == 2:  # nobody sees which colour black has
            vivid = np.full_like(vivid, self.strong)
        else:
            vivid = self.strong + (vivid - self.as_vivid) * self.more
        light = light * self.top / self.as_light
        vivid = vivid.clip(0, 1) / np.maximum(light, 1)  # what would be lighter than light gets whiter
        colour = 255 * light.clip(0, 1)[..., None] * (1 - vivid[..., None] * (1 - self.pure))
        mixed = rgba[..., :3] + (colour - own[..., :3]) * share
        return np.dstack([mixed.round().clip(0, 255).astype(np.uint8), rgba[..., 3]])


def lines(light):
    """Where has somebody drawn a line? It is long, thin and darker than what is on both sides of it, and has
    one colour, unlike a crack or a fold in a painting"""
    size = 2 * math.ceil(max(light.shape) / 40) + 1
    without = light
    for fill in (ndi.maximum_filter1d, ndi.minimum_filter1d):
        for axis in (0, 1):
            without = fill(without, size, axis)
    thin = without - light > CLEAR
    number, many = ndi.label(thin, EIGHT)
    # the edges of a line are mixed with what is beside it
    piece, its = number[thin], ndi.minimum_filter(light, 3)[thin]
    all = np.maximum(np.bincount(piece, minlength=many + 1), 1)
    usual = np.bincount(piece, its, many + 1) / all
    uneven = np.bincount(piece, np.abs(its - usual[piece]), many + 1) / all
    apart = np.bincount(piece, without[thin] - its, many + 1) / all
    long = np.bincount(piece, ~ndi.binary_erosion(thin)[thin], many + 1) / 2
    return ((apart > DRAWN * uneven) & (long**2 > 8 * all))[number]


def contrast(rgba, one, other):
    """where some pixels touch others, and how different the colours of both are near each of these places"""
    at = np.nonzero(one & wider(other, 1))
    cell = max(2, math.ceil(max(one.shape) / 256))  # so an edge may be soft
    places = at[0] // cell, at[1] // cell
    cells = np.zeros([-(-v // cell) for v in one.shape], bool)
    cells[places] = True
    near = wider(cells, 1).repeat(cell, 0).repeat(cell, 1)[: one.shape[0], : one.shape[1]]
    colours = []
    for mask in (one, other):
        y, x = np.nonzero(near & mask)
        which = y // cell * cells.shape[1] + x // cell
        sums = [np.bincount(which, v, cells.size).reshape(cells.shape) for v in (*rgba[y, x, :3].T, None)]
        total = ndi.uniform_filter(np.stack(sums, -1), (3, 3, 1), mode="constant")[places]
        colours.append(total[:, :3] / total[:, 3:])
    return at, np.linalg.norm(colours[0] - colours[1], axis=1)

# SPDX-License-Identifier: GPL-3.0-or-later
"""Another colour for a thing."""

import numpy as np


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
    cat its pink nose."""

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

    def kinds(self, light, seen):
        """how much each pixel is a colour, white or grey, or black"""
        coloured = ((seen / self.full - 0.4) / 0.6).clip(0, 1)
        bright = ((light - self.white + 0.15) / 0.15).clip(0, 1)
        return coloured, (1 - coloured) * bright, (1 - coloured) * (1 - bright)

    def on(self, rgba, weight, own=None):
        """a part of it in the new colour. own: how it looks without what is behind it"""
        own = rgba if own is None else own
        light, vivid, seen = shades(own)
        share = (weight * self.kinds(light, seen)[self.kind])[..., None]
        vivid = np.full_like(vivid, self.strong) if self.kind else vivid * self.strong / self.as_vivid
        light = light * self.top / self.as_light
        vivid = vivid.clip(0, 1) / np.maximum(light, 1)  # what would be lighter than light gets whiter
        colour = 255 * light.clip(0, 1)[..., None] * (1 - vivid[..., None] * (1 - self.pure))
        mixed = rgba[..., :3] + (colour - own[..., :3]) * share
        return np.dstack([mixed.round().clip(0, 255).astype(np.uint8), rgba[..., 3]])

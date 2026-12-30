# SPDX-License-Identifier: GPL-3.0-or-later
"""Arithmetic with pixels.

Krita keeps 8 bits for red, green, blue and alpha, and a half transparent red is still a full red. For mixing,
each colour is multiplied with its alpha first ("light"), in floating point.
"""

import math
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import ndimage as ndi

from .drawing import Rect

CLEAR = 25
LEAST = 0.002  # less light than this changes nothing
SMALL, CORNER = 50, 80  # degrees. An outline that turns by more at a point always has a corner there


def light(rgba, weight=1.0):
    """height x width x 4: the colours times alpha (0 to 255), and alpha (0 to 1). weight: how much of each
    pixel to take"""
    alpha = rgba[..., 3].astype(np.float32) / 255 * weight
    return np.dstack([rgba[..., :3] * alpha[..., None], alpha])


def on_white(rgba, paper=255):
    """what is seen of it on white paper, or on paper of another colour"""
    alpha = rgba[..., 3:].astype(np.float32) / 255
    return (rgba[..., :3] * alpha + np.float32(paper) * (1 - alpha)).round().astype(np.uint8)


def edges(pixels):
    """how much the colour changes at every pixel, 0 to 255. It is CLEAR where a person sees an edge"""
    p = pixels.astype(np.float32)
    return np.maximum(*(np.abs(ndi.sobel(p, axis)).max(-1) / 4 for axis in (0, 1)))


def filled(points, w, h, step=1):
    """how much of every pixel lies inside of an outline, 0 to 1. Every pixel stands for step x step others"""
    out = np.zeros((h, w + 2), np.float32)
    lines = (np.arange(4 * h) + 0.5) / 4  # four in every row
    points = np.asarray(points, float) / step
    for (x0, y0), (x1, y1) in zip(points, np.roll(points, -1, 0), strict=True):
        met = np.flatnonzero((lines >= min(y0, y1)) & (lines < max(y0, y1)))
        x = (x0 + (lines[met] - y0) * (x1 - x0) / ((y1 - y0) or 1)).clip(0, w)
        left, way = x.astype(int), 0.25 if y1 > y0 else -0.25
        # from here on to the right it is inside, or outside again
        np.add.at(out, (met // 4, left), way * (left + 1 - x))
        np.add.at(out, (met // 4, left + 1), way * (x - left))
    return np.abs(out.cumsum(1)[:, :w]).clip(0, 1)


def rounded(points):
    """The model gives an outline as a few points, also that of a petal. Where it turns a little, several
    times in a row, it means a curve, and this makes one of it. Corners and straight sides stay"""
    points = np.asarray(points, float)
    points = points[(points != np.roll(points, 1, 0)).any(1)]
    if len(points) < 4:
        return points
    back, on = np.roll(points, 1, 0) - points, np.roll(points, -1, 0) - points
    far = np.hypot(*back.T)[:, None], np.hypot(*on.T)[:, None]
    turn = np.degrees(np.arccos((-(back * on).sum(1) / (far[0] * far[1])[:, 0]).clip(-1, 1)))
    small = turn <= SMALL
    before, after = np.roll(small, 1), np.roll(small, -1)
    curved = small & (before | after) | (turn <= CORNER) & before & after  # the second is a tighter bend
    reach = np.minimum(*far) / 2
    start, end = points + back / far[0] * reach, points + on / far[1] * reach
    t = np.linspace(0, 1, 17)[:, None, None]
    bends = (1 - t) ** 2 * start + 2 * t * (1 - t) * points + t**2 * end
    return np.vstack([bends[:, i] if curved[i] else points[i : i + 1] for i in range(len(points))])


def rays(x, y, w, h):
    """directions for guide lines through a vanishing point: all around it, or across the picture if it lies
    outside of that"""
    if 0 <= x <= w and 0 <= y <= h:
        return np.arange(12) * math.pi / 12
    corners = np.unwrap(np.arctan2([-y, -y, h - y, h - y], [-x, w - x, w - x, -x]))
    return np.linspace(corners.min(), corners.max(), 13)


def straight(lines, width, rect):
    """how much of every pixel is covered by endless straight lines, 0 to 1. lines: x, y and the direction"""
    out = np.zeros((rect.h, rect.w), np.float32)
    reach = math.ceil(width) + 1
    for x, y, angle in lines:
        grid, (x, y), across, along = out, (x - rect.x0, y - rect.y0), math.cos(angle), math.sin(angle)
        if abs(across) > abs(along):  # a flat one: column by column instead of row by row
            grid, (x, y), across, along = out.T, (y, x), along, across
        rows = np.arange(len(grid))[:, None]
        middle = x + (rows + 0.5 - y) * across / along
        near = np.floor(middle).astype(int) + np.arange(-reach, reach + 1)
        there = (width / 2 + 0.5 - np.abs((near + 0.5 - middle) * along)).clip(0, 1)
        seen = (near >= 0) & (near < grid.shape[1]) & (there > 0)
        at = np.broadcast_to(rows, near.shape)[seen], near[seen]
        grid[at] = np.maximum(grid[at], there[seen])
    return out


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


# What Krita makes of two colours that lie on each other: a is below, b above, both from 0 to 1. These are the
# modes in which light and shadow are usually painted
BLENDS = {
    "multiply": lambda a, b: a * b,
    "screen": lambda a, b: a + b - a * b,
    "add": lambda a, b: a + b,
    "linear_dodge": lambda a, b: a + b,
    "darken": np.minimum,
    "lighten": np.maximum,
    "overlay": lambda a, b: np.where(a > 0.5, 1 - 2 * (1 - a) * (1 - b), 2 * a * b),
    "soft_light": lambda a, b: a + (2 * b - 1) * np.where(b > 0.5, np.sqrt(a) - a, a - a * a),
}


def kept_inside(new, old):
    """`new` is `old` with something painted over it. This is how it would look if that had only reached what
    was painted already, like with Krita's alpha lock"""
    was, now = (x[..., 3:].astype(np.float32) / 255 for x in (old, new))
    painted = np.divide(now - was, 1 - was, out=np.zeros_like(was), where=was < 1).clip(0, 1)
    colour = new[..., :3] * now + old[..., :3] * (1 - painted) * (1 - was)
    out = np.dstack([colour.round().clip(0, 255), old[..., 3]]).astype(np.uint8)
    return np.where(was > 0, out, old)


def lay(piece, below, blend="normal"):
    """a piece of light over 8-bit pixels. Where the piece has nothing, the pixels stay exactly as they are.
    Where there is nothing below, it becomes what it would be on white paper: a shadow, or no light at all"""
    top, under = piece[..., 3], below[..., 3].astype(np.float32) / 255
    above = piece[..., :3]
    if blend in BLENDS:
        b = above / np.maximum(255 * top, 1e-3)[..., None]
        if blend not in ("multiply", "darken"):
            above, top = above * under[..., None], top * under
        mixed = BLENDS[blend](below[..., :3].astype(np.float32) / 255, b.clip(0, 1)).clip(0, 1)
        above = above * (1 - under)[..., None] + 255 * mixed * (top * under)[..., None]
    rest = under * (1 - top)
    alpha = top + rest
    colour = (above + below[..., :3] * rest[..., None]) / np.maximum(alpha, 1e-6)[..., None]
    out = np.dstack([colour, alpha * 255]).round().clip(0, 255).astype(np.uint8)
    nothing = top <= LEAST
    out[nothing] = below[nothing]
    return out


class Placing:
    """Where a piece goes: the point `about` ends up at `to`, and everything else is scaled, turned (degrees
    clockwise) and mirrored around it. Its new place, `rect`, is at most as large as room. A piece can be as
    large as the picture, so what it looks like there is worked out part by part. Without scaling and turning
    every pixel stays exactly what it was, and then there may be no room given, which means no limit."""

    def __init__(self, rect, about, to, room=None, scale=1.0, rotate=0.0, mirror=False):
        if not 0.01 <= scale <= 100:
            raise ValueError(f"scale has to be between 0.01 and 100, not {scale}")
        self.old, self.scale, self.mirror = rect, scale, mirror
        self.exact = scale == 1 and not rotate
        if self.exact:
            self.by, self.sum = [round(v) for v in np.subtract(to, about)], round(2 * about[0])
            new = Rect(self.sum - rect.x1, rect.y0, self.sum - rect.x0, rect.y1) if mirror else rect
            new = new.moved(*self.by)
            self.rect = new.both(room) if room else new
            return
        a = math.radians(rotate)
        flip = -1 if mirror else 1
        there = np.array([[math.cos(a) * flip, -math.sin(a)], [math.sin(a) * flip, math.cos(a)]]) * scale
        self.about, self.to, self.back = about, to, np.linalg.inv(there)
        new = (corners(rect) - about) @ there.T + to
        self.rect = Rect(*np.floor(new.min(0) - 1).astype(int), *np.ceil(new.max(0) + 1).astype(int)).both(
            room
        )

    def parts(self):
        """for turning, squares: a strip across the picture would need nearly everything when it is turned"""
        if self.exact:
            return self.rect.parts()
        side = max(64, round(1024 * min(1, self.scale)))
        return [
            Rect(x, y, x + side, y + side).both(self.rect)
            for y in range(self.rect.y0, self.rect.y1, side)
            for x in range(self.rect.x0, self.rect.x1, side)
        ]

    def light(self, part, piece):
        """what lies on a part of the new place. piece: a function that gives the light of an old part"""
        if self.exact:
            old = part.moved(-self.by[0], -self.by[1])
            if self.mirror:
                return piece(Rect(self.sum - old.x1, old.y0, self.sum - old.x0, old.y1))[:, ::-1]
            return piece(old)
        # otherwise thin lines would break into dots
        blur = 0.5 * math.sqrt(1 / self.scale**2 - 1) if self.scale < 1 else 0
        wide = math.ceil(4 * blur) + 12  # what lies farther away makes no difference
        need = (corners(part.grown(1)) - self.to) @ self.back.T + self.about
        need = Rect(*np.floor(need.min(0) - wide).astype(int), *np.ceil(need.max(0) + wide).astype(int))
        need = need.both(self.old)
        out = np.zeros((part.h, part.w, 4), np.float32)
        old = None if need.empty else piece(need)
        if old is None or not old.any():
            return out
        old = np.pad(old, ((wide, wide), (wide, wide), (0, 0)))
        if blur:
            old = ndi.gaussian_filter(old, (blur, blur, 0))
        first = self.back @ (np.array([part.x0, part.y0]) + 0.5 - self.to) + self.about - 0.5
        first -= [need.x0 - wide, need.y0 - wide]

        def turned(c):
            ndi.affine_transform(old[..., c], self.back[::-1, ::-1], first[::-1], output=out[..., c], order=3)

        with ThreadPoolExecutor(4) as at_once:
            list(at_once.map(turned, range(4)))
        alpha = out[..., 3] = out[..., 3].clip(0, 1)
        out[..., :3] = out[..., :3].clip(0, 255 * alpha[..., None])
        return out


def corners(rect):
    return np.array([(x, y) for x in (rect.x0, rect.x1) for y in (rect.y0, rect.y1)])


def colour(text):
    """#rrggbb or #rgb as three numbers from 0 to 255"""
    digits = text.strip().removeprefix("#")
    if len(digits) == 3:
        digits = "".join(2 * x for x in digits)
    if not re.fullmatch("[0-9a-fA-F]{6}", digits):
        raise ValueError(f"colour has to be like #3060d0, not {text!r:.40}")
    return np.array([int(digits[i : i + 2], 16) for i in (0, 2, 4)], np.float32)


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

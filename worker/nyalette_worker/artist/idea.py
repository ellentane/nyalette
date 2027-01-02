# SPDX-License-Identifier: GPL-3.0-or-later
"""Her idea of the picture. She only ever looks at the reference; what she paints is this.

Every part has a place, a size, a tilt and a colour in her idea. They are measured from what is there
already, with the error that people make, so a head that came out too big makes the body sit too low.
What she notices, she corrects."""

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from ..hand import bytes_of
from ..speedpaint import blur
from .colours import rgb_of, seen
from .page import sampled

# how well people judge a distance, a size and an angle by eye
FAR = 0.045
BIG = 0.05
TILT = math.radians(2.2)


JUST = 0.035  # a place or a size that is off by this much of the part can just be seen with fresh eyes


AROUND = 0.24  # how much lighter a colour is mixed for every step that its surroundings are too light


SMALL = 500  # the longer side of the maps that she thinks on
BLURRED = 0.24  # with finest edges weaker than this, as a share of its forms, something is out of focus


def turned(a, k=1.0):
    return k * np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


@dataclass(eq=False)
class Part:
    name: str
    kind: str
    matters: float
    far: float
    mask: np.ndarray  # what can be seen of it and isn't a part of a part, on the small map
    whole: np.ndarray  # with all its parts
    of: "Part | None" = None
    parts: list = field(default_factory=list)
    middle: np.ndarray = None  # in pixels of the drawing
    size: float = 0.0  # the root of its area, the same
    wide: float = 0.0  # the largest circle in it
    shift: np.ndarray = field(default_factory=lambda: np.zeros(2))
    grown: float = 1.0
    tilt: float = 0.0
    error: np.ndarray = field(default_factory=lambda: np.zeros(3))  # its colour is off, and she doesn't know
    wish: np.ndarray = field(default_factory=lambda: np.zeros(3))  # and this is on purpose
    placed: bool = False
    level: int = 0  # how far it is worked out
    visits: int = 0
    touched: bool = False  # the last touches are on it
    closed: int = 0  # how often she has closed holes in it without being told to
    amiss: np.ndarray = None  # how far its colour is off, as she has just noticed
    toned: int = 0  # how often she has put a thin coat over it because of that
    helped: bool = False  # she has a guideline for it
    calm: float = None  # how quiet its colours are, see judge.py
    busy: float = 0.0  # how much there is to see in it that a broad brush can't show
    lies: float = 0.0  # the direction that it is longest in, and whether it is much longer than it is wide
    slender: bool = False
    blurred: bool = False  # nothing in it is sharp: it is out of focus, or far away in the haze
    cut: bool = False  # its edges are drawn again in paint
    more: int = 0  # it is to be worked out further than others like it, or less
    call: float = 1.0  # how much it bothers her at the moment
    left: float = 0.0  # how far off it still was when she left it
    hurts: int = 0  # how often she has repaired it. She gets less fussy
    trying: int = 0  # the level that she is working at, and how often she has come back for it
    tries: int = 0
    again: int = 0  # how often she has tried to make it better at this level
    last: int = -99  # the number of the intention that it was last a part of

    @property
    def off(self):
        """how far its place, size and tilt are off, as a part of its size"""
        return math.sqrt(
            float(self.shift @ self.shift) / self.size**2
            + (0.5 * math.log(self.grown)) ** 2
            + (0.4 * self.tilt) ** 2
        )

    def all(self):
        return [self] + [q for p in self.parts for q in p.all()]


class Idea:
    def __init__(self, study, chance):
        """study: see study.py"""
        self.w, self.h = study.size
        self.side = math.sqrt(1.5 * self.w * self.h)
        self.chance, self.picture = chance, {1: np.asarray(study.guide)}
        self.lying = self.mapped = self.meant = None  # see lie(), on_map() and on_map_colours()
        # on some days she has a good eye for where things go
        self.shaky = float(np.exp(chance.normal(-0.15, 0.4)))
        self.k = self.side / SMALL
        self.shape = round(self.h / self.k), round(self.w / self.k)
        number = Image.fromarray(study.number.astype(np.int32))
        number = np.asarray(number.resize(self.shape[::-1], Image.Resampling.NEAREST))
        self.parts = []
        for i, p in enumerate(study.parts):
            its = number == i
            self.parts.append(Part(p["name"], p["kind"], float(p["matters"]), float(p["far"]), its, its))
        for p, up in zip(self.parts, study.within, strict=True):
            if up:
                p.of = self.parts[up[0]]
                p.of.parts.append(p)
        y, x = np.mgrid[: self.shape[0], : self.shape[1]].astype(np.float32)
        self.at = np.stack([x + 0.5, y + 0.5], -1) * self.k  # where each place of the map is
        for p in self.parts:
            p.whole = np.logical_or.reduce([q.mask for q in p.all()])
        self.parts, self.version = [p for p in self.parts if p.whole.sum() >= 6], 0
        for p in self.parts:
            p.parts = [q for q in p.parts if q in self.parts]
            p.middle, p.size = self.at[p.whole].mean(0), math.sqrt(p.whole.sum()) * self.k
            p.wide = 2 * float(ndi.distance_transform_edt(np.pad(p.whole, 1)).max()) * self.k
            if p.kind in ("plant", "object", "building", "limb"):
                _, far, axes = np.linalg.svd(self.at[p.whole][::3] - p.middle, full_matrices=False)
                p.lies, p.slender = math.atan2(axes[0][1], axes[0][0]), bool(far[0] > 2.5 * far[1])
        self.weight = []
        for p in self.parts:
            s = float(np.clip(0.1 * p.size / self.k, 1.5, 12))
            self.weight.append(ndi.gaussian_filter(p.mask.astype(np.float32), s) + 1e-6 * p.mask)
        self.weight = np.stack(self.weight)
        self.weight /= np.maximum(self.weight.sum(0), 1e-6)
        small = np.asarray(study.guide.resize(self.shape[::-1], Image.Resampling.BOX))
        self.true = seen(small)  # what the reference shows, for a glance
        small = np.linalg.norm(blur(self.true, 0.0033 * SMALL) - blur(self.true, 0.011 * SMALL), axis=2)
        sharp, forms = self.sharp(seen(self.picture[1]))
        for p in self.parts:
            inner = ndi.binary_erosion(p.mask, iterations=2)
            on = inner if inner.sum() > 12 else p.mask
            p.busy = float(np.sqrt((small[on] ** 2).mean())) if on.any() else 0.0
            behind = p.matters < 0.62 and p.kind in ("ground", "texture", "light", "plant", "object")
            if behind and p.size > 0.06 * self.side and inner.sum() > 60:
                p.blurred = bool(sharp[inner].mean() < BLURRED**2 * forms[inner].mean())
        self.bend()

    def sharp(self, lab):
        """how strong the finest edges are and how strong the forms, both squared, on the small map"""
        u, out = self.side / 1800, []
        for fine, broad in ((1, 2.5), (6, 20)):
            band = ((blur(lab, fine * u) - blur(lab, broad * u)) ** 2).sum(2)
            small = Image.fromarray(band.astype(np.float32)).resize(self.shape[::-1], Image.Resampling.BOX)
            out.append(np.asarray(small))
        return out

    # ---- where things are
    def place(self, part):
        """she decides where a part goes, measured from the nearest thing that is there"""
        if part.placed:
            return
        if part.of is not None:
            self.place(part.of)  # first the whole, then what is on it
        part.placed = True
        if part.of is None and part.kind in ("ground", "light", "texture"):
            part.shift = self.chance.normal(0, 0.008 * self.side, 2)
        else:
            there = [p for p in self.parts if p.placed and p is not part and p.kind != "ground"]
            far = min(
                (float(np.linalg.norm(p.middle - part.middle)) for p in there), default=0.35 / 1.5 * self.side
            )
            k = self.shaky * (0.6 if part.helped else 1.35)  # that is what guidelines are for
            part.shift = self.chance.normal(0, FAR * k, 2) * min(far, self.side / 3)
            part.grown = float(np.exp(self.chance.normal(0, BIG * k)))
            part.tilt = float(self.chance.normal(0, TILT * k))
            if part.of is not None and part.size < 0.35 * part.of.size:
                part.shift = part.shift * 0.7
        self.bend()

    def learn(self, part, left):
        """she has seen how it is off. left: how much of that stays"""
        part.shift, part.grown, part.tilt = part.shift * left, part.grown**left, part.tilt * left
        self.bend()

    def moves(self, part):
        """from the reference to her idea of it: a matrix and a shift"""
        m, s = np.eye(2), np.zeros(2)
        while part is not None:
            a = turned(part.tilt, part.grown)
            m, s = a @ m, a @ s + part.middle - a @ part.middle + part.shift
            part = part.of
        return m, s

    def put(self, part, points):
        """points of the reference, where she would draw them"""
        m, s = self.moves(part)
        return np.asarray(points, float) @ m.T + s

    def bend(self):
        """where each place of her idea comes from in the reference"""
        field = np.zeros((*self.shape, 2), np.float32)
        for p, w in zip(self.parts, self.weight, strict=True):
            m, s = self.moves(p)
            field += w[..., None] * (self.at @ (m - np.eye(2)).T + s).astype(np.float32)
        from_ = self.at.copy()
        for _ in range(4):
            g = np.moveaxis(from_ / self.k - 0.5, -1, 0)[::-1]
            from_ = self.at - sampled(field, g)
        self.from_ = from_
        self.version += 1

    def source(self, rect, step):
        """the same for the pixels of a place, `step` times smaller than the drawing. rect: in pixels of
        the drawing"""
        x = (np.arange(rect.x0, rect.x1, step) + step / 2) / self.k - 0.5
        y = (np.arange(rect.y0, rect.y1, step) + step / 2) / self.k - 0.5
        g = np.stack(np.meshgrid(y, x, indexing="ij"))
        return sampled(self.from_, g)

    def smaller(self, step):
        if step not in self.picture:
            size = -(-self.w // step), -(-self.h // step)
            self.picture[step] = np.asarray(
                Image.fromarray(self.picture[1]).resize(size, Image.Resampling.BOX)
            )
        return self.picture[step]

    def mine(self, part, source, whole=True):
        """how much of each of these places belongs to a part, 0 to 1"""
        g = np.moveaxis(source / self.k - 0.5, -1, 0)[::-1]
        return ndi.map_coordinates(
            (part.whole if whole else part.mask).astype(np.float32), g, order=1, mode="nearest"
        )

    # ---- colours
    def tint(self, source, mistaken=True):
        """how far her colours are from those of the reference at these places, in the units of seen()"""
        t = np.stack([p.wish + (p.error if mistaken else 0) for p in self.parts]).astype(np.float32)
        if not t.any():
            return 0.0
        all_ = np.tensordot(t.T, self.weight, 1)  # 3, h, w
        g = np.moveaxis(source / self.k - 0.5, -1, 0)[::-1]
        return np.stack([ndi.map_coordinates(c, g, order=1, mode="nearest") for c in all_], -1)

    def colours(self, rect, step, mistaken=True):
        """her idea of a place: red green blue, not rounded, and where it comes from"""
        source, small = self.source(rect, step), self.smaller(step)
        g = np.moveaxis(source / step - 0.5, -1, 0)[::-1]
        rgb = sampled(small.astype(np.float32), g)
        t = self.tint(source, mistaken)
        return (rgb if isinstance(t, float) else rgb_of(seen(bytes_of(rgb)) + t)), source

    def lie(self, source):
        """which way the hairs lie at these places: twice the angle as a cosine and a sine, longer where
        it is clearer. From the finest lines only, and each as strong as the next, so that an outline
        doesn't count for more than the fur beside it"""
        if self.lying is None:
            grey = np.asarray(Image.fromarray(self.picture[1]).convert("L"), np.float32)
            fine = ndi.gaussian_filter(grey, 1.0) - ndi.gaussian_filter(grey, 4.0)
            fine = np.clip(fine / (1.5 + 1.5 * np.sqrt(ndi.gaussian_filter(fine * fine, 6))), -1.5, 1.5)
            dx, dy = ndi.sobel(fine, 1), ndi.sobel(fine, 0)
            xx, yy, xy = (ndi.gaussian_filter(v, 9)[::4, ::4] for v in (dx * dx, dy * dy, dx * dy))
            self.lying = (yy - xx) / (xx + yy + 1e-3), -2 * xy / (xx + yy + 1e-3)
        g = np.moveaxis(source / 4, -1, 0)[::-1]
        return tuple(ndi.map_coordinates(v, g, order=1, mode="nearest") for v in self.lying)

    def glance(self, part, canvas):
        """she mixes the colour of something: it depends on what is around it on the canvas, and on what
        she remembers. canvas: what is there, on the small map, as people see it"""
        mine = self.on_map(part)
        near = ndi.binary_dilation(mine, iterations=max(3, int(0.25 * part.size / self.k))) & ~mine
        bias = 0.0
        if near.any():
            bias = AROUND * float(canvas[near][:, 0].mean() - self.on_map_colours()[near][:, 0].mean())
        # a night has few colours, and she takes care
        dark = float(np.clip(self.on_map_colours()[mine][:, 0].mean() / 50, 0.35, 1)) if mine.any() else 1.0
        return np.array([np.clip(bias, -10, 10) * dark, 0, 0]) + self.chance.normal(0, (2.2, 2.0, 2.4)) * dark

    def on_map(self, part, whole=True):
        """where a part is in her idea, on the small map"""
        if self.mapped is None or self.mapped[0] != self.version:
            self.mapped = self.version, {}
        found = self.mapped[1]
        if (part.name, whole) not in found:
            found[part.name, whole] = self.mine(part, self.from_, whole) > 0.5
        return found[part.name, whole]

    def on_map_colours(self):
        """what the reference has at each place of her idea, with what she wishes for, on the small map"""
        wish = tuple(tuple(p.wish) for p in self.parts)
        key = self.version, wish
        if self.meant is None or self.meant[0] != key:
            g = np.moveaxis(self.from_ / self.k - 0.5, -1, 0)[::-1]
            t = sampled(self.true, g)
            self.meant = key, t + self.tint(self.from_, mistaken=False)
        return self.meant[1]

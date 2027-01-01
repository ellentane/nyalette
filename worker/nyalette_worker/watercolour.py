# SPDX-License-Identifier: GPL-3.0-or-later
"""Paints a picture the way people paint with watercolours.

The paint is thin and lets the paper through, so everything goes from light to dark, and what is to be white
is left out from the very beginning. On a light pencil sketch comes one pale wash after the other, with a
brush as large as it gets. When they are dry, darker ones go over them, and their edges stay sharp. Then come
small dark strokes, and body colour, which is the same paint with white in it. It covers, so it is for what
no thin paint can set right any more: small lights, and details that are still wrong. A few lines with the
pen come last. All of it is on one layer, and the grain of the rough paper is on another one above it.
"""

import math
from dataclasses import replace
from functools import partial

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from .anime import INK, SIDE, TOUCH, Inker, planes
from .drawing import Rect
from .hand import Way, bytes_of, seen
from .pixels import on_white
from .speedpaint import DETAIL, ERASER, PLAIN, SKETCH, SMALL, part

SHEET, BODY = "Laying out the paper", "Adding body colour"
WASH, GLAZE = "Laying the first washes", "Glazing with darker colours"

PAPER = 253, 251, 246
LEAD = 150, 148, 156  # a soft pencil, hardly pressed: it can still be seen when the painting is done
FIRST, SECOND = 0.42, 0.75  # how far the first washes go from the paper to the colours of the picture
THIN, FULL = 0.72, 0.9  # how much of what is below is hidden by thin paint, and by paint with less water
FEW, FINE = 0.02, 0.005  # how much two colours have to differ to be two washes, see anime.planes
LIGHTER = 1.5  # what is lighter than the canvas by more than this can't be painted any more
DARK = 85  # paper is light if it is lighter than this, as people see it
NARROW = 0.35  # a light that is narrower than this part of the brush is no reason to paint around it

WET = Way("wash", short=0.5, even=4, long=12, like=18, keep=5, turn=0.4, rough=2, thin=(0.2, 0.2), cover=1)
DRY = Way("fringe", short=0.6, even=3, long=9, like=8, keep=3, reach=4, turn=0.3, rough=2, taper=0.3, cover=1)
TIP = replace(SMALL, rough=1, cover=1)

# the brushes for what is small, as parts of the side of a square like the picture: everywhere, and where
# people look. Then those for body colour
ANYWHERE = (0.0125, 3.5), (0.0085, 3.5), (0.0063, 4), (0.0045, 4.5)
CLOSE = 0.0063, 0.0042, 0.0028
COVERS = 0.0085, 0.0055, 0.0035
DABS = 0.007  # a brush smaller than this also sets dots

# rough paper: how wide its hills are, in pixels of a picture as large as a square with the side SIDE, and how
# high. Then how much light they get, from 0 to 1, and how much the valleys lose, where the pigment gathers
HILLS = (0.4, 0.5), (0.9, 1.0), (2.2, 0.35)
LIT, SHADED = 0.06, 0.09
TILE = 1024  # so many pixels are worked out, and then the same ones follow again: nobody sees that
WHITE = replace(ERASER, like=20, keep=4)


def on_dark(drawing, scene):
    """does the thing stand on something that is darker than light paper?"""
    if scene.bare is None or scene.bare.all():
        return False
    now = Image.fromarray(on_white(drawing.small()))
    light = seen(np.asarray(now.resize(scene.bare.shape[::-1], Image.Resampling.BOX)))[..., 0]
    return bool(np.quantile(light[~scene.bare], 0.2) < DARK)


def rough(k):
    """paper with the light from above on the left, as the pixels of a layer: white on the hills, and black in
    the valleys. Each side goes on where the other one ends. k: how much larger than usual it is"""
    hills, chance = np.zeros((TILE, TILE), np.float32), np.random.default_rng(1)
    for wide, much in HILLS:
        some = ndi.gaussian_filter(chance.normal(size=hills.shape).astype(np.float32), wide * k, mode="wrap")
        hills += much * some / some.std()
    light = ndi.sobel(hills, 0, mode="wrap") + ndi.sobel(hills, 1, mode="wrap")
    light = np.tanh(0.33 * hills / hills.std() + 0.44 * light / light.std())
    rgba = np.zeros((*hills.shape, 4), np.uint8)
    rgba[light > 0, :3] = 255
    rgba[..., 3] = (255 * np.where(light > 0, LIT * light, -SHADED * light)).round()
    return rgba


class Watercolours(Inker):
    """guide, scene, layer: as for every Inker"""

    shortest = 45  # a picture that is painted has few outlines, and its short dark strokes are no lines,
    faint = 16  # and neither is the edge of a wash. A pen that follows it looks mechanical,
    shines = False  # and so does a white line from a pen. Small lights get body colour
    apart = False
    dabs = DABS
    grain = True

    def __init__(self, drawing, layer, guide, scene, seed=None):
        self.body = False  # is there white in the paint, so that it covers?
        self.dark = on_dark(drawing, scene)
        super().__init__(drawing, layer, guide, scene, seed)
        self.lead = LEAD
        self.covers = THIN  # how much of what is below a stroke hides
        self.wanted, self.lights = self.coloured, {}  # what it is to look like in the end

    def toned(self):
        return np.float32(PAPER if self.scene.paper is None or self.dark else self.scene.paper)

    def paint(self, finish="detailed"):
        stages = [self.tone, self.sketch, partial(self.wet, WASH, self.coloured)]
        if finish != "rough":
            stages += [partial(self.dry, GLAZE, self.coloured), self.soak]
        if finish == "detailed":
            stages += [self.details, self.cover, self.inking, self.touch_up]
        for stage in stages:
            yield from stage()
        self.layers += self.sheet

    def after(self, picture, wanted=None):
        """goes on with this picture. wanted: what it will look like in the end, if that isn't the same"""
        super().after(picture)
        self.wanted, self.lights = picture if wanted is None else wanted, {}

    def lightest(self, area):
        """how light it will be in the end around every place, as far as a brush reaches from there"""
        key = area.step, self.held
        if key not in self.lights:
            small = Image.fromarray(self.wanted).resize(area.size, Image.Resampling.BOX)
            held = self.ground + self.held * (np.asarray(small, np.float32) - self.ground)
            self.lights[key] = seen(bytes_of(held))[..., 0]
        light = self.lights[key][area.rect.cut]
        narrow, wide = (max(1, round(k * area.width)) for k in (NARROW, 0.8))
        return ndi.maximum_filter(ndi.grey_opening(light, (narrow, narrow)), wide)

    def area(self, mask, size, off, loose, **how):
        """as always, but thin paint only makes things darker, and what is below it shines through. So a wide
        brush never paints anything darker than the lightest thing that it runs over"""
        area = super().area(mask, size, off, loose, **how)
        if area is None or self.body:
            return area
        paper, light = seen(bytes_of(self.ground[None]))[0, 0], area.goal[..., 0]
        much = ((paper - self.lightest(area)) / np.maximum(paper - light, 1)).clip(0, 1)[..., None]
        paint = np.where(area.bare[..., None], area.paint, self.ground + much * (area.paint - self.ground))
        there = Rect(*(v * area.step for v in area.rect)).both(self.d.all)
        there = self.look(there, area.step).astype(np.float32)
        area.goal = seen(bytes_of(paint))
        area.paint = there + (paint - there) / self.covers
        area.compare()
        area.all = area.may * (area.bare | (area.goal[..., 0] < area.now[..., 0] + LIGHTER))
        area.only(True)
        return area

    def thinned(self, way):
        return replace(way, opacity=self.covers)

    def tone(self):
        """a sheet of paper"""
        if self.grain:
            yield from self.roughen(SHEET)
        if self.scene.bare is not None:
            yield from self.primed(SHEET)
            return
        w, h, size = self.d.w, self.d.h, min(900.0, self.side / 3.2)
        for i, y in enumerate(np.linspace(0, h, math.ceil(1.9 * h / size) + 1)):
            line = np.array([[-size / 2, y, 1], [w / 2, y, 1], [w + size / 2, y, 1]])
            yield self.send(SHEET, "marker", [(line[:: 1 - 2 * (i % 2)], size, self.ground)])

    def roughen(self, does):
        """paper isn't smooth. What is painted later comes below this layer, and whoever doesn't like the
        grain hides it"""
        self.sheet = [self.d.add(f"{self.colours.name}, paper", "above", self.colours)]
        w, h = self.d.w, self.d.h
        sheet = np.tile(rough(self.side / SIDE), (1, math.ceil(w / TILE), 1))[:, :w]
        for block in self.d.all.parts(TILE):
            rgba = sheet[: block.h]
            if self.bare is not None:  # only the thing is painted on paper
                there = part(~self.bare, block, (w, h))[..., None] > 0.5
                rgba = rgba * (there | (np.arange(4) < 3))
            self.d.put(self.sheet[0], block, rgba)
            yield does

    def primed(self, does):
        """if the thing stands on something dark, it gets paper that is cut out like it: nobody sees thin
        paint on a dark ground"""
        if not self.dark:
            return
        picture = np.asarray(self.guide)
        super().after(np.full_like(picture, PAPER))
        for size in (0.05, 0.02, 0.008):
            area = super().area(~self.scene.bare, size, 1.5, 1.5, close=size < 0.05)
            yield from self.go(does, WHITE, area, 1, at_once=4)
        super().after(picture)

    def rub_out(self):
        """the pencil, and with it all that is below"""
        yield from super().rub_out()
        yield from self.primed(INK)

    def opaque(self, stage):
        """some small brushes are for paint that covers, and need no colours for thin paint"""
        was, self.covers = self.covers, 1.0
        yield from stage
        self.covers = was

    def tidy(self, does, edges=False):
        yield from self.opaque(super().tidy(does, edges))

    def eyes(self, does, off=2.2):
        yield from self.opaque(super().eyes(does, off))

    def wet(self, does, picture, where=True):
        """the palest colour of everything, from far to near, with very large brushes. where: only there"""
        self.after(planes(picture, FEW), picture)
        self.held, self.covers = FIRST, THIN
        for thing in self.things:
            for size in (0.11, 0.05, 0.022):
                if size < 0.7 * thing.wide:
                    area = self.area(thing.mask & where, size, 2.5, 2.5, close=size < 0.05)
                    yield from self.go(does, self.thinned(WET), area, 1)
        yield from self.tidy(does)

    def dry(self, does, picture, where=True):
        """darker washes over dry ones, twice, and each time with smaller brushes"""
        for held, few, sizes in ((SECOND, FEW, (0.05, 0.026)), (1.0, FINE, (0.03, 0.0165))):
            self.after(planes(picture, few), picture)
            self.held = held
            for thing in self.things:
                for size in sizes:
                    if size < 0.7 * thing.wide:
                        area = self.area(thing.mask & where, size, 2.5, 3, close=True)
                        yield from self.go(does, self.thinned(DRY), area, 1, at_once=2)
        yield from self.tidy(does)

    def soak(self):
        """where the picture is calm, a wet brush goes over the seams between two washes, so that they run
        into one another. Without that, a sky would look hatched"""
        self.after(self.coloured)
        self.held = 1.0
        yield from self.opaque(self.soften(GLAZE, self.scene.number >= 0))

    def details(self):
        """what is small and dark, and most of it where people look. But a small face far away counts too"""
        self.after(self.coloured)
        self.held, self.covers, eyes = 1.0, FULL, self.scene.focus
        for size, loose in ANYWHERE:
            way, everywhere = self.thinned(DRY), np.ones_like(eyes, bool)
            yield from self.quickly(DETAIL, way, everywhere, size, 2.4, loose, dabs=size < self.dabs)
        for place in sorted(self.places(eyes > PLAIN), key=lambda place: np.quantile(eyes[place], 0.8)):
            more = ndi.binary_dilation(place, iterations=math.ceil(0.014 * place.size**0.5))
            for size in CLOSE:
                yield from self.quickly(DETAIL, self.thinned(TIP), more, size, 2.2, 2.8)
        yield from self.short(DETAIL)
        yield from self.eyes(DETAIL)
        yield from self.tidy(DETAIL, edges=True)

    def cover(self):
        """body colour for all that is small and still clearly wrong. The lines are on another layer, or they
        come later"""
        self.after(self.coloured)
        self.body, everywhere = True, np.ones_like(self.scene.focus, bool)
        for size in COVERS:
            some = self.quickly(BODY, SMALL, everywhere, size, 5, 6.5, dabs=size < self.dabs)
            yield from self.opaque(some)
        self.body = False

    def touch_up(self):
        self.body = True
        yield from self.opaque(super().touch_up())
        self.body = False


STAGES = SHEET, SKETCH, WASH, GLAZE, DETAIL, BODY, INK, TOUCH

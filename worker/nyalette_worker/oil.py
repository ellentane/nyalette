# SPDX-License-Identifier: GPL-3.0-or-later
"""Paints a picture the way people paint with oils.

They begin thin and dark and end thick and light: a toned canvas, a sketch with thin brown paint, and planes
that let the canvas through. Over them, from far to near, comes thick paint that stands up from the canvas,
in strokes that follow the forms and that nobody smooths away. Only what people look at first, like a face, is
blended while it is wet, and it gets the smallest brushes. The very last strokes are the thickest ones: lights
that are set down once and then left alone.
"""

import math
from dataclasses import replace

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from .drawing import Rect
from .hand import Way, bytes_of, seen
from .speedpaint import (
    BLOCK,
    CLOSELY,
    DETAIL,
    HELD,
    PLAIN,
    SKETCH,
    SLIM,
    SMALL,
    THIN,
    TONE,
    Painter,
    part,
)

THICK, LIGHTS = "Laying on thick paint", "Setting thick lights"

UMBER = 72, 50, 38  # the sketch is thin brown paint
LOAD = Way("thick", short=1, even=2.5, long=7, like=9, keep=3, reach=3.5, turn=0.2, rough=3, taper=0.3)
RAKED = replace(LOAD, brush="rake", long=9, turn=0.1)
STROKE = replace(LOAD, short=0.8, even=2, long=9, like=7, keep=2, rough=2, slim=True)
KNIFE = replace(LOAD, short=0.7, even=2, long=4, like=10, keep=1, rough=1.5, taper=0.1)

# the brushes for thick paint, as parts of the side of a square like the picture. Then those for what they
# leave, and how far off that may be. And those for what people look at, and for faces
SIZES = 0.05, 0.031, 0.019
LEFT = (0.0125, 4.5), (0.0085, 6)
BESIDE = (0.0063, 4.5), (0.0045, 5), (0.003, 6)  # the same for what is small where nobody looks first
CLOSE = 0.0095, 0.0063, 0.0045
FINE = 0.004  # nobody gets thick paint onto a canvas with a brush as small as this
FACE = 0.5  # what people look at first gets more than this, from 0 to 1. Every picture has such a place

# which way a stroke goes: how far away a form has a say in it, as a part of that side, and how much of one
FORMS = (0.02, 1.0), (0.06, 0.6), (0.16, 0.4)
CLEARLY = (
    3.5**2
)  # a form has all of its say if its colours change by 3.5 from one pixel of the map to another
BY_ITSELF = 0.12  # how much of a say the way has in which a hand moves by itself
AS_IT_COMES = 0.22, 0.06  # an angle by which it isn't quite that way, and how far on it is another one
RIDGES = 4.5  # the shadows between the ridges of raked paint make it darker by this, as people see it
BRIGHT = 62  # a light that gets thick paint is at least this light,
CLEAR = 6  # and lighter than what is around it by at least this,
AROUND = 5  # and it isn't wider than so many strokes


def lighter(rgb, much):
    """a colour that people see as this much lighter"""
    light = max(5.0, float(seen(bytes_of(rgb))[0]))
    return np.asarray(rgb) * (1 + much / light) ** 1.37  # for what they see, that is close enough


class Oils(Painter):
    """guide, scene: as for every Painter"""

    def __init__(self, drawing, layer, guide, scene, seed=None):
        super().__init__(drawing, layer, guide, scene, seed)
        self.lead = UMBER
        self.full = Image.new("1", scene.number.shape[::-1])  # where there is thick paint
        self.ways = self.forms()

    def paint(self, finish="detailed"):
        stages = [self.tone, self.sketch, self.block_in]
        if finish != "rough":
            stages += [self.thick]
        if finish == "detailed":
            stages += [self.details, self.threads, self.lights]
        self.held = 1.0 if finish == "rough" else HELD
        for stage in stages:
            yield from stage()

    def forms(self):
        """which way the strokes go at every place, as two maps: the cosine and the sine of twice the angle"""
        h, w = self.scene.number.shape
        lab, side = seen(np.asarray(self.guide.resize((w, h), Image.Resampling.BOX))), math.sqrt(w * h)
        dy, dx = (
            ndi.gaussian_filter(lab, (1.5, 1.5, 0), order, mode="nearest") for order in ((1, 0, 0), (0, 1, 0))
        )
        across, both = (dx * dx - dy * dy).sum(2), 2 * (dx * dy).sum(2)
        much = np.hypot(across, both)
        say = (much / CLEARLY).clip(0, 1) / np.maximum(much, 1e-6)
        lean = 2 * super().leaning(Rect(0, 0, w, h), (w, h))
        way = [BY_ITSELF * np.cos(lean), BY_ITSELF * np.sin(lean)]
        for reach, share in FORMS:
            all = ndi.gaussian_filter(say * much, reach * side, mode="nearest") + 0.02
            for i, x in enumerate((across, both)):  # a form goes along what changes the least
                way[i] = way[i] - share * ndi.gaussian_filter(say * x, reach * side, mode="nearest") / all
        by, apart = AS_IT_COMES
        other = ndi.gaussian_filter(self.chance.normal(size=(h, w)), apart * side)
        angle = np.arctan2(way[1], way[0]) + 2 * by * (other / other.std()).clip(-2, 2)
        return np.cos(angle), np.sin(angle)

    def leaning(self, rect, size):
        """where a place has no form of its own, a stroke goes like the forms around it: level in a sky with
        long clouds, and upright in high grass"""
        along, up = (part(x, rect, size) for x in self.ways)
        return np.arctan2(up, along) / 2

    def send(self, does, brush, strokes, opacity=1.0):
        if brush == "rake":
            strokes = [(line, size, None if c is None else lighter(c, RIDGES)) for line, size, c in strokes]
        if does == THICK:
            k, pen = self.full.width / self.d.w, ImageDraw.Draw(self.full)
            for line, size, _ in strokes:
                pen.line((line[:, :2] * k).ravel().tolist(), 1, max(1, round(0.8 * size * k)))
        return super().send(does, brush, strokes, opacity)

    def thick(self):
        """one thing after the other, from far to near, with brushes full of paint. The first one covers all
        of it, and the others go where it isn't right yet"""
        self.release()
        for thing in self.things:
            yield from self.slim(THICK, thing)
            sizes = [size for size in SIZES if size < 0.6 * thing.wide]
            for i, size in enumerate(sizes):
                area = self.area(thing.mask, size, 3, 4.5, close=size < SLIM)
                if area and not i:
                    area.everywhere()
                yield from self.go(THICK, RAKED if size == SIZES[1] else LOAD, area, 1, at_once=1 + (i > 1))
            if sizes:
                yield from self.fill(thing)
            for size, loose in LEFT:
                yield from self.quickly(THICK, STROKE, thing.mask, size, loose, loose, dabs=False)
        yield from self.tidy(THICK)
        yield from self.lines()

    def fill(self, thing):
        """what the wide brushes have left out, because it is too close to an edge"""
        area = self.area(thing.mask, SIZES[-1], 3, 4.5, close=True)
        if area:
            area.everywhere()
            full = part(np.asarray(self.full), area.rect, area.size) > 0.5
            area.only(np.where(full, 0.15, 1))  # a stroke may run on there, but none begins there
        yield from self.go(THICK, LOAD, area, 1, at_once=2)

    def details(self):
        """what is small, and then what people look at, with what matters most at the end"""
        eyes = self.scene.focus
        for size, loose in BESIDE:  # it may still be a face that is far away
            way = STROKE if size > FINE else SMALL
            yield from self.quickly(DETAIL, way, eyes <= PLAIN, size, loose, loose)
        for place in sorted(self.places(eyes > PLAIN), key=lambda place: np.quantile(eyes[place], 0.8)):
            more = ndi.binary_dilation(place, iterations=math.ceil(1.5 * CLOSE[0] * place.size**0.5))
            for size in CLOSE:
                yield from self.quickly(DETAIL, STROKE, more, size, 2.4, 3.6)
        yield from self.soften(DETAIL, eyes > FACE)
        for place in self.places(eyes > FACE):
            yield from self.closer(DETAIL, place, CLOSELY, 2.2, 2.8)
        yield from self.eyes(DETAIL, 1.8)
        yield from self.tidy(DETAIL, edges=True)

    def lights(self):
        """what shines gets paint once more, as thick as it gets: small things that are brighter than all
        around them. A stroke only goes where the light is as wide as the brush, or the bright skin beside an
        eye would cover that eye"""
        for size, focus, most in ((0.0125, 0.0, 90), (0.0085, 0.3, 140), (0.0055, 0.5, 90)):
            area = self.area(self.scene.focus >= focus, size, 0, 0, close=True)
            if area:
                light, wide = area.goal[..., 0], max(3, round(area.width))
                least = ndi.grey_erosion(light, (wide, wide))  # the darkest place below the brush
                around = ndi.grey_opening(light, (AROUND * wide, AROUND * wide))
                bright = max(BRIGHT, float(np.quantile(light, 0.7)))
                area.everywhere()
                area.only((least - around > CLEAR) & (least > bright))
            # only the middle of a light still counts as missing, so that is less than what there is to paint
            yield from self.go(LIGHTS, KNIFE, area, 1.5, most)


STAGES = TONE, SKETCH, BLOCK, THICK, DETAIL, THIN, LIGHTS

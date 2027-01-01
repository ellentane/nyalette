# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws a picture with a brush and ink.

A light pencil says what goes where, then come the lines, which get wider where the brush is pressed. When
the pencil has been rubbed out, water makes the ink grey: a few pale washes, and darker ones over them. Large
black shapes hold the picture together. If it has a colour, that one comes at the end, on paper that has been
kept clean for it.
"""

from functools import partial

import numpy as np
from scipy import ndimage as ndi

from .anime import FAINT, INK, TOUCH
from .drawing import Rect
from .hand import LINEAR, Way, seen
from .speedpaint import DETAIL, SKETCH, part
from .watercolour import BODY, SHEET, Watercolours

GREYS, BLACKS, COLOUR = "Washing in the greys", "Filling in the blacks", "Adding the colour"

COLOURFUL = 4  # a colour is further from grey than this, as people see it,
BLACK = 30  # and ink is black where the picture is darker than this
BRISTLES = Way("sumi", short=1, even=4, long=16, like=16, keep=9, reach=4, turn=0.1, rough=1, taper=0.5)
BRUSH = Way("rough", short=0.8, even=3, long=14, like=12, keep=6, turn=0.2, rough=1, taper=0.4, slim=True)


def grey(rgb):
    """how light everything is, without its colour"""
    light = (LINEAR[rgb] @ np.float32([0.2126, 0.7152, 0.0722])).clip(0, 1)
    light = np.where(light <= 0.0031308, 12.92 * light, 1.055 * light ** (1 / 2.4) - 0.055)
    return np.repeat((255 * light).round().astype(np.uint8)[..., None], 3, 2)


class Inks(Watercolours):
    """guide, scene, layer: as for every Inker"""

    apart = True
    shortest, faint = 24, FAINT  # a brush full of ink makes short lines, too, and pale ones
    dabs = 0  # the grain of old paper would become blots. Only what people look at gets dots, like an eye
    grain = False

    def __init__(self, drawing, layer, guide, scene, seed=None):
        super().__init__(drawing, layer, guide, scene, seed)
        lab = seen(self.coloured)
        vivid = np.hypot(*(ndi.gaussian_filter(lab[..., k], 2) for k in (1, 2))) > COLOURFUL
        paper = np.uint8(np.round(self.ground))
        self.greys = np.where(vivid[..., None], paper, grey(self.coloured))
        size = self.scene.number.shape
        self.vivid = part(vivid, Rect(0, 0, *size[::-1]), size[::-1]) > 0.3
        dark = part(lab[..., 0] < BLACK, Rect(0, 0, *size[::-1]), size[::-1]) > 0.5
        self.black = ndi.binary_opening(dark, iterations=2)

    def paint(self, finish="detailed"):
        stages = [self.tone, self.sketch, self.inking, self.rub_out]
        stages += [partial(self.wet, GREYS, self.greys)]
        if finish != "rough":
            stages += [partial(self.dry, GREYS, self.greys), self.blacks]
            stages += [partial(kind, COLOUR, self.coloured, self.vivid) for kind in (self.wet, self.dry)]
        if finish == "detailed":
            stages += [self.details, self.cover, self.touch_up]
        for stage in stages:
            yield from stage()

    def blacks(self):
        """large black shapes, with a brush full of ink whose bristles part when it gets dry"""
        self.after(self.greys)
        self.held, self.covers = 1.0, 1.0
        for size, way in ((0.05, BRISTLES), (0.024, BRUSH), (0.012, BRUSH)):
            yield from self.go(
                BLACKS, way, self.area(self.black, size, 3, 4, close=size < 0.03), 1, at_once=2
            )
        yield from self.tidy(BLACKS)


STAGES = SHEET, SKETCH, INK, GREYS, BLACKS, COLOUR, DETAIL, BODY, TOUCH

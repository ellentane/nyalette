# SPDX-License-Identifier: GPL-3.0-or-later
"""Which brush she takes, and how: that depends on what a thing is made of, and on how far it is worked out.

All numbers come from strokes that were painted in Krita 6.0.5 and measured or looked at. Two things they
taught: a round brush that is pressed and lifted leaves equal ovals, so wide strokes get brushes with flat or
ragged ends. And no brush may get wider than WIDEST says, or its single dabs show as teeth along the edge.
"""

from dataclasses import dataclass, replace
from typing import NamedTuple

import numpy as np

from ..hand import Way

# how wide each brush really paints, as parts of its size, for strokes that run up and down and sideways,
# and how much of what is below is gone after one stroke
REAL = {
    "air": (0.6, 0.6, 0.79),
    "bristles": (0.88, 0.8, 0.91),
    "chalk": (0.95, 0.95, 0.87),
    "creases": (0.93, 0.93, 0.83),
    "crumble": (0.8, 0.55, 0.97),
    "drybrush": (0.53, 0.42, 0.8),
    "eroded": (0.53, 0.47, 0.93),
    "fibre": (0.62, 0.62, 0.57),
    "flat": (1.0, 0.33, 0.98),
    "flatrough": (0.68, 0.68, 0.92),
    "fuzz": (0.72, 0.68, 0.77),
    "glaze": (0.78, 0.53, 0.99),
    "hair": (0.5, 0.5, 0.91),
    "knife": (0.9, 0.2, 0.94),
    "leaves": (0.57, 0.65, 0.75),
    "pencil": (0.5, 0.5, 0.81),
    "rough": (0.95, 0.95, 0.98),
    "round": (0.9, 0.9, 0.99),
    "splat": (0.42, 0.42, 0.74),
    "sprigs": (0.65, 0.4, 0.68),
    "strands": (0.9, 0.82, 0.94),
    "wet": (0.95, 0.55, 0.98),
    "wetpaint": (0.85, 0.85, 0.82),
    "wetrough": (0.95, 0.78, 0.82),
}
MANY = ("round", "flatrough", "wet", "wetrough", "creases", "knife", "hair", "strands")
WIDEST = dict.fromkeys(MANY, 50)  # pixels
LEAST = {  # smaller, and nothing is left of what they can do
    **{"hair": 13, "strands": 15, "splat": 16, "fuzz": 15, "leaves": 16, "sprigs": 16, "crumble": 12},
    **{"chalk": 12, "eroded": 12, "wetrough": 10, "wet": 8, "creases": 8, "fibre": 12, "drybrush": 10},
    "glaze": 7,
}


@dataclass(frozen=True)
class Stroke(Way):
    def wide(self, along, press=1.0):
        up, side, _ = REAL.get(self.brush, (0.98, 0.98, 1))
        return (side + (up - side) * np.abs(np.sin(along))) * (np.clip(press - 0.42, 0, 0.4) / 0.4) ** 0.4


# how far something is worked out. For each level how wide the brush is, as a part of the thing, at least and
# at most in pixels, how many colours she sees in it, and how far off is fine
LEVELS = {
    1: (0.40, 24, 150, 2, 9.0),
    2: (0.22, 13, 84, 4, 6.0),
    3: (0.12, 8, 44, 7, 4.4),
    4: (0.06, 4.5, 20, 10, 3.4),
    5: (0.032, 3.0, 9, 14, 2.8),
}
WAYS = {
    1: Stroke("bristles", short=0.9, even=3, like=17, keep=6, turn=0.35, rough=1.6, taper=0.3, long=7),
    2: Stroke("flat", short=0.9, even=2.5, like=12, keep=5, turn=0.25, rough=1.5, long=8),
    3: Stroke("flat", short=0.8, even=2.2, like=9, keep=4, reach=3.2, turn=0.2, rough=1.2, long=9),
    4: Stroke("round", short=1.8, even=3.5, like=12, keep=3, reach=4, rough=0.9, long=10, thin=(0.3, 0.2)),
    5: Stroke("round", short=1.6, even=3, like=10, keep=2.4, reach=5, turn=0.1, rough=0.7, long=12),
}
WAYS[4] = replace(WAYS[4], slim=True)
WAYS[5] = replace(WAYS[5], thin=(0.35, 0.3), taper=0.7, slim=True)

BY = {  # a brush for each level: one big shape, light and shadow, its form, details, the smallest things
    "general": ("glaze", "flatrough", "flatrough", "round", "round"),
    "fur": ("glaze", "flatrough", "wetrough", "hair", "round"),
    "fur-short": ("glaze", "flatrough", "wetrough", "hair", "round"),
    "snow": ("wetpaint", "wetpaint", "fuzz", "splat", "splat"),
    "rock": ("rough", "rough", "chalk", "eroded", "knife"),
    "woods": ("glaze", "glaze", "flatrough", "fuzz", "round"),
    "sky": ("air", "wetpaint", "fuzz", "fuzz", "fuzz"),
    "skin": ("wetpaint", "flatrough", "wet", "round", "round"),
    "hair": ("glaze", "glaze", "glaze", "hair", "strands"),
    "cloth": ("glaze", "flatrough", "wet", "creases", "round"),
    "metal": ("glaze", "flatrough", "flatrough", "round", "round"),
    "wood": ("glaze", "flatrough", "creases", "fibre", "round"),
    "stars": ("glaze", "wetpaint", "fuzz", "fuzz", "round"),
    "glow": ("wetpaint", "wetpaint", "wetpaint", "round", "round"),
    "wet": ("glaze", "glaze", "wetrough", "drybrush", "splat"),
    "water": ("glaze", "glaze", "flatrough", "drybrush", "round"),
    "foliage": ("crumble", "leaves", "leaves", "sprigs", "round"),
    "blurred": ("glaze", "wetpaint", "wetpaint", "fuzz", "wetpaint"),  # whatever it is, out of focus
}
CLEAR = {"sky", "glow", "stars"}  # these have soft brushes of their own
# which way her strokes go where nothing in the picture says it, and how much she keeps to that: lights in a
# wet street run down, water and ground lie flat
LEAN = {
    "wet": (1.45, 1.2),
    "water": (-0.04, 1.0),
    "snow": (-0.14, 1.0),
    "foliage": (-0.2, 0.6),
    "rock": (-0.4, 0.5),
}
BUILT = {"general", "metal", "wood", "glow"}  # what has edges that can get lost
HAIRY = {"fur", "fur-short", "hair"}  # here strokes go the way the hairs lie, and not along the outline
GROWS = {"hair", "strands", "wetrough"}  # pressed at the root and lifted towards the tip
SOFT = {  # a torn or blurred edge
    *("wetpaint", "fuzz", "splat", "air", "chalk", "eroded", "crumble", "leaves", "sprigs", "wet"),
}
PRESSED = {  # how the hand presses them, and how far it goes
    "grows": {"thin": (0.08, 0.7), "taper": 0.75, "short": 1.1, "even": 3.0, "long": 5.0, "turn": 0.0},
    "soft": {"thin": (0.15, 0.15), "taper": 0.3, "short": 1.2},
    "flat": {"thin": (0.05, 0.05), "taper": 0.2, "short": 1.1},
}


class Touch(NamedTuple):
    """the last few strokes on something"""

    words: str
    brush: str
    size: float
    long: float  # in sizes
    many: int  # at most
    opacity: float
    lift: float  # how much lighter than it should be


TOUCHES = {
    "fur": Touch("light on single hairs", "hair", 15, 3.0, 22, 0.8, 1),
    "fur-short": Touch("light on single hairs", "hair", 13, 2.2, 10, 0.75, 0),
    "hair": Touch("light on single hairs", "strands", 15, 5.0, 10, 0.8, 2),
    "snow": Touch("glitter on the snow", "splat", 17, 2.4, 7, 0.75, 2),
    "stars": Touch("the stars", "stars", 130, 1.6, 6, 1.0, 60),
    "wet": Touch("glitter on the wet ground", "round", 9, 5.0, 9, 0.85, 4),
    "water": Touch("light on the water", "round", 7, 3.5, 12, 0.85, 3),
}


def way(made, level, width):
    """how she paints something made of this, with a brush about this wide, and how wide it really can be"""
    base, brush = WAYS[level], BY.get(made, BY["general"])[level - 1]
    if width < LEAST.get(brush, 0):
        brush = "round" if width < 9 else "flatrough"
    if brush == "round":
        return replace(base, brush="round", slim=level > 3), min(width, WIDEST["round"])
    how = PRESSED["grows" if brush in GROWS else "soft" if brush in SOFT else "flat"]
    like = base.like * (1.5 if brush in GROWS else 1.0)  # hairs of several colours lie in one stroke anyway
    cover = min(0.95, REAL[brush][2])
    new = replace(base, brush=brush, cover=cover, slim=False, like=like, **how)
    return new, min(width, 0.8 * WIDEST.get(brush, 999))

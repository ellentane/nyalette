# SPDX-License-Identifier: GPL-3.0-or-later
"""What can be found out about an edit by looking at pixels. None of it asks the model, or believes it."""

import numpy as np

from .find import part_of, wider
from .pixels import CLEAR, edges, on_white

FAINT = 3  # of 255: a smaller difference is invisible
ALIKE, STILL = 12, 0.4


def apart(a, b):
    """how different two pictures are, for every pixel"""
    return np.abs(a.astype(np.int16) - b).max(-1)


def outside(drawing, area):
    """what this request has changed outside of an area, in words for the model. The area is a mask of the
    smaller version, but pixels are compared in full size, one by one"""
    found, before = [], {x.id: x for x in drawing.before()}
    for x, parts in drawing.edited().items():
        rows = (row for part in parts for row in part.both(drawing.all).parts() if not row.empty)
        if any(differs(drawing, x, row, area, x.id not in before) for row in rows):
            found.append(f"what is drawn on {x.name!r}")
    both = [x for x in drawing.layers if x.id in before]
    for x in both:
        was = before[x.id]
        if x.opacity != was.opacity:
            found.append(f"the opacity of {x.name!r}")
        if x.visible != was.visible:
            found.append(f"whether {x.name!r} can be seen")
        if x.blend != was.blend:
            found.append(f"how {x.name!r} mixes with what is below")
    still = {x.id for x in both}
    if [(x.id, x.depth) for x in both] != [(x.id, x.depth) for x in before.values() if x.id in still]:
        found.append("the order of the layers")
    return found


def differs(drawing, layer, rect, area, new):
    now = drawing.read(layer, rect)
    was = np.zeros_like(now) if new else drawing.read(layer, rect, of="before")
    seen = (now[..., 3] > 0) | (was[..., 3] > 0)  # what can't be seen has no colour, whatever its numbers say
    return ((now != was).any(-1) & seen & ~drawing.enlarge(area, rect)).any()


def visible(was, now):
    """can a person see any difference between two pictures? White on nothing is one: where a canvas is empty,
    Krita shows grey squares"""
    seen = zip(looks(was), looks(now), strict=True)
    return any(bool((apart(a, b) > FAINT).any()) for a, b in seen)


def looks(rgba):
    return on_white(rgba), rgba[..., 3:]


def still_there(was, now, outline):
    """was a thing taken away only in part? was, now: the picture before and after; outline: where it was.

    Its colour is left if most of its own pixels look as before. Its lines are left if most of its edges are
    edges still. Of 16 things that were really gone, at most 4% of the pixels and 28% of the edges remained.
    When only the lines or only the colour were gone, it was mostly more than half.
    """
    at = part_of(outline, 16)
    if at is None:
        return False
    was, now, outline = was[at], now[at], outline[at]
    around = wider(outline, 14) & ~wider(outline, 4)
    own = outline
    if around.any():  # inside a sketch you see the paper, and that stays
        own = outline & (apart(was, np.median(was[around], 0)) > CLEAR)
    edge = wider(outline, 2) & (edges(was) > CLEAR)
    return share(own, apart(was, now) <= ALIKE) > STILL or share(edge, edges(now) > CLEAR) > STILL


def share(of, what):
    return (of & what).sum() / max(of.sum(), 1)

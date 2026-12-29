# SPDX-License-Identifier: GPL-3.0-or-later
"""What can be found out about an edit by looking at pixels. None of it asks the model, or believes it."""

import numpy as np
from scipy import ndimage as ndi

from .find import part_of, wider
from .pixels import CLEAR, edges, on_white

FAINT = 3  # of 255: a smaller difference is invisible
ALIKE, STILL = 12, 0.4
RARE = 0.01  # what so few pixels around a thing look like is its own colour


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
            found.append(f"what is drawn on {x.label!r}")
    both = [x for x in drawing.layers if x.id in before]
    for x in both:
        was = before[x.id]
        if x.opacity != was.opacity:
            found.append(f"the opacity of {x.label!r}")
        if x.visible != was.visible:
            found.append(f"whether {x.label!r} can be seen")
        if x.blend != was.blend:
            found.append(f"how {x.label!r} mixes with what is below")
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

    Its colour is left if many of its own pixels look as before, and its lines if many of its edges are edges
    still. What lies behind it can have both as well: bricks are seen through a sketch, and after something
    solid is gone, some of them lie where it had an edge. So as much as there is around the thing doesn't
    count. Of 17 things that were really gone, at most 22% remained by this measure; when only the lines or
    only the colour were gone, it was mostly more than half.

    The outline of a sketch may have holes between its lines, and that of a frame has a real one, so it has to
    be true with and without them.
    """
    at = part_of(outline, 16)
    if at is None:
        return False
    was, now, outline = was[at], now[at], outline[at]
    return all(left_in(was, now, x) for x in (outline, ndi.binary_fill_holes(outline)))


def left_in(was, now, outline):
    around, place = wider(outline, 14) & ~wider(outline, 4), wider(outline, 2)
    own = outline & (common(was, around) < RARE)
    if own.sum() > 0.05 * outline.sum() and share(own, apart(was, now) <= ALIKE) > STILL:
        return True
    edge, still = edges(was) > CLEAR, wider(edges(now) > CLEAR, 1)
    through = rest(place & edge, still, share(around, edge) * place.sum())
    chance = share(around, wider(edge, 1))
    met = (share(place & edge, still) - chance) / max(1 - chance, 0.05)
    return met > STILL and (through is None or through > STILL)


def common(rgb, around):
    """how much of what is around a thing looks like each pixel, 0 to 1"""
    level = rgb // 16
    count = np.zeros((16, 16, 16), np.float32)
    np.add.at(count, tuple(level[around].T), 1)
    count = ndi.convolve(count, np.ones((3, 3, 3)), mode="constant")  # and what looks nearly the same
    return count[tuple(np.moveaxis(level, -1, 0))] / max(around.sum(), 1)


def rest(its, left, behind):
    """how much of a thing's pixels is left, 0 to 1, if `behind` of them belong to what lies behind it. None:
    they are hardly more than that, so nobody can tell"""
    own = its.sum() - behind
    return ((its & left).sum() - behind) / own if own > 0.05 * its.sum() else None


def share(of, what):
    return (of & what).sum() / max(of.sum(), 1)

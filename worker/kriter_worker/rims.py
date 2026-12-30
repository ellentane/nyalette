# SPDX-License-Identifier: GPL-3.0-or-later
"""Things you see through, like glasses, an empty frame or a magnifying glass. If they are painted into a
picture, nothing but their own lines may be touched. The model that outlines things knows only roughly where
those are, but they run along the edge of the shape that it finds, and mostly they have one colour."""

import numpy as np
from scipy import ndimage as ndi

from .find import DOTS, EIGHT, filled_in, part_of, wider

SAME = 16  # of 255: what differs less looks the same


def own_lines(rgb, shape):
    """the lines of a thing as a mask, or None if they don't stand out. shape: the thing with everything that
    you see through it"""
    dot, out = max(1, round(max(shape.shape) / DOTS)), np.zeros_like(shape)
    if (at := part_of(shape, 8 * dot)) is None:
        return None
    picture, shape = rgb[at].astype(np.int16), filled_in(shape[at])
    around = usual(picture, wider(shape, 7 * dot) & ~wider(shape, 2 * dot), 6 * dot)
    if not around.any():
        return None
    nearest = ndi.distance_transform_edt(~around, return_distances=False, return_indices=True)
    behind = picture[tuple(nearest)]
    shape = wider(shape, dot)
    deep = depth(shape)
    edge = shape & (deep <= 5 * dot)

    # what stands out most along the edge has the colour of the lines
    much = np.where(edge, np.abs(picture - behind).max(-1), 0)
    most = (much == ndi.maximum_filter(much, 4 * dot + 1)) & (much > 1.5 * SAME)
    if not most.any():
        return None
    colour = np.median(picture[most], 0)
    lines = joined(shape & made_of(colour, picture, behind), edge)

    # a shadow can look like them, but it is broader. In there they have to stand out from the shadow
    thick = depth(lines)
    ridge = lines & edge & (thick > 1) & (thick == ndi.maximum_filter(thick, 3))
    half = np.median(thick[ridge]) if ridge.any() else 1
    shadow = lines & wider(thick > 1.6 * half + 1, round(1.6 * half + 2)) & (deep > 2 * (dot + half))
    size = 2 * round(3 * half) + 1
    if spot := part_of(shadow, size):
        local = ndi.median_filter(picture[spot], (size, size, 1))
        lines[spot] &= ~shadow[spot] | made_of(colour, picture[spot], local)
        lines = joined(lines, edge)

    if wider(lines & edge, 5 * dot)[deep == 1].mean() < 0.6:
        return None
    out[at] = lines
    return out


def usual(picture, around, size):
    """the surroundings without the lines in them: what looks like most of the places nearby"""
    out = np.zeros_like(around)
    if not around.any():
        return out
    ys, xs = np.nonzero(around)
    colours, cells = picture[ys, xs], np.stack([ys // size, xs // size], 1)
    names, which = np.unique(cells, axis=0, return_inverse=True)
    which = which.ravel()
    members = np.split(np.argsort(which, kind="stable"), np.cumsum(np.bincount(which))[:-1])
    of = dict(zip(map(tuple, names.tolist()), members, strict=True))
    middle = np.empty((len(names), 3))
    for i, (y, x) in enumerate(names.tolist()):
        near = [of[b, a] for b in range(y - 1, y + 2) for a in range(x - 1, x + 2) if (b, a) in of]
        middle[i] = np.median(colours[np.concatenate(near)], 0)
    good = np.abs(colours - middle[which]).max(-1) < 1.5 * SAME
    out[ys[good], xs[good]] = True
    return out


def made_of(colour, picture, behind):
    """where a picture is a mixture of a colour and what is behind it, and more of the colour"""
    way, here = colour - behind, picture - behind
    share = (here * way).sum(-1) / np.maximum((way * way).sum(-1), 1)
    beside = np.abs(here - share[..., None] * way).max(-1)
    return (share > 0.5) & (share < 1.6) & (beside < 40) & (np.abs(here).max(-1) >= SAME)


def joined(lines, edge):
    """those that reach the edge of the thing"""
    number, count = ndi.label(lines, EIGHT)
    keep = np.bincount(number[lines & edge], minlength=count + 1) > 0
    keep[0] = False
    return keep[number]


def depth(mask):
    """how far every place is from what isn't in a mask"""
    return ndi.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1]

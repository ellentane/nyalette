# SPDX-License-Identifier: GPL-3.0-or-later
"""Legs, whiskers and strings: what is so thin that people draw it instead of painting it, as lines."""

import numpy as np
from scipy import ndimage as ndi
from scipy import sparse
from scipy.sparse import csgraph

BESIDE = (0, 1), (1, 0), (1, 1), (1, -1)  # half of the places around one: the other half sees it from there
BRANCHES = 12  # a branch may have branches, and so on
THICK = 9  # pixels; what is meant here is thinner than this
MOST = 400  # nobody draws every hair


def strands(mask, shortest):
    """the lines through something thin, the longest first: from one end of every piece to the other, and then
    the same for what branches off, if that isn't too short. Each is an array of x and y along its middle, one
    for every pixel"""
    left, found = mask.copy(), []
    deep = ndi.maximum_filter(ndi.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1], 3)
    for again in range(BRANCHES):
        ways = through(left, shortest if again else 2)
        if not ways:
            break
        lines = [centred(way, mask) for way in ways]
        near, (x, y) = np.zeros_like(left), np.concatenate(lines).round().astype(int).T
        near[y, x] = True
        away, (y, x) = ndi.distance_transform_edt(~near, return_indices=True)
        left &= away > deep[y, x] + 1
        found += lines
    return sorted(found, key=len, reverse=True)[:MOST]


def centred(line, mask):
    """a line moved sideways, but not along itself, to the middle of what it runs through"""
    (h, w), ink = mask.shape, mask.astype(np.float32)
    ahead = np.gradient(ndi.gaussian_filter1d(line, 3, axis=0, mode="nearest"), axis=0)
    beside = np.column_stack([-ahead[:, 1], ahead[:, 0]])
    beside /= np.maximum(np.linalg.norm(beside, axis=1, keepdims=True), 1e-6)
    # how far it goes on to each side. What is close by, but not joined to it, doesn't count
    room, steps = [], np.arange(0.25, THICK, 0.25)
    for side in (-1, 1):
        x, y = (line[:, None] + side * steps[:, None] * beside[:, None]).transpose(2, 0, 1)
        there = ndi.map_coordinates(ink, (y, x), order=1) >= 0.5
        room.append(np.where(there.all(1), len(steps), there.argmin(1)) / 4)
    off = ndi.median_filter((room[1] - room[0]) / 2, THICK, mode="nearest")  # where something branches off
    off = ndi.gaussian_filter1d(off, 2, mode="nearest")
    line = ndi.gaussian_filter1d(line + off[:, None] * beside, 1, axis=0, mode="nearest")
    return line.clip(0, (w - 1, h - 1))


def through(mask, shortest):
    """the longest way through every piece of a mask that has one of this length, pixel by pixel"""
    y, x = np.nonzero(mask)
    n, at = len(y), np.full(np.add(mask.shape, 2), -1)
    at[y + 1, x + 1] = np.arange(n)
    ends = np.concatenate([at[y + 1 + dy, x + 1 + dx] for dy, dx in BESIDE])
    links = np.tile(np.arange(n), len(BESIDE))[ends >= 0], ends[ends >= 0]
    graph = sparse.csr_matrix((np.ones(len(links[0])), links), (n, n))
    _, piece = csgraph.connected_components(graph, directed=False)
    ways = []
    for start in np.unique(piece, return_index=True)[1][np.bincount(piece) >= shortest]:
        end = csgraph.breadth_first_order(graph, start, directed=False)[0][-1]  # the furthest from anywhere
        order, before = csgraph.breadth_first_order(graph, end, directed=False)  # and from there
        way = [order[-1]]
        while way[-1] != end:
            way.append(before[way[-1]])
        if len(way) >= shortest:
            ways.append(np.column_stack([x[way], y[way]]).astype(np.float32))
    return ways

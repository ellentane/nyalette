# SPDX-License-Identifier: GPL-3.0-or-later
"""Many strokes, planned at the same time.

A large stroke is planned when the last one is on the canvas, because it may lie on top of it. Small ones
hardly touch each other, and a painting has more than ten thousand of them. So a whole round of them is worked
out in one go, and then somebody steps back and looks at the canvas before the next round.
"""

import math

import numpy as np
from scipy import ndimage as ndi

from .hand import ACROSS, BEND, bytes_of, seen

CALLS = 0.6  # a place calls for a stroke if there is more wrong than this, see Area.pull
GOOD = 0.4  # a stroke has to make what lies below it better by this
CROWDED = 0.45  # and no more than this part of it may lie on other strokes of the same round
ASIDE, RATHER_NOT = np.float32([0, -0.7, 0.7]), np.float32([0, 1, 1])  # where else a slim stroke may go
SOFT = 0.35  # an edge that can hardly be seen
AT_ONCE = 4000  # so many are worked out in one go, or it would need a lot of memory


def strokes(area, way, chance, most, dabs=True):
    """those that do the most good in an area, on their whole length together: the points and the colour of
    each. dabs: with some that are no longer than the brush is wide"""
    x, y = places(area)
    if not len(x):
        return []
    some = [
        through(area, way, x[i : i + AT_ONCE], y[i : i + AT_ONCE], dabs) for i in range(0, len(x), AT_ONCE)
    ]
    lines, first, last, colours, good = (np.concatenate(part) for part in zip(*some, strict=True))
    colours += chance.normal(0, way.rough, colours.shape)
    good = np.where(good > GOOD, good * (last - first + 1), 0)
    taken = np.zeros((area.h // 2 + 1, area.w // 2 + 1), bool)
    (rows, columns), r, found = taken.shape, max(1, int(0.15 * area.width)), []
    for i in np.argsort(-good)[: np.count_nonzero(good)]:
        line = lines[i, first[i] : last[i] + 1]
        column, row = (line / 2).astype(int).T
        if taken[row, column].mean() > CROWDED:
            continue
        for d in range(-r, r + 1):
            taken[(row + d).clip(0, rows - 1), column] = True
            taken[row, (column + d).clip(0, columns - 1)] = True
        found.append((line.astype(float), colours[i]))
        if len(found) >= most:
            break
    return found


def places(area):
    """in every square that is about as wide as the brush, the one place that calls loudest for a stroke"""
    k = max(2, round(0.8 * area.width))
    rows, columns = -(-area.h // k), -(-area.w // k)
    pull = np.pad(area.pull, ((0, rows * k - area.h), (0, columns * k - area.w)))
    squares = pull.reshape(rows, k, columns, k).transpose(0, 2, 1, 3)
    squares = squares.reshape(rows * columns, k * k)
    best = squares.argmax(1)
    at = np.flatnonzero(squares[np.arange(len(best)), best] > CALLS)
    return at % columns * k + best[at] % k, at // columns * k + best[at] // k


def through(area, way, x, y, dabs):
    """a stroke through each of these places: its points, at which of them it begins and ends, its colour, and
    how much better it makes what lies below it"""
    each, middle = np.arange(len(x)), max(1, int(way.long * area.width / max(1.0, area.width / 3) / 2))
    lines = np.empty((len(x), 2 * middle + 1, 2), np.float32)
    lines[:, middle] = np.column_stack([x, y]) + 0.5
    before, after = half(area, way, lines[:, middle::-1], 1), half(area, way, lines[:, middle:], 0)
    dab = before + after < 2
    wrong_enough = dabs & (area.wrong[y, x] >= 2 * area.off[y, x] + 1)
    a = area.angle[y, x][dab]
    ahead = 0.45 * area.width * np.column_stack([np.cos(a), np.sin(a)])
    for side in (-1, 1):  # a small light, or a small shadow
        lines[dab, middle + side] = (lines[dab, middle] + side * ahead).clip(0, (area.w - 1, area.h - 1))
    before[dab] = after[dab] = 1
    first, last, index = middle - before, middle + after, np.arange(2 * middle + 1)
    there = (index >= first[:, None]) & (index <= last[:, None])
    lines = lines[each[:, None], index.clip(first[:, None], last[:, None])]  # its ends, again and again

    ahead = np.diff(lines, axis=1, prepend=2 * lines[:, :1] - lines[:, 1:2])
    ahead[:, :-1] += ahead[:, 1:].copy()
    ahead /= np.maximum(np.linalg.norm(ahead, axis=2, keepdims=True), 1e-6)
    beside = np.stack([-ahead[..., 1], ahead[..., 0]], 2)[:, :, None]
    lanes = lines[:, :, None] + np.float32(ACROSS)[:, None] * area.width * beside
    column, row = (lanes[..., k].astype(int).clip(0, n - 1) for k, n in enumerate((area.w, area.h)))
    weight = ((area.may[row, column] > 0) + np.float32(1e-3)) * there[..., None]
    whole = weight.sum((1, 2))
    colours = np.einsum("ijkc,ijk->ic", area.paint[row, column].astype(np.float32), weight) / whole[:, None]
    left = np.linalg.norm(area.goal[row, column] - seen(bytes_of(colours))[:, None, None], axis=3)
    good = ((area.wrong[row, column] - left) * weight).sum((1, 2)) / whole
    return lines, first, last, colours, np.where(dab & ~wrong_enough, 0, good)


def half(area, way, lines, turned):
    """from each place along the forms, as far as that does good. lines: their points, of which only the first
    ones are known. turned: the other way round. Returns how many points each line has got"""
    n, many = lines.shape[:2]
    step, each = max(1.0, area.width / 3), np.arange(n)
    limit, far, even = way.like**2, (2.2 * way.like) ** 2, int(way.even * area.width / step / 2)
    x, y = lines[:, 0].astype(float).T
    column, row = x.astype(int), y.astype(int)
    mine, paper = area.goal[row, column], area.bare[row, column]
    a = area.angle[row, column] + math.pi * turned
    going, spoilt, long = np.ones(n, bool), np.zeros(n, int), np.zeros(n, int)
    for i in range(1, many):
        b = area.angle[row, column]
        b = b + math.pi * np.round((a - b) / math.pi)  # an angle and its opposite are the same direction
        going &= np.abs(b - a) <= 0.9
        a = a + np.clip(b - a, -BEND, BEND)
        nx, ny = x + step * np.cos(a), y + step * np.sin(a)
        if way.slim:  # a little to the side, if the colour fits better there
            nx, ny = nx - ASIDE[:, None] * np.sin(a), ny + ASIDE[:, None] * np.cos(a)
            off = area.goal[ny.astype(int).clip(0, area.h - 1), nx.astype(int).clip(0, area.w - 1)] - mine
            best = (np.einsum("ijk,ijk->ij", off, off) + RATHER_NOT[:, None]).argmin(0)
            nx, ny = nx[best, each], ny[best, each]
        going &= (nx >= 0) & (nx < area.w) & (ny >= 0) & (ny < area.h)
        column, row = nx.astype(int).clip(0, area.w - 1), ny.astype(int).clip(0, area.h - 1)
        off, there = (((area.goal[row, column] - x) ** 2).sum(1) for x in (mine, area.now[row, column]))
        spoilt += (off > there + 4) & going  # here it would only make things worse
        going &= (area.may[row, column] > 0) & (off <= (limit if i > even else far)) & (spoilt <= 2)
        if area.rim is not None:
            going &= area.rim[row, column] & (area.bare[row, column] == paper)
        if not going.any():
            break
        x, y = np.where(going, nx, x), np.where(going, ny, y)
        column, row = x.astype(int), y.astype(int)
        lines[:, i] = np.column_stack([x, y])
        long[going] = i
    return long - np.minimum(long, spoilt)


# ---- seams
def edges(lab, s):
    """how much the colours change at every place, seen from as far away as s, and which way the edge runs"""
    dy, dx = (
        ndi.gaussian_filter1d(
            ndi.gaussian_filter1d(lab, s, 1 - k, mode="nearest"), s, k, order=1, mode="nearest"
        )
        for k in (0, 1)
    )
    xx, yy, xy = (ndi.gaussian_filter((p * q).sum(2), s) for p, q in ((dx, dx), (dy, dy), (dx, dy)))
    return s * np.sqrt((dx * dx + dy * dy).sum(2)), 0.5 * np.arctan2(2 * xy, xx - yy) + math.pi / 2


def seams(area):
    """lines along edges on the canvas that the picture doesn't have, where one stroke lies on another. Each
    is as long as a hand moves in one go, and the next one is close by"""
    (there, along), (wanted, _) = (edges(x, area.width / 5) for x in (area.now, area.goal))
    wanted = ndi.maximum_filter(wanted, int(0.4 * area.width) | 1)
    much = np.where(area.may > 0, there - 1.3 * wanted - SOFT, -1)
    step, r, k = max(1.0, area.width / 3), 0.45 * area.width, max(1, round(area.width / 2))
    rows, columns = area.h // k, area.w // k
    if not rows or not columns:
        return
    y, x, at = *np.mgrid[:rows, :columns] * k, None
    while True:
        squares = much[: rows * k, : columns * k].reshape(rows, k, columns, k).max((1, 3)).clip(0)
        if at is not None:
            squares *= np.exp(-3 * np.hypot(x - at[0], y - at[1]) / math.hypot(area.w, area.h))
        row, column = divmod(int(squares.argmax()), columns)
        square = much[row * k : (row + 1) * k, column * k : (column + 1) * k]
        if squares[row, column] <= 0:
            return
        dy, dx = divmod(int(square.argmax()), square.shape[1])
        start, ends = (column * k + dx, row * k + dy), []
        for turned in (math.pi, 0):
            (px, py), a, line = start, float(along[start[1], start[0]]) + turned, []
            for _ in range(int(6 * area.width / step)):
                b = float(along[int(py), int(px)])
                a += min(0.3, max(-0.3, b + math.pi * round((a - b) / math.pi) - a))
                px, py = px + step * math.cos(a), py + step * math.sin(a)
                if not (0 <= px < area.w and 0 <= py < area.h):
                    break
                near = area.window(int(px) - 1, int(py) - 1, int(px) + 1, int(py) + 1)
                if much[near].max() <= -0.15:
                    break
                line.append((px, py))
            ends.append(line)
        line = np.array([*reversed(ends[0]), start, *ends[1]], float)
        for px, py in line:
            much[area.window(px - r, py - r, px + r, py + r)] = -1  # this one is done
        at = line[-1]
        if len(line) > 2:
            yield line

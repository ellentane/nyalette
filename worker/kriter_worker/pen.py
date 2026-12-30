# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines, as the model writes them. A line is an array with x, y and pressure (0 to 1) for every point."""

import re
from typing import NamedTuple

import numpy as np
from scipy import ndimage as ndi

STEP = 4  # pixels from one point of a smooth line to the next
BESIDE = 500  # thousandths of the picture that a line may reach beyond its edges
SHARE = 0.5  # of a line has to run along something dark, or it isn't meant to follow it
NEAR = 10  # points beyond a hole that show how the line goes on which it has cut
INK = [0.09, 0.34, 0.71, 0.93, 0.95], [0.2, 0.4, 0.6, 0.8, 1]  # width of Krita's ink by pressure, measured


def read(text, w, h):
    """two points, for example, are 120,340,2 180,322,6: x and y in thousandths of the picture, and the
    pressure from 0 to 9"""
    rows = [[v for v in point.split(",") if v] for point in re.split(r"[\s;]+", text.strip())]
    if any(len(r) == 1 for r in rows):  # spaces between all numbers, or after the commas
        numbers = [v for r in rows for v in r]
        rows = [numbers[i : i + 3] for i in range(0, len(numbers), 3)]
    line, pressure = [], 5.0
    for row in rows:
        try:
            x, y, *more = map(float, row)
            assert len(more) < 2 and np.isfinite([x, y, *more]).all()
        except (ValueError, AssertionError):
            raise ValueError(f"{','.join(row)!r:.40} isn't a point; every point is x,y,p") from None
        pressure = more[0] if more else pressure
        line.append((x, y, pressure))
    line = np.array(line)
    if np.abs(line[:, :2]).max() <= 1:  # fractions, like everywhere else
        line[:, :2] *= 1000
    if not (np.abs(line[:, :2] - 500) <= 500 + BESIDE).all():
        raise ValueError("a stroke leaves the picture; x and y go from 0 to 1000")
    return line * [w / 1000, h / 1000, 1 / 9]


def smooth(line, step=STEP):
    """a curve through all points of a line, with a point about every `step` pixels. However unevenly they are
    spaced, it makes no loops (it is a centripetal Catmull-Rom spline)"""
    ends = [2 * line[0] - line[1]], [2 * line[-1] - line[-2]]
    around, out = np.vstack([ends[0], line, ends[1]]), []
    way = np.maximum(np.hypot(*np.diff(around[:, :2], axis=0).T), 1e-6) ** 0.5
    for i in range(1, len(line)):
        a, b, c, d = around[i - 1 : i + 3]
        u, v, w = way[i - 1 : i + 2]
        start = c - b + v * ((b - a) / u - (c - a) / (u + v))
        end = c - b + v * ((d - c) / w - (d - b) / (v + w))
        n = max(2, int(v**2 / step))
        t = np.arange(n)[:, None] / n
        bend = (3 * (c - b) - 2 * start - end) * t**2 + (2 * (b - c) + start + end) * t**3
        out.append(b + start * t + bend)
    out = np.vstack([*out, line[-1:]])
    out[:, 2] = out[:, 2].clip(0.02, 1)
    return out


def darkness(rgb):
    """how dark every pixel of a picture is, from 0 to 1, a little blurred, so that a line has one middle"""
    grey = rgb.astype(np.float32) @ np.float32([0.299, 0.587, 0.114]) / 255
    return ndi.gaussian_filter(1 - grey, max(1, rgb.shape[1] / 1200))


def across(line, away):
    """for every point of a line the direction to its side, and the places there that are this far away"""
    ahead = np.gradient(ndi.gaussian_filter1d(line[:, :2], 3, axis=0, mode="nearest"), axis=0)
    ahead /= np.maximum(np.hypot(*ahead.T), 1e-6)[:, None]
    aside = np.stack([-ahead[:, 1], ahead[:, 0]], 1)
    return aside, line[:, None, :2] + away[:, None] * aside[:, None]


def band(line, wide):
    """The outline of a line that is this wide at its points. The ends of a stroke are round, so they reach
    half of its width further"""
    half = across(line, np.zeros(1))[0] * np.reshape(wide, (-1, 1)) / 2
    middle, ahead = line[:, :2].copy(), half[:, ::-1] * [1, -1]
    middle[0] -= ahead[0]
    middle[-1] += ahead[-1]
    return np.vstack([middle + half, (middle - half)[::-1]])


def stretches(yes):
    """the parts of a line where this is true at every point, as slices"""
    edges = np.flatnonzero(np.diff(np.r_[False, yes, False]))
    return [slice(a, b) for a, b in edges.reshape(-1, 2)]


class Mended(NamedTuple):
    line: np.ndarray  # it lies exactly on the old one
    wide: np.ndarray  # how wide that is at every point
    there: np.ndarray  # where it doesn't have to be drawn, because it's still there
    alone: np.ndarray  # and where nothing else touches it


def alone(wide, usual):
    """where a line is as wide as it usually is, so that nothing else touches it, not even close by"""
    like = np.abs(wide - usual) < np.maximum(0.6, usual / 10)
    return ndi.binary_erosion(like, border_value=1)


def bridge(line, known, gap, reach):
    """How a line crosses a gap if both of its ends go on as they come in. They show it better than the points
    of the model, unless those are too far from there: then it means a corner or a bend"""
    ends = []
    for at, way in ((gap.start - 1, -1), (gap.stop, 1)):
        near = at + way * np.arange(NEAR)
        near = near[(near >= 0) & (near < len(line))]
        near = near[np.logical_and.accumulate(known[near])]
        if len(near) < 3:
            return line[gap]
        middle = line[near].mean(0)
        ahead = np.linalg.svd(line[near] - middle)[2][0]  # the straight line that fits best
        ends += [line[at], ahead * np.sign(ahead @ (line[gap.stop] - line[gap.start - 1]) or 1)]
    a, start, b, end = ends
    way = np.r_[0, np.cumsum(np.hypot(*np.diff(line[gap.start - 1 : gap.stop + 1], axis=0).T))]
    t, far = (way[1:-1] / way[-1])[:, None], np.hypot(*(b - a))
    new = a + (b - a) * t**2 * (3 - 2 * t) + far * (start * t * (1 - t) ** 2 - end * t**2 * (1 - t))
    return new if np.hypot(*(new - line[gap]).T).max() < reach else line[gap]


def go_on(line, ink, hole, reach):
    """Moves a line that is to mend an old one by at most `reach` pixels, so that it goes on exactly where the
    old one ends. None if nothing ends there. ink: a function that says how much of some places something of
    its colour covers, 0 to 1. hole: where a part of the old line may be missing"""
    way, n = np.arange(1, 2 * NEAR + 1)[:, None], len(line)
    first, last = (a - b for a, b in ((line[0], line[min(3, n - 1)]), (line[-1], line[-min(4, n)])))
    first, last = (v / max(np.hypot(*v[:2]), 1e-6) * STEP * [1, 1, 0] for v in (first, last))
    line = np.vstack([line[0] + first * way[::-1], line, line[-1] + last * way])
    own = slice(len(way), len(way) + n)
    away = np.arange(-2 * reach, 2 * reach + 0.5, 0.5)
    aside, places = across(line, away)
    seen = ink(places)
    # what the line meets at every point, as pieces with a middle and a width
    piece, count = ndi.label(seen > 0.1, [[0, 0, 0], [1, 1, 1], [0, 0, 0]])
    wide = np.bincount(piece.ravel(), seen.ravel(), count + 1) / 2
    off = np.bincount(piece.ravel(), (seen * away).ravel(), count + 1) / 2 / np.maximum(wide, 1e-6)
    row = np.zeros(count + 1, int)
    row[piece] = np.arange(len(line))[:, None]

    def nearest(to, by):
        """of the pieces that are at most this far from there, the nearest one at every point, or 0"""
        apart = np.abs(off - to[row])
        apart[0] = np.inf
        best = np.zeros(len(line), int)
        for i in np.argsort(-apart):
            if apart[i] <= by:
                best[row[i]] = i
        return best

    h, w = hole.shape
    x, y = np.floor(line[:, :2] + 0.5).astype(int).T
    inside = np.zeros(len(line), bool)
    seen_at = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    inside[seen_at] = hole[y[seen_at], x[seen_at]]
    if not inside.any():
        return None
    close = ndi.binary_dilation(inside, iterations=NEAR) & ~ndi.binary_dilation(inside)
    met, known = nearest(np.zeros(len(line)), reach), np.zeros(len(line), bool)
    area = np.isin(met, piece[:, [0, -1]])  # it goes on there, like a dark shadow, so it is no line
    for part in stretches(close & (met > 0)):
        if not area[part].all():
            known[part] = alone(wide[met[part]], np.median(wide[met[part]][~area[part]]))
    if not known.any():
        return None
    at = np.arange(len(line))

    def between(of):
        return np.interp(at, at[known], of[met[known]])

    where, width = between(off), between(wide)
    again = nearest(where, max(2, width.max()))  # what is left of it in the hole shows it even better
    like = inside & (again > 0) & alone(wide[again], width)
    met, known = np.where(like, again, met), known | like
    where, width = between(off), between(wide)
    line = np.column_stack([line[:, :2] + where[:, None] * aside, line[:, 2]])
    for part in stretches(~known):
        if part.start and part.stop < len(line):
            line[part, :2] = bridge(line[:, :2], known, part, reach / 3)
    there = ink(line[:, None, :2])[:, 0] > 0.5
    for part in stretches(there):
        if part.stop - part.start < 3:
            there[part] = False  # another line crosses it here
    # it isn't longer than it was meant to be, but it has to reach the old one
    start, stop = own.start, own.stop
    if inside[start] and known[:start].any():
        start = np.flatnonzero(known[:start])[-1]
    if inside[stop - 1] and known[stop:].any():
        stop += np.flatnonzero(known[stop:])[0] + 1
    return Mended(*(v[start:stop] for v in (line, width, there, known)))


def follow(line, dark, reach):
    """Moves a line sideways onto the dark one that it runs along, by at most `reach` pixels. Of all smooth
    ways to do that, from end to end, this finds the darkest. Without anything to follow, the line stays"""
    away = np.arange(-reach, reach + 1.0)
    aside, places = across(line, away)
    seen = ndi.map_coordinates(dark, [places[..., 1], places[..., 0]], order=1, mode="nearest")
    seen -= 0.12 * (away / reach) ** 2  # of several lines the nearest one is meant
    # blurred across, even a thick line is darkest in its middle
    worth = (seen + ndi.gaussian_filter1d(seen, reach / 6, axis=1, mode="nearest")) / 2
    best, came, n = worth[0], [], len(away)
    for row in worth[1:]:
        # from one point to the next it may move by two pixels, and every change costs something
        options = np.full((5, n), -np.inf)
        for option, turn in zip(options, range(-2, 3), strict=True):
            right, left = max(turn, 0), max(-turn, 0)
            option[right : n - left] = best[left : n - right] - 0.02 * turn**2
        chosen = options.argmax(0)
        came.append(np.arange(n) - chosen + 2)
        best = options.max(0) + row
    way = [int(best.argmax())]
    for back in reversed(came):
        way.append(int(back[way[-1]]))
    way = np.array(way[::-1])
    if (seen[np.arange(len(line)), way] > 0.1).mean() < SHARE:
        return line
    moved = line[:, :2] + ndi.gaussian_filter1d(away[way], 2, mode="nearest")[:, None] * aside
    return np.column_stack([ndi.gaussian_filter1d(moved, 1.5, axis=0, mode="nearest"), line[:, 2]])

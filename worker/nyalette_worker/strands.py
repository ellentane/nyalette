# SPDX-License-Identifier: GPL-3.0-or-later
"""Legs, whiskers and strings: what is so thin that people draw it instead of painting it, as lines."""

import itertools
import math

import numpy as np
from scipy import ndimage as ndi

RING = (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)  # clockwise, from above
STRAIGHT = 40  # degrees; two pieces that meet are one line if it turns by less than this
AHEAD = 9  # pixels that tell where a line is going
CORNER = 6  # and those that tell where it turns
MOST = 400  # nobody draws every hair
WAYS = np.arange(-8, 8.1, 0.5)  # how far to look on both sides of a line, to see how wide it is,
ASIDE = 2  # and how far off its middle can be, if one side is darker than the other
EVEN = 3  # no pen gets wider and narrower faster than in so many pixels
VALLEY = 1.7  # between two lines there is so much less that looks like one


def strands(mask, shortest, sharp=180, most=MOST, check=lambda: None):
    """the lines through something thin, the longest first. Where lines cross, each goes on as straight as it
    can. One that is shorter than `shortest` counts only if it isn't joined to anything. sharp: they end at
    corners that turn by more degrees than this. Each is an array of x and y along its middle, one for every
    pixel. check: called all the time, and may raise to end it"""
    bone = thin(mask)
    check()
    ways, meet = pieces(bone)
    check()
    whole, _ = ndi.label(mask, np.ones((3, 3)))
    found, seen = [], set()
    for line in sorted(joined(ways, meet), key=len, reverse=True):
        check()
        y, x = line[0].round().astype(int)
        alone = whole[y, x] not in seen
        seen.add(whole[y, x])
        if len(line) < shortest and not alone:
            continue
        line = to_the_tips(line, mask)
        soft = ndi.gaussian_filter1d(line, 1.6, axis=0, mode="nearest")
        soft[[0, -1]] = line[[0, -1]]
        found += [part[:, ::-1] for part in between_corners(soft, sharp) if alone or len(part) >= shortest]
    return sorted(found, key=len, reverse=True)[:most]


def ridges(light, sizes):
    """how much every place looks like a part of a thin line that is darker than what is on both sides of it.
    sizes: how wide such lines are"""
    best = np.zeros(light.shape, np.float32)
    for size in sizes:
        orders = (0, 2), (2, 0), (1, 1)
        xx, yy, xy = (size**2 * ndi.gaussian_filter(light, size, order=order) for order in orders)
        half, root = (xx + yy) / 2, np.hypot((xx - yy) / 2, xy)
        best = np.maximum(best, half + root - 1.5 * np.abs(half - root))
    return best


def between(much, far):
    """where something that looks a little like a line is only the gap between two real ones, that are no more
    than so many pixels away on both sides"""
    h, w = much.shape
    pad, gap = np.pad(much, far), np.zeros((h, w), bool)
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        sides = [
            np.maximum.reduce(
                [
                    pad[far + s * k * dy : far + s * k * dy + h, far + s * k * dx : far + s * k * dx + w]
                    for k in range(1, far + 1)
                ]
            )
            for s in (-1, 1)
        ]
        gap |= np.minimum(*sides) > VALLEY * much
    return gap


def traced(much, weak, strong):
    """where such lines are. They go on where they are weak, if they are strong somewhere"""
    pieces, _ = ndi.label(much > weak, np.ones((3, 3)))
    return np.isin(pieces, np.setdiff1d(pieces[much > strong], 0))


def beside(light, line):
    """how light it is across every point of a line, from far on one side to far on the other, and which way
    that is"""
    ahead = np.gradient(line, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-6)
    left = np.stack([-ahead[:, 1], ahead[:, 0]], 1)
    x, y = (line[:, None] + WAYS[:, None] * left[:, None]).transpose(2, 0, 1)
    return ndi.map_coordinates(light, (y, x), order=1, mode="nearest"), left


def across(found):
    """for each of these rows how far off its darkest place is, how wide that is, and how much darker than
    what is on both sides of it"""
    near = np.abs(WAYS) <= ASIDE
    low = found[:, near].min(1)
    dark = near & (found <= (low + 0.1 * (found.max(1) - low))[:, None])
    index, each = np.arange(len(WAYS)), np.arange(len(found))
    middle = ((dark * index).sum(1) / dark.sum(1)).round().astype(int)
    sides = [
        np.where(side, found, -np.inf).max(1) for side in (index <= middle[:, None], index >= middle[:, None])
    ]
    light, low = np.minimum(*sides), found[each, middle]
    much = ((light[:, None] - found) / np.maximum(light - low, 1e-3)[:, None]).clip(0, 1)
    wide = np.zeros(len(found))
    # outwards from the middle, up to where it is half as dark or where the next one begins
    for way in (-1, 1):
        going, last = np.ones(len(found), bool), np.ones(len(found))
        for k in range(1, len(WAYS)):
            at = middle + way * k
            inside = (at >= 0) & (at < len(WAYS))
            here = np.where(inside, much[each, at.clip(0, len(WAYS) - 1)], 0)
            half = ((last - 0.5) / np.maximum(last - here, 1e-3)).clip(0, 1)  # on the way from there to here
            wide += 0.5 * np.where(going, np.where(here > last + 0.05, 0, half), 0)
            going &= (here > 0.5) & (here <= last + 0.05)
            if not going.any():
                break
            last = here
    return WAYS[middle], np.maximum(1.0, wide), light - low


def measured(light, line):
    """a dark line through its darkest places, how wide it is in pixels, and how much darker than what is on
    both sides of it. Along the edge of something dark that is nothing"""
    found, left = beside(light, line)
    (off,), (wide,), (dark,) = across(np.median(found, 0)[None])
    return line + off * left, float(wide), float(dark)


def widths(light, line):
    """the same for every point of a line: where its darkest place is, how wide it is there, and how much
    darker. It gets as smooth as somebody draws who doesn't hesitate"""
    found, left = beside(light, line)
    off, wide, dark = across(ndi.gaussian_filter1d(found, EVEN, axis=0, mode="nearest"))
    line, ends = line + off[:, None] * left, min(len(line) // 4, 2 * EVEN)
    even = ndi.gaussian_filter1d(line, EVEN, axis=0, mode="nearest")
    for k in range(ends):  # but it begins and ends where it did
        for at in (k, -1 - k):
            even[at] += (1 - k / ends) * (line[at] - even[at])
    usual = np.median(wide)  # where another line crosses it, it only seems wider
    wide = ndi.median_filter(wide.clip(0.5 * usual, 1.4 * usual), 4 * EVEN + 1, mode="nearest")
    return even, ndi.gaussian_filter1d(wide, 2 * EVEN, mode="nearest"), dark


def thin(mask):
    """the middle of everything, one pixel wide: Guo and Hall's way to take away one skin after the other"""
    left, before = np.pad(mask, 1).astype(np.uint8), None
    while before != (before := int(left.sum())):
        for under in (False, True):
            n, ne, e, se, s, sw, w, nw = (np.roll(left, (-y, -x), (0, 1)) for y, x in RING)
            parts = (1 - n & (ne | e)) + (1 - e & (se | s)) + (1 - s & (sw | w)) + (1 - w & (nw | n))
            near = np.minimum(
                (nw | n) + (ne | e) + (se | s) + (sw | w), (n | ne) + (e | se) + (s | sw) + (w | nw)
            )
            side = (s | sw | 1 - nw) & w if under else (n | ne | 1 - se) & e
            left &= ~((parts == 1) & (near >= 2) & (near <= 3) & (side == 0)).astype(np.uint8)
    return left[1:-1, 1:-1].astype(bool)


def pieces(bone):
    """the parts of such a middle between ends and crossings, each as rows and columns in their order, and for
    every crossing where it is and which ends meet there: the number of the part, and 0 or 1"""
    crossing = bone & (ndi.convolve(bone.astype(np.int8), np.ones((3, 3), np.int8), mode="constant") > 3)
    number, count = ndi.label(crossing, np.ones((3, 3)))
    left = set(zip(*(v.tolist() for v in np.nonzero(bone & ~crossing)), strict=True))
    beside = {(y, x): [(y + b, x + a) for b, a in RING if (y + b, x + a) in left] for y, x in left}
    ways = []
    for at in sorted(beside, key=lambda at: len(beside[at])):  # those with an end come before the rings
        way = []
        while at in left:
            left.discard(at)
            way.append(at)
            near = [q for q in beside[at] if q in left]
            at = min(near, key=lambda q: abs(q[0] - at[0]) + abs(q[1] - at[1]), default=at)
        if way:
            ways.append(np.array(way))
    ends = {}
    for i, way in enumerate(ways):
        for end in (0, 1):
            y, x = way[-end]
            for k in set(number[max(0, y - 1) : y + 2, max(0, x - 1) : x + 2].flat) - {0}:
                ends.setdefault(int(k), []).append((i, end))
    middle = ndi.center_of_mass(crossing, number, range(1, count + 1)) if count else []
    alone = [np.array([at]) for k, at in enumerate(middle, 1) if k not in ends]  # nothing leads there
    return ways + alone, [(np.array(middle[k - 1]), those) for k, those in ends.items()]


def joined(ways, meet):
    """the parts, put together to lines that go straight on over crossings"""

    def heading(i, end):
        """where a part comes from, seen from the crossing at one of its ends"""
        first = (ways[i] if end == 0 else ways[i][::-1])[: AHEAD + 1]
        return math.atan2(*(first[-1] - first[0]))

    after = {}  # for an end of a part: which one goes on there, with which of its ends, and where they meet
    for at, ends in meet:
        turns = []
        for k, a in enumerate(ends):
            for b in ends[k + 1 :]:
                turn = abs(math.remainder(heading(*a) - heading(*b) - math.pi, 2 * math.pi))
                turns.append((turn, a, b))
        for turn, a, b in sorted(turns):
            if turn < math.radians(STRAIGHT) and a not in after and b not in after and a[0] != b[0]:
                after[a], after[b] = (b, at), (a, at)

    left, lines = set(range(len(ways))), []
    for i in sorted(left, key=lambda i: -len(ways[i])):
        if i not in left:
            continue
        left.discard(i)
        halves = []
        for end in (0, 1):
            here, half = (i, end), []
            while here in after and after[here][0][0] in left:
                (k, side), at = after[here]
                left.discard(k)
                half += [at[None], ways[k][:: 1 - 2 * side]]
                here = k, 1 - side
            halves.append(half)
        before = [part[::-1] for part in reversed(halves[0])]
        lines.append(np.concatenate([*before, ways[i], *halves[1]]).astype(np.float32))
    return lines


def to_the_tips(line, mask):
    """the middle ends a little before the thing does"""
    for _ in range(2):
        line = line[::-1]
        ahead = line[-1] - line[-AHEAD:][0]
        ahead /= max(1e-6, float(np.hypot(*ahead)))
        tip = line[-1] + np.arange(1, AHEAD)[:, None] * ahead
        y, x = tip.round().astype(int).T
        inside = (y >= 0) & (x >= 0) & (y < mask.shape[0]) & (x < mask.shape[1])
        inside[inside] = mask[y[inside], x[inside]]
        line = np.concatenate([line, tip[: len(tip) if inside.all() else int(inside.argmin())]])
    return line


def between_corners(line, sharp):
    """a line in parts that end where it turns by more than this"""
    if len(line) < 4 * CORNER or sharp >= 180:
        return [line]
    (ay, ax), (by, bx) = (
        (line[CORNER:-CORNER] - line[: -2 * CORNER]).T,
        (line[2 * CORNER :] - line[CORNER:-CORNER]).T,
    )
    turn = np.degrees(np.abs(np.arctan2(ay * bx - ax * by, ay * by + ax * bx)))
    corner = (turn > sharp) & (turn == ndi.maximum_filter1d(turn, 2 * CORNER + 1))
    ends = [0, *(np.flatnonzero(corner) + CORNER).tolist(), len(line) - 1]
    return [line[a : b + 1] for a, b in itertools.pairwise(ends) if b > a]

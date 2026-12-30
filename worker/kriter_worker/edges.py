# SPDX-License-Identifier: GPL-3.0-or-later
"""Where exactly a thing in a painting ends. The model that outlines things is only right to within one of
its dots, and that can be ten pixels. The colours know it better: from what is inside for sure and from what
is outside for sure they spread towards each other, as far as they stay the same. What neither side has
reached is a mixture of the two, or a line between them, and that goes with the thing or stays as a whole."""

import math
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi
from scipy import sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

from .find import DOTS, part_of, wider
from .pixels import stretch
from .rims import usual

AROUND = [(y, x) for y in (-1, 0, 1) for x in (-1, 0, 1) if y or x]
WINDOW = [(y, x) for y in range(-2, 3) for x in range(-2, 3)]

# all of 255
SAME = 10  # so much may a colour change from one pixel to the next
ROUGHEST = 24  # and that much more if it is rough there
EVEN = 16  # what is rougher than this on both sides of an edge, like fur on cloth, has no exact edge
SHARP = 40  # where a colour changes so much within three pixels, one thing ends and another begins
LINE = 25  # so much does a line differ from the colours beside it, and from all their mixtures
DRAWN = 10  # and so much, on average, do the pixels of a line that somebody has drawn differ from each other
GOOD = 12  # a pixel that a mixture explains so well needs no better explanation

# A line belongs to the thing if so much of it is inside of the outline. Less than half, because a stub of
# another line that comes along is less bad than a contour that stays behind
PART = 0.4


@dataclass
class Edge:
    """How much of every pixel is the thing, 0 to 1. Of a mixed pixel also the colour of the thing and the one
    of what is behind it"""

    at: tuple[slice, slice]  # where in the picture this is
    share: np.ndarray
    pure: np.ndarray
    behind: np.ndarray  # the same as pure if it isn't known

    def look(self, rgba, rect, k=1):
        """rgba: a part of the full size, in which every pixel here stands for k x k. Returns how its pixels
        look without what is behind the thing, and how much of each the thing is"""
        y, x = (a.start for a in self.at)
        ys, xs = np.arange(rect.y0, rect.y1) // k - y, np.arange(rect.x0, rect.x1) // k - x
        share, own = self.share[np.ix_(ys, xs)], rgba.copy()
        there = np.nonzero((share > 0) & (share < 1))
        here = ys[there[0]], xs[there[1]]
        pure, behind = self.pure[here].astype(np.float32), self.behind[here].astype(np.float32)
        known = (pure != behind).any(1)
        own[there[0][known], there[1][known], :3] = pure[known]
        if k > 1:  # in full size its pixels are less mixed
            much = mixture(rgba[there][:, :3], pure, behind)[0]
            if not known.all():
                much = np.where(known, much, stretch(self.share, k, rect.moved(-x * k, -y * k))[there])
            share[there] = much
        return own, share


class Strip:
    """The pixels near an outline as one long row, so that something large needs little memory. The last one
    stands for all the others"""

    def __init__(self, rgb, zone):
        self.zone, self.last = zone, int(zone.sum())
        number = np.full((zone.shape[0] + 4, zone.shape[1] + 4), self.last, np.int32)
        number[2:-2, 2:-2][zone] = np.arange(self.last)
        self.number, self.wide = number.ravel(), number.shape[1]
        self.place = np.flatnonzero(self.number < self.last)
        self.colour = np.vstack([rgb[zone], np.zeros((1, 3), rgb.dtype)]).astype(np.float32)

    def of(self, mask):
        return np.append(mask[self.zone], False)

    def picture(self, row):
        out = np.zeros(self.zone.shape + row.shape[1:], row.dtype)
        out[self.zone] = row[:-1]
        return out

    def points(self, these):
        return np.stack(np.divmod(self.place[these], self.wide), 1)

    def near(self, these, where):
        """for each of these pixels a row with those around it"""
        return self.number[self.place[these][:, None] + [y * self.wide + x for y, x in where]]

    def spread(self, starts, band, steps):
        """Two sides spread into the band as long as their colour stays the same, and a pixel belongs to the
        one that comes first. So a gap in a line between them hardly matters. Returns which side has each
        pixel (1 or 2, or 0), its colour without noise, and how rough it is there"""
        owner, colour = np.zeros(len(band), np.int8), self.colour.copy()
        rough, fronts = np.zeros(len(band), np.float32), []
        for side, (start, sure) in enumerate(starts, 1):
            front = np.flatnonzero(start)
            front = front[band[self.near(front, AROUND)].any(1)]
            near = self.near(front, WINDOW)
            colour[front], many = mean(self.colour[near], start[near])
            apart = ((self.colour[near] - colour[front, None]) ** 2).sum(2)
            rough[front] = (2 * np.sqrt((apart * sure[near]).sum(1) / sure[near].sum(1))).clip(0, ROUGHEST)
            owner[front] = side
            fronts.append(front)
        for _ in range(steps):
            for i, front in enumerate(fronts):
                new = np.zeros(len(band), bool)
                new[self.near(front, AROUND)] = True
                front = np.flatnonzero(new & band & (owner == 0))
                near = self.near(front, AROUND)
                its = owner[near] == i + 1
                beside, many = mean(colour[near], its)
                grain = (rough[near] * its).sum(1) / many
                same = np.linalg.norm(self.colour[front] - beside, axis=1) < SAME + grain
                front = fronts[i] = front[same]
                owner[front], rough[front] = i + 1, grain[same]
                colour[front] = 0.9 * beside[same] + 0.1 * self.colour[front]
            if not any(map(len, fronts)):
                break
        return owner, colour, rough


def exact(rgba, mask):
    """rgba: a painted layer. mask: about where the thing is on it"""
    dot = max(mask.shape) / DOTS
    reach = max(2, math.ceil(1.5 * dot))  # farther away than this the outline is right
    size = math.ceil(6 * dot)  # so far something goes on that isn't just a line
    at = part_of(mask, max(reach + size, 4))  # a soft edge is 3 pixels wide
    rgb, there = rgba[at][..., :3], rgba[at][..., 3] > 0
    its = mask[at] & there
    inside, outside = there & ~wider(there & ~its, reach), there & ~wider(its, reach)
    band = there & ~inside & ~outside
    strip = Strip(rgb, there & wider(band, 3))
    even = surfaces(rgb, size)
    sides = [
        (strip.of(starts(rgb, side, strip.zone, size, even)), strip.of(side)) for side in (inside, outside)
    ]
    row = strip.of(band)
    owner, colour, grain = strip.spread(sides, row, 12 * reach)
    clear = evenness(strip, owner, grain, 4 * reach + 1)

    share, pure, behind = (owner == 1).astype(np.float32), strip.colour.copy(), strip.colour.copy()
    rest, line = np.flatnonzero(row & (owner == 0)), np.zeros(len(row), bool)
    if len(rest):
        what = Between(strip, rest, owner, colour, [x[rest] for x in clear], reach)
        by_colour = strip.of(inside) | (owner == 1)
        belongs, line = lines(strip, rest[what.is_line], its, by_colour, clear, reach)
        share[rest], pure[rest], behind[rest] = what.shares(belongs)

    everywhere = inside.astype(np.float32)
    everywhere[band] = share[row]
    # an outline can be too wide by a dot, which is much for a small thing
    core = its & ~wider(~its, round(dot))
    as_outlined = Edge(at, ndi.gaussian_filter(its.astype(np.float32), 0.7), rgb, rgb)
    if (everywhere > 0.5).sum() < max(core.sum(), 1) / 2:  # that can't be what was meant
        return as_outlined
    everywhere[made_up(strip, everywhere > 0.5)] = 1
    vague = strip.picture(~clear[0] & ~clear[1]) | less_to_see(
        strip, its, everywhere > 0.5, strip.picture(line)
    )
    soft = ndi.gaussian_filter(np.where(vague, its, everywhere > 0.5).astype(np.float32), 0.7)
    vague = band & wider(vague, 1)
    everywhere[vague] = soft[vague]
    if not everywhere.any():
        return as_outlined
    colours = [rgb.copy(), rgb.copy()]
    for picture, one in zip(colours, (pure, behind), strict=True):
        picture[strip.zone] = one[:-1].round().clip(0, 255)
        picture[vague] = rgb[vague]
    return Edge(at, everywhere, *colours)


def mean(colours, which):
    """of some of the pixels in each row, and how many those are"""
    many = np.maximum(which.sum(1), 1)
    return (colours * which[..., None]).sum(1) / many[:, None], many


def surfaces(rgb, size):
    """where nothing ends all of a sudden, except for what is as narrow as a line"""
    most, least = (f(rgb, (3, 3, 1)).astype(np.int16) for f in (ndi.maximum_filter, ndi.minimum_filter))
    calm = (most - least).max(-1) < SHARP
    number, many = ndi.label(calm)
    deep = ndi.distance_transform_cdt(calm, "chessboard") > size / 3
    wide = np.bincount(number[deep], minlength=many + 1) > 0
    return wide[number]


def starts(rgb, side, zone, size, even):
    """the pixels of a side in this zone from which it may spread: those of surfaces, not of lines"""
    out = usual(rgb, side & zone, size)
    out &= even | usual(rgb, side & wider(zone, size), size)
    # and a surface that is nowhere usual goes on in nearly all directions
    ys, xs = np.nonzero(side & zone & ~out)
    steps = np.linspace(-size, size, 9).round().astype(int)
    far_ys, far_xs = ys[:, None] + steps.repeat(9), xs[:, None] + np.tile(steps, 9)
    there = (far_ys >= 0) & (far_xs >= 0) & (far_ys < side.shape[0]) & (far_xs < side.shape[1])
    far_ys, far_xs = far_ys * there, far_xs * there
    there &= side[far_ys, far_xs]
    alike = np.linalg.norm(rgb[far_ys, far_xs].astype(np.float32) - rgb[ys, xs][:, None], axis=2) < LINE
    out[ys, xs] = (alike & there).sum(1) > 0.8 * there.sum(1)
    return out


def evenness(strip, owner, grain, size):
    """for each side: has it an even colour here, one that can tell where it ends? If neither has, both are
    False, and if nothing is known, both are True"""
    even, uneven = [], []
    for side in (1, 2):
        its = owner == side
        all, good = (
            ndi.uniform_filter(strip.picture(x.astype(np.float32)), size) for x in (its, its & (grain < EVEN))
        )
        even.append(strip.of(good > 0.5 * all + 1e-6))
        uneven.append(strip.of(all - good > 0.5 * all + 1e-6))
    unknown = ~uneven[0] & ~uneven[1]
    return even[0] | unknown, even[1] | unknown


def visible(strip, inside, number, many):
    """For each numbered part: how well can the edge between inside and outside be seen beside it? None at all
    is -1"""
    inside, number = strip.of(inside), strip.of(number)
    beside = strip.near(slice(None), [(0, 1), (0, -1), (1, 0), (-1, 0)])
    edge = np.flatnonzero(((inside[beside] != inside[:-1, None]) & (beside < strip.last)).any(1))
    part = number[strip.near(edge, [(0, 0), *AROUND])].max(1)
    edge, part = edge[part > 0], part[part > 0]
    near = strip.near(edge, WINDOW)
    one, other = (mean(strip.colour[near], (inside[near] == x) & (near < strip.last))[0] for x in (0, 1))
    much = np.bincount(part, np.linalg.norm(one - other, axis=1), many + 1)
    size = np.bincount(part, minlength=many + 1)
    return np.where(size > 0, much / np.maximum(size, 1), -1)


def made_up(strip, now):
    """which gaps in the thing are none, because no edge can be seen around them"""
    number, many = ndi.label(~now)
    seen = visible(strip, now, number, many)
    gone = (seen >= 0) & (seen < LINE)
    gone[np.concatenate([number[0], number[-1], number[:, 0], number[:, -1]])] = False
    return gone[number]


def less_to_see(strip, was, now, line):
    """Where has the edge of the outline moved to a place at which less of an edge can be seen? For lines that
    says nothing, they have two. And what isn't beside its old place is only a speck"""
    number, many = ndi.label(was != now)
    old, new = (visible(strip, x, number, many) for x in (was, now))
    lines = np.bincount(number[line], minlength=many + 1) > 0.5 * np.bincount(number.ravel())
    back = (old < 0) | (new >= 0) & (new < old) & ~lines
    back[0] = False
    return back[number]


class Between:
    """The pixels that neither side has reached. Each is a mixture of the two sides, or of one of them and a
    line, or it is the line"""

    def __init__(self, strip, rest, owner, colour, clear, reach):
        self.own, near = strip.colour[rest], strip.near(rest, WINDOW)
        (far_a, a), (far_b, b) = (nearest(strip, rest, owner == side, colour, 2 * reach) for side in (1, 2))
        in_a, in_b, beside_a, beside_b = far_a < np.inf, far_b < np.inf, far_a < 3, far_b < 3
        self.a, self.b = np.where(in_a[:, None], a, b), np.where(in_b[:, None], b, a)

        # the line has the colour nearby that is least like those beside the pixel and all their mixtures
        sides = np.where(beside_a[:, None], self.a, self.b), np.where(beside_b[:, None], self.b, self.a)
        free = np.zeros(strip.last + 1, bool)
        free[rest] = True
        unlike = np.where(free[near], mixture(strip.colour[near], *(x[:, None] for x in sides))[1], -1)
        self.where = near[np.arange(len(rest)), unlike.argmax(1)]
        alone = ~in_a & ~in_b
        self.where[alone] = rest[alone]
        self.line, line = strip.colour[self.where], alone | (unlike.max(1) > LINE)

        pairs = (self.a, self.b), (self.a, self.line), (self.b, self.line)
        of_both, of_a, of_b = (mixture(self.own, *x) for x in pairs)
        # a soft edge gets less and less like a side the farther it is from it
        far = np.where(in_a & in_b, far_a + far_b, 1)
        steady = in_a & in_b & ((far <= 3) | (np.abs(of_both[0] - far_b / far) < 0.35))
        # and beside something as rough as fur everything is a mixture of something
        steady &= (beside_a | clear[1]) & (beside_b | clear[0])
        # if a pixel could be a mixture with either side, it is one with the nearer
        off = np.array(
            [
                np.where(steady, np.where(of_both[1] < GOOD, of_both[1] / 4, of_both[1]), np.inf),
                np.where(beside_a & line, of_a[1] + far_a, np.inf),
                np.where(beside_b & line, of_b[1] + far_b, np.inf),
                np.where(line, np.linalg.norm(self.own - self.line, axis=1), np.inf),
            ]
        )
        # where nothing fits, a side has stopped, or there is none: it goes with the pixels beside it
        unclear = np.isinf(off.min(0))
        self.kind = np.where(unclear, 3, off.argmin(0))
        self.where[unclear] = rest[unclear]
        self.much = np.choose(self.kind, [of_both[0], of_a[0], of_b[0], np.zeros(len(rest))])
        self.is_line = (self.kind > 0) & (self.much < 0.5)

    def shares(self, belongs):
        """how much of each pixel is the thing, its colour and the other one. belongs: which lines are its"""
        its, much = belongs[self.where], self.much
        share = np.choose(self.kind, [much, np.where(its, 1, much), np.where(its, 1 - much, 0), its])
        pure = np.where((self.kind == 2)[:, None], self.line, self.a)
        return share, pure, np.where((self.kind == 1)[:, None], self.line, self.b)


def nearest(strip, these, side, colour, most):
    """how far each of these pixels is from a side, and the colour of that side there"""
    edge = np.zeros(len(side), bool)
    edge[strip.near(these, AROUND)] = True
    edge = np.flatnonzero(edge & side)
    if not len(edge):
        return np.full(len(these), np.inf), np.zeros((len(these), 3), np.float32)
    far, which = cKDTree(strip.points(edge)).query(strip.points(these), distance_upper_bound=most)
    return far, colour[np.append(edge, strip.last)[which]]


def mixture(colour, one, other):
    """how much of one colour and not of the other is in a mixture, and how far the best mixture is from it"""
    axis = one - other
    much = (((colour - other) * axis).sum(-1) / np.maximum((axis**2).sum(-1), 1)).clip(0, 1)
    return much, np.linalg.norm(colour - other - much[..., None] * axis, axis=-1)


def lines(strip, pixels, its, inside, clear, reach):
    """Which lines belong to the thing, and which are drawn ones? One goes with it as a whole or not at all:
    an outline that wavers doesn't cut it. But where it leaves the thing, like the ground under a house, it
    is another one"""
    number, out, line = np.full(strip.last + 1, -1), strip.of(its), np.zeros(strip.last + 1, bool)
    number[pixels] = np.arange(len(pixels))
    if not len(pixels):
        return out, line
    near = strip.near(pixels, [(0, 1), (1, -1), (1, 0), (1, 1)])
    alike = np.linalg.norm(strip.colour[near] - strip.colour[pixels, None], axis=2) < 40
    one, other = np.nonzero((number[near] >= 0) & alike)
    links = np.ones(len(one), bool), (one, number[near[one, other]])
    _, piece = csgraph.connected_components(sparse.coo_matrix(links, (len(pixels),) * 2), directed=False)
    all = np.bincount(piece)
    belongs = np.bincount(piece, out[pixels]) / all > PART

    # if only one side has an even colour, everything that isn't like it is the other side, except for a line
    # that somebody has drawn: it is long, for its width as well, and of one colour
    edge = (number[strip.near(pixels, [(0, 1), (0, -1), (1, 0), (-1, 0)])] < 0).any(1)
    usual_one = np.stack([np.bincount(piece, x) for x in strip.colour[pixels].T], 1) / all[:, None]
    apart = np.linalg.norm(strip.colour[pixels] - usual_one[piece], axis=1)
    long = np.bincount(piece, edge) / 2  # and all / long is how wide it is
    drawn = (np.bincount(piece, apart) / all < DRAWN) & (long**2 > 8 * all)
    for i, answer in ((0, False), (1, True)):
        other = np.bincount(piece, (clear[i] & ~clear[1 - i])[pixels]) / all > 0.5
        belongs = np.where(other & ~drawn, answer, belongs)

    flags = np.zeros((2, strip.last + 1), np.float32)
    flags[0, pixels], flags[1, pixels] = 1, edge
    much, border = (ndi.uniform_filter(strip.picture(x), 4 * reach + 1) for x in flags)
    width = 2 * much / np.maximum(border, 1e-6)
    far = ndi.distance_transform_cdt(~strip.picture(inside), "chessboard")
    close = (far <= width + 1) & wider(its, round(reach / 1.5)) | its
    out[pixels] = belongs[piece] & strip.of(close)[pixels]
    line[pixels] = drawn[piece]
    return out, line

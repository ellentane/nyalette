# SPDX-License-Identifier: GPL-3.0-or-later
"""A hand that paints: it is always somewhere, and sets the next stroke beside the last one.

People who paint fast make about fifty strokes a minute. The next one starts only a few hundredths of the
picture away from the last, runs almost the same way and mostly has the same colour. They stay with one place
until it is good enough, and only then go to another one. The numbers are in docs/speedpaint.md of Nyalette's
laboratory.
"""

import itertools
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

BEND = 0.22  # a stroke turns by no more than this, as an angle, on a third of its width
ACROSS = np.array([-0.35, 0.0, 0.35])  # where to look across a stroke, in widths

# how wide Krita's brushes really paint, as parts of their size: strokes that run up and down, and sideways
WIDE = {
    "bristles": (0.92, 0.81),
    "flat": (0.99, 0.36),
    "air": (0.8, 0.8),
    "rake": (0.86, 0.86),
    "wash": (0.6, 0.97),
    "fringe": (0.9, 0.9),
}
# and the pen: for each pressure how wide it is. The other brushes let the paper through when pressed lightly
PEN = (
    (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1),
    (0.06, 0.07, 0.11, 0.2, 0.35, 0.55, 0.74, 0.88, 0.95, 0.98),
)

LINEAR = np.arange(256, dtype=np.float32) / 255
LINEAR = np.where(LINEAR <= 0.04045, LINEAR / 12.92, ((LINEAR + 0.055) / 1.055) ** 2.4).astype(np.float32)
CONES = np.float32([[0.41222, 0.53633, 0.05145], [0.2119, 0.6807, 0.1074], [0.0883, 0.28172, 0.62998]])
OPPOSED = np.float32([[0.21045, 0.79362, -0.00407], [1.978, -2.42859, 0.45059], [0.0259, 0.78277, -0.80868]])


def seen(rgb):
    """colours as people see them (OKLab, times 100): equal distances look equally different"""
    return np.cbrt(LINEAR[rgb] @ CONES.T) @ OPPOSED.T * 100


def bytes_of(rgb):
    return np.asarray(rgb).round().clip(0, 255).astype(np.uint8)


@dataclass(frozen=True)
class Way:
    """how somebody uses a brush. Lengths are in widths of the brush, colours in the units of seen()"""

    brush: str
    opacity: float = 1.0
    short: float = 1.0  # no stroke is shorter than this
    even: float = 2.0  # up to here a stroke goes on over small differences in colour
    long: float = 6.0  # and none is longer than this
    like: float = 9.0  # a stroke ends where the picture's colour differs by more than this from its own
    keep: float = 3.0  # paint of another colour is taken only for more than this
    reach: float = 3.0  # how far the hand looks for the next place before it goes somewhere else
    turn: float = 0.15  # how often it comes back the other way, like somebody who fills an area
    rough: float = 1.2  # how much a colour differs by chance, of 255
    thin: tuple = (0.35, 0.08)  # the part of a stroke in which the pressure grows, and that in which it ends
    taper: float = 0.4  # how much less the hand presses at the very ends
    slim: bool = False  # looks to the side for the best place, which keeps it on thin lines
    cover: float = 0.92  # how much of what is below is gone after one stroke

    def wide(self, along, press=1.0):
        """how wide it paints, as a part of its size, in a direction and with a pressure"""
        up, side = WIDE.get(self.brush, (0.98, 0.98))
        return (side + (up - side) * np.abs(np.sin(along))) * (np.clip(press - 0.42, 0, 0.4) / 0.4) ** 0.4

    def size(self, points):
        """the size to paint a stroke of width 1 with. A flat brush paints thin lines sideways, and a person
        would turn it, but not as far as to make them all the same"""
        x, y = points[-1] - points[0]
        return 1 / float(self.wide(math.atan2(y, x))) ** 0.7


class Area:
    """a part of the picture and what it should become. All fields have the same size, and `width` is that of
    the brush in their pixels"""

    def __init__(
        self, paint, goal, now, angle, may, off, width, rect, step, size, bare=None, rim=None, room=None
    ):
        """rect: where it is in the picture of this size, which is `step` times smaller than the drawing"""
        self.bare = np.zeros(may.shape, bool) if bare is None else bare  # where the paper is to stay empty
        self.rim = rim  # where the middle of the brush may be, so that its rim keeps to one side of that edge
        self.room = room  # for the pen, how far away that edge is: on something thin it never paints wider
        self.paint = paint  # the colours that it should have: red green blue, not rounded
        self.goal = goal  # the same as people see them
        self.angle = angle  # which way the forms run
        self.may = self.all = may  # 0: hands off, 1: paint this. In between: a stroke may run on there
        self.off = off  # a difference up to this is good enough
        self.width = width
        self.rect, self.step, self.size = rect, step, size
        self.corner = np.array(rect[:2], float)
        self.anyway = False  # paint here even where it makes nothing better, like a first shape
        self.h, self.w = may.shape
        self.blur = max(1, round(width * (0.6 if rim is None else 1.2)))
        self.compare(now)

    def compare(self, now=None):
        """what is wrong, everywhere. now: what is there, as people see it"""
        self.now = self.now if now is None else now
        self.wrong = np.linalg.norm(self.goal - self.now, axis=2)
        self.pull = self._pull((slice(None), slice(None)))

    def dim(self, k):
        """darker than it should be: the light comes later"""
        self.paint = np.where(self.bare[..., None], self.paint, self.paint * k)
        self.goal = seen(bytes_of(self.paint))
        self.compare()

    def everywhere(self):
        """a first shape has to be painted as a whole, no matter what is below"""
        self.anyway = True
        self.wrong = np.where(self.bare, self.wrong, np.maximum(self.wrong, self.off + 4))
        self.pull = self._pull((slice(None), slice(None)))

    def only(self, where):
        """nothing but a part of it"""
        self.may = self.all * where
        self.pull = self._pull((slice(None), slice(None)))

    @property
    def missing(self):
        """how many squares, as wide as the brush, are still wrong"""
        return float((self.pull > 0.8).sum()) / self.width**2

    def window(self, x0, y0, x1, y1):
        return slice(max(0, int(y0)), min(self.h, int(y1) + 1)), slice(
            max(0, int(x0)), min(self.w, int(x1) + 1)
        )

    def changed(self, points, widths, colour, cover):
        """notes what a stroke has done. widths: how wide it is at each point"""
        more = float(widths.max()) / 2 + 1
        at = self.window(*(points.min(0) - more), *(points.max(0) + more))
        h, w = at[0].stop - at[0].start, at[1].stop - at[1].start
        if h <= 0 or w <= 0:
            return
        image = Image.new("L", (w, h))
        pen = ImageDraw.Draw(image)
        dots = (points - [at[1].start, at[0].start]).tolist()
        for i, ((x0, y0), (x1, y1)) in enumerate(itertools.pairwise(dots)):
            r = (widths[i] + widths[i + 1]) / 4
            pen.line((x0, y0, x1, y1), 255, max(1, round(2 * r)))
            pen.ellipse((x1 - r, y1 - r, x1 + r, y1 + r), 255)
        on = np.asarray(image) > 0
        now = self.now[at]
        now[on] += (colour - now[on]) * cover
        wrong = np.linalg.norm(self.goal[at][on] - now[on], axis=1)
        if self.anyway:  # once is enough for a first shape: what isn't right yet is for the strokes over it
            wrong = np.minimum(wrong, self.off[at][on])
        self.wrong[at][on] = wrong
        b = self.blur
        near = self.window(at[1].start - b, at[0].start - b, at[1].stop + b, at[0].stop + b)
        self.pull[near] = self._pull(near)

    def _pull(self, at):
        """how much each place calls for a stroke: what is wrong around it, and more than good enough"""
        b, inner, wide = 2 * self.blur, [], []
        for s, n in zip(at, (self.h, self.w), strict=True):
            start, stop, _ = s.indices(n)
            wide.append(slice(max(0, start - b), min(n, stop + b)))
            inner.append(slice(start - wide[-1].start, stop - wide[-1].start))
        wide = tuple(wide)
        inner = tuple(inner)
        much = (self.wrong[wide] - self.off[wide]).clip(0) * self.may[wide]
        if self.rim is None:
            return ndi.uniform_filter(much, self.blur, mode="constant")[inner] * (self.may[at] > 0)
        bare = self.bare[
            wide
        ]  # what is wrong on the other side of the edge is no reason to paint on this one
        sides = [ndi.uniform_filter(much * side, self.blur, mode="constant")[inner] for side in (bare, ~bare)]
        return np.where(bare[inner], *sides) * (self.may[at] > 0) * self.rim[at]

    def over(self, x, y):
        """is this place beyond the edge of the whole picture?"""
        x, y = x + self.corner[0], y + self.corner[1]
        return not (0 <= x < self.size[0] and 0 <= y < self.size[1])

    def leave(self, x, y, r):
        """this place is as good as this brush can make it"""
        at = self.window(x - r, y - r, x + r, y + r)
        self.may = self.may.copy() if self.may is self.all else self.may
        self.may[at] = 0
        self.pull[at] = 0


def in_order(planned, at):
    """strokes the way a hand makes them: the next one begins close to where the last one has ended, and
    rather goes on in the same direction. planned: the points and the colour of each. at: where the hand is"""
    if not planned:
        return
    ends = np.array([line[[0, -1]] for line, _ in planned])
    way = ends[:, 1] - ends[:, 0]
    way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-6)
    left, heading = np.ones(len(planned), bool), np.zeros(2)
    while left.any():
        far = np.linalg.norm(ends - at, axis=2) * (1.25 - 0.25 * np.outer(way @ heading, (1, -1)))
        far[~left] = np.inf
        i, end = divmod(int(far.argmin()), 2)
        line, colour = planned[i]
        left[i], heading, at = False, way[i] * (1 - 2 * end), ends[i, 1 - end]
        yield line[:: 1 - 2 * end], colour


class Hand:
    seen = staticmethod(seen)  # how it tells colours apart

    def __init__(self, chance):
        self.chance = chance
        self.at = None  # where it is, in pixels of the drawing
        self.heading = None  # which way the last stroke went
        self.colour = None  # the paint on the brush: red green blue, and as people see it

    def paint(self, area, way, most, floor=0.8):
        """the strokes that an area still needs, one after the other: x, y and pressure of their points, how
        large the brush is, and the colour, or None for the eraser. Everything is in pixels of the drawing"""
        r = max(3, round(way.reach * area.width))
        y, x = np.mgrid[-r : r + 1, -r : r + 1]
        near = np.exp(-(x * x + y * y) / (2 * (r / 2) ** 2)).astype(np.float32)
        at = None if self.at is None else np.array(self.at) / area.step - area.corner
        made = failed = 0
        while made < most and failed < 60 + most // 2:
            spot = self._beside(area, at, near, r, floor) if at is not None else None
            if spot is None:
                spot = self._elsewhere(area, at, floor)
                self.heading = None
                if spot is None:
                    return
            points, colour = self._stroke(area, way, *spot)
            if points is None:
                area.leave(*spot, area.width * 0.4)
                failed += 1
                continue
            made += 1
            back = self.chance.random() < way.turn
            at = points[-1] if back else points[0]
            self.at, self.heading = (at + area.corner) * area.step, points[-1] - points[0]
            size = way.size(points) * self.chance.uniform(0.88, 1.1)
            sway = 0 if area.room is not None else 0.05  # on something thin it is steady
            line = self.pressed(points[::-1] if back else points, way, sway * area.width)
            ahead = np.gradient(line[:, :2], axis=0)
            widths = area.width * size * way.wide(np.arctan2(ahead[:, 1], ahead[:, 0]), line[:, 2])
            if area.room is not None:  # the hand presses less where a stem gets thinner
                x, y = (line[:, k].astype(int).clip(0, n - 1) for k, n in enumerate((area.w, area.h)))
                widths = (2 * area.room[y, x] - 0.7).clip(0, area.width * size)
                line[:, 2] = np.interp(widths / (area.width * size), PEN[1], PEN[0])
            area.changed(line[:, :2], widths, self.colour[1], way.cover * way.opacity)
            line[:, :2] = (line[:, :2] + area.corner + 0.5) * area.step
            yield line, area.width * area.step * size, None if area.bare[spot[1], spot[0]] else colour

    def follow(self, area, way, planned):
        """the same for strokes that have been worked out already, see many.py. planned: the points of each,
        from the middle of the area's pixels, and its colour"""
        at = np.zeros(2) if self.at is None else np.array(self.at) / area.step - area.corner
        for points, colour in in_order(planned, at):
            line = self.pressed(points, way, 0.04 * area.width)
            line[:, :2] = (line[:, :2] + area.corner) * area.step
            self.at = (points[-1] + area.corner) * area.step
            yield line, area.width * area.step * way.size(points) * self.chance.uniform(0.9, 1.1), colour

    def _beside(self, area, at, near, r, floor):
        """the best place close to the last stroke, if there is one worth the while"""
        x, y = int(at[0]), int(at[1])
        rows, columns = area.window(x - r, y - r, x + r, y + r)
        if rows.start >= rows.stop or columns.start >= columns.stop:
            return None
        part = near[rows.start - y + r : rows.stop - y + r, columns.start - x + r : columns.stop - x + r]
        pull = area.pull[rows, columns] * part
        if self.colour is not None:  # what the paint on the brush is good for comes first
            other = area.goal[rows, columns] - self.colour[1]
            pull = pull * (0.35 + 0.65 / (1 + (other * other).sum(2) / 60))
        best = int(pull.argmax())
        if pull.flat[best] < floor * 0.3:
            return None
        dy, dx = divmod(best, pull.shape[1])
        return columns.start + dx, rows.start + dy

    def _elsewhere(self, area, at, floor):
        """the place where the most is still missing, rather a near one than a far one"""
        k = max(1, round(area.width))
        h, w = area.h // k, area.w // k
        if not h or not w:
            best = int(area.pull.argmax())
            return divmod(best, area.w)[::-1] if area.pull.flat[best] >= floor else None
        cells = area.pull[: h * k, : w * k].reshape(h, k, w, k)
        much = ndi.uniform_filter(cells.mean((1, 3)), 3, mode="constant")
        much[cells.max((1, 3)) < floor] = 0
        if at is not None:
            y, x = np.mgrid[:h, :w]
            away = np.hypot(x * k - at[0], y * k - at[1]) / math.hypot(area.w, area.h)
            much = much * np.exp(-1.5 * away)
        best = int(much.argmax())
        if much.flat[best] <= 0:
            return None
        row, column = divmod(best, w)
        dy, dx = divmod(int(cells[row, :, column].argmax()), k)
        return column * k + dx, row * k + dy

    def _stroke(self, area, way, x, y):
        """a stroke through a place, along the forms, as long as it does good. None if there is none. It
        doesn't cross the edge between the empty paper and what stands on it"""
        step = max(1.0, area.width / 3)
        mine, bare = area.goal[y, x], area.bare[y, x]
        if not bare and self.colour is not None and np.linalg.norm(self.colour[1] - mine) < way.keep:
            mine = self.colour[1]
        ends = [self._walk(area, way, x, y, sign, mine.tolist(), step) for sign in (0.0, math.pi)]
        points = np.array([*reversed(ends[1]), (x, y), *ends[0]], float)
        dab = len(points) < max(3, 1 + way.short * area.width / step)
        if dab:
            if area.wrong[y, x] < 3 * area.off[y, x] + 3:
                return None, None
            points = self._dab(area, x, y)  # a small light, or a small shadow
        ahead = np.gradient(points, axis=0)
        ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-6)
        beside = np.stack([-ahead[:, 1], ahead[:, 0]], 1)[:, None]
        lanes = points[:, None] + ACROSS[:, None] * area.width * beside
        ix = lanes[..., 0].astype(int).clip(0, area.w - 1)
        iy = lanes[..., 1].astype(int).clip(0, area.h - 1)
        weight = area.may[iy, ix] + 1e-3
        if area.room is not None:  # the pen doesn't get over the edge
            weight = np.where(area.bare[iy, ix] == bare, weight, 1e-6)
        if dab or bare:
            colour = area.paint[y, x]
        else:  # nothing of the paper gets into it
            mix = np.where(area.bare[iy, ix], 1e-6, weight)[..., None]
            colour = (area.paint[iy, ix] * mix).sum((0, 1)) / mix.sum()
        lab = self.seen(bytes_of(colour))
        if bare:
            pass
        elif self.colour is not None and np.linalg.norm(self.colour[1] - lab) < way.keep:
            colour, lab = self.colour
        else:
            colour = colour + self.chance.normal(0, way.rough) + self.chance.normal(0, way.rough / 2, 3)
            lab = self.seen(bytes_of(colour))
        if not area.anyway:
            better = area.wrong[iy, ix] - np.linalg.norm(area.goal[iy, ix] - lab, axis=2)
            if (better * weight).sum() / weight.sum() < 0.5:
                return None, None
        self.colour = colour, lab
        if self.heading is not None and (points[-1] - points[0]) @ self.heading < 0:
            points = points[::-1]  # the next stroke goes the same way as the last one
        return points, colour

    @staticmethod
    def _dab(area, x, y):
        """a short stroke. To each side it gets longer if that does good there too"""
        a, middle = float(area.angle[y, x]), np.array([x, y], float)
        ends = []
        for side in (-1, 1):
            end = middle
            for far in (0.3, 0.55):
                there = middle + side * far * area.width * np.array([math.cos(a), math.sin(a)])
                ix, iy = int(there[0].clip(0, area.w - 1)), int(there[1].clip(0, area.h - 1))
                good = area.wrong[iy, ix] - np.linalg.norm(area.goal[iy, ix] - area.goal[y, x])
                if area.may[iy, ix] <= 0 or area.bare[iy, ix] != area.bare[y, x] or (far > 0.3 and good <= 0):
                    break
                end = there
            ends.append(end)
        return np.array([ends[0], middle, ends[1]])

    def _walk(self, area, way, x, y, a, colour, step):
        """from a place along the forms: the points of half a stroke. a: the direction, or the opposite one"""
        goal, now, may, angle, h, w = area.goal, area.now, area.may, area.angle, area.h, area.w
        paper, bare, rim = area.bare, area.bare[y, x], area.rim
        limit, far, even = way.like**2, (2.2 * way.like) ** 2, int(way.even * area.width / step / 2)
        px, py, a = float(x), float(y), float(angle[y, x]) + a
        points, bad = [], 0
        for i in range(max(1, int(way.long * area.width / step / 2))):
            b = float(angle[int(py), int(px)])
            b += math.pi * round((a - b) / math.pi)  # an angle and its opposite are the same direction
            if abs(b - a) > 0.9:
                break
            a += min(BEND, max(-BEND, b - a))
            px, py = px + step * math.cos(a), py + step * math.sin(a)
            if way.slim:
                px, py = self._aside(goal, px, py, a, colour, h, w)
            if rim is not None:
                px, py = self._back(rim, px, py, a, area.width, h, w)
            ix, iy = math.floor(px), math.floor(py)
            if not (0 <= ix < w and 0 <= iy < h):
                if area.over(px, py):  # nobody stops at the edge of the picture
                    points += [(px + k * step * math.cos(a), py + k * step * math.sin(a)) for k in range(3)]
                break
            if may[iy, ix] <= 0 or (rim is not None and (paper[iy, ix] != bare or not rim[iy, ix])):
                break
            want = goal[iy, ix].tolist()
            off = sum((p - q) ** 2 for p, q in zip(want, colour, strict=True))
            if off > (limit if i >= even else far):
                break
            there = sum((p - q) ** 2 for p, q in zip(want, now[iy, ix].tolist(), strict=True))
            if not area.anyway and off > there + 4:
                bad += 1  # here it would only spoil something
                if bad > 2:
                    return points[:-2]
            points.append((px, py))
        return points

    @staticmethod
    def _back(rim, x, y, a, width, h, w):
        """back to where the brush may go, if that is close by: so it follows an edge, or a thin stem"""
        for far in range(max(2, round(0.3 * width)) + 1):
            for s in (far, -far):
                qx, qy = x - s * math.sin(a), y + s * math.cos(a)
                ix, iy = int(qx), int(qy)
                if 0 <= ix < w and 0 <= iy < h and rim[iy, ix]:
                    return qx, qy
        return x, y

    @staticmethod
    def _aside(goal, x, y, a, colour, h, w):
        """a little to the side, if the colour fits better there"""
        best, where = None, (x, y)
        for s in (0.0, -0.7, 0.7):
            qx, qy = x - s * math.sin(a), y + s * math.cos(a)
            ix, iy = int(qx), int(qy)
            if 0 <= ix < w and 0 <= iy < h:
                off = sum((p - q) ** 2 for p, q in zip(goal[iy, ix].tolist(), colour, strict=True))
                off += 1.0 if s else 0.0
                if best is None or off < best:
                    best, where = off, (qx, qy)
        return where

    def pressed(self, points, way, sway):
        """as a hand draws it: a little unsteady, with few points, and lighter at the ends"""
        n = len(points)
        t = np.linspace(0, 1, max(4, min(n, 16)))
        soft = ndi.uniform_filter1d(points, 3, axis=0, mode="nearest")
        sway = self.chance.normal(0, sway, (3, 2))
        line = [
            np.interp(t * (n - 1), np.arange(n), soft[:, k]) + np.interp(t, (0, 0.5, 1), sway[:, k])
            for k in (0, 1)
        ]
        on, off = way.thin
        light = np.maximum(1 - t / on, 0) + np.maximum(1 - (1 - t) / off, 0)
        press = (1 - way.taper * light.clip(0, 1)) * self.chance.uniform(0.9, 1.0)
        return np.column_stack([*line, press.clip(0.08, 1)])

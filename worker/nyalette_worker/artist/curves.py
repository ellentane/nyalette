# SPDX-License-Identifier: GPL-3.0-or-later
"""Strokes of a pencil as curves: the sweep of a hand through a few points, and where exactly the edge
lies that a stroke means."""

import itertools

import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from scipy.spatial import cKDTree


def length(p):
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


def even(p, step):
    """the same way with a point every `step` pixels"""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    p, s = p[np.r_[True, np.diff(s) > 1e-6]], s[np.r_[True, np.diff(s) > 1e-6]]
    t = np.linspace(0, s[-1], max(3, round(s[-1] / step) + 1))
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1)


def soft(a, sigma):
    """smoothed along the first axis; both ends stay where they are"""
    n = min(len(a) - 1, int(4 * sigma) + 1)
    if sigma < 0.3 or n < 2:
        return a
    before, after = 2 * a[:1] - a[n:0:-1], 2 * a[-1:] - a[-2 : -n - 2 : -1]
    return ndi.gaussian_filter1d(np.concatenate([before, a, after]), sigma, axis=0)[n:-n]


def through(p, how, step):
    """the sweep of a hand through the points that Claude gave"""
    if how == "corners" or len(p) < 3:
        return even(p, step)
    ends = [2 * p[:1] - p[1:2]], [2 * p[-1:] - p[-2:-1]]
    q = np.concatenate([*ends[0], p, *ends[1]])
    way, out = np.maximum(np.linalg.norm(np.diff(q, axis=0), axis=1), 1e-6) ** 0.5, []
    for i in range(1, len(p)):  # centripetal Catmull-Rom: makes no loops
        a, b, c, d = q[i - 1 : i + 3]
        u, v, w = way[i - 1 : i + 2]
        start, end = (
            c - b + v * ((b - a) / u - (c - a) / (u + v)),
            c - b + v * ((d - c) / w - (d - b) / (v + w)),
        )
        t = np.linspace(0, 1, 24, endpoint=False)[:, None]
        out.append(
            b + start * t + (3 * (c - b) - 2 * start - end) * t**2 + (2 * (b - c) + start + end) * t**3
        )
    out = even(np.concatenate([*out, p[-1:]]), step)
    return soft(out, 0.3 * len(out) / (len(p) - 1))  # the points are whole pixels, a hand has no such steps


def normals(p):
    t = np.gradient(soft(p, 2), axis=0)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-6)
    return np.stack([-t[:, 1], t[:, 0]], 1)


class Sight:
    """the edges and the thin lines of a view, as fine as a stroke can be off there"""

    REACH = 0.007  # of the view's longer side: so far off are Claude's points, seldom more

    def __init__(self, guide, box):
        self.box = np.float32(box)
        self.reach = max(3.0, self.REACH * max(box[2] - box[0], box[3] - box[1]))
        self.k = min(1.5, 8 / self.reach)
        im = guide.crop(box)
        im = im.resize((round(im.width * self.k), round(im.height * self.k)), Image.Resampling.LANCZOS)
        rgb = np.sqrt(np.asarray(im, np.float32) / 255)  # dark places count as they do for the eye
        light = rgb @ np.float32([0.3, 0.6, 0.1])
        self.maps = {}
        for s in (1.6, 3.2):
            slope = [
                ndi.gaussian_filter(c, s, order=o) * s
                for c in (light, rgb[..., 0] - light, rgb[..., 2] - light)
                for o in ((0, 1), (1, 0))
            ]
            bend = [ndi.gaussian_filter(light, s, order=o) * s * s for o in ((0, 2), (1, 1), (2, 0))]
            usual = float(np.percentile(np.hypot(slope[0], slope[1]), 65)) + 0.004
            self.maps[s] = slope, bend, usual

    def across(self, p, n, s):
        """how much there is to see, at places p for a line with the normals n"""
        at = ((p - self.box[:2]) * self.k - 0.5)[..., ::-1].transpose(2, 0, 1)
        slope, bend, usual = self.maps[s]

        def get(a):
            return ndi.map_coordinates(a, at, order=1, mode="nearest")

        nx, ny = n[:, None, 0], n[:, None, 1]
        edge = np.sqrt(sum((get(slope[i]) * nx + get(slope[i + 1]) * ny) ** 2 for i in (0, 2, 4)))
        line = np.abs(get(bend[0]) * nx**2 + 2 * get(bend[1]) * nx * ny + get(bend[2]) * ny**2)
        return np.maximum(edge, 0.9 * line) / usual

    def settle(self, p, how, furry):
        """a stroke moved sideways onto what it means, and how far it has moved. It stays a sweep: the
        way across changes slowly, and where there is nothing to hold on to it stays where it was"""
        if len(p) < 4:
            return p, 0.0
        n, step = normals(p), length(p) / (len(p) - 1)
        off = np.arange(-8, 9) / 8 * self.reach
        see = self.across(p[:, None] + n[:, None] * off[None, :, None], n, 3.2 if furry else 1.6)
        see = np.minimum(see / max(2.0, float(np.percentile(see.max(1), 70))), 1)
        cost = 0.55 * (off / self.reach) ** 2 - see
        turn = 0.5 * (np.subtract.outer(off, off) / step) ** 2 * 4
        total, came = cost[0], []
        for row in cost[1:]:
            ways = total[:, None] + turn
            came.append(ways.argmin(0))
            total = ways.min(0) + row
        i = [int(total.argmin())]
        for c in reversed(came):
            i.append(int(c[i[-1]]))
        move = off[i[::-1]]
        if how == "corners":
            move = (
                np.polyval(np.polyfit(np.arange(len(p)), move, 1), np.arange(len(p))) if len(p) > 3 else move
            )
        else:
            move = soft(move[:, None], max(2.0, 0.07 * len(p)))[:, 0]
        q = p + n * move[:, None]
        return (q if how == "corners" else soft(q, 1.5)), float(np.abs(move).mean())


def crossing(a, b, far):
    """the corner between the end of one side and the beginning of the next"""
    u, v, d = a[-1] - a[0], b[-1] - b[0], b[0] - a[0]
    area, middle = u[0] * v[1] - u[1] * v[0], (a[-1] + b[0]) / 2
    if abs(area) < 0.2 * np.linalg.norm(u) * np.linalg.norm(v):
        return middle
    c = a[0] + u * (d[0] * v[1] - d[1] * v[0]) / area
    return c if np.linalg.norm(c - middle) < far else middle


def settled(guide, box, strokes, furry):
    """all strokes of a view, each on its own edge: two sides of a thin thing must not end up on the same
    one"""
    sight = Sight(guide, box)
    step = max(2.0, sight.reach / 3)
    was, now, moved = [], [], []
    for s in strokes:
        p = through(s["p"], s["how"], step)
        was.append(p)
        if s["how"] == "tuft":
            now.append(p), moved.append(0.0)
            continue
        if s["how"] == "corners" and len(s["p"]) > 2:  # every side by itself
            sides = [
                sight.settle(even(s["p"][i : i + 2], step), "corners", False) for i in range(len(s["p"]) - 1)
            ]
            turns = [crossing(a, b, 3 * sight.reach) for (a, _), (b, _) in itertools.pairwise(sides)]
            q = np.stack([sides[0][0][0], *turns, sides[-1][0][-1]])
            q, m = (
                np.concatenate([even(q[i : i + 2], step)[i > 0 :] for i in range(len(q) - 1)]),
                float(np.mean([m for _, m in sides])),
            )
        else:
            q, m = sight.settle(p, s["how"], furry(s))
        now.append(q), moved.append(m)
    for i in range(len(now)):
        for j in range(i):
            a, b = sorted((i, j), key=lambda x: len(was[x]))
            if "tuft" in (strokes[i]["how"], strokes[j]["how"]):
                continue
            before = float(np.median(cKDTree(was[b]).query(was[a])[0]))
            if (
                1.2 < before < 2.5 * sight.reach
                and float(np.median(cKDTree(now[b]).query(now[a])[0])) < 0.55 * before
            ):
                back = max((i, j), key=lambda x: moved[x])
                now[back], moved[back] = was[back], 0.0
    return [{**s, "p": p} for s, p in zip(strokes, now, strict=True)]

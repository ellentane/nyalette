# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines, as the model writes them. A line is an array with x, y and pressure (0 to 1) for every point."""

import re

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

STEP = 4  # pixels from one point of a smooth line to the next
BESIDE = 500  # thousandths of the picture that a line may reach beyond its edges
SHARE = 0.5  # of a line has to run along something dark, or it isn't meant to follow it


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


def follow(line, dark, reach):
    """Moves a line sideways onto the dark one that it runs along, by at most `reach` pixels. Of all smooth
    ways to do that, from end to end, this finds the darkest. Without anything to follow, the line stays"""
    ahead = np.gradient(ndi.gaussian_filter1d(line[:, :2], 3, axis=0, mode="nearest"), axis=0)
    ahead /= np.maximum(np.hypot(*ahead.T), 1e-6)[:, None]
    aside = np.stack([-ahead[:, 1], ahead[:, 0]], 1)
    away = np.arange(-reach, reach + 1.0)
    places = line[:, None, :2] + away[:, None] * aside[:, None]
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


def reached(lines, size, shape):
    """where these lines, `size` pixels wide, may have left something, as a mask"""
    image = Image.new("1", shape[::-1])
    draw, half = ImageDraw.Draw(image), size / 2 + 2
    for line in lines:
        points = [tuple(p) for p in line[:, :2].tolist()]
        draw.line(points, fill=1, width=int(2 * half) + 1, joint="curve")
        for x, y in points[:: max(1, len(points) - 1)]:
            draw.ellipse((x - half, y - half, x + half, y + half), fill=1)
    return np.array(image)

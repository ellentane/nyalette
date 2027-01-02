# SPDX-License-Identifier: GPL-3.0-or-later
"""What of the drawing is on her screen, and what it costs to change that. Like Krita: the wheel zooms in
steps and the point below the pen stays where it is, a drag moves the page as fast as a hand does, keys
turn it by 15 degrees."""

import math

import numpy as np
from PIL import Image, ImageDraw
from scipy.special import betainc

from ..drawing import Rect

SCREEN = np.array([1280.0, 800.0])
DESK = 128, 128, 128  # what is around the page

STEPS = (0.25, 0.33, 0.5, 0.67, 1.0, 1.33, 2.0, 2.67, 4.0)


class View:
    def __init__(self, w, h, chance):
        self.w, self.h, self.chance = w, h, chance
        self.fits = min(SCREEN[0] / w, SCREEN[1] / h) * 0.97
        self.x, self.y, self.zoom, self.turned, self.mirrored = w / 2, h / 2, self.fits, 0.0, False

    def state(self, t=0.0):
        return t, self.x, self.y, self.zoom, self.turned, self.mirrored

    def shown(self):
        """the same for somebody else's screen: what is in the middle and how much of the page fits on it, as
        parts of the page"""
        return {
            "x": self.x / self.w,
            "y": self.y / self.h,
            "wide": SCREEN[0] / self.zoom / self.w,
            "high": SCREEN[1] / self.zoom / self.h,
            "turned": self.turned,
            "mirrored": self.mirrored,
        }

    def matrix(self):
        a = math.radians(self.turned)
        m = self.zoom * np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        return np.diag([-1.0, 1.0]) @ m if self.mirrored else m

    def on_screen(self, points):
        return (np.asarray(points, float) - (self.x, self.y)) @ self.matrix().T + SCREEN / 2

    def on_page(self, points):
        return (np.asarray(points, float) - SCREEN / 2) @ np.linalg.inv(self.matrix()).T + (self.x, self.y)

    def shows(self, points, margin=0.04):
        s = self.on_screen(points) / SCREEN
        return bool((s > margin).all() and (s < 1 - margin).all())

    def page(self):
        """how much of the page she sees, of what would fit on the screen at this size. 1: it lies well"""
        c = self.on_screen([(0, 0), (self.w, 0), (0, self.h), (self.w, self.h)])
        low, high = c.min(0), c.max(0)
        there = (np.minimum(high, SCREEN) - np.maximum(low, 0)).clip(0)
        return float(np.prod(there) / max(np.prod(np.minimum(high - low, SCREEN)), 1))

    def rect(self):
        """the part of the page that she sees: left, top, right, bottom"""
        c = self.on_page([(0, 0), (SCREEN[0], 0), (0, SCREEN[1]), tuple(SCREEN)])
        return *c.min(0), *c.max(0)

    def picture(self, page, wide, pen=None, size=0.0):
        """her screen, that many pixels wide. page: her Page. pen: where that is, with a brush of this size"""
        k = wide / SCREEN[0]
        x0, y0, x1, y1 = self.rect()
        step = max(1, int(1 / (self.zoom * k)))  # a page that is much larger is made smaller before
        x0, y0 = (max(0, int(v // step) * step - 2 * step) for v in (x0, y0))
        part = Rect(x0, y0, min(self.w, math.ceil(x1) + 2 * step), min(self.h, math.ceil(y1) + 2 * step))
        out = (wide, round(SCREEN[1] * k))
        if part.empty:
            return Image.new("RGB", out, DESK)
        back = np.linalg.inv(self.matrix()) / k
        at = self.on_page((0, 0)) - (x0, y0)
        way = np.column_stack([back, at]) / step
        near = self.zoom * k >= 2
        how = Image.Resampling.NEAREST if near else Image.Resampling.BILINEAR
        flat = Image.fromarray(page.flat(part, step))
        picture = flat.transform(out, Image.Transform.AFFINE, tuple(way.ravel()), how, fillcolor=DESK)
        if pen is not None:
            (x, y), r = self.on_screen(pen) * k, max(2.5, size * self.zoom * k / 2)
            draw = ImageDraw.Draw(picture)
            draw.ellipse((x - r - 1, y - r - 1, x + r + 1, y + r + 1), outline=(40, 40, 40))
            draw.ellipse((x - r, y - r, x + r, y + r), outline=(235, 235, 235))
        return picture

    # ---- each of these changes the view and gives back how, and its states with their times
    def wheel(self, at, want, most=8):
        """zooms in or out at a point of the page until it is about as large as wanted"""
        out, t = [], 0.0
        up = want > self.zoom
        keep = self.on_screen(at)
        for _ in range(most):
            nexts = [z for z in STEPS if (z > self.zoom * 1.02 if up else z < self.zoom * 0.98)]
            if not nexts:
                break
            z = nexts[0] if up else nexts[-1]
            if abs(math.log(z / want)) > abs(math.log(self.zoom / want)) or (not up and z < 0.75 * self.fits):
                break
            self.zoom = z
            # the pen stays on its place
            self.x, self.y = np.array([self.x, self.y]) + np.asarray(at, float) - self.on_page(keep)
            out.append(self.state(t))
            t += float(self.chance.uniform(0.07, 0.19))
        return ("wheel", out) if out else None

    def fit(self):
        """the whole page, with one key"""
        if (
            abs(self.zoom - self.fits) < 1e-3
            and self.turned == 0
            and math.hypot(self.x - self.w / 2, self.y - self.h / 2) < 4
        ):
            return None
        self.x, self.y, self.zoom, self.turned = self.w / 2, self.h / 2, self.fits, 0.0
        return "fit", [self.state()]

    def stamp(self):
        """the page as small as a stamp: then only the large lights and darks are left"""
        out, t, small = [], 0.0, self.fits * float(self.chance.uniform(0.22, 0.4))
        at = self.on_page(SCREEN / 2)
        for z in [z for z in reversed((0.12, 0.17, *STEPS)) if z < self.zoom * 0.98]:
            self.zoom = z
            out.append(self.state(t))
            if z <= small:
                break
            t += float(self.chance.uniform(0.09, 0.22))
        self.x, self.y = at
        return ("wheel", out) if out else None

    def lies(self, middle):
        """the nearest middle of the screen that doesn't push the page out of it: nobody drags to look at
        nothing"""
        if self.turned % 90:
            return np.asarray(middle, float)
        half = 0.5 * SCREEN / self.zoom
        page = np.array([self.w, self.h], float)
        slack = 0.1 * SCREEN / self.zoom
        low, high = np.minimum(half, page / 2) - slack, np.maximum(page - half, page / 2) + slack
        return np.clip(middle, low, high)

    def drag(self, at, to=None, near=0.16):
        """moves the page so that a point comes about there on the screen. A hand does that in throws
        that start fast and end slowly, with pauses between them, and it often goes a bit too far or not
        far enough"""
        to = SCREEN * (0.5 + self.chance.uniform(-near, near, 2)) if to is None else np.asarray(to, float)
        out, t = [], 0.0
        for i in range(6):
            way = self.lies(self.on_page(self.on_screen(at) - to + SCREEN / 2)) - (self.x, self.y)
            long = float(np.linalg.norm(way)) * self.zoom / SCREEN[0]
            if long < (0.03 if i == 0 else 0.09):
                break
            if i:
                t += float(np.clip(np.exp(self.chance.normal(math.log(0.45), 0.55)), 0.15, 1.5))
            throw = min(long, float(np.clip(np.exp(self.chance.normal(math.log(0.2), 0.5)), 0.06, 0.42)))
            share = throw / long * float(np.exp(self.chance.normal(0, 0.12)))
            took = float(np.clip(0.3 * (throw / 0.12) ** 0.4 * np.exp(self.chance.normal(0, 0.3)), 0.12, 0.8))
            start = np.array([self.x, self.y])
            peak = float(np.clip(self.chance.normal(0.31, 0.09), 0.15, 0.48))
            bend = self.chance.normal(0, 0.05) * np.array([-way[1], way[0]]) * share
            n = max(3, round(took * 60))
            for s in np.arange(1, n + 1) / n:
                k = float(betainc(1 + peak * 3.4, 1 + (1 - peak) * 3.4, s))
                self.x, self.y = start + k * share * way + math.sin(math.pi * k) * bend
                out.append(self.state(t + s * took))
            t += took
        return ("drag", out) if out else None

    def turn(self, steps):
        """by 15 degrees for each press of the key; 0: back to straight"""
        out, t = [], 0.0
        for _ in range(abs(steps) if steps else 1):
            self.turned = self.turned + 15.0 * np.sign(steps) if steps else 0.0
            out.append(self.state(t))
            t += float(self.chance.uniform(0.25, 0.4))
        return "keys", out

    def mirror(self):
        self.mirrored = not self.mirrored
        return "mirror", [self.state()]

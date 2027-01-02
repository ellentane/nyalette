# SPDX-License-Identifier: GPL-3.0-or-later
"""Where she paints: her layers, what of them is on her screen, where the pen is, and every stroke it makes.

A stroke lands where her hand gets it, and not where she means it. Whatever happens is told to whoever wants
to know, with the time on her own clock: that is where the films of a painting come from.
"""

import math
from collections import Counter, deque

import numpy as np
from scipy import ndimage as ndi

from ..drawing import Rect
from ..hand import Hand, bytes_of
from .colours import seen
from .habits import Person, length
from .idea import Idea
from .page import Page, sampled
from .view import SCREEN, View

# how far a line misses that is as long as the screen is wide, as a part of that: from 72 sketches by six
# professionals (OpenSketch), who have taken back about two lines in five
MISS = 0.004 / 0.2**0.66
AWKWARD = 0.22  # how much worse the hand gets in its worst direction
EYE = 3  # she looks at the whole canvas this many times smaller


class Fingers(Hand):
    """a hand that tells colours apart as she does"""

    seen = staticmethod(seen)


class Easel:
    """drawing: a Drawing. layer: a new one, for the paint. study: of the picture to paint after, as large as
    fitting() says, see page.py. below: what can be seen where nothing is painted, red green blue. most: after
    so many strokes she stops. advice(canvas, words): somebody who looks at it with her, see eyes.py.
    tell(what, when, how long, ...) hears of everything that happens, in seconds on her clock"""

    def __init__(self, drawing, layer, study, seed=1, most=7500, below=None, advice=None, tell=None):
        self.page, self.target, self.most = Page(drawing, below), layer, most
        self.chance, self.tell = np.random.default_rng(seed), tell or (lambda *_: None)
        self.w, self.h, self.side, self.all = self.page.w, self.page.h, self.page.side, self.page.all
        self.idea = Idea(study, self.chance)
        self.parts, self.lines, self.guides = self.idea.parts, study.lines, study.guides
        self.made = {p: study.made.get(p.name, "general") for p in self.parts}
        self.view = View(self.w, self.h, self.chance)
        self.me, self.hand = Person(self.chance), Fingers(self.chance)
        self.there, self.advice = drawing.brushes(), advice
        self.clock, self.count, self.strokes = 0.0, Counter(), 0
        self.saying, self.sheet = "", ()  # what she is at, and no layer with a grain
        self.sketch = self.paint_on = self.over = None  # her layers, once she has begun with them
        # where she is, and what she has in her hand
        self.rest = SCREEN / 2  # the pen, on the screen
        self.pen = np.array([self.w * 0.5, self.h * 0.5])
        self.did, self.long = (None, 0), 0.1  # the brush, and how long the last stroke was
        self.colour = None
        self.palette = deque(maxlen=14)  # colours she has mixed, and where on the canvas they are
        # what she has noticed
        self.stale, self.fresh = 0, True  # strokes since she has looked at the whole
        self.last = None  # what she has worked on
        self.turn, self.looked = 0, -1  # how many things she has done, and after how many she has looked
        self.meant = []  # what she has decided to do next
        self.leant, self.soften, self.enough = 0, [], False  # how often she has thought about it, and the end
        self.patience, self.face = 1.0, 0  # strokes on a face since she has seen it in the mirror
        self.beside = {}  # which parts touch each other
        self.ink = []  # the lines of the sketch: part, points, size, and whether it is a loose one
        self.eye, self.dirty = None, []  # the canvas as she sees it, EYE times smaller, and where it is old
        self.off = self.thought = None  # see errors() and goal()
        self.add("start", 0.0, self.w, self.h)

    # ---- what happens, for a film
    def add(self, what, seconds, *rest):
        self.tell(what, self.clock, float(seconds), *rest)
        self.clock += float(seconds)

    def say(self, text):
        self.saying = text
        self.add("say", 0.0, text)

    def about(self, seconds, much=0.4):
        return float(seconds * math.exp(self.chance.normal(0, much)))

    # ---- her layers
    @property
    def layers(self):
        """the lowest one first"""
        return self.page.in_order()

    def begin(self, name, layer=None, below=None):
        """a layer of hers. layer: one that is there already. name: what it is for"""
        if layer is None:
            layer = self.page.add(f"{self.target.name}, {name}", self.target)
        else:
            self.page.have(layer, below)
        number = self.page.number
        self.add("layer", 0.0, number(layer), name, None if below is None else number(below))
        self.clock += self.about(1.6)
        return layer

    # ---- the view and the pen in the air
    @property
    def pen(self):
        """where the pen is on the page"""
        return self._pen

    @pen.setter
    def pen(self, at):
        self._pen = np.asarray(at, float)
        self.rest = self.view.on_screen(self._pen)

    def see(self, change):
        """a change of the view, as View makes them, or None"""
        if change is None:
            return False
        how, states = change
        # the pen stays where it is on the screen. Only a page that she drags goes along with it
        if how != "drag":
            self.pen = self.view.on_page(self.rest)
        self.rest = self.view.on_screen(self.pen)
        self.count[how] += 1
        self.add("view", states[-1][0] + 0.02, how, states)
        self.clock += self.about(0.35)
        return True

    def hover(self, to, seconds=None):
        """the pen goes somewhere without touching the page"""
        to = np.asarray(to, float)
        far = float(np.linalg.norm(to - self.pen)) * self.view.zoom
        if far < 3:
            return
        took = self.about(0.18 + 0.0005 * far, 0.25) if seconds is None else seconds
        t = np.linspace(0, 1, max(3, int(took * 30)))
        side = self.chance.normal(0, 0.06, 2) * np.linalg.norm(to - self.pen)
        path = self.pen + np.outer(t * t * (3 - 2 * t), to - self.pen) + np.outer(np.sin(math.pi * t), side)
        self.add("hover", took, np.column_stack([path, t * took]).astype(np.float32))
        self.pen = to

    def go_to(self, points, width, exact=False, close=False):
        """so that she can work on these points with a brush of this width. She leaves the view alone if
        it will do, and does one thing at a time if not. exact: her hand has to hit better than it could
        from here. close: small things, for which she goes so near that a stroke is one of the wrist
        again and not a twitch of the fingers"""
        points = np.asarray(points, float)
        low, high = points.min(0), points.max(0)
        middle, v = (low + high) / 2, self.view
        on, extent = width * v.zoom, np.maximum((high - low) * v.zoom, 1)
        want = None
        if v.zoom < 0.95 * v.fits:  # it was small only to look at it
            self.see(v.fit())
            on, extent = width * v.zoom, np.maximum((high - low) * v.zoom, 1)
        if on < (6.0 if exact else 4.2):  # too small to hit
            want = min((8.0 if exact else 6.0) / width, 1.5 * float((SCREEN / (high - low + 1)).min()), 4.0)
        elif close and on < 11 and v.zoom < 0.62 * float((SCREEN / (high - low + 1)).min()):
            want = min(19 / width, 0.95 * float((SCREEN / (high - low + 1)).min()), 4.0)
        # too close to see what it becomes
        elif on > 200 or (extent > (1.25 if self.paint_on is not None else 0.95) * SCREEN).any():
            want = min(120 / width, 1.05 * float((SCREEN / (high - low + 1)).min()))
        if (
            want is not None
            and abs(math.log(want / v.zoom)) > 0.2
            and (want > v.zoom or v.zoom > 1.05 * v.fits)
        ):
            if want < 1.1 * v.fits and self.chance.random() < 0.6:
                self.see(v.fit())
            else:
                if not v.shows([middle], 0.05):
                    self.see(v.drag(middle))
                # where her pen happens to be over it
                spot = middle + self.chance.normal(0, 0.16, 2) * (high - low)
                self.hover(spot)
                self.see(v.wheel(spot, want, most=2 if want < 2 * v.zoom else 3))
        if v.zoom > 1.05 * v.fits and not v.shows([middle], 0.12):
            self.see(v.drag(middle, near=0.2))
        self.tidy()

    def tidy(self):
        """nobody works on a page that hangs off the screen: back to the middle with it"""
        v = self.view
        if v.page() < 0.8:
            if v.zoom < 1.25 * v.fits and self.chance.random() < 0.6:
                self.see(v.fit())
            else:
                inside = (
                    np.array([v.x, v.y]).clip(
                        (0.5 * SCREEN[0] / v.zoom, 0.5 * SCREEN[1] / v.zoom),
                        (self.w - 0.5 * SCREEN[0] / v.zoom, self.h - 0.5 * SCREEN[1] / v.zoom),
                    )
                    if (np.array([self.w, self.h]) * v.zoom > SCREEN).all()
                    else np.array([self.w / 2, self.h / 2])
                )
                self.see(v.drag(inside, SCREEN / 2))

    def in_sight(self, points):
        """she can't draw where she sees nothing"""
        v, p = self.view, np.asarray(points, float)[:, :2].clip((2, 2), (self.w - 3, self.h - 3))
        if v.shows(p, 0.01):
            return
        if (np.ptp(v.on_screen(p), axis=0) > 0.92 * SCREEN).any():
            self.see(v.fit())
        else:
            self.see(v.drag((p.min(0) + p.max(0)) / 2, near=0.12))
            if not v.shows(p, 0.01):
                self.see(v.drag((p.min(0) + p.max(0)) / 2, SCREEN / 2))
            if not v.shows(p, 0.0):
                self.see(v.fit())
        self.tidy()

    def straight(self):
        if self.view.turned:
            self.see(self.view.turn(0))

    def wrist(self, lines):
        """for long lines against the swing of her wrist she turns the page a little, if several of them
        come now"""
        long = [x for x in lines if length(np.asarray(x)) * self.view.zoom > 260]
        if len(long) < 2:
            return
        ways = np.array([(np.asarray(x)[-1] - np.asarray(x)[0]) @ self.view.matrix().T for x in long])
        a = np.degrees(np.arctan2(-ways[:, 1], ways[:, 0]))
        m = np.exp(2j * np.radians(a)).mean()
        if abs(m) < 0.75:
            return
        off = (math.degrees(np.angle(m)) / 2 - 35 + 90) % 180 - 90
        steps = int(np.clip(round(abs(off) / 15 * 0.5), 0, 3))
        if abs(off) > 50 and steps:
            self.say("turn the page for these long lines")
            self.see(self.view.turn(int(steps * np.sign(off))))

    def along_it(self, part):
        """a long straight thing, such as a beam or the edge of a table, is easier if it runs with the
        swing of her wrist"""
        y, x = np.nonzero(self.idea.on_map(part))
        if len(x) < 12:
            return
        at = np.column_stack([x, y]) * self.idea.k
        middle = at.mean(0)
        _, wide, axes = np.linalg.svd(at - middle, full_matrices=False)
        if wide[0] > 4.5 * wide[1]:
            half = 1.7 * wide[0] / math.sqrt(len(at)) * axes[0]
            self.wrist([np.array([middle - half, middle + half])] * 2)

    # ---- one stroke
    def stroke(self, layer, brush, points, size, colour, opacity=1.0, aim=True, again=False, loose=1.0):
        """points: x, y, pressure as she means them. What comes out is what her hand makes of that"""
        brush = brush if brush in self.there else "round"
        p = np.array(points, float)
        self.in_sight(p)
        if aim and len(p) > 1:
            p[:, :2] = self.missed(p[:, :2], loose)
        if colour is not None:
            colour = tuple(int(v) for v in bytes_of(colour))
        if self.did[0] != brush or abs(math.log(max(size, 1) / max(self.did[1], 1))) > 0.35:
            self.add("brush", 0.0, brush, float(size))
            self.clock += self.about(0.9 if self.did[0] != brush else 0.35)
            self.did = brush, size
        line, took = self.me.timed(p, self.view.zoom)
        jump = float(np.linalg.norm(p[0, :2] - self.pen)) * self.view.zoom / SCREEN[0]
        self.clock += self.me.gap(jump, self.long, again)
        far = max(0.75 * size + 4, 2 / self.page.k)  # no line is thinner than a pixel of the drawing
        rect = Rect.around_points(p[:, :2], far).both(self.all)
        self.long, self.pen = length(p) * self.view.zoom / SCREEN[0], p[-1, :2].copy()
        if rect.empty:
            return None
        patch = self.page.stroke(layer, rect, brush, line[:, :3], size, colour, opacity)
        self.dirty.append(rect)
        number = self.page.number(layer)
        self.add("stroke", took, number, brush, float(opacity), line, float(size), colour, rect, patch)
        self.strokes += 1
        self.stale += 1
        self.count["strokes"] += 1
        return rect, p

    def missed(self, p, loose=1.0):
        """where a line goes that is meant to go here. Long ones miss by more, and so do those against
        the wrist"""
        zoom = self.view.zoom / SCREEN[0]
        way = (p[-1] - p[0]) @ self.view.matrix().T
        # a right hand swings from below left to above right
        against = abs(math.sin(math.atan2(-way[1], way[0]) - math.radians(35)))
        s = (
            loose
            * MISS
            * max(length(p) * zoom, 0.006) ** 0.66
            / zoom
            * (1 + AWKWARD * against)
            * math.exp(self.chance.normal(0, 0.55))
        )
        t = np.linspace(-1, 1, len(p))[:, None]
        shift, tilt, bow = (self.chance.normal(0, k * s, 2) for k in (0.55, 0.75, 0.45))
        return p + shift + tilt * t + bow * (1.5 * t * t - 0.5)

    def undo(self, quick=False):
        """quick: the key is pressed again and again"""
        back = self.page.take_back()
        if not back:
            return
        layer, rect, patch = back
        self.dirty.append(rect)
        self.clock += self.about(0.2 if quick else 0.45)
        self.add("undo", 0.05, self.page.number(layer), rect, patch)
        self.count["undone"] += 1

    def take_back(self, n):
        """a whole attempt, with one press of the keys for each stroke"""
        self.add("look", self.about(0.7))
        for i in range(min(n, len(self.page.steps))):
            self.undo(quick=i > 0)
        self.count["attempts taken back"] += 1

    # ---- what is on the canvas
    def canvas(self):
        """what is on the canvas, as people see it, EYE times smaller"""
        if self.eye is None:
            self.eye = seen(self.page.flat(self.all, EYE))
        elif self.dirty:
            x0, y0 = min(r.x0 for r in self.dirty) // EYE, min(r.y0 for r in self.dirty) // EYE
            x1, y1 = -(-max(r.x1 for r in self.dirty) // EYE), -(-max(r.y1 for r in self.dirty) // EYE)
            r = Rect(x0 * EYE, y0 * EYE, min(x1 * EYE, self.w), min(y1 * EYE, self.h))
            new = seen(self.page.flat(r, EYE))
            self.eye[y0 : y0 + new.shape[0], x0 : x0 + new.shape[1]] = new
        self.dirty = []
        return self.eye

    def small(self):
        """the same on the small map of her idea"""
        c, k = self.canvas(), self.idea.k / EYE
        y, x = np.mgrid[: self.idea.shape[0], : self.idea.shape[1]]
        g = np.stack([(y + 0.5) * k - 0.5, (x + 0.5) * k - 0.5])
        n = max(1, round(k))
        return sampled(ndi.uniform_filter(c, (n, n, 1)), g)

    def near(self, points):
        """where points of the canvas come from in the reference"""
        k = self.idea.k
        g = (np.asarray(points) / k - 0.5).T[::-1]
        return sampled(self.idea.from_, g)

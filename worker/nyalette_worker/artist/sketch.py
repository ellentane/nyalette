# SPDX-License-Identifier: GPL-3.0-or-later
"""The sketch: a few guidelines, loose shapes that she searches for, and then what matters, drawn
properly.

Where a thing goes she judges by eye, from what is there already, so it lands a little off. What she
notices she draws again, moves, or puts right when she gets there."""

import itertools
import math

import numpy as np
from scipy import ndimage as ndi
from scipy.interpolate import CubicSpline

from ..drawing import Rect
from .easel import Easel
from .habits import length
from .idea import JUST
from .view import SCREEN

PENCIL = (74, 78, 96)


class Sketch(Easel):
    def sketching(self):
        """loose shapes first, then what matters is drawn properly, over them"""
        plan = self.lines
        if not plan:
            return
        self.sketch = self.begin("sketch")
        self.drawn = set()  # what she has drawn properly
        by = {p.name: p for p in self.parts}
        order = [by[n] for n in plan["order"] if n in by]
        size = 0.0062 * self.side
        proper = [
            p
            for p in sorted(self.parts, key=lambda p: -p.matters)
            if p.matters >= 0.45 and plan.get(p.name) and (plan[p.name]["line"] or plan[p.name]["inner"])
        ]
        todo, proper = proper, []
        while todo:  # what matters most, but rather what is beside the last one than what is across the page
            at = np.asarray(proper[-1].middle, float) if proper else None
            best = max(
                todo,
                key=lambda p: (
                    p.matters
                    - (
                        1.4 * float(np.linalg.norm(np.asarray(p.middle, float) - at)) / self.side
                        if at is not None
                        else 0
                    )
                ),
            )
            todo.remove(best)
            proper.append(best)
        steps = [(p, False) for p in order if p.name in plan and plan[p.name]["loose"]]
        if self.me.by_thing:  # the thing that matters first, and all of it: where it goes, then properly
            main = max((p for p in self.parts if p.of is None), key=lambda p: max(q.matters for q in p.all()))
            mine = set(main.all())
            steps = (
                [x for x in steps if x[0] in mine]
                + [(p, True) for p in proper if p in mine]
                + [x for x in steps if x[0] not in mine]
                + [(p, True) for p in proper if p not in mine]
            )
        else:
            steps += [(p, True) for p in proper]
        todo = list(self.guides)
        for i, (part, properly) in enumerate(steps):
            # what she needs for this thing, or for all of it
            if not self.me.by_thing or any(part.name in g["helps"] for g in todo) or i == 0:
                mine = [
                    g
                    for g in todo
                    if not self.me.by_thing
                    or part.name in g["helps"]
                    or any(q.name in g["helps"] for q in part.all())
                ]
                self.guide(mine, size, by)
                todo = [g for g in todo if g not in mine]
            self.idea.place(part)
            if not properly:
                self.say(f"{part.name}: where it goes")
                self.seek(part, plan[part.name]["loose"], size)
                if i + 1 == len(steps) or steps[i + 1][1]:
                    self.judge_places([p for p in order if p.placed])
                yield part.name
                continue
            what = plan[part.name]
            fine = 0.0033 * self.side if part.size > 130 else 0.0024 * self.side
            self.say(f"{part.name}: draw it properly")
            for attempt in range(3):
                lines = [(s, self.idea.put(part, s["points"])) for s in (*what["line"], *what["inner"])]
                self.go_to(np.vstack([x for _, x in lines]), 0.0033 * self.side, exact=part.size < 130)
                if not attempt:
                    self.wrist([x for _, x in lines])
                self.hover(lines[0][1][0], self.about(1.7, 0.8))  # she looks at the reference first
                # it strikes her halfway or at the end
                drawn = []
                until = (
                    len(lines)
                    if attempt > 1
                    else max(2, math.ceil(len(lines) * float(self.chance.uniform(0.35, 1.0))))
                )
                for s, x in lines[:until]:
                    if (
                        w := self.draw(
                            x,
                            fine * (0.8 + 0.5 * s["weight"]),
                            (40, 38, 48),
                            0.55 + 0.4 * s["weight"],
                            self.sketch,
                        )
                    ) is not None:
                        drawn.append(w)
                if attempt < 2 and self.lands_wrong(part, drawn, fine):
                    continue
                drawn += [
                    w
                    for s, x in lines[until:]
                    if (
                        w := self.draw(
                            x,
                            fine * (0.8 + 0.5 * s["weight"]),
                            (40, 38, 48),
                            0.55 + 0.4 * s["weight"],
                            self.sketch,
                        )
                    )
                    is not None
                ]
                break
            self.straight()
            self.ink += [(part, w[:, :2], fine, False) for w in drawn]
            self.clean(part, drawn)
            self.drawn.update(part.all())
            self.face += part.kind in ("head", "feature") and len(drawn)
            if (
                self.face > 45
                and part.kind in ("head", "feature")
                and not any(
                    p.kind in ("head", "feature") and p.matters > 0.75 and not p.placed for p in self.parts
                )
            ):
                self.face = 0
                self.mirror(next((p for p in self.parts if p.kind == "head"), part))
            yield part.name
            if self.stale > 90:
                self.judge_places([p for p in self.parts if p.placed])

    def draw(self, line, size, colour, opacity, layer, tries=2, loose=1.0):
        """a line of the sketch. If it lands visibly off, she draws it once more, and rarely takes the
        first one back"""
        p = np.asarray(line, float)
        n = max(4, min(24, int(length(p) * self.view.zoom / 14) + 3))
        at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        p = np.column_stack([np.interp(np.linspace(0, at[-1], n), at, p[:, i]) for i in (0, 1)])
        u = np.linspace(0, 1, n)
        press = np.interp(u, (0, 0.12, 0.5, 0.85, 1), (0.35, 0.8, 1.0, 0.85, 0.3)) * self.chance.uniform(
            0.75, 1.0
        )
        for k in range(tries):
            got = self.stroke(
                layer, "pencil", np.column_stack([p, press]), size, colour, opacity, again=k > 0, loose=loose
            )
            if got is None:
                return None
            off = float(np.linalg.norm(got[1][:, :2] - p, axis=1).mean()) * self.view.zoom
            limit = 5 + 0.016 * length(p) * self.view.zoom
            if off < limit:
                break
            if k + 1 < tries:
                self.count["drawn again"] += 1
                if off > 1.15 * limit and self.chance.random() < 1.4 * self.me.undoes:
                    self.undo()
        return got[1]

    def guide(self, lines, size, by):
        """the lines that help her to get the rest right: fast, pale, and longer than what they are for"""
        if not lines:
            return
        self.see(self.view.fit())
        for g in lines:
            helps = [by[n] for n in g["helps"] if n in by]
            p = np.asarray(g["points"], float)
            self.say(f"a guideline: {g['what']}")
            self.hover(p[0], self.about(1.1, 0.7))
            if len(p) == 2:
                p = p[0] + np.linspace(0, 1, 6)[:, None] * (p[1] - p[0])
            else:
                at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
                p = np.column_stack([CubicSpline(at, p[:, i])(np.linspace(0, at[-1], 14)) for i in (0, 1)])
            for k in range(1 + int(self.chance.random() < 0.3 * self.me.seeks)):  # some go over it twice
                went = self.draw(p, 0.8 * size, PENCIL, 0.2 + 0.06 * k, self.sketch, loose=1.2)
                if went is not None:
                    self.ink.append((helps[0] if helps else None, went[:, :2], 0.8 * size, True))
            for part in helps:
                part.helped = True
            self.count["guidelines"] += 1

    def seek(self, part, loose, size):
        """she looks for a shape with light strokes that overlap, goes over it again where it isn't there
        yet, and leaves gaps"""
        lines = [self.idea.put(part, s["points"]) for s in loose]
        # what runs across the page needs the page
        if part.kind in ("ground", "light") and self.view.zoom > 1.1 * self.view.fits:
            self.see(self.view.fit())
        self.go_to(np.vstack(lines), size)
        self.hover(lines[0][0], self.about(1.6, 0.8))
        alive = part.kind not in ("ground", "light")
        for s, line in zip(loose, lines, strict=True):
            line = np.asarray(line, float)
            long = length(line) * self.view.zoom / SCREEN[0]
            rounds = 1 + (
                int(self.chance.poisson(1.3 * self.me.seeks * part.matters))
                if alive
                else int(self.chance.random() < 0.25)
            )
            at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
            at /= max(at[-1], 1e-6)
            for k in range(min(rounds, 3)):
                u = 0.0 if k == 0 else float(self.chance.uniform(0, 0.4))
                until = 1.0 if k == 0 else float(self.chance.uniform(0.6, 1.0))
                while u < until - 0.03:
                    share = float(
                        np.clip(
                            np.exp(self.chance.normal(math.log(0.15 if alive else 0.34), 0.5))
                            / max(long, 0.02),
                            0.12,
                            1.0,
                        )
                    )
                    v = min(1.0, u + share)
                    v = 1.0 if 1.0 - v < 0.06 else v
                    t = np.linspace(u, v, max(4, int(24 * (v - u))))
                    arc = np.column_stack([np.interp(t, at, line[:, i]) for i in (0, 1)])
                    went = self.draw(
                        arc,
                        size * (0.8 + 0.15 * k),
                        PENCIL,
                        0.22 + 0.06 * k + 0.16 * s["weight"],
                        self.sketch,
                        tries=1,
                        loose=(1.9, 1.3, 1.0)[k] if alive else 1.2,
                    )
                    if went is not None:
                        self.ink.append((part, went[:, :2], size, True))
                    # back a little, or a gap
                    u = v - float(self.chance.uniform(-0.05, 0.28)) * (v - u) if v < 1 else 1.0

    def clean(self, part, drawn):
        """she rubs out what is left of the loose lines where the proper ones go elsewhere"""
        mine = [x for x in self.ink if x[3] and (x[0] is part or x[0] is part.of)]
        if not mine or not drawn:
            return
        good = np.vstack([d[:, :2] for d in drawn])
        for x in mine:
            far = np.array([np.linalg.norm(good - q, axis=1).min() for q in x[1]])
            on = self.idea.mine(part, self.near(x[1]))
            bad = (far > 1.3 * x[2] + 3) & (on > 0.3)
            runs = np.flatnonzero(np.diff(np.r_[0, bad.astype(int), 0]))
            for a, b in runs.reshape(-1, 2):
                if b - a >= 3 and length(x[1][a:b]) > 3 * x[2]:
                    p = x[1][a:b]
                    self.stroke(
                        self.sketch,
                        "round",
                        np.column_stack([p, np.full(len(p), 0.9)]),
                        2.6 * x[2],
                        None,
                        1.0,
                    )
                    self.count["rubbed out"] += 1

    # ---- is it in its place?
    def lands_wrong(self, part, drawn, fine):
        """she has just drawn something and compares it with the reference. If it is visibly off, it
        goes, and she tries again"""
        self.add("look", self.about(1.1, 0.5))
        if (
            not drawn
            or part.off < JUST * (1 + 25 / part.size) * float(self.chance.uniform(0.75, 1.6))
            or not (words := self.wrong_with(part))
        ):
            return False
        self.say(f"{part.name}: no, {words}")
        if self.chance.random() < 1.3 * self.me.undoes:
            self.take_back(len(drawn))
        else:  # some take the eraser
            for w in drawn:
                self.stroke(
                    self.sketch,
                    "round",
                    np.column_stack([w[:, :2], np.full(len(w), 0.9)]),
                    5 * fine,
                    None,
                    1.0,
                )
            self.count["rubbed out"] += len(drawn)
        self.idea.learn(part, float(self.chance.uniform(0.1, 0.5)))
        self.count["drawn anew"] += 1
        return True

    def wrong_with(self, part):
        words = [
            w
            for w, is_ in (
                ("too big", part.grown > 1.035),
                ("too small", part.grown < 0.965),
                ("tilted", abs(part.tilt) > 0.035),
                ("in the wrong place", np.linalg.norm(part.shift) > 0.03 * part.size),
            )
            if is_
        ]
        return " and ".join(words)

    def judge_places(self, parts):
        """she steps back and compares where things are. What is visibly off gets moved, with a ring
        around it"""
        self.step_back("is everything in its place?")
        wrong = [
            p
            for p in parts
            if p.placed
            and (
                p.kind in ("head", "body") or (p.of is None and p.kind not in ("ground", "light", "texture"))
            )
        ]
        wrong = sorted(
            (
                p
                for p in wrong
                if p.off > JUST * (1.0 if self.fresh else 1.8) * float(np.exp(self.chance.normal(0, 0.25)))
            ),
            key=lambda p: -p.off,
        )
        for part in wrong:
            if not (words := self.wrong_with(part)):
                continue
            self.say(f"{part.name} is {words}")
            if part.off > 1.7 * JUST or part in self.drawn:
                self.lasso(part)
            # a little thing like that she puts right when she draws it properly, and rubs out the old lines
            else:
                self.idea.learn(part, float(self.chance.uniform(0.1, 0.5)))
                self.count["put right while drawing"] += 1

    def lasso(self, part):
        """a ring around a part of the sketch, and it is moved to where it should be"""
        old = self.idea.moves(part)
        mask = ndi.binary_dilation(
            self.idea.on_map(part), iterations=max(2, int(0.05 * part.size / self.idea.k))
        )
        edge = self.ring(mask)
        self.idea.learn(part, float(self.chance.uniform(0.05, 0.35)))
        new = self.idea.moves(part)
        m = new[0] @ np.linalg.inv(old[0])
        s = new[1] - m @ old[1]
        both = np.vstack([edge, edge @ m.T + s])
        rect = Rect.around_points(both, 6).both(self.all)
        ringed = mask.astype(np.float32)  # the small map is enough for where the ring runs

        def inside(points):
            places = np.moveaxis(points / self.idea.k - 0.5, -1, 0)[::-1]
            return ndi.map_coordinates(ringed, places, order=1) > 0.5

        self.hover(edge[0])
        took = 0.5 + 0.0011 * length(edge) * self.view.zoom
        patch = self.page.move(self.sketch, rect, inside, m, s)
        self.dirty.append(rect)
        way = np.column_stack([edge, np.linspace(0, took, len(edge))]).astype(np.float32)
        self.add("lasso", took + self.about(2.6), self.page.number(self.sketch), way, m, s, rect, patch)
        self.pen = edge[-1] @ m.T + s
        self.ink = [
            (q, p @ m.T + s if inside(np.asarray(p, np.float32)).mean() > 0.5 else p, *more)
            for q, p, *more in self.ink
        ]
        self.count["moved with the lasso"] += 1

    def ring(self, mask):
        """a loose line around a shape, in pixels of the drawing"""
        y, x = np.nonzero(mask)
        c = np.array([x.mean(), y.mean()])
        a = np.arctan2(y - c[1], x - c[0])
        far = np.hypot(x - c[0], y - c[1])
        bins = np.linspace(-math.pi, math.pi, 41)
        r = np.array([far[(a >= p) & (a <= q)].max(initial=0) for p, q in itertools.pairwise(bins)])
        r = ndi.gaussian_filter1d(np.where(r > 0, r, np.median(r)), 1.2, mode="wrap") * 1.06
        mid = (bins[1:] + bins[:-1]) / 2
        p = (c + np.column_stack([np.cos(mid), np.sin(mid)]) * r[:, None] + 0.5) * self.idea.k
        return np.vstack([p, p[:1]]).clip((2, 2), (self.w - 2, self.h - 2))

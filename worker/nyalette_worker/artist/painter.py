# SPDX-License-Identifier: GPL-3.0-or-later
"""She paints: one intention after the other, each with a reason, until nothing calls for more.

An intention is a part of the picture and how far it is to be worked out: one big shape, light and shadow, its
form, details, the smallest things. After every few strokes she looks at what has really come out. What made
it worse goes, and a whole attempt may go with it.
"""

import math
from dataclasses import replace

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from ..drawing import Rect
from ..hand import Area, bytes_of
from ..speedpaint import along, blur, calm
from . import means
from .colours import rgb_of, seen
from .easel import EYE
from .habits import length
from .judge import BUSY, Judge
from .means import LEVELS
from .page import sampled
from .view import SCREEN

SKETCH, PAINT = STAGES = "Sketching", "Painting"
FINE = 9  # a brush is about this many pixels wide where its strokes are thought out

TIRED = 260  # after so many strokes she stops seeing what is wrong, and steps back


class Artist(Judge):
    def paint(self):
        """does all of it, and says every now and then which of STAGES it is at. Whoever wants it to stop
        just stops asking"""
        for _ in self.sketching():
            yield SKETCH
        self.paint_on = self.begin("paint", self.target, below=self.sketch)
        self.ground()
        while self.strokes < self.most:
            if self.stale > TIRED * self.chance.uniform(0.8, 1.3):
                self.step_back("what is wrong?")
                self.judge_colours()
                self.think()
                self.lines_left()
                if self.enough:
                    break
                for part in self.soften:
                    self.blend(part)
                self.soften = []
            want = self.choose()
            if want is None:
                if self.stale < 5:
                    break
                self.step_back("is it done?")
                self.judge_colours()
                self.think()
                self.lines_left()
                continue
            if want.level >= 3 and self.over is None and self.sketch is not None:
                self.say("a new layer over the lines")
                self.over = self.begin("details")
            self.turn += 1
            self.say(self.words(want))
            before = self.strokes
            if small := {"touches": self.touch, "edges": self.edges, "tone": self.tone}.get(want.say):
                small(want.part)
            else:
                self.work(want)
            head = want.part if want.part.kind == "head" else None
            head = want.part.of if want.part.kind == "feature" else head
            self.face += self.strokes - before if head is not None else 0
            if (
                head is not None
                and self.face > 230 * self.patience
                and want.level > 2
                and self.stale < 0.7 * TIRED
            ):
                self.face = 0
                self.mirror(head)
            elif self.view.mirrored and self.stale > 110:
                self.see(self.view.mirror())
            self.last = want.part
            yield PAINT
        self.step_back("done")
        for _ in range(6):  # nobody leaves pencil lines in a finished sky
            left = len(self.ink)
            self.lines_left(done=True)
            if len(self.ink) == left:
                break
        if self.sketch is not None and self.ink:
            self.say("the sketch isn't needed any more")
            self.throw_away(self.sketch)
        self.see(self.view.fit())

    def ground(self):
        """the page gets a tone in one go"""
        mean = self.idea.true.reshape(-1, 3).mean(0) * (1, 0.6, 0.6)
        mean[0] = max(mean[0], 42)
        colour = tuple(int(v) for v in bytes_of(rgb_of(mean + self.chance.normal(0, (3, 2, 3)))))
        self.add("mix", self.about(2), colour)
        patch = self.page.fill(self.paint_on, colour)
        self.dirty.append(self.all)
        self.add("fill", 0.03, self.page.number(self.paint_on), colour, self.all, patch)
        self.clock += self.about(1.0)

    def throw_away(self, layer):
        """all that is on a layer of hers"""
        patch = self.page.fill(layer, None)
        self.dirty.append(self.all)
        self.ink = []
        self.add("fill", 0.03, self.page.number(layer), None, self.all, patch)
        self.clock += self.about(1.2)

    def words(self, want):
        p, level = want.part, want.level
        if want.say == "holes":
            return f"{p.name}: close the holes"
        if want.say == "touches":
            return f"{p.name}: {means.TOUCHES[self.made[p]][0]}"
        if want.say == "edges":
            return f"{p.name}: draw its edges again, they got lost"
        if want.say == "tone":
            return f"{p.name}: a thin coat over all of it"
        if want.say == "hurt":
            return f"{p.name}: something has run over it"
        if want.again:
            return f"{p.name}: again, it doesn't look right"
        return {
            1: f"{p.name}: one big shape",
            2: f"{p.name}: light and shadow",
            3: f"{p.name}: work out the form",
            4: f"{p.name}: {'details' if p.matters > 0.45 else 'hints of what is in it'}",
            5: f"{p.name}: the smallest things",
        }[level]

    # ---- one intention
    def work(self, want):
        """one intention, from the first stroke to the moment when it is good enough, or when she gives up"""
        part, level = want.part, want.level
        holes = self.holes(part) if want.say == "holes" else None
        whole = holes is None and (level == 1 or (level == 2 and not any(q.size > 60 for q in part.parts)))
        if level == 1 and not part.level:
            self.idea.place(part)
            part.error = self.idea.glance(part, self.small())
        got = self.prepared(part, level, whole, holes and holes[1])
        if got is None:
            part.level = max(part.level, level)
            return
        rgb, goal, mine, r, step, w, width, source = got
        _, _, _, k, fine = LEVELS[level]
        if level < 5 and part.busy > BUSY:  # a large place with a lot in it has more colours than an ear
            k = round(k * float(np.clip((part.size / (0.16 * self.side)) ** 0.7, 1, 2.2)))
        fine *= self.calm(part) if level in (2, 3) else 1.0
        layer = self.paint_on if level < 3 or self.over is None else self.over
        may = (mine > 0.5).astype(np.float32)
        if level < 3:  # a shape may run over its edge where nothing is yet, and hardly where something is
            out, done = ndi.distance_transform_edt(mine <= 0.5), self.done(r, step, may.shape)
            may = np.maximum(may, 0.5 * (out < np.where(done > 0, 0.08, 0.45 if level == 1 else 0.25) * w))
        if level < 5:
            centres = self.few(goal, mine, k)
            near = np.linalg.norm(goal[..., None, :] - centres, axis=3).argmin(2)
            clear = {1: 0.95, 2: 0.85, 3: 0.65, 4: 0.4}[level]
            wanted = goal + clear * (centres[near] - goal)
            rgb = rgb_of(wanted)
            goal = seen(bytes_of(rgb))
        flat = part.kind in ("ground", "texture")
        lean, steady = means.LEAN.get(self.made[part], (-0.5, 2.5 if flat else 0.35))
        if part.slender and self.made[part] in ("wood", "general", "metal"):  # a trunk, a beam: along it
            lean, steady = part.lies + part.tilt, 1.2
        # where there is a lot to see in a thing, that leads the hand
        its = goal
        if flat or part.blurred:  # a gap between trees isn't a ring: only what is in it leads the hand
            nearest = ndi.distance_transform_edt(mine < 0.6, return_distances=False, return_indices=True)
            its = goal[tuple(nearest)] if (mine >= 0.6).any() else goal
        angle = along(its, w, lean, steady if level < 3 or part.busy < BUSY else min(steady, 0.35))
        ruled = (
            self.ruled(part, angle.shape, r, step)
            if part.kind in ("building", "object") and self.made[part] in ("general", "metal", "wood", "glow")
            else None
        )
        if ruled is not None:  # what is built she paints along the lines that she has drawn
            angle = 0.5 * np.arctan2(
                3 * ruled[1] + 0.5 * np.sin(2 * angle), 3 * ruled[0] + 0.5 * np.cos(2 * angle)
            ).astype(angle.dtype)
        if self.made[part] in means.HAIRY:
            c, s = self.idea.lie(source)
            angle = 0.5 * np.arctan2(3 * s + 0.5 * np.sin(2 * angle), 3 * c + 0.5 * np.cos(2 * angle)).astype(
                angle.dtype
            )

        def read():
            return seen(self.page.flat(r, step)[: goal.shape[0], : goal.shape[1]])

        size = -(-self.w // step), -(-self.h // step)
        off = np.full(mine.shape, 0.8 * fine * (1.35 - 0.4 * part.matters), np.float32)
        there, done = read(), self.done(r, step, may.shape)
        if holes is not None:  # only there, and a little around it
            y, x = (
                ((np.arange(n) * step + o + step / 2) / EYE).astype(int).clip(0, m - 1)
                for n, o, m in zip(may.shape, (r.y0, r.x0), holes[0].shape, strict=False)
            )
            at = self.spot(holes[0])
            j, i = np.mgrid[: holes[0].shape[0], : holes[0].shape[1]] * EYE
            only = holes[0] & (np.hypot(i - at[0], j - at[1]) < 0.12 * self.side)
            around = ndi.binary_dilation(only, iterations=max(1, round(0.5 * width / EYE)))[np.ix_(y, x)]
            may = np.where(around, may, 0)
            mine = np.where(around, mine, 0)
        # other things are there already: the rim of the brush goes along them
        keep = (mine <= 0.5) & (done > 0)
        goal, rim = np.where(keep[..., None], there, goal), None
        if keep.any():
            deep = ndi.distance_transform_edt(~keep)
            rim = ~keep & (
                (deep >= (0.22 if level < 3 else 0.4) * w)
                | (deep >= 0.85 * ndi.maximum_filter(deep, max(3, round(w))))
            )
            may = np.where(keep, 0, may)
        area = Area(
            rgb,
            goal,
            there.copy(),
            angle,
            may,
            off,
            w,
            Rect(r.x0 // step, r.y0 // step, r.x0 // step + mine.shape[1], r.y0 // step + mine.shape[0]),
            step,
            size,
            keep if rim is not None else None,
            rim,
        )
        first = level == 1 and not part.level
        if first:
            area.everywhere()
        way, _ = means.way(self.by(part), level, width)
        if ruled is not None or flat:
            way = replace(way, turn=0.3 * way.turn)
        most = int(np.clip(1.3 * area.missing / 3.2 + 3, 3, {1: 46, 2: 60, 3: 80, 4: 120, 5: 110}[level]))
        spots = 4
        y, x = np.nonzero(may > 0.4)
        places = np.column_stack([x, y]) * step + (r.x0, r.y0)
        if level < 4 or part.size < 260:
            self.go_to(places, width, exact=level == 5, close=level > 3 or (level > 1 and part.size < 150))
        else:  # only the place where most is still wrong
            at = np.array(
                np.unravel_index(int(ndi.uniform_filter(area.pull, int(4 * w) | 1).argmax()), area.pull.shape)
            )[::-1] * step + (r.x0, r.y0)
            self.go_to(at + np.array([[-150, -110], [150, 110]]), width, exact=level == 5, close=True)
            y, x = np.mgrid[: may.shape[0], : may.shape[1]]
            # one spot, until it is right
            area.only(np.hypot(x * step + r.x0 - at[0], y * step + r.y0 - at[1]) < max(150, 9 * width))
            most, spots = int(np.clip(1.3 * area.missing / 3.2 + 3, 3, most)), 7
        if level > 2 and holes is None:
            self.along_it(part)
        made = bad = 0
        self.hand.at = tuple(self.pen)

        # so many strokes, then she looks
        def few():
            return int(np.clip(np.exp(self.chance.normal(math.log(9), 0.5)), 4, 28))

        group, until, was, tried = [], few(), area.now.copy(), np.zeros(may.shape, bool)
        # a stroke that went wrong and that she hasn't noticed yet: its number in the group, where it is, how
        # bad it may be, when she sees it
        slip = None
        root = self.root(part) if way.brush in means.GROWS else None
        for points, size_, colour in self.hand_strokes(area, way, most, root):
            mixed = self.mix(
                seen(bytes_of(colour)),
                points[0, :2],
                {1: 3.5 if part.size > 0.3 * self.side else 6, 2: 4.5, 3: 3.4, 4: 2.6, 5: 2.2}[level],
            )
            if self.colour is None or mixed[0] is not self.colour[0]:
                self.count["changed colour"] += 1
            self.colour = mixed
            done = self.stroke(layer, way.brush, points, size_, mixed[0], way.opacity)
            if done is None:
                continue
            for c in self.palette:
                if c[0] is mixed[0]:
                    c[2] = done[1][len(done[1]) // 2, :2].copy()
            made += 1
            group.append(done[0])
            # she looks at what has really come out
            rect = done[0]
            at = area.window(
                (rect.x0 - r.x0) / step,
                (rect.y0 - r.y0) / step,
                (rect.x1 - r.x0) / step,
                (rect.y1 - r.y0) / step,
            )
            meant = float(area.wrong[at].mean()) if area.wrong[at].size else 0.0
            if made % 4 == 0 or level > 1 or not first:
                self.look_at(area, at, r, step)
                # worse than she meant it
                if (
                    not area.anyway
                    and area.wrong[at].size
                    and float(area.wrong[at].mean()) > meant + 0.5 + 4 * (0.95 - way.cover)
                ):
                    bad += 1
                    if self.chance.random() > self.me.sees:
                        slip = slip or (
                            len(group) - 1,
                            at,
                            meant + 0.5 + 4 * (0.95 - way.cover),
                            len(group) + int(self.chance.integers(1, 5)),
                        )
                    elif self.chance.random() < self.me.undoes:
                        self.undo()
                        group.pop()
                        self.look_at(area, at, r, step)
            if slip is not None and (len(group) >= min(slip[3], until)):
                number, at, much, _ = slip
                slip = None
                self.look_at(area, at, r, step)
                # it still shows: all goes that came after it, too
                if (
                    number < len(group)
                    and area.wrong[at].size
                    and float(area.wrong[at].mean()) > much
                    and self.chance.random() < 0.5 + self.me.undoes
                ):
                    n = len(group) - number
                    x0, y0, x1, y1 = (
                        f(q[i] for q in group[number:]) for i, f in enumerate((min, min, max, max))
                    )
                    self.take_back(n)
                    del group[number:]
                    self.look_at(
                        area,
                        area.window(
                            (x0 - r.x0) / step, (y0 - r.y0) / step, (x1 - r.x0) / step, (y1 - r.y0) / step
                        ),
                        r,
                        step,
                    )
                    self.count["taken back to a slip"] += 1
            if len(group) >= until and not area.anyway:
                x0, y0, x1, y1 = (f(q[i] for q in group) for i, f in enumerate((min, min, max, max)))
                at = area.window(
                    (x0 - r.x0) / step, (y0 - r.y0) / step, (x1 - r.x0) / step, (y1 - r.y0) / step
                )
                self.look_at(area, at, r, step)
                self.clock += self.about(1.5, 0.6)  # from the canvas to the reference and back
                better, before = self.better(area, at, was)
                if better < self.me.strict * before and not tried[at].any():
                    self.take_back(len(group))
                    self.look_at(area, at, r, step)
                    tried[at] = True
                    area.width = max(area.width * 0.72, means.LEAST.get(way.brush, 3) / step)
                group, until, was, slip = [], few(), area.now.copy(), None
            if self.strokes >= self.most:
                break
        self.straight()
        left = float((area.wrong > 1.6 * area.off)[mine > 0.5].mean()) if (mine > 0.5).any() else 0.0
        part.tries = part.tries + 1 if part.trying == level else 1
        part.trying = level
        # as often as a thing of this size needs
        visits = math.ceil(0.5 * float((mine > 0.5).sum()) / (3.5 * w * w) / most)
        if holes is not None:
            part.closed += 0.3
        elif left < 0.25 or part.tries >= min(visits, spots) or made < 0.3 * most:
            for p in [part, *part.all()[1:]] if whole else [part]:
                p.level = max(p.level, level)
        part.hurts += want.say == "hurt"
        self.marks(part)
        part.visits += 1
        part.again = part.again + 1 if want.again else 0
        part.last, part.call = self.turn, 1.0
        self.count[f"level {level}"] += made

    def prepared(self, part, level, whole, width=None):
        """what she wants to see in a part when she is done with it this time"""
        width = width or self.width(part, level)
        step = max(1, round(width / FINE))
        w = width / step
        on = self.idea.on_map(part, whole)
        if not on.any():
            return None
        r = Rect.of(on)
        k = self.idea.k
        r = (
            Rect(int(r.x0 * k), int(r.y0 * k), math.ceil(r.x1 * k), math.ceil(r.y1 * k))
            .grown(int(1.2 * width) + 2)
            .both(self.all)
        )
        r = Rect(r.x0 // step * step, r.y0 // step * step, r.x1, r.y1)
        rgb, source = self.idea.colours(r, step)
        rgb = calm(rgb, max(1, int(w / (2.2 if level < 3 else 3)))) if level < 5 else blur(rgb, 0.6)
        mine = self.idea.mine(part, source, whole)
        goal = seen(bytes_of(rgb))
        return rgb, goal, mine, r, step, w, width, source

    def few(self, goal, weight, k):
        """the few colours that she sees in something (k-means)"""
        flat, w = goal.reshape(-1, 3), weight.reshape(-1)
        on = np.flatnonzero(w > 0.3)
        pick = flat[self.chance.choice(on, min(2500, len(on)), replace=False)]
        order = np.argsort(pick[:, 0])
        centres = pick[order[np.linspace(0, len(order) - 1, 2 * k + 1).astype(int)[1::2]]].astype(np.float64)
        for _ in range(8):
            near = np.linalg.norm(pick[:, None] - centres[None], axis=2).argmin(1)
            for i in range(len(centres)):
                if (near == i).any():
                    centres[i] = pick[near == i].mean(0)
        return centres

    def ruled(self, part, shape, r, step):
        """the direction of the nearest line that she has drawn of this thing, as twice the angle: cosine
        and sine"""
        what = (self.lines or {}).get(part.name)
        if not what:
            return None
        lines = [
            np.asarray(self.idea.put(part, s["points"]))
            for s in (*what["line"], *what["inner"], *what["loose"])
        ]
        lines = [x for x in lines if length(x) > 24]
        if not lines:
            return None
        a, b = np.vstack([x[:-1] for x in lines]), np.vstack([x[1:] for x in lines])
        long = np.linalg.norm(b - a, axis=1)
        n = np.maximum(1, (long / 12).astype(int))
        i = np.repeat(np.arange(len(a)), n)
        t = (np.concatenate([np.arange(k) for k in n]) + 0.5) / n[i]
        at, turn = a[i] + t[:, None] * (b - a)[i], 2 * np.arctan2(*(b - a)[i].T[::-1])
        k = 4  # so often is enough
        y, x = np.mgrid[0 : shape[0] : k, 0 : shape[1] : k] * step
        far, near = cKDTree(at).query(np.stack([x + r.x0, y + r.y0], -1), 3)
        w = 1 / (far + 4)
        c, s = ((f(turn[near]) * w).sum(-1) / w.sum(-1) for f in (np.cos, np.sin))
        return [
            np.repeat(np.repeat(v, k, 0), k, 1)[: shape[0], : shape[1]].astype(np.float32) for v in (c, s)
        ]

    def look_at(self, area, at, r, step):
        """what is really there now, in a window of the area"""
        place = Rect(
            r.x0 + at[1].start * step,
            r.y0 + at[0].start * step,
            min(self.w, r.x0 + at[1].stop * step),
            min(self.h, r.y0 + at[0].stop * step),
        )
        if place.empty:
            return
        new = seen(self.page.flat(place, step))[: at[0].stop - at[0].start, : at[1].stop - at[1].start]
        at = slice(at[0].start, at[0].start + new.shape[0]), slice(at[1].start, at[1].start + new.shape[1])
        area.now[at] = new
        wrong = np.linalg.norm(area.goal[at] - new, axis=2)
        area.wrong[at] = np.minimum(wrong, area.off[at]) if area.anyway else wrong
        area.pull[at] = area._pull(at)

    def better(self, area, at, was):
        """how much closer a place has come to what she wants, and how far off it was. She sees it as a
        whole, not each hair"""
        if not area.may[at].size:
            return 0.0, 0.0
        weight = (area.may[at] > 0.4).astype(np.float32)

        def soft(x):
            return (
                ndi.gaussian_filter(x * weight[..., None], (0.4 * area.width, 0.4 * area.width, 0))
                / np.maximum(ndi.gaussian_filter(weight, 0.4 * area.width), 0.05)[..., None]
            )

        off = [
            float((np.linalg.norm(soft(area.goal[at] - x[at]), axis=2) * weight).sum() / max(weight.sum(), 1))
            for x in (was, area.now)
        ]
        return off[0] - off[1], off[0]

    # ---- her hand
    def mix(self, lab, near, like):
        """paint of about this colour: what is on the brush, what is on the canvas already, or a new
        mixture"""
        if self.colour is not None and np.linalg.norm(self.colour[1] - lab) < 0.8 * like:
            return self.colour
        for colour, its, at in sorted(self.palette, key=lambda c: np.linalg.norm(c[1] - lab))[:1]:
            if np.linalg.norm(its - lab) < like:
                if at is not None and self.view.shows([at], 0.01) and self.chance.random() < 0.7:
                    self.hover(at)
                    self.add(
                        "pick",
                        self.about(0.35),
                        float(at[0]),
                        float(at[1]),
                        tuple(int(v) for v in bytes_of(colour)),
                    )
                    self.count["picked"] += 1
                else:
                    self.clock += self.about(0.5)
                return colour, its
        its = np.asarray(lab, float) + self.chance.normal(0, (0.7, 0.5, 0.5))
        colour = rgb_of(its)
        its = seen(bytes_of(colour))
        self.add("mix", self.about(1.1), tuple(int(v) for v in bytes_of(colour)))
        self.count["mixed"] += 1
        self.palette.append([colour, its, None])
        return colour, its

    def root(self, part):
        """where its hair grows from: on a face out from the nose, elsewhere down from the top"""
        head = (
            part
            if part.kind == "head"
            else part.of
            if part.of is not None and part.of.kind == "head"
            else None
        )
        if head is not None:
            return self.idea.put(head, [head.middle])[0]
        y, x = np.nonzero(part.whole)
        return self.idea.put(
            part, [(float(x.mean()) * self.idea.k, (float(y.min()) - 0.5 * np.ptp(y)) * self.idea.k)]
        )[0]

    def hand_strokes(self, area, way, most, root=None):
        """strokes one after the other, each one thought out on what the last ones have left"""
        for line, size, colour in self.hand.paint(area, replace(way, brush=way.brush), most):
            a, b = (line[[0, -1], :2] - (self.view.x, self.view.y)) @ self.view.matrix().T
            right = (b - a)[0] + 0.8 * (b - a)[1] >= 0
            if root is not None:  # hair: from the root to the tip
                right = (line[-1, :2] - line[0, :2]) @ (line[:, :2].mean(0) - root) >= 0
            # people draw right and down
            if not right if root is not None else right != (self.chance.random() < self.me.sense):
                line = np.column_stack([line[::-1, :2], line[:, 2]])
            long = length(line[:, :2])
            # a dab is a short stroke too and not a stamped dot
            if way.brush == "round" and long < 1.5 * size:
                middle, along = line[:, :2].mean(0), line[-1, :2] - line[0, :2]
                along = (
                    along / max(float(np.linalg.norm(along)), 1e-6) if long > 0.5 else np.array([0.7, 0.7])
                )
                reach = float(self.chance.uniform(0.9, 1.4)) * size
                t = np.linspace(-1, 1, 7)[:, None]
                bow = float(self.chance.normal(0, 0.12)) * reach * np.array([-along[1], along[0]])
                press = np.interp(t[:, 0], (-1, -0.3, 0.3, 1), (0.55, 1.0, 0.85, 0.3)) * float(
                    line[:, 2].max()
                )
                line = np.column_stack([middle + reach * t * along + bow * (1 - t * t), press])
                size = 0.72 * size
            yield line, size, colour

    # ---- small things in between
    def edges(self, part):
        """where an edge got lost under the paint she draws it again with a thin brush: a beam, a wire,
        the side of a table"""
        part.cut, part.last, part.call = True, self.turn, 1.0
        what, size = self.lines[part.name], float(np.clip(0.03 * part.wide, 4.5, 9))
        lines = [np.asarray(self.idea.put(part, s["points"]), float) for s in (*what["line"], *what["inner"])]
        lines = [x for x in lines if length(x) > 5 * size]
        if not lines:
            return
        self.go_to(np.vstack(lines), size, close=part.size < 300)
        canvas, most, todo = seen(self.page.flat(self.all, 2)), 0.4 * SCREEN[0] / self.view.zoom, []
        for x in lines:
            at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(x, axis=0), axis=1))]
            p = np.column_stack([np.interp(np.arange(0, at[-1], 3.0), at, x[:, i]) for i in (0, 1)])
            way = ndi.gaussian_filter1d(np.gradient(p, axis=0), 2, axis=0)
            side = (
                np.column_stack([-way[:, 1], way[:, 0]])
                / np.maximum(np.linalg.norm(way, axis=1), 1e-6)[:, None]
            )
            three = []
            for o in (-0.8, 0.0, 0.8):
                q = (p + o * size * side).clip((1, 1), (self.w - 2, self.h - 2))
                g = np.moveaxis(self.near(q) - 0.5, -1, 0)[::-1]
                rgb = sampled(self.idea.picture[1].astype(np.float32), g)
                wish = ndi.gaussian_filter1d(seen(bytes_of(rgb)), 3, axis=0) + part.wish
                is_ = ndi.gaussian_filter1d(sampled(canvas, (q / 2 - 0.25).T[::-1]), 3, axis=0)
                three.append((q, wish, np.linalg.norm(wish - is_, axis=1)))
            far = 7.5 - 3 * part.matters
            if (
                all((e > far).mean() > 0.6 for _, _, e in three)
                and np.ptp([np.median(g, 0) for _, g, _ in three], axis=0).max() < 4
            ):
                three, wide = [three[1]], 2.0
            else:
                wide = 1.0
            for q, wish, e in three:
                runs = np.flatnonzero(
                    np.diff(np.r_[0, ndi.binary_closing(e > far, iterations=3).astype(int), 0])
                ).reshape(-1, 2)
                for i, j in runs:
                    for a in np.linspace(i, j, max(1, math.ceil((j - i) * 3 / most)) + 1).astype(int)[:-1]:
                        b = min(j, a + int(most / 3) + 4)
                        if (b - a) * 3 > 5 * size:
                            todo.append(
                                (float(e[a:b].mean()) * (b - a), q[a:b], np.median(wish[a:b], 0), wide * size)
                            )
        todo = sorted(todo, key=lambda x: -x[0])[: int(10 + 30 * part.matters)]
        layer = self.over or self.paint_on
        while todo:
            i = int(
                np.argmin(
                    [
                        min(np.linalg.norm(x[1][0] - self.pen), np.linalg.norm(x[1][-1] - self.pen))
                        for x in todo
                    ]
                )
            )
            _, p, lab, wide = todo.pop(i)
            p = p if np.linalg.norm(p[0] - self.pen) <= np.linalg.norm(p[-1] - self.pen) else p[::-1]
            p = p[np.linspace(0, len(p) - 1, max(4, min(20, len(p) // 4))).astype(int)]
            self.colour = self.mix(lab, p[0], 3.0)
            press = np.interp(np.linspace(0, 1, len(p)), (0, 0.1, 0.8, 1), (0.6, 0.95, 0.9, 0.5))
            for k in range(2):
                got = self.stroke(
                    layer, "round", np.column_stack([p, press]), wide, self.colour[0], again=k > 0
                )
                if (
                    got is None
                    or k
                    or float(np.linalg.norm(got[1][:, :2] - p, axis=1).mean())
                    < max(0.45 * wide, 2.5 / self.view.zoom)
                    or self.chance.random() > 1.5 * self.me.undoes
                ):
                    break
                self.undo()  # it went beside the edge
            self.count["edges drawn again"] += 1
        self.marks(part)

    def tone(self, part):
        """the whole of it has the wrong colour: a thin coat over it, of what it lacks, so that what is
        below stays"""
        off, part.amiss, part.last, part.call = part.amiss, None, self.turn, 1.0
        part.toned += 1
        on = self.idea.on_map(part, False)
        on = on if on.sum() > 8 else self.idea.on_map(part)
        inner = ndi.binary_erosion(on)
        on = inner if inner.sum() > 12 else on
        at = np.argwhere(on)[:, ::-1] * self.idea.k + 0.5 * self.idea.k
        if len(at) < 3:
            return
        _, wide, axes = np.linalg.svd(at - at.mean(0), full_matrices=False)
        ahead = axes[0] if wide[0] > 2.2 * wide[1] else np.array([math.cos(-0.3), math.sin(-0.3)])
        ahead = ahead if ahead[0] > 0 else -ahead
        across = np.array([-ahead[1], ahead[0]])
        u, v = at @ ahead, at @ across
        width = float(np.clip(0.4 * part.wide, 12, 110))
        have = self.small()[on].mean(0)
        brush = means.BY.get(self.by(part), means.BY["general"])[0]
        self.go_to(at, width)
        self.colour = self.mix((have - 2.2 * off).clip((3, -60, -60), (99, 60, 60)), at[0], 1.5)
        for n, row in enumerate(np.arange(v.min() + 0.3 * width, v.max() + 0.3 * width, 0.75 * width)):
            its = np.sort(u[np.abs(v - row) < 0.3 * width])
            if len(its) < 2:
                continue
            cuts = np.flatnonzero(np.diff(its) > 0.6 * width + 2 * self.idea.k)
            for a, b in zip(np.r_[0, cuts + 1], np.r_[cuts, len(its) - 1], strict=True):
                start, stop = its[a] + 0.3 * width, its[b] - 0.3 * width
                while stop - start > 0.4 * width:
                    end = min(stop, start + width * float(self.chance.uniform(4, 8)))
                    t = np.linspace(start, end, 8)[:: 1 if n % 2 else -1]
                    line = (
                        np.outer(t, ahead)
                        + (row + np.linspace(0, 1, 8)[:, None] * self.chance.normal(0, 0.08) * width) * across
                    )
                    self.stroke(
                        self.over or self.paint_on,
                        brush,
                        np.column_stack([line, np.full(8, 0.9)]),
                        width,
                        self.colour[0],
                        0.32,
                    )
                    start = end
        self.count["thin coats"] += 1
        self.marks(part)

    def touch(self, part):
        """the last few strokes on a thing: the light on single hairs, stars, glitter. Each where the
        picture has it most"""
        _, brush, size, long, many, opacity, lift = means.TOUCHES[self.made[part]]
        part.touched, part.last, part.call = True, self.turn, 1.0
        if brush not in self.there:
            return
        goal, number = self.goal()
        on, k = ndi.binary_erosion(number == self.parts.index(part), iterations=2), 1 / EYE
        if on.sum() < 40:
            return
        light = goal[..., 0]
        # only against what is beside it on the same thing, not against what is behind it
        inside = on.astype(np.float32)

        def mean(s):
            return ndi.gaussian_filter(light * inside, s) / np.maximum(ndi.gaussian_filter(inside, s), 1e-3)

        band = np.where(on, mean(1.0) - mean(9.0), -99)
        angle = along(goal, max(3.0, size * k), -0.5, 0.35)
        room = int(np.clip(on.sum() * EYE * EYE / (size * size * long) * 0.5, 2, many))
        root, spots = self.root(part), []
        for _ in range(room):
            y, x = np.unravel_index(
                int((band * self.chance.uniform(0.7, 1.0, band.shape)).argmax()), band.shape
            )
            # light only where there is light
            if band[y, x] < (-90 if brush == "stars" else 0.8 if brush in means.GROWS else 3.0):
                break
            spots.append((x, y))
            # they don't cross each other
            r = int(max(2, 0.6 * size * k * (2 if brush == "stars" else 1 if brush in means.GROWS else long)))
            band[max(0, y - r) : y + r + 1, max(0, x - r) : x + r + 1] = -99
        if not spots:
            return
        spots = np.array(spots)
        self.go_to(spots * EYE, size)
        layer = self.over or self.paint_on
        while len(spots):  # from one to the next
            i = int(np.linalg.norm(spots * EYE - self.pen, axis=1).argmin())
            (x, y), spots = spots[i], np.delete(spots, i, 0)
            # in a wet street lights run down, on water and snow they lie flat
            a = {"wet": math.pi / 2, "water": 0.0, "snow": 0.0}.get(self.made[part], float(angle[y, x]))
            a, middle = a + self.chance.normal(0, 0.12), np.array([x, y]) * EYE
            ahead = np.array([math.cos(a), math.sin(a)])
            ahead = ahead if ahead @ (middle - root) >= 0 or brush not in means.GROWS else -ahead
            t = np.linspace(-0.3, 0.7, 8)[:, None]
            far = long * size * self.chance.uniform(0.7, 1.25)
            line = (
                middle + t * far * ahead + np.outer(np.sin(2.5 * t[:, 0]), (-ahead[1], ahead[0])) * 0.06 * far
            )
            press = np.interp(
                t[:, 0],
                (-0.3, -0.2, 0.1, 0.7),
                (0.6, 1, 0.9, 0.3) if brush in means.GROWS else (0.9, 1, 1, 0.9),
            )
            lab = goal[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].reshape(-1, 3).mean(0)
            lab[0] += lift
            self.colour = self.mix(lab.clip((0, -80, -80), (99, 80, 80)), middle, 3.5)
            self.stroke(
                layer,
                brush,
                np.column_stack([line, press]),
                size * self.chance.uniform(0.85, 1.15),
                self.colour[0],
                opacity,
            )
        self.count["last touches"] += 1
        self.marks(part)

    def blend(self, part):
        """a few strokes with a dry brush over its edge, where it meets something else"""
        on = self.idea.on_map(part)
        edge = np.argwhere(on & ~ndi.binary_erosion(on))[:, ::-1]
        if len(edge) < 12:
            return
        size, k = float(np.clip(0.2 * part.wide, 12, 40)), self.idea.k
        self.say(f"{part.name}: lose its edge")
        self.go_to(edge * k, size)
        layer, middle = self.over or self.paint_on, edge[self.chance.integers(len(edge))]
        for _ in range(int(np.clip(len(edge) * k / size / 1.5, 4, 22))):
            near = edge[np.argsort(np.linalg.norm(edge - middle, axis=1))[: max(6, int(2.2 * size / k))]] * k
            c, (_, _, axes) = near.mean(0), np.linalg.svd(near - near.mean(0), full_matrices=False)
            t = np.linspace(-1.1, 1.1, 7)[:, None]
            line = c + t * axes[0] * size + np.sin(3 * t) * axes[1] * 0.12 * size
            self.stroke(
                layer,
                "smudge" if "smudge" in self.there else "blender",
                np.column_stack([line, np.interp(t[:, 0], (-1.1, 0, 1.1), (0.4, 0.8, 0.35))]),
                size,
                (128, 128, 128),
                0.7,
            )
            far = np.linalg.norm(edge - middle, axis=1)
            middle = (
                edge[int(np.abs(far - 1.3 * size / k).argmin())]
                if self.chance.random() < 0.8
                else edge[self.chance.integers(len(edge))]
            )
        self.count["edges softened"] += 1

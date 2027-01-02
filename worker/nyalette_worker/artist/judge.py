# SPDX-License-Identifier: GPL-3.0-or-later
"""What she sees when she looks at it: what is off, what disturbs her, and what she wants to do next."""

import math
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi

from ..hand import bytes_of
from ..speedpaint import blur
from . import means
from .colours import seen
from .easel import EYE
from .idea import JUST
from .means import LEVELS
from .sketch import Sketch

BLURS = (26, 12, 6, 2.6)  # how finely she looks, in pixels of the drawing: a small thing needs a closer look

BUSY = 2.7  # with more than this to see in it, a part isn't done with a few broad strokes, see Part.busy

MOST = np.array([12, 7, 9])  # so far from the reference a colour of hers may be on purpose

HOLE = 9.0  # something this far off, as she sees it, is not a nuance any more but a hole


def changed(a, b, much=0.02):
    """the part of a map that differs from another one, as slices, or None"""
    off = np.abs(a - b).max(2) > much
    rows, columns = np.flatnonzero(off.any(1)), np.flatnonzero(off.any(0))
    return (slice(rows[0], rows[-1] + 1), slice(columns[0], columns[-1] + 1)) if len(rows) else None


def grown(part, by, shape):
    return tuple(slice(max(0, x.start - by), min(n, x.stop + by)) for x, n in zip(part, shape, strict=False))


@dataclass
class Intention:
    part: object
    level: int
    say: str
    again: bool = False
    score: float = 0.0


class Judge(Sketch):
    # ---- stepping back
    def step_back(self, why):
        self.straight()
        if self.view.mirrored and self.chance.random() < 0.7:
            self.see(self.view.mirror())
        if self.view.zoom > 1.6 * self.view.fits and self.chance.random() < 0.4:
            self.see(self.view.wheel(self.view.on_page(self.rest), 1.15 * self.view.fits))
            if not self.view.shows([(self.w / 2, self.h / 2)], 0.3):
                self.see(self.view.drag((self.w / 2, self.h / 2), near=0.06))
        else:
            self.see(self.view.fit())
        self.say(f"look at the whole: {why}")
        took = self.about(3.2, 0.35)
        if self.paint_on is not None and self.chance.random() < self.me.stamps:
            self.see(self.view.stamp())
            self.count["as small as a stamp"] += 1
            took = self.about(6.0, 0.5)
        self.add("look", took)
        self.stale, self.fresh, self.last, self.looked = 0, True, None, self.turn
        self.count["looked"] += 1

    def mirror(self, part):
        """mirrored, a face looks new, and what is crooked in it shows. She goes on like that for a while"""
        self.see(self.view.mirror())
        self.clock += self.about(0.5)
        middle = self.idea.put(part, [part.middle])[0]
        if not self.view.shows([middle], 0.3):
            self.see(self.view.drag(middle, near=0.1))
        self.say(f"mirror it, to see {part.name} with fresh eyes")
        self.add("look", self.about(2.2, 0.4))
        wrong = [
            p
            for p in part.all()
            if p.placed
            and p.off > JUST * 1.1 * (1 + 30 / p.size) * float(np.exp(self.chance.normal(0, 0.25)))
        ]
        wrong = [(p, w) for p in sorted(wrong, key=lambda p: -p.off * p.matters) if (w := self.wrong_with(p))]
        for p, words in wrong[:2]:
            self.say(f"{p.name} is {words}")
            self.count["seen in the mirror"] += 1
            if self.paint_on is None:
                self.lasso(p)
            else:  # in paint she doesn't move it, she paints it again where it should be
                self.idea.learn(p, float(self.chance.uniform(0.1, 0.4)))
                p.again, p.last, p.call = 0, min(p.last, self.turn - 1), 4.0
        found = bool(wrong)
        if not wrong and self.paint_on is not None:  # everything is in its place, but something may look odd
            fields, number = self.errors()
            odd = {}
            for q in part.all():
                on = number == self.parts.index(q)
                if q.level > 2 and q.again < 2 and on.sum() > 20:
                    blur_ = int(np.abs(np.log(np.array(BLURS) / (0.28 * self.width(q, q.level)))).argmin())
                    odd[q] = (
                        float(np.percentile(np.linalg.norm(fields[blur_][on], axis=1), 85))
                        / LEVELS[q.level][4]
                        * (0.4 + q.matters)
                    )
            if odd and max(odd.values()) > 1.5:
                q = max(odd, key=odd.get)
                self.say(f"{q.name} looks odd")
                q.level = q.level - 1
                q.trying = 0
                q.last = min(q.last, self.turn - 3)
                q.call = 5.0
                found = True
        # she doesn't do it again soon if it was for nothing
        self.patience = 1.0 if found else 2.0 * self.patience
        self.looked = self.turn

    def think(self):
        """now and then she really thinks about what she sees. advice: somebody who looks at it with her,
        see eyes.py"""
        self.leant += 1
        if self.advice is None or self.leant not in (2, 4, 6, 9, 12, 15, 18):
            return
        names = {
            1: "one flat shape",
            2: "light and shadow are in",
            3: "its form is there",
            4: "details are in",
            5: "worked out",
        }
        far = "; ".join(f"{p.name}: {names[p.level]}" for p in self.parts if p.level)
        said = self.advice(
            self.page.flat(self.all),
            f"You have been at it for {self.clock / 60:.0f} minutes. How far you are: {far}.",
        )
        if not said:
            return
        self.add("look", float(said.get("seconds", 8)) * self.chance.uniform(0.5, 0.9))
        by, meant = {p.name: p for p in self.parts}, {}
        for b in [b for b in said["bothers"] if b["part"] in by][:3]:
            p, what, much = by[b["part"]], b["what"], float(np.clip(b["much"], 0.2, 2))
            self.say(f"{p.name}, {what}: {b['words']}")
            self.count["thought of"] += 1
            p.call = 4.0
            if what != "softer edge":
                meant[p] = what
            lab = (
                self.idea.on_map_colours()[self.idea.on_map(p)].mean(0)
                if self.idea.on_map(p).any()
                else np.zeros(3)
            )
            lean = {
                "darker": (-6, 0, 0),
                "lighter": (6, 0, 0),
                "warmer": (0, 2.4, 7),
                "colder": (0, -1.6, -7),
                "stronger colour": (0, *0.35 * lab[1:]),
                "greyer": (0, *-0.35 * lab[1:]),
            }.get(what)
            if lean is not None:
                lean = self.beyond(p, much * np.array(lean))
                for q in p.all():
                    q.wish = self.within(q, (q.wish + lean).clip(-MOST, MOST))
                    q.again = 0
                    q.error = q.error * 0.3
                # behind the main thing she goes over all of it again, and not into the gaps
                if p.matters < 0.45 and p.level > 2:
                    p.level, p.trying = 2, 0
            elif what in ("larger", "smaller", "move it"):
                if p.off > 0.5 * JUST:
                    self.idea.learn(p, 0.2)
                    p.again = 0
            elif what == "more detail":
                p.more = min(p.more + 1, 2)
                p.level = min(p.level, self.cap(p) - 1)
            elif what == "simpler":
                p.more = max(p.more - 1, -2)
                p.level, p.trying = min(p.level, 1), 0
            elif what == "softer edge":
                self.soften.append(p)
            else:
                p.level, p.trying, p.again = max(1, min(p.level, self.cap(p)) - 2), 0, 0
        if said["next"] in by:
            first = by[said["next"]]
            first.call = max(first.call, 2.0)
            self.say(f"next: {said['next']}")
            meant = {q: meant[q] for q in sorted(meant, key=lambda q: q is not first)}
        self.meant = [(q, what in ("paint it again", "more detail", "simpler")) for q, what in meant.items()]
        self.enough = bool(said["stop"]) and not said["bothers"]

    def beyond(self, part, wish):
        """what is left of a wish for a colour once it looks as it was meant to: whoever finds the snow too
        dark while it is darker than in the reference only wants it to be right"""
        on, far = self.idea.on_map(part), float(np.linalg.norm(wish))
        if not on.any() or far < 1e-6:
            return wish
        off = (self.small()[on] - self.idea.on_map_colours()[on]).mean(0)
        return wish * float(np.clip(1 + off @ wish / far**2, 0, 1))

    def within(self, part, wish):
        """a wish for a colour, but no stronger than the strongest that the reference has in this thing"""
        on = self.idea.on_map(part)
        if not on.any():
            return wish
        its = self.idea.on_map_colours()[on] - part.wish
        most = (1.5 if part.kind == "light" else 1.1) * float(
            np.percentile(np.hypot(its[:, 1], its[:, 2]), 95)
        ) + 1.2
        mean = its.mean(0)[1:]
        aim = mean + wish[1:]
        return np.r_[wish[0], aim * min(1.0, most / max(float(np.hypot(*aim)), 1e-6)) - mean]

    def judge_colours(self):
        """with everything around them, colours look different than they did when she mixed them. Nobody
        sees all of that at once: one thing strikes her, or two or three, and the worst one first"""
        canvas, true, found = self.small(), self.idea.on_map_colours(), []
        for p in self.parts:
            if not p.level or p.toned > 1:
                continue
            on = self.idea.on_map(p, False)
            on = on if on.sum() > 8 else self.idea.on_map(p)
            if on.sum() < 8:
                continue
            off = canvas[on].mean(0) - true[on].mean(0)
            if np.linalg.norm(off) > 3.4 + 2.0 * self.chance.random() + 2.5 * (1 - p.matters):
                found.append(
                    (float(np.linalg.norm(off)) * (0.35 + p.matters) * (p.size / self.side) ** 0.5, p, off)
                )
        found.sort(key=lambda x: -x[0])
        for _, p, off in found[: 1 + int(self.chance.binomial(2, 0.5))]:
            p.error = p.error * float(self.chance.uniform(0.0, 0.3))
            words = (
                "too light"
                if off[0] > 2.5
                else "too dark"
                if off[0] < -2.5
                else "too warm"
                if off[2] > 2.5
                else "too cold"
                if off[2] < -2.5
                else "the wrong colour"
            )
            self.say(f"{p.name}: {words}")
            self.count["colours seen wrong"] += 1
            # what is only one flat shape so far gets the right colour when she goes on with it
            if p.level > 1:
                p.amiss = off
            p.call = max(p.call, 2.5)

    # ---- lines that still show
    def lines_left(self, done=False):
        """where the paint is done, lines that still show through disturb. She takes the eraser to them"""
        if self.sketch is None or not self.ink:
            return
        goal, number = self.goal()
        canvas, k = self.canvas(), 1 / EYE
        around = np.repeat(np.repeat(ndi.median_filter(canvas[::2, ::2, 0], 7), 2, 0), 2, 1)
        around = around[: canvas.shape[0], : canvas.shape[1]]
        dark = ndi.minimum_filter(canvas[..., 0], 3) - around
        light = ndi.maximum_filter(canvas[..., 0], 3) - around  # on a night sky a pencil is light
        found = {}
        for x in self.ink:
            p = x[1].clip((3, 3), (self.w - 4, self.h - 4))
            at = (
                (p[:, 1] * k).astype(int).clip(0, number.shape[0] - 1),
                (p[:, 0] * k).astype(int).clip(0, number.shape[1] - 1),
            )
            on = self.parts[max(0, int(np.median(number[at])))]
            if on.level < (1 if done else 2):
                continue
            # in a sky a line shows even where the sky came out lighter than meant
            plain = on.kind in ("ground", "light")
            off = np.median(canvas[at][:, 0] - goal[at][:, 0])
            if (
                off < -3.5
                or (plain and np.median(dark[at]) < -2)
                or (np.median(light[at]) > 2 and (plain or off > 2))
            ):
                found.setdefault(on, []).append(x)
        if not found:
            return
        for on, those in sorted(found.items(), key=lambda x: -len(x[1]) * (1.5 - x[0].matters))[:2]:
            self.rub_out(on, those)

    def rub_out(self, on, those):
        self.say(f"{on.name}: the lines still show")
        size = float(np.clip(9 * np.mean([x[2] for x in those]), 22, 60))
        self.go_to(np.vstack([x[1] for x in those]), size)
        at = self.pen
        for _ in range(14):
            if not those:
                break
            x = min(those, key=lambda x: min(np.linalg.norm(x[1][0] - at), np.linalg.norm(x[1][-1] - at)))
            those = [y for y in those if y is not x]
            self.ink = [y for y in self.ink if y is not x]
            p = x[1] if np.linalg.norm(x[1][0] - at) <= np.linalg.norm(x[1][-1] - at) else x[1][::-1]
            self.stroke(self.sketch, "round", np.column_stack([p, np.full(len(p), 0.8)]), size, None, 1.0)
            self.count["lines rubbed out"] += 1
            at = p[-1]

    # ---- how far off it is
    def goal(self):
        """her idea of the whole picture, as she sees it, EYE times smaller. Only thought through again
        when it changes"""
        key = self.idea.version, tuple(tuple(p.wish + p.error) for p in self.parts)
        if self.thought is None or self.thought[0] != key:
            rgb, source = self.idea.colours(self.all, EYE)
            number = np.full(rgb.shape[:2], -1, np.int16)
            g = np.moveaxis(source / self.idea.k - 0.5, -1, 0)[::-1].round().astype(int)
            g = g[0].clip(0, self.idea.shape[0] - 1), g[1].clip(0, self.idea.shape[1] - 1)
            for i, p in enumerate(self.parts):
                number[p.mask[g]] = i
            self.thought = key, seen(bytes_of(rgb)), number
        return self.thought[1:]

    def errors(self):
        """how far the canvas is from her idea, as she sees it, at four grades of fineness"""
        goal, number = self.goal()
        canvas = self.canvas()
        h, w = min(goal.shape[0], canvas.shape[0]), min(goal.shape[1], canvas.shape[1])
        d = canvas[:h, :w] - goal[:h, :w]
        new = changed(d, self.off[0]) if self.off is not None else None
        if self.off is None or (
            new is not None and (new[0].stop - new[0].start) * (new[1].stop - new[1].start) > 0.5 * h * w
        ):
            self.off = d, [blur(d, s / EYE) for s in BLURS]
        elif new is not None:  # she only looks again where something has changed
            self.off[0][new] = d[new]
            for s, field in zip(BLURS, self.off[1], strict=True):
                far = int(4 * s / EYE + 1)
                part = grown(new, far, (h, w))
                around = grown(part, far, (h, w))
                inside = tuple(
                    slice(p.start - a.start, p.stop - a.start) for p, a in zip(part, around, strict=True)
                )
                field[part] = blur(self.off[0][around], s / EYE)[inside]
        return self.off[1], number[:h, :w]

    def marks(self, part):
        """she knows how it looked when she left it"""
        fields, number = self.errors()
        for p in part.all():
            on = number == self.parts.index(p)
            p.left = float(np.linalg.norm(fields[2][on], axis=1).mean()) if on.any() else 0.0

    def done(self, r, step, shape):
        """how far each place is worked out, for a part of the canvas that is `step` times smaller"""
        _, number = self.goal()
        levels = np.array([p.level for p in self.parts] + [0])
        y = ((np.arange(shape[0]) * step + r.y0 + step / 2) / EYE).astype(int).clip(0, number.shape[0] - 1)
        x = ((np.arange(shape[1]) * step + r.x0 + step / 2) / EYE).astype(int).clip(0, number.shape[1] - 1)
        return levels[number[np.ix_(y, x)]]

    def holes(self, part, fields=None, number=None):
        """places in a part where something quite different still shows through, and how wide they are:
        only if they are few"""
        if part.level < 1:
            return None
        if fields is None:
            fields, number = self.errors()
        on = number == self.parts.index(part)
        wrong = on & (np.linalg.norm(fields[2], axis=2) > HOLE)
        share = wrong.sum() / max(1, on.sum())
        if wrong.sum() * EYE * EYE < 500 or not 0.004 < share < 0.35:
            return None
        deep = ndi.distance_transform_edt(wrong)
        return wrong, float(np.clip(2.6 * np.percentile(deep[wrong], 85) * EYE, 7, self.width(part, 2)))

    def spot(self, wrong):
        """where most of this is, but rather near the pen than far away"""
        y, x = np.mgrid[: wrong.shape[0], : wrong.shape[1]] * EYE
        much = ndi.uniform_filter(wrong.astype(np.float32), max(3, int(0.08 * self.side / EYE))) * np.exp(
            -np.hypot(x - self.pen[0], y - self.pen[1]) / (0.3 * self.side)
        )
        at = np.unravel_index(int((much * (wrong + 0.01)).argmax()), much.shape)
        return np.array([at[1], at[0]], float) * EYE

    # ---- what to do next
    def choose(self):
        """the next intention, from what looks wrong, what matters, and where she is"""
        fields, number = self.errors()
        while self.meant:  # she does what she has just decided to do
            p, further = self.meant.pop(0)
            if p.of is not None and p.of.level < 1:
                continue
            return Intention(p, int(np.clip(p.level + further, 1, self.cap(p))), "", not further)
        index = {p: i for i, p in enumerate(self.parts)}
        boxes = ndi.find_objects(number + 1, max_label=len(self.parts))
        front = np.average(
            [p.level for p in self.parts],
            weights=[p.whole.sum() ** 0.5 * (0.4 + p.matters) for p in self.parts],
        )
        found = []
        for p in self.parts:
            if p.of is not None and p.of.level < 1:
                continue  # first there has to be the thing that it is a part of
            own = [index[q] for q in (p.all() if p.level < 1 else [p]) if boxes[index[q]] is not None]
            if not own:
                continue
            at = tuple(
                slice(min(boxes[i][k].start for i in own), max(boxes[i][k].stop for i in own)) for k in (0, 1)
            )
            on = np.isin(number[at], own)
            if on.sum() < 12:
                continue
            core = ndi.binary_erosion(on)
            on = core if core.sum() > 12 else on
            middle = self.idea.put(p, [p.middle])[0]
            near = (
                math.exp(-float(np.linalg.norm(middle - self.pen)) / (0.45 * self.side))
                if self.last is not None
                else 1.0
            )
            # from a few steps away a large place that is wrong is what one sees first
            area = on.sum() / number.size
            large = float(np.clip((0.04 / area) ** 0.25, 0.65, 1.0))
            for level in range(max(1, p.level), min(self.cap(p), p.level + 1) + 1):
                again = level <= p.level
                fine = LEVELS[level][4] * (1.25 - 0.4 * p.matters) * large
                fine *= self.calm(p) if level in (2, 3) else 1.0
                d = fields[int(np.abs(np.log(np.array(BLURS) / (0.28 * self.width(p, level)))).argmin())][at][
                    on
                ]
                field = np.linalg.norm(d, axis=1)
                hurt = (
                    float(np.linalg.norm(fields[2][at][on], axis=1).mean()) - p.left
                    if again and p.level > 1
                    else 0.0
                )
                if again and hurt > 1.3 * (1 + p.hurts):
                    need = min(1.0, 0.25 * hurt)
                # she only doubts something when she looks at it with fresh eyes, and when it is clearly off
                elif again:
                    if p.last > self.looked or p.again > 2:
                        continue
                    # where more paint is coming anyway she doesn't mind
                    if level == p.level == self.cap(p) and p.closed < 2:
                        holes = self.holes(p, fields, number)
                        if holes is not None:
                            share = holes[0].sum() / max(1, (number == index[p]).sum())
                            here = (
                                math.exp(
                                    -float(np.linalg.norm(self.spot(holes[0]) - self.pen))
                                    / (0.25 * self.side)
                                )
                                if self.last is not None
                                else 1.0
                            )
                            found.append(
                                Intention(
                                    p,
                                    min(2, self.cap(p)),
                                    "holes",
                                    True,
                                    min(0.8, 0.3 + 5 * share)
                                    * (0.3 + p.matters) ** 0.7
                                    * (0.2 + 0.8 * here)
                                    * p.call,
                                )
                            )
                    whole = float(np.linalg.norm(d.mean(0))) / fine
                    spots = float((field > 2.2 * fine).mean())
                    need = max(whole - 0.8, 0) + max(spots - 0.3, 0) * 2
                    need = 0.0 if need < 0.1 else min(1.0, 0.35 + need)
                else:
                    much, share = float(np.maximum(field - fine, 0).mean()), float((field > fine).mean())
                    need = 1.0 if p.level < 1 else much / (much + 2.5) * min(1, 3 * share)
                if need < 0.06:
                    continue
                behind = math.exp(0.85 * (front + 1 - level))
                weight = (0.12 + p.matters) ** (0.7 if level < 3 else 1.3)
                if level < 5:
                    weight *= float(np.clip((area / 0.05) ** 0.4, 0.8, 1.9))
                same = (
                    0.5
                    if p is self.last
                    else 1.25
                    if self.last is not None and self.touches(p, self.last)
                    else 1.0
                )
                rested = 1 - 0.55 * math.exp(-(self.turn - p.last) / 3.0) if p.last > 0 else 1.0
                pair = (
                    3.0
                    if self.last is not None and p in self.twins(self.last) and p.level < self.last.level
                    else 1.0
                )
                found.append(
                    Intention(
                        p,
                        level,
                        "hurt" if again and hurt > 1.3 * (1 + p.hurts) else "",
                        again,
                        need * behind * weight * (0.35 + 0.65 * near) * same * rested * pair * p.call,
                    )
                )
        late = self.strokes > 0.85 * self.most  # the evening is over soon
        for p in self.parts:
            if boxes[index[p]] is None or not p.level:
                continue
            near = math.exp(
                -float(np.linalg.norm(self.idea.put(p, [p.middle])[0] - self.pen)) / (0.45 * self.side)
            )
            if p.amiss is not None:
                found.append(
                    Intention(
                        p,
                        p.level,
                        "tone",
                        True,
                        (0.4 + p.matters)
                        * min(1.5, float(np.linalg.norm(p.amiss)) / 4)
                        * (0.35 + 0.65 * near),
                    )
                )
            if (
                not p.cut
                and p.kind in ("building", "object")
                and self.made[p] in ("general", "metal", "wood", "glow")
                and p.level >= min(self.cap(p), 3)
                and self.lines
                and self.lines.get(p.name)
            ):
                found.append(
                    Intention(
                        p, p.level, "edges", True, 0.6 * (0.35 + p.matters) * (0.35 + 0.65 * near) * p.call
                    )
                )
            # a few last touches, when the rest stands
            if (
                (front > 2.6 or late)
                and (self.stale > 30 or late)
                and self.made[p] in means.TOUCHES
                and not p.blurred
                and not p.touched
                and (p.level >= self.cap(p) or late)
            ):
                found.append(
                    Intention(
                        p,
                        p.level,
                        "touches",
                        True,
                        (2.0 if late else 0.5 * min(1, front - 2.6))
                        * (0.3 + p.matters)
                        * (0.35 + 0.65 * near)
                        * p.call,
                    )
                )
        if not found:
            return None
        s = np.array([f.score for f in found])
        if s.max() < 0.02:
            return None
        w = (s / s.max()) ** 5
        return found[int(self.chance.choice(len(found), p=w / w.sum()))]

    def width(self, part, level):
        k, low, high, _, _ = LEVELS[level]
        return means.way(self.by(part), level, float(np.clip(k * part.wide, low, high)))[1]

    def by(self, part):
        """what its brushes are chosen by"""
        made = self.made[part]
        return "blurred" if part.blurred and made not in means.CLEAR else made

    def calm(self, part):
        """how far off is fine, as a share of the usual: in a large shape with quiet colours one sees
        less than that"""
        if part.calm is None:
            on = self.idea.on_map(part, False)
            its = self.idea.on_map_colours()[on]
            quiet = (
                float(np.percentile(np.linalg.norm(its - its.mean(0), axis=1), 90)) / 11
                if len(its) > 20
                else 1.0
            )
            part.calm = float(np.clip(quiet, 0.45, 1.0)) if part.size > 0.22 * self.side else 1.0
        return part.calm

    def cap(self, part):
        """how far it is worth working out: for what it is, and for what there is to see in it"""
        m = part.matters
        more = part.more + (m < 0.45 and part.busy > BUSY and part.size > 0.12 * self.side)
        return int(np.clip((2 if m < 0.22 else 3 if m < 0.45 else 4 if m < 0.7 else 5) + more, 2, 5))

    def twins(self, a):
        """the other eye, the other ear"""
        return [
            p
            for p in self.parts
            if p is not a
            and p.of is a.of
            and p.kind == a.kind
            and a.of is not None
            and p.name.split()[-1] == a.name.split()[-1]
        ]

    def touches(self, a, b):
        if a is b or a.of is b or b.of is a or (a.of is b.of and a.of is not None):
            return True
        key = frozenset((id(a), id(b)))
        if key not in self.beside:
            self.beside[key] = bool((ndi.binary_dilation(a.whole, iterations=3) & b.whole).any())
        return self.beside[key]

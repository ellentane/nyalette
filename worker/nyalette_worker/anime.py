# SPDX-License-Identifier: GPL-3.0-or-later
"""Paints a picture the way anime is illustrated.

First comes a loose sketch, and over it clean lines with a pen. Below the lines one thing after the other gets
its flat colour, then shadows with hard edges, and then what is soft: the sky, cheeks, the glow of a lamp.
Small brushes finish it, most of all where people look, and then highlights are set over the lines. At the
very end comes a look at all of it together, and what doesn't fit yet is painted over.

Lines, colours and what lies over the lines are on layers of their own, so somebody can go on drawing in each.
"""

import itertools
import math

import numpy as np
from PIL import Image, ImageDraw
from scipy import fft
from scipy import ndimage as ndi

from .drawing import Rect
from .hand import PEN, Way, bytes_of, in_order, seen
from .pixels import on_white
from .speedpaint import (
    BETTER,
    CLOSELY,
    DETAIL,
    ERASER,
    EYES,
    PLAIN,
    PLAN,
    SKETCH,
    SMALL,
    TONE,
    Painter,
    depth,
    part,
)
from .strands import between, ridges, strands, traced, widths

INK, FLATS = "Inking the lines", "Laying in flat colours"
SHADE, SOFT, SHINE = "Painting the shadows", "Softening the light", "Adding highlights"
TOUCH = "Touching it up"

PALE = 88  # how light the canvas is that lines are drawn on
LEAD = 104, 138, 196  # anime is sketched with a blue pencil
SIDE = 890  # a picture as large as a square with this side has lines about as wide as
THICK = 0.7, 1.0, 1.6, 2.4  # these, in pixels, and
WEAK, STRONG = 2.2, 3.4  # they are darker than what is beside them by about this, see strands.traced
WIDEST, FAINT = 3.4, 5  # what is wider or hardly darker is a shadow, and a brush paints it,
BLACK, BROAD = 32, 9  # unless it is as dark as this: then it may be so wide, like a cable
SHORT, FACE = 9, 18  # so are shorter ones. In a face only long ones are drawn: its eyes are painted
CORNER = 65  # nobody draws round a corner that is sharper than this, in degrees
CLOSE = 4.5  # how close two lines can be to each other
FEW, FINE = 0.03, 0.006  # how much two colours have to differ, to be two planes: at first and later
CRUMB, RIM = 5, 9  # what is left of a line beside it is smaller than this, and hardly lighter
SMALLER, SHINES, GLINTS = 0.008, 14, 200  # a glint is no wider than this, so much lighter, and there are few
BRIGHT, CROWD = 80, 0.2  # it is at least this light, and no more than this around it is as light as it is

FLAT = Way("marker", short=0.8, even=3, long=12, like=5, keep=1.2, rough=0, thin=(0.1, 0.1), taper=0, cover=1)
CEL = Way("round", short=0.8, even=3, long=14, like=5, keep=1.2, rough=0, thin=(0.25, 0.25), slim=True)


def planes(rgb, much):
    """a picture as somebody sees it who squints: planes of one colour, and sharp edges between them. That is
    what is left if hardly any pixel may differ from the next one (Xu and others, 2011, "Image smoothing via
    L0 gradient minimization")"""
    x = rgb.astype(np.float32) / 255
    h, w = x.shape[:2]
    first = fft.rfft2(x, axes=(0, 1), workers=4)
    right, down = (np.abs(np.exp(2j * np.pi * f) - 1) ** 2 for f in (fft.rfftfreq(w), fft.fftfreq(h)))
    steep, strict = np.float32(right[None] + down[:, None])[..., None], 2 * much
    while strict < 1e5:
        dx, dy = np.roll(x, -1, 1) - x, np.roll(x, -1, 0) - x
        same = (dx * dx + dy * dy).sum(2) < much / strict
        dx[same] = dy[same] = 0
        back = np.roll(dx, 1, 1) - dx + np.roll(dy, 1, 0) - dy
        both = first + strict * fft.rfft2(back, axes=(0, 1), workers=4)
        x = fft.irfft2(both / (1 + strict * steep), s=(h, w), axes=(0, 1), workers=4).astype(np.float32)
        strict *= 2.4
    return bytes_of(255 * x)


def inked(rgb, matters, shortest=SHORT, faint=FAINT, check=lambda: None):
    """the dark lines of a picture, each with how wide it is at every point, then the same for what is too
    short, and where the lines are. matters: how much people look at each place. shortest: what is shorter is
    a stroke of a brush. faint: what is hardly darker than both sides is for a brush, too. check: called all
    the time, and may raise to end it"""
    (h, w), light = rgb.shape[:2], seen(rgb)[..., 0]
    k, found, brief, there = math.sqrt(h * w) / SIDE, [], [], Image.new("1", (w, h))
    much, pen = ridges(light, [k * s for s in THICK]), ImageDraw.Draw(there)
    # both sides of a lock of hair are lines, and not the lock
    much[between(much, max(1, round(CLOSE * k)))] = 0
    dark = traced(much, WEAK, STRONG)
    for line in strands(dark, round(SHORT * k), CORNER, 99999, check):
        check()
        line, wide, darker = widths(light, line)
        x, y = line.round().astype(int).clip(0, (w - 1, h - 1)).T
        short = np.interp(matters[y, x].mean(), (0.5, 0.8), (SHORT, FACE))
        widest = BROAD if np.median(light[y, x]) < BLACK else WIDEST
        if len(line) < short * k or np.median(wide) > widest * k or np.median(darker) < faint:
            continue
        if len(line) < shortest * k:
            brief.append((line, wide))
            continue
        found.append((line, wide))
        for (a, b), r in zip(itertools.pairwise((line + 0.5).tolist()), wide.tolist(), strict=False):
            pen.line([*a, *b], 1, max(1, round(r)))
    return found, brief, np.asarray(there)


def without(rgb, there, sign=1, bare=None):
    """the colours as if there were no lines, or with -1 no glints: those from all sides meet below them.
    bare: where the paper is empty. Nothing of its colour gets in, so they run on below an outline"""
    k = max(1, round(math.sqrt(there.size) / SIDE))
    rim = math.ceil(1.2 * math.sqrt(there.size) / SIDE)
    hidden, light = ndi.binary_dilation(there, iterations=rim), sign * seen(rgb)[..., 0]
    beyond = there if bare is None else there | ndi.binary_dilation(bare, iterations=rim)
    if (hidden | beyond).all():
        return rgb
    nearest = ndi.distance_transform_edt(hidden | beyond, return_distances=False, return_indices=True)
    filled = bytes_of(ndi.gaussian_filter(rgb[tuple(nearest)].astype(np.float32), (k, k, 0)))
    # only what is clearly lighter doesn't belong to the line. A thin pale rim does: it comes from sharpening
    hidden = beyond | hidden & (light < sign * seen(filled)[..., 0] + RIM)
    out = np.where(hidden[..., None], filled, rgb)
    # crumbs of a line that are left beside it would look like dirt
    light, size = sign * seen(out)[..., 0], (CRUMB * k, CRUMB * k)
    near = ndi.binary_dilation(there, iterations=5 * k)
    crumbs, count = ndi.label(near & (ndi.grey_closing(light, size) - light > FAINT))
    small = np.bincount(crumbs.ravel(), minlength=count + 1) < size[0] * size[1]
    small[0] = False
    closed = ndi.grey_closing(out, (*size, 1)) if sign > 0 else ndi.grey_opening(out, (*size, 1))
    return np.where(small[crumbs][..., None], closed, out)


def glints(rgb, lines, matters):
    """the small lights that somebody sets at the very end, in an eye or on hair, as a map with a number for
    each. lines: where there is a line and so no light. matters: how much people look at each place"""
    light = seen(rgb)[..., 0]
    size = max(3, round(SMALLER * math.sqrt(light.size)))
    stands_out = (light - ndi.grey_opening(light, (size, size))) * ~ndi.binary_dilation(lines)
    there = (stands_out > SHINES) & (light > BRIGHT)
    spots, count = ndi.label(there)
    boxes = ndi.find_objects(spots)
    if not count:
        return spots
    each = np.arange(1, count + 1)
    good = ndi.maximum(stands_out * (0.2 + matters), spots, each) * np.sqrt(np.bincount(spots.ravel())[1:])
    level, best = ndi.mean(light, spots, each), []
    for i in np.argsort(-good):
        around = tuple(slice(max(0, s.start - 3 * size), s.stop + 3 * size) for s in boxes[i])
        if (light[around] > level[i] - 3).mean() < CROWD:
            best.append(each[i])
        if len(best) == GLINTS:
            break
    return spots * np.isin(spots, best)


def touch(at):
    """a small spot as one touch of the pen: its line and how wide it is. at: all its pixels"""
    middle, around = at.mean(0), 2 * math.sqrt(len(at) / math.pi)
    way = np.linalg.eigh(np.cov(at.T) if len(at) > 2 else np.eye(2))[1][:, -1]
    far = (at - middle) @ way
    long = np.ptp(far) + 1
    wide = len(at) / long
    if long < 1.8 * wide:
        return middle + np.outer((-0.1, 0.1), way), around
    part = ((far - far.min()) / long * (n := round(long / wide) + 1)).astype(int)
    return np.array([at[part == i].mean(0) for i in range(n) if (part == i).any()]), 1.1 * wide


class Inker(Painter):
    """draws the lines of a picture with a pen, and sets small lights at the end. guide, scene: as for every
    Painter. layer: the one for the colours; those for lines and highlights are added when it comes to them"""

    shortest, faint = SHORT, FAINT
    shines = True  # small lights are set with the pen as well, each with one touch
    apart = True  # the lines get a layer of their own, and so does what goes over them

    def __init__(self, drawing, layer, guide, scene, seed=None):
        super().__init__(drawing, layer, guide, scene, seed)
        self.step = math.ceil(self.side / PLAN)
        size = -(-drawing.w // self.step), -(-drawing.h // self.step)
        guide = guide if guide.shape[2] == 3 else on_white(guide, scene.paper)
        self.whole_picture = np.asarray(Image.fromarray(guide).resize(size, Image.Resampling.LANCZOS))
        matters = part(scene.focus, Rect(0, 0, *size), size)
        how = self.shortest, self.faint, drawing.krita.check
        self.inks, self.brief, there = inked(self.whole_picture, matters, *how)
        if self.bare is not None:  # a hair on empty paper is a line and nothing else, and no brush goes there
            self.bare |= self.thin & ndi.binary_dilation(there, iterations=2)
            self.deep, self.thin = depth(self.bare), np.zeros_like(self.bare)
        self.coloured = without(self.whole_picture, there, bare=self.bare)
        if self.shines:
            self.glints = glints(self.coloured, there if self.bare is None else there | self.bare, matters)
            self.coloured = without(self.coloured, self.glints > 0, -1)
        self.colours, self.matters = layer, matters
        self.lit = None  # the layer for what goes over the lines

    def look(self, rect=None, step=1):
        """what is painted by now: below the lines only the colours, and above them everything"""
        if self.layer is self.colours:
            return super().look(rect, step)
        picture = 255 if self.scene.paper is None else self.scene.paper
        for layer in self.layers:
            picture = on_white(self.d.read(layer, rect or self.d.all, step), picture)
        return picture

    def above(self, name):
        """a new layer right above the last one of this painting"""
        self.layers.append(self.d.add(f"{self.colours.name}, {name}", "above", self.layers[-1]))
        return self.layers[-1]

    def on_top(self):
        """the layer for what goes over the lines. If they have none of their own, everything is on one: then
        whoever moves something in the finished painting takes all of its paint along"""
        if self.apart and self.lit is None:
            self.lit = self.above("light")
        return self.lit or self.colours

    def inking(self):
        """clean lines, first of what the picture is about. Where one gets thinner, the hand presses less"""
        self.layer, number = self.above("lines") if self.apart else self.colours, self.scene.number
        k = np.array([number.shape[1], number.shape[0]]) / self.whole_picture.shape[1::-1]
        of = {}
        for line, wide in self.inks:
            x, y = (line * k).astype(int).clip(0, np.array(number.shape[::-1]) - 1).T
            of.setdefault(int(np.bincount(number[y, x]).argmax()), []).append((line, self.pen(line, wide)))
        for i in sorted(of, key=lambda i: -self.scene.things[i].main):
            at = np.array(self.whole_picture.shape[1::-1]) / 2 if self.hand.at is None else self.hand.at
            strokes = []
            for line, (points, size, colour) in in_order(of[i], at / self.step):
                turned = np.abs(line[0] + 0.5 - points[0, :2] / self.step).max() > 1.5
                strokes.append((points[::-1] if turned else points, size, colour))
                self.hand.at = strokes[-1][0][-1, :2]
            for some in itertools.batched(strokes, 2 * self.rush, strict=False):
                yield self.send(INK, "ink", some)
        self.layer = self.colours

    def short(self, does):
        """short dark strokes with the tip of the brush, but only where there isn't one yet"""
        now, strokes = seen(self.look(step=self.step)), []
        want = seen(self.whole_picture)
        for line, wide in self.brief:
            points, size, colour = self.pen(line, wide)
            x, y = line.round().astype(int).clip(0, np.array(now.shape[1::-1]) - 1).T
            off, left = (np.linalg.norm(want[y, x] - c, axis=1) for c in (now[y, x], seen(bytes_of(colour))))
            if (off - left).mean() > BETTER:
                strokes.append((points[:, :2], (points, size, colour)))
        at = np.zeros(2) if self.hand.at is None else self.hand.at
        for few in itertools.batched(in_order(strokes, at), 3 * self.rush, strict=False):
            yield self.send(does, "ink", [how for _, how in few])

    def rub_out(self):
        """on empty paper nobody leaves the pencil below the lines"""
        if self.bare is None:
            return
        step = max(1, round(self.side / 200))
        there = self.d.read(self.layer, self.d.all, step)[..., 3] > 0
        if not there.any():
            return
        r, size = Rect.of(there), 0.11 * self.side
        x, y = (
            np.array([r.x0, r.x1]) * step,
            np.arange(r.y0 * step + 0.2 * size, r.y1 * step + size / 2, 0.7 * size),
        )
        for i, down in enumerate(y):
            line = np.column_stack(
                [np.linspace(*x[:: 1 - 2 * (i % 2)], 6), np.linspace(down, down + 0.35 * size, 6)]
            )
            yield self.send(INK, ERASER.brush, [(np.column_stack([line, np.ones(6)]), size, None)])

    def pen(self, line, wide):
        """a line as the pen draws it: its points with the pressure, its size and its colour"""
        h, w = self.whole_picture.shape[:2]
        x, y = line.round().astype(int).clip(0, (w - 1, h - 1)).T
        size, n = float(np.quantile(wide, 0.9)), len(line)
        press = np.interp(wide / size, PEN[1], PEN[0])
        end = np.minimum(np.arange(n), np.arange(n)[::-1]) / min(12, n / 3)
        press = np.minimum(press, 0.4 + 0.6 * end.clip(0, 1))
        few = np.unique(np.linspace(0, n - 1, max(4, n // 4)).astype(int))
        points = np.column_stack([(line[few] + 0.5) * self.step, press[few]])
        return points, size * self.step, np.quantile(self.whole_picture[y, x], 0.4, axis=0)

    def shine(self):
        """the glints that have been left out so far, each with one touch of the pen, and over the lines too.
        Those that people look at come last"""
        found = [], []
        for i, box in enumerate(ndi.find_objects(self.glints), 1):
            if box is not None:
                y, x = np.nonzero(self.glints[box] == i)
                y, x = y + box[0].start, x + box[1].start
                colour = np.quantile(self.whole_picture[y, x], 0.75, axis=0)
                line, wide = touch(np.column_stack([x, y]))
                line = np.column_stack([(line + 0.5) * self.step, np.ones(len(line))])
                found[int(self.matters[y, x].mean() > PLAIN)].append((line, (wide * self.step, colour)))
        if any(found):
            self.layer = self.on_top()
        for some in found:
            at = np.zeros(2) if self.hand.at is None else self.hand.at
            some = in_order([(line[:, :2], (line, *how)) for line, how in some], at)
            for few in itertools.batched(some, 3 * self.rush, strict=False):
                yield self.send(SHINE, "ink", [how for _, how in few])

    def touch_up(self):
        """a last look at all of it, with its lines. Lines and colours are told apart beforehand, and in
        something as small as an eye or a mouth nothing is left of the colours then. So what people look at
        is painted over wherever it isn't like the picture yet"""
        self.layer = self.on_top()
        self.after(self.whole_picture)
        for size in (*(size for size, _ in CLOSELY[-2:]), *EYES):
            yield from self.quickly(TOUCH, SMALL, self.scene.focus > PLAIN, size, 3.5, 5)


class Illustrator(Inker):
    """guide, scene, layer: as for every Inker"""

    def __init__(self, drawing, layer, guide, scene, seed=None):
        super().__init__(drawing, layer, guide, scene, seed)
        self.lead = LEAD

    def paint(self, finish="detailed"):
        stages = [self.tone, self.sketch, self.inking, self.rub_out, self.flats]
        if finish != "rough":
            stages += [self.shadows, self.soft]
        if finish == "detailed":
            stages += [self.details, self.shine, self.touch_up]
        for stage in stages:
            yield from stage()

    def toned(self):
        """a pale tint of the picture"""
        colour = np.asarray(self.guide.convert("RGB")).reshape(-1, 3).mean(0)
        mixed = (colour + much * (255 - colour) for much in np.linspace(0, 1, 41))
        return next(m for m in mixed if seen(bytes_of(m))[0] >= PALE)

    # ---- one stage after the other
    def flats(self):
        """everything in the colour that it has in the light, from far to near. What is far goes on behind
        what comes later"""
        self.after(planes(self.coloured, FEW))
        things = [t for t in self.things if not t.within]
        for i, thing in enumerate(things):
            whole, size = self.whole(thing), min(0.07, 0.5 * thing.wide)
            later = np.logical_or.reduce([self.whole(t) for t in things[i + 1 :]] or [whole & False])
            if size > 0.03:
                area = self.area(whole, size, 3, 3, thing.lean, later)
                if area:
                    area.everywhere()
                yield from self.go(FLATS, FLAT, area, 0.8)
            for size in (0.028, 0.012):
                yield from self.quickly(FLATS, FLAT, whole, size, 2.5, 2.5)
        yield from self.tidy(FLATS)

    def shadows(self):
        """the darker planes, and the lighter ones, with hard edges"""
        self.after(planes(self.coloured, FINE))
        for thing in self.things:
            for size in (0.02, 0.0095, 0.0055):
                if size < 0.6 * thing.wide:
                    yield from self.quickly(SHADE, CEL, thing.mask, size, 2.4, 2.4)
        yield from self.tidy(SHADE)

    def soft(self):
        """what has no edges"""
        self.after(self.coloured)
        for thing in self.things:
            yield from self.glow(SOFT, thing)
            yield from self.soften(SOFT, thing.mask)

    def details(self):
        """one place after the other, and where people look at the end and with the smallest brushes"""
        eyes = self.scene.focus
        self.closely = True
        yield from self.around(DETAIL, eyes <= PLAIN)
        for place in sorted(self.places(eyes > PLAIN), key=lambda place: np.quantile(eyes[place], 0.8)):
            yield from self.closer(DETAIL, place, CLOSELY, 2.2, 2.8)
        yield from self.eyes(DETAIL, 1.8)
        yield from self.tidy(DETAIL, edges=True)


STAGES = TONE, SKETCH, INK, FLATS, SHADE, SOFT, DETAIL, SHINE, TOUCH

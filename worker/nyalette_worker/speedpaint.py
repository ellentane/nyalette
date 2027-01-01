# SPDX-License-Identifier: GPL-3.0-or-later
"""Paints a picture after a guide, the way people paint fast.

They tone the canvas, sketch what goes where, and lay in one thing after the other with brushes that feel too
big: first what is far away, right through behind what comes later. Then they work out light and shadow,
again thing by thing. Up to here all colours are held back, close to the one of the toned canvas. Now one
thing after the other is finished: its light comes up with wide and soft strokes, seams are blended, and small
brushes go from place to place. Where people look comes later and gets the smallest ones. Then the light goes
on in one more place, whiskers and masts are drawn in one go, and the last strokes are the brightest and the
darkest ones.

So nothing of the guide itself gets into the drawing, only strokes of Krita's brushes. The one thing in any
style that isn't a stroke is the grain of a watercolour's paper.
"""

import itertools
import math
from dataclasses import replace
from functools import partial

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import many, things
from .drawing import ERASE, Rect
from .hand import PEN, Area, Hand, Way, bytes_of, in_order, seen
from .pixels import on_white
from .strands import measured, ridges, strands, traced

FINE = 10  # a brush is about this many pixels wide in the picture that its strokes are planned on
PLAN = 1500  # but that picture never gets larger than a square with this side
LEAN, STEADY = math.radians(-38), 0.4  # how a hand moves by itself, where nothing says otherwise

TONE, SKETCH, BLOCK = "Toning the canvas", "Sketching", "Blocking in the big shapes"
LIGHT, LIFT = "Working out light and shadow", "Bringing up the light"
THINGS, DETAIL = "Finishing one thing after the other", "Painting the details"
LATE, THIN, LAST = "Adding the last light", "Drawing the thin lines", "Last accents"
FINISH = ("rough", "loose", "detailed")  # how far a painting may go
HELD = 0.6  # how much of the picture's contrast there is before the light comes up
TONED = 0.82  # how light the toned canvas is, compared with the picture,
MIDDLE, STAIN = 58, (168, 156, 146)  # but at least this light, with some of this warm grey in it
SOFT = 1.6  # there is no edge where colours change by less than this, see many.edges
PLAIN = 0.35  # nobody looks where it is less than this, from 0 to 1,
QUIET = 0.8  # and a thing is quiet if that is more than this part of it
REACH = 0.22  # a place that a hand works on without moving, as a part of the picture's side
SLIM = 0.026  # no wide brush fits on a thing that is narrower than this
RIM, ERASER_RIM = 0.4, 0.52  # how far its middle is from an edge that its rim goes along, in widths

# what to take when somebody has removed one of Krita's brushes. Without an airbrush there is no soft light,
# and without a blender the seams stay
INSTEAD = {
    "flat": "bristles",
    "bristles": "marker",
    "round": "soft",
    "pencil": "ink",
    "air": "",
    "blender": "",
    "rake": "thick",
    "thick": "bristles",
    "fringe": "wash",
    "wash": "round",
    "sumi": "rough",
    "rough": "ink",
}

# Sizes of brushes are parts of the side of a square as large as the picture.
LARGEST, SMALLEST, FINEST = 0.13, 0.0032, 0.0019
PENCIL = 0.0042  # how thick the sketch is
EVEN, LINE = 0.7, 3  # on empty paper: how much calmer edges get, and what is too long to be a tooth of fur
MASSES = Way("bristles", short=0.7, even=2.5, like=15, keep=5, reach=3.2, turn=0.3, rough=1.8, taper=0.3)
PLANES = Way("flat", short=0.8, long=7, keep=3.2, rough=1.3)
AIR = Way("air", opacity=0.4, short=0.4, even=1, long=3, like=16, reach=2, rough=0.5)
ACCENTS = Way(
    "round", short=3, even=3, long=22, keep=2, reach=5, rough=0.8, thin=(0.4, 0.3), taper=0.9, slim=True
)
CLOSE = Way(
    "round", short=0.8, even=2, long=8, like=6, keep=1.6, reach=5, rough=0.8, thin=(0.3, 0.2), slim=True
)
MIST = Way("air", opacity=0.55, short=0.3, even=1, long=4, like=12, rough=0.3, thin=(0.4, 0.4), taper=0.5)
SMALL = Way("round", short=0.7, even=2, long=11, like=7, rough=0.5, thin=(0.35, 0.3), taper=0.8, slim=True)
ERASER = Way("round", short=0.6, even=9, long=12, like=99, keep=99, reach=4, thin=(0.1, 0.1), taper=0.1)
STEM = Way("round", even=4, long=60, like=20, keep=4, reach=4, rough=1, thin=(0.15, 0.25), taper=0.5)
STALK = replace(STEM, brush="ink")  # on empty paper, where it is known how wide it is at every place
SEARCHING = Way("round", thin=(0.3, 0.1), taper=0.75)  # the lines of the sketch
THREAD, THREADS = 0.04, 350  # how long a line is at least that is drawn like this, and how many there may be
BETTER = 2  # and by how much it has to make better what it goes over, as people see it

# small brushes, the largest first, and how many strokes there are at most for a square as wide as the brush:
# whoever paints a cloth doesn't paint its threads
AROUND = (0.0095, 0.2), (0.0063, 0.11), (0.0042, 0.06)
CLOSELY = (0.0095, 0.3), (0.0063, 0.22), (0.0042, 0.15), (0.0028, 0.07)
EYES = 0.0022, 0.0014  # and these only for what draws people like nothing else
GREY = (128, 128, 128)  # a blender has no colour of its own


def calm(rgb, r):
    """without details smaller than a brush, but with sharp edges (a Kuwahara filter with eight sides)"""
    x = rgb.astype(np.float32)
    if r < 1:
        return x
    n = 2 * (r // 2 + 1) + 1
    mean = ndi.uniform_filter(x, (n, n, 1), mode="nearest")
    rough = (ndi.uniform_filter(x * x, (n, n, 1), mode="nearest") - mean * mean).sum(-1).clip(0)
    out, all = np.zeros_like(x), np.zeros((*x.shape[:2], 1), np.float32)
    far = max(1, round(r * 0.6))
    pad = np.pad(mean, ((far, far), (far, far), (0, 0)), "edge"), np.pad(rough, far, "edge")
    h, w = x.shape[:2]
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-0.7, -0.7), (-0.7, 0.7), (0.7, -0.7), (0.7, 0.7)):
        y0, x0 = far + round(dy * far), far + round(dx * far)
        part = slice(y0, y0 + h), slice(x0, x0 + w)
        weight = (1 / (1 + pad[1][part]) ** 4)[..., None]
        out += pad[0][part] * weight
        all += weight
    return out / all


def smooth(x, sigma):
    """a wide blur, made on a smaller picture: that is quick, and nobody sees the difference"""
    k = int(sigma / 2.5)
    if k < 2:
        return ndi.gaussian_filter(x, sigma, mode="nearest", truncate=2.5)
    h, w = x.shape
    small = Image.fromarray(x).resize((max(2, w // k), max(2, h // k)), Image.Resampling.BOX)
    small = ndi.gaussian_filter(np.asarray(small), sigma / k, mode="nearest", truncate=2.5)
    return np.asarray(Image.fromarray(small).resize((w, h), Image.Resampling.BILINEAR))


def blur(x, sigma):
    """of colours"""
    return ndi.gaussian_filter(x, (sigma, sigma, 0), mode="nearest")


def along(lab, r, lean=LEAN, steady=STEADY):
    """the direction of the forms everywhere, as an angle. Flat places take it from what is around them, and
    from the way a hand would move there, which is `lean`"""
    dy, dx = (ndi.gaussian_filter1d(lab, 1.0, axis=a, order=1, mode="nearest", truncate=3) for a in (0, 1))
    parts = [np.einsum("ijk,ijk->ij", p, q) for p, q in ((dx, dx), (dy, dy), (dx, dy))]
    xx, yy, xy = (smooth(p, r * 0.5) + 0.15 * smooth(p, r * 2) + 0.02 * smooth(p, r * 5) for p in parts)
    across = 2 * lean - np.pi  # doubled, as directions are
    xx = xx + steady * (1 + np.cos(across)) / 2
    yy = yy + steady * (1 - np.cos(across)) / 2
    xy = xy + steady * np.sin(across) / 2
    return 0.5 * np.arctan2(2 * xy, xx - yy) + np.pi / 2


def part(mask, rect, size):
    """a part of a map, enlarged: rect is that part in a picture of this size"""
    h, w = mask.shape
    kx, ky = w / size[0], h / size[1]
    box = [min(max(0, v * k), m) for v, k, m in zip(rect, (kx, ky) * 2, (w, h) * 2, strict=True)]
    image = Image.fromarray(mask.astype(np.float32))
    return np.asarray(image.resize((rect.w, rect.h), Image.Resampling.BILINEAR, box=box))


def tapered(n):
    """how much a pen is pressed on a long thin line"""
    return np.interp(np.linspace(0, 1, n), (0, 0.15, 0.75, 1), (0.5, 0.75, 0.7, 0.35))


def far_from(mask):
    """how far every place is from something that may be nowhere"""
    return ndi.distance_transform_edt(~mask) if mask.any() else np.full(mask.shape, np.inf)


def depth(bare):
    """how far every place is from the edge of the empty paper"""
    return np.maximum(*(ndi.distance_transform_edt(side) for side in (bare, ~bare))).astype(np.float32)


def behind_a_line(off, y, x, bare):
    """for some places, whether there is something much darker between them and the paper. off: how far every
    place is from its colour. bare: where it certainly is"""
    if not bare.any():
        return np.zeros(len(y), bool)
    to = ndi.distance_transform_edt(~bare, return_distances=False, return_indices=True)[:, y, x]
    t = np.linspace(0, 1, 9)[:, None]
    way = tuple((a + t * (b - a)).round().astype(int) for a, b in zip((y, x), to, strict=True))
    return off[way].max(0) > np.maximum(2 * things.SAME, 2 * off[y, x])


def reached(paper, known):
    """where somebody gets who starts on paper that is certainly empty and never leaves it. Gaps of one or two
    pixels are too narrow for that, because outlines have some"""
    each = np.ones((3, 3))
    pieces, count = ndi.label(ndi.binary_erosion(paper, each, border_value=1), each)
    there = np.zeros(count + 1, bool)
    there[pieces[known]] = True
    there[0] = False
    return ndi.binary_dilation(there[pieces], each, iterations=2)


def cut_out(guide, scene, size):
    """the guide in this size with sharp edges between the empty paper and what stands on it: a brush paints
    them like that, and pale seams would be left of soft ones. And where the paper is, exactly, and what is
    so thin on it that only a pen can draw it"""
    w, h = size
    picture = np.array(guide.resize(size, Image.Resampling.LANCZOS))
    bare = part(scene.bare, Rect(0, 0, w, h), size) > 0.5
    if guide.mode == "RGBA":  # it says how much there is
        off, picture = picture[..., 3] / 2.55, picture[..., :3].copy()
    else:
        colours = seen(picture)
        off = np.linalg.norm(colours - np.median(colours[bare], 0), axis=2)
    far = 2 * math.ceil(2.5 * w / scene.bare.shape[1]) + 1  # the map is only as good as this
    y, x = np.nonzero(ndi.maximum_filter(bare, far) & ndi.maximum_filter(~bare, far))
    dy, dx = np.mgrid[-3:4, -3:4].reshape(2, -1)
    ys, xs = (y[:, None] + dy).clip(0, h - 1), (x[:, None] + dx).clip(0, w - 1)
    beside = off[ys, xs]
    strong, each, mine = beside.argmax(1), np.arange(len(y)), off[y, x]
    most = beside[each, strong]  # the edge runs where it is half as far from the paper as this
    known, pocket = bare.copy(), bare.copy()
    known[y, x] = False
    bare[y, x] = pale = mine < np.maximum(things.SAME, 0.5 * most)
    # within a dark outline is no paper, however pale it is there, unless it is a hole of some width. Between
    # the teeth of a comb there is: it is open at one end
    pocket[y, x] &= pale
    pocket = ndi.binary_opening(pocket, iterations=3)
    paper = known.copy()
    paper[y, x] = mine < things.SAME
    shut = behind_a_line(off, y, x, known) & ~reached(paper, known)[y, x]
    bare[y, x] &= pocket[y, x] | ~shut
    mixed = (mine < 0.85 * most) & ndi.binary_dilation(bare, iterations=2)[y, x]
    picture[y[mixed], x[mixed]] = picture[ys[each, strong], xs[each, strong]][mixed]
    # no brush gets in between the teeth of fur, so people follow a calmer edge. But a whisker is no tooth
    width, soft = SMALLEST * math.sqrt(w * h), bare.astype(np.float32)
    away = far_from(ndi.gaussian_filter(soft, 1.5 * EVEN * width) < 0.5)  # where everything thin is gone
    pieces, count = ndi.label(~bare & (away > width / 2), np.ones((3, 3)))
    long = ndi.maximum(away, pieces, np.arange(count + 1)) > LINE * width
    long[0] = False
    thin, calmer = long[pieces], ndi.gaussian_filter(soft, EVEN * width) > 0.5
    filled = bare & ~calmer
    if filled.any():
        nearest = ndi.distance_transform_edt(bare, return_distances=False, return_indices=True)
        picture[filled] = picture[tuple(nearest)][filled]
    bare = calmer & ~thin
    picture[bare] = bytes_of(scene.paper)
    return Image.fromarray(picture), bare, thin


class Painter:
    """guide: the picture to paint after, red green blue, in any size. scene: what things.look has seen in it.
    paint() says what it is doing after every few strokes; whoever wants it to stop just stops asking"""

    def __init__(self, drawing, layer, guide, scene, seed=None):
        self.d, self.layer, self.scene = drawing, layer, scene
        self.layers = [layer]  # all that belong to the painting
        self.sheet = []  # those of them that nobody has painted on
        self.things = [t for t in scene.things if not t.bare]
        self.guide, self.bare, self.thin = Image.fromarray(guide), None, None
        self.chance = np.random.default_rng(int(guide[::16, ::16].sum()) if seed is None else seed)
        self.hand = Hand(self.chance)
        self.side = math.sqrt(drawing.w * drawing.h)
        if scene.bare is not None:
            step = math.ceil(self.side / PLAN)
            size = -(-drawing.w // step), -(-drawing.h // step)
            self.guide, self.bare, self.thin = cut_out(self.guide, scene, size)
            self.deep = depth(self.bare)
        self.small = {}  # the guide in the sizes that strokes are planned on
        self.ready = {}  # and the same as each brush can paint it
        self.painted = set()  # the things that are on the canvas by now
        self.fine = self.contrast()
        self.ground = self.toned()
        self.strokes = 0
        self.rush = 1  # how many times as many strokes at once, for somebody who doesn't watch
        self.held = 1.0  # how much contrast there may be by now
        self.closely = False  # whether small brushes will finish what people look at
        self.waits = None  # the thing whose light comes last
        self.lead = None  # the colour of the pencil. If there is none, it depends on the canvas
        self.there = drawing.brushes()

    def paint(self, finish="detailed"):
        """finish: one of FINISH"""
        stages, self.closely = [self.tone, self.sketch, self.block_in], finish == "detailed"
        if self.closely:
            stages += [self.light, self.complete, self.late, self.threads, self.lines, self.accents]
        elif finish == "loose":
            stages += [self.light, self.lift, self.lines]
        self.held = 1.0 if finish == "rough" else HELD
        for stage in stages:
            yield from stage()

    # ---- what there is, and what there should be
    def contrast(self):
        """how much colours may be off, against a picture full of contrast: in the dark, eyes see more"""
        h, w = self.scene.number.shape
        light = seen(np.asarray(self.guide.resize((w, h), Image.Resampling.BOX)))[..., 0]
        low, high = np.quantile(light[self.scene.focus >= np.quantile(self.scene.focus, 0.7)], (0.05, 0.95))
        return float(np.clip((high - low) / 45, 0.45, 1))

    def toned(self):
        """the colour of the canvas before anything is painted. Not even a scene at night gets one that is
        darker than a middle tone: none of the people that we have measured begins like that"""
        picture = np.asarray(self.guide)
        colour = TONED * (picture if self.bare is None else picture[~self.bare]).reshape(-1, 3).mean(0)
        for much in np.linspace(0, 1, 21) if self.bare is None else ():
            mixed = colour + much * (STAIN - colour)
            if seen(bytes_of(mixed))[0] >= MIDDLE:
                return mixed
        return colour

    def after(self, picture):
        """goes on with this as the picture to paint"""
        self.guide = Image.fromarray(picture)
        self.small.clear()
        self.ready.clear()

    def look(self, rect=None, step=1):
        """what is painted by now, red green blue, on its paper"""
        rgba = self.d.read(self.layer, rect or self.d.all, step)
        return on_white(rgba, 255 if self.scene.paper is None else self.scene.paper)

    def now(self, r, step):
        """the same as people see it, for a part of the plan"""
        return seen(self.look(Rect(*(v * step for v in r)).both(self.d.all), step))

    def guided(self, step):
        """the picture to paint, as far as its colours may go by now"""
        if (step, self.held) not in self.small:
            w, h = -(-self.d.w // step), -(-self.d.h // step)
            how = Image.Resampling.BOX if step > 1 else Image.Resampling.LANCZOS
            picture, bare = np.asarray(self.guide.resize((w, h), how)), self.bare
            if bare is not None:
                bare = part(bare, Rect(0, 0, w, h), (w, h)) > 0.5
            if self.held < 1:
                picture = bytes_of(self.ground + self.held * (picture - self.ground))
            if bare is not None:
                picture = np.where(bare[..., None], np.uint8(self.scene.paper), picture)
            self.small[step, self.held] = picture
        return self.small[step, self.held]

    def whole(self, thing):
        """a thing with all the parts that lie in it, as it is painted at first"""
        within = [self.whole(t) for t in self.things if t.within is thing]
        return np.logical_or.reduce([thing.mask, *within])

    def leaning(self, rect, size):
        """which way a hand fills what lies at each place. rect: a part of a picture of this size"""
        h, w = self.scene.number.shape
        y = ((np.arange(rect.h) + rect.y0 + 0.5) * h / size[1]).astype(int).clip(0, h - 1)
        x = ((np.arange(rect.w) + rect.x0 + 0.5) * w / size[0]).astype(int).clip(0, w - 1)
        return np.array([t.lean for t in self.scene.things])[self.scene.number[y[:, None], x]]

    def filtered(self, step, width, r):
        """a part of the picture in the colours that a brush of this width can paint, and where in it the
        paper is to stay empty. r: that part, in the picture that is `step` times smaller than the drawing"""
        whole = self.guided(step)
        h, w = whole.shape[:2]
        around = r.grown(math.ceil(2 * width)).both(Rect(0, 0, w, h))  # filters need to see a little more
        inner, paint = r.moved(-around.x0, -around.y0).cut, whole[around.cut]
        bare = None if self.bare is None else part(self.bare, around, (w, h)) > 0.5
        if bare is not None and not bare.all():  # nothing of the paper gets into the colours beside it
            nearest = ndi.distance_transform_edt(bare, return_distances=False, return_indices=True)
            paint = paint[tuple(nearest)]
        paint = calm(paint, int(width / 3)) if width > 6 else blur(paint.astype(np.float32), width / 6)
        if bare is None:
            return paint[inner], None
        paint[bare] = self.scene.paper
        return paint[inner], bare[inner]

    def prepared(self, step, width):
        """the same for the whole picture, and how people see it, and which way its forms run. It is kept,
        because a brush comes back again and again, for one place after the other"""
        key = step, width, self.held
        if key not in self.ready:
            h, w = self.guided(step).shape[:2]
            all = Rect(0, 0, w, h)
            paint, bare = self.filtered(step, width, all)
            goal = seen(bytes_of(paint))
            angle = along(goal, width, self.leaning(all, (w, h))).astype(np.float32)
            self.ready[key] = bytes_of(paint), goal, angle, bare
        return self.ready[key]

    def area(self, mask, size, off, loose, lean=None, later=None, flat=0.0, close=False, fits=False):
        """a part of the picture as a brush of this size can paint it, or None if that is nothing.
        mask: which part, as a map in the size of the scene. off, loose: how far off a colour may be where
        people look, and where they don't. lean: which way the hand fills it, if it is painted by itself.
        If not, it follows whatever lies there. later: what will be painted over it; it goes on behind that.
        flat: how much of it has just one colour. close: the brush may go right up to the edge. fits: it is a
        pen that paints no wider than a thing is, see STALK"""
        size *= self.side
        step = max(1, round(size / FINE), math.ceil(self.side / PLAN))
        width, (h, w) = max(1.5, size / step), self.guided(step).shape[:2]
        if not mask.any():
            return None
        r, kx, ky = Rect.of(mask), w / mask.shape[1], h / mask.shape[0]
        r = Rect(int(r.x0 * kx), int(r.y0 * ky), math.ceil(r.x1 * kx), math.ceil(r.y1 * ky))
        r = r.grown(2 if later is None else math.ceil(1.5 * width)).both(Rect(0, 0, w, h))
        mine = part(mask, r, (w, h)) > 0.5
        if self.thin is not None:
            mine &= part(self.thin, r, (w, h)) < 0.5  # that is for the pen, see lines()
        if not mine.any():
            return None
        room, behind = mine, 0
        if lean is None:
            paint, goal, angle, bare = (None if x is None else x[r.cut] for x in self.prepared(step, width))
        else:
            paint, bare = self.filtered(step, width, r)
            if later is not None:
                later = part(later, r, (w, h)) > 0.5
                behind = self.go_on(paint, mine, later, width, flat)
                room = mine | later
            goal = seen(bytes_of(paint))
            angle = along(goal, width, lean, STEADY * (1 if later is None else 4))
        may = mine.astype(np.float32)
        if not close:  # a brush as wide as this must not get too near to what is painted already
            deep = ndi.distance_transform_edt(np.pad(room, 1, constant_values=True))[1:-1, 1:-1]
            may *= deep >= min(0.4 * width, 0.75 * float(deep[mine].max()))
        off = off + (loose - off) * (1 - part(self.scene.focus, r, (w, h)))
        off *= self.fine * self.held
        deep = None if bare is None else self.away(r, (w, h))
        rim = None if bare is None else self.rim(deep, width, bare, fits)
        may, room = np.maximum(may, behind), deep if fits else None
        now = self.now(r, step)
        return Area(paint, goal, now, angle, may, off, width, r, step, (w, h), bare, rim, room)

    def away(self, rect, size):
        """how far every place is from the edge of the empty paper. rect: a part of a picture of this size"""
        return part(self.deep, rect, size) * (size[0] / self.deep.shape[1])

    @staticmethod
    def rim(deep, width, bare, fits):
        """where the middle of a brush may be, so that its rim goes along the edge of the empty paper and not
        over it. On something thin, that is its middle. deep: how far away that edge is"""
        sides = (ndi.maximum_filter(deep * side, int(width) | 1) for side in (bare, ~bare))
        middle = 0.9 * np.where(bare, *sides)
        if fits:
            return deep > middle - 0.6  # up to the very tip
        return (deep >= np.where(bare, ERASER_RIM, RIM) * width) | ((deep > middle) & (deep >= 0.2 * width))

    @staticmethod
    def go_on(paint, mine, later, width, flat):
        """continues the colours of a thing behind what comes later, and says how far strokes may go there"""
        core = ndi.binary_erosion(mine, iterations=max(1, int(width / 4)))
        away, nearest = ndi.distance_transform_edt(~(core if core.any() else mine), return_indices=True)
        paint[~mine] = blur(paint[tuple(nearest)], width / 2)[~mine]
        paint += flat * (paint[mine].mean(0) - paint)
        return later * (1 - away / (1.6 * width)).clip(0, 1) * 0.55 * ~mine

    # ---- the brush
    def brush(self, name):
        """this brush, or the one that comes closest to it. Nothing if it can only be left out"""
        while name in INSTEAD and name not in self.there:
            name = INSTEAD[name]
        return name

    def go(self, does, way, area, share, most=999, at_once=1):
        """paints an area. share: how much of what is still wrong there gets a stroke of its own"""
        way = replace(way, brush=self.brush(way.brush))
        if area is None or not way.brush:
            return
        some = []
        for stroke in self.hand.paint(area, way, min(most, 3 + int(share * area.missing))):
            some.append(stroke)
            if len(some) >= at_once * self.rush:
                yield self.send(does, way.brush, some, way.opacity)
                some = []
        if some:
            yield self.send(does, way.brush, some, way.opacity)

    def quickly(self, does, way, mask, size, off, loose, most=9999, dabs=True, soft=False, rounds=2):
        """many strokes at once, and then what a look at the canvas still finds, but at most half as many.
        dabs: with very short ones. soft: only where the picture has no edges"""
        way = replace(way, brush=self.brush(way.brush))
        area = self.area(mask, size, off, loose, close=True)
        if area is None or not way.brush:
            return
        where = ~area.bare
        if soft:
            edges, _ = many.edges(area.goal, area.width / 5)
            where &= ndi.maximum_filter(edges, int(area.width / 2) | 1) < SOFT
        for again in range(rounds):
            if again:
                area.compare(self.now(area.rect, area.step))
            area.only(where)
            planned = many.strokes(area, way, self.chance, most // (1 + again), dabs)
            for some in itertools.batched(self.hand.follow(area, way, planned), 10 * self.rush, strict=False):
                yield self.send(does, way.brush, some, way.opacity)

    def soften(self, does, mask):
        """seams that the picture doesn't have are blended away, and where it is soft, an airbrush sets the
        colours right"""
        blender = self.brush("blender")
        for size in (0.03, 0.014) if blender else ():
            area = self.area(mask, size, 3, 3)
            if area is None:
                continue
            if self.bare is not None:  # or it would mix empty paper into the paint
                area.only(~area.bare & (self.away(area.rect, area.size) > 0.7 * area.width))
            strokes = map(partial(self.rubbed, area), many.seams(area))
            for some in itertools.batched(strokes, 6 * self.rush, strict=False):
                yield self.send(does, blender, some)
        for size in (0.05, 0.022):
            yield from self.quickly(does, MIST, mask, size, 1.3, 1.3, soft=True)

    @staticmethod
    def rubbed(area, line):
        """a stroke with a blender"""
        press = 0.75 - 0.26 * np.abs(np.linspace(-1, 1, len(line))) ** 3
        line = (line + area.corner + 0.5) * area.step
        return np.column_stack([line, press]), area.width * area.step, GREY

    def send(self, does, brush, strokes, opacity=1.0):
        """strokes: x, y and pressure of their points, the size of the brush in pixels, and the colour, or
        None to take paint away with it"""
        lines, sizes, colours = zip(*strokes, strict=True)
        r, g, b = bytes_of([(0, 0, 0) if c is None else c for c in colours]).astype(int).T
        rgb = np.where([c is None for c in colours], ERASE, r << 16 | g << 8 | b)
        self.d.draw(self.layer, self.brush(brush), np.maximum(sizes, 1.0), opacity, rgb, lines)
        self.strokes += len(lines)
        return does

    # ---- one stage after the other
    def tone(self):
        """a few very large strokes in the colours of the whole, so that nothing of the paper is left. If some
        of it is to stay empty, there are none"""
        if self.scene.bare is not None:
            return
        w, h, side = self.d.w, self.d.h, self.side
        few = np.asarray(self.guide.resize((24, 16), Image.Resampling.BOX), np.float32)
        few = self.ground + 0.55 * TONED * (blur(few, 3.5) - few.mean((0, 1)))

        def colour(x, y):
            return few[int(min(max(y, 0), 0.99) * 16), int(min(max(x, 0), 0.99) * 24)]

        size = min(900.0, side / 3.2)
        for i, y in enumerate(np.linspace(-0.05, 1.05, math.ceil(1.9 * h / size) + 1)):
            line = np.array(
                [[-size / 2, (y + 0.05) * h, 1], [w / 2, y * h, 1], [w + size / 2, (y - 0.05) * h, 1]]
            )
            yield self.send(TONE, "marker", [(line[:: 1 - 2 * (i % 2)], size, colour(0.5, y))])
        for i, x in enumerate(np.linspace(0.02, 0.98, 5)):
            for y in (0.15, 0.55, 0.9)[:: 1 - 2 * (i % 2)]:
                x1, y1 = np.array([x, y]) + self.chance.normal(0, 0.06, 2)
                long, lean = self.chance.uniform(0.2, 0.34) * side, LEAN + self.chance.normal(0, 0.18)
                t = np.linspace(-0.5, 0.5, 5)[:, None]
                line = [x1 * w, y1 * h] + long * (t * [math.cos(lean), math.sin(lean)] + t * t * [0.1, 0.2])
                line = np.column_stack([line, [0.6, 0.85, 1, 1, 0.9]])
                yield self.send(
                    TONE, "bristles", [(line, self.chance.uniform(0.12, 0.17) * side, colour(x1, y1))]
                )

    def sketch(self):
        """what goes where, with a pencil: the outline of the main thing, what is in it, and then the rest"""
        size, side = np.array([self.d.w, self.d.h]), self.side
        paper = seen(bytes_of(self.look(step=max(1, self.d.w // 60)).mean((0, 1))))[0]
        ink = np.float32(self.lead or ([48, 38, 44] if paper > 38 else [196, 180, 170]))
        at = size / 2
        for lines in things.lines(np.asarray(self.guide), self.scene):
            left = [line * size for line in lines]
            while left:
                ends = np.array([[line[0], line[-1]] for line in left])
                far = np.linalg.norm(ends - at, axis=2)
                far[:, 1] += 0.1 * size[1]  # rather in one direction, if it is all the same
                i, end = divmod(int(far.argmin()), 2)
                line = left.pop(i)[:: 1 - 2 * end]
                at = line[-1]
                long = np.linalg.norm(np.diff(line, axis=0), axis=1).sum() / side
                for again in range(1 + (long > 0.12) + (long > 0.28)):  # long lines are drawn more than once
                    off = self.chance.normal(0, 0.001 + 0.0022 * again, 2) * side
                    start = self.chance.integers(0, 1 + len(line) // 5) if again else 0
                    points = self.hand.pressed(line[start:] + off, SEARCHING, 0.0006 * side)
                    yield self.send(SKETCH, "pencil", [(points, PENCIL * side, ink)], 0.85)

    def block_in(self):
        """every thing as a large flat shape, a little darker than it will be, then its two or three tones"""
        for thing in self.things:
            if thing.within or (thing.area < 0.012 and thing.main < 0.4):
                continue
            yield from self.slim(BLOCK, thing)
            first = min(LARGEST, 0.6 * thing.wide)
            for size, share, flat, off in ((first, 0.7, 0.5, 4), (first / 2.2, 0.5, 0.0, 5)):
                if size < 0.012:
                    continue
                rest = [
                    self.whole(t) for t in self.things if not (t is thing or t.within or t in self.painted)
                ]
                later = np.logical_or.reduce(rest) if rest else np.zeros_like(thing.mask)
                area = self.area(self.whole(thing), size, off, off + 2, thing.lean, later, flat)
                if area:
                    area.dim(0.92)
                    if flat:
                        area.everywhere()
                yield from self.go(BLOCK, MASSES, area, share)
            self.painted.add(thing)
        yield from self.tidy(BLOCK)

    def slim(self, does, thing):
        """a stem or a mast: a brush as wide as it is goes along it"""
        if thing.wide < SLIM and not thing.part and thing.mask.any():
            y, x = np.nonzero(thing.mask)
            wide = len(x) / math.hypot(np.ptp(x), np.ptp(y)) / thing.mask.size**0.5
            way, wide = (STEM, wide) if self.bare is None else (STALK, 1.4 * wide)
            area = self.area(thing.mask, max(SMALLEST, wide), 3, 5, thing.lean, close=True, fits=way is STALK)
            yield from self.go(does, way, area, 0.8)

    def tidy(self, does, edges=False):
        """takes the eraser to what has got onto the empty paper. edges: and then goes along the edges of all
        that stands on it, on both sides and with smaller and smaller brushes"""
        bare = self.scene.bare
        if bare is None:
            return
        for size in (0.03, 0.012, 0.005):
            yield from self.go(does, ERASER, self.area(bare, size, 1.5, 1.5, close=True), 0.9)
        away = np.maximum(ndi.distance_transform_edt(bare), ndi.distance_transform_edt(~bare))
        for size in (0.0095, 0.0055, SMALLEST) if edges else ():
            area = self.area(away < 1.6 * size * bare.size**0.5, size, 4, 4, close=True)
            yield from self.go(does, CLOSE, area, 0.9, 600, at_once=3)

    def light(self):
        """shadows and then lights, one thing after the other, with smaller brushes where people look"""
        for thing in self.things:
            yield from self.slim(LIGHT, thing)
            for size, loose in ((0.03, 6), (0.02, 6.5), (0.013, 7))[: 2 if self.closely else 3]:
                if size > 0.5 * thing.wide or (size > 0.025 and thing.wide < 0.12):
                    continue
                area = self.area(thing.mask, size, 3.5, loose if thing.main > 0.3 else 1.5 * loose)
                for lighter in (False, True) if area else ():
                    area.compare(self.now(area.rect, area.step))
                    more = area.goal[..., 0] - area.now[..., 0]
                    area.only(more > -5 if lighter else more < 5)
                    yield from self.go(LIGHT, PLANES, area, 0.4, at_once=1 if size > 0.015 else 2)
        yield from self.tidy(LIGHT)

    def missing(self):
        """how far off every place still is, and how light it should be, as maps in the size of the scene"""
        h, w = self.scene.number.shape
        want, there = (
            seen(np.asarray(Image.fromarray(x).resize((w, h), Image.Resampling.BOX)))
            for x in (self.guided(4), self.look(step=4))
        )
        return np.linalg.norm(blur(want - there, 4), axis=2), want[..., 0]

    def release(self):
        """from now on no colour is held back"""
        self.held = 1.0
        self.ready.clear()  # nobody needs those any more

    def lift(self):
        """no colour is held back any more, in one thing after the other. It begins where the most is missing,
        which is where the light is"""
        self.release()
        missing, _ = self.missing()
        for thing in sorted(self.things, key=lambda t: -float(missing[t.mask].mean())):
            yield from self.glow(LIFT, thing)
            yield from self.brighten(LIFT, thing)
        yield from self.tidy(LIFT)

    def glow(self, does, thing):
        """soft light and deep shadows with a wide brush"""
        for size, most in ((0.17, 12), (0.09, 24)):
            if size < 0.6 * thing.wide:
                yield from self.go(does, AIR, self.glaze(thing, size), 1, most)

    def brighten(self, does, thing):
        """the lights and the shadows themselves. If small brushes come later, they do the rest where people
        look, and what is beside it, which may be finished by now, must not suffer"""
        if not thing.mask.any():
            return
        yield from self.slim(does, thing)
        plain = self.scene.focus <= PLAIN if self.closely else np.ones_like(thing.mask)
        around = plain[thing.mask].mean() > QUIET
        for where in (plain, ~plain):
            for size, loose in ((0.04, 5.5), (0.02, 6), (0.013, 7)):
                if size < 0.5 * thing.wide:
                    loose = loose if thing.main > 0.3 else 1.4 * loose
                    off = (4, loose) if where is plain or around else (8, 8)
                    close = size < SLIM and not self.closely  # or it would run over what is small
                    area = self.area(thing.mask & where, size, *off, close=close)
                    yield from self.go(does, PLANES, area, 0.3 if self.closely else 0.6, at_once=2)

    def glaze(self, thing, size, more=1.6):
        """a thing as soft light changes it. more: how much further the colours go than they should end up,
        because only a part of such a stroke stays"""
        area = self.area(thing.mask, size, 2, 2.5)
        if area:
            there = self.look(Rect(*(v * area.step for v in area.rect)).both(self.d.all), area.step)
            there = blur(there.astype(np.float32), area.width / 4)
            soft = blur(area.paint.astype(np.float32), area.width / 4)
            area.goal = seen(bytes_of(soft))
            area.compare(seen(bytes_of(there)))
            area.paint = there + more * (soft - there)
        return area

    def places(self, mask):
        """a part of the picture in pieces that are about as large as a hand reaches without moving"""
        y, x = np.nonzero(mask)
        if not len(x):
            return []
        at = np.column_stack([x, y]).astype(np.float32)
        few = at[:: math.ceil(len(at) / 4000)]
        many = min(len(few), max(1, round(len(at) / (REACH**2 * mask.size))))
        middle = few[self.chance.choice(len(few), many, replace=False)]

        def nearest(at):
            return ((at[:, None] - middle[None]) ** 2).sum(2).argmin(1)

        for _ in range(12):  # k-means
            near = nearest(few)
            middle = np.stack(
                [few[near == i].mean(0) if (near == i).any() else middle[i] for i in range(many)]
            )
        near, pieces = nearest(at), np.zeros((many, *mask.shape), bool)
        pieces[near, y, x] = True
        return [piece for piece in pieces if piece.any()]

    def closer(self, does, place, brushes, off, loose):
        """small brushes in one place, the largest first"""
        for size, share in brushes:
            reach = math.ceil(1.5 * size * place.size**0.5)  # into the next place, or a seam would stay
            more = ndi.binary_dilation(place, iterations=reach)
            most = math.ceil(share * place.mean() / size**2)
            yield from self.quickly(does, SMALL, more, size, off, loose, most, dabs=brushes is CLOSELY)

    def eyes(self, does, off=2.2):
        """eyes, faces and all else that draws people, what matters most at the end"""
        parts = (t for t in self.scene.things if t.part)
        for thing in sorted(parts, key=lambda t: t.main):
            around = ndi.binary_dilation(thing.mask, iterations=4)
            for size in EYES:
                yield from self.quickly(does, SMALL, around, size, off, off)

    def around(self, does, mask):
        """what nobody looks at first, one place after the other and always the nearest"""
        left = [(np.argwhere(place).mean(0), place) for place in self.places(mask)]
        while left:
            at = (0, 0) if self.hand.at is None else self.hand.at[::-1] * mask.shape[0] / self.d.h
            nearest = min(range(len(left)), key=lambda i: math.dist(left[i][0], at))
            yield from self.closer(does, left.pop(nearest)[1], AROUND, 3.6, 3.6)

    def shine(self, does, thing, where):
        """a part of a thing in its full light: first with strokes that cover, and then they are softened"""
        part = replace(thing, mask=where)
        yield from self.brighten(does, part)
        yield from self.glow(does, part)
        yield from self.soften(does, where)

    def complete(self):
        """one thing after the other, from far to near. What people look at comes after all of them, and what
        matters most at the very end. But the brightest thing that is quiet has to wait even longer"""
        self.release()
        eyes = self.scene.focus
        missing, light = self.missing()
        if self.bare is None:
            much = {t: missing[t.mask].sum() / missing.sum() for t in self.things}
            quiet = [t for t in much if (eyes[t.mask] <= PLAIN).mean() > QUIET and 0.05 < much[t] < 0.8]
            self.waits = max(quiet, key=lambda t: light[t.mask].mean(), default=None)
        for thing in self.things:
            if thing is self.waits:  # but not beside what people look at
                yield from self.shine(THINGS, thing, thing.mask & (eyes > PLAIN))
            else:
                yield from self.shine(THINGS, thing, thing.mask)
                yield from self.around(THINGS, thing.mask & (eyes <= PLAIN))
        yield from self.tidy(THINGS)
        for place in sorted(self.places(eyes > PLAIN), key=lambda place: np.quantile(eyes[place], 0.8)):
            yield from self.closer(DETAIL, place, CLOSELY, 2.4, 3.2)
        yield from self.eyes(DETAIL)
        yield from self.tidy(DETAIL, edges=True)

    def late(self):
        """the light that has waited, but not on what is finished by now. And then a step back: what is still
        wrong anywhere gets a few larger strokes"""
        does, everywhere = DETAIL, np.ones_like(self.scene.focus, bool)
        if self.waits:
            does, quiet = LATE, self.waits.mask & (self.scene.focus <= PLAIN)
            yield from self.shine(does, self.waits, quiet)
            yield from self.soften(does, self.waits.mask)  # also where the two parts meet
            yield from self.around(does, quiet)
        for size in (0.0095, 0.0063):
            yield from self.quickly(does, SMALL, everywhere, size, 4, 5, 400, dabs=False, rounds=1)

    def threads(self):
        """whiskers, masts and wires: what is long and thinner than the smallest brush is drawn with the pen,
        in one go. First what is darker than all beside it, and then what is lighter"""
        step = math.ceil(self.side / PLAN)
        picture, fine = self.guided(step), max(0.7, SMALLEST * self.side / step / 3)
        h, w = picture.shape[:2]
        all, want = Rect(0, 0, w, h), seen(picture)
        off = np.linalg.norm(want - self.now(all, step), axis=2)
        matters = 0.3 + part(self.scene.focus, all, (w, h))
        shortest = int(THREAD * self.side / step)
        for sign, tone in ((1, 0.4), (-1, 0.6)):
            light = sign * want[..., 0]
            much = ridges(light, (fine, 1.6 * fine))
            if self.bare is not None:  # what stands out there has been drawn already
                much[(part(self.bare, all, (w, h)) > 0) | (part(self.thin, all, (w, h)) > 0)] = 0
            found = []
            for line in strands(traced(much, 1.4, 5.4), shortest, 180, 9999, self.d.krita.check):
                self.d.krita.check()
                line, wide, clear = measured(light, line)
                x, y = line.round().astype(int).clip(0, (w - 1, h - 1)).T
                long = np.linalg.norm(np.diff(line, axis=0), axis=1).sum()
                wrong = np.median(off[y, x])
                if min(clear, wrong) < 4 or math.dist(line[0], line[-1]) < 0.8 * long:
                    continue
                size = step * 1.15 * min(4 * fine, wide)
                colour = np.quantile(picture[y, x], tone, axis=0)
                left = np.linalg.norm(want[y, x] - seen(bytes_of(colour)), axis=1)
                if (off[y, x] - left).mean() < BETTER:  # one colour may be too little, as across an eye
                    continue
                points = line[np.linspace(0, len(line) - 1, max(4, len(line) // 5)).astype(int)]
                found.append((wrong * long * matters[y, x].mean(), points, (size, colour)))
            found = [f[1:] for f in sorted(found, key=lambda f: -f[0])[:THREADS]]
            at = np.zeros(2) if self.hand.at is None else self.hand.at / step
            strokes = (
                (np.column_stack([(points + 0.5) * step, tapered(len(points))]), *how)
                for points, how in in_order(found, at)
            )
            for some in itertools.batched(strokes, 4 * self.rush, strict=False):
                yield self.send(THIN, "ink", some)

    def lines(self):
        """legs, whiskers and strings: what is too thin on the empty paper for a brush is for the pen, after
        the sketch below it has been rubbed out"""
        if self.thin is None or not self.thin.any():
            return
        picture, k = np.asarray(self.guide), self.d.w / self.thin.shape[1]
        width = SMALLEST * self.side / k
        away = far_from(~self.bare & ~self.thin)  # what is thick must not suffer
        rubbed, drawn = [], []

        def some(line, step):
            return line[np.linspace(0, len(line) - 1, max(4, len(line) // step)).astype(int)]

        for line in strands(self.thin, LINE * width / 2, most=9999):
            x, y = line.round().astype(int).T
            at = (line + 0.5) * k
            wide = ndi.gaussian_filter1d(2 * self.deep[y, x], 3, mode="nearest")
            pieces, count = ndi.label(away[y, x] > width + 1)
            for i in range(1, count + 1):
                piece = some(at[pieces == i], 3)
                rubbed.append((np.column_stack([piece, np.ones(len(piece))]), 2 * width * k, None))
            size = float(np.quantile(wide, 0.8))  # it may start on something thicker
            points = np.column_stack([at, np.interp(wide / size, PEN[1], PEN[0])])
            drawn.append((some(points, 4), size * k, np.median(picture[y, x], 0)))
        for brush, strokes in ((ERASER.brush, rubbed), (STALK.brush, drawn)):
            for few in itertools.batched(strokes, 2 * self.rush, strict=False):
                yield self.send(LAST, brush, few)

    def accents(self):
        """the last strokes: the brightest and the darkest places, and fine lines"""
        for size, focus, strong, most in (
            (SMALLEST, 0.25, 8, 90),
            (SMALLEST, 0.5, 4, 250),
            (FINEST, 0.55, 5, 200),
        ):
            area = self.area(self.scene.focus > focus, size, 4, 8, close=True)
            if area:
                light = area.goal[..., 0]
                stands_out = np.abs(light - ndi.gaussian_filter(light, 3 * area.width)) > strong
                area.only(stands_out & (np.abs(light - area.now[..., 0]) > 3))
            yield from self.go(LAST, ACCENTS, area, 1, most, at_once=3)

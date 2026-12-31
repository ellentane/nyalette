# SPDX-License-Identifier: GPL-3.0-or-later
"""What a picture shows: its things, from the furthest to the nearest, and where people look first.

SAM outlines what is at a number of points, first in the whole picture and then once more, closer, in the part
that it is about. U2-Net says which part that is, and Depth Anything how far away everything is.
"""

import itertools
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import find, models
from .hand import seen

GRID = 10  # points on the longer side of the picture
SPOTS, CLOSER = 30, 48  # and where something stands out, for the first look and for the second
AT_ONCE = 4  # calls of SAM; that takes half as long as one after the other
SIDE = 640  # the longer side of the map of things
FAR_SIDE, PATCH = 518, 14  # how large a picture Depth Anything looks at: its shorter side, in whole patches
LEARNT = 320  # and how large a picture U2-Net knows, whatever its shape
SMALL, TINY = 0.003, 0.00018  # how much of the picture a thing has to cover, and a part of one
SLIVER = 0.03  # nor is a thing what is thinner than this
LOOKED_AT = 0.2  # from here on a place counts as one that people look at,
FEW = 0.3  # which is never more than this part of a picture
SAME = 4.0  # colours that are closer than this look like one
MANY = 60  # nobody counts the leaves of a tree


@dataclass(eq=False)
class Thing:
    mask: np.ndarray  # in the size of the map
    far: float  # 1 is the furthest
    area: float  # of the picture, from 0 to 1
    wide: float  # the largest circle in it, as a part of the side of a square as large as the picture
    main: float = 0.0  # how much people look at it, from 0 to 1
    within: "Thing | None" = None  # the thing that it is a part of
    lean: float = 0.0  # which way a hand would fill it, as an angle
    part: bool = False  # something small that people look at, like an eye
    bare: bool = False  # nothing but the paper


@dataclass(eq=False)
class Scene:
    things: list[Thing] = field(default_factory=list)  # as somebody would paint them: what is far away first
    number: np.ndarray = None  # the map: which of them is where
    focus: np.ndarray = None  # where people look, from 0 to 1, in the same size
    bare: np.ndarray | None = None  # where the paper is left empty, if it is anywhere,
    paper: np.ndarray | None = None  # and its colour, red green blue


def distance(rgb):
    """how far away everything is, from 0 to 1, in a size of its own"""
    h, w = rgb.shape[:2]
    k = FAR_SIDE / min(h, w)
    size = tuple(max(1, round(x * k / PATCH)) * PATCH for x in (w, h))
    small = np.asarray(Image.fromarray(rgb).resize(size, Image.Resampling.BICUBIC), np.float32) / 255
    x = ((small - find.MEAN) / find.SPREAD).transpose(2, 0, 1)[None]
    near = models.start("depth-anything-v2-small", "model_fp16.onnx").run(
        None, {"pixel_values": x.astype(np.float32)}
    )
    near = near[0][0].astype(np.float32)
    return 1 - (near - near.min()) / max(1e-6, float(np.ptp(near)))


def subject(rgb, shape):
    """what people would call the subject of the picture, from 0 to 1. Sizes and colours don't tell, because
    a lighthouse is smaller and smoother than the rock that it stands on. U2-Net has learnt it from people"""
    small = Image.fromarray(rgb).resize((LEARNT, LEARNT), Image.Resampling.LANCZOS)
    small = np.asarray(small, np.float32)
    x = ((small / max(1, small.max()) - find.MEAN) / find.SPREAD).transpose(2, 0, 1)[None]
    found = models.start("u2net", "u2net.onnx").run(None, {"input.1": x.astype(np.float32)})[0][0, 0]
    found = Image.fromarray(found.clip(0, 1)).resize(shape[::-1], Image.Resampling.BILINEAR)
    return np.asarray(found) / max(0.2, found.getextrema()[1])  # if it sees nothing special, neither do we


def standing_out(rgb, many, where=None):
    """places that catch the eye, as x and y from 0 to 1: small ones that are lighter, darker or of another
    colour than what is around them. where: how much each place counts, in any size"""
    h, w = rgb.shape[:2]
    k = 200 / max(h, w)
    size = max(8, round(w * k)), max(8, round(h * k))
    small = seen(np.asarray(Image.fromarray(rgb).resize(size, Image.Resampling.BOX)))
    blurred = [ndi.gaussian_filter(small, (s, s, 0)) for s in (1.0, 2.0, 4.0, 8.0)]
    strong = np.max([np.linalg.norm(a - b, axis=2) for a, b in itertools.pairwise(blurred)], 0)
    if where is not None:
        strong = strong * np.asarray(Image.fromarray(where).resize(size, Image.Resampling.BILINEAR))
    y, x = np.mgrid[: size[1], : size[0]]
    found = []
    for _ in range(many):
        i = int(strong.argmax())
        if strong.flat[i] <= 0:
            break
        y0, x0 = divmod(i, size[0])
        found.append(((x0 + 0.5) / size[0], (y0 + 0.5) / size[1]))
        strong = np.where((x - x0) ** 2 + (y - y0) ** 2 < 49, 0, strong)
    return found


def grid(h, w, many):
    columns, rows = (max(3, round(many * x / max(h, w))) for x in (w, h))
    return [((i + 0.5) / columns, (j + 0.5) / rows) for j in range(rows) for i in range(columns)]


def outlines(eye, rgb, shape, points, smallest, check):
    """what SAM sees at these points, without doubles, the surest first, as masks of this shape"""
    inside = {f"image_embeddings.{i}": e for i, e in enumerate(eye.look(rgb))}

    def at(point):
        good, masks, _ = eye.decoder.run(
            None,
            {
                "input_points": np.float32(point).reshape(1, 1, 1, 2) * find.SIDE,
                "input_labels": np.ones((1, 1, 1), np.int64),
                "input_boxes": np.zeros((1, 0, 4), np.float32),
                **inside,
            },
        )
        firm = (masks[0, 0] > 1).sum((1, 2)) / np.maximum(1, (masks[0, 0] > -1).sum((1, 2)))
        much = (masks[0, 0] > 0).mean((1, 2))
        sure = zip(good[0, 0], firm, much, masks[0, 0], strict=True)
        return [(float(g * f), m) for g, f, a, m in sure if g > 0.75 and f > 0.85 and a > smallest]

    found = []
    with ThreadPoolExecutor(AT_ONCE) as several:
        try:
            for some in several.map(at, points):
                check()
                found += some
        except BaseException:
            several.shutdown(cancel_futures=True)
            raise
    keep = []
    for _, m in sorted(found, key=lambda x: -x[0]):
        on = m > 0
        if all((on & k).sum() < 0.75 * (on | k).sum() for _, k in keep):
            keep.append((m, on))
    return [
        np.asarray(Image.fromarray(m).resize(shape[::-1], Image.Resampling.BILINEAR)) > 0 for m, _ in keep
    ]


def split(masks, shape):
    """gives every place to the smallest thing there, and what is left to a thing of its own or a neighbour"""
    number = np.zeros(shape, np.int32)
    for i, m in enumerate(sorted(masks, key=lambda m: -m.sum()), 1):
        number[m] = i
    parts = np.zeros(shape, np.int32)
    total = 0
    for i in range(len(masks) + 1):  # what is in several pieces is several things
        pieces, n = ndi.label(number == i)
        sizes = ndi.sum_labels(np.ones(shape), pieces, range(1, n + 1))
        for j in np.nonzero(np.atleast_1d(sizes) >= SMALL * parts.size)[0]:
            piece = pieces == j + 1
            if roomy(piece) > SLIVER:  # a thin seam between two things belongs to them
                total += 1
                parts[piece] = total
    if not total:
        return np.ones(shape, np.int32), 1
    nearest = ndi.distance_transform_edt(parts == 0, return_distances=False, return_indices=True)
    return parts[tuple(nearest)], total


def roomy(mask):
    """how wide the widest place of a mask is, as a part of the side of a square as large as the picture"""
    return 2 * float(ndi.distance_transform_edt(np.pad(mask, 1)).max()) / mask.size**0.5


def leaning(mask):
    """which way a hand fills a shape: along it if it is long, and otherwise as the arm swings"""
    y, x = np.nonzero(mask)
    off = np.stack([x - x.mean(), y - y.mean()])
    much, ways = np.linalg.eigh(off @ off.T / len(x))
    if much[1] > 4 * much[0]:
        return float(np.arctan2(ways[1, 1], ways[0, 1]))
    return np.radians(-38 if len(x) % 2 else -52)


def detail(rgb, shape):
    """how much there is to see at each place, from 0 to 1"""
    small = np.asarray(Image.fromarray(rgb).resize(shape[::-1], Image.Resampling.BOX), np.float32)
    light = small @ np.float32([0.3, 0.6, 0.1])
    fine = np.abs(light - ndi.gaussian_filter(light, 1.5))
    fine = ndi.gaussian_filter(np.minimum(fine, 12), max(shape) / 45)
    little, much = (float(np.quantile(fine, q)) for q in (0.1, 0.97))
    return ((fine - little) / max(1e-6, much - little)).clip(0, 1)


def paper(guide, under, shape, alone=False):
    """where a picture shows nothing but the empty paper that it will be painted on, as a map, and the colour
    of this paper. Nothing if the picture goes on to its edges. under: what is on the paper so far. alone:
    there isn't meant to be anything around the things in the picture, so any plain colour there is empty"""
    size, box = shape[::-1], Image.Resampling.BOX
    small = np.asarray(Image.fromarray(guide[..., :3]).resize(size, box))
    if guide.shape[2] == 4:  # it says so itself
        bare = np.asarray(Image.fromarray(guide[..., 3]).resize(size, box)) < 2.55 * SAME
        return bare, np.median(small[bare], 0)
    want = seen(small)
    rim = np.ones(shape, bool)
    rim[3:-3, 3:-3] = False
    colour = np.median(want[rim], 0)
    bare = np.linalg.norm(want - colour, axis=2) < SAME
    if bare[rim].mean() < 0.6:
        return None, None
    pieces, _ = ndi.label(bare)
    bare = np.isin(pieces, np.unique(pieces[rim & bare]))
    if alone:
        return bare, np.median(small[bare], 0)
    there = np.asarray(Image.fromarray(under).resize(size, box))
    usual = seen(there)
    middle = np.median(usual[bare], 0)
    empty = np.linalg.norm(usual - middle, axis=2) < 2 * SAME  # something may be drawn on it already
    if np.linalg.norm(middle - colour) > 2 * SAME or empty[bare].mean() < 0.5:
        return None, None
    return bare, np.median(there[bare & empty], 0)


def standing_on(bare, number, count):
    """what stands on empty paper, but was too thin to be found, becomes a thing, and soft edges go to the
    thing next to them. Returns how many things there are"""
    empty = [i for i in range(1, count + 1) if bare[number == i].mean() > 0.6]
    left = ~bare & np.isin(number, empty)
    core = ndi.binary_opening(left, np.ones((3, 3)))
    pieces, _ = ndi.label(ndi.binary_dilation(core) & left)
    sizes = np.bincount(pieces.ravel())
    sizes[0] = 0
    for i in np.argsort(-sizes)[:MANY]:
        if sizes[i] > 2 * TINY * pieces.size:
            count += 1
            number[pieces == i] = count
    nobody = np.isin(number, empty)
    if not nobody.all():
        nearest = ndi.distance_transform_edt(nobody, return_distances=False, return_indices=True)
        number[nobody & left] = number[tuple(nearest)][nobody & left]
    return count


def look(guide, eye, check=lambda: None, under=None, alone=False) -> Scene:
    """takes several seconds. check: called all the time, and may raise to end it. under: the drawing that the
    picture will be painted on, red green blue, if its paper may stay empty. alone: see paper()"""
    rgb, (h, w) = guide[..., :3], guide.shape[:2]
    shape = tuple(max(8, round(x * SIDE / max(h, w))) for x in (h, w))
    away = np.asarray(Image.fromarray(distance(rgb)).resize(shape[::-1], Image.Resampling.BILINEAR))
    points = [*grid(h, w, GRID), *standing_out(rgb, SPOTS)]
    check()
    number, count = split(outlines(eye, rgb, shape, points, SMALL, check), shape)
    bare, colour = (None, None) if under is None else paper(guide, under, shape, alone)
    if bare is not None:
        count = standing_on(bare, number, count)
        if all(bare[number == i].mean() > 0.6 for i in range(1, count + 1)):
            raise ValueError("the picture that was made for it shows nothing but empty paper")
    much, what = detail(rgb, shape), subject(rgb, shape)
    y, x = np.mgrid[: shape[0], : shape[1]]
    middle = np.exp(-(((x / shape[1] - 0.5) / 0.33) ** 2 + ((y / shape[0] - 0.5) / 0.36) ** 2) / 2)
    things = []
    for i in range(1, count + 1):
        mask = number == i
        far = float(np.quantile(away[mask], 0.7))
        t = Thing(mask, far, float(mask.mean()), roomy(mask), lean=leaning(mask))
        rim = np.concatenate([mask[0], mask[-1], mask[:, 0], mask[:, -1]]).sum()
        free = 1 - min(1, rim / (1.5 * mask.sum() ** 0.5))  # what the edge cuts is seldom what it is about
        t.main = float((middle * mask).sum() / middle.sum()) ** 0.5 * (0.25 + 0.75 * free)
        t.main *= 0.4 + 0.6 * float(much[mask].mean())
        t.main *= 1.2 - 0.7 * t.far
        t.main = (0.2 + t.main) * (0.5 + float(what[mask].mean()))
        if bare is not None and bare[mask].mean() > 0.6:
            t.bare, t.main = True, 0.0  # nobody looks at empty paper
        things.append(t)
    for t in things:  # something that lies in another thing is a part of it
        around = ndi.binary_dilation(t.mask, iterations=3) & ~t.mask
        home = np.bincount(number[around], minlength=count + 1)
        home, most = things[home.argmax() - 1], home.max()
        if most > 0.7 * around.sum() and home.area > 2 * t.area and not home.bare:
            t.within = home
            if what[t.mask].mean() > what[home.mask].mean() + 0.3:  # but a balloon is no part of the sky
                t.within, t.far = None, min(t.far, home.far - 0.01)
    for t in things:
        if t.within:
            t.main, t.far = max(t.main, 1.1 * t.within.main), min(t.far, t.within.far - 0.01)
    most = max(t.main for t in things)
    for t in things:
        t.main /= most or 1
        if bare is not None and not t.bare:
            t.main = max(t.main, 0.5)  # but at everything that stands on it
    things.sort(key=lambda t: -(t.far - 0.25 * t.main))
    focus = attention(things, much, what)
    parts = closer(rgb, eye, things, focus, check)
    if parts:
        things += parts
        focus = attention(things, much, what)
    scene = Scene(things, np.zeros(shape, np.int32), focus, bare, colour)
    for i, t in enumerate(things):
        scene.number[t.mask] = i
    return scene


def attention(things, much, what=1.0):
    """where people look, from 0 to 1. much: how much there is to see everywhere. what: see subject()"""
    focus = np.zeros(much.shape, np.float32)
    side = focus.size**0.5
    for t in things:
        if not t.part:
            focus[t.mask] = t.main
    focus *= 0.6 + 0.4 * what  # a tower and its rock may have become one thing
    around = ndi.maximum_filter(focus, round(side / 18))  # whiskers and hair reach out of an outline
    focus = ndi.gaussian_filter(np.maximum(focus, 0.6 * around), side / 60) * (0.35 + 0.65 * much)
    focus *= 0.8 / max(1e-6, float(focus.max()))
    level = min(0.79, float(np.quantile(focus, 1 - FEW)))
    if level > LOOKED_AT:  # there is a lot to see, and only the best of it counts
        focus = np.interp(focus, (0, level, 0.8), (0, LOOKED_AT, 0.8)).astype(np.float32)
    for t in things:
        if t.part:  # nothing draws the eye like another eye
            near = ndi.gaussian_filter(ndi.binary_dilation(t.mask, iterations=2).astype(np.float32), 2)
            focus = np.maximum(focus, near * t.main)
    return focus.clip(0, 1)


def closer(rgb, eye, things, focus, check):
    """the small parts of what the picture is about, such as eyes, from a second look at only that"""
    h, w = focus.shape
    side = (h * w) ** 0.5
    ys, xs = np.nonzero(focus > 0.5)
    more = 0.04 * side
    x0, x1 = (int(v) for v in np.clip([xs.min() - more, xs.max() + more + 1], 0, w))
    y0, y1 = (int(v) for v in np.clip([ys.min() - more, ys.max() + more + 1], 0, h))
    kx, ky = rgb.shape[1] / w, rgb.shape[0] / h
    crop = rgb[int(y0 * ky) : int(y1 * ky), int(x0 * kx) : int(x1 * kx)]
    here = focus[y0:y1, x0:x1]
    size = here.size / focus.size
    found = outlines(eye, crop, here.shape, standing_out(crop, CLOSER, here), TINY / size, check)
    small = seen(np.asarray(Image.fromarray(rgb).resize((w, h), Image.Resampling.BOX)))
    parts, taken = [], np.zeros(focus.shape, bool)
    for m in sorted(found, key=lambda m: m.sum()):
        if m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any():
            continue  # there is more of it than this look has seen
        mask = np.zeros(focus.shape, bool)
        mask[y0:y1, x0:x1] = m
        if not TINY < mask.mean() < 0.02 or (mask & taken).sum() > 0.3 * mask.sum():
            continue
        home = max((t for t in things if not t.within), key=lambda t: (t.mask & mask).sum())
        around = ndi.binary_dilation(mask, iterations=4) & ~mask
        differs = float(np.linalg.norm(small[mask].mean(0) - small[around].mean(0)))
        inner = float(np.linalg.norm(small[mask].std(0)))  # an iris and a pupil, but no patch of fur
        strong = min(1.0, (differs + inner) / 25)
        if strong > 0.4 and home.main > 0.3:
            much, main = float(mask.mean()), 0.6 + 0.4 * strong
            parts.append(Thing(mask, home.far - 0.02, much, roomy(mask), main, home, leaning(mask), True))
            taken |= mask
    return parts[::-1]  # the smallest lie on top


# ---- a sketch
CORNER = math.radians(38)  # where an outline turns by more than this, the pencil starts anew
RING = [(0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1)]  # clockwise: down, right


def trace(mask):
    """the outer edge of a shape in one piece, as x and y of every pixel on it"""
    m = np.pad(mask, 1)
    y, x = divmod(int(m.argmax()), m.shape[1])
    first, back, way = (y, x), 0, []
    while len(way) < 4 * sum(m.shape):
        way.append((x - 1, y - 1))
        for i in range(1, 9):
            k = (back + i) % 8
            if m[y + RING[k][0], x + RING[k][1]]:
                break
        else:
            break  # a single pixel
        (dy, dx), (py, px) = RING[k], RING[k - 1]
        y, x, back = y + dy, x + dx, RING.index((py - dy, px - dx))
        if (y, x) == first:
            break
    return np.array(way, np.float32)


def corners(line, off):
    """where a closed line turns sharply, as places in it. off: smaller bends than this don't count"""
    n = len(line)
    far = int(np.linalg.norm(line - line[0], axis=1).argmax())
    keep, open_ = {0, far}, [(0, far), (far, n)]
    while open_:  # as few points as possible that still show the shape (Douglas and Peucker)
        i, j = open_.pop()
        if j - i < 3:
            continue
        a, b = line[i], line[j % n]
        along = (b - a) / max(1e-6, float(np.linalg.norm(b - a)))
        away = np.abs((line[i:j] - a) @ np.array([-along[1], along[0]]))
        k = i + int(away.argmax())
        if away.max() > off:
            keep.add(k)
            open_ += [(i, k), (k, j)]
    keep = sorted(keep)
    p = line[keep]
    before, after = p - np.roll(p, 1, 0), np.roll(p, -1, 0) - p
    turn = np.arctan2(before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0], (before * after).sum(1))
    return [k for k, t in zip(keep, turn, strict=True) if abs(t) > CORNER]


def outline(mask, side, longest):
    """the outline of a shape as somebody would draw it: one line from corner to corner"""
    line = trace(mask)
    n = len(line)
    if n < 12:
        return []
    soft = min(side / 90, n / 30)
    smooth = ndi.gaussian_filter1d(line, soft, axis=0, mode="wrap")
    at = corners(smooth, max(1.2, min(0.012 * side, n / 40))) or [int(smooth[:, 1].argmin())]
    out = []
    for i, j in zip(at, [*at[1:], at[0] + n], strict=True):
        piece = np.take(line, range(i, j + 1), axis=0, mode="wrap")
        parts = max(1, math.ceil(len(piece) / (longest * side)))
        for k in range(parts):  # a long way takes more than one line, and they overlap a little
            a, b = k * len(piece) // parts, (k + 1) * len(piece) // parts
            part = piece[max(0, a - 6) : b + 6]
            if len(part) >= 8:
                out.append(ndi.gaussian_filter1d(part, min(soft, len(part) / 8), axis=0, mode="nearest"))
    return out


def lines(rgb, scene, shortest=0.07, longest=0.35, inner=36):
    """what somebody would sketch, as three lists: first the outline of what the picture is about, then what
    is in it, and then everything else. A line is an array of x and y, as parts of the width and the height"""
    h, w = scene.number.shape
    side = (h * w) ** 0.5
    taken = np.zeros((h, w), bool)
    found = [], [], []
    about = ndi.binary_dilation(scene.focus > 0.45, iterations=4)

    def free(line):
        """the longest piece of it that runs neither along the edge of the picture nor beside another line"""
        x, y = line.round().astype(int).T
        ok = (x > 2) & (x < w - 3) & (y > 2) & (y < h - 3)
        ok &= ~taken[y.clip(0, h - 1), x.clip(0, w - 1)]
        pieces, n = ndi.label(ok)
        if not n:
            return line[:0]
        at = pieces == 1 + int(np.bincount(pieces)[1:].argmax())
        return line[at]

    def add(line, room, turn=1):
        near = np.zeros((h, w), bool)
        x, y = line.round().astype(int).T
        x, y = x.clip(0, w - 1), y.clip(0, h - 1)
        near[y, x] = True
        np.logical_or(taken, ndi.binary_dilation(near, iterations=room), out=taken)
        found[turn if about[y, x].mean() > 0.5 else 2].append(line / (w, h))

    def whole(t):
        return np.logical_or.reduce([t.mask, *(x.mask for x in scene.things if x.within is t)])

    big = [t for t in scene.things if not (t.within or t.bare) and (t.main > 0.5 or t.area > 0.02)]
    for t in sorted(big, key=lambda t: -t.main):
        shape = whole(t)
        for line in outline(
            ndi.binary_opening(shape, iterations=2) if t.area > 0.02 else shape, side, longest
        ):
            line = free(line)
            if len(line) > 0.05 * side:
                add(line, 5, turn=0)
    for t in sorted((t for t in scene.things if t.part), key=lambda t: -t.main)[:9]:
        for line in outline(t.mask, side, longest):
            line = free(line)
            if len(line) > 7:
                add(line, 1)
    for line in edges(rgb, scene, taken, shortest * side, longest * side)[:inner]:
        line = free(line)
        if len(line) > shortest * side / 2.5:
            add(line, 5)
    return found


def edges(rgb, scene, taken, shortest, longest):
    """long smooth lines along what is there, the strongest first"""
    h, w = taken.shape
    side = (h * w) ** 0.5
    small = np.asarray(Image.fromarray(rgb).resize((w, h), Image.Resampling.BOX), np.float32)
    soft = ndi.gaussian_filter(small, (side / 110, side / 110, 0))
    dy, dx = np.gradient(soft, axis=(0, 1))
    much = np.sqrt((dx * dx + dy * dy).sum(2)) * (0.6 + 0.8 * scene.focus)
    xx, yy, xy = (ndi.gaussian_filter((a * b).sum(2), side / 250) for a, b in ((dx, dx), (dy, dy), (dx, dy)))
    along = 0.5 * np.arctan2(2 * xy, xx - yy) + np.pi / 2
    # of all places across an edge only the strongest one belongs to the line
    y, x = np.mgrid[:h, :w].astype(np.float32)
    sides = [
        ndi.map_coordinates(much, (y + s * np.cos(along), x - s * np.sin(along)), order=1, mode="nearest")
        for s in (-1, 1)
    ]
    left = (much >= sides[0]) & (much >= sides[1]) & (much > 0.2 * np.quantile(much, 0.99))
    taken, found = taken.copy(), []
    for i in np.argsort(-(much * left), axis=None)[: int(left.sum())]:
        y0, x0 = divmod(int(i), w)
        if taken[y0, x0]:
            continue
        ends = []
        for sign in (0.0, math.pi):
            px, py, a, way = float(x0), float(y0), float(along[y0, x0]) + sign, []
            while len(way) < longest / 4:
                best = None  # the next place on the line, straight ahead rather than round a corner
                for turn in (0.0, -0.35, 0.35, -0.7, 0.7):
                    qx, qy = px + 2 * math.cos(a + turn), py + 2 * math.sin(a + turn)
                    ix, iy = round(qx), round(qy)
                    if 0 <= ix < w and 0 <= iy < h:
                        good = much[iy, ix] * (1.0 if left[iy, ix] else 0.25) * (1 - 0.35 * abs(turn))
                        if best is None or good > best[0]:
                            best = good, qx, qy, turn
                if best is None or best[0] < 0.1 * much[y0, x0] or taken[round(best[2]), round(best[1])]:
                    break
                _, px, py, turn = best
                a += 0.6 * turn
                way.append((px, py))
            ends.append(way)
        line = np.array([*reversed(ends[1]), (x0, y0), *ends[0]], np.float32)
        ix, iy = line.round().astype(int).T
        ix, iy = ix.clip(0, w - 1), iy.clip(0, h - 1)
        near = np.zeros((h, w), bool)
        near[iy, ix] = True
        taken |= ndi.binary_dilation(near, iterations=6)
        if 2 * len(line) > shortest:
            worth = float(much[iy, ix].mean()) * len(line) ** 0.5
            found.append((worth, ndi.gaussian_filter1d(line, 3.5, axis=0, mode="nearest")))
    return [line for _, line in sorted(found, key=lambda f: -f[0])]

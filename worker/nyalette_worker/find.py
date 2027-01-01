# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds the exact ink and paint of an object.

A model that sees (SAM 2.1) outlines what is in a box, but only roughly. What really belongs to the object is
decided by the strokes: one that is mostly inside is taken whole, one that only passes by is left alone. All
numbers of pixels here are for the smaller version of a drawing, with at most 3,000 pixels on the longer side.
"""

import itertools
import math
import threading

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import models
from .pixels import CLEAR, edges, on_white

EIGHT = np.ones((3, 3), bool)  # a pixel has eight neighbours
SIDE = 1024  # the size in which SAM looks at a picture
DOTS = 256  # its outlines have only this many dots on each side, so they can be off by one of them
MEAN, SPREAD = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])


class Eye:
    """SAM 2.1. Looking at a new picture takes about a second, every outline in it a few hundredths. Several
    threads can use it: whoever comes while it looks at a picture waits, and then gets what it saw."""

    def __init__(self):
        self.encoder = self.decoder = None
        self.seen = []  # the last pictures and what the encoder made of them
        self.busy = threading.Lock()

    def open(self):
        """loads the model; the first look does it, too"""
        with self.busy:
            self._open()

    def _open(self):
        if self.encoder:
            return
        self.decoder, self.encoder = (
            models.start("sam2.1-small", f"{part}.onnx")
            for part in ("prompt_encoder_mask_decoder", "vision_encoder")
        )

    def look(self, rgb):
        with self.busy:
            self._open()
            return self._look(rgb)

    def _look(self, rgb):
        for i, (picture, inside) in enumerate(self.seen):
            if picture is rgb or np.array_equal(picture, rgb):
                self.seen.append(self.seen.pop(i))  # the one that nobody has asked for is forgotten first
                return inside
        small = Image.fromarray(rgb).resize((SIDE, SIDE), Image.Resampling.BILINEAR)
        x = ((np.asarray(small, np.float32) / 255 - MEAN) / SPREAD).transpose(2, 0, 1)[None]
        inside = self.encoder.run(None, {"pixel_values": x.astype(np.float32)})
        self.seen = [*self.seen[-2:], (rgb, inside)]
        return inside

    def outlines(self, rgb, box):
        """three suggestions for the thing in the box, as masks, the best one first. box: left, top, right,
        bottom in pixels"""
        inside = self.look(rgb)
        h, w = rgb.shape[:2]
        corners = np.asarray(box, np.float32).reshape(2, 2) * np.array([SIDE / w, SIDE / h])
        good, masks, _ = self.decoder.run(
            None,
            {
                "input_points": np.zeros((1, 1, 0, 2), np.float32),
                "input_labels": np.ones((1, 1, 0), np.int64),
                "input_boxes": corners.reshape(1, 1, 4).astype(np.float32),
                **{f"image_embeddings.{i}": e for i, e in enumerate(inside)},
            },
        )
        masks = masks[0, 0][np.argsort(-good[0, 0], kind="stable")]
        return np.stack([Image.fromarray(m).resize((w, h), Image.Resampling.BILINEAR) for m in masks]) > 0


def part_of(mask, more=0):
    """the part of an array that holds everything set in a mask, and some pixels more. None if it is empty"""
    ys, xs = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
    if not len(ys):
        return None
    return np.s_[max(ys[0] - more, 0) : ys[-1] + more + 1, max(xs[0] - more, 0) : xs[-1] + more + 1]


def wider(mask, by):
    """grows a mask by some pixels in all eight directions"""
    out = np.zeros_like(mask)
    if at := part_of(mask, by):
        p = mask[at].astype(np.uint8)
        for axis in (0, 1):
            p = ndi.maximum_filter1d(p, 2 * by + 1, axis, mode="constant")
        out[at] = p > 0
    return out


def closed(mask, gap):
    """with all gaps in it that are at most so wide"""
    by = -(-gap // 2)
    return ~wider(~wider(mask, by), by) | mask


def fades(rgb, mask, least):
    """How many pixels beyond its outline something ends that has a soft edge, like a shadow. A texture hides
    the last of it, so this goes by how fast it fades where it is strong. least: so many it is in any case"""
    far = max(8, 5 * least, round(0.2 * max(mask.any(0).sum(), mask.any(1).sum())))
    if (at := part_of(mask, far + 1)) is None:
        return least
    step = far // 100 + 1
    rgb, mask, reach = rgb[at][::step, ::step].astype(np.float32), mask[at][::step, ::step], far // step
    (deep, inside), (out, outside) = differs(rgb, mask, reach), differs(rgb, mask, reach, around=True)
    if not len(deep) or len(out) < 3:
        return least
    strength, on = np.linalg.norm(inside, axis=1), max(3, reach // 6)
    rises = strength[on:] > 1.1 * strength[:-on]
    rises |= strength[:-on] < np.quantile(strength, 0.7) / 2  # a texture can look like the end of it
    most = inside[np.argmin(np.r_[rises, False])]  # that is on the inner side of the edge
    if np.linalg.norm(most) < 6:
        return least
    line = np.concatenate([inside[::-1], outside]) @ most / (most @ most)
    line = np.maximum.accumulate(line[::-1])[::-1]
    first, half, last = np.interp((-0.75, -0.5, -0.25), -line, np.r_[-deep[::-1], out])
    blur = (last - first) / 1.35
    return int(np.clip(np.ceil((half + 2.1 * blur + 1) * step), least, far))


def differs(rgb, mask, far, around=False):
    """How a thing, or what is around it, differs from the ground, which is a good bit further out: the places
    from the outline on, in pixels, and the usual difference in colour at each"""
    away, edge = ndi.distance_transform_edt(~mask if around else mask, return_indices=True)
    here = np.nonzero((away > 0) & (away <= 0.6 * far))
    here = np.array(here)[:, :: len(here[0]) // 150_000 + 1]
    away, edge = away[tuple(here)], edge[:, *here]
    out = (here - edge if around else edge - here) / np.maximum(away, 1e-6)
    ground, count = np.zeros((len(away), 3), np.float32), np.zeros(len(away))
    size = np.array(mask.shape)[:, None]
    for share in (0.6, 0.7, 0.8, 0.9, 1):
        there = (edge + out * share * far).round().astype(int)
        free = ((there >= 0) & (there < size)).all(0)
        free[free] = ~mask[tuple(there[:, free])]
        ground[free] += rgb[tuple(there[:, free])]
        count += free
    known = count > 1
    change = rgb[tuple(here[:, known])] - ground[known] / count[known, None]
    ring = np.ceil(away[known]).astype(int)
    rings = [i for i in range(1, int(0.6 * far) + 1) if (ring == i).sum() >= 12]
    return np.array(rings) - 0.5, np.array([np.median(change[ring == i], 0) for i in rings])


FAR = 6  # faint pixels further away than this from everything solid are strokes of their own
STEPS = sorted(
    (y * y + x * x, y, x)
    for y in range(-FAR, FAR + 1)
    for x in range(-FAR, FAR + 1)
    if 0 < y * y + x * x <= FAR * FAR
)


def strokes(alpha, solid=0.25):
    """numbers the separate strokes of a layer. They are joined where the ink is solid. Faint pixels go with
    the stroke that they lie next to"""
    number, count = ndi.label(alpha > solid * (float(alpha.max()) or 1), EIGHT)
    ys, xs = np.nonzero((alpha > 0) & (number == 0))
    wide = np.pad(number, FAR)
    out = number
    for _, y, x in STEPS:  # from the nearest neighbour to the furthest
        if not len(ys):
            break
        beside = wide[ys + y + FAR, xs + x + FAR]
        hit = beside > 0
        out[ys[hit], xs[hit]] = beside[hit]
        ys, xs = ys[~hit], xs[~hit]
    if len(ys):
        faint = np.zeros(alpha.shape, bool)
        faint[ys, xs] = True
        more, others = ndi.label(faint, EIGHT)
        out[ys, xs] = more[ys, xs] + count
        count += others
    return out, count


def rim(mask):
    """the pixels at the edge of a mask"""
    return mask & ~ndi.binary_erosion(mask, EIGHT)


def along(mask, line, reach=4):
    """the share of a mask's edge that has a line beside it"""
    at = part_of(mask, reach + 1)
    return wider(line[at], reach)[rim(mask[at])].mean()


def near_edges(pixels, reach):
    """where there is an edge on this layer alone, or one within reach"""
    return wider(edges(np.dstack([on_white(pixels), pixels[..., 3]])) > CLEAR, reach)


def along_edges(pixels, outline):
    """how much of an outline has an edge beside it on this layer alone, 0 to 1, and how much of it would have
    one if it lay elsewhere: a list of up to eight places around it"""
    reach = max(2, round(max(outline.shape) / DOTS / 2))
    ys, xs = np.nonzero(rim(outline))
    h, w = np.ptp(ys) + 1, np.ptp(xs) + 1
    top, left = max(ys.min() - 2 * h, 0), max(xs.min() - 2 * w, 0)
    there = near_edges(pixels[top : ys.max() + 2 * h, left : xs.max() + 2 * w], reach)

    def share(right, down):
        y, x = ys - top + down, xs - left + right
        inside = (y >= 0) & (y < there.shape[0]) & (x >= 0) & (x < there.shape[1])
        return there[y[inside], x[inside]].mean() if inside.mean() > 0.7 else None

    steps = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
    beside = [share(int(1.1 * x * w), int(1.1 * y * h)) for x, y in steps]
    return share(0, 0), [x for x in beside if x is not None]


def has_edge(pixels, outline):
    """Is there an edge along an outline on this layer alone? True or False if that is certain. None if it has
    edges beside the outline too, like a painting full of detail, or if there is no room beside it"""
    here, beside = along_edges(pixels, outline)
    if here < 0.3:
        return False
    return True if len(beside) > 2 and here > max(0.5, max(beside) + 0.3) else None


def alike(a, b):
    """how much two outlines run along the same way, 0 to 1. For 144 objects over photos, textures and lines
    it was above 0.7 if both showed the same thing, but for 3 of them, and else below, but for 3 tiny ones"""
    a, b = ndi.binary_fill_holes(a), ndi.binary_fill_holes(b)
    if not a.any() or not b.any():
        return 0.0
    size = min(x.stop - x.start for x in part_of(a))
    reach = int(np.clip(0.1 * size, 2, max(2, 1.5 * max(a.shape) / DOTS)))
    a, b = rim(a), rim(b)
    there, back = wider(b, reach)[a].mean(), wider(a, reach)[b].mean()
    return 2 * there * back / max(there + back, 1e-6)


def goes_on(alpha, outline, its):
    """is what is drawn inside an outline just as common right outside of it, like grass or rain? its: strokes
    that don't count there, because they belong to the object"""
    dot = max(2, round(max(outline.shape) / DOTS))
    beside = wider(outline, 3 * dot) & ~wider(outline, dot)
    return ((alpha > 0) & ~its)[beside].mean() > 0.3 * (alpha[outline] > 0).mean()


def lies_over(pixels, outline):
    """Does a layer lie over a thing like mist, a tint or the grain of paper? Those cover it and everything
    around it without gaps, far beyond where careless shading would end. And they know nothing of its outline:
    there are as many edges along it as elsewhere, mostly none"""
    alpha, size = pixels[..., 3].astype(np.float32), max(8, round(math.sqrt(outline.sum())))
    ring = wider(outline, size // 2) & ~wider(outline, size // 4)
    if ring.sum() < outline.sum() / 4:  # the thing fills the picture
        return False
    enough = ndi.uniform_filter(alpha, 5) > 0.3 * alpha[outline].mean()
    if min(enough[outline].mean(), enough[ring].mean()) < 0.95:
        return False
    here, beside = along_edges(pixels, outline)
    if not beside:  # it is so large that its outline fits nowhere else
        beside = near_edges(pixels, max(2, round(max(outline.shape) / DOTS / 2)))[ring]
    return abs(here - np.mean(beside)) < 0.15


def with_hidden(mask, alpha, shown):
    """What is clipped can only be seen in part. When most of what you see of a stroke belongs to the object,
    the whole stroke does. alpha: of the layer. shown: how much of that can be seen"""
    number, count = ndi.label(alpha > 0, EIGHT)
    its, seen = (np.bincount(number[x], minlength=count + 1) for x in (mask & (shown > 0), shown > 0))
    whole = its > 0.75 * seen
    whole[0] = False
    return mask | whole[number]


def whole(outlines, box):
    """The shape of a thing that isn't coloured, with everything inside of it: what the suggestions that fill
    the box about equally well hold together. One alone often shows nothing but lines, and some of them are
    open. It is needed only roughly, so it is a bit blocky"""
    step = coarse(outlines[0])
    few, fits = usable(outlines[:, ::step, ::step], np.asarray(box) / step)
    shape = np.any([m for m, f in zip(few, fits, strict=True) if f > fits[0] - 0.1], 0)
    return outlines[0] | finer(filled_in(without_gaps(shape)), step, outlines[0].shape)


def reaching(rgb, outlines, box, others=None):
    """The shape of something coloured. The best suggestion often lacks a part that isn't, like a fish's tail
    or the walls below a roof, but the box tells how far the thing reaches. So what others show beyond it is
    added if they fill the box better, or as well and are only a bit larger. Another colour, though, is mostly
    another thing: the brim of a hat, or a ball that lies in front of it. others: what is known to be that"""
    step = coarse(outlines[0])
    rgb, small, box = rgb[::step, ::step], outlines[:, ::step, ::step], np.asarray(box) / step
    few, fits = usable(small, box)
    dot = max(1, round(max(few[0].shape) / DOTS))
    best, more = filled_in(few[0]), np.zeros_like(few[0])
    but = np.zeros_like(best) if others is None else wider(others[::step, ::step], dot)
    solid = wider(~wider(~best, dot), dot)
    if solid.any() and (fills := fit(solid, box)) < 0.55:
        fits[0] = fills  # only some specks of its lines reach further
        but |= best
    for m, f in zip(few[1:], fits[1:], strict=True):
        better = f > fits[0] + 0.03 or (f > fits[0] - 0.01 and m.sum() < 1.3 * few[0].sum())
        if better and (m & few[0]).sum() > 0.95 * few[0].sum():
            part = filled_in(without_gaps(best | m)) & ~best
            part &= wider(part & ~wider(best, 2 * dot), 2 * dot)  # they differ a bit along the whole edge
            if uncoloured(rgb, part, but):
                more |= part
    return outlines[0] | finer(more, step, outlines[0].shape)


def usable(outlines, box):
    """Those suggestions that show the thing in the box and not something larger, without what lies beyond the
    box, and how well each fills it. The best one stays as it is and comes first"""
    place = near(box, outlines[0].shape)
    few = [outlines[0], *(m & place for m in outlines[1:] if (m & place).sum() > 0.8 * m.sum())]
    return few, [fit(m, box) for m in few]


def without_gaps(mask):
    """closes gaps of up to three dots"""
    by = max(1, round(1.5 * max(mask.shape) / DOTS))
    return mask | ~wider(~wider(np.pad(mask, by), by), by)[by:-by, by:-by]


def near(box, shape):
    """the place inside of a box, and a little more, because the language model doesn't measure exactly"""
    left, top, right, bottom = box
    more = 0.01 * max(shape) + 0.02 * max(right - left, bottom - top)
    out = np.zeros(shape, bool)
    out[wider_by(more, more, box)] = True
    return out


def beside(mask, box):
    """Does something lie mostly beside a box, even if that is a quarter larger on each side? Then it isn't
    what the box was drawn around. In a narrow strip of sky, for example, the model sees the mast beside it"""
    left, top, right, bottom = box
    here = wider_by(max(2, (right - left) / 4), max(2, (bottom - top) / 4), box)
    return mask[here].sum() < mask.sum() / 2


def wider_by(x, y, box):
    """the rows and columns of a box that is so much larger on each side"""
    left, top, right, bottom = box
    return slice(max(int(top - y), 0), int(bottom + y) + 1), slice(max(int(left - x), 0), int(right + x) + 1)


def finer(mask, step, shape):
    """from every step-th pixel back to all of them"""
    return mask.repeat(step, 0).repeat(step, 1)[: shape[0], : shape[1]]


def coarse(picture):
    """how many pixels can be left out where only the shape matters: half a dot of the model"""
    return max(1, max(picture.shape[:2]) // (2 * DOTS))


def fit(mask, box):
    """how well a mask fills a box: 1 if it reaches exactly from edge to edge"""
    if (at := part_of(mask)) is None:
        return 0.0
    (top, bottom), (left, right) = ((x.start, x.stop) for x in at)
    x0, y0, x1, y1 = box
    both = max(min(right, x1) - max(left, x0), 0) * max(min(bottom, y1) - max(top, y0), 0)
    return both / ((right - left) * (bottom - top) + (x1 - x0) * (y1 - y0) - both)


def uncoloured(rgb, shape, but=None):
    """Does the picture look the same inside of a thing as around it? Then it is drawn with nothing but lines,
    or it is white on white. Of 190 drawings with lines only, at least 54% inside was like around them, and of
    40 coloured ones at most 13%. but: what isn't looked at"""
    step = coarse(shape)
    rgb, shape = rgb[::step, ::step].astype(np.int16), shape[::step, ::step]
    dot = max(1, round(max(shape.shape) / DOTS))
    if (at := part_of(shape, 6 * dot)) is None:
        return False
    rgb, shape = rgb[at], shape[at]
    inside = shape & wider(~shape, 10 * dot) & ~wider(~shape, 2 * dot)
    around = wider(shape, 4 * dot) & ~wider(shape, dot)
    if but is not None:
        inside, around = inside & ~but[::step, ::step][at], around & ~wider(but[::step, ::step][at], dot)
    if not inside.any() or not around.any():
        return False
    nearest = ndi.distance_transform_edt(~around, return_distances=False, return_indices=True)
    across = rgb[tuple(nearest)][inside]
    return bool((np.abs(rgb[inside] - across).max(-1) < 16).mean() > 0.4)


def filled_in(outline):
    """an outline with everything inside of it. For something that is only drawn with lines it may be nothing
    but these lines, and where the edge of the picture cuts them off, it closes them"""
    full = ndi.binary_fill_holes(outline)
    for down, right in itertools.product((1, -1), repeat=2):
        here = full[::down, ::right]  # one corner after the other is at the top left
        sides = np.r_[here[::-1, 0], here[0, 1:]]
        if (sides & ~np.r_[False, sides[:-1]]).sum() == 2:  # one line goes out there and comes back
            closed = ndi.binary_fill_holes(np.pad(here, ((1, 0), (1, 0)), constant_values=True))[1:, 1:]
            if here.sum() < closed.sum() / 4:
                return closed[::down, ::right]
    return full


def goes_beyond(ink, mask, picture):
    """which ink outside of the picture is joined to an object that the edge of the picture cuts off, and the
    separate pieces that lie there, as numbers. ink: where something is drawn, also outside. mask: what
    belongs to the object inside. picture: where the picture is in it"""
    outside = ink.copy()
    outside[picture] = False
    pieces, count = ndi.label(outside, EIGHT)
    near = ndi.grey_dilation(pieces, footprint=EIGHT)[picture]  # which one touches the edge there
    its, all = (np.bincount(near[x], minlength=count + 1) for x in (mask, ink[picture]))
    joined = its > all / 2
    joined[0] = False
    return joined[pieces], pieces


SLACK = 0.02  # by this share of its longer side a box can be too tight


def beyond(box, at):
    """how far something at some rows and columns goes on beyond a box, as a share of its longer side"""
    left, top, right, bottom = box
    ys, xs = at
    far = max(left - xs.start, xs.stop - right, top - ys.start, ys.stop - bottom)
    return far / max(right - left, bottom - top)


def leaves(box, at, shape):
    """does something at some rows and columns reach an edge of the picture that isn't an edge of the box?"""
    (left, top, right, bottom), (ys, xs), (h, w) = box, at, shape
    slack = SLACK * max(right - left, bottom - top)
    room, ends = (left, top, w - right, h - bottom), (xs.start, ys.start, w - xs.stop, h - ys.stop)
    return any(r > slack and end <= 1 for r, end in zip(room, ends, strict=True))


def far_from(box, ink, far=0.2):
    """what of some ink goes on far beyond a box, or from there out of the picture"""
    piece, _ = ndi.label(ink, EIGHT)
    places = enumerate(ndi.find_objects(piece), 1)
    away = [i for i, at in places if beyond(box, at) > far or leaves(box, at, ink.shape)]
    return np.isin(piece, away)


def its_own(box, ink, mask, thin):
    """What of some ink around an outline belongs to it, although it is joined to other things: what it
    encloses, and what ends inside of the box and is so thin that the outline can miss it, like whiskers"""
    piece, _ = ndi.label(ink, EIGHT)
    closed = ndi.binary_fill_holes(mask)
    places, own = ndi.find_objects(piece), []
    for i in np.unique(piece[wider(mask, 1)]):
        if i and beyond(box, places[i - 1]) <= SLACK:
            its, body = (np.pad(x, 1) for x in (piece[places[i - 1]] == i, closed[places[i - 1]]))
            solid = ndi.binary_fill_holes(its | body) & ~body  # a ball that lies behind it is only an arc
            if 2 * ndi.distance_transform_edt(solid).max() - 1 < thin:
                own.append(i)
    return np.isin(piece, own)


def feelers(rgb, mask, box):
    """The thin parts of a painted thing that its outline has missed, like a mast, an antenna or whiskers.
    They touch the thing, stick out of it and end inside of its box, and they set themselves off against what
    is on both sides"""
    (left, top, right, bottom), (h, w) = box, mask.shape
    dot, more = max(h, w) / DOTS, 0.2 * max(right - left, bottom - top)
    step = max(1, int(dot / 4))
    ys, xs = (
        np.arange(max(int(a - more), 0), min(int(b + more) + 1, n), step)
        for a, b, n in ((top, bottom, h), (left, right, w))
    )
    its = wider(mask, 2)[np.ix_(ys, xs)]
    if its.all():
        return np.zeros_like(mask)
    # in its place the colours around it, or a gap between a mast and a sail would be thin, too
    nearest = ndi.distance_transform_edt(its, return_distances=False, return_indices=True)
    bare = rgb[np.ix_(ys, xs)][tuple(nearest)]
    size = 2 * round(2 * dot / step) + 1
    line = np.minimum(narrow(bare, size), np.abs(bare - ground(bare, 3 * size)).max(-1))
    here = [(a - b[0]) / step for a, b in zip(box, (xs, ys, xs, ys), strict=True)]
    beside = line[~near(here, line.shape)]
    usual = np.percentile(beside, 95) if len(beside) else 0  # by a texture, like grass
    ink = (line > max(25, 1.5 * usual)) & ~its
    own = its_own(here, sticking_out(ink, its, dot / step), its, size + 0.5)
    out = np.zeros_like(mask)
    out[ys[0] : ys[-1] + step, xs[0] : xs[-1] + step] = finer(own, step, (h - ys[0], w - xs[0]))
    return wider(out, 1) | wider(out, 3) & wider(mask, 2)


def sticking_out(ink, mask, least):
    """The pieces of some ink that belong to a thing by how they lie: they reach further than a rubber band
    around it, by at least so many pixels, or touch it only where they begin. The lines of a tree in front of
    a wall do neither: the wall is all along them"""
    angle = np.linspace(0, 2 * np.pi, 36, endpoint=False)
    ways = np.array([np.sin(angle), np.cos(angle)])
    band = (np.argwhere(mask & ~ndi.binary_erosion(mask)) @ ways).max(0)
    piece, count = ndi.label(ink, EIGHT)
    there = np.argwhere(ink)
    good = np.zeros(count + 1, bool)
    good[piece[tuple(there[(there @ ways - band).max(1) > least].T)]] = True
    around = wider(ink, 1) & ~ink
    beside = ndi.grey_dilation(piece, size=(3, 3))[around]
    touching = np.bincount(beside, mask[around], count + 1)
    good |= (touching < np.bincount(beside, minlength=count + 1) / 3) & (touching < 6 * least)
    return ink & good[piece]


def narrow(rgb, size):
    """how much each pixel differs from what is on both sides of it, if it belongs to something narrower"""
    size = size, size, 1
    light = rgb - ndi.maximum_filter(ndi.minimum_filter(rgb, size), size).astype(np.int16)
    dark = ndi.minimum_filter(ndi.maximum_filter(rgb, size), size).astype(np.int16) - rgb
    return np.maximum(light, dark).max(-1)


def ground(rgb, size):
    """the usual colour in a wide window around each pixel"""
    step = max(1, size // 12)
    few = rgb[::step, ::step].astype(np.int16)
    few = ndi.median_filter(few, (size // step, size // step, 1))
    return few.repeat(step, 0).repeat(step, 1)[: rgb.shape[0], : rgb.shape[1]]


def soft_edge(alpha, its, solid=0.25, far=0.6):
    """The ink around some other that belongs to it because it fades out from there, like the edge that a soft
    brush leaves, or a glow. All of it is faint, it ends in next to nothing, and it doesn't reach far"""
    piece, count = ndi.label((alpha > 0) & ~its, EIGHT)
    places, own = ndi.find_objects(piece), np.zeros(count + 1, bool)
    if at := part_of(its):
        box = at[1].start, at[0].start, at[1].stop, at[0].stop
        for i in np.unique(piece[wider(its, 1)]):
            if i and beyond(box, places[i - 1]) <= far:
                here = tuple(slice(max(x.start - 1, 0), x.stop + 1) for x in places[i - 1])
                one, ink = piece[here] == i, alpha[here]
                end = ink[one & wider(ink == 0, 1)]
                own[i] = ink[one].max() <= solid * alpha.max() and len(end) and np.median(end) <= 5
    return own[piece]


def strokes_of(
    alpha, mask, box, others=None, cut=None, *, whole=0.75, share=0.2, graze=0.4, local=0.7, own=0.5
):
    """the object's ink on one layer, as a mask, and which of it are whole strokes.

    A stroke that is at least `whole` inside the outline is taken whole, and so is a separate piece that lies
    in the box and at least `share` under the outline, like a leaf that was outlined badly. A stroke that only
    grazes the object is left whole. Ink that is joined to other things is cut along the outline, except for
    what is its_own(), and the soft edge that the cut leaves behind is taken too. The ground that something
    painted stands on weighs little beside it. But it goes on far beyond the box, or from there out of the
    picture, so it is cut off as well.

    others: where other things lie inside the object. Their strokes are left. cut: where they are on this
    layer, so that they are cut out of what they are joined to
    """
    out, entire = np.zeros((2, *alpha.shape), bool)
    ink = np.flatnonzero(alpha)  # most of a layer is empty, so everything here goes over the ink only
    if not len(ink) or not mask.any():
        return out, entire
    number, count = strokes(alpha)
    weight = alpha.ravel()[ink].astype(float)
    stroke = number.ravel()[ink]

    def on(m):
        return m.ravel()[ink]

    def amount(where=1.0, of=stroke, n=count):
        return np.bincount(of, weight * where, n + 1)

    body = wider(mask, 1)
    at_it, near = on(body), on(wider(mask, 3))
    inside = amount(near) / np.maximum(amount(), 1e-6)
    take = inside >= whole
    pieces = ndi.find_objects(number)
    for i in np.nonzero(inside >= share)[0]:
        if i and pieces[i - 1]:
            take[i] |= beyond(box, pieces[i - 1]) <= SLACK

    foreign, other = np.zeros(count + 1, bool), np.zeros(len(ink), bool)
    if others is not None:
        foreign = amount(on(wider(others, 3))) >= whole * amount()
    if cut is not None:
        other = on(cut)
    take &= ~foreign

    depth = np.zeros(alpha.shape)
    at = part_of(mask, 1)
    depth[at] = ndi.distance_transform_edt(mask[at])
    size = max(depth.max(), 1)
    reach = np.zeros(count + 1)
    np.maximum.at(reach, stroke, on(depth))
    # an outline lies at the edge of the object almost entirely, a neighbour mostly beyond it
    long = max(x.stop - x.start for x in part_of(mask))
    around = on(wider(mask, max(8, int(0.5 * size), long // 3)))
    here = amount(near) / np.maximum(amount(around), 1e-6)
    leave = (inside < whole) & ~take & (reach < graze * size) & (here < local)
    take[0] = leave[0] = False
    out.ravel()[ink[take[stroke] & ~at_it]] = True
    away = on(far_from(box, out))
    out[:] = False
    entire.ravel()[ink[(take & (amount(away) == 0))[stroke] & ~other]] = True
    at = part_of(mask, 5)
    for i in np.nonzero(leave & (amount(on(wider(mask, 4))) > 0))[0]:
        # a line that runs along at least `own` of the edge is the object's own, whatever it is joined to
        leave[i] = along(mask[at], number[at] == i) < own
    leave |= foreign
    chosen = ((at_it & ~leave[stroke]) | (take[stroke] & ~away)) & ~other

    out.ravel()[ink[~chosen & (~leave & (inside > 0))[stroke] & ~other]] = True
    chosen |= on(its_own(box, out, body, 2.5 * max(mask.shape) / DOTS))
    out[:] = False

    rest, at = ~chosen & ~leave[stroke] & ~other, part_of(mask, 8)
    out.ravel()[ink[rest]] = True
    out[at] &= ~ndi.binary_opening(out[at], EIGHT)  # a hair of its edge may hang on something that stays
    crumb, crumbs = ndi.label(out, EIGHT)
    crumb = on(crumb)
    beside = amount(rest & on(wider(mask, 5)), crumb, crumbs)
    beside = beside / np.maximum(amount(rest, crumb, crumbs), 1e-6) >= 0.97
    beside[0] = False
    out[:] = False
    out.ravel()[ink[chosen | beside[crumb]]] = True
    return out | soft_edge(alpha, out), entire | soft_edge(alpha, entire)


def painted_into(layer, mask):
    """is the object part of a painted surface, with paint all around it? None if it isn't on this layer"""
    alpha, colour = layer[..., 3], layer[..., :3].astype(np.float32)
    ring = wider(mask, 16) & ~wider(mask, 5)
    if not alpha[mask].any():
        return None
    plain = colour[mask].std(0).max() < 12
    if not ring.any():  # it fills the whole picture
        return None if plain else False
    if (alpha[ring] > 245).mean() <= 0.97:
        return False
    same = np.abs(colour[mask].mean(0) - colour[ring].mean(0)).max() < 12
    return None if plain and same else True  # a background that goes on behind the object

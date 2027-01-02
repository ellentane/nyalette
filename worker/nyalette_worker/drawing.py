# SPDX-License-Identifier: GPL-3.0-or-later
"""The hidden copy, as the worker sees it.

Pixels are fetched only when somebody looks at them, and again only when they have changed. Large drawings
are looked at in a smaller version: finding a flower doesn't need 600 dpi. Changes are always made in full
size. All pixels are 8 bit, red green blue alpha, not premultiplied. Layers come from the bottom to the top.
"""

import itertools
import math
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np

LONG = 3000  # the longer side of the smaller version has at most this many pixels
ERASE = -1  # instead of a colour, for a line that takes paint away
# numbers for the files with pixels. They go on from one request to the next, so that what is left of one that
# failed is in nobody's way
NAMES = itertools.count()


# what a layer is: the name of its class in Krita, and what Krita's own Python calls it
KINDS = {
    "KisPaintLayer": "paintlayer",
    "KisGroupLayer": "grouplayer",
    "KisShapeLayer": "vectorlayer",
    "KisAdjustmentLayer": "filterlayer",
    "KisGeneratorLayer": "filllayer",
    "KisCloneLayer": "clonelayer",
    "KisFileLayer": "filelayer",
    "KisTransparencyMask": "transparencymask",
    "KisFilterMask": "filtermask",
    "KisTransformMask": "transformmask",
    "KisSelectionMask": "selectionmask",
    "KisColorizeMask": "colorizemask",
}


def fetch(krita, rect, **what):
    """pixels from Krita, one after the other. They come in a file"""
    return taken(krita.do("read", rect=rect.wire, **what))


def taken(answer):
    """the pixels that came with an answer"""
    file = Path(answer["file"])
    try:
        return np.fromfile(file, np.uint8)
    finally:
        file.unlink(missing_ok=True)


def send(krita, order, files, **details):
    """an order with something large, in files that only Krita finds. files: {what the order calls it:
    numbers}"""
    paths = {what: krita.folder / f"write-{next(NAMES)}" for what in files}
    try:
        for what, path in paths.items():
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(np.ascontiguousarray(files[what]))
        return krita.do(order, **details, **{what: path.name for what, path in paths.items()})
    except BaseException:  # somebody has pressed Stop, for example, and then nobody fetches them
        for path in paths.values():
            path.unlink(missing_ok=True)
        raise


def smaller(rgba, step):
    """as helper/copy.cpp does it: averages in which see-through pixels count for less. Alpha is rounded up,
    so that the faintest pixel is still there"""
    if step == 1:
        return rgba
    h, w = rgba.shape[:2]
    rows, columns = -(-h // step), -(-w // step)
    wide = np.zeros((rows * step, columns * step, 5), np.uint32)
    alpha = rgba[..., 3:].astype(np.uint32)
    wide[:h, :w] = np.dstack([rgba[..., :3] * alpha, alpha, np.ones_like(alpha)])
    total = wide.reshape(rows, step, columns, step, 5).sum((1, 3)).astype(np.int64)
    alpha, count = total[..., 3:4], total[..., 4:]
    colour = np.where(alpha > 0, (total[..., :3] + alpha // 2) // np.maximum(alpha, 1), 0)
    return np.dstack([colour, -(-alpha // count)]).astype(np.uint8)


class Rect(NamedTuple):
    """from x0, y0 up to but not including x1, y1"""

    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def w(self):
        return max(0, self.x1 - self.x0)

    @property
    def h(self):
        return max(0, self.y1 - self.y0)

    @property
    def empty(self):
        return self.w == 0 or self.h == 0

    @property
    def area(self):
        return self.w * self.h

    @property
    def middle(self):
        return np.array([(self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2])

    @property
    def cut(self):
        """for taking this part out of an array"""
        return slice(self.y0, self.y0 + self.h), slice(self.x0, self.x0 + self.w)

    @property
    def wire(self):
        """as Krita wants it: left, top, width, height"""
        return [int(self.x0), int(self.y0), int(self.w), int(self.h)]

    def moved(self, x, y):
        return Rect(self.x0 + x, self.y0 + y, self.x1 + x, self.y1 + y)

    def grown(self, by):
        return Rect(self.x0 - by, self.y0 - by, self.x1 + by, self.y1 + by)

    def both(self, other):
        """the part they share"""
        return Rect(
            max(self.x0, other.x0), max(self.y0, other.y0), min(self.x1, other.x1), min(self.y1, other.y1)
        )

    def around(self, other):
        """the smallest one that holds both"""
        if self.empty or other.empty:
            return other if self.empty else self
        return Rect(
            min(self.x0, other.x0), min(self.y0, other.y0), max(self.x1, other.x1), max(self.y1, other.y1)
        )

    def parts(self, rows=512):
        """one below the other, so that something large needs little memory"""
        return [Rect(self.x0, y, self.x1, min(y + rows, self.y1)) for y in range(self.y0, self.y1, rows)]

    @classmethod
    def around_points(cls, points, more=0):
        """around all points, and `more` pixels on every side"""
        low, high = np.floor(points.min(0) - more), np.ceil(points.max(0) + more)
        return cls(*map(int, low[:2]), *map(int, high[:2]))

    @classmethod
    def of(cls, mask):
        """around everything that is set in a mask"""
        ys, xs = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
        return cls(int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1) if len(xs) else cls(0, 0, 0, 0)


def tidy(name):
    return name.strip(" '\"").lower()


@dataclass(eq=False)
class Layer:
    id: str
    name: str
    type: str
    depth: int
    visible: bool
    locked: bool
    opacity: int
    blend: str
    bounds: Rect
    plain: bool  # a paint layer whose pixels can be read and written
    fresh: bool  # this edit has added it
    clipped: bool = False  # it can only be seen on what lies below it in its group: Krita's Inherit Alpha
    label: str = ""  # what the model calls it: its name, with a number if there are others of that name

    @classmethod
    def of(cls, row):
        """as Krita describes it"""
        left, top, w, h = row["bounds"]
        return cls(**row | {"bounds": Rect(left, top, left + w, top + h)})

    def __eq__(self, other):
        return isinstance(other, Layer) and self.id == other.id

    def __hash__(self):
        return hash(self.id)


class Drawing:
    def __init__(self, krita):
        self.krita = krita
        self.seen = {}  # small versions: (id of a layer, or "" for the picture; "work" or "before")
        self.saved = None
        self.labels = {}  # {id of a layer: (its name, its label)}
        self.refresh()
        self.first = dict(self.labels)

    # ---- looking
    def refresh(self):
        s = self.krita.do("state")
        self.w, self.h, self.active = s["w"], s["h"], s["active"]
        self.k = max(1, math.ceil(max(self.w, self.h) / LONG))
        self.layers = [Layer.of(x) for x in s["layers"]]
        self.label()

    def label(self):
        """No two layers have the same label, and it stays while the drawing changes, because the model has
        planned all of its steps with what it has read at the start"""
        self.labels = {x.id: v for x in self.layers if (v := self.labels.get(x.id)) and v[0] == x.name}
        names, taken = Counter(x.name for x in self.layers), {label for _, label in self.labels.values()}
        for x in reversed(self.layers):
            if x.id not in self.labels:
                label, n = x.name, 2 if x.name in taken else 1
                while label in taken or names[label] > (label == x.name):  # another one is called that
                    label, n = f"{x.name} #{n}", n + 1
                self.labels[x.id] = x.name, label
                taken.add(label)
            x.label = self.labels[x.id][1]

    def before(self):
        """the layers as they were before this request"""
        return [Layer.of(x) for x in self.krita.do("state", of="before")["layers"]]

    @property
    def all(self):
        return Rect(0, 0, self.w, self.h)

    @property
    def shape(self):
        """of the smaller version: height and width"""
        return -(-self.h // self.k), -(-self.w // self.k)

    def layer(self, id):
        return next(x for x in self.layers if x.id == id)

    def known(self, name):
        """the layer that the model means, if there is one. What it has read goes first, and only then what is
        nearly the same"""
        for same in (
            lambda x: x.label == name,
            lambda x: tidy(x.label) == tidy(name),
            lambda x: tidy(x.name) == tidy(name),
        ):
            found = [x for x in reversed(self.layers) if same(x)]
            if len(found) > 1:
                raise ValueError(f"{name!r} can be {' or '.join(repr(x.label) for x in found)}; say which")
            if found:
                return found[0]
        return None

    def named(self, name):
        if layer := self.known(name):
            return layer
        raise ValueError(f"no layer called {name!r}; there are {[x.label for x in self.layers]}")

    def group(self, layer):
        """the group or layer that this one is in, if any"""
        before = self.layers[: self.layers.index(layer)]
        return next((x for x in reversed(before) if x.depth < layer.depth), None)

    def lock(self, layer):
        """what keeps a layer from being changed: itself or a group it is in, if any of them is locked"""
        while layer and not layer.locked:
            layer = self.group(layer)
        return layer

    def hidden(self, layer):
        """nobody sees it, because it or a group it is in is hidden"""
        while layer and layer.visible:
            layer = self.group(layer)
        return layer is not None

    def look(self, layer):
        """its opacity, from 0 to 1, and how it mixes with what is below, both together with its groups"""
        opacity, blend = 1.0, "normal"
        while layer:
            opacity *= layer.opacity / 255
            blend = layer.blend if blend == "normal" else blend
            layer = self.group(layer)
        return opacity, blend

    def clip(self, layer):
        """how much of a layer can be seen, 0 to 1, for every pixel of the smaller version. What is clipped is
        only seen on what lies below it in its group. None: all of it"""
        seen = None
        while layer:
            group = self.group(layer)
            if layer.clipped:
                first = self.layers.index(group) + 1 if group else 0
                below = [x for x in self.layers[first : self.layers.index(layer)] if x.depth == layer.depth]
                seen = self.covered(below) * (1 if seen is None else seen)
            layer = group
        return seen

    def covered(self, layers):
        """how much of every pixel some layers and groups paint together, 0 to 1"""
        rest = np.ones(self.shape, np.float32)
        for x in layers:
            if not x.visible or x.clipped or x.type.endswith("Mask") or x.type == "KisAdjustmentLayer":
                continue
            if x.type == "KisGroupLayer":
                part = self.covered([y for y in self.with_all(x) if y.depth == x.depth + 1])
            elif x.plain:
                part = self.small(x)[..., 3] / np.float32(255)
            else:  # vectors, for example, whose pixels can't be read
                part, there, k = np.zeros_like(rest), x.bounds.both(self.all), self.k
                part[there.y0 // k : -(-there.y1 // k), there.x0 // k : -(-there.x1 // k)] = 1
            rest *= 1 - part * (x.opacity / 255)
        return 1 - rest

    def shown(self, layer):
        """the smaller version of a layer without what nobody can see because it is clipped"""
        pixels, clip = self.small(layer), self.clip(layer)
        if clip is not None:
            pixels = pixels.copy()
            pixels[..., 3] = np.ceil(pixels[..., 3] * clip)
        return pixels

    def with_all(self, layer):
        """a layer and everything in it"""
        rest = self.layers[self.layers.index(layer) + 1 :]
        return [layer, *itertools.takewhile(lambda x: x.depth > layer.depth, rest)]

    def within(self, layer):
        """the paint layers of a group, or the layer itself"""
        all = self.with_all(layer)
        for x in all:
            if not x.plain and x.type != "KisGroupLayer":
                raise ValueError(f"{x.label!r} is not a paint layer with 8-bit colours and can't be changed")
        return [x for x in all if x.plain]

    def small(self, layer=None, of="work"):
        """a layer, or the finished picture, at 1/k of its size. Don't change what you get"""
        key = layer.id if layer else "", of
        if key not in self.seen:
            out = np.zeros((*self.shape, 4), np.uint8)
            part = self.all
            if layer:  # only where something is painted
                k, b = self.k, layer.bounds.both(self.all)
                part = Rect(b.x0 // k * k, b.y0 // k * k, -(-b.x1 // k) * k, -(-b.y1 // k) * k).both(self.all)
            if not part.empty:
                s = Rect(*(v // self.k for v in part[:2]), *(-(-v // self.k) for v in part[2:]))
                out[s.cut] = self.read(layer, part, self.k, of)
            out.flags.writeable = False
            self.seen[key] = out
        return self.seen[key]

    def crop(self, layer, rect, of="work"):
        """a part of a layer in full size. It may lie outside the picture, where layers go on"""
        if self.k == 1 and rect == rect.both(self.all):
            return self.small(layer, of)[rect.cut].copy()
        return self.read(layer, rect, 1, of)

    def read(self, layer, rect, step=1, of="work"):
        """the same straight from Krita, without what is remembered here"""
        pixels = fetch(self.krita, rect, id=layer.id if layer else "", step=step, of=of)
        return pixels.reshape(-(-rect.h // step), -(-rect.w // step), 4)

    # ---- between the smaller version and the full size
    def full(self, rect):
        """a part of the smaller version in the coordinates of the full size"""
        return Rect(*(v * self.k for v in rect)).both(self.all)

    def enlarge(self, small, rect):
        """a mask or another map of the smaller version, for a part of the full size. Outside of the picture
        it is the same as at its edge"""
        k = self.k
        if k == 1 and rect == rect.both(self.all):
            return small[rect.cut]
        ys, xs = np.arange(rect.y0, rect.y1) // k, np.arange(rect.x0, rect.x1) // k
        return small[ys.clip(0, len(small) - 1)[:, None], xs.clip(0, small.shape[1] - 1)[None, :]]

    # ---- changing
    def put(self, layer, rect, rgba):
        """replaces a part of a layer"""
        files = {"file": rgba.astype(np.uint8, copy=False)}
        send(self.krita, "write", files, id=layer.id, rect=rect.wire)
        old, inside = self.seen.get((layer.id, "work")), rect.both(self.all)
        self.changed(layer)
        if self.k == 1 and old is not None:  # no need to read again what we have just written
            new = old.copy()
            new[inside.cut] = rgba[inside.moved(-rect.x0, -rect.y0).cut]
            new.flags.writeable = False
            self.seen[layer.id, "work"] = new
        if not rect.empty:
            layer.bounds = layer.bounds.around(rect)

    def draw(self, layer, brush, size, opacity, colour, lines, then=None):
        """draws lines with one of Krita's brushes. lines: x, y and pressure of every point, in pixels.
        colour: 0xrrggbb, or ERASE. size and colour: one for all lines or one for each. then: a part of the
        layer, in full size. What it looks like afterwards is what you get back"""
        points = np.vstack([np.column_stack([x, 5.0 * np.arange(len(x))]) for x in lines])  # 5 ms each
        colour, wide = np.asarray(colour).tolist(), np.asarray(size, float).tolist()
        how = {"brush": brush, "size": wide, "opacity": float(opacity), "colour": colour}
        if then:
            how["then"] = then.wire
        counts = [len(x) for x in lines]
        answer = send(self.krita, "strokes", {"file": points}, id=layer.id, counts=counts, **how)
        self.changed(layer)
        layer.bounds = layer.bounds.around(Rect.around_points(points, np.max(size)))
        return taken(answer).reshape(then.h, then.w, 4) if then else None

    def brushes(self):
        """the names of those brushes that Krita really has"""
        return self.krita.do("brushes")["there"]

    def guides(self, points):
        """vanishing points for the pen, in pixels, instead of those that this edit has added before"""
        self.krita.do("guides", points=[[float(x), float(y)] for x, y in points])

    def changed(self, *layers):
        """these have to be read again, and the picture too"""
        for x in layers:
            self.seen.pop((x.id, "work"), None)
        self.seen.pop(("", "work"), None)

    def place(self, where, of=None, without=()):
        """for Krita: top, bottom, or above or below another layer. without: what is moved there"""
        rest = [x for x in self.layers if x not in without]
        if where == "above":
            return {"above": of.id}
        depth, group = (of.depth, self.group(of)) if where == "below" else (1, None)
        if where == "below":
            rest = rest[: rest.index(of)]
        if where != "bottom":
            same = itertools.takewhile(lambda x: x.depth >= depth, reversed(rest))
            if below := next((x for x in same if x.depth == depth), None):
                return {"above": below.id}
        return {"into": group.id} if group else {}

    def add(self, name, where="top", of=None):
        """a new, empty layer"""
        id = self.krita.do("add", name=name, **self.place(where, of))["id"]
        self.refresh()
        return self.layer(id)

    def set(self, layer, **settings):
        """name, opacity (0 to 255), visible, locked"""
        self.krita.do("set", id=layer.id, **settings)
        self.changed()
        self.refresh()

    def move(self, layer, where, of=None):
        """puts a layer, with everything in it, somewhere else"""
        self.krita.do("put", id=layer.id, **self.place(where, of, self.with_all(layer)))
        self.changed()
        self.refresh()

    # ---- a step that fails must leave nothing behind
    def mark(self):
        self.krita.do("mark")
        self.saved = dict(self.seen), dict(self.labels)

    def back(self):
        self.krita.do("back")
        (self.seen, self.labels), self.saved = self.saved, None
        self.refresh()

    def restart(self):
        """takes back everything that was done in this request"""
        self.krita.do("restart")
        self.seen, self.labels, self.saved = {}, dict(self.first), None
        self.refresh()

    def edited(self):
        """what this request has painted so far: {layer: [parts]}"""
        layers = self.krita.do("changed")["layers"]
        return {
            self.layer(id): [Rect(x, y, x + w, y + h) for x, y, w, h in parts] for id, parts in layers.items()
        }

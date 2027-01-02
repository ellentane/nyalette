# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for Krita, so that the worker's tools can be tested in milliseconds. It carries out the same
orders on a scene of tests/scene.py, and counts what it is asked for."""

import copy
import tempfile
from collections import Counter
from dataclasses import replace
from itertools import takewhile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

import scene
from nyalette_worker.drawing import KINDS, smaller
from nyalette_worker.pen import INK
from nyalette_worker.talk import Refused


class FakeKrita:
    def __init__(self, drawing: scene.Drawing, active=None):
        self.start = self.before = drawing
        self.work = copy.deepcopy(drawing)
        for d in (self.start, self.work):
            for i, x in enumerate(d.layers):  # simple ids: the name that the layer had at first
                x.id = x.name if all(y.name != x.name for y in d.layers[:i]) else f"{x.name} ({i})"
        self.active = active or drawing.layers[-1].id
        self.temporary = tempfile.TemporaryDirectory(prefix="fake-krita-")
        self.folder = Path(self.temporary.name)
        self.asked, self.marked, self.files = Counter(), None, 0
        self.said, self.drawn = [], []
        self.brushes = ["ink", "pencil", "soft", "marker", "bristles", "flat", "round", "air", "blender"]
        self.brushes += ["thick", "rake", "wash", "fringe", "sumi", "rough"]

    def do(self, order, **details):
        self.asked[order] += 1
        return getattr(self, "do_" + order)(**details) or {}

    def tell(self, what, **details):
        self.asked["tell " + what] += 1
        self.said.append({"what": what, **details})

    def check(self):
        pass

    def layer(self, id, drawing=None):
        for x in (drawing or self.work).layers:
            if x.id == id:
                return x
        raise Refused("this layer doesn't exist, or its pixels can't be changed")

    def do_state(self, of="work"):
        rows = []
        for x in (self.before if of == "before" else self.work).layers:
            ys, xs = (np.flatnonzero((x.rgba[..., 3] > 0).any(a)) for a in (1, 0))
            b = [0, 0, 0, 0] if not len(xs) else [xs.min(), ys.min(), np.ptp(xs) + 1, np.ptp(ys) + 1]
            rows.append(
                {
                    "id": x.id,
                    "name": x.name,
                    "type": x.type,
                    "depth": x.depth,
                    "visible": x.visible,
                    "locked": x.locked,
                    "opacity": round(x.opacity * 255),
                    "blend": x.blend,
                    "bounds": [int(v) for v in b],
                    "plain": x.type == "KisPaintLayer",
                    "clipped": x.clipped,
                    "fresh": all(s.id != x.id for s in self.start.layers),
                }
            )
        return {"w": self.work.w, "h": self.work.h, "active": self.active, "layers": rows}

    def do_read(self, rect, id="", step=1, of="work"):
        self.asked[f"read {id or 'picture'}"] += 1
        drawing = self.before if of == "before" else self.work
        x, y, w, h = rect
        out = np.zeros((h, w, 4), np.uint8)
        x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, drawing.w), min(y + h, drawing.h)
        if x1 > x0 and y1 > y0:
            cut = np.s_[y0:y1, x0:x1]
            if id:
                seen = self.layer(id, drawing).rgba[cut]
            else:
                parts = [replace(x, rgba=x.rgba[cut]) for x in drawing.layers]
                seen = scene.flat(scene.Drawing(x1 - x0, y1 - y0, parts))
            out[y0 - y : y1 - y, x0 - x : x1 - x] = seen
        self.files += 1
        file = self.folder / f"read-{self.files}"
        smaller(out, step).tofile(file)
        return {"file": str(file)}

    def do_write(self, id, rect, file):
        file = self.folder / Path(file).name
        x, y, w, h = rect
        new = np.fromfile(file, np.uint8).reshape(h, w, 4)
        file.unlink()
        rgba = self.layer(id).rgba
        x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, self.work.w), min(y + h, self.work.h)
        if x1 > x0 and y1 > y0:
            rgba[y0:y1, x0:x1] = new[y0 - y : y1 - y, x0 - x : x1 - x]

    def do_strokes(self, id, brush, size, opacity, colour, counts, file, then=None):
        """round dots along every line, which is roughly what the ink brush does"""
        file = self.folder / Path(file).name
        points = np.fromfile(file, np.float64).reshape(-1, 4)
        file.unlink()
        assert sum(counts) == len(points)
        layer, lines = self.layer(id), np.split(points, np.cumsum(counts)[:-1])
        how = {"brush": brush, "size": size, "opacity": opacity, "colour": colour}
        self.drawn.append({**how, "lines": lines})
        colours = colour if isinstance(colour, list) else [colour] * len(lines)
        sizes = size if isinstance(size, list) else [size] * len(lines)
        for line, size, colour in zip(lines, sizes, colours, strict=True):
            low, high = line[:, :2].min(0) - size / 2 - 2, line[:, :2].max(0) + size / 2 + 3
            left, top = low.astype(int).clip(0)
            right, bottom = np.minimum(high.astype(int), (self.work.w, self.work.h))
            if right <= left or bottom <= top:
                continue
            mask = np.zeros((bottom - top, right - left), np.float32)
            line = line - (left, top, 0, 0)
            way = np.r_[0, np.cumsum(np.hypot(*np.diff(line[:, :2], axis=0).T))]
            close = np.linspace(0, way[-1], int(way[-1] / max(1, size / 8)) + 2)  # so close that it is a line
            for x, y, pressure, _ in np.stack([np.interp(close, way, v) for v in line.T], 1):
                r = size * (np.interp(pressure, *INK[::-1]) if brush == "ink" else pressure) / 2
                x0, y0 = (max(0, int(v - r - 1)) for v in (x, y))
                part = mask[y0 : max(0, int(y + r + 2)), x0 : max(0, int(x + r + 2))]
                ys, xs = np.ogrid[: part.shape[0], : part.shape[1]]
                inside = r - np.hypot(xs + x0 + 0.5 - x, ys + y0 + 0.5 - y)
                np.maximum(part, (inside + 0.5).clip(0, 1), out=part)
            box = left, top, right, bottom
            if colour < 0:
                alpha = layer.rgba[top:bottom, left:right, 3]
                alpha[:] = (alpha * (1 - mask * opacity)).round()
            elif brush == "blender":
                self.blend(layer, mask * opacity, box, size / 5)
            else:
                rgb = [colour >> 16, colour >> 8 & 255, colour & 255]
                scene.lay(layer, mask * opacity, box, rgb)
        return self.do_read(then, id) if then else None

    @staticmethod
    def blend(layer, mask, box, wide):
        """a brush without a colour of its own: it mixes what is there"""
        (left, top, right, bottom), far = box, int(3 * wide) + 1
        near = max(0, top - far), max(0, left - far)
        there = layer.rgba[near[0] : bottom + far, near[1] : right + far].astype(np.float32)
        there[..., :3] *= there[..., 3:] / 255
        mixed = ndi.gaussian_filter(there, (wide, wide, 0), mode="nearest")
        at = slice(top - near[0], bottom - near[0]), slice(left - near[1], right - near[1])
        there = there[at] + (mixed[at] - there[at]) * mask[..., None]
        there[..., :3] *= 255 / np.maximum(there[..., 3:], 1)
        layer.rgba[top:bottom, left:right] = there.round().clip(0, 255)

    def do_brushes(self):
        return {"there": self.brushes}

    def do_guides(self, points):
        self.work.guides = [*getattr(self.start, "guides", []), *points]

    def with_all(self, id):
        """a layer and everything in it"""
        x = self.layer(id)
        rest = self.work.layers[self.work.layers.index(x) + 1 :]
        return [x, *takewhile(lambda y: y.depth > x.depth, rest)]

    def insert(self, new, above, into):
        """puts layers above another one and everything in it, or to the bottom of a group or of everything"""
        at, depth = 0, 1
        if above:
            below = self.with_all(above)
            at, depth = self.work.layers.index(below[-1]) + 1, below[0].depth
        elif into:
            group = self.layer(into)
            at, depth = self.work.layers.index(group) + 1, group.depth + 1
        deeper = depth - new[0].depth
        for x in new:
            x.depth += deeper
        self.work.layers[at:at] = new

    def do_add(self, name, above="", into=""):
        new = scene.Layer(name, np.zeros((self.work.h, self.work.w, 4), np.uint8))
        self.files += 1
        new.id = f"new-{self.files}"
        self.insert([new], above, into)
        return {"id": new.id}

    def do_set(self, id, name=None, opacity=None, visible=None, locked=None):
        x = self.layer(id)
        x.name = x.name if name is None else name
        x.opacity = x.opacity if opacity is None else opacity / 255
        x.visible = x.visible if visible is None else visible
        x.locked = x.locked if locked is None else locked

    def do_put(self, id, above="", into=""):
        all = self.with_all(id)
        self.work.layers = [x for x in self.work.layers if x not in all]
        self.insert(all, above, into)

    def do_mark(self):
        self.marked = copy.deepcopy(self.work)

    def do_back(self):
        self.work, self.marked = self.marked, None

    def do_changed(self):
        """in squares of 64, like Krita"""
        found = {}
        for x in self.work.layers:
            old = next((s.rgba for s in self.before.layers if s.id == x.id), np.zeros_like(x.rgba))
            d = (old != x.rgba).any(-1)
            parts = [
                [c, r, 64, 64]
                for r in range(0, d.shape[0], 64)
                for c in range(0, d.shape[1], 64)
                if d[r : r + 64, c : c + 64].any()
            ]
            if parts:
                found[x.id] = parts
        return {"layers": found}

    def do_restart(self):
        self.work, self.marked = copy.deepcopy(self.before), None

    def go_on(self):
        """you want the edit to be different"""
        self.before = copy.deepcopy(self.work)


class Bare(FakeKrita):
    """a Krita without Nyalette's helper: it only shows its pixels, and takes one finished layer in the end"""

    new = None

    def do_state(self):
        rows = super().do_state()
        for x in rows["layers"]:
            x["type"] = KINDS[x["type"]]  # what Krita's own Python calls it
        del rows["active"]
        return rows

    def do_read(self, rect, id=""):
        return super().do_read(rect, id)

    def do_layer(self, name, rect, file, picture):
        assert self.asked["layer"] == 1
        x, y, w, h = rect
        file, picture = (self.folder / f for f in (file, picture))
        self.new = scene.Layer(name, np.fromfile(file, np.uint8).reshape(h, w, 4))
        self.at, self.picture = (x, y), np.asarray(Image.open(picture))
        file.unlink(), picture.unlink()

    def kept(self):
        """the drawing with the new layer on top of everything"""
        x, y = self.at
        h, w = self.new.rgba.shape[:2]
        rgba = np.zeros((self.work.h + 2 * h, self.work.w + 2 * w, 4), np.uint8)  # it may lie partly outside
        rgba[y + h : y + 2 * h, x + w : x + 2 * w] = self.new.rgba
        rgba = rgba[h : h + self.work.h, w : w + self.work.w]
        return replace(self.work, layers=[*self.work.layers, replace(self.new, rgba=rgba)])


class Wider(FakeKrita):
    """the same with layers that go on beyond the edge of the picture. The picture is the middle of the
    drawing that it is given, without `edge` pixels on every side"""

    def __init__(self, drawing: scene.Drawing, edge):
        super().__init__(drawing)
        self.edge = edge

    def moved(self, rect):
        return [rect[0] + self.edge, rect[1] + self.edge, *rect[2:]]

    def do_state(self, of="work"):
        found = super().do_state(of)
        for x in found["layers"]:
            if any(x["bounds"]):
                x["bounds"] = [x["bounds"][0] - self.edge, x["bounds"][1] - self.edge, *x["bounds"][2:]]
        return {**found, "w": found["w"] - 2 * self.edge, "h": found["h"] - 2 * self.edge}

    def do_read(self, rect, **how):
        return super().do_read(self.moved(rect), **how)

    def do_write(self, id, rect, file):
        super().do_write(id, self.moved(rect), file)

    def do_strokes(self, file, then=None, **how):
        points = np.fromfile(self.folder / file, np.float64).reshape(-1, 4)
        points[:, :2] += self.edge
        points.tofile(self.folder / file)
        return super().do_strokes(file=file, then=then and self.moved(then), **how)

    def do_changed(self):
        found = super().do_changed()["layers"]
        return {
            "layers": {
                k: [[x - self.edge, y - self.edge, 64, 64] for x, y, *_ in v] for k, v in found.items()
            }
        }

# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for Krita, so that the worker's tools can be tested in milliseconds. It carries out the same
orders on a scene of tests/scene.py, and counts what it is asked for."""

import copy
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np

import scene
from kriter_worker.talk import Refused


class FakeKrita:
    def __init__(self, drawing: scene.Drawing, active=None):
        self.start, self.work = drawing, copy.deepcopy(drawing)
        for d in (self.start, self.work):
            for x in d.layers:
                x.id = x.name  # simple ids: the name that the layer had at first
        self.active = active or drawing.layers[-1].name
        self.temporary = tempfile.TemporaryDirectory(prefix="fake-krita-")
        self.folder = Path(self.temporary.name)
        self.asked, self.marked, self.files = Counter(), None, 0

    def do(self, order, **details):
        self.asked[order] += 1
        return getattr(self, "do_" + order)(**details) or {}

    def tell(self, what, **details):
        self.asked["tell " + what] += 1

    def check(self):
        pass

    def layer(self, id, drawing=None):
        for x in (drawing or self.work).layers:
            if x.id == id:
                return x
        raise Refused("this layer doesn't exist, or its pixels can't be changed")

    def do_state(self):
        rows = []
        for x in self.work.layers:
            ys, xs = np.nonzero(x.rgba[..., 3])
            b = [0, 0, 0, 0] if not len(xs) else [xs.min(), ys.min(), np.ptp(xs) + 1, np.ptp(ys) + 1]
            rows.append(
                {
                    "id": x.id,
                    "name": x.name,
                    "type": "KisPaintLayer",
                    "depth": 1,
                    "visible": x.visible,
                    "locked": x.locked,
                    "opacity": round(x.opacity * 255),
                    "blend": "normal",
                    "bounds": [int(v) for v in b],
                    "plain": True,
                }
            )
        return {"w": self.work.w, "h": self.work.h, "active": self.active, "layers": rows}

    def do_read(self, rect, id="", step=1, of="work"):
        self.asked[f"read {id or 'picture'}"] += 1
        drawing = self.start if of == "start" else self.work
        rgba = self.layer(id, drawing).rgba if id else scene.flat(drawing)
        x, y, w, h = rect
        out = np.zeros((h, w, 4), np.uint8)
        x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, drawing.w), min(y + h, drawing.h)
        if x1 > x0 and y1 > y0:
            out[y0 - y : y1 - y, x0 - x : x1 - x] = rgba[y0:y1, x0:x1]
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

    def do_add(self, name, above=""):
        new = scene.Layer(name, np.zeros((self.work.h, self.work.w, 4), np.uint8))
        self.files += 1
        new.id = f"new-{self.files}"
        at = self.work.layers.index(self.layer(above)) + 1 if above else 0
        self.work.layers.insert(at, new)
        return {"id": new.id}

    def do_set(self, id, name=None, opacity=None, visible=None, locked=None):
        x = self.layer(id)
        x.name = x.name if name is None else name
        x.opacity = x.opacity if opacity is None else opacity / 255
        x.visible = x.visible if visible is None else visible
        x.locked = x.locked if locked is None else locked

    def do_put(self, id, above=""):
        x = self.layer(id)
        self.work.layers.remove(x)
        self.work.layers.insert(self.work.layers.index(self.layer(above)) + 1 if above else 0, x)

    def do_mark(self):
        self.marked = copy.deepcopy(self.work)

    def do_back(self):
        self.work, self.marked = self.marked, None

    def do_changed(self):
        """in squares of 64, like Krita"""
        found = {}
        for x in self.work.layers:
            old = next((s.rgba for s in self.start.layers if s.id == x.id), np.zeros_like(x.rgba))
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


def smaller(rgba, step):
    """as helper/copy.cpp does it: averages, in which see-through pixels count for less, alpha rounded up"""
    if step == 1:
        return rgba
    h, w = rgba.shape[:2]
    out = np.zeros((-(-h // step), -(-w // step), 4), np.uint8)
    for r in range(out.shape[0]):
        for c in range(out.shape[1]):
            block = rgba[r * step : (r + 1) * step, c * step : (c + 1) * step].reshape(-1, 4).astype(int)
            a = block[:, 3].sum()
            if a:
                out[r, c, :3] = ((block[:, :3] * block[:, 3:]).sum(0) + a // 2) // a
            out[r, c, 3] = -(-a // len(block))
    return out

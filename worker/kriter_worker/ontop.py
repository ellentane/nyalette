# SPDX-License-Identifier: GPL-3.0-or-later
"""What is left when Krita has no helper: one new layer on top of all others.

Krita then only shows its pixels, in full size, and takes the finished layer in the end. The layer itself is
made here, in the worker's memory. So the tools that need nothing but a new layer work as always.
"""

import numpy as np

from .drawing import KINDS, NAMES, Rect, fetch, smaller
from .pixels import lay, light
from .talk import Refused
from .tools import SPEC, TEXT, Tools

CLASSES = {name: kind for kind, name in KINDS.items()}
NEW = "new"  # the id of the new layer
RULES = """

Right now you can do no more than add one new layer on top of everything, with these tools. The reason, as \
they can read it: {why}
If they ask for anything else, leave steps empty, and say in a sentence what you can't do now and why."""


def offered():
    """copy as it is, and paint without a choice between layers"""
    about, args = SPEC["paint"]
    fields = {k: v for k, v in args["properties"].items() if k != "under"}
    fields["layer"] = {**TEXT, "description": "what to call the new layer"}
    return {"copy": SPEC["copy"], "paint": (about, {**args, "properties": fields})}


class Sheet:
    """answers the tools in place of Krita, and is the new layer"""

    ORDERS = "state", "read", "changed", "add", "write", "mark", "back", "restart"

    def __init__(self, krita):
        self.krita, self.folder, self.tell, self.check = krita, krita.folder, krita.tell, krita.check
        self.below = krita.do("state")  # of a copy that nobody changes
        for row in self.below["layers"]:
            row["type"] = CLASSES.get(row["type"], row["type"])
        self.pictures = {}  # of what is below: {(part, step): pixels}
        self.restart()

    def do(self, order, **details):
        if order not in self.ORDERS:
            raise Refused("only the new layer can be changed at the moment")
        return getattr(self, order)(**details) or {}

    # ---- looking
    def state(self, of="work"):
        rows = list(self.below["layers"])
        if self.names and of == "work":
            rows.append(
                {
                    **{"id": NEW, "name": self.name, "type": "KisPaintLayer", "depth": 1},
                    **{"visible": True, "locked": False, "opacity": 255, "blend": "normal"},
                    **{"bounds": self.rect.wire, "plain": True, "fresh": True},
                }
            )
        return {**self.below, "active": "", "layers": rows}

    def read(self, rect, id="", step=1, of="work"):
        left, top, w, h = rect
        rect = Rect(left, top, left + w, top + h)
        pixels = smaller(self.part(rect), step) if id == NEW else self.still(id, rect, step)
        if not id and of == "work":
            self.cover(pixels, rect, step)
        file = self.folder / f"sheet-{next(NAMES)}"
        pixels.tofile(file)
        return {"file": str(file)}

    def still(self, id, rect, step):
        """what is below, piece by piece from Krita, which can't make it smaller"""
        if not id and (rect, step) in self.pictures:
            return self.pictures[rect, step].copy()
        pieces = [
            smaller(fetch(self.krita, p, id=id).reshape(p.h, p.w, 4), step)
            for p in rect.parts(512 // step * step)
        ]
        pixels = np.vstack(pieces)
        if not id:
            self.pictures[rect, step] = pixels.copy()
        return pixels

    def part(self, rect):
        """of the new layer, in full size"""
        out, both = np.zeros((rect.h, rect.w, 4), np.uint8), rect.both(self.rect)
        if not both.empty:
            here, there = both.moved(-rect.x0, -rect.y0), both.moved(-self.rect.x0, -self.rect.y0)
            out[here.cut] = self.pixels[there.cut]
        return out

    def cover(self, picture, rect, step):
        """lays the new layer over a part of the picture"""
        both = rect.both(self.rect).moved(-rect.x0, -rect.y0)
        if not both.empty:
            small = Rect(both.x0 // step, both.y0 // step, -(-both.x1 // step), -(-both.y1 // step))
            full = Rect(*(v * step for v in small)).moved(rect.x0, rect.y0).both(rect)
            picture[small.cut] = lay(light(smaller(self.part(full), step)), picture[small.cut])

    # ---- changing
    @property
    def name(self):
        return ", ".join(self.names)

    def add(self, name, above="", into=""):
        """there is only one new layer, which gets all the names"""
        if name not in self.names:
            self.names.append(name)
        return {"id": NEW}

    def write(self, id, rect, file):
        file, (left, top, w, h) = self.folder / file, rect
        new = np.fromfile(file, np.uint8).reshape(h, w, 4)
        file.unlink()
        rect = Rect(left, top, left + w, top + h)
        around = self.rect.around(rect)
        if around != self.rect:
            self.rect, self.pixels = around, self.part(around)
        self.pixels[rect.moved(-around.x0, -around.y0).cut] = new

    def changed(self):
        return {"layers": {} if self.rect.empty else {NEW: [self.rect.wire]}}

    def mark(self):
        self.marked = list(self.names), self.rect, self.pixels.copy()

    def back(self):
        self.names, self.rect, self.pixels = self.marked

    def restart(self):
        self.names, self.rect, self.pixels = [], Rect(0, 0, 0, 0), np.zeros((0, 0, 4), np.uint8)


class OnTop(Tools):
    spec = offered()

    def layer_for(self, name, under=None):
        return self.d.add(name)

    def hand_over(self, picture):
        """gives Krita the finished layer. picture: what the drawing looks like with it, as a PNG"""
        sheet = self.d.krita
        painted = Rect.of(sheet.pixels[..., 3])
        if not painted.empty:
            files = {"file": self.d.file(sheet.pixels[painted.cut])}
            files["picture"] = self.d.file(np.frombuffer(picture, np.uint8))
            rect = painted.moved(sheet.rect.x0, sheet.rect.y0)
            sheet.krita.do("layer", name=sheet.name, rect=rect.wire, **files)

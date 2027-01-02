# SPDX-License-Identifier: GPL-3.0-or-later
"""For jobs in which somebody gives the worker's orders by hand. Needs numpy for Krita's own Python."""

import ctypes
from pathlib import Path

import numpy as np

from cases import Case
from inside import OUT, close, differences, state
from nyalette.copies import Copies
from nyalette.host import Host, Refused


def pixels(said, rect, step=1):
    """what came with an answer"""
    file = Path(said["file"])
    _, _, w, h = rect
    found = np.fromfile(file, np.uint8).reshape(-(-h // step), -(-w // step), 4)
    file.unlink()
    return found


class Orders(Case):
    copies = None

    def begin(self):
        self.before = state(self.doc)
        self.copies = yield from Copies.make(self.helper, self.doc)
        self.folder = OUT / "pixels"
        self.folder.mkdir(exist_ok=True)
        self.host = Host(self.helper, self.copies, self.folder)
        yield from self.look()

    def look(self):
        s = yield from self.host.carry("state")
        self.layers = {x["name"]: x for x in s["layers"]}
        self.names = [x["name"] for x in s["layers"]]
        return s

    def id(self, name):
        return self.layers[name]["id"]

    def read(self, id, rect, step=1, of="work"):
        return pixels((yield from self.host.carry("read", id=id, rect=rect, step=step, of=of)), rect, step)

    def write(self, id, rect, pixels):
        pixels.tofile(self.folder / "w")
        yield from self.host.carry("write", id=id, rect=rect, file="w")

    def refused(self, order, **details):
        try:
            yield from self.host.carry(order, **details)
        except Refused as e:
            return str(e)
        self.problems.append(f"{order} {details} should have been refused")

    def over(self):
        """nothing is kept, but the drawing stays open for another edit"""
        left = [f.name for f in self.folder.iterdir()]
        self.check(not left, f"files left behind: {left}")
        d = differences(self.before, state(self.doc))
        self.check(not d, f"your drawing changed: {d[:5]}")
        yield from self.copies.close()
        self.copies = None

    def end(self):
        if self.copies:
            yield from self.over()
        yield from close(self.doc)

    def draw(self, id, brush, *lines, size=14.0, opacity=1.0, colour=0x1F2430, then=None):
        """lines: arrays of x, y, pressure and milliseconds. then: a part of the layer that comes back"""
        np.concatenate(lines).astype(ctypes.c_double).tofile(self.folder / "points")
        how = {"brush": brush, "size": size, "opacity": opacity, "colour": colour}
        if then:
            how["then"] = then
        said = yield from self.host.carry(
            "strokes", id=id, counts=[len(x) for x in lines], file="points", **how
        )
        if then:
            return pixels(said, then)

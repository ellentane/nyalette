# SPDX-License-Identifier: GPL-3.0-or-later
"""Carries out the worker's orders on the hidden copy. The worker has no other way to a drawing.

Every order is a generator for a Flow. What it returns goes back to the worker. Pixels travel in files, 8 bit,
red green blue alpha, in a folder in the computer's memory that only you can read.
"""

import ctypes
import itertools
from pathlib import Path

from .copies import Changed, idle
from .flow import Flow, Until

NUMBERS = itertools.count()  # of the files with pixels
BRUSHES = {
    "ink": "d) Ink-3 Gpen",
    "pencil": "c) Pencil-2",
    "soft": "b) Basic-2 Opacity",
    "marker": "b) Basic-1",
    "bristles": "f) Bristles-3 Large Smooth",
    "flat": "f) Bristles-5 Flat",
    "round": "b) Basic-5 Size Opacity",
    "air": "b) Airbrush Soft",
    "blender": "k) Blender Blur",
    "thick": "m) RGBA 02 Thickpaint",
    "rake": "m) RGBA 03 Rake",
    "wash": "j) Waterpaint Soft Edges",
    "fringe": "j) Waterpaint Hard Edges",
    "sumi": "d) Ink-8 Sumi-e",
    "rough": "d) Ink-7 Brush Rough",
    # many hairs in one stroke
    "hair": "y) Texture Hair",
    "strands": "f) Bristles-1 Details",
    "wetrough": "i) Wet Bristles Rough",
    "wet": "i) Wet Bristles",
    "drybrush": "g) Dry Brushing",
    "fibre": "y) Texture Wood Fiber",
    # broad, and honest at both ends
    "glaze": "f) Bristles-4 Glaze",
    "flatrough": "f) Bristles-2 Flat Rough",
    "creases": "g) Dry Textured Creases",
    "knife": "i) Wet Knife",
    "wetpaint": "i) Wet Paint",  # melts into what is below
    # crumbs
    "crumble": "f) Charcoal Rock Soft",
    "eroded": "g) Dry Bristles Eroded",
    "chalk": "h) Chalk Grainy",
    "fuzz": "y) Texture Big",
    "splat": "y) Texture Large Splat",
    # things
    "leaves": "z) Stamp Leaves",
    "sprigs": "z) Stamp Stylised Tree",
    "stars": "y) Texture Starfield",
    "smudge": "k) Blender Textured Soft",  # has no paint of its own, and leaves marks of its bristles
}
POINT = 4 * ctypes.sizeof(ctypes.c_double)  # x, y, pressure, milliseconds
AT_ONCE = 4000  # points that are handed over in one go, so that Krita never stands still for long


class Refused(Exception):
    """an order that can't be carried out; the text says why"""


class Host:
    ORDERS = (
        *("state", "read", "changed", "brushes"),
        *("write", "strokes", "guides", "add", "set", "put"),
        *("mark", "back", "restart"),
    )

    CHANGES = ("write", "strokes", "add", "set", "put", "back", "restart")

    def __init__(self, helper, copies, folder, look=lambda: None):
        """look() is called when the hidden copy has changed and is at rest again"""
        self.helper, self.copies, self.folder, self.look = helper, copies, Path(folder), look
        self.files, self.flows, self.changes = [], [], False

    def answer(self, link, message, failed):
        """one order that the worker has sent, from its arrival until the worker knows how it went"""

        def steps():
            try:
                said = {"ok": True, **(yield from self.carry(message["order"], **message["details"]))}
            except (Refused, Changed, TypeError) as e:  # TypeError: details that the order doesn't have
                said = {"ok": False, "why": str(e)}
            if link.open:
                link.send("did", n=message["n"], **said)

        self.flows = [f for f in self.flows if f.running]
        self.flows.append(Flow(steps(), failed))

    def close(self):
        """nobody waits for an answer any more. Leaves no pixels behind"""
        for f in self.flows:
            f.stop()
        yield Until(lambda: not any(f.running for f in self.flows), 60)
        for f in self.files:
            f.unlink(missing_ok=True)

    def carry(self, order, **details):
        if order not in self.ORDERS:
            raise Refused(f"there is no order {order!r}")
        yield from self.rest(order)
        said = getattr(self, order)(**details)
        if hasattr(said, "send"):  # it takes a while
            said = yield from said
        return said or {}

    def rest(self, order):
        """nothing may be going on in the hidden copy when an order is carried out"""
        yield idle(self.helper, self.copies.work)
        if self.changes:
            self.look()
        self.changes = order in self.CHANGES

    def state(self, of="work"):
        doc = self._copy(of)
        layers = (yield from self._job("ny_layers", self.copies.start, doc))["layers"]
        return {"w": doc.width(), "h": doc.height(), "active": self.copies.active, "layers": layers}

    def read(self, rect, id="", step=1, of="work"):
        """a part of a layer, or of the finished picture. step 3 makes one pixel of every 3 x 3"""
        file = self.folder / f"read-{next(NUMBERS)}"
        self.files.append(file)
        yield from self._job("ny_read", self._copy(of), id, *map(int, rect), int(step), file)
        return {"file": str(file)}

    def write(self, id, rect, file):
        file = self.folder / Path(file).name
        try:
            yield from self._job("ny_write", self.copies.work, id, *map(int, rect), file)
        finally:
            file.unlink(missing_ok=True)

    def brushes(self):
        """those of BRUSHES that this Krita has; you may have deleted some"""
        return {"there": [name for name, full in BRUSHES.items() if self.helper.call("ny_brush", full)]}

    def strokes(self, id, brush, size, opacity, colour, counts, file, then=None):
        """lines with pressure, drawn by one of Krita's brushes. The file has x, y, pressure and milliseconds
        of every point; counts says how many points each line has. size, colour: for all or for each one. A
        line whose colour is -1 takes paint away. then: a part of the layer, to be read when they are there"""
        file = self.folder / Path(file).name
        points = file.read_bytes()
        file.unlink()
        if len(points) != POINT * sum(counts):
            raise Refused("points are missing")
        if not self.helper.call("ny_brush", BRUSHES[brush]):
            raise Refused(f"Krita's brush {BRUSHES[brush]!r} isn't there")
        colours = [colour] * len(counts) if isinstance(colour, int) else colour
        sizes = size if isinstance(size, list) else [size] * len(counts)
        done = drawn = 0
        after = (0, 0, 0, 0, "")
        while counts:
            few = [counts.pop(0)]
            while counts and sum(few) + counts[0] <= AT_ONCE:
                few.append(counts.pop(0))
            part = (ctypes.c_double * (4 * sum(few))).from_buffer_copy(points, done)
            paint = (ctypes.c_int * len(few))(*colours[drawn : drawn + len(few)])
            wide = (ctypes.c_double * len(few))(*sizes[drawn : drawn + len(few)])
            if then and not counts:
                after = *map(int, then), self.folder / f"read-{next(NUMBERS)}"
                self.files.append(after[-1])
            how = opacity, paint, wide, part, (ctypes.c_int * len(few))(*few), len(few), *after
            yield from self._job("ny_strokes", self.copies.work, id, BRUSHES[brush], *how)
            done += len(part) * ctypes.sizeof(ctypes.c_double)
            drawn += len(few)
        return {"file": str(after[-1])} if then else None

    def guides(self, points):
        """vanishing points, as x and y in pixels, instead of those that this edit has added before"""
        numbers = [float(v) for x, y in points for v in (x, y)]
        part = (ctypes.c_double * len(numbers))(*numbers)
        if not self.helper.call("ny_guides", self.copies.start, self.copies.work, part, len(points)):
            raise Refused("this Krita has no vanishing points")

    def add(self, name, above="", into=""):
        """a new layer right above another one; without one, at the bottom of a group or of everything"""
        new = ctypes.create_string_buffer(64)
        yield from self._job("ny_add", self.copies.work, name, above, into, new)
        return {"id": new.value.decode()}

    def set(self, id, name=None, opacity=None, visible=None, locked=None):
        numbers = [-1 if x is None else int(x) for x in (opacity, visible, locked)]
        yield from self._job("ny_set", self.copies.work, id, name, *numbers)

    def put(self, id, above="", into=""):
        yield from self._job("ny_put", self.copies.work, id, above, into)

    def mark(self):
        return self.copies.mark()

    def back(self):
        return self.copies.back()

    def restart(self):
        return self.copies.restart()

    def changed(self):
        return (yield from self._job("ny_changed", self.copies.before, self.copies.work))

    def _copy(self, of):
        return self.copies.before if of == "before" else self.copies.work

    def _job(self, name, *args):
        try:
            job = self.helper.start(name, *args)
        except RuntimeError:
            raise Refused("this layer doesn't exist, or its pixels can't be changed") from None
        if not (yield job):
            raise Refused(f"it didn't work ({name})")
        return job.report()

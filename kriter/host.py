# SPDX-License-Identifier: GPL-3.0-or-later
"""Carries out the worker's orders on the hidden copy. The worker has no other way to a drawing.

Every order is a generator for a Flow. What it returns goes back to the worker. Pixels travel in files, 8 bit,
red green blue alpha, in a folder in the computer's memory that only you can read.
"""

import ctypes
from pathlib import Path

from .copies import Changed, idle
from .flow import Flow


class Refused(Exception):
    """an order that can't be carried out; the text says why"""


class Host:
    ORDERS = ("state", "read", "write", "add", "set", "put", "mark", "back", "changed")

    def __init__(self, helper, copies, folder):
        self.helper, self.copies, self.folder = helper, copies, Path(folder)
        self.files = 0

    def answer(self, link, message, failed):
        """one order that the worker has sent, from its arrival until the worker knows how it went"""

        def steps():
            try:
                said = {"ok": True, **(yield from self.carry(message["order"], **message["details"]))}
            except (Refused, Changed, TypeError) as e:  # TypeError: details that the order doesn't have
                said = {"ok": False, "why": str(e)}
            if link.open:
                link.send("did", n=message["n"], **said)

        return Flow(steps(), failed)

    def carry(self, order, **details):
        if order not in self.ORDERS:
            raise Refused(f"there is no order {order!r}")
        yield idle(self.helper, self.copies.work)
        return (yield from getattr(self, order)(**details)) or {}

    def state(self):
        work = self.copies.work
        layers = (yield from self._job("kr_layers", work))["layers"]
        return {"w": work.width(), "h": work.height(), "active": self.copies.active, "layers": layers}

    def read(self, rect, id="", step=1, of="work"):
        """a part of a layer, or of the finished picture. step 3 makes one pixel of every 3 x 3"""
        self.files += 1
        file = self.folder / f"read-{self.files}"
        yield from self._job("kr_read", self._copy(of), id, *map(int, rect), int(step), file)
        return {"file": str(file)}

    def write(self, id, rect, file):
        file = self.folder / Path(file).name
        try:
            yield from self._job("kr_write", self.copies.work, id, *map(int, rect), file)
        finally:
            file.unlink(missing_ok=True)

    def add(self, name, above=""):
        """a new layer right above another one; without one, at the very bottom"""
        new = ctypes.create_string_buffer(64)
        yield from self._job("kr_add", self.copies.work, name, above, new)
        return {"id": new.value.decode()}

    def set(self, id, name=None, opacity=None, visible=None, locked=None):
        numbers = [-1 if x is None else int(x) for x in (opacity, visible, locked)]
        yield from self._job("kr_set", self.copies.work, id, name, *numbers)

    def put(self, id, above=""):
        yield from self._job("kr_put", self.copies.work, id, above)

    def mark(self):
        return self.copies.mark()

    def back(self):
        return self.copies.back()

    def changed(self):
        return (yield from self._job("kr_changed", self.copies.start, self.copies.work))

    def _copy(self, of):
        return self.copies.start if of == "start" else self.copies.work

    def _job(self, name, *args):
        try:
            job = self.helper.start(name, *args)
        except RuntimeError:
            raise Refused("this layer doesn't exist, or its pixels can't be changed") from None
        if not (yield job):
            raise Refused(f"it didn't work ({name})")
        return job.report()

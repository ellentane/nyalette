# SPDX-License-Identifier: GPL-3.0-or-later
"""What Kriter can still do without its helper: add a new layer on top of all others.

The helper is missing if it doesn't fit this Krita, or if Krita ended while it was at work. So here as little
as possible happens in Krita, and only with Krita's own Python functions. It copies the drawing once, to read
it. The worker makes the new layer by itself, and it is added when you press Keep. Until then you see the
result as a small picture in the panel.
"""

from pathlib import Path
from typing import NamedTuple

from PyQt6 import sip
from PyQt6.QtCore import QUuid
from PyQt6.QtGui import QImage

from .copies import RESIZED, Changed, hidden, locked
from .host import NUMBERS, Host, Refused
from .request import KEPT, NOTHING, PLAIN, TAKEN, Request

ROWS = 256  # so many are read in one go, so that Krita never stands still for long
KRITAS_OWN = "decorations-wrapper-layer", "referenceimageslayer"  # name or type of what is no layer of yours


def at_rest(doc, what, busy=None):
    """calls what() at a moment in which nothing changes the drawing. busy: see locked()"""
    yield from locked(doc.tryBarrierLock, lambda: doc.width() > 0, busy)
    try:
        return what()
    finally:
        doc.unlock()


def inside(node):
    """the layers in a group. Nobody owns those that Krita returns, and they would stay in memory for ever"""
    found = node.childNodes()
    for n in found:
        sip.transferback(n)
    return [n for n in found if n.name() not in KRITAS_OWN and n.type() not in KRITAS_OWN]


def swapped(pixels, w):
    """Krita has blue first and the worker has red first; this makes either of the other"""
    im = QImage(pixels, w, len(pixels) // (4 * w), 4 * w, QImage.Format.Format_RGBA8888).rgbSwapped()
    bits = im.constBits()
    bits.setsize(im.sizeInBytes())
    return bytes(bits)


class New(NamedTuple):
    """the finished layer"""

    name: str
    rect: list
    pixels: bytes
    picture: QImage  # what the drawing looks like with it, small


class Still:
    """a copy of the drawing, which nobody changes"""

    def __init__(self, doc):
        self.doc = doc

    def close(self):
        yield from at_rest(self.doc, lambda: None)  # closing it any earlier would make Krita wait
        self.doc.close()


class Reader(Host):
    """answers the worker from such a copy, and takes the new layer from it"""

    ORDERS = "state", "read", "layer"

    def __init__(self, copy, folder):
        super().__init__(None, None, folder)
        self.copy, self.new = copy, None

    def rest(self, order):
        yield 0

    def state(self):
        rows = []

        def walk(parent, depth, seen):
            for n in inside(parent):
                if depth == 1 and n.type() == "selectionmask":  # the selection of the whole drawing
                    continue
                visible, kind = seen and n.visible(), n.type()
                rows.append(
                    {
                        "id": n.uniqueId().toString(),
                        "name": n.name(),
                        "type": kind,
                        "depth": depth,
                        "visible": visible,
                        "locked": n.locked(),
                        "opacity": n.opacity(),
                        "blend": n.blendingMode(),
                        "bounds": list(n.bounds().getRect()),
                        "plain": kind == "paintlayer" and (n.colorModel(), n.colorDepth()) == PLAIN,
                        "fresh": False,
                        "clipped": n.inheritAlpha(),
                    }
                )
                walk(n, depth + 1, visible)

        walk(self.copy.rootNode(), 1, True)
        return {"w": self.copy.width(), "h": self.copy.height(), "layers": rows}

    def read(self, rect, id=""):
        """a part of a layer, or of the finished picture"""
        x, y, w, h = map(int, rect)
        source = self.copy.nodeByUniqueID(QUuid(id)) if id else self.copy
        if not source:
            raise Refused("this layer doesn't exist")
        file = self.folder / f"read-{next(NUMBERS)}"
        self.files.append(file)
        with open(file, "wb") as f:
            for top in range(y, y + h, ROWS):
                f.write(swapped(bytes(source.pixelData(x, top, w, min(ROWS, y + h - top))), w))
                yield 0
        return {"file": str(file)}

    def layer(self, name, rect, file, picture):
        file, picture = (self.folder / Path(x).name for x in (file, picture))
        self.new = New(name, rect, swapped(file.read_bytes(), rect[2]), QImage(str(picture)))
        for f in (file, picture):
            f.unlink()


class OnTop(Request):
    over_canvas = False
    can_undo = False  # nobody can tell which step Ctrl+Z would take back

    def __init__(self, kriter, doc):
        super().__init__(kriter, doc)
        self.why = kriter.helper.why
        self.layer = None  # the id of the one that you have kept
        self.size = None  # of the drawing when you asked, and its colours

    @property
    def open(self):
        return self.doc.width() > 0

    def ask(self, words):
        if self.state == "showing" and not self._problem():
            self._over("", "they want it to be different. It isn't in the drawing, so make all of it again")
        return super().ask(words)

    def new_host(self, folder):
        return Reader(self.copies.doc, folder)

    def look(self):
        if self.layer and self.state == "idle":
            there = self.doc.nodeByUniqueID(self.layer)
            self._now_reads(self.kept_in, KEPT if there else TAKEN)

    def _copy(self, change):
        self.size = self._size()
        self.copies = Still((yield from at_rest(self.doc, lambda: hidden(self.doc), self._busy)))

    def _size(self):
        d = self.doc
        return d.width(), d.height(), d.colorModel(), d.colorDepth(), d.colorProfile()

    def _ask(self, words, change):
        # the helper can be on again before this is over
        return super()._ask(words, False, on_top=self.helper.why or self.why)

    def _offer(self):
        yield 0
        if not self.host.new:
            self._over(NOTHING, "nothing changed")
            return
        self.turn.note, self.turn.picture = " ".join(self.turn.hints), self.host.new.picture
        self.state = "showing"
        self.changed.emit()

    def _keep(self):
        yield from at_rest(self.doc, lambda: None, self._busy)  # not in the middle of a stroke
        if self._size() != self.size:
            raise Changed(RESIZED)
        new, root, active = self.host.new, self.doc.rootNode(), self.doc.activeNode()
        layer = self.doc.createNode(new.name, "paintlayer")
        layer.setPixelData(new.pixels, *new.rect)
        root.addChildNode(layer, next(iter(reversed(inside(root))), None))
        if active:
            self.doc.setActiveNode(active)  # you go on drawing where you were
        self.layer, self.kept_in = layer.uniqueId(), self.turn
        self._over(KEPT, "they kept it")

    def _over(self, note="", became="it did not work"):
        self.turn.picture = None
        super()._over(note, became)

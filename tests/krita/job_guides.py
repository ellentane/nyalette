# SPDX-License-Identifier: GPL-3.0-or-later
"""Vanishing points: they come and go with the edit, and the pen really snaps to them."""

import ctypes
import math
import re
import zipfile

import numpy as np
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QEnterEvent, QInputDevice, QPointingDevice, QPointingDeviceUniqueId, QTabletEvent
from PyQt6.QtWidgets import QApplication

from cases import case, run_cases
from inside import OUT, app, canvas, guides, kids, press, state, until
from kriter.request import KEPT, TAKEN
from person import Person

CAN = QInputDevice.Capability
PEN = QPointingDevice(
    "test pen",
    77,
    QInputDevice.DeviceType.Stylus,
    QPointingDevice.PointerType.Pen,
    CAN.Position | CAN.Pressure | CAN.Hover,
    1,
    3,
    "",
    QPointingDeviceUniqueId.fromNumericId(77),
)
MINE, THEIRS = [800.0, 5000.0], [[-640.0, 300.0], [2400.0, 300.0]]
TWO = ["perspective", {"points": [[-0.4, 0.25], [1.5, 0.25]]}]


class Guided(Person):
    def add_guide(self, x, y):
        """one of your own"""
        self.helper.call("kr_guides", self.doc, self.doc, (ctypes.c_double * 2)(x, y), 1)

    def pen(self, points):
        """draws on the canvas. points: in pixels of the drawing"""
        c, kind = canvas(), QEvent.Type
        shapes = self.view.flakeToCanvasTransform()
        pixels = self.view.flakeToImageTransform().inverted()[0]
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton

        def send(what, point, pressure, button, buttons):
            at = shapes.map(pixels.map(QPointF(*point)))
            far = QPointF(c.mapToGlobal(at.toPoint()))
            keys = Qt.KeyboardModifier.NoModifier
            e = QTabletEvent(what, PEN, at, far, pressure, 0, 0, 0, 0, 0, keys, button, buttons)
            QApplication.sendEvent(c, e)

        at = shapes.map(pixels.map(QPointF(*points[0])))  # Krita ignores a pen that hasn't come in
        QApplication.sendEvent(c, QEnterEvent(at, at, QPointF(c.mapToGlobal(at.toPoint()))))
        send(kind.TabletMove, points[0], 0, none, none)
        yield 30
        send(kind.TabletPress, points[0], 0.7, left, left)
        for p in points[1:]:
            yield 5
            send(kind.TabletMove, p, 0.7, none, left)
        yield 5
        send(kind.TabletRelease, points[-1], 0, left, none)
        yield 200
        yield self.idle()

    def wobbly_line(self, name):
        """with your brush, on a new layer. Returns how far it is from straight, and by how many degrees it
        misses each of the points"""
        layer = self.doc.createNode(name, "paintlayer")
        self.doc.rootNode().addChildNode(layer, None)
        self.doc.setActiveNode(layer)
        yield 200
        self.view.setBrushSize(6)
        yield from self.pen([(400 + 10 * i, 800 - 2.4 * i + 9 * math.sin(i / 3)) for i in range(80)])
        a = np.frombuffer(bytes(layer.pixelData(0, 0, 1600, 1200)), np.uint8).reshape(1200, 1600, 4)
        ys, xs = np.nonzero(a[..., 3] > 60)
        self.check(len(xs) > 1000, f"{name}: the pen has drawn only {len(xs)} pixels")
        spots = np.stack([xs + 0.5, ys + 0.5], 1)
        middle = spots.mean(0)
        across = np.linalg.svd(spots - middle, full_matrices=False)[2][1]
        miss = []
        for p in THEIRS:
            way = np.array(p) - middle
            miss.append(math.degrees(math.asin(abs(way @ across) / np.hypot(*way))))
        return float(np.abs((spots - middle) @ across).max()), miss

    def only_one_layer_of_kritas_own(self):
        """it stands for the guides and belongs to one drawing. A copy of it would crash Krita some time"""
        names = [n.name() for n in kids(self.doc.rootNode())]
        self.check(names.count("decorations-wrapper-layer") == 1, f"{names}")

    def in_a_file(self):
        """the guides as Krita saves them"""
        file = OUT / f"{self.name}.kra"
        self.check(self.doc.saveAs(str(file)), "it can't be saved")
        found = []
        with zipfile.ZipFile(file) as z:
            for n in sorted(z.namelist()):
                if n.endswith(".assistant"):
                    x, y = re.search(r'<handle id="\d+" x="([^"]+)" y="([^"]+)"', z.read(n).decode()).groups()
                    zoom = self.doc.xRes() / 72, self.doc.yRes() / 72
                    found.append([round(float(x) * zoom[0], 1), round(float(y) * zoom[1], 1)])
        file.unlink()
        return sorted(found)


@case
def in_one_step(t):
    """guides, their layer and all that Krita knows about them, next to a guide of your own"""
    t.add_guide(*MINE)
    yield from t.ready()
    t.check(t.before["guides"] == [MINE], f"{t.before['guides']}")
    yield from t.have(TWO)
    after = state(t.doc)
    t.check(after["guides"] == [MINE, *THEIRS], f"after Keep: {after['guides']}")
    t.check(t.in_a_file() == sorted([MINE, *THEIRS]), f"in the file: {t.in_a_file()}")
    t.only_one_layer_of_kritas_own()
    layer = t.layer("Perspective guide")
    t.check(layer.locked() and layer.bounds().width() > 1500, "the lines aren't there")
    yield from t.undo()
    yield 50
    t.same(t.before, state(t.doc), "after undo")
    press("edit_redo")
    yield t.idle()
    yield 50
    t.same(after, state(t.doc), "after redo")
    yield from t.undo()
    yield 50
    t.same(t.before, state(t.doc), "after the second undo")
    t.check(t.in_a_file() == [MINE], f"in the file after undo: {t.in_a_file()}")


@case
def another_place(t):
    """if you want them elsewhere, they move instead of becoming more"""
    yield from t.ready()
    yield from t.have(TWO, keep=False)
    t.check(guides(t.doc) == [], "they were there before Keep")
    yield from t.have(["perspective", {"points": [[0.5, 0.25]]}], keep=False)
    t.add_guide(*MINE)  # you go on working meanwhile
    yield from t.have(["layer", {"layer": "Bee", "opacity": 0.5}])
    t.check(guides(t.doc) == [MINE, [800.0, 300.0]], f"{guides(t.doc)}")
    t.check(t.layers().count("Perspective guide") == 1, f"{t.layers()}")
    t.only_one_layer_of_kritas_own()
    yield from t.undo()
    yield 50
    t.check(guides(t.doc) == [MINE], f"after undo: {guides(t.doc)}")


@case
def the_pen_snaps(t):
    app.action("KritaShape/KisToolBrush").trigger()
    yield 200
    off, miss = yield from t.wobbly_line("free")
    t.notes["free"] = [round(off, 1), [round(m, 2) for m in miss]]
    t.check(off > 8, f"without guides the line should wobble, but it is straight to {off:.1f} pixels")
    yield from t.have(TWO)
    says = "Your brush now snaps to the vanishing points; Ctrl+Shift+L switches that off."
    t.check(t.reads()[-1] == f"{KEPT} {says}", f"{t.reads()}")
    off, miss = yield from t.wobbly_line("snapping")
    t.notes["snapping"] = [round(off, 1), [round(m, 2) for m in miss]]
    t.check(off < 5, f"the line is {off:.1f} pixels away from straight")
    t.check(min(miss) < 0.3, f"it misses the points by {miss} degrees")
    yield from t.undo(2)  # the line and its layer
    yield from t.undo()
    yield until(lambda: t.reads()[-1] == TAKEN, 2)
    t.check(t.reads()[-1] == TAKEN, f"{t.reads()[-1]}")
    t.check(t.helper.call("kr_snap", t.doc, 0) == 0, "the brush still snaps")


@case
def moved_by_you(t):
    """Krita puts clones into the place of all guides when you take back that you have moved one"""
    yield from t.ready()
    yield from t.have(["perspective", {"points": [[0.5, 0.25], [1.5, 0.25]]}])
    before = guides(t.doc)
    app.action("KisAssistantTool").trigger()
    yield 200
    yield from t.pen([(800 + 5 * i, 300 + 5 * i) for i in range(20)])
    moved = guides(t.doc)
    t.check(before[1] in moved and before[0] not in moved, f"you haven't moved it: {moved}")
    yield from t.undo()
    t.check(guides(t.doc) == before, f"after your undo: {guides(t.doc)}")
    yield from t.undo()
    yield 50
    app.action("KritaShape/KisToolBrush").trigger()
    yield 200
    t.same(t.before, state(t.doc), "after the undo of Kriter's edit")


def run():
    return run_cases(Guided)

# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker's orders do what they say, on the hidden copy and nowhere else.

Needs numpy for Krita's own Python.
"""

from pathlib import Path

import numpy as np
from PyQt6.QtCore import QRect

from cases import Case, case, run_cases
from inside import OUT, close, differences, kids, state, uid
from kriter.copies import Copies
from kriter.host import Host, Refused
from smaller import smaller


class Orders(Case):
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
        file = Path((yield from self.host.carry("read", id=id, rect=rect, step=step, of=of))["file"])
        _, _, w, h = rect
        pixels = np.fromfile(file, np.uint8).reshape(-(-h // step), -(-w // step), 4)
        file.unlink()
        return pixels

    def write(self, id, rect, pixels):
        pixels.tofile(self.folder / "w")
        yield from self.host.carry("write", id=id, rect=rect, file="w")

    def refused(self, order, **details):
        try:
            yield from self.host.carry(order, **details)
        except Refused as e:
            return str(e)
        self.problems.append(f"{order} {details} should have been refused")

    def end(self):
        left = [f.name for f in self.folder.iterdir()]
        self.check(not left, f"files left behind: {left}")
        d = differences(self.before, state(self.doc))
        self.check(not d, f"your drawing changed: {d[:5]}")
        yield from self.copies.close()
        yield from close(self.doc)


def of_krita(node, x, y, w, h):
    """what Krita's own interface says, with red and blue in our order"""
    p = np.frombuffer(bytes(node.pixelData(x, y, w, h)), np.uint8).reshape(h, w, 4)
    return p[..., [2, 1, 0, 3]]


@case
def reading(t):
    yield from t.begin()
    w, h = t.doc.width(), t.doc.height()
    for n in kids(t.doc.rootNode()):
        for rect in ([0, 0, w, h], [101, 303, 207, 155], [-20, -30, 100, 100], [w - 50, h - 50, 99, 77]):
            mine = yield from t.read(uid(n), rect)
            t.check((mine == of_krita(n, *rect)).all(), f"{n.name()} {rect} differs")
        for k in (2, 3):
            mine = yield from t.read(uid(n), [0, 0, w, h], k)
            t.check((mine == smaller(of_krita(n, 0, 0, w, h), k)).all(), f"{n.name()} at 1/{k} differs")
    picture = yield from t.read("", [0, 0, w, h])
    t.check((picture == of_krita(t.doc, 0, 0, w, h)).all(), "the picture differs")


@case
def about_the_layers(t):
    group = t.doc.createGroupLayer("Group")
    t.doc.rootNode().addChildNode(group, t.doc.nodeByName("Colour"))
    inner = t.doc.createNode("Inner", "paintlayer")
    group.addChildNode(inner, None)
    inner.setPixelData(bytes([9, 9, 9, 255]) * 200, 30, 40, 20, 10)
    group.setVisible(False)
    yield 300
    yield from t.begin()
    s = yield from t.look()
    t.check((s["w"], s["h"]) == (1600, 1200), "wrong size")
    t.check(t.names == ["Paper", "Colour", "Group", "Inner", "Lines", "Bee"], f"{t.names}")
    x = t.layers["Inner"]
    t.check((x["depth"], x["visible"], x["bounds"], x["plain"]) == (2, False, [30, 40, 20, 10], True), f"{x}")
    t.check(t.layers["Group"]["plain"] is False and t.layers["Paper"]["locked"] is True, f"{t.layers}")
    t.check(s["active"] == uid(t.doc.activeNode()), "wrong active layer")


@case
def writing(t):
    yield from t.begin()
    lines = t.id("Lines")
    rect = [-10, 1100, 190, 130]  # over two edges of the picture
    new = np.random.default_rng(1).integers(0, 256, (130, 190, 4), np.uint8)
    was = yield from t.read(lines, [180, 1000, 200, 200])
    yield from t.write(lines, rect, new)
    t.check(((yield from t.read(lines, rect)) == new).all(), "what was written is not what is there")
    t.check(((yield from t.read(lines, [180, 1000, 200, 200])) == was).all(), "the neighbourhood changed")
    a = yield from t.read("", [0, 1100, 180, 100])
    t.copies.work.refreshProjection()
    b = yield from t.read("", [0, 1100, 180, 100])
    t.check((a == b).all(), "the picture wasn't put together again")
    changed = yield from t.host.carry("changed")
    t.check(list(changed["layers"]) == [lines], f"{changed}")
    near = QRect(*rect).adjusted(-64, -64, 64, 64)  # Krita compares squares of 64
    t.check(all(near.contains(QRect(*r)) for r in changed["layers"][lines]), f"changed too much: {changed}")


@case
def layers(t):
    yield from t.begin()
    new = (yield from t.host.carry("add", name="Ombré – 影", above=t.id("Colour")))["id"]
    yield from t.write(new, [5, 6, 10, 10], np.full((10, 10, 4), 200, np.uint8))
    yield from t.look()
    t.check(t.names == ["Paper", "Colour", "Ombré – 影", "Lines", "Bee"], f"{t.names}")
    t.check(t.layers["Ombré – 影"]["bounds"] == [5, 6, 10, 10], f"{t.layers}")
    yield from t.host.carry("set", id=new, name="Shade", opacity=100)
    yield from t.host.carry("set", id=t.id("Lines"), visible=False, locked=True)
    yield from t.host.carry("put", id=new)
    yield from t.host.carry("add", name="Lowest")
    yield from t.look()
    t.check(t.names == ["Lowest", "Shade", "Paper", "Colour", "Lines", "Bee"], f"{t.names}")
    t.check((t.layers["Shade"]["opacity"], t.layers["Shade"]["visible"]) == (100, True), f"{t.layers}")
    x = t.layers["Lines"]
    t.check((x["visible"], x["locked"], x["opacity"]) == (False, True, 255), f"{x}")


@case
def layers_in_groups(t):
    group = t.doc.createGroupLayer("Group")
    t.doc.rootNode().addChildNode(group, t.doc.nodeByName("Colour"))
    group.addChildNode(t.doc.createNode("Inside", "paintlayer"), None)
    yield from t.begin()
    yield from t.host.carry("add", name="Lowest inside", into=t.id("Group"))
    yield from t.host.carry("add", name="Above it", above=t.id("Inside"))
    yield from t.host.carry("put", id=t.id("Bee"), into=t.id("Group"))
    yield from t.host.carry("put", id=t.id("Inside"), above=t.id("Paper"))
    s = yield from t.look()
    now = [(x["name"], x["depth"]) for x in s["layers"]]
    inside = [("Bee", 2), ("Lowest inside", 2), ("Above it", 2)]
    want = [("Paper", 1), ("Inside", 1), ("Colour", 1), ("Group", 1), *inside, ("Lines", 1)]
    t.check(now == want, f"{now}")


@case
def taking_back(t):
    yield from t.begin()
    whole = [0, 0, 1600, 1200]
    first = yield from t.read("", whole)
    s = yield from t.look()
    yield from t.host.carry("mark")
    yield from t.write(t.id("Lines"), [100, 100, 50, 50], np.full((50, 50, 4), 99, np.uint8))
    yield from t.host.carry("add", name="New", above=t.id("Bee"))
    yield from t.host.carry("set", id=t.id("Colour"), opacity=10)
    yield from t.host.carry("back")
    t.check((yield from t.look()) == s, "layers are not as before")
    t.check(((yield from t.read("", whole)) == first).all(), "the picture is not as before")
    t.check((yield from t.host.carry("changed"))["layers"] == {}, "something is left")


@case
def refusing(t):
    group = t.doc.createGroupLayer("Group")
    t.doc.rootNode().addChildNode(group, None)
    group.addChildNode(t.doc.createNode("Inside", "paintlayer"), None)
    yield 300
    yield from t.begin()
    said = [
        (yield from t.refused("paint")),
        (yield from t.refused("read", id="{00000000-0000-0000-0000-000000000000}", rect=[0, 0, 9, 9])),
        (yield from t.refused("write", id=t.id("Group"), rect=[0, 0, 9, 9], file="missing")),
        (yield from t.refused("write", id=t.id("Lines"), rect=[0, 0, 9, 9], file="missing")),
        (yield from t.refused("put", id=t.id("Lines"), above=t.id("Lines"))),
        (yield from t.refused("put", id=t.id("Lines"), into=t.id("Bee"))),
        (yield from t.refused("put", id=t.id("Group"), into=t.id("Group"))),
        (yield from t.refused("put", id=t.id("Group"), above=t.id("Inside"))),
        (yield from t.refused("add", name="New", into=t.id("Bee"))),
        (yield from t.refused("add", name="New", above="{00000000-0000-0000-0000-000000000000}")),
    ]
    t.check(all(said), f"{said}")


@case
def sixteen_bits(t):
    t.doc.setColorSpace("RGBA", "U16", "sRGB-elle-V2-srgbtrc.icc")
    yield 500
    yield from t.begin()
    t.check(t.layers["Lines"]["plain"] is False, "16 bit can't be read here")
    yield from t.refused("read", rect=[0, 0, 9, 9])


def run():
    return run_cases(Orders)

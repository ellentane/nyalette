# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker's orders do what they say, on the hidden copy and nowhere else."""

from pathlib import Path

import numpy as np
from PyQt6.QtCore import QRect

from cases import case, run_cases
from inside import kids, uid
from krita import InfoObject, Krita, Selection
from nyalette.host import Refused
from nyalette.ontop import Reader
from nyalette_worker.drawing import KINDS, smaller
from orders import Orders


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
    inner.setInheritAlpha(True)
    group.setVisible(False)
    yield 300
    yield from t.begin()
    s = yield from t.look()
    t.check((s["w"], s["h"]) == (1600, 1200), "wrong size")
    t.check(t.names == ["Paper", "Colour", "Group", "Inner", "Lines", "Bee"], f"{t.names}")
    x = t.layers["Inner"]
    t.check((x["depth"], x["visible"], x["bounds"], x["plain"]) == (2, False, [30, 40, 20, 10], True), f"{x}")
    t.check(t.layers["Group"]["plain"] is False and t.layers["Paper"]["locked"] is True, f"{t.layers}")
    t.check([x["name"] for x in s["layers"] if x["clipped"]] == ["Inner"], f"{t.layers}")
    t.check(s["active"] == uid(t.doc.activeNode()), "wrong active layer")


@case
def without_the_helper(t):
    """then Nyalette asks Krita's own functions, and they have to say the same, whatever there is"""
    d, root = t.doc, t.doc.rootNode()
    group = d.createGroupLayer("Group")
    root.addChildNode(group, d.nodeByName("Colour"))
    inner = d.createNode("Inner", "paintlayer")
    group.addChildNode(inner, None)
    inner.setPixelData(bytes([9, 99, 199, 120]) * 200, -5, 40, 20, 10)
    inner.addChildNode(d.createTransparencyMask("Mask"), None)
    group.setVisible(False)
    inner.setOpacity(77)
    inner.setInheritAlpha(True)
    inner.setBlendingMode("multiply")
    blur = Krita.instance().filter("blur")
    sel = Selection()
    sel.select(100, 100, 300, 200, 200)
    for n in (
        d.createVectorLayer("Vector"),
        d.createCloneLayer("Clone", d.nodeByName("Bee")),
        d.createFilterLayer("Filter", blur, sel),
        d.createFillLayer("Fill", "color", InfoObject(), sel),
        d.createNode("Hidden", "paintlayer"),
    ):
        root.addChildNode(n, None)
    n.setVisible(False)
    n.setLocked(True)
    d.setSelection(sel)  # Krita keeps it as a mask of everything, which is no layer of yours
    d.refreshProjection()
    yield 500
    yield from t.begin()
    usual = yield from t.look()
    reader = Reader(t.copies.start, t.folder)
    mine = yield from reader.carry("state")
    kinds = {name: kind for kind, name in KINDS.items()}
    for x in mine["layers"]:
        x["type"] = kinds.get(x["type"], x["type"])
    t.check(len(mine["layers"]) == 12, f"{[x['name'] for x in mine['layers']]}")
    t.check(mine == {k: v for k, v in usual.items() if k != "active"}, f"{mine}\n{usual}")
    rects = [0, 0, d.width(), d.height()], [-20, 700, 300, 600]
    for id in ["", *(x["id"] for x in mine["layers"] if x["plain"])]:
        for rect in rects:
            file = Path((yield from reader.carry("read", id=id, rect=rect))["file"])
            seen = np.fromfile(file, np.uint8).reshape(rect[3], rect[2], 4)
            file.unlink()
            t.check((seen == (yield from t.read(id, rect))).all(), f"{id or 'the picture'} {rect} differs")
    for order, details in (("write", {"id": id, "rect": rects[0], "file": "x"}), ("add", {"name": "x"})):
        try:
            yield from reader.carry(order, **details)
            t.check(False, f"{order} should have been refused")
        except Refused:
            pass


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


def redrawn(t):
    """Krita put only the changed parts of the picture together again. Were these all of them?"""
    whole = [0, 0, t.doc.width(), t.doc.height()]
    a = yield from t.read("", whole)
    t.copies.work.refreshProjection()
    t.copies.work.waitForDone()
    b = yield from t.read("", whole)
    t.check((a == b).all(), f"{(a != b).any(-1).mean():.0%} of the picture were old")


# As long as something is alone in a drawing or in a group, Krita takes its pixels for the picture of it all
@case
def beside_the_only_layer(t):
    yield from t.only("Paper")
    yield from t.begin()
    new = (yield from t.host.carry("add", name="New", above=t.id("Paper")))["id"]
    yield from redrawn(t)
    yield from t.write(new, [100, 100, 50, 50], np.full((50, 50, 4), 99, np.uint8))
    yield from redrawn(t)


@case
def beside_the_only_layer_of_a_group(t):
    group = t.doc.createGroupLayer("Group")
    t.doc.rootNode().addChildNode(group, t.doc.nodeByName("Paper"))
    only = t.doc.nodeByName("Colour").duplicate()
    only.setName("Only")
    group.addChildNode(only, None)
    t.doc.nodeByName("Colour").remove()
    t.doc.refreshProjection()
    yield 300
    yield from t.begin()
    yield from t.host.carry("add", name="New", above=t.id("Only"))
    whole = [0, 0, t.doc.width(), t.doc.height()]
    yield from t.write(t.id("Paper"), whole, np.full((whole[3], whole[2], 4), 255, np.uint8))
    yield from redrawn(t)


@case
def an_only_layer_that_fades(t):
    """the group still has its picture from the time when there were others"""
    for name in ("Paper", "Colour", "Bee"):
        t.doc.nodeByName(name).remove()
    yield 300
    yield from t.begin()
    yield from t.host.carry("set", id=t.id("Lines"), opacity=100)
    yield from redrawn(t)


@case
def an_only_layer_that_is_hidden(t):
    for name in ("Paper", "Colour", "Bee"):
        t.doc.nodeByName(name).remove()
    yield 300
    yield from t.begin()
    yield from t.host.carry("set", id=t.id("Lines"), visible=False)
    yield from redrawn(t)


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
def closing_twice(t):
    """Krita would crash"""
    yield from t.begin()
    again = t.copies.close()
    yield from t.over()
    yield from again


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

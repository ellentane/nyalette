# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools on a real drawing in Krita: what only shows there. The arithmetic is tested in tests/worker."""

import numpy as np

from cases import case, run_cases
from inside import box, differences, kids, state
from nyalette.request import NOTHING
from person import Person

BEE = [0.672, 0.165, 0.79, 0.325]


@case
def over_the_edge(t):
    """what leaves the picture isn't lost"""
    yield from t.ready()
    yield from t.have(["move", {"what": "the bee", "layer": "Bee", "by": [0.27, 0]}])
    x, _, w, _ = t.bounds("Bee")
    t.check(x < 1600 < x + w, f"it isn't at the edge, but from {x} to {x + w}")
    yield from t.have(["move", {"what": "the bee", "layer": "Bee", "by": [-0.27, 0]}])
    t.same(t.before, state(t.doc), "there and back again")
    yield from t.undo(2)
    t.same(t.before, state(t.doc), "after two undos")


@case
def a_group_moves(t):
    """with everything in it"""
    t.group("Flower", "Colour", "Lines")
    yield from t.ready()
    colour, lines, bee = (t.bounds(x) for x in ("Colour", "Lines", "Bee"))
    yield from t.have(["move", {"what": "the flower", "layer": "Flower", "by": [0.05, -0.05]}])
    for name, (x, y, w, h) in (("Colour", colour), ("Lines", lines)):
        t.check(t.bounds(name) == (x + 80, y - 60, w, h), f"{name} is at {t.bounds(name)}")
    t.check(t.bounds("Bee") == bee, "the bee moved as well")
    yield from t.undo()
    t.same(t.before, state(t.doc), "after undo")


@case
def shading_in_a_group(t):
    """a new layer below the lines, in their group, and one undo for everything"""
    t.group("Flower", "Colour", "Lines")
    yield from t.ready()
    area = {"points": [[0, 0], [1, 0], [1, 1], [0, 1]], "colour": "#402060", "opacity": 0.5}
    yield from t.have(
        ["paint", {"layer": "Shadow", "under": "Lines", "only_on": [0.21, 0.11, 0.565, 0.905], **area}],
        ["layer", {"layer": "Shadow", "opacity": 0.5, "rename": "Shade"}],
        ["layer", {"layer": "Bee", "put": "below Colour"}],
        ["layer", {"layer": "Lines", "visible": False}],
    )
    inside = [n.name() for n in kids(t.layer("Flower"))]
    t.check(inside == ["Bee", "Colour", "Shade", "Lines"], f"in the group: {inside}")
    t.check(t.layers() == ["Paper", "Flower"], f"{t.layers()}")
    t.check(t.layer("Shade").opacity() == 128 and not t.layer("Lines").visible(), "wrong settings")
    red, green, blue = bytes(t.layer("Shade").pixelData(620, 420, 1, 1))[2::-1]
    t.check((red, green, blue) == (0x40, 0x20, 0x60), f"{red, green, blue}")
    yield from t.undo()
    t.same(t.before, state(t.doc), "after undo")


@case
def only_settings(t):
    """nothing is painted, and still there is something to keep"""
    yield from t.ready()
    bee = {"layer": "Bee"}
    settings = ("rename", "Biene"), ("opacity", 0.5), ("put", "bottom"), ("visible", False), ("locked", True)
    for name, new in settings:
        yield from t.have(["layer", {**bee, name: new}])
        t.check(differences(t.before, state(t.doc)), f"{name} hasn't arrived")
        yield from t.undo()
        t.same(t.before, state(t.doc), f"after the undo of {name}")
    yield from t.have(["layer", {**bee, "opacity": 1}], keep=False, then="idle")
    t.check(t.reads()[-1] == NOTHING and not t.panel.choice.isVisible(), f"{t.reads()[-1]}")
    t.check(t.request.shown is None and t.request.copies is None, "hidden copies are still there")


@case
def another_colour(t):
    yield from t.ready()
    yield from t.have(
        ["recolour", {"what": "the petals", "box": [0.21, 0.11, 0.565, 0.905], "colour": "#3060d0"}],
        ["remove", {"what": "the bee", "box": BEE}],
    )
    now = {n["name"]: n["pixels"] for n in state(t.doc)["layers"]}
    was = {n["name"]: n["pixels"] for n in t.before["layers"]}
    t.check({x for x in was if was[x] != now[x]} == {"Colour", "Bee"}, "the wrong layers changed")
    t.check(now["Bee"] == "empty", "something of the bee is left")
    yield from t.undo()
    t.same(t.before, state(t.doc), "after undo")


@case
def lines(t):
    """real strokes on a new layer, others only in the hole that the bee has left in a line, and one undo for
    all"""
    box(t.layer("Bee"), "#203040", 960, 332, 480, 9)
    t.doc.refreshProjection()

    def row():
        return np.frombuffer(bytes(t.layer("Bee").pixelData(960, 336, 480, 1)), np.uint8).reshape(480, 4)

    line = row()
    yield from t.ready()
    ink = {"brush": "ink", "size": 0.006, "colour": "#203040"}
    yield from t.have(
        ["draw", {"layer": "Ink", "strokes": ["100,950,1 500,970,9 900,950,1"], **ink}],
        ["remove", {"what": "the bee", "box": BEE, "mend": {"strokes": ["600,280,9 900,280,9"], **ink}}],
    )
    x, y, w, h = t.bounds("Ink")
    t.check(abs(x - 160) < 5 and abs(x + w - 1440) < 5 and 24 < h < 40, f"the line is at {x, y, w, h}")
    a = np.frombuffer(bytes(t.layer("Ink").pixelData(0, 1100, 1600, 100)), np.uint8).reshape(100, 1600, 4)
    thick = (a[..., 3] > 100).sum(0)
    t.check(thick[200] < 4 and 8 <= thick[800] <= 11, f"{thick[200]} and {thick[800]} pixels thick")
    t.check((a[..., :3][a[..., 3] == 255] == [0x40, 0x30, 0x20]).all(), "another colour")
    x, y, w, h = t.bounds("Bee")
    t.check(
        (x, w) == (960, 480) and y > 326 and h < 16,
        f"what is left of the bee and the line is at {x, y, w, h}",
    )
    away, mended = np.r_[0:100, 320:480], row()
    t.check((mended[away] == line[away]).all(), "the line has changed away from the bee")
    t.check((mended[:, 3] > 250).all(), f"the line has gaps, {(mended[:, 3] <= 250).sum()} pixels")
    yield from t.undo()
    t.same(t.before, state(t.doc), "after undo")


@case
def blend_modes(t):
    """a copy looks exactly like the object, however Krita mixed it"""
    modes = "normal multiply screen add linear_dodge darken lighten overlay soft_light"
    for i, mode in enumerate(modes.split()):
        layer = t.doc.createNode(mode, "paintlayer")
        t.doc.rootNode().addChildNode(layer, None)
        for j, colour in enumerate(("#e0a050", "#8060a0b0")):  # opaque and half transparent
            box(layer, colour, 1120 + 14 * i, 240 + 20 * j, 12, 60)
        layer.setBlendingMode(mode)
        layer.setOpacity(255 if i % 2 else 180)
    t.doc.refreshProjection()
    yield from t.ready()
    yield from t.have(["copy", {"what": "the bee", "box": BEE, "places": [{"by": [0, 0.5]}]}])
    old, new = (
        np.frombuffer(bytes(t.doc.pixelData(1070, y, 200, 210)), np.uint8).reshape(210, 200, 4)[..., :3]
        for y in (190, 790)
    )
    apart = np.abs(old.astype(int) - new).max(-1)
    far = int((apart > 3).sum())
    t.notes["apart"] = [int(apart.max()), far]
    # on its soft edge the bee is mixed with the paper already, and that can't be undone
    t.check(old.std() > 20 and far < 100, f"{far} pixels differ, by up to {apart.max()}")


def run():
    return run_cases(Person)

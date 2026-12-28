# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools on a real drawing in Krita: what only shows there. The arithmetic is tested in tests/worker."""

import numpy as np

from cases import case, run_cases
from inside import box, state
from person import Person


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
    bee = {"what": "the bee", "box": [0.672, 0.165, 0.79, 0.325], "places": [{"by": [0, 0.5]}]}
    yield from t.have(["copy", bee])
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

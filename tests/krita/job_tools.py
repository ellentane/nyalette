# SPDX-License-Identifier: GPL-3.0-or-later
"""The tools on a real drawing in Krita: what only shows there. The arithmetic is tested in tests/worker."""

from cases import case, run_cases
from inside import state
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


def run():
    return run_cases(Person)

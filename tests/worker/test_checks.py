# SPDX-License-Identifier: GPL-3.0-or-later
"""What is checked about an edit: did it keep its promise, and is a thing really gone?"""

import numpy as np
import pytest
from start import BEE, FLOWER, THERE, start

import scene
from nyalette_worker import checks, drawing


@pytest.fixture(params=[3000, 800], ids=["full", "half"])
def size(request, monkeypatch):
    """the drawing is looked at in full size, or in half of it as a large one would be"""
    monkeypatch.setattr(drawing, "LONG", request.param)
    return 1 if request.param == 3000 else 2


INK = {"brush": "ink", "size": 0.004, "colour": "#203040"}
INSIDE, ELSEWHERE = {"strokes": ["350,340,9 430,350,9"]}, {"strokes": ["100,950,9 900,950,9"]}
AREA = {"points": [[0, 0], [1, 0], [1, 1], [0, 1]], "colour": "#402060", "opacity": 0.5}
RED = {"what": "the flower", "box": FLOWER, "colour": "#c02020"}
GONE = {"what": "the bee", "box": BEE}

KEPT = {
    "remove": [("remove", GONE)],
    "mend": [("remove", {**GONE, "mend": {**INK, "strokes": ["600,250,9 900,250,9"]}})],
    "copy": [("copy", {**GONE, "places": [{"by": [0.1, 0.5], "scale": 1.3}, {"by": [-0.6, 0.1]}]})],
    "move": [("move", {**GONE, "by": [0.05, 0.2], "rotate": 20})],
    "over the edge": [("move", {**GONE, "by": [0.27, 0]})],
    "a whole layer": [("move", {"what": "the bee", "layer": "Bee", "by": [0.1, 0.1]})],
    "recolour": [("recolour", RED)],
    "shading": [("paint", {"layer": "Shade", "under": "Lines", "only_on": FLOWER, "softness": 0.02, **AREA})],
    "a line on it": [("recolour", RED), ("draw", {"layer": "Lines", **INK, **INSIDE})],
    "before it is named": [("draw", {"layer": "Lines", **INK, **INSIDE}), ("recolour", RED)],
    "names and locks": [("layer", {"layer": "Bee", "rename": "Biene", "locked": True})],
}


@pytest.mark.parametrize("steps", KEPT.values(), ids=KEPT)
def test_a_promise_that_is_kept(eye, size, steps):
    _, t = start(eye)
    assert t.d.k == size
    for step in steps:
        t.run(*step)
    assert checks.outside(t.d, t.area) == []


def test_out_of_a_painting(eye):
    _, t = start(eye, scene.read(scene.make("meadow")))
    t.run("remove", {"what": "bee", "box": THERE})
    assert t.area.mean() < 0.05
    assert checks.outside(t.d, t.area) == []


BROKEN = {
    "a line": ([("draw", {"layer": "Lines", **INK, **ELSEWHERE})], ["what is drawn on 'Lines'"]),
    "a new layer": ([("draw", {"layer": "Ink", **INK, **ELSEWHERE})], ["what is drawn on 'Ink'"]),
    "paint": ([("paint", {"layer": "Wash", **AREA})], ["what is drawn on 'Wash'"]),
    "guides": ([("perspective", {"points": [[0.5, 0.4]]})], ["what is drawn on 'Perspective guide'"]),
    "opacity": ([("layer", {"layer": "Lines", "opacity": 0.5})], ["the opacity of 'Lines'"]),
    "hidden": ([("layer", {"layer": "Lines", "visible": False})], ["whether 'Lines' can be seen"]),
    "order": ([("layer", {"layer": "Bee", "put": "bottom"})], ["the order of the layers"]),
}


@pytest.mark.parametrize(("steps", "other"), BROKEN.values(), ids=BROKEN)
def test_a_promise_that_is_broken(eye, steps, other):
    _, t = start(eye)
    for step in [("remove", GONE), *steps]:
        t.run(*step)
    assert checks.outside(t.d, t.area) == other


def test_a_single_pixel(eye, size):
    krita, t = start(eye)
    t.run("remove", GONE)
    colour = krita.work["Colour"].rgba
    y, x = np.argwhere(colour[..., 3] == 255)[0]
    colour[y, x, 1] ^= 1
    assert checks.outside(t.d, t.area) == ["what is drawn on 'Colour'"]
    colour[y, x, 1] ^= 1
    colour[0, 0, :3] = 9  # it can't be seen, so it has no colour
    assert checks.outside(t.d, t.area) == []


@pytest.mark.parametrize("name", ["flower", "meadow"])
def test_it_is_gone(eye, name):
    _, t = start(eye, scene.read(scene.make(name)))
    t.run("remove", {"what": "the bee", "box": BEE if name == "flower" else THERE})
    assert t.left == []


@pytest.mark.parametrize("layer", ["Colour", "Lines"])
def test_a_part_of_it_is_left(eye, layer):
    """a vector layer can't be changed, and a photo from another file neither"""
    d = scene.read(scene.make("flower"))
    d[layer].type = "KisShapeLayer"
    _, t = start(eye, d)
    t.run("remove", {"what": "the flower", "box": FLOWER})
    assert t.left == ["flower"]


def test_something_with_a_hole():
    """what is seen through it stays"""
    y, x = np.mgrid[:300, :400]
    ground = np.dstack([x * 255 // 400, y * 255 // 300, (x // 20 + y // 20) % 2 * 90]).astype(np.uint8)
    away = np.hypot(x - 200, y - 150)
    ring, was = (away > 80) & (away < 110), ground.copy()
    was[ring] = (250, 250, 250)
    assert not checks.still_there(was, ground, ring)
    now = np.where((ring & (y > 120))[..., None], was, ground)
    assert checks.still_there(was, now, ring)


def test_one_layer_after_the_other(eye):
    """in between, a part of it is left"""
    _, t = start(eye)
    t.run("remove", {"what": "the paint", "box": FLOWER, "layer": "Colour"})
    assert t.left == ["paint"]
    t.cut_lines = lambda *_: 1  # as if a line of something else ended there
    with pytest.raises(ValueError, match="there are no strokes"):
        t.run("remove", {"what": "x", "box": FLOWER, "layer": "Lines", "mend": {**INK, "strokes": []}})
    assert t.left == ["paint"], "a step that failed has changed what is known"
    t.run("remove", {"what": "the lines", "box": FLOWER, "layer": "Lines"})
    assert t.left == []
    t.run("draw", {"layer": "Lines", **INK, **INSIDE})
    assert t.left == [], "something new in its place isn't the old thing"

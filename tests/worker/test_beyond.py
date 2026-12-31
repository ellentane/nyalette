# SPDX-License-Identifier: GPL-3.0-or-later
"""Layers go on beyond the edge of the picture in Krita, and so does what is drawn there. An object that the
edge cuts off has to stay in one piece."""

import numpy as np
import pytest
from start import shifted

import scene
from fake_krita import Wider
from nyalette_worker import drawing
from nyalette_worker.drawing import Drawing
from nyalette_worker.tools import Tools

EDGE = 384
SEEN = np.s_[EDGE : EDGE + 1200, EDGE : EDGE + 1600]  # the picture, a part of what is drawn
BOX = [0, 0.34, 0.205, 0.66]  # what can be seen of the fish


def fish(colour, lines):
    """more than half of it is outside, with an eye that touches nothing else"""
    x, y = 60 + EDGE, 600 + EDGE
    body = scene.ring(x, y, 260, 180)
    scene.fill(colour, body, (235, 120, 60))
    scene.stroke(lines, body, 7, closed=True)
    scene.stroke(lines, scene.ring(x - 160, y - 40, 22, 22), 6, closed=True)
    scene.stroke(lines, [(x + 120, y - 90), (x + 150, y), (x + 120, y + 90)], 7)


def sea(by=None, there=True):
    """the fish at the left edge or somewhere else, a stone outside of the picture, and a line that doesn't
    belong to it"""
    d = scene.Drawing(1600 + 2 * EDGE, 1200 + 2 * EDGE)
    d.layer("Paper", locked=True).rgba[SEEN] = 255
    colour, lines = d.layer("Colour"), d.layer("Lines")
    scene.fill(colour, scene.ring(100, 700, 60, 50), (120, 120, 130))
    scene.stroke(lines, [(20, EDGE + 1000), (EDGE + 900, EDGE + 1010)], 8)
    if by:
        alone = scene.Drawing(d.w, d.h)
        fish(alone.layer("Colour"), alone.layer("Lines"))
        for x in alone.layers:  # not drawn again, because that would come out a tiny bit different
            new = shifted(x.rgba, *by)
            d[x.name].rgba[new[..., 3] > 0] = new[new[..., 3] > 0]
    elif there:
        fish(colour, lines)
    return d


def begin(eye, d=None):
    krita = Wider(d or sea(), EDGE)
    return krita, Tools(Drawing(krita), eye)


def wrong(krita, right):
    """how many pixels are wrong on each layer"""
    return {x.name: int((x.rgba != right[x.name].rgba).any(-1).sum()) for x in krita.work.layers}


def test_it_is_taken_away_as_a_whole(eye):
    krita, t = begin(eye)
    assert t.run("remove", {"what": "the fish", "box": BOX}) == "removed the fish from Colour, Lines"
    assert wrong(krita, sea(there=False)) == {"Paper": 0, "Colour": 0, "Lines": 0}


def test_it_is_moved_as_a_whole(eye):
    krita, t = begin(eye)
    t.run("move", {"what": "the fish", "box": BOX, "by": [0.4, -0.1]})
    assert wrong(krita, sea(by=(640, -120))) == {"Paper": 0, "Colour": 0, "Lines": 0}
    assert t.area[480, 480]  # what has come into the picture is known as a part of the fish


def test_the_same_in_a_large_drawing(eye, monkeypatch):
    """there it is found in a smaller version, whose last column is only half as wide"""
    monkeypatch.setattr(drawing, "LONG", 800)
    d = sea()
    for x in d.layers:
        x.rgba = x.rgba[:-1, :-1]
    d.w, d.h = d.w - 1, d.h - 1
    krita, t = begin(eye, d)
    assert (t.d.w, t.d.h, t.d.k) == (1599, 1199, 2)
    t.run("move", {"what": "the fish", "box": BOX, "by": [640 / 1599, -120 / 1199]})
    right = sea(by=(640, -120))
    for x in right.layers:
        x.rgba = x.rgba[:-1, :-1]
    assert wrong(krita, right) == {"Paper": 0, "Colour": 0, "Lines": 0}


def test_the_same_with_nothing_but_lines(eye):
    d, right = sea(), sea(by=(640, -120))
    d["Colour"].rgba[:] = right["Colour"].rgba[:] = 0
    krita, t = begin(eye, d)
    t.run("move", {"what": "the fish", "box": BOX, "by": [0.4, -0.1]})
    assert wrong(krita, right) == {"Paper": 0, "Colour": 0, "Lines": 0}


def test_it_is_copied_as_a_whole(eye):
    krita, t = begin(eye)
    t.run("copy", {"what": "the fish", "box": BOX, "places": [{"by": [0.4, -0.1]}]})
    new, right, before = krita.work.layers[-1].rgba, sea(by=(640, -120)), sea(there=False)
    there = np.any([(right[x].rgba != before[x].rgba).any(-1) for x in ("Colour", "Lines")], 0)
    assert (new[..., 3] > 0)[there].all() and not new[~there].any()


def test_it_is_mirrored_where_it_can_be_seen(eye):
    """and the other half comes into the picture"""
    krita, t = begin(eye)
    t.run("move", {"what": "the fish", "box": BOX, "mirror": True})
    seen = krita.work["Colour"].rgba[SEEN][..., 3] > 0
    assert seen[600, 5:515].all() and not seen[600, 530:].any()


def test_all_of_it_gets_the_new_colour(eye):
    krita, t = begin(eye)
    t.run("recolour", {"what": "the fish", "box": BOX, "colour": "#3060d0"})
    new, old = krita.work["Colour"].rgba, krita.start["Colour"].rgba
    was = (old == (235, 120, 60, 255)).all(-1)
    assert (np.abs(new[was][:, :3].astype(int) - (0x30, 0x60, 0xD0)) <= 3).all()
    assert (new[~was & (old[..., 0] == 120)] == old[~was & (old[..., 0] == 120)]).all()


def test_the_edge_closes_the_lines(eye):
    """what is only drawn with lines, and cut off, is shaded exactly up to its lines too"""
    d = sea()
    d["Colour"].rgba[:] = 0
    krita, t = begin(eye, d)
    points = [[0, 0.3], [0.3, 0.3], [0.3, 0.7], [0, 0.7]]
    t.run("paint", {"layer": "Shadow", "points": points, "colour": "#203040", "opacity": 1, "only_on": BOX})
    new = krita.work["Shadow"].rgba[SEEN][..., 3]
    fill = scene.Drawing(d.w, d.h).layer("Fill")
    scene.fill(fill, scene.ring(60 + EDGE, 600 + EDGE, 260, 180), (0, 0, 0))
    inside = fill.rgba[SEEN][..., 3] == 255
    assert (new[inside] == 255).mean() > 0.995
    line = d["Lines"].rgba[SEEN][..., 3] > 0
    assert not new[~inside & ~line].any()


@pytest.mark.parametrize("tool", ["draw", "paint"])
def test_shading_reaches_the_edge(eye, tool):
    """and keeps to the lines, although they aren't closed inside of the picture"""
    krita, t = begin(eye)
    if tool == "paint":
        more = {"points": [[0, 0.3], [0.3, 0.3], [0.3, 0.7], [0, 0.7]], "opacity": 1, "only_on": BOX}
    else:
        more = {"brush": "ink", "size": 0.1, "strokes": ["0,450,9 0,550,9"], "inside": True}
    layer = "Shadow" if tool == "paint" else "Colour"
    t.run(tool, {"layer": layer, "colour": "#203040", **more})
    new = (krita.work[layer].rgba[SEEN][..., :3] == (0x20, 0x30, 0x40)).all(-1)
    inside = krita.start["Colour"].rgba[SEEN][..., 3] == 255
    assert new[560:640, 0].all(), "there is a gap at the edge"
    drawn = np.any([krita.start[x].rgba[SEEN][..., 3] > 0 for x in ("Colour", "Lines")], 0)
    assert not new[~drawn].any()
    if tool == "paint":
        assert new[inside].mean() > 0.95

# SPDX-License-Identifier: GPL-3.0-or-later
"""Changing the layers themselves."""

import copy

import pytest
from start import start, untouched

import scene


def grouped():
    """Paper (locked), Flower with Colour and Lines, Bee"""
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    return d


def settings(krita):
    return {x.name: (x.visible, x.locked, round(x.opacity, 2)) for x in krita.work.layers}


def order(krita):
    return " ".join(x.name + "'" * (x.depth - 1) for x in krita.work.layers)


@pytest.mark.parametrize(
    ("args", "change"),
    [
        ({"layer": "bee", "opacity": 0.6}, {"Bee": (True, False, 0.6)}),
        ({"layer": "Bee", "visible": False}, {"Bee": (False, False, 1)}),
        ({"layer": "Bee", "locked": True}, {"Bee": (True, True, 1)}),
        ({"layer": "Paper", "locked": False, "opacity": 0.5}, {"Paper": (True, False, 0.5)}),
        ({"layer": "Paper", "visible": False}, {"Paper": (False, True, 1)}),  # as Krita allows it, too
        ({"layer": "Flower", "opacity": 0.25}, {"Flower": (True, False, 0.25)}),
    ],
)
def test_only_what_was_named_changes(eye, args, change):
    krita, t = start(eye, grouped())
    before, was = settings(krita), order(krita)
    said = t.run("layer", args)
    assert settings(krita) == before | change
    assert order(krita) == was
    assert untouched(krita)
    assert said == f"changed {next(iter(change))!r}"


def test_a_new_name(eye):
    krita, t = start(eye, grouped())
    assert t.run("layer", {"layer": "Bee", "rename": "Wasp"}) == "changed 'Bee'"
    assert order(krita) == "Paper Flower Colour' Lines' Wasp"
    t.run("layer", {"layer": "wasp", "put": "bottom"})  # the next step knows the new name
    assert order(krita) == "Wasp Paper Flower Colour' Lines'"


@pytest.mark.parametrize(
    ("layer", "put", "want"),
    [
        ("Colour", "top", "Paper Flower Lines' Bee Colour"),
        ("Bee", "bottom", "Bee Paper Flower Colour' Lines'"),
        ("Bee", "below 'Lines'", "Paper Flower Colour' Bee' Lines'"),
        ("Bee", 'above "colour"', "Paper Flower Colour' Bee' Lines'"),
        ("Flower", "Above Bee", "Paper Bee Flower Colour' Lines'"),
        ("Bee", "top", "Paper Flower Colour' Lines' Bee"),
    ],
)
def test_another_place(eye, layer, put, want):
    krita, t = start(eye, grouped())
    t.run("layer", {"layer": layer, "put": put})
    assert order(krita) == want
    assert untouched(krita)


def test_one_of_several_with_the_same_name(eye):
    d = scene.read(scene.make("flower"))
    for x in d.layers[1:]:
        x.name = "Layer"
    krita, t = start(eye, d)
    ids = [x.id for x in krita.start.layers]
    t.run("layer", {"layer": "Layer #2", "rename": "Lines", "put": "above Layer #1"})
    assert [x.id for x in krita.work.layers] == [ids[0], ids[1], ids[3], ids[2]]
    assert order(krita) == "Paper Layer Layer Lines"
    ink = {"brush": "ink", "size": 0.004, "colour": "#203040", "strokes": ["100,950,9 900,950,9"]}
    for step in (("layer", {"layer": "Layer", "opacity": 0.5}), ("draw", {"layer": "layer", **ink})):
        with pytest.raises(ValueError, match="can be 'Layer #1' or 'Layer #3'; say which"):
            t.run(*step)
    t.run("draw", {"layer": "Layer #3", **ink})
    was = {x.id: x.rgba for x in krita.start.layers}
    assert [x.id for x in krita.work.layers if (x.rgba != was[x.id]).any()] == [ids[1]]


def test_unlocked_and_moved_in_one_step(eye):
    krita, t = start(eye, grouped())
    t.run("layer", {"layer": "Paper", "locked": False, "put": "top"})
    assert order(krita) == "Flower Colour' Lines' Bee Paper"


@pytest.mark.parametrize(
    ("args", "why"),
    [
        ({}, "say what to change"),
        ({"opacity": 50}, "opacity has to be from 0 to 1"),
        ({"put": "somewhere"}, "put has to be top, bottom, above NAME or below NAME"),
        ({"put": "above"}, "put has to be"),
        ({"put": "above Tree"}, "no layer called 'Tree'"),
        ({"put": "above Bee"}, "can't be put above or below itself"),
        ({"layer": "Flower", "put": "below Colour"}, "'Flower' can't be put into itself"),
        ({"layer": "Paper", "opacity": 0.5}, "'Paper' is locked"),
        ({"layer": "Paper", "put": "top"}, "'Paper' is locked"),
        ({"layer": "Mask", "put": "top"}, "'Mask' is a mask"),
        ({"put": "above Mask"}, "'Mask' is a mask"),
        ({"layer": "Tree", "visible": True}, "no layer called 'Tree'"),
        ({"rename": "  "}, "a name can't be empty"),
    ],
)
def test_what_makes_no_sense_is_refused(eye, args, why):
    d = grouped()
    mask = d.layer("Mask")
    mask.type, mask.depth = "KisTransparencyMask", 2
    krita, t = start(eye, d)
    before = copy.deepcopy((settings(krita), order(krita)))
    with pytest.raises(ValueError, match=why):
        t.run("layer", {"layer": "Bee", **args})
    assert (settings(krita), order(krita)) == before

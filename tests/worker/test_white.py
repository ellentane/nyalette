# SPDX-License-Identifier: GPL-3.0-or-later
"""Things that are only drawn with lines, and white ones on white paper. In the picture there is nothing but
the lines, and so the model outlines nothing else. What lies inside belongs to them all the same."""

import pytest
from start import shifted, start

import scene

CAT = [0.3, 0.08, 0.7, 0.8]
LINE = (30, 30, 30)


def paper():
    d = scene.Drawing(1000, 800)
    d.layer("Paper", locked=True).rgba[:] = 255
    return d


def cat(white=None, lines=None, face=None, gap=False):
    """a cat, coloured or only drawn. lines, face: names of the layers on which they lie. gap: its neck is
    open"""
    d = paper()
    fur = d.layer("Fur")
    lines = d.layer(lines) if lines else fur
    face = d.layer(face) if face else lines
    body, head = scene.ring(500, 460, 170, 150, 10), scene.ring(500, 250, 110, 95)
    ears = [[(500 + s * 95, 205), (500 + s * 96, 120), (500 + s * 42, 165)] for s in (-1, 1)]
    if white:
        for r in (body, head):
            scene.fill(fur, r, (white,) * 3)
    if gap:
        body = scene.ring(500, 460, 170, 150, 10, start=-72, end=234)
        head = scene.ring(500, 250, 110, 95, start=125, end=415)
    for r in (body, head):
        scene.stroke(lines, r, 7, closed=not gap, taper=False)
    for ear in ears:
        scene.stroke(lines, ear, 7, taper=False)
    for s in (-1, 1):
        scene.fill(face, scene.ring(500 + s * 40, 240, 9, 14), LINE)
        scene.stroke(face, [(500 + s * 25, 272), (500 + s * 75, 264)], 4, taper=False)
    scene.fill(face, scene.ring(500, 266, 8, 6), LINE)
    scene.stroke(lines, scene.ring(500, 480, 70, 80), 6, closed=True, taper=False)
    return d


def on_one_layer(d):
    flat = scene.Drawing(d.w, d.h)
    flat.layer("Scan").rgba[:] = scene.flat(d)
    return flat


layers = pytest.mark.parametrize(
    "layers", [{}, {"lines": "Lines"}, {"lines": "Lines", "face": "Face"}], ids=["1", "2", "3"]
)
whites = pytest.mark.parametrize("white", [None, 250, 255])


@layers
@whites
@pytest.mark.parametrize("gap", [False, True], ids=["closed", "open"])
def test_all_of_it_goes_along(eye, white, layers, gap):
    d = cat(white, gap=gap, **layers)
    beside = d.layer("Beside")
    scene.stroke(beside, scene.ring(745, 560, 60, 60), 6, closed=True, taper=False)
    scene.stroke(beside, [(20, 640), (500, 636), (980, 641)], 6, taper=False)
    krita, t = start(eye, d)
    t.run("move", {"what": "the cat", "box": CAT, "by": [-0.1, 0.05]})
    for x in krita.start.layers[1:-1]:
        assert (krita.work[x.name].rgba == shifted(x.rgba, -100, 40)).all(), x.name
    assert (krita.work["Beside"].rgba == krita.start["Beside"].rgba).all()


@layers
@whites
def test_all_of_it_is_removed(eye, white, layers):
    krita, t = start(eye, cat(white, **layers))
    t.run("remove", {"what": "the cat", "box": CAT})
    assert not any(x.rgba.any() for x in krita.work.layers[1:])


@whites
def test_all_of_it_is_removed_from_a_scan(eye, white):
    krita, t = start(eye, on_one_layer(cat(white)))
    t.run("remove", {"what": "the cat", "box": CAT})
    assert (krita.work["Scan"].rgba < 235).any(-1).mean() < 0.0002


@layers
@pytest.mark.parametrize("white", [250, 255])
def test_it_gets_a_colour(eye, white, layers):
    krita, t = start(eye, cat(white, **layers))
    t.run("recolour", {"what": "the cat", "box": CAT, "colour": "#d04060"})
    was, now = krita.start["Fur"].rgba, krita.work["Fur"].rgba.astype(int)
    fur = (was[..., 3] == 255) & (was[..., 0] == white)
    assert (now[fur][:, 0] - now[fur][:, 1] > 100).mean() > 0.99
    was, now = scene.flat(krita.start), scene.flat(krita.work)
    assert now[was[..., 0] < 60][:, :3].max() < 90, "its lines stay black"


def test_it_gets_a_colour_in_a_scan(eye):
    krita, t = start(eye, on_one_layer(cat()))
    t.run("recolour", {"what": "the cat", "box": CAT, "colour": "#d04060"})
    now = krita.work["Scan"].rgba.astype(int)
    red = now[..., 0] - now[..., 1] > 100
    assert red[440:520, 470:530].all() and not red[:, :300].any() and not red[:90].any()


def test_two_dots_on_a_layer_of_their_own_come_along(eye):
    d = cat(200)
    for x in (463, 543):
        scene.fill(d.layer(f"Shine {x}"), scene.ring(x, 234, 3, 3), (255, 255, 255))
    krita, t = start(eye, d)
    t.run("move", {"what": "the cat", "box": CAT, "by": [-0.1, 0.05]})
    for x in krita.start.layers[1:]:
        assert (krita.work[x.name].rgba == shifted(x.rgba, -100, 40)).all(), x.name

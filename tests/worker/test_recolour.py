# SPDX-License-Identifier: GPL-3.0-or-later
"""Another colour for an object, with its light and shadow."""

import colorsys

import numpy as np
import pytest
from start import FLOWER, THERE, start, untouched

import scene
from kriter_worker.recolour import NewColour

PETALS = [0.23, 0.15, 0.56, 0.72]


def hsv(rgb):
    return np.array([colorsys.rgb_to_hsv(*(v / 255 for v in x)) for x in np.reshape(rgb, (-1, 3))])


def ball(colour, outline=scene.INK):
    """a ball with light and shadow and an outline, on one layer, and the box around it"""
    d = scene.Drawing(800, 600)
    d.layer("Paper").rgba[:] = 255
    p = d.layer("Ball")
    scene.fill(p, scene.ring(400, 300, 120, 120), (255, 255, 255))
    ys, xs = np.mgrid[:600, :800]
    light = (1.15 - np.hypot(xs - 360, ys - 260) / 260).clip(0.25, 1)
    p.rgba[..., :3] = (np.array(colour) * light[..., None]).round() * (p.rgba[..., 3:] > 0)
    if outline:
        scene.stroke(p, scene.ring(400, 300, 120, 120), 8, outline, closed=True)
    inside = np.hypot(xs - 400, ys - 300) < 110
    return d, [0.34, 0.285, 0.66, 0.715], inside


@pytest.mark.parametrize("line", [None, (12, 12, 14)])
@pytest.mark.parametrize("grey", [70, 71, 79, 80, 84, 89, 90, 100, 128, 200])
def test_something_grey(eye, grey, line):
    """what is neither light nor dark was taken for nothing, and then all of it became black"""
    d, box, _ = ball((grey, grey, grey), outline=None)
    d["Ball"].rgba[d["Ball"].rgba[..., 3] > 0, :3] = grey
    if line:
        scene.stroke(d["Ball"], scene.ring(400, 300, 120, 120), 8, line, closed=True)
    scene.fill(d["Ball"], scene.ring(400, 300, 22, 22), (240, 60, 60))
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#3060d0"})
    new = krita.work["Ball"].rgba
    assert (np.abs(new[330:380, 380:420, :3].astype(int) - (0x30, 0x60, 0xD0)) <= 2).all()
    assert (new[300, 400] == (240, 60, 60, 255)).all()
    if line and grey > 70:
        ink = (krita.start["Ball"].rgba == (*line, 255)).all(-1)
        assert np.abs(new[ink].astype(int) - (*line, 255)).max() < 4


def test_the_flower_becomes_blue_and_its_lines_stay(eye):
    krita, t = start(eye)
    said = t.run("recolour", {"what": "the petals", "box": FLOWER, "colour": "#3060d0"})
    old, new = (d["Colour"].rgba for d in (krita.start, krita.work))
    pink = (old == (242, 150, 178, 255)).all(-1)
    assert np.abs(np.median(new[pink], 0)[:3] - (0x30, 0x60, 0xD0)).max() < 40
    assert (new[..., 3] == old[..., 3]).all()
    assert untouched(krita, but="Colour")  # the lines are nearly black
    assert said == "recoloured the petals"


@pytest.mark.parametrize("colour", ["#2f6bd8", "#30c060", "#802020"])
def test_light_and_shadow_stay(eye, colour):
    d, box, inside = ball((220, 40, 40))
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": colour})
    want = hsv([int(colour[i : i + 2], 16) for i in (1, 3, 5)])[0]
    old, new = (hsv(x["Ball"].rgba[inside][::97, :3]) for x in (krita.start, krita.work))
    assert np.abs((new[:, 0] - want[0] + 0.5) % 1 - 0.5).max() < 0.03  # its hue
    assert np.median(new[:, 2]) == pytest.approx(want[2], abs=0.04)  # as light as asked for
    assert np.corrcoef(old[:, 2], new[:, 2])[0, 1] > 0.98
    line = (krita.start["Ball"].rgba == (*scene.INK, 255)).all(-1)
    assert (krita.work["Ball"].rgba[line] == krita.start["Ball"].rgba[line]).all()


def test_lines_and_shadows_on_other_layers_stay_darker(eye):
    """the object is one thing, over however many layers it is spread"""
    d, box, _ = ball((220, 40, 40), outline=None)
    d["Ball"].rgba[d["Ball"].rgba[..., 3] > 0, :3] = (220, 40, 40)
    shadow, lines = d.layer("Shadow"), d.layer("Lines")
    scene.fill(shadow, scene.ring(430, 340, 70, 60), (130, 20, 30))
    scene.stroke(lines, scene.ring(400, 300, 120, 120), 8, (66, 30, 40), closed=True)
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#e8b430"})
    ball_, shadow, lines = (
        np.median(krita.work[x].rgba[krita.work[x].rgba[..., 3] == 255], 0)[:3].max()
        for x in ("Ball", "Shadow", "Lines")
    )
    assert ball_ == pytest.approx(0xE8, abs=6)
    assert shadow / ball_ == pytest.approx(130 / 220, abs=0.03)
    assert lines / ball_ == pytest.approx(66 / 220, abs=0.03)


SHADE = (170, 150, 190)


@pytest.mark.parametrize("colour", [(220, 40, 40), (250, 250, 250)])
def test_a_shading_layer_stays(eye, colour):
    """it darkens whatever is below it, also the new colour"""
    d, box, inside = ball(colour, outline=None)
    d["Ball"].rgba[d["Ball"].rgba[..., 3] > 0, :3] = colour
    scene.fill(d.layer("Shade", blend="multiply"), scene.ring(430, 340, 70, 60), SHADE)
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#30a060"})
    assert untouched(krita, but="Ball")
    assert (krita.work["Ball"].rgba[inside] == (0x30, 0xA0, 0x60, 255)).all()


def test_colour_that_multiplies_a_sketch(eye):
    """here the same kind of layer holds the colour"""
    d, box, inside = ball((220, 40, 40))
    colour, lines = d["Ball"], d.layer("Lines")
    scene.stroke(lines, scene.ring(400, 300, 120, 120), 8, scene.INK, closed=True)
    colour.rgba[~inside] = 0
    colour.blend = "multiply"
    d.layers = [d["Paper"], lines, colour]
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#3060d0"})
    assert untouched(krita, but="Ball")
    assert hsv(krita.work["Ball"].rgba[300, 400, :3])[0][0] == pytest.approx(0.617, abs=0.03)


@pytest.mark.parametrize(
    ("body", "detail", "new"),
    [
        ((252, 250, 246), (240, 150, 160), "#e08020"),  # a white cat and its pink nose
        ((40, 40, 46), (240, 210, 60), "#805030"),  # a black cat and its yellow eye
        ((214, 60, 50), (150, 148, 146), "#3060d0"),  # a red car and its grey wheel
        ((214, 60, 50), (255, 255, 255), "#3060d0"),  # a red mushroom and its white dot
    ],
)
def test_what_most_of_it_is_changes(eye, body, detail, new):
    d, box, inside = ball(body)
    d["Ball"].rgba[inside, :3] = body
    scene.fill(d["Ball"], scene.ring(400, 300, 26, 26), detail)
    krita, t = start(eye, d)
    t.run("recolour", {"what": "it", "box": box, "colour": new})
    old, now = (x["Ball"].rgba for x in (krita.start, krita.work))
    for rgb, want in ((body, [int(new[i : i + 2], 16) for i in (1, 3, 5)]), (detail, detail)):
        at = (old[..., :3] == rgb).all(-1) & inside
        assert np.abs(now[at][:, :3].astype(int) - want).max() <= 2


def test_pale_and_strong_parts_change_together(eye):
    """a face and its red cheeks"""
    d, box, inside = ball((251, 232, 220))
    d["Ball"].rgba[inside, :3] = (251, 232, 220)
    scene.fill(d["Ball"], scene.ring(440, 330, 26, 26), (244, 170, 160))
    krita, t = start(eye, d)
    t.run("recolour", {"what": "face", "box": box, "colour": "#a8d8a0"})
    face, cheek = hsv(krita.work["Ball"].rgba[[300, 330], [340, 440], :3])
    assert face == pytest.approx(hsv((0xA8, 0xD8, 0xA0))[0], abs=0.02)
    assert cheek[0] == pytest.approx(face[0], abs=0.02) and cheek[1] > face[1]


def test_its_own_colour_changes_nothing(eye):
    d, box, _ = ball((220, 40, 40), outline=None)
    d["Ball"].rgba[d["Ball"].rgba[..., 3] > 0, :3] = (220, 40, 40)
    scene.fill(d["Ball"], scene.ring(430, 340, 60, 50), (132, 24, 24))
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#dc2828"})
    assert np.abs(krita.work["Ball"].rgba.astype(int) - krita.start["Ball"].rgba).max() <= 1


def test_locked_lines_that_stay_are_no_problem(eye):
    d = scene.read(scene.make("flower"))
    d["Lines"].locked = True
    krita, t = start(eye, d)
    t.run("recolour", {"what": "petals", "box": FLOWER, "colour": "#3060d0"})
    assert untouched(krita, but="Colour")
    d["Colour"].locked = True
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match="'Colour' is locked"):
        t.run("recolour", {"what": "petals", "box": FLOWER, "colour": "#3060d0"})
    assert untouched(krita)


def test_something_dark_that_gets_light_keeps_its_highlight(eye):
    d, box, inside = ball((40, 40, 120), outline=None)
    d["Ball"].rgba[inside, :3] = (40, 40, 120)
    scene.fill(d["Ball"], scene.ring(360, 260, 30, 30), (100, 100, 220))
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#e07050"})
    spot, rest = hsv(krita.work["Ball"].rgba[[260, 300], [360, 440], :3])
    assert rest == pytest.approx(hsv((0xE0, 0x70, 0x50))[0], abs=0.01)
    assert spot[0] == pytest.approx(rest[0], abs=0.01)  # the same hue
    assert spot[2] > rest[2] and spot[1] < rest[1] - 0.1  # lighter and paler


@pytest.mark.parametrize("grey", [255, 150])
def test_something_white_or_grey_gets_a_colour(eye, grey):
    d, box, inside = ball((grey, grey, grey))
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#e08020"})
    new = krita.work["Ball"].rgba
    middle = np.median(new[inside], 0)[:3]
    assert np.abs(middle - (0xE0, 0x80, 0x20)).max() < 12
    line = (krita.start["Ball"].rgba == (*scene.INK, 255)).all(-1)
    assert (new[line] == krita.start["Ball"].rgba[line]).all()


def test_something_black_gets_a_colour(eye):
    d, box, inside = ball((30, 30, 30), outline=None)
    krita, t = start(eye, d)
    t.run("recolour", {"what": "ball", "box": box, "colour": "#a02020"})
    assert np.abs(np.median(krita.work["Ball"].rgba[inside], 0)[:3] - (0xA0, 0x20, 0x20)).max() < 12


@pytest.mark.parametrize("ink", [(30, 30, 30), (34, 32, 40), (30, 34, 46), (48, 40, 36)])
def test_ink_with_soft_edges_gets_a_colour(ink):
    """in a scan its edges are a mixture of ink and paper, and black is often a bit blue or brown"""
    much = np.r_[np.linspace(0.5, 1, 250), np.ones(750)][:, None]
    rgb = (np.array(ink) * much + 255 * (1 - much)).round().astype(np.uint8)
    scan = np.dstack([rgb[None], np.full((1, 1000), 255, np.uint8)])
    all_of_it = np.ones((1, 1000), np.float32)
    new = NewColour([(scan, all_of_it)], np.array([192, 48, 48], np.float32)).on(scan, all_of_it)
    assert (np.abs(new[0, 300:, :3].astype(int) - (192, 48, 48)) < 6).all()


def test_only_the_bee_in_a_painting(eye):
    before, without = (scene.read(scene.make(x)) for x in ("meadow", "meadow-without"))
    krita, t = start(eye, before)
    t.run("recolour", {"what": "bee", "box": THERE, "colour": "#d02020"})
    old, new, right = (d.layers[0].rgba.astype(int) for d in (before, krita.work, without))
    far = ~(np.abs(old - right).max(-1) > 0)
    far[:, 4:] &= far[:, :-4]
    far[:, :-4] &= far[:, 4:]
    far[4:] &= far[:-4]
    far[:-4] &= far[4:]
    assert (new == old)[far].all()
    yellow = (old[..., :3] == (246, 196, 60)).all(-1)
    red = np.median(new[yellow], 0)[:3]
    assert red[0] > 180 and red[1] < 70 and red[2] < 70


@pytest.mark.parametrize("colour", ["blue", "#12", "#gggggg", ""])
def test_a_colour_has_a_form(eye, colour):
    krita, t = start(eye)
    with pytest.raises(ValueError, match="colour has to be like #3060d0"):
        t.run("recolour", {"what": "petals", "box": PETALS, "colour": colour})
    assert untouched(krita)

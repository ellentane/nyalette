# SPDX-License-Identifier: GPL-3.0-or-later
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage as ndi

import scene
from nyalette_worker import find


def paper():
    return scene.Drawing(400, 300).layer("Ink")


def alpha(layer):
    return layer.rgba[..., 3]


def inside(x, y, rx, ry, w=400, h=300):
    ys, xs = np.ogrid[:h, :w]
    return ((xs - x) / rx) ** 2 + ((ys - y) / ry) ** 2 < 1


def test_a_stroke_mostly_inside_is_taken_whole():
    ink = paper()
    scene.stroke(ink, [(120, 150), (280, 150)], 6)  # sticks out by 20 on both sides
    found, _ = find.strokes_of(alpha(ink), inside(200, 150, 65, 40), (110, 100, 290, 200))
    assert (found == (alpha(ink) > 0)).all()


def test_a_stroke_that_grazes_is_left():
    circle, near = paper(), paper()
    scene.stroke(circle, scene.ring(200, 150, 60, 60), 6, closed=True)
    scene.stroke(near, [(265, 20), (268, 150), (266, 280)], 6)
    both = np.maximum(alpha(circle), alpha(near))
    apart = np.where(alpha(near) > 0, 0, alpha(circle))
    assert find.strokes(both)[1] == 1, "they have to touch, or this proves nothing"
    # drawn on two layers: the circle is taken, and nothing of the line beside it
    outline = inside(200, 150, 62, 62)
    found, whole = find.strokes_of(alpha(circle), outline, (137, 87, 263, 213))
    assert (found == (alpha(circle) > 0)).all() and (whole == found).all()
    assert not find.strokes_of(alpha(near), outline, (137, 87, 263, 213))[0].any()
    # joined on one layer: all of the circle, and of the line only what lies right at the circle
    found, _ = find.strokes_of(both, outline, (137, 87, 263, 213))
    assert found[apart > 0].mean() > 0.99
    ys, _ = np.nonzero(found & (apart == 0) & (alpha(near) > 0))
    assert not len(ys) or (ys.min() > 100 and ys.max() < 200)


@pytest.mark.parametrize("length", [100, 190])
def test_an_outline_that_stands_on_a_long_line(length):
    ink = paper()
    scene.stroke(ink, scene.ring(200, 150, 60, 60), 6, closed=True)
    circle = alpha(ink) > 0
    scene.stroke(ink, [(200 - length, 212), (200 + length, 212)], 6)
    found, _ = find.strokes_of(alpha(ink), inside(200, 150, 62, 62), (137, 87, 263, 215))
    assert found[circle].mean() > 0.98
    assert not found[:, :150][212:].any() and not found[:, 250:][212:].any()


@pytest.mark.parametrize("y", [150, 205])
@pytest.mark.parametrize("sides", [1, 2])
def test_a_long_line_that_weighs_little(y, sides):
    """next to something painted a line is hardly anything. But it goes on far beyond the box, so it is
    something else"""
    ink = paper()
    scene.fill(ink, scene.ring(200, 150, 60, 60), (200, 60, 50))
    feeler = paper()
    scene.stroke(feeler, [(200, 95), (215, 80), (225, 74)], 4)  # sticks out of the box, but not far
    ball = np.maximum(alpha(ink), alpha(feeler)) > 0
    scene.stroke(ink, [(10 if sides == 2 else 200, y), (390, y)], 6, taper=False)
    line = np.maximum(alpha(ink), alpha(feeler))
    outline, box = inside(200, 150, 60, 60), (140, 90, 260, 210)
    assert (line * outline).sum() > 0.8 * line.sum() and find.strokes(line)[1] == 1
    found, whole = find.strokes_of(line, outline, box)
    assert found[ball].all()
    assert not found[:, :135].any() and not found[:, 265:].any()
    assert not whole.any(), "it is joined to something else"


@pytest.mark.parametrize("ends", [(0, 400), (0, 200), (200, 400)])
def test_the_ground_of_the_whole_page(ends):
    """below something large it doesn't go on far beyond the box, but it leaves the picture there"""
    ink, ball = paper(), paper()
    for layer in (ink, ball):
        scene.fill(layer, scene.ring(200, 140, 170, 120), (200, 60, 50))
    scene.stroke(ink, [(ends[0], 256), (ends[1], 256)], 6, taper=False)
    found, _ = find.strokes_of(alpha(ink), inside(200, 140, 170, 120), (30, 20, 370, 260))
    assert found[alpha(ball) > 0].all()
    assert not found[:, :25].any() and not found[:, 375:].any()


@pytest.mark.parametrize("wide", [3, 6, 12])
def test_a_hair_of_the_edge_that_hangs_on_a_line(wide):
    """the outline is a little too tight. What it misses of the edge isn't a piece of its own, because a line
    that stays holds it"""
    ink, ball, line = paper(), paper(), paper()
    for layer in (ink, ball):
        scene.stroke(layer, scene.ring(200, 150, 60, 60), 7, closed=True)
    for layer in (ink, line):
        scene.stroke(layer, [(10, 170), (150, 170)], wide, taper=False)
        scene.stroke(layer, [(250, 170), (390, 170)], wide, taper=False)
    found, _ = find.strokes_of(alpha(ink), inside(200, 150, 61.5, 61.5), (136, 86, 264, 214))
    beside = ndi.binary_dilation(alpha(line) > 0, iterations=2)
    assert not ((alpha(ink) > 0) & ~found & ~beside).any(), "there is a hair"
    assert not found[:, :130].any() and not found[:, 270:].any()


@pytest.mark.parametrize("tight", [0, 2])
def test_a_whisker_that_reaches_the_edge_of_the_picture(tight):
    """its box ends there too, or nearly, so it doesn't go on to somewhere else like the ground"""
    ink = paper()
    scene.fill(ink, scene.ring(70, 150, 55, 50), (200, 150, 100))
    scene.stroke(ink, [(30, 150), (0, 140)], 3, taper=False)
    found, whole = find.strokes_of(alpha(ink), inside(70, 150, 55, 50), (tight, 100, 125, 200))
    assert (found == (alpha(ink) > 0)).all() and whole.any()


def test_thin_parts_that_the_outline_misses():
    """what is joined to other things is cut at the outline. But whiskers are thin and end inside the box, and
    the keyhole of a lock is inside of the outline, so they are its own. A ball that lies on it isn't"""
    own, rest = paper(), paper()
    scene.fill(own, scene.ring(200, 150, 60, 50), (200, 150, 100))
    for y in (130, 145, 160):
        scene.stroke(own, [(190, 150), (125, y)], 2)
        scene.stroke(own, [(210, 150), (275, y)], 2)
    scene.fill(own, scene.ring(200, 165, 9, 9), (20, 20, 20))
    scene.stroke(rest, [(0, 210), (200, 210), (400, 210)], 26, taper=False)
    scene.stroke(rest, [(262, 200), (240, 100), (236, 20)], 2)  # a blade of grass in front of it
    scene.stroke(rest, [(200, 200), (240, 205), (262, 200)], 6)
    scene.stroke(rest, scene.ring(149, 113, 11, 11), 2, closed=True)
    ink = np.maximum(alpha(own), alpha(rest))
    outline = inside(200, 150, 60, 50) & ~inside(200, 165, 10, 10)
    found, whole = find.strokes_of(ink, outline, (125, 100, 275, 200))
    assert found[(alpha(own) > 0) & (alpha(rest) == 0)].mean() > 0.99
    left = ~found & (ink > 0)
    assert (
        left[:90, 200:].any()
        and left[205:].any()
        and left[101:112, 137:149][alpha(rest)[101:112, 137:149] > 0].all()
    )
    assert not whole.any()


@pytest.mark.parametrize("joined", [False, True])
def test_the_ground_below_something_wide(joined):
    """it runs along all of its lower edge, and still it isn't a part of it"""
    ground, body = paper(), np.zeros((300, 400), bool)
    body[138:183, 138:263] = True
    scene.stroke(ground, [(2, 184), (200, 183), (398, 184)], 5, taper=False)
    if joined:
        for ends in ([(140, 182), (140, 140)], [(140, 140), (260, 140)], [(260, 140), (260, 182)]):
            scene.stroke(ground, ends, 5, taper=False)
    found, _ = find.strokes_of(alpha(ground), body, (138, 138, 262, 184))
    if not joined:
        assert not found.any()
    else:
        above = np.s_[:175]
        assert found[above][alpha(ground)[above] > 0].mean() > 0.98, "its own line is taken"
        assert not found[:, :130].any() and not found[:, 270:].any(), "the ground beside it isn't"


def coloured(*parts):
    """a picture with a shape in each of these colours, and the shapes"""
    rgb, shapes = np.full((600, 800, 3), 255, np.uint8), []
    for (left, top, right, bottom), colour in parts:
        shapes.append(np.zeros((600, 800), bool))
        shapes[-1][top:bottom, left:right] = True
        rgb[shapes[-1]] = colour
    return rgb, shapes


def test_what_reaches_beyond_the_best_suggestion():
    rgb, (roof, walls) = coloured(
        ((200, 150, 600, 300), (190, 60, 50)), ((240, 300, 560, 500), (255, 255, 255))
    )
    small = np.zeros_like(roof)
    found = find.reaching(rgb, np.stack([roof, roof | walls, small]), (200, 150, 600, 500))
    assert (found == (roof | walls)).mean() > 0.99


def test_what_lies_in_front_does_not_keep_the_rest_away():
    """a large stone in front of a fish's white tail, of which it is known that it is another thing"""
    rgb, (body, tail, stone) = coloured(
        ((200, 150, 500, 450), (240, 130, 50)),
        ((500, 200, 640, 400), (255, 255, 255)),
        ((512, 212, 628, 388), (90, 90, 95)),
    )
    outlines, box = np.stack([body, body | tail, body]), (200, 150, 640, 450)
    assert (find.reaching(rgb, outlines, box) == body).all()
    assert (find.reaching(rgb, outlines, box, stone) == (body | tail)).mean() > 0.99


def test_specks_do_not_make_a_roof_a_whole_house():
    """the best suggestion is the roof and a few dots of the lines below it, down to the ground"""
    rgb, (roof, walls) = coloured(
        ((200, 150, 600, 300), (190, 60, 50)), ((240, 300, 560, 500), (255, 255, 255))
    )
    specks = roof.copy()
    specks[300:500:20, 240:243] = specks[497:500, 240:560:16] = True
    found = find.reaching(rgb, np.stack([specks, specks | walls, roof]), (200, 150, 600, 500))
    assert (found == (roof | walls)).mean() > 0.99


def test_another_colour_is_another_thing():
    """the brim of a hat, and a ball that lies in front of it"""
    hat = (200, 150, 600, 450), (240, 120, 60)
    rgb, (hat, brim) = coloured(hat, ((200, 450, 600, 500), (250, 245, 235)))
    rgb[~hat & ~brim] = (214, 234, 224)
    found = find.reaching(rgb, np.stack([hat, hat | brim, hat]), (200, 150, 600, 456))
    assert (found == hat).all()
    ball = np.zeros_like(hat)
    ball[250:320, 300:380] = True
    rgb[ball] = 255
    found = find.reaching(rgb, np.stack([hat & ~ball, hat, hat]), (200, 150, 600, 450))
    assert (found == (hat & ~ball)).all()


def test_a_bit_more_along_the_whole_edge_is_nothing():
    rgb, (body,) = coloured(((200, 150, 600, 450), (190, 60, 50)))
    more = find.wider(body, 4)
    assert (find.reaching(rgb, np.stack([body, more, more]), (197, 147, 603, 453)) == body).all()


def test_a_separate_piece_in_the_box_belongs_to_it():
    ink = paper()
    scene.stroke(ink, scene.ring(200, 150, 50, 50), 6, closed=True)
    scene.fill(ink, scene.ring(270, 110, 14, 9), (90, 160, 80))
    scene.stroke(ink, [(330, 60), (380, 240)], 6)
    part_of_the_leaf = inside(270, 110, 14, 9) & inside(255, 110, 11, 30)  # about a third
    outline = inside(200, 150, 53, 53) | part_of_the_leaf
    found, _ = find.strokes_of(alpha(ink), outline, (146, 95, 286, 206))
    left = alpha(ink)[:, :300] > 0
    assert (found[:, :300] == left).all()
    assert not found[:, 300:].any()


def dab(x, y, wide):
    """what a soft brush leaves: solid in the middle, and next to nothing far out"""
    ys, xs = np.mgrid[:300, :400]
    return np.exp(-((xs - x) ** 2 + (ys - y) ** 2) / (2 * wide**2)) * 255


@pytest.mark.parametrize("wide", [12, 25, 40])
def test_a_soft_brush_leaves_no_ring(wide):
    """what is far out was taken for a stroke of its own"""
    ink, r = dab(200, 150, wide).astype(np.uint8), 1.8 * wide  # there the model sees its edge
    found, whole = find.strokes_of(ink, inside(200, 150, r, r), (200 - r, 150 - r, 200 + r, 150 + r))
    assert found[ink > 0].all() and whole[ink > 0].all()


@pytest.mark.parametrize("other", ["a light line", "a wash", "another dab", "a glow of something else"])
def test_what_is_faint_around_it_and_not_its_edge_stays(other):
    ys, xs = np.mgrid[:300, :400]
    ball, faint = inside(150, 150, 50, 50) * 255.0, np.zeros((300, 400))
    if other == "a light line":  # it ends as strong as it is
        faint[148:152, 201:240] = 50
    if other == "a wash":  # over most of the page
        faint = (28 - np.hypot((xs - 200) / 7, (ys - 150) / 5)).clip(0, 25)
    if other == "another dab":  # small, so that it doesn't reach far either
        faint = dab(226, 150, 9)
    if other == "a glow of something else":
        faint = np.maximum(dab(300, 150, 40) * 0.2, inside(300, 150, 12, 12) * 255)
    ink = np.maximum(ball, faint).astype(np.uint8)
    found, _ = find.strokes_of(ink, inside(150, 150, 51, 51), (99, 99, 201, 201))
    left = (ink > 0) & ~find.wider(inside(150, 150, 50, 50), find.FAR + 2)
    assert left.sum() > 60
    assert not found[left].any()


@pytest.mark.parametrize("seed", range(5))
def test_faint_ink_goes_with_the_nearest_stroke(seed):
    r = np.random.default_rng(seed)
    a = np.where(r.random((60, 70)) < 0.02, 255, np.where(r.random((60, 70)) < 0.5, 9, 0)).astype(np.uint8)
    number, count = find.strokes(a)
    assert (number > 0).sum() == (a > 0).sum()
    ys, xs = np.nonzero(a == 255)
    apart = (np.arange(60)[:, None, None] - ys) ** 2 + (np.arange(70)[None, :, None] - xs) ** 2
    nearest = apart.min(-1)
    for i in np.unique(number[a == 255]):
        mine = (number == i) & (a == 9)
        to_mine = apart[..., number[ys, xs] == i].min(-1)
        assert (to_mine[mine] == nearest[mine]).all()
    far = (a == 9) & (nearest > 36)
    assert not np.isin(number[far], number[a == 255]).any()
    assert number.max() == count


def test_thousands_of_strokes_take_no_time():
    """a sketch has that many, and each is looked at, most of them only once"""
    ink = scene.Drawing(1600, 1200).layer("Ink")
    r = np.random.default_rng(4)
    for x, y in r.integers([20, 20], [1540, 1160], (3000, 2)):
        ink.rgba[y : y + 3, x : x + 24] = (30, 30, 40, 255)
    circle = scene.Drawing(1600, 1200).layer("Circle")
    scene.stroke(circle, scene.ring(800, 600, 200, 200), 6, closed=True)
    both = np.maximum(alpha(ink), alpha(circle))
    start = time.perf_counter()
    found, whole = find.strokes_of(both, inside(800, 600, 203, 203, 1600, 1200), (597, 397, 1003, 803))
    assert time.perf_counter() - start < 3
    assert found[alpha(circle) > 0].all()
    assert (whole <= found).all() and not found[:300].any()


@pytest.mark.parametrize("turn", range(4))
def test_lines_that_the_edge_cuts_off(turn):
    """they are closed there, if it is clear what is inside"""
    h, w = 300, 400

    def drawn(*lines, wide=5):
        layer = scene.Drawing(w, h).layer("Ink")
        for x in lines:
            scene.stroke(layer, x, wide, taper=False)
        return np.rot90(alpha(layer) > 0, turn)

    y, x = np.mgrid[:h, :w]
    head, corner = (np.rot90(np.hypot(x - cx, y - cy) < 100, turn) for cx, cy in ((0, 150), (10, 20)))
    for cut_off, right in (((0, 150), head), ((10, 20), corner)):
        found = find.filled_in(drawn([*scene.ring(*cut_off, 100, 100), (cut_off[0] + 100, cut_off[1])]))
        assert found[right].all() and find.wider(right, 5)[found].all()
    hill = drawn([(-20, 200), (200, 80), (420, 210)])
    legs = drawn([(100, 320), (120, 80), (280, 80), (300, 320)], [(170, 320), (200, 120), (230, 320)])
    arch = drawn(scene.ring(200, 300, 150, 200), wide=50)
    for open in (hill, legs, arch):
        assert (find.filled_in(open) == open).all()


def test_nothing_drawn():
    empty = np.zeros((300, 400), np.uint8)
    for ink, outline in ((empty, inside(200, 150, 50, 50)), (empty + 9, np.zeros((300, 400), bool))):
        assert not np.any(find.strokes_of(ink, outline, (150, 100, 250, 200)))


def test_where_the_object_is_painted():
    outline = inside(200, 150, 50, 50)
    paper = np.full((300, 400, 4), 255, np.uint8)
    assert find.painted_into(paper, outline) is None  # the background goes on behind it
    ball = paper.copy()
    ball[outline, :3] = (200, 40, 30)
    assert find.painted_into(ball, outline) is True
    ball[~find.wider(outline, 2)] = 0
    assert find.painted_into(ball, outline) is False
    assert find.painted_into(np.zeros_like(paper), outline) is None


def test_something_that_fills_the_whole_picture():
    """there is nothing around it that it could be a part of"""
    everything, page = np.ones((300, 400), bool), np.full((300, 400, 4), 255, np.uint8)
    assert find.painted_into(page, everything) is None, "empty paper"
    page[:150, :, :3] = 90
    assert find.painted_into(page, everything) is False
    page[..., 3] = 0
    assert find.painted_into(page, everything) is None


@pytest.mark.parametrize("wide", [0.2, 0.3, 0.36])
def test_grain_lies_over_a_thing_however_large_it_is(wide):
    """beside a large one there is no room to look how many edges there are elsewhere"""
    y, x = np.ogrid[:560, :780]
    outline = np.hypot(x - 390, y - 280) < wide * 560
    grain = np.zeros((560, 780, 4), np.uint8)
    grain[..., 3] = np.random.default_rng(1).integers(4, 22, (560, 780))
    assert find.lies_over(grain, outline)
    thing = np.full((560, 780, 4), (200, 210, 220, 255), np.uint8)
    thing[outline, :3] = 190, 70, 60
    assert not find.lies_over(thing, outline)


def test_an_edge_along_the_outline():
    d = scene.Drawing(800, 600)
    ball, ground, noise = d.layer("Ball"), d.layer("Ground"), d.layer("Noise")
    scene.fill(ball, scene.ring(400, 300, 60, 60), (200, 40, 30))
    scene.stroke(ground, [(0, 310), (800, 290)], 5)
    noise.rgba[:] = 255
    noise.rgba[..., :3] = np.random.default_rng(1).integers(0, 255, (60, 80, 3)).repeat(10, 0).repeat(10, 1)
    outline = inside(400, 300, 60, 60, 800, 600)
    assert find.has_edge(ball.rgba, outline) is True
    assert find.has_edge(ground.rgba, outline) is False
    assert find.has_edge(noise.rgba, outline) is None, "the edges are everywhere"
    noise.rgba[outline] = ball.rgba[outline]
    assert find.has_edge(noise.rgba, outline) is None


def test_the_same_outline():
    ball = inside(200, 150, 60, 60)
    assert find.alike(ball, ball) == 1
    assert find.alike(ball, inside(201, 149, 61, 60)) > 0.9
    assert find.alike(ball, ball & ~inside(200, 150, 50, 50)) > 0.9, "only its line"
    box = np.zeros((300, 400), bool)
    box[90:210, 140:260] = True
    assert find.alike(ball, box) < 0.6
    assert find.alike(ball, np.zeros((300, 400), bool)) == 0


def test_the_model_sees_a_bee(real_eye):
    d = scene.read(scene.make("flower"))
    rgb = scene.flat(d)[..., :3]
    bee = d["Bee"].rgba[..., 3] > 0
    ys, xs = np.nonzero(bee)
    outline, *_ = real_eye.outlines(rgb, (xs.min() - 4, ys.min() - 4, xs.max() + 4, ys.max() + 4))
    assert (outline & bee).sum() / (outline | bee).sum() > 0.85


LOOK = """
import numpy as np
from nyalette_worker.find import Eye
def used():
    lines = open("/proc/self/status").read().splitlines()
    return int(next(x for x in lines if x.startswith("VmRSS")).split()[1]) // 1024
before, eye = used(), Eye()
eye.outlines(np.zeros((600, 800, 3), np.uint8), [100, 100, 300, 300])
print(used() - before)
"""


def test_it_gives_memory_back(real_eye):
    around = {**os.environ, "PYTHONPATH": str(Path(find.__file__).parents[1])}
    r = subprocess.run([sys.executable, "-c", LOOK], env=around, capture_output=True, text=True, check=True)
    assert int(r.stdout) < 700  # megabytes, for as long as Krita is open

# SPDX-License-Identifier: GPL-3.0-or-later
"""Things that are only drawn with lines, and white ones on white paper. In the picture there is nothing but
the lines, and so the model outlines nothing else. What lies inside belongs to them all the same, unless the
language model says that it doesn't."""

import itertools
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage as ndi
from start import shifted, start

import scene
from nyalette_worker.find import wider

CAT, FACE = [0.3, 0.08, 0.7, 0.8], [0.25, 0.1, 0.75, 0.9]
GLASSES, EYES = [0.33, 0.34, 0.67, 0.52], [[0.4, 0.4, 0.44, 0.465], [0.56, 0.4, 0.6, 0.465]]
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


@pytest.mark.parametrize("size", [0.7, 1, 1.3])
def test_a_white_tail_on_a_coloured_fish(eye, size):
    """with something beside it the best outline ends where the colour does"""
    d = paper()
    body, tail, eyes, beside = (d.layer(x) for x in ("Body", "Tail", "Eye", "Beside"))

    def at(points):
        return [(480 + size * x, 400 + size * y) for x, y in points]

    scene.fill(body, at(scene.ring(0, 0, 170, 95)), (240, 176, 96))
    scene.stroke(body, at(scene.ring(0, 0, 170, 95)), 3, closed=True)
    corners = [(165, 0), (250, -80), (232, 0), (250, 80), (165, 0)]
    for side in itertools.pairwise(corners):
        scene.stroke(tail, at(side), 3, taper=False)
    scene.fill(eyes, at(scene.ring(-110, -25, 12, 12)), LINE)
    scene.stroke(beside, at([(-900, 96), (0, 98), (900, 95)]), 3, taper=False)
    scene.stroke(beside, at(scene.ring(296, 40, 55, 55)), 3, closed=True)
    krita, t = start(eye, d)
    (left, top), (right, bottom) = at([(-176, -100), (256, 100)])
    box = [left / 1000, top / 800, right / 1000, bottom / 800]
    t.run("move", {"what": "the fish", "box": box, "by": [-0.05, 0.05]})
    for name in ("Body", "Tail", "Eye"):
        assert (krita.work[name].rgba == shifted(krita.start[name].rgba, -50, 40)).all(), name
    assert (krita.work["Beside"].rgba == krita.start["Beside"].rgba).all()


def face(skin, name):
    """a face with glasses, which lie on a layer of their own or on that of the lines"""
    d = paper()
    head = scene.ring(500, 400, 230, 300)
    scene.fill(d.layer("Skin"), head, skin)
    lines = d.layer("Lines")
    scene.stroke(lines, head, 6, closed=True, taper=False)
    for x in (420, 580):
        scene.fill(lines, scene.ring(x, 345, 14, 20), LINE)
    bare = {x.name: x.rgba.copy() for x in d.layers}
    on = d.layer(name) if name == "Glasses" else lines
    for x in (420, 580):
        scene.stroke(on, scene.ring(x, 345, 66, 52), 9, closed=True, taper=False)
    scene.stroke(on, [(486, 345), (514, 345)], 9, taper=False)
    return d, bare


skins = pytest.mark.parametrize("skin", [(255, 255, 255), (255, 224, 200)], ids=["white", "pink"])


@skins
@pytest.mark.parametrize("name", ["Lines", "Glasses"])
def test_eyes_behind_glasses_stay(eye, name, skin):
    d, bare = face(skin, name)
    krita, t = start(eye, d)
    t.run("remove", {"what": "the glasses", "box": GLASSES, "without": EYES})
    for x, rgba in bare.items():
        assert (krita.work[x].rgba != rgba).any(-1).mean() < 0.0005
    assert t.left == []


@pytest.mark.parametrize("above", [False, True])
def test_coloured_glass_goes_as_a_whole(eye, above):
    """the eyes lie on another layer, so there is no hole for them in the glass"""
    d = paper()
    head = scene.ring(500, 400, 230, 300)
    scene.fill(d.layer("Skin"), head, (255, 224, 200))
    names = ["Eyes", "Glasses"] if above else ["Glasses", "Eyes"]
    for name in names:
        d.layer(name)
    for x in (420, 580):
        scene.fill(d["Eyes"], scene.ring(x, 345, 14, 20), LINE)
        scene.fill(d["Glasses"], scene.ring(x, 345, 66, 52), (120, 170, 220))
        scene.stroke(d["Glasses"], scene.ring(x, 345, 66, 52), 9, closed=True, taper=False)
    scene.stroke(d["Glasses"], [(486, 345), (514, 345)], 9, taper=False)
    if above:
        d["Glasses"].opacity = 0.5
    krita, t = start(eye, d)
    t.run("remove", {"what": "the glasses", "box": GLASSES, "without": EYES})
    assert not krita.work["Glasses"].rgba.any()
    assert (krita.work["Eyes"].rgba == krita.start["Eyes"].rgba).all()
    assert (krita.work["Skin"].rgba == krita.start["Skin"].rgba).all()


@skins
def test_eyes_behind_glasses_stay_in_a_scan(eye, skin):
    d, _ = face(skin, "Glasses")
    was = scene.flat(d)
    krita, t = start(eye, on_one_layer(d))
    t.run("remove", {"what": "the glasses", "box": GLASSES, "without": EYES})
    now = krita.work["Scan"].rgba
    eyes = scene.Drawing(d.w, d.h).layer("Eyes")
    for x in (420, 580):
        scene.fill(eyes, scene.ring(x, 345, 13, 19), LINE)
    assert (now == was)[eyes.rgba[..., 3] == 255].all()
    ring = d["Glasses"].rgba[..., 3] > 0
    assert (now[ring][:, 0] < 150).mean() < 0.01
    assert t.left == []


def test_a_picture_stays_in_its_frame(eye):
    d = paper()
    picture, frame = d.layer("Picture"), d.layer("Frame")
    picture.rgba[250:550, 300:700] = (90, 150, 220, 255)
    scene.fill(picture, scene.ring(430, 420, 60, 60), (240, 200, 60))
    corners = [(290, 240), (710, 240), (710, 560), (290, 560)]
    for side in zip(corners, [*corners[1:], corners[0]], strict=True):
        scene.stroke(frame, side, 22, (120, 80, 40))
    krita, t = start(eye, d)
    inside = [[0.305, 0.32, 0.695, 0.68]]
    t.run(
        "recolour",
        {"what": "the frame", "box": [0.275, 0.28, 0.725, 0.72], "without": inside, "colour": "#c03030"},
    )
    assert (krita.work["Picture"].rgba == krita.start["Picture"].rgba).all()
    now = krita.work["Frame"].rgba.astype(int)
    solid = now[..., 3] == 255
    assert (now[solid][:, 0] - now[solid][:, 1] > 60).mean() > 0.99


def test_not_all_of_it_can_be_something_else(eye):
    _, t = start(eye, cat())
    with pytest.raises(ValueError, match="without names all of it"):
        t.run("remove", {"what": "the cat", "box": CAT, "without": [[0.2, 0.02, 0.8, 0.9]]})


def through(**more):
    return {"what": "the glasses", "box": GLASSES, "without": EYES, "see_through": True} | more


def rims(width=9):
    ink = scene.Drawing(1000, 800).layer("Rims")
    for x in (420, 580):
        scene.stroke(ink, scene.ring(x, 345, 66, 52), width, closed=True, taper=False)
    scene.stroke(ink, [(486, 345), (514, 345)], width, taper=False)
    return ink.rgba[..., 3] > 0


@pytest.fixture
def portrait():
    """a face with light and shadow and the grain of a canvas, all in one layer, without its glasses and
    with them"""
    d, _ = face((255, 224, 200), "Glasses")
    ys, xs = np.mgrid[:800, :1000]
    light = 0.62 + 0.38 * np.cos((xs - 400) / 330) * np.cos((ys - 330) / 420)
    grain = ndi.gaussian_filter(np.random.default_rng(1).normal(0, 9, (800, 1000)), 1)
    d["Glasses"].visible = False
    bare = (scene.flat(d)[..., :3] * light[..., None] + grain[..., None]).clip(0, 255).astype(np.uint8)
    glasses = d["Glasses"].rgba
    there = glasses[..., 3:] / 255
    return bare, (bare * (1 - there) + glasses[..., :3] * there).round().astype(np.uint8)


def painting(rgb):
    d = scene.Drawing(rgb.shape[1], rgb.shape[0])
    d.layer("Painting").rgba[:] = np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])
    return d


def test_only_the_rims_leave_a_painting(eye, portrait):
    bare, with_glasses = portrait
    krita, t = start(eye, painting(with_glasses))
    t.run("remove", through())
    now = krita.work["Painting"].rgba[..., :3]
    far = ~wider(rims(), 7)
    assert (now == with_glasses)[far].all(), "the face behind them is as it was"
    assert np.abs(now.astype(int) - bare).max(-1)[~far].mean() < 9, "and the skin goes on where they were"
    assert t.left == []


def test_the_rims_move_and_the_face_stays(eye, portrait):
    _, with_glasses = portrait
    krita, t = start(eye, painting(with_glasses))
    t.run("move", through(by=[0, -0.15]))
    now = krita.work["Painting"].rgba[..., :3].astype(int)
    there = shifted(rims(5), 0, -120)
    assert now[there].max() < 90, "they are there now"
    far = ~wider(rims(), 7) & ~wider(shifted(rims(), 0, -120), 3)
    assert (now == with_glasses)[far].all()


@pytest.mark.parametrize("tool", ["recolour", "remove"])
def test_only_the_lines_of_a_frame(eye, tool):
    """on white paper, with a flower in it that nobody names"""
    d = paper()
    flower, frame = d.layer("Flower"), d.layer("Frame")
    for a in np.linspace(0, 2 * np.pi, 6)[:-1]:
        scene.stroke(flower, scene.ring(500 + 34 * np.cos(a), 380 + 34 * np.sin(a), 20, 20), 4, closed=True)
    corners = [(290, 240), (710, 240), (710, 560), (290, 560), (290, 240)]
    for side in itertools.pairwise(corners):
        scene.stroke(frame, side, 6, taper=False)
    krita, t = start(eye, on_one_layer(d))
    args = {"what": "the frame", "box": [0.286, 0.295, 0.714, 0.705], "see_through": True}
    t.run(tool, args | ({"colour": "#c03030"} if tool == "recolour" else {}))
    now, was = (k["Scan"].rgba[..., :3].astype(int) for k in (krita.work, krita.start))
    solid = frame.rgba[..., 3] == 255
    if tool == "recolour":
        assert (np.abs(now[solid] - (0xC0, 0x30, 0x30)).max(-1) < 40).mean() > 0.98
    else:
        assert now[solid].min() > 235
    assert (now == was)[~wider(solid, 5)].all()


def test_what_has_no_lines_is_taken_as_a_whole(eye):
    """the model says that you see through it, but it is just a soft spot"""
    d = scene.Drawing(1000, 800)
    ys, xs = np.mgrid[:800, :1000]
    there = np.exp(-(((xs - 500) / 90) ** 2 + ((ys - 400) / 90) ** 2) * 2)[..., None]
    d.layer("Scan").rgba[:] = 255
    d["Scan"].rgba[..., :3] = 255 - there * (30, 90, 160)
    krita, t = start(eye, d)
    t.run("remove", {"what": "the spot", "box": [0.4, 0.38, 0.6, 0.62], "see_through": True})
    assert krita.work["Scan"].rgba[400, 500, :3].min() > 215


def straight(*corners):
    """so many points along the sides that the curve through them keeps the corners"""
    return np.concatenate([np.linspace(a, b, 40, endpoint=False) for a, b in itertools.pairwise(corners)])


ROOF = [(290, 370), (500, 210), (710, 370), (290, 370)]
WALLS = [(330, 370), (330, 600), (670, 600), (670, 370), (330, 370)]


@pytest.mark.parametrize("size, width, x, y", [(0.45, 3, 497, 388), (1, 7, 494, 374), (1.2, 5, 480, 400)])
def test_a_house_with_only_a_coloured_roof(eye, size, width, x, y):
    """the walls are as white as the paper, and what is outlined with the roof is just some of their lines"""
    d = scene.Drawing(1000, 800)
    d.layer("Paper").rgba[:] = 255
    house, rest = d.layer("House"), d.layer("Rest")
    roof = [(-190, -40), (0, -180), (190, -40), (-190, -40)]
    windows = [[(c - 30, 0), (c + 30, 0), (c + 30, 55), (c - 30, 55), (c - 30, 0)] for c in (-95, 95)]
    walls, door = (
        [(-150, -40), (-150, 160), (150, 160), (150, -40)],
        [(-30, 160), (-30, 50), (30, 50), (30, 160)],
    )
    chimney = [(80, -122), (80, -180), (115, -180), (115, -96)]

    def at(*corners):
        return straight(*np.add(np.multiply(corners, size), (x, y)))

    scene.fill(house, at(*roof), (240, 176, 96))
    for line in (roof, *windows):
        scene.stroke(house, at(*line), width, colour=(30, 30, 30), closed=True)
    for line in (walls, door, chimney, [(-95, 0), (-95, 55)], [(95, 0), (95, 55)]):
        scene.stroke(house, at(*line), width, colour=(30, 30, 30))
    scene.stroke(rest, at((-900, 162), (0, 164), (900, 161)), width, colour=(30, 30, 30))
    scene.stroke(rest, scene.ring(x + 234 * size, y + 106 * size, 55 * size, 55 * size), width, closed=True)
    _, t = start(eye, on_one_layer(d))
    (left, top), (right, bottom) = np.add(np.multiply([(-191, -185), (188, 164)], size), (x, y))
    found = t.find([left / 1000, top / 800, right / 1000, bottom / 800])
    ink = (house.rgba[..., :3].max(-1) < 60) & (house.rgba[..., 3] > 128)
    assert (ink & found.masks[t.d.known("Scan")]).sum() > 0.9 * ink.sum()


@pytest.fixture
def behind_a_ball():
    """a house with a red roof and white walls, and a yellow ball in front of it, once on one layer and once
    without the house"""
    d = scene.Drawing(1000, 800)
    d.layer("Paper").rgba[:] = 255
    house, ball = d.layer("House"), d.layer("Ball")
    scene.fill(house, straight(*ROOF), (205, 90, 70))
    for part in (ROOF, WALLS):
        scene.stroke(house, straight(*part), 5, closed=True)
    scene.fill(ball, scene.ring(590, 520, 62, 62), (240, 200, 60))
    scene.stroke(ball, scene.ring(590, 520, 62, 62), 5, closed=True)
    whole = on_one_layer(d)
    house.visible = False
    return whole, scene.flat(d)[..., :3].astype(int), ball.rgba[..., 3] > 0


def test_a_ball_in_front_of_a_house_stays(eye, behind_a_ball):
    d, bare, ball = behind_a_ball
    krita, t = start(eye, d)
    there = {"box": [0.288, 0.26, 0.712, 0.755], "without": [[0.527, 0.57, 0.654, 0.73]]}
    t.run("remove", {"what": "the house"} | there)
    off = np.abs(krita.work["Scan"].rgba[..., :3].astype(int) - bare).max(-1)
    assert off[~wider(~ball, 2)].max() == 0, "the ball is as it was"
    assert (off[~wider(ball, 14)] > 30).sum() < 60, "the walls are gone as well as the roof"
    assert (off[wider(ball, 14) & ~wider(ball, 2)] > 30).sum() < 60, "and nothing of the ball is smeared"


def test_a_strip_of_sky_that_was_named_keeps_no_mast(eye):
    """Beside the mast of this boat there is a bit of sky on both sides, before the sails begin. Whoever names
    those as things that stay means the sky, but the eye sees nothing in there except for the mast"""
    d = scene.read(Path(__file__).parents[2] / "docs/examples/lighthouse.ora")
    half = scene.Drawing(d.w // 2, d.h // 2)
    half.layer("Scan").rgba[:] = scene.flat(d)[::2, ::2]
    boat = {"what": "the boat", "box": [0.311, 0.149, 0.596, 0.629]}
    results = []
    for strips in [], [[0.4405, 0.2, 0.4445, 0.535], [0.4515, 0.2, 0.455, 0.53]]:
        krita, t = start(eye, half)
        t.run("remove", boat | {"without": strips})
        results.append(krita.work["Scan"].rgba[..., :3].astype(int))
    mast = np.s_[180:410, 485:503]
    assert (results[0][mast].max(-1) > 110).mean() > 0.99, "it is dark, and the sky isn't"
    assert (results[0] == results[1]).all()


@pytest.mark.parametrize("see_through", [False, True])
def test_what_is_joined_with_the_lines_stays_whole(eye, see_through):
    """a car in lines, with a ball in front of its wheel: they are outlined as one"""
    d = scene.Drawing(1000, 800)
    d.layer("Paper").rgba[:] = 255
    d["Paper"].rgba[..., :3] = (214, 228, 240)
    car, ball = d.layer("Car"), d.layer("Ball")
    body = [(296, 448), (296, 400), (360, 384), (408, 332), (536, 332), (584, 384), (664, 400), (664, 448)]
    scene.stroke(car, straight(*body, body[0]), 5, closed=True)
    for x in (372, 588):
        for size in (34, 13):
            scene.fill(car, scene.ring(x, 448, size, size), (235, 225, 205))
            scene.stroke(car, scene.ring(x, 448, size, size), 5, closed=True)
    scene.fill(ball, scene.ring(561, 439, 52, 52), (240, 200, 60))
    scene.stroke(ball, scene.ring(561, 439, 52, 52), 5, closed=True)
    krita, t = start(eye, on_one_layer(d))
    there = {"box": [0.291, 0.407, 0.671, 0.612], "without": [[0.506, 0.48, 0.617, 0.618]]}
    t.run("remove", {"what": "the car", "see_through": see_through} | there)
    now, was = (k["Scan"].rgba[..., :3] for k in (krita.work, krita.start))
    assert (now == was)[~wider(ball.rgba[..., 3] == 0, 3)].all()
    assert see_through or now[345:372, 415:500].min() > 200, "the car is gone"

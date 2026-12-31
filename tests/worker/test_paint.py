# SPDX-License-Identifier: GPL-3.0-or-later
"""Areas of one colour: shadows, light, skies."""

import numpy as np
import pytest
from start import BEE, FLOWER, THERE, start, untouched

import scene
from nyalette_worker.pixels import filled, rounded

SQUARE = [[0.25, 0.25], [0.5, 0.25], [0.5, 0.5], [0.25, 0.5]]  # 400 to 800, 300 to 600


def paint(t, layer="New", points=SQUARE, colour="#3060d0", opacity=1, **more):
    return t.run("paint", {"layer": layer, "points": points, "colour": colour, "opacity": opacity, **more})


def test_a_sharp_area(eye):
    krita, t = start(eye)
    said = paint(t)
    new = krita.work.layers[-1]
    assert new.name == "New" and said == "painted on 'New'"
    assert (new.rgba[300:600, 400:800] == (0x30, 0x60, 0xD0, 255)).all()
    outside = np.ones(new.rgba.shape[:2], bool)
    outside[300:600, 400:800] = False
    assert not new.rgba[outside].any()
    assert untouched(krita)
    assert not t.area.any()


@pytest.mark.parametrize("step", [1, 5])
def test_how_much_of_a_pixel_is_inside(step):
    triangle = np.array([[10.5, 20.25], [90, 31], [40.3, 77.7]]) * step
    area = filled(triangle, 100, 90, step)
    (ax, ay), (bx, by), (cx, cy) = triangle / step
    assert area.sum() == pytest.approx(abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2, rel=1e-3)
    ys, xs = np.mgrid[:90, :100] + 0.5
    middle = (area * xs).sum() / area.sum(), (area * ys).sum() / area.sum()
    assert middle == pytest.approx(((ax + bx + cx) / 3, (ay + by + cy) / 3), abs=0.02)
    assert filled(triangle[::-1], 100, 90, step) == pytest.approx(area, abs=1e-5)


def turns(outline):
    """by how many degrees it changes its direction at every point"""
    way = outline - np.roll(outline, 1, 0)
    way = way[np.hypot(*way.T) > 1e-6]
    angles = np.degrees(np.arctan2(way[:, 1], way[:, 0]))
    return np.abs((np.diff(angles, append=angles[:1]) + 180) % 360 - 180)


@pytest.mark.parametrize("n", [8, 12, 16])
def test_many_small_turns_are_a_curve(n):
    petal = scene.ring(300, 200, 150, 80, 20, n=n)
    smooth = rounded(petal)
    assert turns(petal).max() > 20 and turns(smooth).max() < 8
    a, b = (filled(p, 600, 400) for p in (petal, smooth))
    assert (b <= a + 1e-3).all(), "it reaches further than the points"
    assert b.sum() == pytest.approx(a.sum(), rel=0.09)


@pytest.mark.parametrize(
    "corners",
    [
        [(0, 0), (400, 0), (400, 300), (0, 300)],
        [
            (100, 0),
            (500, 0),
            (400, 90),
            (0, 90),
        ],  # a shadow on the ground turns by little at two of its corners
        [(200, 0), (400, 300), (0, 300)],
        [(200, 0), (400, 120), (400, 300), (0, 300), (0, 120)],  # a house
        [(200, 0), (373, 100), (373, 300), (200, 400), (27, 300), (27, 100)],
    ],
)
def test_corners_stay(corners):
    assert (rounded(corners) == corners).all()


def test_a_curve_between_two_corners():
    """half a disc keeps its straight side"""
    half = scene.ring(300, 300, 200, 200, n=13, start=180, end=360)
    smooth = rounded(half)
    assert (smooth[0] == half[0]).all() and (smooth[-1] == half[-1]).all()
    assert (np.sort(turns(smooth))[-2:] > 70).all() and np.sort(turns(smooth))[-3] < 5


def test_a_soft_and_faint_area(eye):
    krita, t = start(eye)
    paint(t, opacity=0.5, softness=0.02)
    alpha = krita.work.layers[-1].rgba[..., 3].astype(int)
    assert alpha[450, 600] == 128
    assert alpha[450, 400] == pytest.approx(64, abs=3)  # half of it on the outline
    assert alpha[450, 400 - 32] == pytest.approx(128 * 0.159, abs=3)  # one width of the blur away
    assert (np.diff(alpha[450, 300:600]) >= 0).all()
    assert (krita.work.layers[-1].rgba[alpha > 40][:, :3] == (0x30, 0x60, 0xD0)).all()


def test_it_goes_over_what_is_there(eye):
    krita, t = start(eye)
    paint(t, layer="colour", opacity=0.5)
    old, new = (d["Colour"].rgba.astype(int) for d in (krita.start, krita.work))
    inside = np.s_[310:590, 410:790]
    full = old[inside][..., 3] == 255
    mixed = (old[inside][full][:, :3] + (0x30, 0x60, 0xD0)) / 2
    assert np.abs(new[inside][full][:, :3] - mixed).max() <= 1
    assert untouched(krita, but="Colour")


def test_only_on_an_object(eye):
    """it stays inside of the outline, also where that was drawn on another layer"""
    krita, t = start(eye)
    everything = [[0, 0], [1, 0], [1, 1], [0, 1]]
    paint(t, "Shadow", everything, only_on=BEE, opacity=0.5)
    new = krita.work["Shadow"].rgba[..., 3] > 0
    bee = krita.start["Bee"].rgba[..., 3] > 0
    assert not (new & ~bee).any()
    assert new.sum() > 0.8 * bee.sum()


def test_below_another_layer(eye):
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    krita, t = start(eye, d)
    paint(t, "Shadow", under="Lines")
    paint(t, "Ground", under="Flower")
    paint(t, "Shadow", under="Bee")  # it is there already and stays where it is
    assert " ".join(x.name for x in krita.work.layers) == "Paper Ground Flower Colour Shadow Lines Bee"


def test_after_a_removal_only_the_hole_is_painted(eye):
    """so a repair can't spoil your own lines"""
    krita, t = start(eye, scene.read(scene.make("meadow")))
    t.run("remove", {"what": "bee", "box": THERE})
    before = krita.work["Painting"].rgba.copy()
    hole = t.holes[t.d.named("Painting")]
    colour = "#{:02x}{:02x}{:02x}".format(*before[650, 780, :3])
    paint(t, "Painting", [[0.42, 0.52], [0.56, 0.52], [0.56, 0.57], [0.42, 0.57]], colour, 0.9)
    changed = (krita.work["Painting"].rgba != before).any(-1)
    assert changed.any() and not (changed & ~hole).any()


def test_a_new_thing_where_something_was(eye):
    """nothing of it is cut off"""
    krita, t = start(eye, scene.read(scene.make("meadow")))
    t.run("remove", {"what": "bee", "box": THERE})
    paint(t, "Painting", [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]], "#c02020")
    assert (krita.work["Painting"].rgba[480:720, 640:960] == (0xC0, 0x20, 0x20, 255)).all()


def test_large_areas_need_little_memory(eye):
    """a soft sky on a large canvas is painted in parts"""
    big = scene.large(scene.read(scene.make("flower")), 3)
    krita, t = start(eye, big)
    paint(t, "Sky", [[0, 0], [1, 0], [1, 0.5], [0, 0.5]], softness=0.02)
    alpha = krita.work["Sky"].rgba[..., 3].astype(int)
    assert (alpha[: 1800 - 300] == 255).all() and not alpha[1800 + 400 :].any()
    assert alpha[1800].mean() == pytest.approx(128, abs=3)
    assert np.abs(np.diff(alpha, axis=0)).max() <= 3  # no edges where the parts meet


@pytest.mark.parametrize(
    ("args", "why"),
    [
        ({"points": SQUARE[:2]}, "at least 3 points"),
        ({"layer": "Paper"}, "'Paper' is locked"),
        ({"layer": "Flower"}, "'Flower' is a group"),
        ({"layer": "Vectors"}, "'Vectors' is not a paint layer"),
        ({"layer": "Hidden"}, "'Hidden' is hidden"),
        ({"points": [[1.2, 0], [1.4, 0], [1.3, 0.4]]}, "outside the picture"),
        ({"points": [[0.5, 0.5]] * 3}, "all lie on one line"),
        ({"points": [[0.2, 0.3], [0.5, 0.5], [0.8, 0.7]]}, "all lie on one line"),
        ({"opacity": 0}, "opacity has to be"),
        ({"opacity": 60}, "opacity has to be"),
        ({"softness": -1}, "softness has to be"),
        ({"colour": "red"}, "colour has to be"),
        ({"under": "Nothing"}, "no layer called 'Nothing'"),
        ({"only_on": BEE, "points": SQUARE}, "does not reach"),
    ],
)
def test_what_makes_no_sense_is_refused(eye, args, why):
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    d.layer("Vectors").type = "KisShapeLayer"
    d.layer("Hidden").visible = False
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match=why):
        paint(t, **args)
    assert untouched(krita) and len(krita.work.layers) == len(krita.start.layers)


def test_a_layer_in_a_locked_group_is_locked(eye):
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    d["Flower"].locked = True
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match="'Flower' is locked"):
        paint(t, "Colour")
    with pytest.raises(ValueError, match="'Flower' is locked"):
        t.run("remove", {"what": "flower", "box": FLOWER})
    assert untouched(krita)

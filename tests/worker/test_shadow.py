# SPDX-License-Identifier: GPL-3.0-or-later
"""Things that go away with their shadow, or with their reflection in the water."""

import numpy as np
import pytest
from scipy import ndimage as ndi
from start import start

import scene
from nyalette_worker import find, tools

W, H, FOOT = 1000, 750, 480  # where the ball stands
BALL, WHERE = scene.ring(480, 370, 110, 110), [0.366, 0.342, 0.594, 0.644]
UNDER = [0.318, 0.578, 0.652, 0.707]  # the soft shadow below it


def soft(at=(485, FOOT), size=(150, 32), much=0.6, blur=9):
    """how much a shadow covers"""
    y, x = np.mgrid[:H, :W]
    inside = ((x - at[0]) / size[0]) ** 2 + ((y - at[1]) / size[1]) ** 2 < 1
    return ndi.gaussian_filter(inside.astype(np.float32), blur) * much


def over(below, much, colour=(40, 28, 30)):
    return below * (1 - much[..., None]) + np.float32(colour) * much[..., None]


def drawing(**layers):
    """layers from the bottom to the top. Pictures without transparency, or with how much there is of them"""
    d = scene.Drawing(W, H)
    for name, pixels in layers.items():
        rgba = d.layer(name).rgba
        rgba[..., :3] = pixels[..., :3].round().clip(0, 255)
        rgba[..., 3] = 255 if pixels.shape[2] == 3 else (pixels[..., 3] * 255).round()
    return d


def ball():
    """a red one with an outline, as a layer of its own"""
    d = scene.Drawing(W, H)
    layer = d.layer("Ball")
    scene.fill(layer, BALL, (206, 70, 60))
    scene.stroke(layer, BALL, 6, colour=(40, 30, 40), closed=True, taper=False)
    return layer.rgba


def with_ball(picture):
    rgba = ball().astype(np.float32)
    return over(picture, rgba[..., 3] / 255, 0) + rgba[..., :3] * rgba[..., 3:] / 255


def wrong(got, right, most=24):
    return int((np.abs(got.astype(int) - right).max(-1) > most).sum())


def seen(krita):
    return scene.flat(krita.work)[..., :3]


REMOVE = {"what": "the red ball", "box": WHERE, "shadow": [UNDER]}


@pytest.mark.parametrize("times", [1, 4])
def test_a_soft_one_goes_with_it(eye, times):
    d = drawing(Painting=with_ball(over(scene.room(), soft())))
    krita, t = start(eye, scene.large(d, times))
    assert (t.d.k > 1) == (times > 1)
    said = t.run("remove", REMOVE)
    now, right = seen(krita)[::times, ::times], scene.room()
    assert wrong(now, right) < 600 and np.abs(now - right).mean() < 1.5
    assert said == "removed the red ball from Painting" and t.left == []


def test_without_naming_it_the_shadow_stays(eye):
    """what the field is good for: then even what is painted where the ball was gets dark"""
    krita, t = start(eye, drawing(Painting=with_ball(over(scene.room(), soft()))))
    t.run("remove", {**REMOVE, "shadow": []})
    assert wrong(seen(krita), scene.room()) > 8000


def test_a_reflection(eye):
    y, x = np.mgrid[:H, :W].astype(np.float32)
    rgba = ball().astype(np.float32)
    there = [2 * FOOT + 4 - y, x + 4 * np.sin(y / 5)]  # upside down, in waves
    much = ndi.map_coordinates(rgba[..., 3] / 255, there, order=1) * 0.55
    much[y < FOOT] = 0
    colours = np.stack([ndi.map_coordinates(rgba[..., i], there, order=1) for i in range(3)], -1)
    krita, t = start(eye, drawing(Painting=with_ball(over(scene.room(), much, colours))))
    t.run("remove", {**REMOVE, "shadow": [[0.362, 0.637, 0.598, 0.941]]})
    assert wrong(seen(krita), scene.room()) < 600 and t.left == []


@pytest.mark.parametrize("own", [True, False])
def test_the_part_below_the_thing_goes_too(eye, own):
    """the ball has a layer of its own. Its shadow has one too, or it is painted on the table"""
    much = soft(at=(485, FOOT - 20), size=(170, 60))
    if own:
        dark = np.dstack([np.full((H, W, 3), (40, 28, 30), np.float32), much])
        d = drawing(Ground=scene.room(), Shadow=dark, Ball=ball() / [1, 1, 1, 255])
    else:
        d = drawing(Ground=over(scene.room(), much), Ball=ball() / [1, 1, 1, 255])
    krita, t = start(eye, d)
    t.run("remove", {**REMOVE, "shadow": [[0.291, 0.5, 0.679, 0.72]]})
    assert not krita.work["Ball"].rgba.any()
    if own:
        assert not krita.work["Shadow"].rgba[..., 3].any()
        assert (krita.work["Ground"].rgba == krita.start["Ground"].rgba).all()
    assert wrong(seen(krita), scene.room()) < 700


def test_what_lies_in_the_shadow_stays(eye):
    """a coin and some crumbs on a layer above it, although they are inside of its outline"""
    much = soft(at=(560, FOOT + 10), size=(210, 60), blur=6)
    things = scene.Drawing(W, H)
    scene.fill(things.layer("Things"), scene.ring(690, 500, 26, 15), (230, 190, 70))
    for x in (640, 660, 730):
        scene.fill(things["Things"], scene.ring(x, 530, 5, 4), (240, 225, 200))
    d = drawing(
        Ground=over(scene.room(), much),
        Things=things["Things"].rgba / [1, 1, 1, 255],
        Ball=ball() / [1, 1, 1, 255],
    )
    krita, t = start(eye, d)
    t.run("remove", {**REMOVE, "shadow": [[0.34, 0.55, 0.785, 0.745]]})
    assert (krita.work["Things"].rgba == krita.start["Things"].rgba).all()
    assert not krita.work["Ball"].rgba.any()
    bare = scene.flat(drawing(Ground=scene.room(), Things=things["Things"].rgba / [1, 1, 1, 255]))[..., :3]
    assert wrong(seen(krita), bare) < 900


def test_something_on_the_layer_of_the_shadow_stays(eye):
    d = scene.Drawing(W, H)
    d.layer("Paper", locked=True).rgba[:] = 255
    marks = d.layer("Marks")
    scene.fill(marks, scene.ring(560, FOOT + 10, 210, 60), (150, 140, 140))
    coin = scene.ring(690, 500, 30, 18)
    scene.fill(marks, coin, (230, 190, 70))
    scene.stroke(marks, coin, 4, closed=True, taper=False)
    d.layer("Ball").rgba[:] = ball()
    krita, t = start(eye, d)
    coin = [0.658, 0.638, 0.722, 0.695]
    t.run("remove", {**REMOVE, "shadow": [[0.34, 0.55, 0.785, 0.745]], "without": [coin]})
    left = krita.work["Marks"].rgba[..., 3] > 0
    y, x = np.mgrid[:H, :W]
    there = ((x - 690) / 32) ** 2 + ((y - 500) / 20) ** 2 < 1
    assert left[there].mean() > 0.97 and (left & ~there).sum() < 200
    assert not krita.work["Ball"].rgba.any()


def test_something_painted_in_front_of_it_stays(eye):
    much, coin = soft(at=(560, FOOT + 10), size=(210, 60), blur=6), scene.Drawing(W, H).layer("Coin")
    scene.fill(coin, scene.ring(690, 500, 30, 18), (230, 190, 70))
    solid = coin.rgba[..., 3] > 0
    painted, right = over(scene.room(), much), scene.room()
    painted[solid] = right[solid] = coin.rgba[solid, :3]
    krita, t = start(eye, drawing(Painting=with_ball(painted)))
    t.run(
        "remove",
        {**REMOVE, "shadow": [[0.34, 0.55, 0.785, 0.745]], "without": [[0.658, 0.641, 0.722, 0.692]]},
    )
    now = seen(krita)
    assert wrong(now[solid], right[solid]) < solid.sum() / 100
    assert wrong(now, right) < 900


@pytest.mark.parametrize("own", [True, False])
def test_only_the_shadow(eye, own):
    """the ball that throws it stays, down to its edge, where the two touch"""
    shaded = over(scene.room(), soft())
    layers = {"Ground": shaded, "Ball": ball() / [1, 1, 1, 255]} if own else {"Painting": with_ball(shaded)}
    krita, t = start(eye, drawing(**layers))
    t.run("remove", {"what": "the shadow", "box": UNDER, "without": [WHERE]})
    now, right = seen(krita), with_ball(scene.room())
    inside = ndi.binary_erosion(ball()[..., 3] > 0, iterations=2)
    assert wrong(now[inside], right[inside]) < (1 if own else 20)
    assert wrong(now, right) < 900 and t.left == []


SHADOWS = [((485, FOOT), (150, 32), 9), ((560, FOOT + 10), (210, 60), 6), ((520, FOOT + 4), (180, 40), 0)]


@pytest.mark.parametrize("at, size, blur", [*SHADOWS, ((485, FOOT + 130), (100, 24), 6)])
def test_on_the_same_layer_as_the_thing(eye, at, size, blur):
    """then it may go with it as one stroke, and there is nothing more to be found"""
    rgba, much = ball() / [1, 1, 1, 255], soft(at=at, size=size, blur=blur)
    below = much * (1 - rgba[..., 3])
    alpha = rgba[..., 3] + below
    colour = over(np.zeros((H, W, 3)), below) + rgba[..., :3] * rgba[..., 3:]
    both = np.dstack([colour / np.maximum(alpha, 1e-6)[..., None], alpha])
    ys, xs = np.nonzero((much > 0.04) & (rgba[..., 3] < 0.5))
    place = [xs.min() / W, ys.min() / H, xs.max() / W, ys.max() / H]
    krita, t = start(eye, drawing(Ground=scene.room(), Ball=both))
    t.run("remove", {**REMOVE, "shadow": [place]})
    assert not krita.work["Ball"].rgba[..., 3].any() and t.left == []
    assert (krita.work["Ground"].rgba == krita.start["Ground"].rgba).all()


@pytest.mark.parametrize("own", [True, False])
def test_it_says_so_if_it_is_still_there(eye, own, monkeypatch):
    shaded = over(scene.room(), soft(at=(485, FOOT - 20), size=(170, 60)))

    def fill(rgb, hole, front=None):
        """fills the place of the ball, but paints the shadow again"""
        return (
            np.where((np.arange(H) > 0.5 * H)[:, None, None], shaded, scene.room()).round().astype(np.uint8)
        )

    monkeypatch.setattr(tools, "fill", fill)
    layers = {"Ground": shaded, "Ball": ball() / [1, 1, 1, 255]} if own else {"Painting": with_ball(shaded)}
    _, t = start(eye, drawing(**layers))
    t.run("remove", {**REMOVE, "shadow": [[0.291, 0.5, 0.679, 0.72]]})
    assert t.left == ["shadow or reflection of the red ball"]


LINE = (70, 50, 44)
WIDE = {"at": (560, FOOT + 10), "size": (210, 60), "blur": 6}  # a shadow that a line goes through


def mended(left=300, right=840, slant=0):
    strokes = [f"{left},{640 - slant},10 560,640,10 {right},{640 + slant},10"]
    return {"strokes": strokes, "brush": "ink", "size": 0.006, "colour": "#46322c"}


def ink(krita, *columns):
    """how much of a line there is in every column, in pixels"""
    now = seen(krita)[FOOT - 40 : FOOT + 40, slice(*columns), 0].astype(float)
    return ((214 - now) / (214 - LINE[0])).sum(0)


@pytest.mark.parametrize("ends", [(300, 840), (340, 800), (300, 840, 6)])
def test_a_line_goes_on_through_the_place_of_both(eye, monkeypatch, ends):
    """The edge of the table runs behind the ball and through its shadow. What is filled in has no line, so
    that all of it has to be drawn, from where it goes on at one end of the shadow to the other"""
    bare = np.full((H, W, 3), (214, 204, 190), np.float32)
    lined = bare.copy()
    lined[FOOT - 3 : FOOT + 3] = LINE
    monkeypatch.setattr(tools, "fill", lambda rgb, hole, front=None: np.where(hole[..., None], bare, rgb))
    krita, t = start(eye, drawing(Painting=with_ball(over(lined, soft(**WIDE)))))
    t.run("remove", {**REMOVE, "shadow": [[0.34, 0.55, 0.785, 0.745]], "mend": mended(*ends)})
    assert ink(krita, 330, 800) == pytest.approx(6, abs=0.8)
    assert wrong(seen(krita)[:, 330:800], lined[:, 330:800], 60) < 300, "it isn't in its place"


def test_a_line_on_one_layer_with_both(eye):
    """There it is still whole in the shadow, and only the piece behind the ball has to be drawn. A bit of
    the ball's own edge, which is as dark, may stay on it"""
    d = scene.Drawing(W, H)
    d.layer("Paper", locked=True).rgba[:] = (214, 204, 190, 255)
    lines = d.layer("Lines")
    scene.fill(lines, scene.ring(560, FOOT + 10, 210, 60), (150, 140, 140))
    lines.rgba[FOOT - 3 : FOOT + 3] = (*LINE, 255)
    there = ball()[..., 3:] / 255
    lines.rgba[:] = (lines.rgba * (1 - there) + ball() * there).round()
    krita, t = start(eye, d)
    t.run("remove", {**REMOVE, "shadow": [[0.34, 0.55, 0.785, 0.745]], "mend": mended()})
    more = np.abs(ink(krita, 0, W) - 6)
    assert more.max() < 2.5 and (more > 1).mean() < 0.1
    grey = np.abs(seen(krita).astype(int) - (150, 140, 140)).max(-1) < 20
    assert grey.sum() < 250, "there is a rim of the shadow along the line"


def test_a_line_in_a_dark_shadow_that_stays(eye, monkeypatch):
    """all of the shadow was taken for the line, which got as wide as that"""
    bare = np.full((H, W, 3), (214, 204, 190), np.float32)
    dark = soft(**WIDE, much=0.75)
    bare[FOOT - 3 : FOOT + 3] = LINE
    lined, bare = over(bare, dark), over(np.full_like(bare, (214, 204, 190)), dark)
    monkeypatch.setattr(tools, "fill", lambda rgb, hole, front=None: np.where(hole[..., None], bare, rgb))
    krita, t = start(eye, drawing(Painting=with_ball(lined)))
    t.run("remove", {"what": "the red ball", "box": WHERE, "mend": mended()})
    changed = np.abs(seen(krita).astype(int) - bare.round()).max(-1)[:, 440:530] > 8
    assert (changed.sum(0) < 12).all()


PAPER = np.full((H, W, 3), 255, np.float32)


@pytest.mark.parametrize("ground", [PAPER, scene.room()], ids=["paper", "table"])
def test_a_shadow_that_is_not_there(eye, ground):
    """the model sees one where there is none: the ball goes all the same, and nothing is said about it"""
    krita, t = start(eye, drawing(Ground=ground, Ball=ball() / [1, 1, 1, 255]))
    t.run("remove", {**REMOVE, "shadow": [UNDER, [0.62, 0.7, 0.8, 0.78]]})
    assert (seen(krita) == ground.round()).all() and t.left == []


@pytest.mark.parametrize("own", [True, False])
def test_a_shadow_that_is_not_found(eye, monkeypatch, own):
    """the ball goes without it, and the person hears that something of it is still there"""
    shaded = over(scene.room(), soft(blur=3))
    layers = {"Ground": shaded, "Ball": ball() / [1, 1, 1, 255]} if own else {"Painting": with_ball(shaded)}
    krita, t = start(eye, drawing(**layers))
    outline = t.outline
    nothing = np.zeros((H, W), bool)
    monkeypatch.setattr(t, "outline", lambda box, *a, **k: nothing if box == UNDER else outline(box, *a, **k))
    t.run("remove", REMOVE)
    assert t.left == ["shadow or reflection of the red ball"]
    top = np.s_[: FOOT - 50]
    assert wrong(seen(krita)[top], shaded[top]) < (1 if own else 400)


def test_on_a_locked_layer(eye):
    """the model hears which one it is, and that it is about the shadow"""
    d = drawing(Ground=over(scene.room(), soft()), Ball=ball() / [1, 1, 1, 255])
    d["Ground"].locked = True
    krita, t = start(eye, d)
    with pytest.raises(ValueError, match="shadow: 'Ground' is locked and can't be changed"):
        t.run("remove", REMOVE)
    assert (krita.work["Ball"].rgba == krita.start["Ball"].rgba).all()


@pytest.mark.parametrize("blur, least, most", [(0, 5, 6), (6, 9, 22), (14, 20, 50)])
@pytest.mark.parametrize("lighter", [False, True])
def test_how_far_a_soft_edge_goes(blur, least, most, lighter):
    r = np.random.default_rng(1)
    noise = 8 * ndi.gaussian_filter(r.normal(size=(H, W)), 2)[..., None]
    much = soft(size=(170, 90), blur=blur)
    rgb = over(scene.room() * 0.5 + noise, much, (240, 240, 250) if lighter else (10, 10, 20))
    assert least <= find.fades(rgb.clip(0, 255), much > 0.3, 5) <= most


def test_on_a_rough_ground():
    """its pixels differ from each other as much as the end of a shadow from what is beside it"""
    rough = 14 * np.random.default_rng(4).normal(size=(H, W, 1))
    rgb = over(np.full((H, W, 3), 150.0) + rough, soft(size=(170, 90), blur=9, much=0.4))
    assert 12 <= find.fades(rgb.clip(0, 255), soft(size=(170, 90), blur=9) > 0.3, 5) <= 24


def test_a_hard_edge_around_different_colours():
    """a green tree with a brown trunk, half of it in front of a wall and half in front of a table"""
    d = scene.Drawing(W, H)
    layer = d.layer("Tree")
    scene.fill(layer, scene.ring(500, 460, 34, 80), (110, 76, 50))
    scene.fill(layer, scene.ring(500, 270, 130, 110), (70, 130, 70))
    its = layer.rgba[..., 3:] / 255
    assert find.fades(scene.room() * (1 - its) + layer.rgba[..., :3] * its, its[..., 0] > 0.5, 4) == 4


@pytest.mark.filterwarnings("error")
def test_where_there_is_no_edge_or_no_room():
    r = np.random.default_rng(2)
    rgb = (120 + 8 * r.normal(size=(H, W, 3))).clip(0, 255)
    some = np.zeros((H, W), bool)
    assert find.fades(rgb, some, 5) == 5  # nothing is there at all
    some[300:400, 300:500] = True
    assert find.fades(rgb, some, 5) == 5  # it can't be seen
    some[:] = True
    assert find.fades(rgb, some, 5) == 5  # it fills the picture

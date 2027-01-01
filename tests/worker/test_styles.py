# SPDX-License-Identifier: GPL-3.0-or-later
"""The styles of a painting: thick oil, thin watercolour, and a brush with ink. Krita is a stand-in."""

import itertools

import numpy as np
import pytest
from house import ROOF, H, W, looks, off, paint, picture, within
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

import scene
from fake_krita import FakeKrita
from nyalette_worker import ink, oil, things, watercolour
from nyalette_worker.drawing import Drawing
from nyalette_worker.hand import seen
from nyalette_worker.pixels import on_white
from nyalette_worker.styles import STYLES, USUAL
from nyalette_worker.things import Scene, Thing

SHEET, SKETCH = "Laying out the paper", "Sketching"
ORDER = {
    "oil": (oil.STAGES, 3, 4),
    "watercolour": (watercolour.STAGES, 3, 4),
    "ink": (ink.STAGES, 4, 6),
}


def stages(said):
    return tuple(stage for stage, _ in itertools.groupby(said))


@pytest.fixture(scope="module")
def painted():
    """each style once, when it is needed for the first time"""
    done = {}
    return lambda style: done.setdefault(style, paint(STYLES[style].painter))


@pytest.mark.parametrize("style", ORDER)
def test_the_order_of_work(painted, style):
    order, rough, loose = ORDER[style]
    said = stages(painted(style)[2])
    assert said == tuple(x for x in order if x in said) and len(said) >= len(order) - 1
    for finish, n in ("rough", rough), ("loose", loose):
        said = stages(paint(STYLES[style].painter, finish)[2])
        assert said == tuple(x for x in order[:n] if x in said) and said[-1] in order[n - 2 : n]


@pytest.mark.parametrize("style", ORDER)
def test_it_looks_like_the_picture(painted, style):
    wrong = off(painted(style)[0], picture()[0])
    assert np.median(wrong) < 1.5 and np.quantile(wrong, 0.95) < 4


# ---- oil
def covered(krita, brushes):
    """where strokes with one of these brushes have been"""
    image = Image.new("1", (W, H))
    for d in krita.drawn:
        if d["brush"] in brushes:
            sizes = np.broadcast_to(d["size"], len(d["lines"]))
            for line, size in zip(d["lines"], sizes, strict=True):
                ImageDraw.Draw(image).line([tuple(p) for p in line[:, :2]], 1, round(0.8 * size))
    return np.asarray(image)


def finished(kind, guide, there, seed):
    """a painter in front of a painting that is as good as done"""
    rgba = np.dstack([guide, np.full((H, W), 255, np.uint8)])
    krita = FakeKrita(scene.Drawing(W, H, [scene.Layer("House", rgba)]))
    d = Drawing(krita)
    return krita, kind(d, d.layers[0], guide, there, seed)


def test_thick_paint_covers_all_of_the_canvas(painted):
    """also a sky that has the colour of the canvas already"""
    assert covered(painted("oil")[0], {"thick", "rake"}).mean() > 0.99


def test_the_shadows_between_the_ridges_of_paint_are_made_up_for():
    for rgb in (200, 120, 60), (40, 60, 90), (128, 128, 128):
        now = seen(np.uint8(np.round(oil.lighter(np.float32(rgb), 4.5)))[None])[0]
        assert now[0] == pytest.approx(seen(np.uint8([rgb]))[0, 0] + 4.5, abs=0.6)
        assert np.abs(now[1:] - seen(np.uint8([rgb]))[0, 1:]).max() < 1.5, "and it is the same colour"


def test_a_thick_light_is_no_wider_than_the_light_itself():
    (guide, there, _), lamps = picture(), {(100, 480): 6, (180, 480): 10, (270, 480): 20}
    image = Image.fromarray(guide)
    for (x, y), wide in lamps.items():
        r = wide / 2
        ImageDraw.Draw(image).ellipse((x - r, y - r, x + r, y + r), (255, 246, 214))
    krita, _, said = paint(oil.Oils, what=(np.asarray(image), there))
    lights = [d for d, does in zip(krita.drawn, said, strict=True) if does == oil.LIGHTS]
    strokes = [
        (*line[:, :2].mean(0), size)
        for d in lights
        for line, size in zip(d["lines"], np.broadcast_to(d["size"], len(d["lines"])), strict=True)
    ]
    for (at_x, at_y), wide in lamps.items():
        sizes = [size for x, y, size in strokes if np.hypot(x - at_x, y - at_y) < wide]
        assert not sizes or max(sizes) < wide + 1, wide
        assert sizes or wide < 12, "the large one is worth it"


@pytest.mark.parametrize("seed", range(1, 7))
def test_a_clear_light_always_gets_thick_paint(seed):
    guide, there, _ = picture()
    image, (x, y) = Image.fromarray(guide), (270, 480)
    ImageDraw.Draw(image).ellipse((x - 10, y - 10, x + 10, y + 10), (255, 246, 214))
    krita, painter = finished(oil.Oils, np.asarray(image), there, seed)
    list(painter.lights())
    middles = [line[:, :2].mean(0) for d in krita.drawn for line in d["lines"]]
    assert any(np.hypot(*(at - (x, y))) < 10 for at in middles)


def test_what_is_small_is_painted_where_nobody_looks_first_too():
    """it may be a face that is far away"""
    (guide, there, _), at = picture(), (150, 480)
    image = Image.fromarray(guide)
    for (x, y, r), colour in (
        ((0, 0, 9), (236, 200, 176)),
        ((-3, -2, 2), (30, 26, 40)),
        ((4, -2, 2), (30, 26, 40)),
    ):
        box = (at[0] + x - r, at[1] + y - r, at[0] + x + r, at[1] + y + r)
        ImageDraw.Draw(image).ellipse(box, colour)
    krita, _, _ = paint(oil.Oils, what=(np.asarray(image), there))
    wrong = off(krita, np.asarray(image))[at[1] - 8 : at[1] + 9, at[0] - 8 : at[0] + 9]
    assert wrong.mean() < 9


def test_a_thick_light_beside_an_eye_does_not_cover_it():
    """bright skin is a light as well, and the brush for that is as wide as the eye"""
    (guide, there, _), at, r = picture(), (180, 480), 5
    image = Image.fromarray(guide)
    for wide, colour in ((26, (250, 226, 204)), (r, (40, 52, 96))):
        box = (at[0] - wide, at[1] - wide, at[0] + wide, at[1] + wide)
        ImageDraw.Draw(image).ellipse(box, colour)
    krita, _, said = paint(oil.Oils, what=(np.asarray(image), there))
    lights = 0
    for d, does in zip(krita.drawn, said, strict=True):
        sizes = np.broadcast_to(d["size"], len(d["lines"]))
        for line, size in zip(d["lines"], sizes, strict=True) if does == oil.LIGHTS else ():
            away = np.hypot(*(line[:, :2] - at).T).min()
            lights += away < 26
            assert away > r + size / 2 - 2, "it ends where the eye begins"
    assert lights, "and the skin got its light"


def turned(krita, where, stage, said):
    """how far the strokes in a part of the picture are from level, each as an angle from 0 to 90 degrees"""
    angles = []
    for d, does in zip(krita.drawn, said, strict=True):
        for line in d["lines"] if does == stage else ():
            (x, y), (dx, dy) = line[:, :2].mean(0), np.abs(line[-1, :2] - line[0, :2])
            if where[0] < x < where[2] and where[1] < y < where[3] and np.hypot(dx, dy) > 12:
                angles.append(np.degrees(np.arctan2(dy, dx)))
    return np.array(angles)


@pytest.mark.parametrize("level", [True, False])
def test_strokes_in_a_plain_place_go_like_the_forms_around_it(level):
    """and not all the same way, like hatching"""
    at = np.arange(H)[:, None] if level else np.arange(W)[None]
    end = H if level else W
    bands = np.where((at // 14) % 2 == 0, 1.0, 0.72) * np.ones((H, W))
    plain = (at > 0.35 * end) & (at < 0.65 * end) & np.ones((H, W), bool)
    guide = np.uint8(np.where(plain, 1.0, bands)[..., None] * (150, 170, 190))
    number = np.zeros((H // 2, W // 2), int)
    there = Scene([Thing(number == 0, 1.0, 1.0, 0.6, lean=np.radians(-38))], number, np.float32(number))
    krita, _, said = paint(oil.Oils, "loose", (guide, there))
    middle = (40, 0.42 * H, W - 40, 0.58 * H) if level else (0.42 * W, 40, 0.58 * W, H - 40)
    angles = turned(krita, middle, oil.THICK, said)
    assert len(angles) > 20
    assert np.median(angles) < 25 if level else np.median(angles) > 65
    assert angles.std() > 2, "a hand isn't a machine"


def test_a_face_is_blended_and_all_else_is_not():
    """a cheek that gets darker slowly has no seams in thick paint, but a wall has"""
    dark = np.linspace(0, 70, W)[None, :, None] * np.ones((H, 1, 1))
    guide, number = np.uint8((236, 200, 180) - dark), np.zeros((H // 2, W // 2), int)
    number[:, : W // 4] = 1
    things = [Thing(number == i, 1.0 - i, 0.5, 0.5, main=float(i)) for i in (0, 1)]
    krita, _, _ = paint(oil.Oils, what=(guide, Scene(things, number, np.float32([0.1, 1.0])[number])))
    wrong = off(krita, guide)
    face, wall = wrong[40:-40, 40 : W // 2 - 60], wrong[40:-40, W // 2 + 60 : -40]
    assert face.mean() < 0.6 * wall.mean()


# ---- watercolour
def test_thin_paint_only_makes_things_darker():
    share, last = [], []

    def watch(krita, stage):
        light = seen(krita.work["House"].rgba[..., :3])[..., 0]
        if last and stage not in (SHEET, SKETCH, *watercolour.STAGES[-3:]):
            share.append(float((light - last[-1] > 1.5).mean()))
        last[:] = [light]

    paint(watercolour.Watercolours, watch=watch)
    assert max(share) < 0.01, "but for the pencil, which a wash may cover, and before body colour"


@pytest.mark.parametrize(("finish", "rim"), [("rough", 10), ("detailed", 2.5)])
def test_what_is_white_stays_paper(finish, rim):
    """rim: how much darker its edge may be. In a rough one, the end of a wide wash sometimes runs over it"""
    guide, there, _ = picture()
    guide = guide.copy()
    guide[430:540, 100:136] = 253, 251, 246  # a birch, somewhat narrower than the brush for the first wash
    krita, _, _ = paint(watercolour.Watercolours, finish, what=(guide, there))
    light = seen(krita.work["House"].rgba[..., :3])[..., 0]
    paper = seen(np.uint8([watercolour.PAPER]))[0, 0]
    assert np.median(light[440:530, 108:128]) > paper - 2.5
    assert np.quantile(light[440:530, 108:128], 0.1) > paper - rim
    assert light[440:530, 170:300].mean() < 90, "beside it, there is grass"


def test_lines_come_after_the_washes(painted):
    krita, painter, said = painted("watercolour")
    lines = [i for i, does in enumerate(said) if does == watercolour.INK]
    assert min(lines) > max(i for i, does in enumerate(said) if does == watercolour.GLAZE)
    assert [x.name for x in painter.layers] == ["House", "House, paper"], "what is moved takes all along"
    dark = seen(krita.work["House"].rgba[..., :3])[..., 0] < 45
    drawn = picture()[2]
    assert (ndi.distance_transform_edt(~dark)[drawn] <= 1.5).mean() > 0.97


def test_the_grain_of_the_paper_is_a_layer_over_all_others(painted):
    krita = painted("watercolour")[0]
    assert krita.work.layers[-1].name == "House, paper"
    grain = krita.work["House, paper"].rgba
    light = seen(on_white(grain, np.full((H, W, 3), 128, np.uint8)))[..., 0]
    assert 0.5 < light.std() < 2 and np.ptp(light) < 8, "it can be seen, but it doesn't hide anything"
    wide = ndi.gaussian_filter(light, 12)[20:-20, 20:-20]
    assert np.ptp(wide) < 0.6, "and nowhere does it make the picture darker as a whole"
    assert not any("paper" in layer.name for layer in painted("ink")[0].work.layers)


def test_the_grain_is_everywhere_on_a_large_sheet(monkeypatch):
    """only a piece of it is worked out, and the rest follows from that"""
    monkeypatch.setattr(watercolour, "TILE", 200)
    krita, painter = finished(watercolour.Watercolours, *picture()[:2], 1)
    list(painter.roughen(SHEET))
    grain = krita.work["House, paper"].rgba
    assert all(
        (grain[y : y + 90, x : x + 90, 3] > 0).mean() > 0.9 for y in (0, 210, 460) for x in (0, 210, 680)
    )
    assert (grain[:200, :200] == grain[200:400, 200:400]).all()


def test_a_calm_sky_has_no_seams():
    """two washes beside each other run into one another"""
    down = np.linspace(0, 1, H)[:, None, None] * np.ones((1, W, 1))
    guide = np.uint8((1 - down) * (196, 208, 226) + down * (240, 226, 208))
    number = np.zeros((H // 2, W // 2), int)
    there = Scene([Thing(number == 0, 1.0, 1.0, 0.6, lean=np.radians(-38))], number, np.float32(number))
    krita, _, _ = paint(watercolour.Watercolours, "loose", (guide, there))
    light = seen(looks(krita))[40:-40, 40:-40, 0]
    print("seams", (light - ndi.gaussian_filter(light, 8)).std())
    assert (light - ndi.gaussian_filter(light, 8)).std() < 0.3


def test_paper_goes_on_where_it_ends():
    sheet = watercolour.rough(1.5).astype(np.float32)
    light = np.where(sheet[..., 0] > 0, 1, -1) * sheet[..., 3]
    for way in 0, 1:
        steps = np.abs(np.diff(light, axis=way)).mean()
        seam = np.abs(np.take(light, 0, way) - np.take(light, -1, way)).mean()
        assert seam < 1.2 * steps


def with_small_things(long=22, seed=3):
    """short dark strokes on the grass, as somebody paints them, and small lights in the sky"""
    (guide, there, _), chance, scale = picture(), np.random.default_rng(seed), 4
    image = Image.fromarray(guide).resize((W * scale, H * scale), Image.Resampling.NEAREST)
    dark, light = Image.new("1", image.size), Image.new("1", image.size)
    for x, y in itertools.product(range(40, 330, 48), range(450, 540, 24)):
        a = chance.uniform(-0.5, 0.5)
        line = [(v * scale) for v in (x, y, x + long * np.cos(a), y + long * np.sin(a))]
        for on, colour in ((image, (28, 34, 22)), (dark, 1)):
            ImageDraw.Draw(on).line(line, colour, round(2.5 * scale))
    for x, y in itertools.product(range(60, 400, 60), (40, 90)):
        box = [v * scale for v in (x, y, x + 9, y + 9)]
        for on, colour in ((image, (255, 250, 232)), (light, 1)):
            ImageDraw.Draw(on).rectangle(box, colour)
    small = [
        np.asarray(i.resize((W, H), Image.Resampling.BOX))
        for i in (image, dark.convert("L"), light.convert("L"))
    ]
    return (small[0], there), small[1] > 200, small[2] > 200


@pytest.mark.parametrize(("style", "long"), [("watercolour", 22), ("ink", 13)])
def test_short_strokes_in_a_painting_are_no_outlines(style, long):
    """taken apart from the colours, each of them would become a hook, and nothing would be left of a tree"""
    what, dark, light = with_small_things(long)
    krita, painter, _ = paint(STYLES[style].painter, what=what)
    lines = [line for line, _ in painter.inks if line[:, 1].min() * painter.step > 440]
    assert len(lines) < 5, "the grass has no lines but the one below the house"
    wrong = off(krita, what[0])
    assert np.median(wrong[dark]) < 3 and np.median(wrong[light]) < 5


@pytest.mark.parametrize("style", ["watercolour", "ink"])
def test_body_colour_is_only_for_what_is_small(style):
    """and it goes below the lines. What lies over them would stay behind if somebody moved a thing"""
    what, _, light = with_small_things()
    krita, _, _ = paint(STYLES[style].painter, what=what)
    image = Image.new("1", (W, H))
    for d in krita.drawn:
        sizes = np.broadcast_to(d["size"], len(d["lines"]))
        for line, size in zip(d["lines"], sizes, strict=True) if d["stage"] == watercolour.BODY else ():
            ImageDraw.Draw(image).line([tuple(p) for p in line[:, :2]], 1, max(1, round(size)))
    over = np.asarray(image)
    assert over[light].mean() > 0.5 and over.mean() < 0.12
    if style == "ink":
        assert (krita.work["House, light"].rgba[..., 3] > 0).mean() < 0.02


# ---- ink
def one_colour():
    """the house in black and white, but for its roof, and with a black door"""
    guide, there, _ = picture()
    roof = within(ROOF)
    guide = np.where(roof[..., None], guide, ink.grey(guide))
    guide[330:400, 400:436] = 12
    return guide, there, roof


def test_grey_washes_and_one_colour():
    guide, there, roof = one_colour()
    krita, painter, said = paint(ink.Inks, what=(guide, there))
    now = seen(looks(krita))
    chroma = np.hypot(now[..., 1], now[..., 2])
    far = ndi.distance_transform_edt(~roof) > 14
    paper = np.hypot(*seen(np.uint8([watercolour.PAPER]))[0, 1:])
    assert np.quantile(chroma[far], 0.99) < paper + 2, "nothing of it gets anywhere else"
    assert np.median(chroma[ndi.binary_erosion(roof, iterations=8)]) > 10
    assert stages(said) == tuple(x for x in ink.STAGES if x in stages(said))
    door = now[345:385, 408:428, 0]
    assert np.median(door) < 25, "black is really black"
    assert {"House, lines"} <= {x.name for x in painter.layers}


def test_the_grain_of_old_paper_makes_few_blots():
    """a picture may be a scan. Nobody dabs at every speck of it"""
    guide, there, _ = one_colour()
    guide, sky = guide.copy(), there.number.repeat(2, 0).repeat(2, 1) == 0
    noise = ndi.gaussian_filter(np.random.default_rng(5).normal(size=sky.shape), 0.7)
    guide[sky] = (255 - 60 * (noise / noise.std() - 1).clip(0))[sky][:, None]

    def blots(kind):
        light = seen(looks(paint(kind, what=(guide, there))[0]))[100:330, 10:350, 0]
        return (light < np.median(light) - 4).mean()

    class Dabbing(ink.Inks):
        dabs = watercolour.DABS

    assert blots(ink.Inks) < 0.85 * blots(Dabbing)


def test_grey_is_as_light_as_the_colour():
    colours = np.random.default_rng(0).integers(0, 256, (40, 40, 3), np.uint8)
    grey = ink.grey(colours)
    assert (np.ptp(grey, axis=2) == 0).all()
    assert (ink.grey(grey) == grey).all(), "what is grey stays as it is"
    red, green, blue = ink.grey(np.uint8([[[255, 0, 0], [0, 255, 0], [0, 0, 255]]]))[0, :, 0]
    assert (red, green, blue) == (127, 220, 76), "what these three give off, by the standard for screens"


# ---- all of them
def balloon(w, h, paper):
    """one on empty paper: what it looks like, what is in it, and where it is"""
    guide, number = scene.balloon(w, h, paper)
    shape = tuple(max(8, round(v * 640 / max(w, h))) for v in (h, w))
    bare, colour = things.paper(guide, np.full((h, w, 3), paper, np.uint8), shape, True)
    parts = [Thing(bare, 1.0, 0.7, 0.5, 0.0, bare=True), Thing(~bare, 0.5, 0.3, 0.5, 1.0)]
    there = Scene(parts, (~bare).astype(np.int32), np.where(bare, 0.1, 0.9), bare, colour)
    return guide, there, number == 1


def painted_on(paper, style, guide, there):
    """what it looks like on a sheet of this colour, and how much paint is on the new layers"""
    h, w = guide.shape[:2]
    rgba = np.full((h, w, 4), (*paper, 255), np.uint8)
    krita = FakeKrita(scene.Drawing(w, h, [scene.Layer("Paper", rgba)]))
    d = Drawing(krita)
    painter = STYLES[style].painter(d, d.add("It"), guide, there, 1)
    painter.rush = 20
    for _ in painter.paint():
        pass
    now, much = rgba[..., :3], np.zeros((h, w))
    for layer in krita.work.layers[1:]:
        now, much = on_white(layer.rgba, now), np.maximum(much, layer.rgba[..., 3] / 255)
    return now, much


def test_only_the_thing_is_painted_on_paper():
    """if it stands on empty paper, or on something that was there before"""
    guide, there, _ = balloon(W, H, (255, 255, 255))
    krita, _, _ = paint(watercolour.Watercolours, what=(guide, there))
    grain = krita.work["House, paper"].rgba[..., 3]
    thing = guide.min(2) < 250
    assert (grain[thing] > 0).mean() > 0.8
    assert not grain[~ndi.binary_dilation(thing, iterations=2)].any()


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize(("w", "h"), [(420, 300), (130, 90)])
def test_dark_paper(style, w, h):
    """thin paint only makes things darker, so on dark paper there has to be something light below it"""
    guide, there, ball = balloon(w, h, (30, 30, 34))
    now, much = painted_on((30, 30, 34), style, guide, there)
    inside, outside = (
        ndi.binary_erosion(ball, iterations=3),
        ~ndi.binary_dilation(guide.max(2) > 60, iterations=5),
    )
    assert (much[inside] > 0.8).mean() > 0.97 and (much[outside] > 0.1).mean() < 0.01
    wrong = np.linalg.norm(seen(now) - seen(guide), axis=2)
    assert np.median(wrong[inside]) < (12 if style == "ink" else 4)


def test_somebody_who_presses_stop_does_not_have_to_wait(monkeypatch):
    """until all lines are found, and there can be thousands: each time there is one, it looks for that"""
    guide, there = picture()[:2]
    chance, much = np.random.default_rng(0), Image.fromarray(guide)
    begins = chance.uniform(0, (W - 60, H - 60), (300, 2))
    for line in np.hstack([begins, begins + chance.uniform(8, 60, (300, 2))]):
        ImageDraw.Draw(much).line(line.tolist(), (20, 20, 30), 2)
    krita = FakeKrita(scene.Drawing(W, H, [scene.Layer("Paper", np.full((H, W, 4), 255, np.uint8))]))
    d, looked = Drawing(krita), itertools.count()
    monkeypatch.setattr(krita, "check", lambda: next(looked), raising=False)
    painter = STYLES["anime"].painter(d, d.add("It"), np.asarray(much), there, 1)
    assert next(looked) > 2 * len(painter.inks) > 200
    assert not krita.drawn
    list(painter.threads())
    assert next(looked) > 3 * len(painter.inks)


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize(("w", "h"), [(64, 48), (16, 16), (300, 4), (1, 1)])
def test_tiny_canvases(style, w, h):
    guide = np.asarray(Image.fromarray(picture()[0]).resize((w, h), Image.Resampling.BOX))
    _, much = painted_on((255, 255, 255), style, guide, picture()[1])
    assert much.mean() > 0.5


def test_every_style_can_be_chosen():
    assert next(iter(STYLES)) == USUAL
    looks_of = [style.look for style in STYLES.values()]
    assert len(set(looks_of)) == len(STYLES) and len({style.painter for style in STYLES.values()}) == 5

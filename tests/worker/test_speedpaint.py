# SPDX-License-Identifier: GPL-3.0-or-later
"""A painting after a small made-up picture in which it is known what is where: a sky, a hill, and a house
with a window on it. Krita and the models that look at a picture are stand-ins."""

import itertools

import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from start import start

import scene
from fake_krita import FakeKrita
from nyalette_worker import speedpaint, things
from nyalette_worker.drawing import ERASE, Drawing, Rect
from nyalette_worker.hand import seen
from nyalette_worker.pixels import on_white
from nyalette_worker.talk import Refused, Sorry
from nyalette_worker.things import Scene, Thing

W, H = 420, 300
ROUGH = ["Toning the canvas", "Sketching", "Blocking in the big shapes"]
LOOSE = [*ROUGH, "Working out light and shadow", "Bringing up the light"]
STAGES = [*LOOSE[:4], "Painting the details", LOOSE[4], "Painting the finest parts", "Last accents"]


def picture():
    """what it looks like, and what is in it"""
    guide, number = scene.house(W, H)
    sky = Thing(number == 0, 1.0, 0.5, 0.6, 0.1)
    land = Thing(number == 1, 0.6, 0.3, 0.3, 0.2)
    home = Thing(number == 2, 0.2, 0.13, 0.33, 0.9)
    light = Thing(number == 3, 0.18, 0.008, 0.08, 1.0, within=home, part=True)
    focus = np.float32([0.05, 0.12, 0.6, 1.0])[number]
    return guide, Scene([sky, land, home, light], number, focus)


def canvas(paper=(255, 255, 255)):
    rgba = np.empty((H, W, 4), np.uint8)
    rgba[:] = *paper, 255
    return FakeKrita(scene.Drawing(W, H, [scene.Layer("Paper", rgba)]))


def paint(finish="detailed", brushes=None, seed=None, stop_after=None, what=None, paper=(255, 255, 255)):
    krita = canvas(paper)
    krita.brushes = krita.brushes if brushes is None else brushes
    d = Drawing(krita)
    painter = speedpaint.Painter(d, d.add("Painting"), *(what or picture()), seed)
    said = list(itertools.islice(painter.paint(finish), stop_after))
    return krita, painter, said


@pytest.fixture(scope="module")
def painting():
    return paint()


def off(krita):
    """how far the painting is from the picture, everywhere, as people see it"""
    now = on_white(krita.work["Painting"].rgba)
    return np.linalg.norm(seen(now) - seen(picture()[0]), axis=2)


def test_one_stage_after_the_other(painting):
    krita, painter, said = painting
    assert [stage for stage, _ in itertools.groupby(said)] == STAGES
    assert painter.strokes == sum(len(d["lines"]) for d in krita.drawn)
    assert 300 < painter.strokes < 3000, "a person makes about fifty in a minute"
    assert (krita.work["Paper"].rgba == 255).all(), "nothing but its own layer has changed"


def test_nothing_of_the_paper_is_left(painting):
    alpha = painting[0].work["Painting"].rgba[..., 3]
    assert (alpha == 255).mean() > 0.995


def test_it_shows_what_the_picture_shows(painting):
    _, s = picture()
    wrong = off(painting[0])
    sky, land, home, light = (wrong[t.mask] for t in s.things)
    assert np.median(light) < 6 and np.median(home) < 6
    assert np.median(sky) < 9 and np.median(land) < 9
    plain = np.linalg.norm(seen(picture()[0]) - seen(picture()[0]).mean((0, 1)), axis=2)
    assert wrong.mean() < plain.mean() / 3


def test_large_brushes_first_and_small_ones_only_where_people_look(painting):
    krita, _, _ = painting
    side = (W * H) ** 0.5
    sizes = [np.mean(d["size"]) / side for d in krita.drawn]
    third = len(sizes) // 3
    assert np.median(sizes[:third]) > 2 * np.median(sizes[-third:])
    small = [d["lines"] for d in krita.drawn if d["brush"] == "round" and np.mean(d["size"]) < 0.007 * side]
    at = np.array([line[:, :2].mean(0) for lines in small for line in lines])
    house = (abs(at[:, 0] - 260) < 75) & (at[:, 1] > 75) & (at[:, 1] < 245)
    assert len(at) > 20 and house.mean() > 0.9


def test_where_there_is_nothing_to_see_strokes_run_along_the_thing():
    """also with small brushes, which work on several things at once"""
    guide, s = picture()
    guide[:] = 120, 140, 160
    ways = 0.0, 1.2, -0.6, 0.3
    for thing, way in zip(s.things, ways, strict=True):
        thing.lean = way
    d = Drawing(canvas())
    area = speedpaint.Painter(d, d.add("Painting"), guide, s).area(np.ones((H, W), bool), 0.01, 3, 3)
    off = np.angle(np.exp(2j * (area.angle - np.array(ways)[s.number]))) / 2  # there and back is the same way
    assert np.abs(off).max() < 0.05


def test_what_is_far_away_comes_first():
    """a hill is painted over the sky, and a house over both"""
    krita, _, said = paint("rough")
    began = said.index(STAGES[2])
    where = np.array(
        [np.mean([line[:, :2].mean(0) for line in d["lines"]], axis=0) for d in krita.drawn[began:]]
    )
    number = picture()[1].number
    x, y = where.astype(int).T
    order = number[y.clip(0, H - 1), x.clip(0, W - 1)].clip(0, 2)
    first = [np.flatnonzero(order == i).mean() for i in range(3)]
    assert first == sorted(first)


def test_the_light_comes_up_late(painting):
    """until then every colour stays closer to that of the canvas"""
    krita, _, said = painting
    began = said.index("Bringing up the light")
    assert 0.35 < began / len(said) < 0.8
    guide, s = picture()
    before, after = (on_white(k.work["Painting"].rgba) for k in (paint(stop_after=began)[0], krita))
    before, after, want = (seen(x)[..., 0] for x in (before, after, guide))
    window = s.things[3].mask & (want > 80)
    assert np.median(after[window]) > np.median(before[window]) + 5
    assert before.std() < 0.85 * want.std()


def test_the_last_light(painting):
    """the brightest place that is quiet waits for the end, and the small brushes don't"""
    krita, painter, said = painting
    sky, _, home, _ = painter.scene.things
    assert painter.waits is sky
    before = off(paint(stop_after=said.index("Last accents"))[0])
    after = off(krita)
    assert before[sky.mask].mean() > after[sky.mask].mean() + 1.5
    assert before[home.mask].mean() < after[home.mask].mean() + 0.5


def test_a_wall_and_nothing_else():
    """no place is better than another, and there is hardly anything to do"""
    krita, wall = canvas(), np.full((H, W, 3), 200, np.uint8)
    d, number = Drawing(krita), np.zeros((H, W), int)
    one = Scene([Thing(number == 0, 1.0, 1.0, 1.0, 1.0)], number, np.zeros((H, W), np.float32))
    painter = speedpaint.Painter(d, d.add("Painting"), wall, one)
    assert list(painter.paint())[-1] == "Bringing up the light", "no details and no accents"
    now = seen(on_white(krita.work["Painting"].rgba))
    assert np.linalg.norm(now - seen(wall), axis=2).mean() < 3


def balloon(paper, clear=False):
    """a balloon that stands on empty paper. Nobody has found its string so far. clear: it is a white one, and
    the picture says where it is"""
    guide, number = scene.balloon(W, H, paper)
    under = np.full_like(guide, paper)
    if clear:
        guide[number == 1] = 40 + 0.84 * guide[number == 1].mean(1, keepdims=True)
        guide = np.dstack([guide, np.where(number > 0, 255, 0).astype(np.uint8)])
    bare, colour = things.paper(guide, under, number.shape)
    found = np.where(number == 1, 2, 1).astype(np.int32)
    assert things.standing_on(bare, found, 2) == 3
    parts = []
    for i, (far, main) in enumerate(((1.0, 0.0), (0.5, 1.0), (0.4, 0.5)), 1):
        mask = found == i
        lean = things.leaning(mask)
        parts.append(Thing(mask, far, mask.mean(), things.roomy(mask), main, lean=lean, bare=i == 1))
    return guide, Scene(parts, found - 1, np.float32([0.05, 0.9, 0.5])[found - 1], bare, colour)


PAPERS = {
    "white": ((255, 255, 255), False),
    "beige": ((236, 224, 200), False),
    "clear": ((255, 255, 255), True),
}


@pytest.fixture(scope="module", params=PAPERS)
def on_paper(request):
    paper, clear = PAPERS[request.param]
    what = balloon(paper, clear)
    krita, _, said = paint(what=what, paper=paper)
    return krita, said, what[0][..., :3], scene.balloon(W, H)[1], paper


def test_empty_paper_stays_empty(on_paper):
    krita, said, _, number, paper = on_paper
    assert [stage for stage, _ in itertools.groupby(said)] == STAGES[1:], "nobody tones it"
    alpha = krita.work["Painting"].rgba[..., 3]
    assert (alpha[ndi.distance_transform_edt(number == 0) > 3] > 0).mean() < 0.001
    assert (krita.work["Paper"].rgba == [*paper, 255]).all()
    colours = np.concatenate([np.ravel(d["colour"]) for d in krita.drawn])
    assert (colours == ERASE).any(), "what got onto it has been taken away again"


def test_what_stands_on_it_is_whole(on_paper):
    krita, _, guide, number, paper = on_paper
    alpha = krita.work["Painting"].rgba[..., 3]
    assert (alpha[ndi.binary_erosion(number == 1, iterations=2)] == 255).mean() > 0.999
    rows = np.nonzero((number == 2).any(1))[0][2:-2]
    wide = (alpha[rows] > 127).sum(1)
    assert wide.min() >= 3 and wide.max() <= 9, "the string is in one piece, and it is still a string"
    middle = (number == 2) & (ndi.distance_transform_edt(number == 2) >= 2)
    string = seen(krita.work["Painting"].rgba[..., :3][middle]).mean(0)
    assert np.linalg.norm(string - seen(guide[middle]).mean(0)) < 5, "and no paper is mixed into its colour"
    off = np.linalg.norm(seen(on_white(krita.work["Painting"].rgba, paper)) - seen(guide), axis=2)
    edge = ndi.binary_dilation(number > 0, iterations=3) & ~ndi.binary_erosion(number > 0, iterations=3)
    assert (off[edge] > 20).mean() < 0.12, "with clean edges"


@pytest.fixture(scope="module")
def furry():
    """a ball of fur with two whiskers on empty paper: the painter who is to paint it, how far every place is
    from the middle of the ball, where its whiskers are, and the drawing"""
    w, h, k, paper, fur = 1200, 900, 4, (236, 224, 200), (120, 70, 40)
    image = Image.new("RGB", (w * k, h * k), paper)
    pen, whiskers = ImageDraw.Draw(image), Image.new("1", (w, h))
    pen.ellipse([k * v for v in (350, 200, 850, 700)], fur)
    for a in np.linspace(0, 2 * np.pi, 220, endpoint=False):  # teeth, 7 pixels wide and 9 long
        tip, *foot = (
            (k * (600 + r * np.cos(a + b)), k * (450 + r * np.sin(a + b)))
            for r, b in ((259, 0), (249, -0.014), (249, 0.014))
        )
        pen.polygon([tip, *foot], fur)
    for y in (400, 500):
        line = [(845, 450), (1000, y)]
        pen.line([(k * a, k * b) for a, b in line], (60, 40, 30), 3 * k)
        ImageDraw.Draw(whiskers).line(line, 1, 3)
    guide = np.asarray(image.resize((w, h), Image.Resampling.BOX))
    y, x = np.mgrid[:h, :w]
    away = np.hypot(x - 600, y - 450)
    bare, colour = things.paper(guide, np.full_like(guide, paper), (480, 640))
    parts = [Thing(bare, 1.0, 0.8, 0.5, 0.0, bare=True), Thing(~bare, 0.5, 0.2, 0.5, 1.0)]
    here = Scene(parts, (~bare).astype(np.int32), np.full(bare.shape, 0.9), bare, colour)
    empty = np.full((h, w, 4), (*paper, 255), np.uint8)
    krita = FakeKrita(scene.Drawing(w, h, [scene.Layer("Paper", empty)]))
    d = Drawing(krita)
    whiskers = np.asarray(whiskers) & (away > 262)
    return speedpaint.Painter(d, d.add("Painting"), guide, here), away, whiskers, krita


def test_fur_gets_a_calm_edge(furry):
    painter, away, whiskers, _ = furry
    ball = ~painter.bare & ~painter.thin
    edge = ball & ~ndi.binary_erosion(ball)
    circle = 4 * 2**0.5 * 254  # with every tooth in it, the edge is 2.8 times as long
    assert edge.sum() < 1.25 * circle
    fur = ball & ~ndi.binary_dilation(whiskers, iterations=30)  # they begin on it
    assert ball[away < 249].all() and not fur[away > 260].any()
    picture = np.asarray(painter.guide)
    assert np.abs(picture[fur].astype(int) - (120, 70, 40)).max() < 25, "with the colour of fur up to there"
    assert (picture[painter.bare] == (236, 224, 200)).all()


def test_whiskers_are_drawn_with_a_pen(furry):
    painter, away, whiskers, krita = furry
    assert painter.thin[whiskers].mean() > 0.9 and not painter.thin[away < 249].any()
    area = painter.area(~painter.scene.bare, speedpaint.SMALLEST, 1, 1, close=True)
    rows, columns = area.rect.cut
    assert not area.may[painter.thin[rows, columns]].any(), "no brush touches them"
    sketched = np.array([[866, 457, 1], [998, 499.5, 1]])
    painter.send("Sketching", "pencil", [(sketched, speedpaint.PENCIL * painter.side, (0, 0, 255))])
    before = len(krita.drawn)
    assert set(painter.lines()) == {STAGES[-1]}
    colours = np.concatenate([np.ravel(d["colour"]) for d in krita.drawn[before:]])
    assert (colours != ERASE).sum() == 2, "each in one go"
    assert (colours == ERASE).argmin() == (colours == ERASE).sum(), "after everything has been rubbed out"
    rgba = krita.work["Painting"].rgba
    alpha = rgba[..., 3] > 127
    assert alpha[whiskers].mean() > 0.9 and alpha[whiskers & (away > 390)].any(), "up to their ends"
    assert not alpha[~ndi.binary_dilation(whiskers, iterations=2) & (away > 262)].any()
    assert not (alpha & (rgba[..., 2] > 120)).any(), "nothing is left of the sketch"


@pytest.mark.parametrize("gap", [5, 8])
def test_between_the_teeth_of_a_comb_is_empty_paper(gap):
    """a narrow gap with something dark on both sides is not within an outline if it is open at one end"""
    w, h, k = 900, 700, 4
    image = Image.new("RGB", (w * k, h * k), "white")
    pen, gaps = ImageDraw.Draw(image), np.zeros((h, w), bool)
    pen.rectangle([200 * k, 150 * k, 700 * k, 190 * k], (70, 50, 40))
    for x in range(200, 690, 6 + gap):
        pen.rectangle([x * k, 190 * k, (x + 6) * k - 1, 480 * k], (70, 50, 40))
        gaps[200:470, x + 7 : x + 5 + gap] = True
    guide = np.asarray(image.resize((w, h), Image.Resampling.BOX))
    bare, colour = things.paper(guide, np.full((h, w, 3), 255, np.uint8), (373, 480))
    parts = [Thing(bare, 1.0, 0.7, 0.5, 0.0, bare=True), Thing(~bare, 0.5, 0.3, 0.5, 1.0)]
    here = Scene(parts, (~bare).astype(np.int32), np.full(bare.shape, 0.9), bare, colour)
    _, bare, _ = speedpaint.cut_out(Image.fromarray(guide), here, (w, h))
    assert bare[gaps].mean() > 0.97


@pytest.mark.parametrize("inside", [(250, 226, 208), (255, 255, 255)])
@pytest.mark.parametrize("clear", [False, True])
def test_within_an_outline_is_no_empty_paper(inside, clear):
    """a ring with dark outlines, as pale as the paper or nearly so. If the picture says where the paper is,
    there is some in its hole, too"""
    w, h, k, ink = 900, 700, 4, (60, 36, 30)
    image = Image.new("RGB", (w * k, h * k), "white")
    pen = ImageDraw.Draw(image)
    for r, colour in ((200, inside), (12, (255, 255, 255))):
        pen.ellipse([k * v for v in (450 - r, 350 - r, 450 + r, 350 + r)], colour, ink, 4 * k)
    guide = np.asarray(image.resize((w, h), Image.Resampling.BOX))
    y, x = np.mgrid[:h, :w]
    away = np.hypot(x - 449.5, y - 349.5)
    hole = (away < 7.5) & clear
    if clear:
        guide = np.dstack([guide, np.where((away > 200) | hole, 0, 255).astype(np.uint8)])
    bare, colour = things.paper(guide, np.full((h, w, 3), 255, np.uint8), (373, 480))
    parts = [Thing(bare, 1.0, 0.7, 0.5, 0.0, bare=True), Thing(~bare, 0.5, 0.3, 0.5, 1.0)]
    here = Scene(parts, (~bare).astype(np.int32), np.full(bare.shape, 0.9), bare, colour)
    picture, bare, thin = speedpaint.cut_out(Image.fromarray(guide), here, (w, h))
    ring = (away < 199) & (away > 14)
    assert not bare[ring].any() and not thin.any()
    assert bare[away > 202].all() and bare[hole & (away < 5)].all()
    picture = np.asarray(picture).astype(int)
    pale, line = (away < 194) & (away > 18), (away > 197) & (away < 199)
    assert np.abs(picture[pale] - inside).max() < 12, "and the line gets no wider"
    assert np.abs(picture[line] - ink).max() < 12


def test_there_is_no_time_for_everything_in_a_busy_picture():
    guide, s = picture()
    chance = np.random.default_rng(1)
    guide[:] = chance.integers(20, 235, (H // 3, W // 3, 3)).repeat(3, 0).repeat(3, 1)
    s.focus = np.full((H, W), 0.7, np.float32)
    d = Drawing(canvas())
    painter = speedpaint.Painter(d, d.add("Painting"), guide, s)
    painter.closely, painter.rush = True, 40
    for stage, most in ((painter.details, 400 + 320), (painter.finest, 500 + 450 + 750 + 2 * 80)):
        before = painter.strokes
        assert list(stage())
        spots = len(painter.spots(things.LOOKED_AT))
        assert 0.7 * most < painter.strokes - before <= most + 3 * spots


@pytest.mark.parametrize("finish", ["loose", "detailed"])
def test_no_colour_stays_held_back(finish, painting):
    """not even in a loose painting, where no small brushes finish what people look at"""
    krita = painting[0] if finish == "detailed" else paint(finish)[0]
    guide, s = picture()
    now, want = (seen(x)[..., 0] for x in (on_white(krita.work["Painting"].rgba), guide))
    bright = [np.quantile(now[t.mask], 0.7) - np.quantile(want[t.mask], 0.7) for t in s.things]
    assert max(abs(x) for x in bright) < 4, bright
    assert now.std() > 0.93 * want.std()


@pytest.mark.parametrize(("finish", "stages"), [("rough", ROUGH), ("loose", LOOSE)])
def test_how_far_it_goes(finish, stages, painting):
    krita, painter, said = paint(finish)
    assert [stage for stage, _ in itertools.groupby(said)] == stages
    assert off(krita).mean() > off(painting[0]).mean()
    assert painter.strokes < painting[1].strokes


def test_the_same_again():
    one, two = (paint("rough", seed=4)[0].work["Painting"].rgba for _ in range(2))
    assert (one == two).all()
    assert (paint("rough", seed=5)[0].work["Painting"].rgba != one).any()


def test_without_some_of_the_brushes():
    left = ["ink", "soft", "marker"]
    krita, _, said = paint(brushes=left)
    assert {d["brush"] for d in krita.drawn} == set(left)
    assert [stage for stage, _ in itertools.groupby(said)] == STAGES
    assert np.median(off(krita)[picture()[1].things[2].mask]) < 7


def test_whoever_stops_asking_has_stopped_it():
    krita, painter, _ = paint(stop_after=30)
    assert len(krita.drawn) == 30 and painter.strokes == 30


# ---- the tool
class Pictures:
    """stands in for the image model"""

    whose = "Gemini"

    def __init__(self):
        self.asked, self.used = [], {"output_tokens": 1000}

    def make(self, words, w, h, like=None, paper=None):
        self.asked.append((words, w, h, like))
        self.paper = paper
        return picture()[0]


@pytest.fixture
def tool(eye, monkeypatch):
    krita, t = start(eye, canvas().start)
    t.pictures = Pictures()
    monkeypatch.setattr(things, "look", lambda *_: picture()[1])
    return krita, t


HOUSE = {"picture": "a house on a hill", "layer": "House", "alone": False}


def test_a_painting(tool):
    krita, t = tool
    said = t.run("speedpaint", {**HOUSE, "finish": "rough"})
    [(words, w, h, like)] = t.pictures.asked
    assert words.startswith("a house on a hill\n") and "No text" in words and "the whole canvas" in words
    assert (w, h) == (W, H) and like is None
    assert [x.name for x in krita.work.layers] == ["Paper", "House"]
    strokes = sum(len(d["lines"]) for d in krita.drawn)
    assert said == f"painted {strokes} strokes on 'House'"
    lines = {m["n"]: m for m in krita.said if m["what"] == "step"}
    assert [m["text"] for m in lines.values()] == [
        "Imagining the picture",
        "Looking at what is where",
        *ROUGH,
    ]
    assert all(m["done"] for m in lines.values())
    assert next(iter(lines.values()))["more"] == "Gemini", "they have to see who gets their words"
    assert sum(int(m["more"].split()[0]) for m in list(lines.values())[2:]) == strokes
    [log] = [m for m in krita.said if m["what"] == "log"]
    assert log["picture"] == "a house on a hill" and log["tokens"] == {"output_tokens": 1000}
    assert log["by"] == "Gemini"


def test_the_paper_that_it_is_painted_on(eye, monkeypatch):
    _, t = start(eye, canvas((236, 224, 200)).start)
    t.pictures, looked = Pictures(), []
    monkeypatch.setattr(things, "look", lambda *all: looked.append(all) or picture()[1])
    t.run("speedpaint", {**HOUSE, "finish": "rough"})
    assert t.pictures.paper == (236, 224, 200), "the image model gets an empty canvas of the same colour"
    [(_, _, _, under, alone)] = looked
    assert under.shape == (H, W, 3) and (under == [236, 224, 200]).all(), "and so does whoever looks at it"
    assert not alone


def test_only_one_thing(eye, monkeypatch):
    _, t = start(eye, canvas().start)
    t.pictures, looked = Pictures(), []
    monkeypatch.setattr(things, "look", lambda *all: looked.append(all) or picture()[1])
    t.run("speedpaint", {**HOUSE, "alone": True, "finish": "rough"})
    [(words, *_)] = t.pictures.asked
    assert "nothing behind it" in words and "whole canvas" not in words
    assert looked[0][4] is True


def line(t, layer, y):
    how = {"layer": layer, "brush": "ink", "size": 0.03, "colour": "#000000"}
    t.run("draw", {**how, "strokes": [f"100,{y},9 900,{y},9"]})


def test_after_the_drawing_and_below_it(tool):
    krita, t = tool
    line(t, "Colour", 300)
    line(t, "Lines", 700)
    t.run("speedpaint", {**HOUSE, "finish": "rough", "like_drawing": True, "under": "Lines"})
    assert [x.name for x in krita.work.layers] == ["Paper", "Colour", "House", "Lines"]
    [(*_, like)] = t.pictures.asked
    h, w = like.shape[:2]
    assert like.shape[2] == 3 and like[int(0.3 * h), w // 2].max() < 60, "it comes along"
    assert (like[int(0.6 * h) :] == 255).all(), "but not what lies above the painting"


@pytest.mark.parametrize("hide", [None, "Flower", "Paper"])
@pytest.mark.parametrize("under", ["Paper", "Colour", "Lines", "Flower", "Bee"])
def test_the_picture_below_a_layer(eye, under, hide):
    d = scene.read(scene.make("flower"))
    d.group("Flower", "Colour", "Lines")
    d["Flower"].opacity, d["Lines"].opacity = 0.7, 0.5
    if hide:
        d[hide].visible = False
    _, t = start(eye, d)
    got = t.below(t.d.add("New", "below", t.d.named(under)))
    names = [x.name for x in d.layers]
    parts = [x for x in d.layers[: names.index(under)] if x.name != "Flower" and x.name != hide]
    parts = [x for x in parts if not (hide == "Flower" and x.name in ("Colour", "Lines"))]
    want = [scene.Layer(x.name, x.rgba, opacity=x.opacity * (0.7 if x.depth > 1 else 1)) for x in parts]
    want = on_white(scene.flat(scene.Drawing(d.w, d.h, want)))
    assert np.abs(got.astype(int) - want).max() <= 2


def on_a_wall():
    """a drawing on paper: a flower with lines of its own, a bee beside it, and a dot that touches it"""
    d = scene.Drawing(W, H, [])
    d.layer("Paper").rgba[:] = 255
    flower = scene.ring(150, 150, 70, 60)
    scene.fill(d.layer("Colour"), flower, (242, 150, 178))
    scene.stroke(d.layer("Lines"), flower, 7, closed=True)
    scene.fill(d.layer("Bee"), scene.ring(330, 80, 25, 20), (250, 206, 92))
    scene.fill(d.layer("Dot"), scene.ring(222, 150, 4, 4), (20, 20, 20))
    return d


def test_old_lines_do_not_look_out(eye):
    _, t = start(eye, on_a_wall())
    new = t.d.add("New")
    names = lambda: [x.name for x in t.replaced(new)]  # noqa: E731
    assert names() == [], "nothing has been painted yet"
    a = scene.Layer("New", np.zeros((H, W, 4), np.uint8))
    scene.fill(a, scene.ring(150, 150, 68, 58), (200, 90, 120))
    t.d.put(new, Rect(0, 0, W, H), a.rgba)
    assert names() == ["Colour", "Lines"], "and nothing else, not even what touches it"
    t.d.set(t.d.named("Lines"), visible=False)
    assert names() == ["Colour"]
    scene.fill(a, scene.ring(150, 150, 80, 70), (200, 90, 120))
    t.d.put(new, Rect(0, 0, W, H), a.rgba)
    assert names() == [], "nothing looks out any more"


def test_they_are_hidden_and_it_says_so(eye, monkeypatch):
    krita, t = start(eye, on_a_wall())
    t.pictures = Pictures()
    monkeypatch.setattr(things, "look", lambda *_: picture()[1])
    monkeypatch.setattr(t, "replaced", lambda new: [t.d.named("Colour"), t.d.named("Lines")])
    said = t.run("speedpaint", {**HOUSE, "finish": "rough", "like_drawing": True, "under": "Bee"})
    assert said.endswith("strokes on 'House' and hid Colour, Lines")
    assert t.hid == ["Colour", "Lines"], "their ids, which are the same here"
    shown = {x.name for x in krita.work.layers if x.visible}
    assert shown == {"Paper", "House", "Bee", "Dot"}
    last = [m for m in krita.said if m["what"] == "step"][-1]
    assert (last["text"], last["more"], last["done"]) == ("Hiding what it replaces", "Colour, Lines", True)
    t.run("speedpaint", {**HOUSE, "layer": "Another", "finish": "rough"})
    assert {x.name for x in krita.work.layers if x.visible} == shown | {"Another"}, (
        "it wasn't made after them"
    )


def test_what_is_hidden_does_not_come_along(tool):
    _, t = tool
    line(t, "Colour", 300)
    line(t, "Lines", 700)
    t.run("layer", {"layer": "Lines", "visible": False})
    t.run("speedpaint", {**HOUSE, "finish": "rough", "like_drawing": True})
    line(t, "Top", 500)
    t.run(
        "speedpaint", {**HOUSE, "layer": "Again", "finish": "rough", "like_drawing": True, "under": "Colour"}
    )
    (*_, first), (*_, second) = t.pictures.asked
    h, w = first.shape[:2]
    assert first[int(0.3 * h), w // 2].max() < 60 and (first[int(0.6 * h) :] == 255).all()
    assert (second == 255).all()


@pytest.mark.parametrize(
    ("wrong", "why"),
    [
        ({"layer": "paper"}, "there is a layer 'paper' already"),
        ({"picture": " "}, "picture has to describe"),
        ({"under": "Moon"}, "Moon"),
        ({"finish": "perfect"}, "finish has to be one of"),
    ],
)
def test_a_mistake_costs_no_picture(tool, wrong, why):
    krita, t = tool
    with pytest.raises((ValueError, Refused), match=why):
        t.run("speedpaint", {**HOUSE, **wrong})
    assert t.pictures.asked == [] and [x.name for x in krita.work.layers] == ["Paper"]


def test_no_picture_no_painting(tool):
    krita, t = tool

    def nobody(*_):
        raise Sorry("I can't reach it.")

    t.pictures.make = nobody
    with pytest.raises(Sorry):
        t.run("speedpaint", HOUSE)
    assert [x.name for x in krita.work.layers] == ["Paper"], "not even an empty layer is left"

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
from nyalette_worker.styles import STYLES
from nyalette_worker.talk import Refused, Sorry
from nyalette_worker.things import Scene, Thing

W, H = 420, 300
ROUGH = ["Toning the canvas", "Sketching", "Blocking in the big shapes"]
LOOSE = [*ROUGH, "Working out light and shadow", "Bringing up the light"]
FINISHED = ["Finishing one thing after the other", "Painting the details", "Adding the last light"]
THIN = "Drawing the thin lines"
STAGES = [*LOOSE[:4], *FINISHED, "Last accents"]
ON_PAPER = [x for x in STAGES if x not in (STAGES[0], FINISHED[2])]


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
    assert 1500 < painter.strokes < 9000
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


def test_large_brushes_first_and_the_last_ones_where_people_look(painting):
    krita, _, said = painting
    sizes = [np.mean(d["size"]) for d in krita.drawn]
    third = len(sizes) // 3
    assert np.median(sizes[:third]) > 2 * np.median(sizes[-third:])

    def where(does):
        """how many small strokes there are on the house and beside it, for every place there is"""
        drawn = [d for d, stage in zip(krita.drawn, said, strict=True) if stage in does]
        small = [d for d in drawn if d["brush"] == "round" and np.mean(d["size"]) < 0.007 * (W * H) ** 0.5]
        x, y = np.array([line[:, :2].mean(0) for d in small for line in d["lines"]]).T
        house = (abs(x - 260) < 75) & (y > 75) & (y < 245)
        return house.sum() / (150 * 170), (~house).sum() / (W * H - 150 * 170)

    on, beside = where(FINISHED[1:2])
    assert on > 30 * beside
    on, beside = where(FINISHED)
    assert on > 1.5 * beside > 0, "but there are some everywhere"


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
    began = said.index(FINISHED[0])
    assert 0.3 < began / len(said) < 0.8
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
    before = off(paint(stop_after=said.index("Adding the last light"))[0])
    after = off(krita)
    assert before[sky.mask].mean() > after[sky.mask].mean() + 1.5
    assert before[home.mask].mean() < after[home.mask].mean() + 0.5


def test_a_wall_and_nothing_else():
    """no place is better than another, and there is hardly anything to do"""
    krita, wall = canvas(), np.full((H, W, 3), 200, np.uint8)
    d, number = Drawing(krita), np.zeros((H, W), int)
    one = Scene([Thing(number == 0, 1.0, 1.0, 1.0, 1.0)], number, np.zeros((H, W), np.float32))
    painter = speedpaint.Painter(d, d.add("Painting"), wall, one)
    said = list(painter.paint())
    assert "Last accents" not in said and said.count("Painting the details") < 10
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
    assert [stage for stage, _ in itertools.groupby(said)] == ON_PAPER, "nobody tones it"
    alpha = krita.work["Painting"].rgba[..., 3]
    assert (alpha[ndi.distance_transform_edt(number == 0) > 3] > 0).mean() < 0.001
    assert (krita.work["Paper"].rgba == [*paper, 255]).all()
    colours = np.concatenate([np.ravel(d["colour"]) for d in krita.drawn])
    assert (colours == ERASE).any(), "what got onto it has been taken away again"


def test_what_stands_on_it_is_whole(on_paper):
    krita, _, guide, number, paper = on_paper
    alpha = krita.work["Painting"].rgba[..., 3]
    assert (alpha[ndi.binary_erosion(number == 1, iterations=2)] > 247).mean() > 0.999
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


@pytest.mark.parametrize("brushes", [speedpaint.AROUND, speedpaint.CLOSELY])
def test_nobody_paints_every_thread(brushes):
    """in a busy picture only the best strokes are made, and that is about the same number everywhere"""
    guide, s = picture()
    chance = np.random.default_rng(1)
    guide[:] = chance.integers(20, 235, (H // 3, W // 3, 3)).repeat(3, 0).repeat(3, 1)
    d = Drawing(canvas())
    painter = speedpaint.Painter(d, d.add("Painting"), guide, s)
    painter.rush = 40
    for place in (np.arange(W) < W // 3, np.arange(W) >= W // 3):
        before, place = painter.strokes, np.broadcast_to(place, (H, W))
        assert list(painter.closer("", place, brushes, 2, 2))
        most = sum(share * place.mean() / size**2 for size, share in brushes)
        assert 0.7 * most < painter.strokes - before <= 1.5 * most + 2 * len(brushes)


def test_places_that_a_hand_reaches():
    painter = paint("rough")[1]
    mask = np.zeros((H, W), bool)
    mask[40:260, 30:200] = mask[100:200, 200:400] = True
    places = painter.places(mask)
    assert (np.sum(places, 0) == mask).all(), "all of it, and nothing twice"
    assert len(places) == round(mask.mean() / speedpaint.REACH**2)
    far = [np.ptp(np.argwhere(place), axis=0).max() / (W * H) ** 0.5 for place in places]
    assert max(far) < 2.2 * speedpaint.REACH
    assert painter.places(mask & False) == []


def night():
    """the same house, but it is dark"""
    guide, s = picture()
    return (guide * 0.22).astype(np.uint8), s


def test_nobody_begins_on_a_dark_canvas():
    """and nothing of that is left at the end"""
    what = night()
    krita, _, said = paint(what=what)
    toned, _, _ = paint(what=what, stop_after=said.index("Sketching"))
    light, dark = (seen(x)[..., 0] for x in (on_white(toned.work["Painting"].rgba), what[0]))
    assert dark.mean() < 35 and 50 < np.median(light) < 66
    wrong = np.linalg.norm(seen(on_white(krita.work["Painting"].rgba)) - seen(what[0]), axis=2)
    assert np.median(wrong) < 3 and (wrong > 12).mean() < 0.02


def test_thin_lines_are_drawn_in_one_go_after_all_brushes():
    """wires in front of the sky, which gets its light last"""
    guide, s = picture()
    image, wires = Image.fromarray(guide), Image.new("1", (W, H))
    for y, colour in ((40, (30, 26, 30)), (62, (250, 250, 250))):
        for x in (image, wires):
            ImageDraw.Draw(x).line([(20, y), (400, y + 25)], colour if x is image else 1, 2)
    krita, _, said = paint(what=(np.asarray(image), s))
    drawn = [d for d, does in zip(krita.drawn, said, strict=True) if does == THIN]
    assert said.index(THIN) > said.index("Adding the last light")
    long = [np.ptp(line[:, 0]) for d in drawn for line in d["lines"]]
    assert len([x for x in long if x > 330]) == 2, "each in one go"
    now, wires = seen(on_white(krita.work["Painting"].rgba)), np.asarray(wires)
    assert np.median(np.linalg.norm(now - seen(np.asarray(image)), axis=2)[wires]) < 8


def test_a_thin_line_makes_what_it_goes_over_better():
    """it has one colour, and what it follows may have several: then it stays as the brushes have left it"""
    guide, s = picture()
    image = Image.fromarray(guide)
    for x in range(20, 400, 20):
        ImageDraw.Draw(image).line([(x, 40), (x + 19, 40)], [(190, 30, 40), (20, 90, 60)][x // 20 % 2], 2)
    guide = np.asarray(image)
    krita, _, said = paint(what=(guide, s))
    begins = said.index(THIN) if THIN in said else len(said)
    before, _, _ = paint(what=(guide, s), stop_after=begins)
    at = np.zeros((H, W), bool)
    at[38:43, 20:400] = True
    looks = [seen(on_white(k.work["Painting"].rgba)) for k in (before, krita)]
    was, now = (np.linalg.norm(look - seen(guide), axis=2)[at].mean() for look in looks)
    assert now < was + 0.1


@pytest.mark.parametrize("finish", ["loose", "detailed"])
def test_no_colour_stays_held_back(finish, painting):
    """not even in a loose painting, where no small brushes finish what people look at"""
    krita = painting[0] if finish == "detailed" else paint(finish)[0]
    guide, s = picture()
    now, want = (seen(x)[..., 0] for x in (on_white(krita.work["Painting"].rgba), guide))
    bright = [np.quantile(now[t.mask], 0.7) - np.quantile(want[t.mask], 0.7) for t in s.things]
    assert max(abs(x) for x in bright) < 5, bright  # it would be 8 and more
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


@pytest.mark.parametrize("style", STYLES)
def test_a_style_decides_who_paints_and_what_to_ask_for(tool, style):
    krita, t = tool
    said = t.run("speedpaint", {**HOUSE, "finish": "rough", "style": style})
    [(words, *_)] = t.pictures.asked
    assert STYLES[style].look in words and "No text" in words and "the whole canvas" in words
    assert all(other.look not in words for name, other in STYLES.items() if name != style)
    names = [x.name for x in krita.work.layers][1:]
    painted = ["House", "House, lines"] if style in ("anime", "ink") else ["House"]
    paper = ["House, paper"] * (style == "watercolour")
    assert names == painted + paper
    strokes = sum(len(d["lines"]) for d in krita.drawn)
    on = ", ".join(map(repr, painted)) + "; 'House, paper' is the grain of the paper" * len(paper)
    assert said == f"painted {strokes} strokes on {on}"


def test_old_lines_may_be_covered_by_new_lines(eye):
    """an illustration has several layers, and what one of them covers doesn't look out"""
    here = on_a_wall()
    here.layers.pop()  # without the dot, which only touches the flower
    _, t = start(eye, here)
    d, flat, lines = t.d, t.d.add("New"), t.d.add("New, lines")
    a, b = (scene.Layer(x, np.zeros((H, W, 4), np.uint8)) for x in ("New", "New, lines"))
    scene.fill(a, scene.ring(150, 150, 68, 58), (200, 90, 120))
    scene.stroke(b, scene.ring(150, 150, 70, 60), 12, closed=True)
    for layer, new in (flat, a), (lines, b):
        d.put(layer, Rect(0, 0, W, H), new.rgba)
    assert [x.name for x in t.replaced(flat)] == ["Colour", "Lines"]
    assert t.replaced(flat, lines) == []


def test_all_layers_of_an_old_painting_go_with_it(eye):
    """also a few lights at its edge, and the grain of its paper, which is hardly there. But what only has
    such a name stays"""
    layers = [scene.Layer(x, np.zeros((H, W, 4), np.uint8)) for x in ("Ball", "Ball, light", "Ball, paper")]
    scene.fill(layers[0], scene.ring(150, 150, 70, 60), (200, 90, 120))
    edge = ndi.binary_erosion(layers[0].rgba[..., 3] > 127, iterations=5)
    layers[1].rgba[(layers[0].rgba[..., 3] > 127) & ~edge] = 255, 250, 240, 255
    layers[2].rgba[layers[0].rgba[..., 3] > 127] = 0, 0, 0, 20
    elsewhere = scene.Layer("Ball, lines", np.zeros((H, W, 4), np.uint8))
    scene.stroke(elsewhere, [(20, 20), (120, 30)], 6)
    _, t = start(eye, scene.Drawing(W, H, [*canvas().start.layers[:1], *layers, elsewhere]))
    new, smaller = t.d.add("New"), scene.Layer("New", np.zeros((H, W, 4), np.uint8))
    scene.fill(smaller, scene.ring(150, 150, 66, 56), (90, 120, 200))
    t.d.put(new, Rect(0, 0, W, H), smaller.rgba)
    assert [x.name for x in t.replaced(new)] == ["Ball", "Ball, light", "Ball, paper"]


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
        ({"style": "cubist"}, "style has to be one of"),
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

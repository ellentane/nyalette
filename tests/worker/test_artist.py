# SPDX-License-Identifier: GPL-3.0-or-later
"""The artist who paints as people do, after a small made-up picture in which it is known what is where. Krita
and the assistant are stand-ins: see ../knows.py for what the assistant says."""

import io
import itertools
import threading
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from scipy import ndimage as ndi

import knows
import scene
from fake_krita import FakeKrita
from nyalette_worker import artist, tools
from nyalette_worker import film as films
from nyalette_worker.artist import judge, painter, study
from nyalette_worker.artist.page import Page
from nyalette_worker.artist.view import View
from nyalette_worker.aside import Asking
from nyalette_worker.drawing import Drawing
from nyalette_worker.hand import seen
from nyalette_worker.pictures import Pictures
from nyalette_worker.pixels import on_white
from nyalette_worker.talk import Sorry, Stopped, Unable
from nyalette_worker.tools import Tools
from script import Script

W, H = 420, 300


def outlined(its, im, eye, check):
    """where the parts are, without SAM"""
    number = np.asarray(Image.fromarray(scene.house(W, H)[1].astype(np.uint8)).resize(im.size, 0))
    return [number == 0, number == 1, number >= 2, number == 3]


def studied(said=knows.said, tell=lambda *_, **__: None):
    guide = Image.fromarray(scene.house(W, H)[0]).resize(artist.fitting(W, H))
    asking = Asking(Script([], aside=said), tell)
    its = study.named(guide, asking)
    study.worked_out(its, None, asking)
    return its


@pytest.fixture(scope="module")
def known():
    with pytest.MonkeyPatch.context() as m:
        m.setattr(study, "outlined", outlined)
        return studied()


def canvas():
    krita = FakeKrita(scene.Drawing(W, H, [scene.Layer("Paper", np.full((H, W, 4), 255, np.uint8))]))
    return krita, Drawing(krita)


def paint(known, most, seed=3, advice=None, each=lambda *_: None):
    """a painting: Krita, the artist, everything that happened, and the stages"""
    (krita, d), heard = canvas(), []

    def tell(*event):
        heard.append(event)
        each(krita, who, event)

    who = None
    who = artist.Artist(d, d.add("House"), known, seed, most, advice=advice, tell=tell)
    return krita, who, heard, list(who.paint())


@pytest.fixture(scope="module")
def painting(known):
    return paint(known, 900)


# ---- what she knows before she begins
def test_what_is_where(known):
    assert [p["name"] for p in known.parts] == ["sky", "hill", "house", "window"]
    assert known.within == [[], [], [], [2]] and known.made["hill"] == "grass"
    truth = np.asarray(
        Image.fromarray(scene.house(W, H)[1].astype(np.uint8)).resize(known.number.shape[::-1], 0)
    )
    assert (known.number == truth).mean() > 0.99
    k = known.size[0] / W
    assert np.allclose(known.parts[2]["box"], np.multiply([200, 90, 320, 230], k), atol=3)
    assert [g["helps"] for g in known.guides] == [["house"]]


def test_lines_lie_on_what_they_mean(known):
    """the assistant is off by some pixels, as it always is"""

    def off(rules, text):
        said = knows.said(rules, text)
        for part in said.get("strokes", []):
            for s in part["line"]:
                s["p"] = [v + 5 for v in s["p"]]
        return said

    with pytest.MonkeyPatch.context() as m:
        m.setattr(study, "outlined", outlined)
        its = studied(off)
    k = its.size[0] / W
    [wall] = [s for s in its.lines["house"]["line"] if s["what"] == "left wall"]
    assert np.abs(wall["points"][:, 0] / k - 200).max() < 1.2


def test_every_answer_is_in_the_log(monkeypatch):
    monkeypatch.setattr(study, "outlined", outlined)
    logged = []
    studied(tell=lambda what, **about: logged.append((what, about["aside"], about["model"])))
    asked = [x for _, x, _ in logged]
    assert asked[0] == "naming its parts" and {"finding guidelines", "drawing its parts"} < set(asked)
    assert {(what, model) for what, _, model in logged} == {("log", "a script")}


@pytest.mark.parametrize("nothing", [[], [{**knows.PARTS[0], "box": [1, 2]}]])
def test_a_picture_in_which_nothing_was_found(nothing):
    with pytest.raises(Sorry, match="found nothing"):
        studied(lambda *_: {"about": "", "parts": nothing})


def test_one_wrong_answer_ends_the_others(monkeypatch):
    monkeypatch.setattr(study, "outlined", outlined)

    def said(rules, text):
        if rules == study.MADE:
            raise Unable("no")
        return knows.said(rules, text)

    with pytest.raises(Unable, match="no"):
        studied(said)


# ---- how she paints
def test_a_sketch_first_and_then_paint(painting):
    krita, who, heard, stages = painting
    assert [x for x, _ in itertools.groupby(stages)] == list(artist.STAGES)
    assert [x.name for x in krita.work.layers] == ["Paper", "House", "House, details", "House, sketch"] or [
        x.name for x in krita.work.layers
    ] == ["Paper", "House", "House, sketch", "House, details"]
    assert [x.label for x in who.layers] == [x.name for x in krita.work.layers[1:]]
    assert (krita.work["Paper"].rgba == 255).all(), "nothing but her own layers has changed"
    drawn = sum(len(x["lines"]) for x in krita.drawn)
    assert who.strokes <= drawn and 900 <= who.strokes < 1100
    kinds = {x[0] for x in heard}
    assert {"stroke", "undo", "view", "brush", "look", "say", "layer"} <= kinds


def test_it_shows_what_the_picture_shows(painting):
    guide, number = scene.house(W, H)
    now = np.full((H, W, 3), 255, np.uint8)
    for layer in painting[0].work.layers:
        now = on_white(layer.rgba, now)
    wrong = np.linalg.norm(seen(now) - seen(guide), axis=2)
    plain = np.linalg.norm(seen(guide) - seen(guide).mean((0, 1)), axis=2)
    assert wrong.mean() < plain.mean() / 2
    assert all(np.median(wrong[number == i]) < 12 for i in range(4))


def test_her_own_picture_is_that_of_krita(painting):
    krita, who, _, _ = painting
    for layer in who.layers:
        assert (who.page.full[layer.id] == krita.layer(layer.id).rgba).all()


def test_her_page_is_only_put_together_where_it_has_changed(known, monkeypatch):
    """strokes, undone ones, things that were moved and new layers: what she remembers is what is there"""
    off, put, whole, n = [], [], Page.together, itertools.count(1)

    def together(page, rect):
        put.append(rect.w * rect.h)
        return whole(page, rect)

    def each(_, she, event):
        if she and event[0] in ("stroke", "undo", "fill", "lasso", "layer") and not next(n) % 12:
            page = she.page
            off.append(np.abs(page.flat(page.all).astype(int) - whole(page, page.all)).max())

    monkeypatch.setattr(Page, "together", together)
    page = paint(known, 250, each=each)[1].page
    assert len(off) > 20 and max(off) == 0
    assert sum(put) < 0.1 * next(n) * page.w * page.h


def test_her_clock_only_goes_on(painting):
    at = [x[1] for x in painting[2]]
    assert at == sorted(at) and 600 < at[-1] < 4 * 3600


def test_what_she_takes_back_is_gone(known):
    """every pixel is as it was before the stroke"""
    before, undone = [], 0

    def each(krita, who, event):
        nonlocal undone
        what, now = event[0], {x.id: x.rgba.copy() for x in krita.work.layers}
        if what == "undo":
            undone += 1
            before.pop()
            want = before[-1]
            assert all((now[i] == x).all() for i, x in want.items())
        elif what in ("stroke", "fill", "lasso"):
            before.append(now)
            del before[:-60]

    paint(known, 250, each=each)
    assert undone > 5


def test_the_same_chance_gives_the_same_painting(known):
    (one, *_), (two, *_), (other, *_) = (paint(known, 120, seed) for seed in (5, 5, 6))
    assert all((a.rgba == b.rgba).all() for a, b in zip(one.work.layers, two.work.layers, strict=True))
    assert any((a.rgba != b.rgba).any() for a, b in zip(one.work.layers, other.work.layers, strict=True))


def test_no_pencil_is_left_when_she_is_done(painting):
    """on a night sky it would shine through"""
    krita, _, heard, _ = painting
    assert any(x[0] == "stroke" and x[4] == "pencil" for x in heard)
    assert krita.work["House, sketch"].rgba[..., 3].max() == 0


def test_her_screen_as_a_picture(painting):
    """turned, in the mirror and close up: what lies somewhere on the page is where she sees it"""
    page = painting[1].page
    view = View(page.w, page.h, None)
    colours = page.flat(page.all)
    for x, y, zoom, turned, mirrored in (
        (900, 600, view.fits, 0, False),
        (500, 700, 1.33, -30, False),
        (1200, 400, 2.67, 15, True),
        (300, 300, 0.33, 60, True),
    ):
        view.x, view.y, view.zoom, view.turned, view.mirrored = x, y, zoom, turned, mirrored
        picture = np.asarray(view.picture(page, 960)).astype(float)
        assert picture.shape == (600, 960, 3)
        ys, xs = np.mgrid[20:580:20, 20:940:20]
        on = np.rint(view.on_page(np.column_stack([xs.ravel(), ys.ravel()]) / 0.75)).astype(int)
        inside = ((on > 8) & (on < (page.w - 8, page.h - 8))).all(1)
        outside = ((on < -8) | (on > (page.w + 8, page.h + 8))).any(1)
        there = picture[ys.ravel(), xs.ravel()]
        assert inside.sum() > 200
        smooth = ndi.uniform_filter(colours.astype(float), (5, 5, 0))[on[inside, 1], on[inside, 0]]
        assert np.median(np.abs(there[inside] - smooth).max(1)) < 4
        assert (there[outside] == 128).all()


def test_the_film_over_her_shoulder(known, monkeypatch):
    monkeypatch.setattr(films, "PAINTED", 1.0)
    film, when = films.OverHer("House"), []

    def each(_, who, event):
        if event[0] != "start":
            film.happened(who, *event[1:3])
            when.append((len(film.pictures), who.paint_on is None))

    paint(known, 500, each=each)
    sketch = max(itertools.compress(*zip(*when, strict=True)))
    assert film.sketched == sketch > 20 and len(film.pictures) > 1.5 * sketch
    assert {Image.open(io.BytesIO(p)).size for p in film.pictures} == {(960, 600)}
    first = film.pictures[:sketch]
    monkeypatch.setattr(films, "LONGEST", len(film.pictures))
    for i in range(3 * len(film.pictures)):
        film.keep(bytes([i % 251]))
    assert len(film.pictures) <= films.LONGEST and film.pictures[:sketch] == first, "the sketch has to stay"


def test_water_lies_flat_and_wet_streets_run_down(known):
    def steep(made):
        """the share of the broad strokes on the hill that go up and down rather than sideways"""
        its = replace(known, made={**known.made, "hill": made})
        _, _, heard, _ = paint(its, 900)
        hill, ways = np.argwhere(known.number == 1)[:, ::-1] * known.size[0] / known.number.shape[1], []
        for x in heard:
            if x[0] == "stroke" and x[4] != "pencil" and x[7] > 9:
                p = x[6][:, :2]
                if np.abs(hill - p.mean(0)).max(1).min() < 5:
                    ways.append(np.abs(p[-1] - p[0]))
        assert len(ways) > 15
        return np.mean([y > x for x, y in ways])

    assert steep("water") < 0.35 < steep("wet")


def test_what_is_out_of_focus_gets_soft_brushes(known):
    chance, guide = np.random.default_rng(1), np.asarray(known.guide).astype(np.float32)
    h, w = guide.shape[:2]
    number = np.asarray(Image.fromarray(known.number.astype(np.uint8)).resize((w, h), 0))
    soft = ndi.gaussian_filter(chance.normal(0, 1, (h, w)), 12)
    guide[number == 0] = 120 + (60 * soft / np.abs(soft).max())[number == 0][:, None]
    guide[number == 1] += chance.normal(0, 25, (h, w))[number == 1][:, None]
    its = replace(known, guide=Image.fromarray(guide.clip(0, 255).astype(np.uint8)))
    _, d = canvas()
    who = artist.Artist(d, d.add("House"), its, 1, 10)
    sky, hill, house, _ = who.parts
    assert sky.blurred and not hill.blurred and not house.blurred
    assert who.by(sky) == "blurred" and who.by(hill) == "grass"


def test_a_lot_to_see_deserves_more_work(known):
    _, d = canvas()
    who = artist.Artist(d, d.add("House"), known, 1, 10)
    hill = who.parts[1]
    hill.busy = 0
    calm = who.cap(hill)
    hill.busy = 2 * judge.BUSY
    assert who.cap(hill) == calm + 1


def test_too_dark_only_means_that_it_should_be_right(known):
    """what she has painted too dark herself isn't to become lighter than in the reference"""
    _, d = canvas()
    who = artist.Artist(d, d.add("House"), known, 1, 10)
    sky, wish = who.parts[0], np.array([8.0, 0, 0])
    for off, left in ((0, 8), (-3, 5), (-20, 0), (5, 8)):
        who.small = lambda off=off: who.idea.on_map_colours() + np.array([off, 0, 0])
        assert np.allclose(who.beyond(sky, wish), (left, 0, 0), atol=0.01)


def test_somebody_looks_at_it_with_her(known):
    asked = []

    def advice(picture, words):
        asked.append(words)
        assert picture.ndim == 3
        said = {"part": "window", "what": "lighter", "much": 1, "words": "the window is dead"}
        return {
            "bothers": [said, {**said, "part": "what isn't there"}],
            "next": "no such thing",
            "stop": False,
        }

    _, _, heard, _ = paint(known, 900, advice=advice)
    assert asked and any("the window is dead" in str(x) for x in heard if x[0] == "say")


def test_her_eyes_see_the_reference_once(known):
    asked = []

    class Talk:
        def begin(self, rules, shape):
            asked.append("begin")

        def ask(self, what, pictures, words):
            asked.append([shows for shows, _ in pictures])
            return {"bothers": [], "next": "sky", "stop": False}

    eyes = artist.Eyes(Talk(), known)
    for _ in range(2):
        assert eyes.look(known.guide, "")["seconds"] >= 0
    assert asked == ["begin", ["The reference:", "Your canvas now:"], ["Your canvas now:"]]


# ---- as a tool
ASKED = {"picture": "a house on a hill", "layer": "House", "alone": False}


class House(Pictures):
    def make(self, words, w, h, like=None, paper=(255, 255, 255)):
        self.used = {}
        return scene.house(w, h)[0]


@pytest.fixture
def request_(monkeypatch):
    """asks for a painting. said: what the assistant says, see Script"""
    monkeypatch.setattr(study, "outlined", outlined)
    monkeypatch.setattr(tools, "WORK", 300)
    quickly = []
    monkeypatch.setattr(Tools, "quickly", lambda self, *_: quickly.append(1) or Nobody())

    def ask(said=knows.said, asking=True, **args):
        krita, d = canvas()
        brain = Script([], aside=said)
        does = Tools(d, None, House(), asking=Asking(brain, krita.tell) if asking else None)
        answer = does.speedpaint(**ASKED, **args)
        krita.brain, krita.tools = brain, does
        return krita, answer, bool(quickly)

    return ask


class Nobody:
    strokes, layers, sheet = 7, (), ()


def test_the_steps_that_people_read(request_):
    krita, answer, quickly = request_()
    assert not quickly and answer.startswith("painted 3") and "'House, sketch'" in answer
    steps = {x["n"]: x for x in krita.said if x["what"] == "step"}
    assert [x["text"] for x in steps.values()] == [
        "Imagining the picture",
        "Looking at what is where",
        "Thinking about how to draw it",
        *artist.STAGES,
    ]
    assert all(x["done"] for x in steps.values()) and steps[1]["more"] == "4 things"
    assert steps[4]["more"].endswith(" strokes")
    assert all(x.over for x in krita.brain.beside), "a conversation is still open"


def test_krita_hears_where_she_looks(request_):
    """so that the canvas can go along"""
    krita, *_ = request_()
    views = [{k: v for k, v in x.items() if k != "what"} for x in krita.said if x["what"] == "view"]
    assert views[-1]["wide"] >= 1 > min(v["wide"] for v in views), "in the end she looks at all of it"
    assert all(0 <= v[k] <= 1 for v in views for k in "xy") and {v["mirrored"] for v in views} <= {
        True,
        False,
    }
    assert set(views[0]) == {"x", "y", "wide", "high", "turned", "mirrored"}


def test_there_is_a_film_of_what_she_saw(request_, tmp_path):
    its = request_()[0].tools
    assert not its.film.over_her.lost
    shelf = films.Shelf()
    key = shelf.put(its.film)
    heard = []
    krita = SimpleNamespace(folder=tmp_path, tell=lambda *x, **_: heard.append(x))
    shelf.save(krita, {"film": key, "file": str(tmp_path / "hers.webp"), "over_her": True})
    shelf.save(krita, {"film": key, "file": str(tmp_path / "all.webp")})
    assert Image.open(tmp_path / "hers.webp").size == (960, 600) != Image.open(tmp_path / "all.webp").size
    assert its.film.copy().over_her is its.film.over_her and heard == [("done",)] * 2


@pytest.mark.parametrize("args", [{"style": "anime"}, {"asking": False}, {"finish": "rough"}])
def test_others_paint_it_quickly(request_, args):
    assert request_(**args)[2]


def test_without_an_assistant_it_is_painted_quickly(request_):
    krita, answer, quickly = request_(None)
    assert quickly and answer.startswith("painted 7 strokes")
    assert any("nothing more to say" in str(x.get("without_study")) for x in krita.said)


def test_an_answer_that_nobody_expected(request_, capsys):
    """also then there is a painting, and the log tells why it is another one"""
    assert request_(lambda *_: {"no": "parts"})[2]
    assert "KeyError" in capsys.readouterr().err


def test_stop_is_no_reason_to_paint_quickly(request_):
    def said(*_):
        raise Stopped

    with pytest.raises(Stopped):
        request_(said)


def test_her_eyes_fail_in_the_middle(request_, monkeypatch):
    """then she has to rely on her own"""
    monkeypatch.setattr(painter, "TIRED", 60)
    monkeypatch.setattr(tools, "WORK", 700)
    asked = []

    def said(rules, text):
        if rules == artist.eyes.RULES:
            asked.append(threading.current_thread())
            raise Unable("the quota is used up")
        return knows.said(rules, text)

    krita, _, quickly = request_(said)
    assert not quickly and len(asked) == 1
    assert [x for x in krita.said if "without_advice" in x]

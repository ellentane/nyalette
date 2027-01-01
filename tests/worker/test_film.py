# SPDX-License-Identifier: GPL-3.0-or-later
"""The film of a painting shows how it came about and ends with it, and nothing of it lies around."""

import errno
import io
import json
import os
import shutil
import subprocess
import sys
import weakref
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from house import H, W, looks, paint
from PIL import Image
from test_ask import ask, flower
from test_speedpaint import HOUSE, Pictures, canvas, picture

import scene
from nyalette_worker import film as films
from nyalette_worker import things
from nyalette_worker.ask import Partner
from nyalette_worker.drawing import Drawing
from nyalette_worker.film import FREE, GONE, MOST, PACE, REST, SHARE, Film, Shelf
from nyalette_worker.oil import Oils
from nyalette_worker.pixels import on_white
from nyalette_worker.talk import Refused, Sorry, Stopped
from script import Script, plan

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="this computer has no ffmpeg")


@pytest.fixture(scope="module")
def filmed():
    """a painting, with a film of it"""
    film = Film(pause=0)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(films, "SHARE", float("inf"))
        krita, painter, _ = paint(Oils, "rough", watch=lambda krita, _: film.look(Drawing(krita)))
    film.look(painter.d, now=True)
    return film, looks(krita)


def like(a, b):
    """how far two pictures are apart, 0 to 255"""
    a, b = (np.asarray(x.convert("RGB") if hasattr(x, "convert") else x, np.float32) for x in (a, b))
    return float(np.abs(a - b).mean())


def opened(data):
    return Image.open(io.BytesIO(data))


def test_every_picture_shows_more_of_it(filmed):
    film, painted = filmed
    left = [like(opened(p), painted) for p in film.pictures]
    assert len(left) > 10 and left[-1] < 1.5
    assert left[0] > 5 * left[-1] and left[0] > left[len(left) // 2] > left[-1]


def test_the_moving_picture_ends_with_the_painting(filmed, tmp_path):
    film, painted = filmed
    film.save(tmp_path / "house.webp", tmp_path)
    with Image.open(tmp_path / "house.webp") as shown:
        assert shown.size == (W, H) and shown.info["loop"] == 0
        assert 0 <= len(film.pictures) - shown.n_frames < 5, "two that are the same become one"
        times = []
        for i in range(shown.n_frames):
            shown.seek(i)
            shown.load()
            times.append(shown.info["duration"])
        assert sum(times[:-1]) == round(1000 / PACE) * (len(film.pictures) - 1) and times[-1] == 1000 * REST
        assert like(shown, painted) < 2.5
    assert [f.name for f in tmp_path.iterdir()] == ["house.webp"]


@needs_ffmpeg
def test_as_a_video(filmed, tmp_path):
    film, painted = filmed
    film.save(tmp_path / "house.mp4", tmp_path)
    ask = ["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=width,height,nb_read_frames"]
    said = subprocess.run([*ask, "-of", "json", tmp_path / "house.mp4"], capture_output=True, check=True)
    [stream] = json.loads(said.stdout)["streams"]
    assert (stream["width"], stream["height"]) == (W, H)
    assert int(stream["nb_read_frames"]) == len(film.pictures) + round(PACE * REST)
    assert [f.name for f in tmp_path.iterdir()] == ["house.mp4"]
    last = ["ffmpeg", "-v", "error", "-sseof", "-1", "-i", tmp_path / "house.mp4", "-vf", "reverse"]
    shown = subprocess.run(
        [*last, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True
    ).stdout
    assert like(opened(shown), painted) < 3.5


def test_a_long_painting_runs_faster(monkeypatch):
    """the film of a quarter of an hour isn't longer than that of a minute, and it has no gaps"""
    clock, when, noise = [5000.0], {}, np.random.default_rng(1)
    monkeypatch.setattr(films.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(films, "fetch", lambda *_, **__: noise.integers(0, 256, 9 * 16 * 4, np.uint8))
    drawing, film = SimpleNamespace(w=16, h=9, krita=None, all=None), Film()
    for _ in range(9000):
        film.look(drawing)
        when.setdefault(film.pictures[-1], clock[0] - 5000)
        clock[0] += 0.1
    kept = np.array([when[p] for p in film.pictures])
    assert MOST / 2 <= len(kept) <= MOST
    assert kept[0] == 0 and kept[-1] > 890
    steps = np.diff(kept)
    assert steps.max() < 1.3 * np.median(steps) and steps.min() > 0.7 * np.median(steps)


def test_nothing_is_kept_twice(filmed):
    film, _ = filmed
    again = film.copy()
    again.keep(film.pictures[-1])
    assert again.pictures == film.pictures and again.pictures is not film.pictures


def test_one_picture_alone_is_a_film_too(filmed, tmp_path):
    Film(filmed[0].pictures[-1:]).save(tmp_path / "house.webp", tmp_path)
    assert like(Image.open(tmp_path / "house.webp"), filmed[1]) < 2.5


def test_a_large_drawing_gets_fewer_pictures(monkeypatch):
    """each takes half a second there, and painting has to go on in the meantime"""
    clock, looked = [5000.0], []

    def slow(*_, **__):
        looked.append(clock[0])
        clock[0] += 0.5
        return np.random.default_rng(len(looked)).integers(0, 256, 9 * 16 * 4, np.uint8)

    monkeypatch.setattr(films.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(films, "fetch", slow)
    drawing, film = SimpleNamespace(w=16, h=9, krita=None, all=None), Film()
    while clock[0] < 5100:
        film.look(drawing)
        clock[0] += 0.1
    assert 10 < len(looked) <= 1 + (FREE + 100 * SHARE) / 0.5


def test_a_quick_painting_gets_enough_of_them(monkeypatch):
    """a rough one is done after five seconds, and a busy Krita needs 60 thousandths for each"""
    clock, looked = [5000.0], []

    def fetched(*_, **__):
        looked.append(clock[0])
        clock[0] += 0.06
        return np.random.default_rng(len(looked)).integers(0, 256, 9 * 16 * 4, np.uint8)

    monkeypatch.setattr(films.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(films, "fetch", fetched)
    drawing, film = SimpleNamespace(w=16, h=9, krita=None, all=None), Film()
    while clock[0] < 5005:
        film.look(drawing)
        clock[0] += 0.02
    assert len(film.pictures) >= 14


def test_only_one_picture_is_unpacked_at_a_time(filmed, tmp_path, monkeypatch):
    """unpacked, all of them together would need a gigabyte"""
    seen, most, real = [], [0], Image.open

    def opening(data):
        picture = real(data)
        seen.append(weakref.ref(picture))
        most[0] = max(most[0], sum(r() is not None for r in seen))
        return picture

    monkeypatch.setattr(films.Image, "open", opening)
    film = Film([p for p in filmed[0].pictures for _ in range(3)])
    film.save(tmp_path / "house.webp", tmp_path)
    assert len(seen) >= len(film.pictures) and most[0] <= 3


def test_the_file_that_was_there_stays(filmed, tmp_path, monkeypatch):
    """if the disk is full, or can only be read"""
    file = tmp_path / "house.webp"
    file.write_text("another film")

    def refuse(*_, **__):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    with monkeypatch.context() as m, pytest.raises(Sorry, match=r"^The film can't be saved there: No space"):
        m.setattr(films.os, "replace", refuse)
        filmed[0].save(file, tmp_path)
    assert [f.name for f in tmp_path.iterdir()] == ["house.webp"] and file.read_text() == "another film"
    with monkeypatch.context() as m, pytest.raises(Sorry, match=r"^The film can't be saved there: No space"):
        m.setattr(Path, "write_bytes", refuse)
        m.setattr(Path, "unlink", refuse)
        filmed[0].save(file, tmp_path)
    assert file.read_text() == "another film"
    long = "Ж" * 124 + ".webp"  # just short enough for a name
    filmed[0].save(tmp_path / long, tmp_path)
    assert (tmp_path / long).exists()


def test_it_cannot_be_saved_there(filmed, tmp_path):
    with pytest.raises(Sorry, match=r"^The film can't be saved there: No such file or directory\.$"):
        filmed[0].save(tmp_path / "nowhere/house.webp", tmp_path)
    (tmp_path / "taken.webp").mkdir()
    with pytest.raises(Sorry, match="can't be saved there"):
        filmed[0].save(tmp_path / "taken.webp", tmp_path)
    assert [f.name for f in tmp_path.iterdir()] == ["taken.webp"], "something was left behind"


def test_without_ffmpeg_there_is_no_video(filmed, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(Sorry, match=r"without ffmpeg"):
        filmed[0].save(tmp_path / "house.mp4", tmp_path)
    (tmp_path / "ffmpeg").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "ffmpeg").chmod(0o755)
    with pytest.raises(Sorry, match=r"without ffmpeg"):
        filmed[0].save(tmp_path / "house.mp4", tmp_path)
    assert [f.name for f in tmp_path.iterdir()] == ["ffmpeg"]


# ---- the film of a request
PAINT = "speedpaint", {**HOUSE, "finish": "rough"}
FADED = "layer", {"layer": "House", "opacity": 0.5}


class Ready(Pictures):
    def begin(self, *_):
        """nobody has to be asked"""


@pytest.fixture
def partner(eye, monkeypatch):
    """somebody who has asked for a painting, or for whatever else is prepared"""
    monkeypatch.setattr(things, "look", lambda *_: picture()[1])
    monkeypatch.setattr(films, "PAUSE", 0)
    monkeypatch.setattr(films, "SHARE", float("inf"))
    krita, one = canvas(), Partner(None, eye, Ready())

    def asked(*answers, **message):
        one.brain = Script(list(answers))
        one.ask(krita, {"words": "paint a house", **message})
        return krita.said[-1].get("film")

    return krita, one.films, asked


def test_only_a_painting_has_a_film(eye):
    krita = ask(eye, plan("It is a flower."), krita=flower())
    assert "film" not in krita.said[-1]


def test_a_change_goes_on_with_the_film(partner):
    krita, shelf, asked = partner
    film = asked(plan("I painted a house.", PAINT))
    assert film["title"] == "House"
    first = list(shelf.film.pictures)
    assert len(first) > 5
    then = asked(plan("Done.", FADED, scope="anywhere"), change=True, film=film["key"])
    assert then["title"] == "House" and then["key"] != film["key"]
    assert shelf.film.pictures[: len(first)] == first
    assert like(opened(shelf.film.pictures[-1]), on_white(scene.flat(krita.work))) < 1.5


def test_a_change_of_something_else_does_not(partner):
    """the last painting can be in another drawing, and that one can even be private"""
    _, shelf, asked = partner
    film = asked(plan("I painted a house.", PAINT))
    first = shelf.film
    for more in ({}, {"film": None}, {"film": "that of an earlier painting"}):
        assert asked(plan("Done.", FADED, scope="anywhere"), change=True, **more) is None
    assert shelf.get(film["key"]) is first, "the film of the painting is gone"


def test_a_change_that_fails_leaves_the_film_as_it_was(partner):
    _, shelf, asked = partner
    film = asked(plan("I painted a house.", PAINT))
    first = list(shelf.film.pictures)
    broken = plan("Done.", ("speedpaint", {**HOUSE, "layer": "Another", "finish": "rough"}), ("move", {}))
    with pytest.raises(Sorry):
        asked(broken, broken, change=True, film=film["key"])
    assert shelf.get(film["key"]).pictures == first


@pytest.mark.parametrize("fails", [Refused("ny_read"), OSError(errno.ENOSPC, "No space"), MemoryError()])
@pytest.mark.parametrize("when", [1, 4, "at the end"])
def test_a_painting_does_not_need_its_film(partner, monkeypatch, fails, when):
    krita, shelf, asked = partner
    real, looked = Film._look, []

    def look(film, drawing):
        looked.append(1)
        if len(looked) == when or (when == "at the end" and sys._getframe(2).f_code.co_name == "_ask"):
            raise fails
        real(film, drawing)

    monkeypatch.setattr(Film, "_look", look)
    assert asked(plan("I painted a house.", PAINT)) is None
    assert krita.said[-1]["what"] == "done" and krita.said[-1]["edit"] and shelf.film is None
    assert sum(m["what"] == "done" for m in krita.said) == 1
    assert len(looked) == when or when == "at the end", "it went on with half a film"


def test_it_can_be_stopped_while_it_looks(partner, monkeypatch):
    _, shelf, asked = partner

    def stop(*_):
        raise Stopped

    monkeypatch.setattr(Film, "_look", stop)
    with pytest.raises(Stopped):
        asked(plan("I painted a house.", PAINT))
    assert shelf.film is None


def test_krita_gets_the_film_that_it_means(filmed, tmp_path):
    krita = SimpleNamespace(folder=tmp_path, said=[], tell=lambda what: krita.said.append(what))
    shelf, file = Shelf(), tmp_path / "house.webp"
    some = filmed[0].pictures[:: len(filmed[0].pictures) // 5][:5]  # far enough apart to be different ones
    old, new = shelf.put(Film(some[:3])), shelf.put(Film(some))
    with pytest.raises(Sorry) as sorry:
        shelf.save(krita, {"film": old, "file": str(file)})
    assert str(sorry.value) == GONE and not file.exists()
    shelf.forget(krita, {"film": old})  # its drawing is closed
    shelf.save(krita, {"film": new, "file": str(file)})
    assert krita.said == ["done"] and Image.open(file).n_frames == 5
    shelf.forget(krita, {"film": new})
    assert shelf.film is None
    for key in (new, "", None):
        with pytest.raises(Sorry):
            shelf.save(krita, {"film": key, "file": str(file)})

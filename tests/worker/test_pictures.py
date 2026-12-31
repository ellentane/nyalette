# SPDX-License-Identifier: GPL-3.0-or-later
"""Where a painting gets its guide from, with a server on this computer instead of an image model."""

import http.client
import threading
import time

import numpy as np
import pytest

import nyalette_worker.pictures as module
from fake_model import FakeModel
from nyalette_worker.pictures import Pictures, fitting, source
from nyalette_worker.talk import Sorry, Stopped

W, H = 900, 600


@pytest.fixture
def start():
    made = []

    def go(picture=None, pause=0.0, key=""):
        y, x = np.mgrid[:H, :W]
        guide = np.stack([x * 255 // W, y * 255 // H, 0 * x], 2).astype(np.uint8)
        model = FakeModel([], pause, guide if picture is None else picture)
        pictures = Pictures()
        pictures.begin(model.url, key)
        made.append(model)
        return pictures, model

    yield go
    for model in made:
        model.close()


def provider(url, **more):
    return {"model_provider": "mine", "model_providers": {"mine": {"base_url": url, **more}}}


@pytest.mark.parametrize(
    ("mine", "config", "there"),
    [
        ({}, {}, ("", "")),
        ({"pictures": "http://a/v1", "pictures_key": "k"}, provider("http://b/v1"), ("http://a/v1", "k")),
        ({"pictures": ""}, provider("http://b/v1/"), ("http://b/v1", "")),
        ({}, provider("http://b/v1", experimental_bearer_token="t"), ("http://b/v1", "t")),
        ({}, provider("http://127.0.0.1:2455/backend-api/codex"), ("http://127.0.0.1:2455/v1", "")),
        ({}, provider("https://chatgpt.com/backend-api/codex"), ("", "")),  # signed in with ChatGPT
        ({}, {"model_provider": "openai", "model_providers": {}}, ("", "")),
    ],
)
def test_where_pictures_come_from(mine, config, there):
    assert source(mine, config) == there


def test_only_the_description_leaves(start):
    pictures, model = start()
    guide = pictures.make("a red boat", W, H)
    [(path, headers, fields, canvas)] = model.wanted
    assert path == "/v1/images/edits"
    assert set(fields) == {"model", "quality", "size", "prompt", "image"}
    assert fields["prompt"].startswith("a red boat\n") and "empty canvas" in fields["prompt"]
    assert fields["image"] == "canvas.png"
    assert (np.asarray(canvas) == 255).all() and canvas.size == fitting(W, H)
    assert set(headers) == {"Host", "Accept-Encoding", "Content-Length", "Content-Type", "User-Agent"}
    assert headers["User-Agent"] == "nyalette"
    assert guide.shape[1] / guide.shape[0] == pytest.approx(W / H, abs=0.002)
    assert guide[10, 10, 0] < 9 and guide[-10, -10, 0] > 246, "the whole of it, not turned or cut"
    assert pictures.used["output_tokens"] == 1000


def test_an_empty_canvas_has_the_colour_of_the_paper(start):
    pictures, model = start()
    pictures.make("a red boat", W, H, None, (236, 224, 200))
    [(*_, canvas)] = model.wanted
    assert (np.asarray(canvas) == [236, 224, 200]).all()


def test_a_picture_that_leaves_the_paper_empty(start):
    ball = np.zeros((H, W, 4), np.uint8)
    y, x = np.mgrid[:H, :W]
    ball[np.hypot(x - 450, y - 300) < 200] = 200, 60, 40, 255
    pictures, _ = start(ball)
    guide = pictures.make("a red ball", W, H, None, (236, 224, 200))
    assert guide.shape[2] == 4, "it also says how much there is"
    h, w = guide.shape[:2]
    assert guide[5, 5].tolist() == [236, 224, 200, 0], "and not black"
    assert np.abs(guide[h // 2, w // 2].astype(int) - [200, 60, 40, 255]).max() < 2


def test_round_corners_are_no_empty_paper(start):
    red = np.full((H, W, 4), (200, 60, 40, 255), np.uint8)
    red[:30, :30, 3] = 0
    pictures, _ = start(red)
    guide = pictures.make("a red wall", W, H)
    assert guide.shape[2] == 3 and guide[5, 5].tolist() == [255, 255, 255]


def test_the_drawing_comes_along_if_it_has_to_fit(start):
    pictures, model = start(key="secret")
    drawing = np.full((300, 450, 3), 40, np.uint8)
    drawing[100:200, 150:300] = 220, 60, 20
    pictures.make("a red boat", W, H, drawing)
    [(_, headers, fields, sent)] = model.wanted
    assert "Keep what the attached drawing shows" in fields["prompt"]
    h, w = np.asarray(sent).shape[:2]
    assert np.abs(np.asarray(sent)[h // 2, w // 2].astype(int) - [220, 60, 20]).max() < 3
    assert headers["Authorization"] == "Bearer secret"


@pytest.mark.parametrize("size", [(1600, 1200), (7016, 4961), (500, 3000), (64, 64)])
def test_the_size_that_is_asked_for(size):
    w, h = fitting(*size)
    assert w % 16 == h % 16 == 0
    assert w * h == pytest.approx(1.5e6, rel=0.04)
    assert w / h == pytest.approx(size[0] / size[1], rel=0.03)


def test_the_same_picture_is_made_once(start):
    pictures, model = start()
    first = pictures.make("a red boat", W, H)
    assert pictures.make("a red boat", W, H) is first and len(model.wanted) == 1
    pictures.make("a blue boat", W, H)
    pictures.make("a red boat", W, H, np.zeros((6, 9, 3), np.uint8))
    assert len(model.wanted) == 3
    pictures.begin(model.url)  # another request
    pictures.make("a red boat", W, H)
    assert len(model.wanted) == 4


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ((401, {"error": {"message": "no"}}), "It wants a key"),
        ((404, {}), "There is no image model at"),
        ((429, {}), "too much to do right now"),
        ((400, {"error": {"message": "Your request was rejected."}}), "It says: Your request was rejected."),
        ((500, {"error": "it broke"}), "It says: it broke"),
        ((200, {"data": []}), "didn't make a picture"),
    ],
)
def test_what_can_go_wrong(start, answer, why):
    pictures, _ = start(answer)
    with pytest.raises(Sorry, match=why):
        pictures.make("a red boat", W, H)


def test_nobody_there():
    pictures = Pictures()
    with pytest.raises(Sorry, match=r"settings\.json"):
        pictures.make("a red boat", W, H)
    pictures.begin("http://127.0.0.1:9/v1")
    with pytest.raises(Sorry, match="can't reach the image model at http://127"):
        pictures.make("a red boat", W, H)


def test_stop_while_it_is_being_made(start):
    pictures, model = start(pause=1.5)
    threading.Timer(0.3, pictures.stop).start()
    before = time.monotonic()
    with pytest.raises(Stopped):
        pictures.make("a red boat", W, H)
    assert time.monotonic() - before < 1
    pictures.begin(model.url)
    model.pause = 0
    assert pictures.make("a red boat", W, H).shape[2] == 3, "the next one works again"


@pytest.mark.parametrize("moment", ["nothing is sent yet", "it is connected"])
def test_stop_just_before_it_is_asked_for(start, monkeypatch, moment):
    """a picture costs money, and nobody would see this one"""
    pictures, model = start()
    where, name = (
        (module, "form") if moment == "nothing is sent yet" else (http.client.HTTPConnection, "connect")
    )
    real = getattr(where, name)

    def pressed(*args):
        result = real(*args)
        pictures.stop()
        return result

    with monkeypatch.context() as m:
        m.setattr(where, name, pressed)
        with pytest.raises(Stopped):
            pictures.make("a red boat", W, H)
    time.sleep(0.2)
    assert not model.wanted
    pictures.begin(model.url)
    assert pictures.make("a red boat", W, H).shape[2] == 3, "the next one works again"


def test_an_old_one_that_takes_long_to_stop(start, monkeypatch):
    """the next request has begun meanwhile"""
    pictures, model = start(pause=0.6)
    waits, goes_on, said = threading.Event(), threading.Event(), []
    real = http.client.HTTPConnection.connect

    def slow(line):
        if threading.current_thread() is old:
            waits.set()
            goes_on.wait(5)
        real(line)

    def ask():
        try:
            pictures.make("an old boat", W, H)
        except Stopped:
            said.append("stopped")

    monkeypatch.setattr(http.client.HTTPConnection, "connect", slow)
    old = threading.Thread(target=ask)
    old.start()
    assert waits.wait(5)
    pictures.stop()
    pictures.begin(model.url)
    threading.Timer(0.2, goes_on.set).start()
    assert pictures.make("a new boat", W, H).shape[2] == 3
    old.join(5)
    assert said == ["stopped"]
    assert [fields["prompt"][:10] for _, _, fields, _ in model.wanted] == ["a new boat"]

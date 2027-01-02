# SPDX-License-Identifier: GPL-3.0-or-later
"""One request from the question to the edit, with prepared answers instead of a model."""

import io
import json

import numpy as np
import pytest
from PIL import Image
from start import start

import scene
from fake_krita import FakeKrita
from nyalette_worker.ask import LEFT_OUT, Partner, about, message_so_far, question
from nyalette_worker.drawing import Drawing
from nyalette_worker.pictures import Pictures
from nyalette_worker.talk import Sorry
from nyalette_worker.tools import GUIDE, Tools
from script import Script, plan

BEE = [0.672, 0.165, 0.79, 0.325]
COPY = "copy", {"what": "the bee, with its wings", "box": BEE, "places": [{"by": [0.1, 0.5]}]}
NOTHING = "copy", {"what": "the moon", "box": [0.02, 0.9, 0.08, 0.98], "places": [{"by": [0.1, 0]}]}


def flower():
    return FakeKrita(scene.read(scene.make("flower")))


def ask(eye, *answers, krita=None, **message):
    krita, brain = krita or flower(), Script(list(answers))
    try:
        Partner(brain, eye, Pictures()).ask(krita, {"words": "copy the bee", **message})
    finally:
        krita.brain = brain
    return krita


def lines(krita):
    """what the person has read in the end: the steps and whether they have a tick"""
    seen = {}
    for m in krita.said:
        if m["what"] == "step":
            seen[m["n"]] = m["text"], m["done"]
        if m["what"] == "steps":
            seen = {n: x for n, x in seen.items() if n < m["n"]}
    return list(seen.values())


def test_a_request(eye):
    krita = ask(eye, plan("I copied the bee.", COPY))
    assert lines(krita) == [
        ("Looking at the drawing", True),
        ("Thinking", True),
        ("Copying the bee", True),
        ("Checking that nothing else changed", True),
    ]
    assert krita.said[-1] == {
        "what": "done",
        "message": "I copied the bee.",
        "edit": True,
        "notes": [],
    }
    assert [x.name for x in krita.work.layers][-1] == "Copy of bee"
    written = [m["text"] for m in krita.said if m["what"] == "words"]
    assert len(written) > 1 and all("I copied the bee.".startswith(w) for w in written)
    [(asked, picture)] = krita.brain.asked
    assert asked.endswith("They ask: copy the bee")
    assert Image.open(io.BytesIO(picture)).size == (1568, 1176)


def test_only_an_answer(eye):
    krita = ask(eye, plan("It is a flower."))
    assert krita.said[-1]["edit"] is False
    assert lines(krita)[-1] == ("Thinking", True)
    assert krita.work.layers[-1].name == krita.start.layers[-1].name


def test_a_step_that_fails_is_told_once(eye):
    krita = ask(eye, plan("Done.", COPY, NOTHING), plan("I copied the bee.", COPY))
    assert [x.name for x in krita.work.layers].count("Copy of bee") == 1
    assert krita.said[-1]["message"] == "I copied the bee."
    assert [text for text, _ in lines(krita)][1:4] == ["Thinking", "Thinking again", "Copying the bee"]
    asked, picture = krita.brain.asked[1]
    assert asked.startswith("Step 2 (copy) failed: nothing drawn was found in that box\nNothing was changed.")
    assert picture is None and krita.brain.begun == 1


def test_a_step_that_fails_twice(eye):
    krita = flower()
    with pytest.raises(Sorry, match=r"twice, and it didn't work: nothing drawn was found in that box\. Try"):
        ask(eye, plan("Done.", NOTHING), plan("Done.", NOTHING), krita=krita)
    assert [m["text"] for m in krita.said if m["what"] == "words"][-1] == "", "it still says that it is done"


@pytest.mark.parametrize("answer", ["", "Sure!", '{"message": "x"}', plan("x", ("copy", ["a list"]))])
def test_an_answer_that_makes_no_sense(eye, answer):
    with pytest.raises(Sorry, match="made no sense"):
        ask(eye, answer)


def test_a_tool_that_does_not_exist(eye):
    krita = ask(eye, plan("Done.", ("erase", {"what": "x"})), plan("I copied the bee.", COPY))
    assert "there is no tool 'erase'" in krita.brain.asked[1][0]
    assert krita.said[-1]["edit"]


INK = {"brush": "ink", "size": 0.004, "colour": "#203040", "strokes": ["100,950,9 900,950,9"]}
LINE = "draw", {"layer": "Ink", **INK}


def test_a_broken_promise(eye):
    """the model hears about it once"""
    krita = ask(eye, plan("Done.", COPY, LINE), plan("I copied the bee.", COPY))
    asked, _ = krita.brain.asked[1]
    assert asked.startswith(
        "You promised scope object, but this would also change: what is drawn on 'Ink'. If they want that, "
        "send scope anywhere. If not, leave it out.\nNothing was changed."
    )
    assert [x.name for x in krita.work.layers][-1] == "Copy of bee"
    assert [text for text, _ in lines(krita)][2:] == [
        "Thinking again",
        "Copying the bee",
        "Checking that nothing else changed",
    ]
    assert krita.said[-1]["message"] == "I copied the bee."


def test_a_promise_in_other_words(eye):
    """not every provider sees to it that the answer has the right shape"""
    for scope in ("Object", "", None):
        krita = ask(eye, plan("Done.", COPY, LINE, scope=scope), plan("I copied the bee.", COPY))
        assert "You promised scope object" in krita.brain.asked[1][0]


def test_a_promise_about_a_change(eye):
    """it is about what you saw before, not about your drawing without the edit"""
    krita = ask(eye, plan("Done.", COPY))
    krita.go_on()
    ask(eye, plan("There are two now.", COPY), krita=krita, change=True)
    assert len(krita.brain.asked) == 1 and krita.said[-1]["message"] == "There are two now."
    assert [x.name for x in krita.work.layers].count("Copy of bee") == 2
    krita.go_on()
    ask(eye, plan("Done.", COPY, LINE), plan("Three.", COPY), krita=krita, change=True)
    assert "would also change: what is drawn on 'Ink'." in krita.brain.asked[1][0]
    assert [x.name for x in krita.work.layers].count("Copy of bee") == 3


def test_the_log_gets_every_answer(eye):
    wrong, right = plan("Done.", ("copy", {**COPY[1], "box": [0.02, 0.9, 0.08, 0.98]})), plan("Done.", COPY)
    krita = ask(eye, wrong, right, model="some-model", effort="high")
    assert krita.brain.wanted == ("some-model", "high")
    logged = [x for x in krita.said if x["what"] == "log"]
    assert [x["answer"] for x in logged] == [wrong, right]
    assert all(x["model"] == "a script" and x["seconds"] >= 0 for x in logged)


@pytest.mark.parametrize("paints", ["carefully", "quickly", None])
def test_how_she_paints(eye, monkeypatch, paints):
    """without the setting, as in an older Nyalette, she takes her time"""
    had = []
    monkeypatch.setattr(Tools, "speedpaint", lambda self, **_: had.append(self.asking) or "painted")
    how = {} if paints is None else {"paints": paints}
    house = {"picture": "a house", "layer": "House", "alone": False}
    ask(eye, plan("Done.", ("speedpaint", house), scope="anywhere"), **how)
    assert [x is None for x in had] == [paints == "quickly"]


def test_a_line_that_was_promised_to_nobody(eye):
    krita = ask(eye, plan("Done.", COPY, LINE, scope="anywhere"))
    assert len(krita.brain.asked) == 1 and krita.said[-1]["edit"]
    assert lines(krita)[-1] == ("Drawing on Ink", True)


def test_a_promise_that_is_broken_twice(eye):
    krita = flower()
    with pytest.raises(Sorry, match=r"didn't work: it would have changed more than what you asked for\. Try"):
        ask(eye, plan("Done.", COPY, LINE), plan("Done.", COPY, LINE), krita=krita)


def test_what_is_left_is_told(eye):
    d = scene.read(scene.make("flower"))
    d["Lines"].type = "KisShapeLayer"
    remove = "remove", {"what": "the pink flower", "box": [0.21, 0.11, 0.565, 0.905]}
    krita = ask(eye, plan("The flower is gone.", remove), krita=FakeKrita(d))
    assert krita.said[-1]["notes"] == [f"Some of the pink flower may be on your layer Lines. {LEFT_OUT[0]}"]


@pytest.mark.parametrize("tool", ["move", "copy", "recolour"])
def test_layers_that_cannot_be_changed_are_named(eye, tool):
    """vectors, for example. One that lies somewhere else is no part of it"""
    d = scene.read(scene.make("flower"))
    for name, x, y in (("Eyes", 1150, 280), ("Text", 1185, 290), ("Far", 300, 1000)):
        new = d.layer(name)
        new.type = "KisShapeLayer"
        scene.fill(new, scene.ring(x, y, 12, 12), (10, 10, 10))
    how = {
        "move": {"by": [0, 0.4]},
        "copy": {"places": [{"by": [0, 0.4]}]},
        "recolour": {"colour": "#4060ff"},
    }
    krita = ask(eye, plan("Done.", (tool, {"what": "the bee", "box": BEE, **how[tool]})), krita=FakeKrita(d))
    assert krita.said[-1]["notes"] == [f"Some of the bee may be on your layers Eyes and Text. {LEFT_OUT[1]}"]


def test_everything_is_on_such_a_layer(eye):
    d = scene.read(scene.make("flower"))
    d["Bee"].type = "KisShapeLayer"
    bee = plan("Done.", ("move", {"what": "the bee", "box": BEE, "by": [0, 0.4]}))
    why = "'Bee' is not a paint layer with 8-bit colours and can't be changed"
    with pytest.raises(Sorry, match=why):
        ask(eye, bee, bee, krita=FakeKrita(d))


def test_layers_that_were_unlocked_are_named(eye):
    """you had a reason to lock them"""
    unlock, lock = (("layer", {"layer": "Paper", "locked": x}) for x in (False, True))
    red = {"layer": "Paper", "points": [[0, 0], [1, 0], [1, 1]], "colour": "#c03020", "opacity": 1}
    for steps in ((unlock, ("paint", red)), (unlock, ("paint", red), lock)):
        krita = ask(eye, plan("Done.", *steps, scope="anywhere"))
        assert krita.said[-1]["notes"] == ["I unlocked your layer Paper to change it."]
    krita = ask(eye, plan("Done.", unlock))
    assert krita.said[-1]["notes"] == [], "nothing else happened, so they have asked for it"
    mine = "perspective", {"points": [[0.5, 0.5]]}
    krita = ask(eye, plan("Done.", mine, ("layer", {"layer": GUIDE, "locked": False}), scope="anywhere"))
    assert krita.said[-1]["notes"] == []


def test_a_change_that_nobody_sees(eye):
    under = "draw", {"layer": "Hidden", **INK}
    down = "layer", {"layer": "Hidden", "put": "bottom"}
    krita = ask(eye, plan("Done.", under, down, scope="anywhere"))
    assert krita.said[-1]["notes"] == ["The picture looks the same as before."]
    name = "layer", {"layer": "Bee", "rename": "Biene", "locked": True}
    krita = ask(eye, plan("Done.", name))
    assert krita.said[-1]["notes"] == [] and krita.said[-1]["edit"], "nobody expects to see a name"
    opacity = "layer", {"layer": "Bee", "opacity": 0.5}
    krita = ask(eye, plan("Done.", opacity, scope="anywhere"))
    assert krita.said[-1]["notes"] == [] and krita.said[-1]["edit"]


def test_white_on_nothing_can_be_seen(eye):
    """in krita, an empty canvas has grey squares"""
    d = scene.Drawing(400, 300)
    d.layer("Ink")
    white = "draw", {"layer": "Ink", **INK, "colour": "#ffffff"}
    krita = ask(eye, plan("Done.", white, scope="anywhere"), krita=FakeKrita(d))
    assert krita.work["Ink"].rgba.any() and krita.said[-1]["notes"] == []


def test_what_a_painting_replaces_is_told(eye):
    _, t = start(eye)
    before, d, notes = t.d.small(), t.d, lambda: Partner.notes(None, t, [("speedpaint", {})], before)
    for name in ("Colour", "Lines"):
        t.hid.append(d.named(name).id)
        d.set(d.named(name), visible=False)
    assert notes() == [
        "I hid your layers Colour and Lines, because the painting replaces them. They are still there."
    ]
    t.run("layer", {"layer": "Colour", "visible": True})  # a later step may think differently
    assert notes() == ["I hid your layer Lines, because the painting replaces it. It is still there."]
    t.run("layer", {"layer": "Lines", "visible": True})
    assert notes() == ["The picture looks the same as before."]


def test_a_message_that_is_still_being_written():
    message = 'I moved "it"\\ to the left – 3 px,\nand the 🐈 too.'
    text = json.dumps({"message": message, "steps": []})
    seen = [message_so_far(text[:n]) for n in range(len(text) + 1)]
    assert all(message.startswith(x) for x in seen)
    assert seen[-1] == message
    assert message_so_far('{"message": "never closed') == "never closed"


def test_the_drawing_in_words():
    a = np.zeros((100, 200, 4), np.uint8)
    b = a.copy()
    b[10:60, 20:120] = 255
    d = scene.Drawing(200, 100, [scene.Layer("Paper", b), scene.Layer("Lines", a, opacity=0.5)])
    d.layers[1].locked, d.layers[0].visible = True, False
    d.layers[1].blend = "multiply"
    drawing = Drawing(FakeKrita(d, active="Paper"))
    assert about(drawing) == (
        "Picture 200 x 100 pixels. Layers from top to bottom:\n"
        "- 'Lines' locked opacity 50% blend mode multiply empty\n"
        "- 'Paper' (active) hidden drawn area [0.1, 0.1, 0.6, 0.6]"
    )
    d.layers[1].name = "Paper"
    assert about(Drawing(FakeKrita(d))) == (
        "Picture 200 x 100 pixels. Layers from top to bottom (those with the same name have a number):\n"
        "- 'Paper #1' (active) locked opacity 50% blend mode multiply empty\n"
        "- 'Paper #2' hidden drawn area [0.1, 0.1, 0.6, 0.6]"
    )


def test_a_longer_conversation():
    drawing = Drawing(FakeKrita(scene.read(scene.make("flower"))))
    before = [{"you": "copy the bee", "nyalette": "I copied it.", "became": "not decided yet"}]
    text = question(drawing, {"words": "further down", "before": before, "change": True})
    assert "They asked: copy the bee\nYou answered: I copied it. (not decided yet)" in text
    assert "already contain your last edit" in text
    assert text.endswith("They ask: further down")

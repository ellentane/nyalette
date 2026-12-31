# SPDX-License-Identifier: GPL-3.0-or-later
"""What still works when Krita has no helper: copies and paint on one new layer, which the worker makes."""

import json

import numpy as np
import pytest
from PIL import Image
from start import BEE

import scene
from fake_krita import Bare, FakeKrita
from nyalette_worker import drawing
from nyalette_worker.ask import Partner
from nyalette_worker.pictures import Pictures
from nyalette_worker.pixels import on_white
from nyalette_worker.talk import Sorry
from script import Script, plan

WHY = "Nyalette's helper isn't installed. Without it Nyalette can only add new layers."
COPY = "copy", {"what": "the bee", "box": BEE, "places": [{"by": [0.1, 0.5]}, {"by": [-0.62, -0.02]}]}
SHADE = (
    "paint",
    {
        "layer": "Shadow",
        "points": [[0.3, 0.2], [0.7, 0.25], [0.6, 0.8], [0.2, 0.7]],
        "colour": "#203060",
        "opacity": 0.5,
        "softness": 0.02,
    },
)
ON_BEE = "paint", {**SHADE[1], "points": [[0.6, 0.1], [0.9, 0.1], [0.9, 0.4], [0.6, 0.4]], "only_on": BEE}
NOTHING = "copy", {**COPY[1], "box": [0.02, 0.9, 0.08, 0.98]}


def ask(eye, *answers, krita=Bare, **message):
    krita, brain = krita(scene.read(scene.make("flower"))), Script(list(answers))
    message = {"words": "do it"} | ({"on_top": WHY} if isinstance(krita, Bare) else {}) | message
    krita.brain = brain
    try:
        Partner(brain, eye, Pictures()).ask(krita, message)
    except Sorry as e:
        krita.sorry = str(e)
    assert not list(krita.folder.iterdir()), "files are left"
    return krita


@pytest.mark.parametrize("steps", [[COPY], [SHADE], [ON_BEE], [COPY, SHADE], [SHADE, COPY]])
def test_the_new_layer_looks_as_with_the_helper(eye, steps):
    answer = plan("Done.", *steps, scope="anywhere")
    bare, usual = ask(eye, answer), ask(eye, answer, krita=FakeKrita)
    assert set(bare.asked) <= {"state", "read", "layer"} | {x for x in bare.asked if " " in x}
    apart = np.abs(scene.flat(bare.kept()).astype(int) - scene.flat(usual.work)).max(-1)
    assert apart.max() <= (0 if len(steps) == 1 else 2)  # several layers became one: rounded differently
    assert bare.said[-1] == usual.said[-1]


def test_everything_is_on_one_layer(eye):
    krita = ask(eye, plan("Done.", COPY, SHADE, ON_BEE, scope="anywhere"))
    assert krita.new.name == "Copy of bee, Shadow"
    assert krita.asked["state"] == krita.asked["layer"] == 1


def test_a_layer_of_yours_with_that_name_stays_as_it_is(eye):
    krita = ask(eye, plan("Done.", ("paint", {**SHADE[1], "layer": "Colour"}), scope="anywhere"))
    assert krita.new.name == "Colour"
    assert krita.said[-1]["edit"]


def test_you_get_to_see_it_before_it_is_there(eye):
    krita = ask(eye, plan("Done.", COPY))
    want = Image.fromarray(on_white(scene.flat(krita.kept())))
    small = np.asarray(krita.picture)
    assert small.shape == (1176, 1568, 3)
    want = np.asarray(want.resize((1568, 1176), Image.Resampling.LANCZOS))
    assert np.abs(small.astype(int) - want).max() <= 2


@pytest.mark.parametrize("times", [2, 5])
def test_a_large_drawing(eye, times, monkeypatch):
    """here the tools look at a smaller version, which Krita can't make without the helper"""
    monkeypatch.setattr(drawing, "LONG", 1600 // times)
    answer = plan("Done.", COPY, ON_BEE, scope="anywhere")
    bare, usual = (ask(eye, answer, krita=k) for k in (Bare, FakeKrita))
    assert np.abs(scene.flat(bare.kept()).astype(int) - scene.flat(usual.work)).max() <= 2
    assert bare.asked["read picture"] <= -(-bare.work.h // 256)  # the whole picture is read only once


def test_a_step_that_fails_leaves_nothing_behind(eye):
    krita = ask(eye, plan("Done.", SHADE, NOTHING, scope="anywhere"), plan("Done.", COPY))
    assert krita.new.name == "Copy of bee"
    krita = ask(eye, *[plan("Done.", SHADE, NOTHING, scope="anywhere")] * 2)
    assert krita.new is None and "nothing drawn was found" in krita.sorry


def test_it_keeps_its_promise(eye):
    """scope object: what is painted elsewhere is noticed as always"""
    krita = ask(eye, plan("Done.", COPY, SHADE), plan("Done.", COPY))
    assert krita.new.name == "Copy of bee"
    assert "You promised scope object" in krita.brain.asked[1][0]


def test_only_two_tools_are_offered(eye):
    krita = ask(eye, plan("That isn't possible now."))
    rules, shape = krita.brain.rules, krita.brain.shape
    assert [x[2:].split(":")[0] for x in rules.splitlines() if x.startswith("- ")] == ["copy", "paint"]
    assert shape["properties"]["steps"]["items"]["properties"]["tool"]["enum"] == ["copy", "paint"]
    assert WHY in rules and "under" not in rules.split("- paint:")[1]
    assert krita.new is None and krita.said[-1]["edit"] is False


def test_with_the_helper_nothing_is_said_about_it(eye):
    krita = ask(eye, plan("It is a flower."), krita=FakeKrita)
    assert "helper" not in krita.brain.rules and "- speedpaint:" in krita.brain.rules


def test_other_tools_are_refused(eye):
    remove = "remove", {"what": "the bee", "box": BEE}
    krita = ask(eye, *[plan("Done.", remove)] * 2)
    assert krita.new is None and "no tool 'remove'" in krita.brain.asked[1][0]
    assert json.dumps(["copy", "paint"]).replace('"', "'") in krita.brain.asked[1][0]


def test_part_of_a_copy_may_lie_outside(eye):
    krita = ask(eye, plan("Done.", ("copy", {**COPY[1], "places": [{"by": [0.27, 0.0]}]})))
    left, _ = krita.at
    assert left < krita.work.w < left + krita.new.rgba.shape[1]

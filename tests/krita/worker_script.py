# SPDX-License-Identifier: GPL-3.0-or-later
"""The real worker with prepared answers instead of a model. It notes what the model would have been asked."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import knows
import scene
from nyalette_worker import tools
from nyalette_worker.ask import Partner
from nyalette_worker.film import Shelf
from nyalette_worker.find import Eye
from nyalette_worker.pictures import Pictures, fitting
from nyalette_worker.talk import Krita, Unable
from script import Script, plan

OUT = Path(os.environ["NYALETTE_OUT"])
BEE = [0.672, 0.165, 0.79, 0.325]


def copy(*by):
    return "copy", {"what": "the bee", "box": BEE, "places": [{"by": by}]}


NOTHING_THERE = "copy", {**copy(0.1, 0)[1], "box": [0.02, 0.9, 0.08, 0.98]}
ELSEWHERE = "layer", {"layer": "Lines", "opacity": 0.4}
PAINTING = "speedpaint", {"picture": "a house on a hill", "layer": "House", "alone": False, "finish": "rough"}
CARE = "speedpaint", {"picture": "a house on a hill", "layer": "House", "alone": False}
tools.WORK = 300  # strokes, or it would take minutes
ANSWERS = {
    "copy the bee": plan("I copied the bee.", copy(0.1, 0.5)),
    "paint a house": plan("I painted a house.", PAINTING),
    "paint it with care": plan("I painted a house.", CARE),
    "one more": plan("There are two copies now.", copy(-0.62, 0.55)),
    "two more": plan("There are three copies now.", copy(-0.62, 0.55), copy(-0.3, 0.6)),
    "what is it?": plan("It is a flower with a bee."),
    "what only claude knows": plan("It is a bee."),
    "remove the bee": plan("I can't take anything away now, because Nyalette's helper is off."),
    "copy the moon": plan("Done.", NOTHING_THERE),
    "copy both": plan("Done.", copy(-0.62, 0.55), NOTHING_THERE),
    "only the bee": plan("Done.", copy(0.1, 0.5), ELSEWHERE),
}


class Brain(Script):
    def ask(self, text, pictures=(), words=None):
        with open(OUT / "asked.jsonl", "a") as f:
            f.write(json.dumps(text) + "\n")
        asked = text.rsplit("They ask: ", 1)[-1]
        if asked == "think for long":
            for _ in range(3000):
                words("")
                time.sleep(0.02)
        if asked == "die":
            os._exit(3)
        if asked == "go wrong":
            raise ValueError("on purpose")
        if asked == "what only claude knows" and self.name != "claude":
            raise Unable("Codex has no idea.")
        return super().ask(text, pictures, words)


class Imagined(Pictures):
    """an image model that only knows a house on a hill"""

    def _make(self, words, w, h, like, paper):
        return scene.house(*fitting(w, h))[0]  # it makes none larger than that


said = []


def answer(text):
    """whoever only hears what was wrong says the same again"""
    _, new, asked = text.rpartition("They ask: ")
    if asked == "carry it out":
        said.append(plan("Done.", *json.loads((OUT / "steps.json").read_text()), scope="anywhere"))
    elif new:
        said.append(ANSWERS[asked])
    return said[-1]


def ask(krita, message):
    brain.name = message["thinks_with"]
    partner.ask(krita, message)


brain = Brain(answer, pause=0.01, aside=knows.said)
films = Shelf()
partner = Partner(brain, Eye(), Imagined(), films)
Krita().serve({"ask": ask}, beside=films.jobs)

# SPDX-License-Identifier: GPL-3.0-or-later
"""What an assistant would say about the house on a hill of scene.house() to an artist who paints it."""

import re

from PIL import Image

import scene
from nyalette_worker.artist import eyes, lines, study

W, H = 420, 300  # all numbers here are for this size


def part(name, kind, box, point, matters, far, of=""):
    return dict(name=name, kind=kind, box=box, points=[point], matters=matters, far=far, of=of)


PARTS = [
    part("sky", "ground", [0, 0, 420, 190], [60, 60], 0.3, 1.0),
    part("hill", "ground", [0, 150, 420, 300], [60, 260], 0.4, 0.5),
    part("house", "building", [200, 90, 320, 230], [300, 200], 1.0, 0.2),
    part("window", "feature", [226, 122, 254, 158], [233, 130], 0.8, 0.2, "house"),
]
MADE = {"sky": "general", "hill": "grass", "house": "stone", "window": "glow"}


def stroke(what, weight, how, *p):
    return {"what": what, "weight": weight, "how": how, "p": p}


DRAWN = {
    "sky": [],
    "hill": [stroke("top of the hill", 0.5, "curve", 0, 176, 60, 160, 120, 150, 200, 170)],
    "house": [
        stroke("left wall", 0.6, "corners", 200, 90, 200, 230),
        stroke("roof", 0.7, "corners", 200, 90, 320, 90),
        stroke("right wall", 0.8, "corners", 320, 90, 320, 230),
        stroke("corner", 0.5, "corners", 290, 90, 290, 230),
    ],
    "window": [stroke("frame", 0.6, "corners", 226, 122, 254, 122, 254, 158, 226, 158, 226, 122)],
}
GUIDES = [stroke("the top of the walls", 0.3, "curve", 180, 90, 340, 90)]


def said(rules, text):
    """for Script(aside=said): the answer to one of her questions"""
    if rules == study.NAMES:
        return {"about": "A house on a hill.", "parts": shown(PARTS, size(text)[0] / W)}
    if rules == study.GUIDES:
        k = size(text)[0] / W
        return {"lines": [{"what": g["what"], "helps": ["house"], "p": at(g["p"], k)} for g in GUIDES]}
    if rules == study.MADE:
        return {"parts": [{"part": x, "of": made} for x, made in MADE.items()]}
    if rules == lines.RULES:
        return drawn(text)
    assert rules == eyes.RULES, "nobody has told me what to say to this"
    bothers = [{"part": "house", "what": "darker", "much": 0.5, "words": "the wall is too pale"}]
    return {"bothers": bothers, "next": "window", "stop": False}


def size(text):
    return [int(x) for x in re.search(r"(\d+) pixels wide and (\d+) high", text).groups()]


def at(points, k, left=0, top=0):
    return [round((v - (top if i % 2 else left)) * k) for i, v in enumerate(points)]


def shown(parts, k):
    return [{**p, "box": at(p["box"], k), "points": [at(q, k) for q in p["points"]]} for p in parts]


def drawn(text):
    """the strokes in a view. Which one it is stands in the question"""
    small = Image.fromarray(scene.house(1800, 1286)[0])
    its = study.named(small, lambda *_: {"about": "A house on a hill.", "parts": shown(PARTS, 1000 / W)})
    asked = lines.questions(its)
    view = next(v for v in [*asked, lines.again(its, asked)] if v.words in text)
    up, (left, top) = small.width / W, view.box[:2]
    k = size(text)[0] / (view.box[2] - view.box[0]) * up

    def here(rows):
        return [{**s, "p": at(s["p"], k, left / up, top / up)} for s in rows]

    if not view.which:
        return {"remove": [], "add": []}
    strokes = [
        {"part": (p := PARTS[i]["name"]), "line": here(DRAWN[p]), "inner": []}
        for i in view.which
        if DRAWN[PARTS[i]["name"]]
    ]
    if "loose" not in view.shape["properties"]:
        return {"strokes": strokes}
    loose = [{"part": "house", **s} for s in here(DRAWN["house"][:3])]
    return {"order": ["house", "window", "hill", "sky"], "loose": loose, "strokes": strokes}

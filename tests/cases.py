# SPDX-License-Identifier: GPL-3.0-or-later
"""For jobs with several cases: each gets a fresh drawing, and what is wrong with it ends up in the log."""

import os
import traceback

import numpy as np
from PyQt6.QtCore import QPoint

from inside import OUT, app, close, differences, kids, log, look, open_drawing, state, unexpected
from krita import InfoObject
from nyalette.helper import FOLDER, Helper
from nyalette.host import BRUSHES
from nyalette.partner import nyalette

CASES = {}
_own = None


def helper():
    """Nyalette's own, or if that is off, one that only the test uses, to look into Krita"""
    global _own
    if nyalette().helper.on:
        return nyalette().helper
    _own = _own or Helper(FOLDER, OUT / "state")
    return _own


def case(f):
    CASES[f.__name__] = f
    return f


class Case:
    """what a case works with. problems: what a person would complain about; notes: more for the log"""

    def __init__(self, name):
        self.name, self.problems, self.notes = name, [], {}
        self.nyalette = nyalette()
        self.helper = helper()
        self.doc, self.view = open_drawing(OUT / "drawing.ora")

    def check(self, true, text):
        if not true:
            self.problems.append(text)

    def same(self, a, b, what):
        """two states of a drawing. Its layers can be right although Krita's picture of them is old"""
        found = differences(a, b)
        if "picture" in found:
            self.doc.refreshProjection()
            old = {a["picture"]: "the second", b["picture"]: "the first"}
            found.append(f"{old.get(state(self.doc)['picture'], 'neither')} was old")
        self.check(not found, f"{what}: {found[:8]}")

    def like(self, a, b, what, most=24, share=0.001):
        """two pictures of the canvas. share: how many pixels may differ by more than `most`"""
        d = np.abs(a - b).max(-1)
        far = (d > most).mean()
        self.notes[what] = [int(d.max()), round(float(far) * 100, 3)]
        if 0 < (d > most).sum() < 200:
            y, x = np.nonzero(d > most)
            self.notes[what].append(f"in {x.min()}..{x.max()}, {y.min()}..{y.max()}")
        self.check(far <= share, f"{what}: {far:.2%} of the canvas differ, by up to {d.max()}")

    def only(self, name):
        """opens the drawing again with nothing but this layer, like a photo"""
        for n in kids(self.doc.rootNode()):
            if n.name() != name:
                n.remove()
        file = OUT / f"only-{self.name}.ora"
        self.check(self.doc.exportImage(str(file), InfoObject()), "it wasn't saved, so the test is wrong")
        yield from close(self.doc)
        self.doc, self.view = open_drawing(file)
        yield 300

    def end(self):
        yield from close(self.doc)


def seen(was, now=None):
    """how much of the canvas has changed so much that a person sees it, from 0 to 1"""
    return float((np.abs((look() if now is None else now) - was).max(-1) > 12).mean())


def run_cases(kind):
    """all of them, or those that ONLY names. kind: a Case"""
    log("helper", on=nyalette().helper.on, why=nyalette().helper.why)
    before = helper().call("ny_squares")
    # with the first drawing Krita fills some caches of its own
    first, view = open_drawing(OUT / "drawing.ora")
    yield 500
    yours = view.currentBrushPreset()
    paper, presets = first.createNode("Marks", "paintlayer"), app.resources("preset")
    first.rootNode().addChildNode(paper, None)
    for name in filter(presets.get, BRUSHES.values()):  # and with the first stroke it keeps a brush's grain
        view.setCurrentBrushPreset(presets[name])
        paper.paintLine(QPoint(40, 40), QPoint(90, 60))
    view.setCurrentBrushPreset(yours)
    first.waitForDone()
    yield from close(first)
    yield 1000
    log("caches", squares=helper().call("ny_squares") - before)
    only = os.environ.get("ONLY", "").split() or CASES
    for name in filter(CASES.get, only):
        t = kind(name)
        yield 300
        try:
            yield from CASES[name](t)
            yield from t.end()
        except Exception:
            t.problems.append(traceback.format_exc()[-1500:])
        t.problems += [x[-1500:] for x in unexpected]
        unexpected.clear()
        log(name, problems=t.problems, **t.notes)
        yield 50

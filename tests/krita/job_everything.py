# SPDX-License-Identifier: GPL-3.0-or-later
"""Hundreds of requests in a row with all of Nyalette's tools, the real panel and the real worker, while
somebody paints. Run by tests/endurance.py --tools. Only the model is missing: what it would answer is made up
here, by chance."""

import json
import os
import random
import time
from pathlib import Path

from inside import (
    OUT,
    Dialogs,
    close,
    differences,
    kids,
    log,
    open_drawing,
    paint,
    press,
    sha,
    state,
    until,
)
from person import PREPARED, Person

EDITS, SEED = int(os.environ.get("EDITS", 12)), int(os.environ.get("SEED", 1))
r = random.Random(SEED)
BEE = {"what": "the bee", "box": [0.672, 0.165, 0.79, 0.325]}
YOURS = "Paper", "Colour", "Lines", "Bee"
BRUSHES = ["b) Basic-5 Size", "d) Ink-3 Gpen", "c) Pencil-2", "b) Airbrush Soft"]


def between(low, high):
    return round(r.uniform(low, high), 3)


def colour():
    return f"#{r.randrange(1 << 24):06x}"


def somewhere():
    """how far a copy of the bee lands from it, on the canvas"""
    return [between(-0.6, 0.15), between(-0.1, 0.6)]


def strokes():
    """in thousandths of the picture, with pressure"""
    for _ in range(r.randrange(1, 12)):
        x, y, points = r.randrange(1000), r.randrange(1000), []
        for _ in range(r.randrange(2, 7)):
            points.append(f"{x},{y},{r.randrange(1, 10)}")
            x, y = x + r.randrange(-150, 150), y + r.randrange(-150, 150)
        yield " ".join(points)


def drawn():
    how = {"brush": r.choice(["ink", "pencil", "soft", "marker"]), "size": between(0.003, 0.03)}
    return {**how, "colour": colour(), "opacity": between(0.4, 1), "strokes": list(strokes())}


def area():
    x, y = between(0, 0.8), between(0, 0.8)
    return [
        [x + between(0, 0.05), y],
        [x + 0.2, y + between(0, 0.1)],
        [x + between(0.1, 0.2), y + 0.2],
        [x, y + 0.15],
    ]


TOOLS = {
    "copy": lambda: (
        BEE
        | {
            "places": [
                {"by": somewhere(), "scale": between(0.5, 1.5), "rotate": between(-40, 40), "mirror": True}
            ]
        }
    ),
    "move": lambda: BEE | {"by": somewhere(), "scale": between(0.8, 1.3)},
    "remove": lambda: BEE | {"mend": drawn()},
    "recolour": lambda: BEE | {"colour": colour()},
    "paint": lambda: {
        "layer": r.choice(["Shade", "Colour", "Lines"]),
        "points": area(),
        "colour": colour(),
        "opacity": between(0.3, 1),
        "softness": r.choice([0, 0.01, 0.03]),
    },
    "draw": lambda: {"layer": r.choice(["Sketch", "Colour", "Lines"]), "inside": r.random() < 0.3, **drawn()},
    "perspective": lambda: {
        "points": [[between(-0.5, 1.5), between(0.1, 0.6)] for _ in range(r.randrange(1, 4))]
    },
    "layer": lambda: {
        "layer": r.choice(YOURS[1:]),
        **r.choice([{"opacity": between(0.4, 1)}, {"put": "top"}, {"visible": False}, {"locked": True}]),
    },
    "speedpaint": lambda: {
        "picture": "a house on a hill",
        "layer": "House",
        "alone": False,
        "finish": "rough",
        "style": r.choice(["realistic", "anime", "oil", "watercolour", "ink"]),
    },
}
OFTEN = {name: 1 for name in TOOLS} | {"speedpaint": 0.3}
ONLY_FOR_A_MOMENT = {"move", "remove", "recolour", "layer"}  # or there would soon be nothing left to ask for


class Endurance:
    def __init__(self, t):
        self.t, self.problems, self.refused = t, [], []
        self.count = dict.fromkeys(["shown", "kept", "stopped", "discarded"], 0)
        self.used, self.took = dict.fromkeys(TOOLS, 0), []

    def quiet(self):
        self.t.helper.call("ny_settle", self.t.doc, 0)
        return self.t.idle()

    def you_paint(self):
        """a stroke with one of your brushes. It may outlast this function"""
        doc = self.t.doc
        free = [
            n for n in kids(doc.rootNode()) if n.type() == "paintlayer" and not n.locked() and n.visible()
        ]
        x, y = r.randrange(doc.width()), r.randrange(doc.height())
        points = [(x, y)]
        for _ in range(r.randrange(1, 4)):
            x, y = x + r.randrange(-150, 150), y + r.randrange(-150, 150)
            points.append((x, y))
        how = {"size": r.choice([4, 18, 60]), "colour": colour(), "brush": r.choice(BRUSHES)}
        paint(self.t.view, r.choice(free), points, **how)

    def tidy(self):
        """you delete layers when there are too many"""
        doc = self.t.doc
        extra = [n for n in kids(doc.rootNode()) if n.type() == "paintlayer" and n.name() not in YOURS]
        if len(extra) > 4:
            chosen = r.choice(extra)
            chosen.setLocked(False)  # Krita deletes no locked ones, and Nyalette's guides are
            doc.setActiveNode(chosen)
            extra = chosen = None  # as long as Python holds a layer, its pixels stay
            yield 60
            press("remove_layer")
            yield self.quiet()

    def edit(self, i):
        t, doc = self.t, self.t.doc
        names = r.choices(list(OFTEN), OFTEN.values(), k=r.choice([1, 1, 2]))
        (OUT / "steps.json").write_text(json.dumps([(name, TOOLS[name]()) for name in names]))
        began = time.monotonic()
        t.type("carry it out")
        for _ in range(r.randrange(0, 3)):
            yield r.randrange(0, 500)
            self.you_paint()
        if r.random() < 0.08 and t.request.state == "working":
            t.click(t.panel.go)
            yield self.quiet()
            self.count["stopped"] += 1
            return
        yield until(lambda: t.request.state != "working", 120)
        self.took.append(time.monotonic() - began)
        if t.request.state != "showing":
            self.refused.append(f"{names}: {t.request.turn.note}")
            return
        self.count["shown"] += 1
        for name in names:
            self.used[name] += 1
        if r.random() < 0.3:
            self.you_paint()
        yield self.quiet()
        yield until(lambda: not t.request.preview.old, 10)
        if r.random() < 0.08:
            before = state(doc)
            t.click(t.panel.discard)
            yield self.quiet()
            self.same(i, before, "after Discard")
            self.count["discarded"] += 1
            return
        before, shown = state(doc), t.request.shown.after
        picture = sha(shown.pixelData(0, 0, doc.width(), doc.height()))
        shown = None
        if late := r.random() < 0.3:  # you are still painting when Keep is pressed
            self.you_paint()
        t.click(t.panel.keep)
        yield from t.becomes("idle")
        yield self.quiet()
        kept = state(doc)
        if not late and kept["picture"] != picture:
            self.wrong(f"{i} {names}: the preview was wrong")
        press("edit_undo")
        yield self.quiet()
        if late:
            before = state(doc)
        self.same(i, before, f"{names}, after undo")
        press("edit_redo")
        yield self.quiet()
        self.same(i, kept, f"{names}, after redo")
        if i % 3 or ONLY_FOR_A_MOMENT & set(names):
            press("edit_undo")
            yield self.quiet()
            self.same(i, before, f"{names}, after the second undo")
        else:
            self.count["kept"] += 1

    def same(self, i, was, when):
        if d := differences(was, state(self.t.doc)):
            self.wrong(f"{i} {when}: {d[:5]}")

    def wrong(self, text):
        self.problems.append(text)
        log("wrong", text=text)

    def memory(self):
        """of Krita and of the worker, in MB"""
        process = self.t.nyalette.link.process
        ids = {"krita": "self", "worker": process.processId() if process else None}
        return {k: int(Path(f"/proc/{i}/statm").read_text().split()[1]) // 256 for k, i in ids.items() if i}


def run():
    dialogs = Dialogs()
    first, _ = open_drawing(OUT / "drawing.ora")  # with the first drawing Krita fills some caches of its own
    yield 500
    yield from close(first)
    yield 1000
    t = Person("everything", PREPARED)
    e, start = Endurance(t), time.monotonic()
    yield from t.make_room()
    yield from t.ready()
    for i in range(EDITS):
        yield from e.edit(i)
        yield from e.tidy()
        if i % 25 == 24 or i == 4:
            squares, wrong = t.helper.call("ny_squares"), len(e.problems) + len(t.problems)
            log(
                "round",
                edit=i + 1,
                seconds=round(time.monotonic() - start),
                squares=squares,
                wrong=wrong,
                mb=e.memory(),
            )
    yield from t.end()
    problems = e.problems + t.problems
    took = sorted(e.took)
    log(
        "done",
        seed=SEED,
        edits=EDITS,
        **e.count,
        tools=e.used,
        nothing_came_of=e.refused,
        seconds=[round(took[len(took) // 2], 1), round(took[-1], 1)],
        wrong=len(problems),
        problems=problems[:20],
        dialogs=dialogs.seen,
    )

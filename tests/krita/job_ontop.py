# SPDX-License-Identifier: GPL-3.0-or-later
"""After a crash the helper is off. Nyalette can still add a new layer, with only Krita's own functions."""

import ctypes
import json

from PyQt6.QtCore import QSize

from cases import case, run_cases, seen
from inside import (
    OUT,
    close,
    numbers,
    open_drawing,
    paint,
    press,
    save,
    state,
    uid,
    until,
)
from nyalette import copies, helper, panel, request
from nyalette.request import KEPT, TAKEN
from person import Person

BEE = [0.672, 0.165, 0.79, 0.325]
COPY = "copy", {"what": "the bee", "box": BEE, "places": [{"by": [0.1, 0.5]}]}
AREA = [[0.05, 0.6], [0.3, 0.62], [0.28, 0.9], [0.06, 0.88]]
SHADE = "paint", {"layer": "Shadow", "points": AREA, "colour": "#203060", "opacity": 0.6, "softness": 0.01}


def asked():
    return [json.loads(x) for x in (OUT / "asked.jsonl").read_text().splitlines()]


def in_panel(t):
    """what the picture in the panel shows, and what the drawing would look like at that size"""
    view = t.panel.talk.views[-1].picture
    t.check(view.isVisible(), "there is no picture")
    mine, d = numbers(view.grab().toImage()), t.doc
    h, w, _ = mine.shape
    t.check(abs(h - w * d.height() / d.width()) <= 1, f"the picture is {w} x {h}, so it is squeezed")
    now = d.projection(0, 0, d.width(), d.height()).scaled(QSize(mine.shape[1], mine.shape[0]))
    return mine, numbers(now)


@case
def the_panel_says_why(t):
    yield from t.ready()
    text = t.panel.talk.invitation.text()
    t.check(text.startswith(helper.CRASHED) and text.endswith(panel.ON_TOP), text)
    t.check(t.panel.on.isVisible(), "there is no button for switching it on")
    t.check(not t.nyalette.helper.on, "it is on")


@case
def ask_see_keep(t):
    yield from t.make_room()
    yield from t.ready()
    yield from t.have(COPY, SHADE, keep=False)
    t.check(t.reads()[-1] == "Done.", f"{t.reads()}")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.check(copies.top_step(t.helper, t.doc) == t.top, "there is a new undo step before Keep")
    t.check(not t.panel.was.isVisible(), "there is a Before, although nothing lies over the canvas")
    t.check(seen(t.was) == 0, "something lies over the canvas")
    mine, now = in_panel(t)
    t.check(0.01 < seen(mine, now) < 0.2, f"{seen(mine, now):.2%} of the picture in the panel is new")
    save("panel-picture.png", mine)
    t.panel.grab().save(str(OUT / "panel-ontop.png"))
    active = uid(t.doc.activeNode())
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.check(t.reads()[-1] == KEPT, f"{t.reads()}")
    t.check(t.layers()[-1] == "Copy of bee, Shadow", f"{t.layers()}")
    t.check(uid(t.doc.activeNode()) == active, "you are on another layer now")
    d = t.doc
    now = numbers(d.projection(0, 0, d.width(), d.height()).scaled(QSize(mine.shape[1], mine.shape[0])))
    t.like(mine, now, "the picture in the panel and what was kept", most=40, share=0.01)
    t.check(seen(t.was) > 0.01, "nothing can be seen of it")
    kept = state(t.doc)
    yield from t.undo()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")
    yield until(lambda: t.reads()[-1] == TAKEN, 2)
    t.check(t.reads()[-1] == TAKEN, f"after Ctrl+Z it still says {t.reads()[-1]!r}")
    press("edit_redo")
    yield t.idle()
    again = state(t.doc)
    del kept["active"], again["active"]  # Krita itself goes to a layer that comes back
    t.same(kept, again, "after redo")
    yield until(lambda: t.reads()[-1] == KEPT, 2)
    t.check(t.reads()[-1] == KEPT, f"after redo it says {t.reads()[-1]!r}")
    t.check(not t.panel.back.isVisible(), "it offers to take it back, but can't know what Ctrl+Z would do")


@case
def discard_and_stop_leave_nothing(t):
    yield from t.ready()
    yield from t.have(COPY, keep=False)
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    t.check(not t.panel.talk.views[-1].picture.isVisible(), "the picture is still there")
    t.type("think for long")
    yield 700
    t.click(t.panel.go)
    yield from t.becomes("idle")
    t.check(t.reads()[-1] == "Stopped.", f"{t.reads()}")
    t.same(t.before, state(t.doc), "the drawing changed")


@case
def asked_for_more(t):
    yield from t.ready()
    yield from t.ask("remove the bee", then="idle")
    t.check("helper is off" in t.reads()[-1], f"{t.reads()}")
    t.same(t.before, state(t.doc), "the drawing changed")


@case
def something_different(t):
    """there is nothing to build on, so it is made anew, and the model is told"""
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield from t.ask("two more")
    t.check("(they want it to be different. It isn't in the drawing" in asked()[-1], asked()[-1])
    t.check("your last edit" not in asked()[-1], "it is told that the drawing contains the edit")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    t.check(t.layers().count("Copy of bee") == 1, f"{t.layers()}")
    yield from t.undo()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")


@case
def you_go_on_drawing(t):
    yield from t.ready()
    yield from t.have(COPY, keep=False)
    yours = t.layer("Lines")
    t.doc.setActiveNode(yours)
    paint(t.view, yours, [(200, 1000), (900, 1050), (1500, 900)])
    yield t.idle()
    drawn = state(t.doc)
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    t.check(uid(t.doc.activeNode()) == uid(yours), "you are on another layer now")
    yield from t.undo()
    t.same(drawn, state(t.doc), "after one Ctrl+Z only your own stroke is there")
    yield from t.undo()
    t.same(t.before["layers"], state(t.doc)["layers"], "after another one, that is gone as well")


@case
def groups_and_guides(t):
    """the new layer comes above all of yours. Krita keeps guides in a layer of its own, which stays on top"""
    t.group("Group", "Colour", "Lines", "Bee")
    t.helper.call("ny_guides", t.doc, t.doc, (ctypes.c_double * 2)(800, 500), 1)
    yield 200
    yield from t.ready()
    yield from t.have(COPY)
    t.check(t.layers() == ["Paper", "Group", "Copy of bee", "decorations-wrapper-layer"], f"{t.layers()}")
    yield from t.undo()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")


@case
def another_size(t):
    yield from t.ready()
    yield from t.have(COPY, keep=False)
    t.doc.resizeImage(0, 0, 1700, 1200)
    yield t.idle()
    now = state(t.doc)
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    t.check(t.reads()[-1] == copies.RESIZED, f"{t.reads()}")
    t.same(now, state(t.doc), "something was changed all the same")


@case
def closed_in_the_middle(t):
    yield from t.ready()
    other, _ = open_drawing(OUT / "drawing.ora")
    yield 300
    t.type("think for long")
    yield 500
    t.check(t.request.state == "working", t.request.state)
    yield from close(other)
    yield until(lambda: not t.nyalette.busy, 5)
    t.check(not t.nyalette.busy, "it still works on a drawing that isn't there")
    yield until(lambda: t.request and t.request.doc == t.doc, 5)
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    t.check(t.layers()[-1] == "Copy of bee", f"{t.layers()}")


@case
def zz_switched_on_again(t):
    """the last one, because from here on it is on"""
    yield from t.ready()
    yield from t.have(COPY)
    yield from t.have(SHADE, keep=False)
    gone, _ = open_drawing(OUT / "drawing.ora")
    yield 400
    t.check(any(x.doc == gone for x in t.nyalette.requests), "Nyalette doesn't know the second drawing")
    t.nyalette.timer.stop()
    gone.close()  # and before Nyalette has noticed that, you press the button
    yield 100
    t.click(t.panel.on)
    t.nyalette.timer.start()
    yield 600
    t.check(t.nyalette.helper.on and not t.panel.on.isVisible(), "it isn't on")
    t.check(t.request.state == "showing", "what is on offer is gone")
    yield from t.have(SHADE, keep=False)  # still without it, or the answers wouldn't fit the questions
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 600
    t.check(type(t.request) is request.Request, f"it is still a {type(t.request)}")
    t.check(t.reads().count("> carry it out") == 3, f"what was said before is gone: {t.reads()}")
    t.check(t.reads()[-1] == KEPT, f"nobody says what became of the last edit: {t.reads()}")
    t.check([t.layers().count(x) for x in ("Copy of bee", "Shadow")] == [1, 1], f"{t.layers()}")
    for note, key in (TAKEN, "edit_undo"), (KEPT, "edit_redo"):
        press(key)
        yield t.idle()
        yield 600
        t.check(t.reads()[-1] == note, f"after {key} it still says {t.reads()[-1]!r}")
    before = state(t.doc)
    yield from t.have(("remove", {"what": "the bee", "box": BEE}))
    t.check(t.request.can_undo, "it can't be taken back")
    yield from t.undo()
    t.same(before, state(t.doc), "after one Ctrl+Z")


def run():
    yield from run_cases(Person)

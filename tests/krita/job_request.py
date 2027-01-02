# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole way with the real panel and the real worker: typed, pressed and looked at as a person would.
Only the model's answers are prepared, see worker_script.py."""

import errno
import json
import math
import os
import random
import shutil
import signal
import time
from contextlib import contextmanager
from itertools import combinations
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QImage, QImageReader, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from cases import case, run_cases, seen
from inside import (
    OUT,
    app,
    canvas,
    close,
    kids,
    look,
    open_drawing,
    paint,
    press,
    state,
    tabs,
    until,
)
from nyalette import assistants, her, panel, partner, store
from nyalette import request as r
from nyalette.copies import top_step
from nyalette.follow import Follow
from person import LEFT, Person

BEE = [0.672, 0.165, 0.79, 0.325]


def pixels(image):
    """red green blue of a picture on white paper"""
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    all = np.frombuffer(image.constBits().asstring(image.sizeInBytes()), np.uint8)
    rgba = all.reshape(image.height(), image.width(), 4).astype(np.float32)
    alpha = rgba[..., 3:] / 255
    return rgba[..., :3] * alpha + 255 * (1 - alpha)


def asked():
    return [json.loads(x) for x in (OUT / "asked.jsonl").read_text().splitlines()]


@case
def ask_see_keep(t):
    yield from t.ready()
    start = time.monotonic()
    t.type("copy the bee")
    yield until(lambda: t.panel.talk.views and t.panel.talk.views[-1].lines, 5)
    t.notes["sign of life"] = round(time.monotonic() - start, 3)
    t.check(t.notes["sign of life"] < 1, "the first sign of life took too long")
    t.check(t.panel.field.toPlainText() == "", "the field isn't empty")
    t.check(t.keys() is canvas(), f"the keys go to {t.keys()}")
    yield from t.becomes("showing")
    t.notes["seconds"] = round(time.monotonic() - start, 1)
    want = [
        "> copy the bee",
        "+ Looking at the drawing",
        "+ Thinking",
        "+ Copying the bee",
        "+ Checking that nothing else changed",
        "I copied the bee.",
    ]
    t.check(t.reads() == want, f"{t.reads()}")
    shown = look()
    t.check(seen(t.was, shown) > 0.002, "nothing can be seen of it")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.check(top_step(t.helper, t.doc) == t.top, "there is a new undo step before Keep")
    t.check(not t.doc.modified(), "Krita would ask about saving before Keep")
    t.check(t.in_view(t.panel.talk.views[-1].words), "you have to scroll to see the answer")
    t.panel.grab().save(str(OUT / "panel-showing.png"))
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.like(shown, look(), "the preview and what was kept")
    t.check(t.reads()[-1] == r.KEPT, f"{t.reads()}")
    t.check(t.layers()[-1] == "Copy of bee", f"{t.layers()}")
    t.check(t.in_view(t.panel.talk.views[-1].note), "you have to scroll to see that it was kept")
    t.panel.grab().save(str(OUT / "panel-kept.png"))
    t.check(t.doc.modified(), "Krita wouldn't ask about saving after Keep")
    kept = state(t.doc)
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")
    t.check(not t.doc.modified(), "Krita would ask about saving although all is as it was")
    yield until(lambda: t.reads()[-1] == r.TAKEN, 2)
    t.check(t.reads()[-1] == r.TAKEN, f"after Ctrl+Z it still says {t.reads()[-1]!r}")
    yield t.idle()
    press("edit_redo")
    yield t.idle()
    t.same(kept, state(t.doc), "after redo")
    yield until(lambda: t.reads()[-1] == r.KEPT, 2)
    t.check(t.reads()[-1] == r.KEPT, f"after redo it says {t.reads()[-1]!r}")


@case
def you_can_watch(t):
    """every step can be seen as soon as it is done, and when you stop it, all of it is gone"""
    yield from t.ready()
    line = lambda x: f"{x},100,9 {x},500,9 {x},900,9"  # noqa: E731
    how = {"layer": "New", "brush": "marker", "size": 0.03, "colour": "#c03030"}
    steps = [("draw", {**how, "strokes": [line(40 + 23 * i)]}) for i in range(40)]
    (OUT / "steps.json").write_text(json.dumps(steps))
    much = []
    for stop in (False, True):
        t.type("carry it out")
        while t.request.state == "working":
            much.append(seen(t.was))
            if stop and much[-1] > 0.05:
                t.click(t.panel.go)
            yield 20
        if not stop:
            t.check(len(set(much)) > 5, f"it can't be watched: {sorted(set(much))}")
            t.check(much == sorted(much), f"it doesn't only grow: {much}")
            yield from t.becomes("showing")
            t.click(t.panel.discard)
        yield from t.becomes("idle")
        t.like(look(), t.was, "nothing of it is left")
    t.same(t.before, state(t.doc), "the drawing changed")


@case
def a_painting(t):
    """it grows on the canvas, stroke after stroke. Stop takes all of it away, and Keep is a single step"""
    yield from t.ready()
    for stop in (True, False):
        t.type("paint a house")
        much = []
        while t.request.state == "working":
            much.append(seen(t.was))
            if stop and much[-1] > 0.3:
                t.click(t.panel.go)
            yield 40
        yield from t.becomes("idle" if stop else "showing")
        if stop:
            t.like(look(), t.was, "nothing of it is left after Stop")
    t.check(len(set(much)) > 15, f"it can't be watched: {sorted(set(much))}")
    want = [
        "> paint a house",
        "+ Looking at the drawing",
        "+ Thinking",
        "+ Imagining the picture",
        "+ Looking at what is where",
        "+ Toning the canvas",
        "+ Sketching",
        "+ Blocking in the big shapes",
        "I painted a house.",
    ]
    t.check(t.reads()[-len(want) :] == want, f"{t.reads()}")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.check(top_step(t.helper, t.doc) == t.top, "there is a new undo step before Keep")
    shown = look()
    t.panel.grab().save(str(OUT / "panel-painting.png"))
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.like(shown, look(), "the preview and what was kept")
    t.check(t.layers()[-1] == "House", f"{t.layers()}")
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")


@case
def a_painting_like_a_person(t):
    """with a sketch first, mistakes, and whoever thinks looking at it with her"""
    yield from t.ready()
    there, yours = t.layers(), lies()
    for stop in (True, False):
        t.type("paint it with care")
        much, most = 0, 0.0
        while t.request.state == "working":
            more = seen(t.was)
            much, most = much + (more != most), max(most, more)
            if stop and "Painting" in " ".join(t.reads()) and more > 0.3:
                t.click(t.panel.go)
            yield 40
        yield from t.becomes("idle" if stop else "showing")
        if stop:
            yield until(lambda: like(lies(), yours), 3)  # the canvas glides back
            t.like(look(), t.was, "nothing of it is left after Stop")
    t.check(much > 15, f"it can't be watched: {much}")
    want = [
        "+ Imagining the picture",
        "+ Looking at what is where",
        "+ Thinking about how to draw it",
        "+ Sketching",
        "+ Painting",
        "I painted a house.",
    ]
    t.check(t.reads()[-len(want) :] == want, f"{t.reads()}")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.panel.grab().save(str(OUT / "panel-like-a-person.png"))
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    t.click(t.panel.film)
    yield 300
    t.check(t.panel.which.isVisible(), "nobody can choose between the two films")
    t.panel.which.close()
    t.panel.ask_where(True)
    yield 300
    t.check(t.panel.where.selectedFiles()[0].endswith("/House, over her shoulder.webp"), "another name")
    t.panel.where.accept()
    yield until(lambda: not t.nyalette.saving, 40)
    film = QImageReader(str(OUT / "House, over her shoulder.webp"))
    t.check(film.size().width() == 960 and film.imageCount() > 10, f"{film.size()}, {film.imageCount()}")
    (OUT / "House, over her shoulder.webp").unlink(missing_ok=True)
    new = set(t.layers()) - set(there)
    t.check({"House", "House, sketch"} <= new <= {"House", "House, sketch", "House, details"}, f"{new}")
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")


def lies():
    """how the canvas lies"""
    c = app.activeWindow().activeView().canvas()
    middle = c.preferredCenter()
    return middle.x(), middle.y(), c.zoomLevel(), c.rotation(), c.mirror()


def talks():
    """does Krita say something over the canvas?"""
    inside = canvas().findChildren(QWidget)
    there = [w for w in inside if w.metaObject().className() == "KisFloatingMessage" and w.isVisible()]
    return any(w.width() > 1 and w.height() > 1 for w in there)


def like(a, b):
    near = math.hypot(a[0] - b[0], a[1] - b[1]) * b[2] < 1.01  # Krita scrolls by whole pixels of the screen
    return near and abs(a[2] / b[2] - 1) < 1e-6 and abs(a[3] - b[3]) < 1e-6 and a[4] == b[4]


def changed(t, before):
    """left, top, right, bottom of all that is different in the drawing"""
    now = np.frombuffer(t.doc.pixelData(0, 0, t.doc.width(), t.doc.height()), np.uint8)
    off = (now != before).reshape(t.doc.height(), t.doc.width(), -1).any(2)
    y, x = np.nonzero(off)
    return (x.min(), y.min(), x.max(), y.max()) if len(x) else None


@case
def it_shows_what_she_sees(t):
    """turned, mirrored and near: every corner of her screen is where it is on hers"""
    yield from t.ready("Colour")
    w, h, c, yours = t.doc.width(), t.doc.height(), canvas(), lies()
    for where in (
        {"x": 0.5, "y": 0.5, "wide": 1.1, "high": 1.2, "turned": 0, "mirrored": False},
        {"x": 0.3, "y": 0.6, "wide": 0.4, "high": 0.3, "turned": 30, "mirrored": False},
        {"x": 0.3, "y": 0.6, "wide": 0.4, "high": 0.3, "turned": 30, "mirrored": True},
        {"x": 0.7, "y": 0.4, "wide": 0.2, "high": 0.3, "turned": -105, "mirrored": True},
    ):
        follow = Follow(t.doc)
        follow.look(**where)
        yield until(lambda f=follow: not f.timer.isActive())
        size = min(c.width() / (where["wide"] * w), c.height() / (where["high"] * h))
        a, side = math.radians(where["turned"]), -1 if where["mirrored"] else 1
        for x, y in ((-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)):  # from what is in the middle
            at = t.on_canvas(((where["x"] + x) * w, (where["y"] + y) * h))
            right, down = x * w * size, y * h * size
            want_x = c.width() / 2 + side * (right * math.cos(a) - down * math.sin(a))
            want_y = c.height() / 2 + right * math.sin(a) + down * math.cos(a)
            off = math.hypot(at.x() - want_x, at.y() - want_y)
            t.check(off < 2.5, f"{where}: {off:.1f} pixels off at {x}, {y}")
        follow.end()
        yield until(lambda f=follow: not f.timer.isActive())
        t.check(like(lies(), yours), f"{where}: {lies()} instead of {yours}")


@case
def the_canvas_follows_her(t):
    """and is yours again at once, as you had left it, whatever you do"""
    yield from t.ready("Colour")
    view = t.view.canvas()
    view.setZoomLevel(0.45)
    view.setRotation(15)
    yield until(lambda: not talks())
    yours, kind = lies(), QEvent.Type
    plain = np.frombuffer(t.doc.pixelData(0, 0, t.doc.width(), t.doc.height()), np.uint8)
    line = [(500, 500), (560, 520), (640, 560)]
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton

    for way in ("a pen comes", "a press without warning", "the wheel", "nothing", "switched off"):
        store.change("follows", "no" if way == "switched off" else "yes")
        t.type("paint it with care")
        seen_, messages = set(), 0
        while t.request.state == "working":
            now = lies()
            seen_.add(tuple(round(float(x), 2) for x in now))
            messages += talks()
            if way not in ("nothing", "switched off") and len(seen_) > 25 and not like(now, yours):
                break
            yield 20
        t.check(not messages, f"{way}: Krita talks about the zoom, {messages} times")
        if way == "switched off":
            t.check(len(seen_) == 1, f"switched off, and it lay in {len(seen_)} ways")
            break
        t.notes[f"{way}: ways in which it lay"] = len(seen_)
        t.check(len(seen_) > 20, f"{way}: the canvas lay only in {len(seen_)} ways")
        if way == "a pen comes":
            yield from t.pen(line)
            t.check(like(lies(), yours), f"{way}: {lies()} instead of {yours}")
            where = changed(t, plain)
            fits = where and where[0] > 440 and where[1] > 440 and where[2] < 700 and where[3] < 620
            t.check(fits, f"{way}: the stroke is at {where}")
            press("edit_undo")
            yield t.idle()
        elif way == "a press without warning":
            t.pen_event(kind.TabletPress, line[0], 0.7, left, left)
            t.check(like(lies(), yours), f"{way}: {lies()} instead of {yours}")
            for p in line:
                t.pen_event(kind.TabletMove, p, 0.7, none, left)
                yield 10
            t.pen_event(kind.TabletRelease, line[-1], 0, left, none)
            yield 200
            yield t.idle()
            t.check(changed(t, plain) is None, f"{way}: it has drawn at {changed(t, plain)}")
        elif way == "the wheel":
            at = QPointF(canvas().rect().center())
            e = QWheelEvent(
                at,
                canvas().mapToGlobal(at),
                QPoint(),
                QPoint(0, 120),
                none,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            QApplication.sendEvent(canvas(), e)
            yield 100
            t.check(not like(lies(), yours), f"{way}: you wanted to look around, and it went back")
        mine = lies()
        yield 700
        if way != "nothing":
            t.check(like(lies(), mine), f"{way}: she has taken the canvas back")
            t.click(t.panel.go)
        yield from t.becomes("idle" if way != "nothing" else "showing")
        yield 1500
        if way == "nothing":
            t.check(like(lies(), yours), f"{way}: in the end it is {lies()} instead of {yours}")
            t.click(t.panel.discard)
            yield from t.becomes("idle")
        elif way == "the wheel":
            view.setMirror(yours[4])
            view.setRotation(yours[3])
            view.setZoomLevel(yours[2])
            view.setPreferredCenter(QPointF(*yours[:2]))
            yield until(lambda: not talks())
            yours = lies()
    yield from t.becomes("showing")
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    store.change("follows", "yes")
    yield t.idle()
    t.same(t.before, state(t.doc), "after all of it")
    view.setRotation(0)


@case
def an_illustration(t):
    """a painting with several layers is a single step as well, and Stop takes all of them away"""
    yield from t.ready()
    how = {"picture": "a house on a hill", "layer": "House", "alone": False, "style": "anime"}
    (OUT / "steps.json").write_text(json.dumps([("speedpaint", how | {"finish": "rough"})]))
    for stop in (True, False):
        t.type("carry it out")
        while t.request.state == "working":
            if stop and "+ Inking the lines" in t.reads():
                t.click(t.panel.go)
            yield 40
        yield from t.becomes("idle" if stop else "showing")
        if stop:
            t.like(look(), t.was, "nothing of it is left after Stop")
            t.same(t.before, state(t.doc), "the drawing changed")
    shown = look()
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.like(shown, look(), "the preview and what was kept")
    t.check(t.layers()[-2:] == ["House", "House, lines"], f"{t.layers()}")
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")
    press("edit_redo")
    yield t.idle()
    t.check(t.layers()[-2:] == ["House", "House, lines"], f"after redo: {t.layers()}")


@case
def the_film(t):
    """a painting that you have kept can be had as a film. Until you ask for one, there is none anywhere"""
    yield from t.ready()
    t.type("paint a house")
    yield from t.becomes("showing", 60)
    t.check(not t.panel.film.isVisible(), "there is a film of what you haven't kept")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 300
    t.click(t.panel.film)
    yield 300
    where = t.panel.where
    t.check(
        where.isVisible() and where.selectedFiles()[0].endswith("/House.webp"), f"{where.selectedFiles()}"
    )
    where.accept()
    yield 50
    t.check(not t.panel.film.isEnabled(), "it can be saved twice at the same time")
    yield until(lambda: not t.nyalette.saving, 40)
    yield 300
    t.check(t.panel.news.text().endswith("/House.webp"), f"{t.panel.news.text()!r}")
    film, last, many = QImageReader(str(OUT / "House.webp")), None, 0
    while not (picture := film.read()).isNull():
        last, many = picture, many + 1
    t.notes["pictures"] = many
    t.check(many > 10, f"only {many} pictures")
    size, how = last.size(), Qt.TransformationMode.SmoothTransformation
    now = t.doc.projection(0, 0, t.doc.width(), t.doc.height())
    a, b = (pixels(x) for x in (last, now.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, how)))
    t.notes["off"] = round(float(np.abs(a - b).mean()), 2)
    t.check(t.notes["off"] < 3, "the film doesn't end with the painting that you have kept")
    (OUT / "House.webp").unlink(missing_ok=True)  # or the next case is asked whether to overwrite it
    press("edit_undo")
    yield t.idle()
    yield 500
    t.check(not t.panel.film.isVisible(), "there is still a film of what you took back")


@case
def discard(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    t.same(t.before, state(t.doc), "after Discard")
    t.check(top_step(t.helper, t.doc) == t.top, "there is a new undo step")
    t.like(look(), t.was, "the canvas after Discard", most=0)
    t.check(t.reads()[-1] == "Discarded.", f"{t.reads()}")
    t.check(not t.panel.choice.isVisible(), "the buttons are still there")


@case
def her_ears(t):
    """Nyalette looks over the edge of the field, and her ears and eyes tell how things are"""
    yield from t.make_room()
    yield from t.ready()
    she = t.panel.her
    her.LASTS = 60  # on a busy computer she would have forgotten it before this looks

    def feels(mood, why):
        yield until(lambda: she.mood == she.shown == mood, 3)
        t.check(she.mood == she.shown == mood, f"{why}: she is {she.mood}, and {she.shown} can be seen")
        t.check(not she.face(mood).isNull(), f"there is no picture of her when she is {mood}")
        t.check(she.toolTip() == she.accessibleName() == her.SAYS[mood], f"{she.toolTip()!r}")

    yield from feels(her.CALM, "at first")
    moods = her.CALM, her.CURIOUS, her.PAINTING, her.PLEASED, her.OFFENDED, her.CAUGHT
    faces = [she.face(mood).toImage() for mood in moods]
    t.check(all(a != b for a, b in combinations(faces, 2)), "she looks the same in two moods")
    t.check(len({(f.width(), f.height()) for f in faces}) == 1, "she jumps when her mood changes")
    low = she.mapToGlobal(she.rect().bottomLeft()).y() + 1 - her.FINGERS
    edge = t.panel.field.parentWidget().mapToGlobal(t.panel.field.parentWidget().rect().topLeft()).y()
    t.check(abs(low - edge) <= 1, f"she doesn't hold on to the field: {low}, {edge}")
    under = app.activeWindow().qwindow().childAt(she.mapTo(app.activeWindow().qwindow(), she.rect().center()))
    t.check(under is she, f"{under} lies over her")
    t.type("copy the bee", enter=False)
    yield from feels(her.CURIOUS, "while you type")
    t.type("", enter=True)
    t.check(she.mood == her.PAINTING, f"while it works she is {she.mood}")
    yield from t.becomes("showing")
    yield from feels(her.CALM, "when you decide")
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    yield from feels(her.OFFENDED, "after Discard")
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield from feels(her.PLEASED, "after Keep")
    t.panel.grab().save(str(OUT / "panel-pleased.png"))
    yield from t.ask("what is it?", "idle")
    yield from feels(her.CALM, "after an answer")
    press("edit_undo")
    yield from feels(her.OFFENDED, "after Ctrl+Z, with a question in between")
    her.LASTS = 0
    yield from feels(her.CALM, "after a while")
    yield from t.ask("copy the moon", "idle")
    yield from feels(her.CAUGHT, "after something that didn't work, however long ago that was")
    her.LASTS = 60
    for press_it, mood in ((t.panel.keep, her.PLEASED), (t.panel.discard, her.OFFENDED)):
        yield from t.ask("copy the bee")
        yield from feels(her.CALM, "when you decide, after something that didn't work")
        yield from t.ask("copy the moon")
        yield from feels(her.CAUGHT, "after a change that didn't work")
        t.click(press_it)
        yield from t.becomes("idle")
        yield from feels(mood, "after such a change and your decision")
    her.LASTS = 0
    yield from feels(her.CALM, "after a while")
    t.panel.hint.say("This is longer than what fits beside her. " * 3)
    yield 600
    t.check(not she.isVisible(), "she takes the room that a long message needs")
    t.panel.hint.say("")
    yield 600
    t.check(she.isVisible(), "she doesn't come back after a long message")
    QTest.mouseClick(she, LEFT)
    yield from feels(her.OFFENDED, "when you poke her")
    yield until(lambda: she.mood == her.CALM, her.POKED + 2)
    t.panel.more.menu().aboutToShow.emit()
    t.check(t.panel.shows_her.isChecked(), "the menu doesn't know that she is there")
    t.panel.shows_her.trigger()
    yield 300
    t.check(not she.isVisible() and store.settings()["her"] == "hidden", "she doesn't go")
    t.panel.shows_her.trigger()
    yield 300
    t.check(she.isVisible() and store.settings()["her"] == "shown", "she doesn't come back")


@case
def her_room(t):
    """in a low panel she is there as long as nothing has to be scrolled for it"""
    yield from t.make_room(240)
    yield from t.ready()
    she, bar = t.panel.her, t.panel.talk.verticalScrollBar()
    yield until(she.isVisible, 2)
    high = t.panel.widget().height()
    t.check(high < panel.ROOM, f"this panel isn't low: {high}")
    t.check(she.isVisible() and not bar.maximum(), f"no room for her, or for what it says: {bar.maximum()}")
    t.panel.grab().save(str(OUT / "panel-low.png"))
    for _ in range(3):
        yield from t.ask("what is it?", "idle")
    yield 600
    seen_her = set()
    for _ in range(12):
        seen_her.add(she.isVisible())
        yield 100
    t.check(seen_her == {False}, f"beside a long conversation she is there: {seen_her}")
    yield from t.make_room()
    yield until(she.isVisible, 2)
    t.check(she.isVisible(), "she doesn't come back when there is room")


@case
def her_room_at_every_size(t):
    """she stays or stays away. In some narrow panels she came and went by herself, four times a second"""
    yield from t.make_room()
    yield from t.ready()
    yield from t.ask("what is it?", "idle")
    p, bar, wrong = t.panel, t.panel.talk.verticalScrollBar(), []
    p.setFloating(True)
    for hint in "", "Nothing in this drawing looks like that. Say where it is.":
        for wide in range(225, 300, 15):
            for high in range(190, 300, 9):
                p.resize(wide, high)
                p.hint.say(hint)
                seen_her = []
                for _ in range(8):
                    yield 12
                    p.look()
                    seen_her.append((p.her.isVisible(), bar.maximum() > 0))
                end, size = seen_her[4:], p.widget().size()
                if size.height() < panel.ROOM and (len(set(end)) > 1 or (True, True) in end):
                    wrong.append((bool(hint), size.width(), size.height(), end))
    p.setFloating(False)
    t.check(not wrong, f"{len(wrong)} sizes: {wrong[:4]}")


@case
def change(t):
    yield from t.make_room()
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.check("different" in t.panel.field.placeholderText(), "the field doesn't ask what should be different")
    one = look()
    yield from t.ask("one more")
    two = look()
    t.check(seen(one, two) > 0.002, "the change can't be seen")
    t.check("already contain your last edit" in asked()[-1], "the model wasn't told about the first edit")
    t.check("They asked: copy the bee" in asked()[-1], "the model wasn't told what you asked first")
    t.same(t.before, state(t.doc), "the drawing changed before Keep")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    t.check(t.layers().count("Copy of bee") == 2, f"{t.layers()}")
    t.like(two, look(), "the preview and what was kept")
    press("edit_undo")
    yield t.idle()
    t.same(t.before, state(t.doc), "after one Ctrl+Z")


@case
def change_that_comes_to_nothing(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    one = look()
    yield from t.ask("copy the moon")
    t.check("tried it twice" in t.reads()[-1], f"{t.reads()}")
    t.like(one, look(), "what you see after a change that didn't work", most=0)
    yield from t.ask("copy both")
    t.check("tried it twice" in t.reads()[-1], f"{t.reads()}")
    t.like(one, look(), "what you see after a change of which one half worked", most=0)
    t.type("two more")
    yield until(lambda: t.did("Copying the bee"), 20, every=1)
    t.click(t.panel.go)
    yield from t.becomes("showing", 3)
    t.like(one, look(), "what you see after Stop between two steps", most=0)
    t.type("one more")
    yield until(lambda: t.did("Copying the bee") and not t.nyalette.busy, 20, every=1)
    t.check(t.request.state == "working", "the test came too late")
    t.click(t.panel.go)
    yield from t.becomes("showing", 3)
    t.like(one, look(), "what you see after Stop at the last moment", most=0)
    t.type("think for long")
    yield 600
    t.click(t.panel.go)
    yield from t.becomes("showing", 3)
    t.check(t.reads()[-1] == "Stopped.", f"{t.reads()}")
    t.like(one, look(), "what you see after Stop", most=0)
    yield from t.ask("what is it?")
    t.check(t.reads()[-1] == "It is a flower with a bee.", f"{t.reads()}")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    t.check(t.layers().count("Copy of bee") == 1, f"{t.layers()}")


@case
def before(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    shown = look()
    QTest.mousePress(t.panel.was, LEFT)
    yield 200
    t.like(look(), t.was, "while Before is held", most=0)
    paint(t.view, t.doc.nodeByName("Lines"), [(100, 100), (180, 140)], colour="#e01010")
    yield 900
    t.check(seen(t.was) < 0.02, "the edit came back while Before was held")
    QTest.mouseRelease(t.panel.was, LEFT)
    yield 200
    t.check(seen(shown) < 0.02, "it isn't back after letting go")


@case
def you_drew_there(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    paint(t.view, t.doc.nodeByName("Lines"), [(100, 900), (300, 1000)], size=20, colour="#e01010")
    yield until(lambda: t.request.preview.old, 3)
    yield until(lambda: not t.request.preview.old, 5)
    yield 200
    t.check(t.reads()[-1] == "I copied the bee.", f"{t.reads()}")
    # the copy lies on a layer of its own, so even here nothing of yours is in its way
    paint(t.view, t.doc.nodeByName("Lines"), [(1300, 900), (1400, 960)], size=20, colour="#e01010")
    yield until(lambda: t.request.preview.old, 3)
    yield until(lambda: not t.request.preview.old, 5)
    yield 200
    shown = look()
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 250
    t.like(shown, look(), "the preview with your strokes and what was kept")
    yield t.idle()
    press("edit_undo")
    yield t.idle()
    red = np.frombuffer(bytes(t.doc.nodeByName("Lines").pixelData(200, 950, 1, 1)), np.uint8)
    t.check(red[2] > 180, f"your stroke is gone: {red}")


@case
def meanwhile(t):
    """what you do yourself in the same place stays, and Nyalette says so"""
    bee = ["remove", {"what": "the bee", "box": [0.672, 0.165, 0.79, 0.325]}]
    petals = ["recolour", {"what": "it", "box": [0.21, 0.11, 0.565, 0.905], "colour": "#3060d0"}]
    name = ["layer", {"layer": "Bee", "rename": "Biene"}]
    out = "{} Bee, so what Nyalette did there is left out."
    yield from t.ready()

    def ends(what, note, keep=False):
        if keep:
            t.click(t.panel.keep)
        yield from t.becomes("idle")
        yield t.idle()
        t.check(t.reads()[-1] == note, f"{what}: {t.reads()[-1]!r}")

    yield from t.have(bee, keep=False)
    t.layer("Bee").setLocked(True)
    yield from ends("locked", out.format("You locked"), keep=True)
    t.layer("Bee").setLocked(False)

    yield from t.have(bee, petals, keep=False)
    t.layer("Bee").setLocked(True)
    yield from ends("one of two locked", f"{r.KEPT} {out.format('You locked')}", keep=True)
    now, was = ({n["name"]: n["pixels"] for n in x["layers"]} for x in (state(t.doc), t.before))
    t.check([x for x in was if was[x] != now[x]] == ["Colour"], "the wrong layers changed")
    yield from t.undo()
    t.layer("Bee").setLocked(False)

    yield from t.have(petals, keep=False)
    paint(t.view, t.doc.nodeByName("Colour"), [(560, 400), (680, 420)], size=30, colour="#20a040")
    yield until(lambda: t.request.preview.old, 3)
    yield until(lambda: not t.request.preview.old, 5)
    yield 100
    t.check(t.reads()[-1] == r.MEANWHILE["clash"], f"you painted there: {t.reads()[-1]!r}")
    yield from ends("painted", f"{r.KEPT} {r.MEANWHILE['clash']}", keep=True)
    yield from t.undo(2)
    t.same(t.before, state(t.doc), "after undo")

    yield from t.have(name, keep=False)
    t.layer("Bee").setName("Hummel")
    yield from ends("renamed", "What you have changed about Hummel stays.", keep=True)
    t.layer("Hummel").setName("Bee")

    yield from t.have(bee, keep=False)
    t.layer("Bee").remove()
    yield from ends("deleted", out.format("You deleted"))
    t.check(not t.panel.choice.isVisible(), "there is nothing left to keep, but the buttons are there")


@case
def stop(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.click(t.panel.discard)
    yield 1500
    squares = t.helper.call("ny_squares")
    for wait in (0, 30, 120, 700):
        t.type("think for long")
        yield wait
        t.click(t.panel.go)
        t.check(t.request.state == "idle", f"it is still {t.request.state} after Stop")
        t.check(t.reads()[-1] == "Stopped.", f"{t.reads()}")
        yield 50
    yield from t.ask("copy the bee")
    t.click(t.panel.discard)
    yield 1500
    t.same(t.before, state(t.doc), "after Stop")
    left = t.helper.call("ny_squares") - squares
    t.check(left == 0, f"{left} squares of hidden copies are still in the memory")


@case
def a_frame_you_are_drawing(t):
    """the crop tool cuts as soon as Krita asks its tools to come to an end"""
    yield from t.ready()

    def size():
        return t.doc.width(), t.doc.height()

    app.action("KisToolCrop").trigger()
    yield 200
    yield from t.pen([(300, 300), (500, 450), (1100, 900)])
    yield from t.ask("copy the bee")
    t.check(size() == (1600, 1200), f"asking has cut the drawing to {size()}")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    t.check(size() == (1600, 1200), f"Keep has cut the drawing to {size()}")
    t.check(t.reads()[-1] == r.KEPT, f"{t.reads()}")
    QTest.keyClick(canvas(), Qt.Key.Key_Return)
    yield 500
    yield t.idle()
    t.check(size() == (800, 600), f"your own frame is gone: {size()}")
    yield from t.undo(2)
    app.action("KritaShape/KisToolBrush").trigger()
    yield 200
    t.same(t.before, state(t.doc), "after two undos")


@case
def something_you_have_open(t):
    """Krita applies a transformation before it saves or copies a drawing"""
    yield from t.ready("Bee")
    app.action("KisToolTransform").trigger()
    yield 500
    yield from t.pen([(1170, 300), (1150, 330), (1070, 400)], idle=False)
    yield 500
    t.check(t.helper.call("ny_idle", t.doc) == 0, "the transformation isn't open")
    began = time.monotonic()
    yield from t.ask("copy the bee")
    t.check(time.monotonic() - began < 15, "it has waited for the transformation")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield from t.undo(2)
    app.action("KritaShape/KisToolBrush").trigger()
    yield 200
    t.same(t.before, state(t.doc), "after two undos")


@case
def a_move_is_still_open(t):
    """nothing can be copied until it is finished. An edit that is ready must not be lost over that"""
    yield from t.ready("Colour")
    t.type("copy the bee")
    yield until(lambda: t.request.copies)
    app.action("KritaTransform/KisToolMove").trigger()
    yield 100
    yield from t.pen([(300, 700), (310, 705), (340, 720)], idle=False)
    yield until(lambda: f". {r.OPEN}" in t.reads(), 15)
    t.check(t.reads()[-2:] == [f". {r.OPEN}", "I copied the bee."], f"{t.reads()}")
    yield 1500
    t.check(t.request.state == "working", f"it is {t.request.state} before the move is finished")
    QTest.keyClick(canvas(), Qt.Key.Key_Return)
    yield from t.becomes("showing", 5)
    t.check(not [x for x in t.reads() if r.OPEN in x], f"{t.reads()}")
    yield from t.pen([(300, 700), (310, 705), (340, 720)], idle=False)  # the same while you look at it
    yield 2500
    t.check(t.request.state == "showing", f"it is {t.request.state}")
    t.check(not [x for x in t.reads() if r.OPEN in x], f"{t.reads()}")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield from t.undo(3)
    app.action("KritaShape/KisToolBrush").trigger()
    yield 200
    t.same(t.before, state(t.doc), "after three undos")


@case
def a_filter_is_still_open(t):
    yield from t.ready("Colour")
    app.action("krita_filter_blur").trigger()
    yield 500
    t.type("copy the bee")
    yield until(lambda: t.reads()[-1] == f". {r.OPEN}", 15)
    t.check(t.reads()[1:] == [". Looking at the drawing", f". {r.OPEN}"], f"{t.reads()}")
    [window] = [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.inherits("KisDlgFilter")]
    window.reject()
    yield from t.becomes("showing", 10)
    t.check(t.reads()[1:3] == ["+ Looking at the drawing", "+ Thinking"], f"{t.reads()}")
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    t.same(t.before, state(t.doc), "after discarding")


@case
def nothing_is_autosaved(t):
    """a hidden copy belongs to the same file, so it could take the place of what Krita has saved of yours"""
    app.writeSetting("", "AutoSaveInterval", "1")
    yours = OUT / "drawing.ora-autosave.kra"
    yours.write_text("what Krita has saved of your drawing")
    yield from t.ready()
    yield from t.ask("copy the bee")
    yield 3000
    t.check(yours.read_text(errors="replace")[:4] == "what", "the preview was saved over it")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield 3000
    app.writeSetting("", "AutoSaveInterval", "0")
    t.check(yours.read_text(errors="replace")[:4] == "what", "it was replaced after Keep")
    yours.unlink()


@case
def other_plugins_hear_nothing(t):
    """to them it would look as if your drawing had been closed"""
    heard = []
    notifier = app.notifier()
    notifier.setActive(True)
    notifier.imageClosed.connect(heard.append)
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield 500
    t.check(heard and not any(heard), f"{heard}")
    notifier.imageClosed.disconnect(heard.append)


@case
def a_late_order(t):
    """what a stopped request had still sent may not end up in the next one"""
    yield from t.ready()
    t.type("think for long")
    yield until(lambda: t.request.job, 5)
    late = {"job": t.request.job, "what": "do", "n": 7, "order": "state", "details": {}}
    t.click(t.panel.go)
    t.type("copy the bee")
    t.nyalette.link.said.emit(late)
    t.nyalette.link.said.emit({"job": late["job"], "what": "words", "text": "of the one before"})
    t.check(not t.request.turn.words, f"it says {t.request.turn.words!r}")
    yield from t.becomes("showing")
    t.click(t.panel.discard)


@case
def a_worker_that_hangs(t):
    """another one takes its place, even if you have asked for something else by then. One that works stays"""
    patience, partner.LATEST = partner.LATEST, 1.5
    yield from t.ready()
    for hangs, soon in ((False, False), (False, True), (True, True), (True, False)):
        t.type("think for long")
        yield until(lambda: t.request.job, 5)
        yield 300
        one = t.nyalette.link.process.processId()
        if hangs:
            os.kill(one, signal.SIGSTOP)
        t.click(t.panel.go)
        t.check(t.request.state == "idle", f"it is still {t.request.state} after Stop")
        if not soon:
            yield 2500
            t.check(Path(f"/proc/{one}").exists() != hangs, f"hangs: {hangs}, but is it still there?")
        t.type("copy the bee")
        yield from t.becomes("showing", 12)
        yield 0 if hangs else 2000
        other = t.nyalette.link.process.processId()
        t.check((other != one) == hangs, f"hangs: {hangs}, the worker was {one} and is {other}")
        t.click(t.panel.discard)
        yield from t.becomes("idle")
    partner.LATEST = patience


@case
def stop_a_change(t):
    """also in the short moments in which the hidden copies are being made"""
    yield from t.ready()
    yield from t.ask("copy the bee")
    one = look()
    for wait in [*range(0, 200, 8), 400]:
        t.type("think for long")
        yield wait
        t.click(t.panel.go)
        yield wait % 40
        t.check(t.request.state in ("working", "showing"), f"it is {t.request.state} after Stop at {wait} ms")
    yield from t.becomes("showing", 5)
    t.like(one, look(), "what you see after all this", most=0)
    for wait in range(0, 120, 8):
        paint(t.view, t.doc.nodeByName("Lines"), [(40, 1100), (90, 1150)], colour="#2060d0")
        yield 300 + wait
        t.type("think for long")
        yield 5
        t.click(t.panel.go)
    yield from t.becomes("showing", 5)
    t.click(t.panel.discard)


@case
def closing_the_panel(t):
    """nothing may lie over the canvas while you can't see the buttons for it"""
    yield from t.ready()
    yield from t.ask("copy the bee")
    t.panel.close()
    yield 300
    was = look()  # the canvas is wider now
    t.check(t.helper.call("ny_shown", t.doc) == 1, "the result is gone for good")
    t.panel.show()
    yield 300
    t.check(seen(t.was) > 0.002, "it isn't there after opening the panel again")
    t.click(t.panel.discard)
    yield 100
    t.panel.close()
    yield 300
    t.like(look(), was, "the canvas while the panel was closed", most=0)
    t.panel.show()
    yield 300
    t.type("copy the bee")
    t.panel.close()
    yield from t.becomes("showing")
    yield 300
    t.like(look(), was, "the canvas when a result comes while the panel is closed", most=0)
    t.panel.show()
    yield 300
    t.check(seen(t.was) > 0.002, "the result isn't there after opening the panel")
    only_canvas = app.action("view_show_canvas_only")
    only_canvas.trigger()
    yield 600
    with_it = look()
    t.panel.discard.click()
    yield 300
    t.check(seen(with_it) > 0.002, "the result can't be seen when Krita shows only the canvas")
    only_canvas.trigger()
    yield 600


@case
def another_drawing(t):
    yield from t.ready()
    mine, tab = t.doc, tabs().activeSubWindow()
    t.type("copy the bee")
    other, _ = open_drawing(OUT / "drawing.ora")
    yield 300
    t.check(t.request.doc == other and t.reads() == [], f"the other drawing shows {t.reads()}")
    t.type("copy the bee")
    t.check("busy with drawing.ora" in t.panel.hint.text(), f"it says {t.panel.hint.text()!r}")
    t.check(t.panel.field.toPlainText() == "copy the bee", "what you typed is gone")
    t.panel.field.clear()
    empty = look()
    first = t.nyalette.of(mine)
    yield until(lambda: first.state == "showing", 20)
    yield 300
    t.like(look(), empty, "the other drawing", most=0)
    t.check(t.request.state == "idle", "the other drawing has the buttons")
    there = tabs().activeSubWindow()
    tabs().setActiveSubWindow(tab)
    yield 300
    t.check(t.request is first and t.panel.choice.isVisible(), "the buttons aren't back")
    t.check(seen(t.was) > 0.002, "the preview isn't back")
    tabs().setActiveSubWindow(there)
    yield 300
    yield from t.ask("copy the bee")
    yield from close(mine)
    yield until(lambda: first not in t.nyalette.requests, 3)
    t.check(first.state == "idle" and not first.copies, "the request of the closed drawing goes on")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    t.check([n.name() for n in kids(other.rootNode())][-1] == "Copy of bee", "Keep in the other drawing")
    t.doc = other


@case
def films_of_two_drawings(t):
    """only the drawing that the painting is in offers its film, as long as the painting is there"""
    yield from t.ready()
    a, tab, film = t.request, tabs().activeSubWindow(), t.panel.film
    t.type("paint a house")
    yield from t.becomes("showing", 60)
    yield from t.ask("what is it?")  # it goes on with the same painting
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 300
    t.check(film.isVisible(), "a question took the film away")
    for key, there in ("edit_undo", False), ("edit_redo", True):
        press(key)
        yield t.idle()
        yield 500
        t.check(film.isVisible() == there, f"after {key} the film is offered: {not there}")

    other, _ = open_drawing(OUT / "drawing.ora")
    yield 300
    b, its_tab = t.request, tabs().activeSubWindow()
    t.check(b is not a and not film.isVisible(), "the other drawing offers it")
    yield from t.ask("copy the bee")
    yield from t.ask("one more")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield 300
    t.check(not film.isVisible() and not b.filmed, "a correction in the other drawing went on with the film")

    tabs().setActiveSubWindow(tab)
    yield 300
    t.check(film.isVisible(), "the film is gone, although only something else was changed")
    t.click(film)
    yield 300
    where = t.panel.where
    where.move(0, 0)  # away from the panel
    tabs().setActiveSubWindow(its_tab)
    yield 300
    t.type("paint a house")
    yield from t.becomes("showing", 60)
    where.accept()
    yield until(lambda: not t.nyalette.saving, 40)
    t.check(not list(OUT.glob("House*.webp")), "it saved the film of the other drawing")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield t.idle()
    yield 300
    t.check(film.isVisible(), "the second painting has no film")
    tabs().setActiveSubWindow(tab)
    yield 300
    t.check("no film of this painting" in t.panel.news.text(), f"it says {t.panel.news.text()!r}")
    t.check(not film.isVisible(), "it offers a film that isn't there any more")
    yield from close(other)
    yield until(lambda: b not in t.nyalette.requests, 3)
    t.check(not t.nyalette.film, "the worker keeps the film of a drawing that is closed")


@case
def closed_in_the_middle(t):
    yield from t.ready()
    t.type("think for long")
    yield 500
    first = t.request
    yield from close(t.doc)
    yield until(lambda: first.state == "idle", 3)
    t.check(first.state == "idle" and not t.nyalette.busy, "it goes on without the drawing")
    t.check(t.panel.request is None and not t.panel.field.isEnabled(), "you can ask without a drawing")
    t.doc, t.view = open_drawing(OUT / "drawing.ora")
    yield 300
    t.check(t.panel.isVisible(), "Krita didn't bring the panel back")
    yield from t.ask("copy the bee")


@case
def closed_while_before_is_held(t):
    yield from t.ready()
    yield from t.ask("copy the bee")
    QTest.mousePress(t.panel.was, LEFT)
    yield from close(t.doc)
    yield 400
    t.check(t.panel.request is None, "the panel still speaks about it")
    t.panel.was.released.emit()  # Qt lets go of a button that disappears
    t.doc, t.view = open_drawing(OUT / "drawing.ora")
    yield 300


@case
def the_disk_is_full(t):
    """what it is busy with is written down for the next start. That is no reason to stop in the middle"""
    yield from t.ready()
    real, tried = os.pwrite, []

    def full(*_):
        tried.append(1)
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    os.pwrite = full
    try:
        yield from t.ask("copy the bee")
        t.click(t.panel.keep)
        yield from t.becomes("idle")
    finally:
        os.pwrite = real
    t.check(tried, "nothing was written, that proves nothing")
    t.check(t.reads()[-1] == r.KEPT and "Copy of bee" in t.layers(), f"{t.reads()} {t.layers()}")


@case
def words_only_and_mistakes(t):
    yield from t.ready()
    yield from t.ask("what is it?", then="idle")
    t.check(t.reads()[-1] == "It is a flower with a bee.", f"{t.reads()}")
    yield from t.ask("copy the moon", then="idle")
    t.check("tried it twice" in t.reads()[-1], f"{t.reads()}")
    t.check("Done." not in t.reads(), f"it says that it has done what it hasn't: {t.reads()}")
    yield from t.ask("only the bee", then="idle")
    t.check("changed more than what you asked for" in t.reads()[-1], f"{t.reads()}")
    yield from t.ask("go wrong", then="idle")
    t.check("went wrong" in t.reads()[-1], f"{t.reads()}")
    yield from t.ask("die", then="idle")
    t.check("stopped by itself" in t.reads()[-1], f"{t.reads()}")
    t.panel.grab().save(str(OUT / "panel-mistakes.png"))
    yield from t.ask("copy the bee")
    t.check(t.reads()[-1] == "I copied the bee.", f"{t.reads()}")
    t.same(t.before, state(t.doc), "after all this")


@contextmanager
def installed(*names):
    """these assistants, as far as Nyalette can tell, and no choice yet"""
    folder = OUT / "assistants"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for name in names:
        (folder / name).touch(mode=0o755)
    was, os.environ["PATH"] = os.environ["PATH"], str(folder)
    store.SETTINGS.unlink(missing_ok=True)
    yield
    os.environ["PATH"] = was
    store.SETTINGS.unlink(missing_ok=True)


def who(t, menu="thinks"):
    """what the menu says: who can think, and who does. Or the same for the pictures"""
    t.panel.more.menu().aboutToShow.emit()
    actions = getattr(t.panel, menu)
    there = [name for name, x in actions.items() if x.isEnabled()]
    return there, [name for name, x in actions.items() if x.isChecked()]


@case
def another_one_thinks(t):
    yield from t.ready()
    words = "what only claude knows"
    with installed("codex", "claude"):
        yield from t.ask(words, then="idle")
        t.check(t.reads()[-1] == "Codex has no idea.", f"{t.reads()}")
        t.check(t.panel.instead.text() == "Ask Claude instead", t.panel.instead.text())
        t.panel.grab().save(str(OUT / "panel-instead.png"))
        t.click(t.panel.instead)
        yield from t.becomes("idle")
        t.check(t.reads()[-2:] == ["+ Thinking", "It is a bee."], f"{t.reads()}")
        t.check([x.you for x in t.request.turns] == [words, words], "it asks for something else")
        t.check(not t.panel.instead.isVisible(), "the button is still there")
        t.check(who(t) == (["codex", "claude"], ["claude"]), f"it doesn't stay with claude: {who(t)}")
        yield from t.ask(words, then="idle")
        t.check(t.reads()[-1] == "It is a bee.", f"{t.reads()}")
        t.panel.thinks["codex"].trigger()
        t.check(who(t)[1] == ["codex"] and store.settings()["thinks_with"] == "codex", f"{who(t)}")
        yield from t.ask(words, then="idle")
        t.check(t.panel.instead.isVisible(), "codex should have been asked")
        yield from t.ask("what is it?", then="idle")
        t.check(not t.panel.instead.isVisible(), "the button is about the last question only")


@case
def another_one_thinks_about_a_change(t):
    """what you were looking at stays there until the answer comes"""
    yield from t.ready()
    with installed("codex", "claude"):
        yield from t.ask("copy the bee")
        yield from t.ask("what only claude knows")
        t.check(t.reads()[-1] == "Codex has no idea." and t.panel.keep.isVisible(), f"{t.reads()}")
        t.click(t.panel.instead)
        yield from t.becomes("showing")
        t.check("It is a bee." in t.reads(), f"{t.reads()}")
        t.click(t.panel.keep)
        yield from t.becomes("idle")
        t.check("Copy of bee" in t.layers(), f"{t.layers()}")


@case
def only_one_is_installed(t):
    yield from t.ready()
    with installed("codex"):
        t.check(who(t) == (["codex"], ["codex"]), f"{who(t)}")
        yield from t.ask("what only claude knows", then="idle")
        t.check(not t.panel.instead.isVisible(), "there is nobody else to ask")
    with installed("claude"):
        t.check(who(t) == (["claude"], ["claude"]), f"{who(t)}")
        yield from t.ask("what only claude knows", then="idle")
        t.check(t.reads()[-1] == "It is a bee.", f"{t.reads()}")
    with installed():
        t.check(who(t) == ([], ["codex"]), f"{who(t)}")


@case
def a_choice_that_is_gone(t):
    """another company would get your drawing, so it isn't replaced without a word"""
    yield from t.ready()
    with installed("codex"):
        assistants.choose("claude")
        t.check(who(t) == (["codex"], ["claude"]), f"{who(t)}")
        store.SETTINGS.write_text('{"thinks_with": "somebody", "effort": "low", "mine": 1}')
        t.check(who(t)[1] == ["codex"], f"{who(t)}")
        assistants.choose("codex")
        kept = json.loads(store.SETTINGS.read_text())
        t.check(kept == {"thinks_with": "codex", "effort": "low", "mine": 1}, f"{kept}")
        store.SETTINGS.write_text("{broken")
        t.panel.thinks["codex"].trigger()
        t.check("can't change her settings" in t.panel.hint.text(), t.panel.hint.text())
        t.check(store.SETTINGS.read_text() == "{broken", "it has written over what you have there")


@case
def who_makes_the_pictures(t):
    """the first one that is there, but what you have chosen stays: another company would get your drawing"""
    yield from t.ready()
    with installed("codex"):
        t.check(who(t, "makes") == (["address"], ["address"]), f"no agy: {who(t, 'makes')}")
    with installed("codex", "agy"):
        t.check(who(t, "makes") == (["gemini", "address"], ["gemini"]), f"{who(t, 'makes')}")
        t.panel.more.menu().grab().save(str(OUT / "menu.png"))
        store.SETTINGS.write_text('{"pictures": "http://127.0.0.1:1/v1"}')
        t.check(who(t, "makes")[1] == ["address"], f"it has an address: {who(t, 'makes')}")
        t.panel.makes["gemini"].trigger()
        t.check(who(t, "makes")[1] == ["gemini"], f"{who(t, 'makes')}")
        t.check(store.settings()["pictures"] == "http://127.0.0.1:1/v1", "the address is gone")
        t.panel.makes["address"].trigger()
        t.check(who(t, "makes")[1] == ["address"], f"{who(t, 'makes')}")
        assistants.choose_pictures("gemini")
        t.check(who(t, "paints") == (["carefully", "quickly"], ["carefully"]), f"{who(t, 'paints')}")
        t.panel.paints["quickly"].trigger()
        t.check(who(t, "paints")[1] == [store.settings()["paints"]] == ["quickly"], f"{who(t, 'paints')}")
        t.check(who(t)[1] == ["codex"], f"it has changed who thinks: {who(t)}")
        shutil.rmtree(OUT / "assistants")
        t.check(who(t, "makes") == (["address"], ["gemini"]), f"it is gone: {who(t, 'makes')}")


@case
def another_frame(t):
    """each frame of an animation has pixels of its own. The edit belongs to the one you were in"""
    yield from t.ready("Bee")
    bee = t.doc.activeNode()

    def go(n):
        t.doc.setCurrentTime(n)
        yield t.idle()
        yield 600

    bee.enableAnimation()
    yield from go(5)
    press("add_duplicate_frame")
    yield t.idle()
    paint(t.view, bee, [(1150, 300), (1230, 380)], size=50, colour="#2040e0")
    yield from go(5)
    fifth, there = state(t.doc), look()
    yield from go(0)
    first, here = state(t.doc), look()
    t.check(seen(there, here) > 0.001, "both frames look the same, that proves nothing")

    (OUT / "steps.json").write_text(json.dumps([("remove", {"what": "the bee", "box": BEE})]))
    t.type("carry it out")
    yield until(lambda: t.request.copies, 5)
    yield from go(5)  # while it works
    yield 4000
    t.check(t.request.state == "working", f"it shows {t.reads()} in another frame")
    t.check(f". {r.FRAME.format(n=0)}" in t.reads(), f"it doesn't say what it waits for: {t.reads()}")
    t.like(look(), there, "another frame while it works", most=0)
    yield from go(0)
    yield from t.becomes("showing")
    without = look()
    t.check(seen(here, without) > 0.002, "the bee is still there")
    yield from go(5)
    t.like(look(), there, "another frame while it shows the result", most=0)
    yield 1500
    t.check(t.request.turn.note == r.FRAME.format(n=0), t.request.turn.note)
    yield from go(0)
    t.like(look(), without, "back in its frame", most=0)
    t.check(t.request.turn.note != r.FRAME.format(n=0), "it still waits")
    yield from go(5)
    t.click(t.panel.keep)
    yield 1500
    t.check(t.request.state == "keeping", f"it is {t.request.state}")
    t.same(fifth, state(t.doc), "another frame, although Keep has waited")
    yield from go(0)
    yield from t.becomes("idle")
    yield 300
    t.like(look(), without, "after Keep", most=2)
    yield from go(5)
    t.same(fifth, state(t.doc), "the other frame after Keep")
    yield from go(0)
    yield from t.undo(4)  # going to another frame is a step, too
    yield from go(0)
    t.same(first, state(t.doc), "its own frame after undo")


@case
def undo_button(t):
    yield from t.ready()
    t.check(not t.panel.back.isVisible(), "there is nothing to take back yet")
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield until(lambda: t.panel.back.isVisible(), 2)
    t.click(t.panel.back)
    yield until(lambda: t.reads()[-1] == r.TAKEN, 3)
    yield t.idle()
    t.same(t.before, state(t.doc), "after Take it back")
    t.check(not t.panel.back.isVisible(), "it can't be taken back twice")
    yield from t.ask("copy the bee")
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    paint(t.view, t.doc.nodeByName("Lines"), [(100, 100), (180, 140)])
    yield t.idle()
    yield 400
    t.check(not t.panel.back.isVisible(), "it would take back your stroke")
    t.check(t.reads()[-1] == r.KEPT, f"{t.reads()}")


@case
def strokes_around_keep(t):
    """you can draw at any moment. Nyalette always knows which step is the edit, and whether it is there"""
    yield from t.ready()
    yield from t.ask("copy the bee")
    real = r.idle

    def stroke(y):
        paint(t.view, t.doc.nodeByName("Lines"), [(100, y), (180, y + 40)])

    def landed(helper, doc):
        stroke(700)
        return real(helper, doc)

    r.idle = landed
    t.click(t.panel.keep)
    stroke(100)  # it gets there before the edit
    yield from t.becomes("idle")
    r.idle = real
    yield t.idle()
    yield 400
    t.check(not t.request.can_undo and not t.panel.back.isVisible(), "it would take back your stroke")
    for note, key, times in (
        (r.KEPT, "edit_undo", 1),
        (r.TAKEN, "edit_undo", 1),
        (r.KEPT, "edit_redo", 2),
        (r.TAKEN, "edit_undo", 2),
    ):
        t.nyalette.timer.stop()  # both at once, as in Krita's list of all steps
        for _ in range(times):
            yield t.idle()
            press(key)
        yield t.idle()
        t.nyalette.timer.start()
        yield 400
        t.check(t.reads()[-1] == note, f"after {times} times {key}: {t.reads()[-1]}")
    stroke(300)  # what was taken back can't come back now
    yield t.idle()
    yield 400
    t.check(t.reads()[-1] == r.TAKEN and not t.request.can_undo, f"after a new stroke: {t.reads()[-1]}")


@case
def typing(t):
    yield from t.ready()
    buttons = app.activeWindow().qwindow().findChildren(type(t.panel.go))

    def tool():
        return [b.objectName() for b in buttons if b.isChecked() and "Tool" in b.objectName()]

    was = tool()
    t.type("b e g", enter=False)
    t.check(tool() == was and t.panel.field.toPlainText() == "b e g", "the keys went to Krita")
    height = t.panel.field.height()
    QTest.keyClick(t.panel.field, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(t.panel.field, "second line")
    t.check(t.panel.field.toPlainText() == "b e g\nsecond line", t.panel.field.toPlainText())
    t.check(t.panel.field.height() > height, "the field didn't grow")
    QTest.keyClick(t.panel.field, Qt.Key.Key_Escape)
    t.check(t.keys() is canvas(), "Escape doesn't lead back to the drawing")
    t.panel.field.clear()
    t.type("think for long")
    t.type("copy the bee")
    t.check(t.panel.field.toPlainText() == "copy the bee", "words typed in the meantime are gone")
    t.click(t.panel.go)
    t.click(t.panel.go)
    yield from t.becomes("showing")


@case
def anything_at_any_moment(t):
    """somebody who never waits. Whatever comes of it, everything can be taken back and nothing is left"""
    seed = int(os.environ.get("SEED", "1"))
    dice, done = random.Random(seed), []
    words = [
        "copy the bee",
        "copy the bee",
        "one more",
        "two more",
        "copy both",
        "what is it?",
        "think for long",
    ]
    p = t.panel

    def ask():
        p.field.clear()
        t.type(dice.choice(words))

    def stroke():
        x, y = dice.randrange(1600), dice.randrange(1200)
        there = x + dice.randrange(-300, 300), y + dice.randrange(-300, 300)
        paint(t.view, t.doc.nodeByName(dice.choice(["Lines", "Bee"])), [(x, y), there], colour="#2060d0")

    def push(button):
        return lambda: button.isVisible() and button.isEnabled() and QTest.mouseClick(button, LEFT)

    def peek():
        if p.was.isVisible():
            (QTest.mouseRelease if p.was.isDown() else QTest.mousePress)(p.was, LEFT)

    things = [ask] * 5 + [stroke] * 3 + [push(p.go), push(p.discard), push(p.back), peek]
    things += [push(p.keep)] * 3 + [lambda: app.action("edit_undo").trigger()]
    yield from t.ready()
    for _ in range(45):
        thing = dice.choice(things)
        done.append(t.request.state)
        thing()
        yield dice.choice([0, 0, 5, 30, 100, 300, 900, 1500])
    QTest.mouseRelease(p.was, LEFT)
    t.notes["states"] = {s: done.count(s) for s in sorted(set(done))}
    push(p.go)()
    yield until(lambda: t.request.state in ("idle", "showing"), 10)
    push(p.discard)()
    t.check(t.request.state == "idle", f"it is {t.request.state} at the end")
    steps = 0
    while top_step(t.helper, t.doc) != t.top and steps < 100:
        yield t.idle()
        app.action("edit_undo").trigger()
        yield t.idle()
        steps += 1
    t.notes["steps"] = steps
    t.same(t.before, state(t.doc), "after taking everything back")
    yield 250
    t.like(t.was, look(), "the canvas after taking everything back", most=0)
    p.field.clear()
    yield from t.ask("copy the bee")
    t.check(t.reads()[-1] == "I copied the bee.", f"{t.reads()[-6:]}")


@case
def sixteen_bits(t):
    t.doc.setColorSpace("RGBA", "U16", t.doc.colorProfile())
    yield from t.ready()
    t.type("copy the bee")
    t.check("RGBA in 16 bits" in t.panel.hint.text(), f"it says {t.panel.hint.text()!r}")
    t.check(t.request.state == "idle" and t.panel.field.toPlainText() == "copy the bee", "it began anyway")
    t.panel.field.clear()


def run():
    return run_cases(Person)

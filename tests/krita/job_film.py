# SPDX-License-Identifier: GPL-3.0-or-later
"""Somebody with a mouse and a keyboard uses Nyalette while ffmpeg films the screen. See tests/film.py.

ACTS is a JSON list of what they do: ["ask", "the words"], ["before"], ["keep"], ["undo"], ["redo"] or
["wait", seconds]. If the answer is going to be only words, it is ["ask", "the words", "idle"]. The times of
all this go into log.jsonl, by the same clock as the film.
"""

import json
import math
import os
import random
import subprocess
import time
from pathlib import Path

from PyQt6.QtCore import QPoint, QRect, Qt

from inside import OUT, app, canvas, log, until
from person import INSTALLED, Person

W, H, RATE = map(int, os.environ["SCREEN"].split("x"))
SHARP = int(os.environ["QT_SCALE_FACTOR"])  # pixels of the film for one of Qt's
ACTS = json.loads(os.environ["ACTS"])


def mark(name):
    log("mark", name=name, at=time.time())


class Hand:
    """moves the pointer that X knows and presses its keys, so all of it can be seen"""

    def __init__(self, window):
        self.at, self.random = (W * 0.42, H * 0.6), random.Random(5)
        self.window = window

    def run(self, *words):
        p = subprocess.Popen(["xdotool", *map(str, words)])
        return until(lambda: p.poll() is not None, 60)

    def begin(self):
        yield self.run("windowfocus", int(self.window.winId()), "mousemove", *pixels(*self.at))

    def go(self, x, y):
        """slow at both ends, and not quite straight"""
        (a, b), far = self.at, max(1, math.dist(self.at, (x, y)))
        steps, words = max(10, round(10 + far / 18)), []
        for i in range(1, steps + 1):
            t = i / steps
            t = t * t * (3 - 2 * t)
            off = 0.05 * math.sin(math.pi * t)
            at = a + (x - a) * t - (y - b) * off, b + (y - b) * t + (x - a) * off
            words += ["mousemove", *pixels(*at), "sleep", 0.014]
        self.at = x, y
        yield self.run(*words)

    def to(self, widget, across=0.5):
        at = widget.mapToGlobal(QPoint(round(widget.width() * across), widget.height() // 2))
        yield from self.go(at.x(), at.y())
        yield 160

    def press(self, hold=0.07):
        yield self.run("mousedown", 1, "sleep", hold, "mouseup", 1)

    def write(self, words):
        keys = []
        for c in words:
            pause = self.random.uniform(0.035, 0.085) + 0.06 * (c == " ")
            keys += ["type", "--args", 1, "--delay", 0, c, "sleep", round(pause, 3)]
        yield self.run(*keys)


def pixels(*sizes):
    return [round(x * SHARP) for x in sizes]


def place(widget):
    at = widget.mapToGlobal(QPoint(0, 0))
    return pixels(at.x(), at.y(), widget.width(), widget.height())


def act(t, hand, what, *more):
    if what == "wait":
        yield round(1000 * more[0])
    elif what == "ask":
        yield from hand.to(t.panel.field, 0.3)
        yield from hand.press()
        yield 350
        mark("typing")
        yield from hand.write(more[0])
        yield 500
        mark("asked")
        yield hand.run("key", "Return")
        yield until(lambda: t.panel.talk.views and t.panel.talk.views[-1].lines, 10)
        mark("sign")
        seen, end = 0, time.monotonic() + 400
        while t.request.state == "working" and time.monotonic() < end:
            for step in t.request.turn.steps[seen:]:
                mark(step.text)
                seen += 1
            yield 20
        mark(t.request.state)
        t.check(t.request.state == (more[1] if more[1:] else "showing"), f"{t.request.state}: {t.reads()}")
    elif what == "before":
        yield from hand.to(t.panel.was)
        mark("before")
        yield from hand.press(1.3)
        mark("after")
    elif what == "keep":
        yield from hand.to(t.panel.keep)
        mark("keep")
        yield from hand.press()
        yield from t.becomes("idle", 60)
        yield t.idle()
        mark("kept")
    else:
        mark(what)
        yield hand.run("key", {"undo": "ctrl+z", "redo": "ctrl+shift+z"}[what])
        yield 200
        yield t.idle()


def run():
    if port := os.environ.get("PICTURES"):
        subprocess.Popen([Path(__file__).parents[1] / "bin/with-pictures", port, "sleep", "1000"])
    t = Person("film", INSTALLED)
    # Not "Fit": if its progress bar then changes the size of the canvas, Krita waits for itself forever
    view, window = t.view.canvas(), app.activeWindow().qwindow()
    view.setZoomLevel(0.5)
    window.setGeometry(QRect(0, 0, W, H))
    if on := os.environ.get("ACTIVE"):
        t.doc.setActiveNode(t.layer(on))
    window.resizeDocks([t.panel], [int(os.environ.get("TALL", 400))], Qt.Orientation.Vertical)
    window.resizeDocks([t.panel], [int(os.environ.get("WIDE", 330))], Qt.Orientation.Horizontal)
    yield 400
    yield t.idle()
    app.action("zoom_to_fit").trigger()  # it puts it into the middle
    zoom = 0.98 * SHARP * min(canvas().width() / t.doc.width(), canvas().height() / t.doc.height())
    view.setZoomLevel(zoom)
    yield 400
    yield from t.ready()
    hand = Hand(window)
    yield from hand.begin()
    size = "x".join(map(str, pixels(W, H)))
    take = ["-f", "x11grab", "-framerate", str(RATE), "-video_size", size, "-i", os.environ["DISPLAY"]]
    keep = ["-copyts", "-c:v", "libx264rgb", "-preset", "ultrafast", "-crf", "0", str(OUT / "film.mkv")]
    film = subprocess.Popen(["ffmpeg", "-v", "error", "-y", *take, *keep], stdin=subprocess.PIPE)
    yield 700
    x, y, w, h = place(canvas())
    drawn = [round(zoom * t.doc.width()), round(zoom * t.doc.height())]
    drawing = [x + (w - drawn[0]) // 2, y + (h - drawn[1]) // 2, *drawn]
    log("places", canvas=[x, y, w, h], drawing=drawing, panel=place(t.panel))
    mark("start")
    for one in ACTS:
        yield from act(t, hand, *one)
    mark("end")
    yield 500
    film.communicate(b"q", timeout=60)
    t.doc.setBatchmode(True)
    log("film", problems=t.problems, reads=t.reads())

# SPDX-License-Identifier: GPL-3.0-or-later
"""Somebody has started try.py. Nyalette has to be there without a search, and what they keep can be saved."""

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from inside import OUT, app, desktop, log, until


def middle(widget):
    p = widget.mapTo(widget.window(), QPoint(widget.width() // 2, widget.height() // 2))
    return p.x(), p.y()


def ask(p, words):
    yield desktop(press=[middle(p.field.viewport())])
    yield until(lambda: QApplication.focusWidget() is p.field, 3)
    QTest.keyClicks(QApplication.focusWidget(), words)
    yield 300
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)


def run():
    yield until(lambda: app.activeDocument() is not None, 40)
    yield 2500
    p = next(d for d in app.dockers() if d.objectName() == "nyalette")
    size = [p.widget().width(), p.widget().height()]
    drawing = app.activeDocument().fileName()
    seen = not p.visibleRegion().isEmpty()
    log("start", seen=seen, size=size, helper=p.nyalette.helper.why, drawing=drawing)
    yield desktop(picture="1-start")
    yield from ask(p, "copy the bee")
    yield 700
    yield desktop(picture="2-thinking")
    yield until(lambda: p.request.state == "showing", 60)
    yield 500
    yield desktop(picture="3-showing")
    log("showing", state=p.request.state, words=p.request.turn.words, note=p.request.turn.note)
    yield desktop(press=[middle(p.keep)])
    yield until(lambda: p.request.state == "idle", 20)
    yield 800
    yield desktop(picture="4-kept")
    log("kept", note=p.request.turn.note, saved=app.activeDocument().saveAs(str(OUT / "kept.kra")))
    yield from ask(p, "paint a house on a hill")
    yield until(lambda: p.request.state == "showing", 60)
    yield 500
    yield desktop(picture="5-painted")
    log("painted", state=p.request.state, words=p.request.turn.words, note=p.request.turn.note)
    yield desktop(press=[middle(p.discard)])
    yield until(lambda: p.request.state == "idle", 20)
    yield 300
    app.action("file_quit").trigger()
    yield 20000
    log("it didn't quit")

# SPDX-License-Identifier: GPL-3.0-or-later
"""Somebody quits Krita in the middle of a request, with the menu, as people do."""

import os

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from inside import OUT, app, log, until
from nyalette import store
from person import Person


def dont_save():
    """Krita asks if the edit has already arrived in the drawing"""
    box = QApplication.activeModalWidget()
    if isinstance(box, QMessageBox):
        log("asked", text=box.text())
        box.button(QMessageBox.StandardButton.No).click()


def run():
    t = Person("quit")
    stage = os.environ["STAGE"]
    if stage == "saving":  # that takes seconds
        t.doc.scaleImage(6400, 4800, 300, 300, "Box")
        yield t.idle()
    yield from t.ready()
    if stage == "saving":
        t.type("think for long")
        yield until(store.saving, 5, every=1)
        yield 100
        t.check(store.saving(), "it was saved already, that proves nothing")
    elif stage == "thinking":
        t.type("think for long")
        yield 1200
    elif stage == "working":
        t.type("copy the bee")
        yield until(lambda: t.panel.talk.views[-1].lines[-1].step.text == "Copying the bee", 20, every=1)
    elif stage != "idle":
        yield from t.ask("copy the bee")
        if stage in ("keeping", "in the edit"):
            t.click(t.panel.keep)
        if stage == "in the edit":
            yield until(lambda: t.helper.running == ["ny_keep"], 5, every=0)
    log("before", state=t.request.state, running=t.helper.running, problems=t.problems)
    (OUT / "exit").write_text("0")
    answers = QTimer(t.panel)
    answers.timeout.connect(dont_save)
    answers.start(50)
    app.action("file_quit").trigger()
    yield 20000
    log("it didn't quit")

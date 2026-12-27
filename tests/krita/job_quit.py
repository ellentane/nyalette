# SPDX-License-Identifier: GPL-3.0-or-later
"""Somebody quits Krita in the middle of a request, with the menu, as people do."""

import os
import runpy
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from inside import OUT, app, log, until

person = runpy.run_path(str(Path(__file__).parent / "job_request.py"))["Person"]


def dont_save():
    """Krita asks if the edit has already arrived in the drawing"""
    box = QApplication.activeModalWidget()
    if isinstance(box, QMessageBox):
        log("asked", text=box.text())
        box.button(QMessageBox.StandardButton.No).click()


def run():
    t = person("quit")
    yield from t.ready()
    stage = os.environ["STAGE"]
    if stage == "thinking":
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
            yield until(lambda: t.helper.running == ["kr_keep"], 5, every=0)
    log("before", state=t.request.state, running=t.helper.running, problems=t.problems)
    (OUT / "exit").write_text("0")
    answers = QTimer(t.panel)
    answers.timeout.connect(dont_save)
    answers.start(50)
    app.action("file_quit").trigger()
    yield 20000
    log("it didn't quit")

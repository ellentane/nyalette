# SPDX-License-Identifier: GPL-3.0-or-later
"""Krita was updated, so the helper doesn't fit any more. Nyalette builds it again while you go on. What takes
the part of build.py here fails as long as there is a file with the name `fail`."""

import shutil
from pathlib import Path

import cases
from cases import case, run_cases
from inside import OUT, app, log, until
from nyalette import helper, panel, partner
from nyalette.helper import DATA, FOLDER, Helper
from nyalette.request import KEPT, Request
from person import Person

BEE = [0.672, 0.165, 0.79, 0.325]
COPY = "copy", {"what": "the bee", "box": BEE, "places": [{"by": [0.1, 0.5]}]}


def built(t):
    return until(lambda: not t.nyalette.building, 10)


@case
def it_says_what_is_the_matter(t):
    yield from t.ready()
    text = t.panel.talk.invitation.text()
    t.check(text.startswith(helper.UPDATED) and text.endswith(panel.ON_TOP), text)
    t.check(t.panel.again.isVisible() and not t.panel.on.isVisible(), "the wrong button is there")
    t.panel.grab().save(str(OUT / "panel-updated.png"))


@case
def it_says_where_to_look_if_that_fails(t):
    (DATA / "fail").touch()
    yield from t.ready()
    t.click(t.panel.again)
    t.check(t.panel.again.text() == panel.BUILDING and not t.panel.again.isEnabled(), t.panel.again.text())
    t.check(t.panel.news.text() == partner.PATIENCE, t.panel.news.text())
    yield 300
    t.panel.grab().save(str(OUT / "panel-building.png"))
    yield built(t)
    yield 300
    t.check(t.panel.news.text() == partner.FAILED, t.panel.news.text())
    said = Path(t.panel.news.text().split()[-1]).read_text()
    t.check(said == "building\nno network\n", said)
    t.check(t.panel.again.isEnabled() and not t.nyalette.helper.on, "it can't be tried again")
    t.panel.grab().save(str(OUT / "panel-failed.png"))
    (DATA / "fail").unlink()


@case
def it_says_so_if_it_can_not_even_start(t):
    yield from t.ready()
    python = DATA / "env"
    python.rename(DATA / "gone")
    t.click(t.panel.again)
    (DATA / "gone").rename(python)
    t.check(t.panel.news.text() == partner.FAILED and t.panel.again.isEnabled(), t.panel.news.text())
    t.check("No such file" in partner.BUILD_LOG.read_text(), partner.BUILD_LOG.read_text())


@case
def it_was_updated_while_it_is_open(t):
    """then what is built is for the next one"""
    yield from t.ready()
    real, helper.krita_library = helper.krita_library, lambda: Path("/usr/lib/libkritaui.so.21 (deleted)")
    t.click(t.panel.again)
    yield built(t)
    yield 300
    helper.krita_library = real
    t.check(not t.nyalette.helper.on and t.panel.news.text() == partner.RESTART, t.panel.news.text())
    (FOLDER / "nyalette-helper.json").write_text("{}")


@case
def it_is_damaged(t):
    """a power cut can do that. Its end isn't needed to load it, so Krita wouldn't notice"""
    folder = OUT / "damaged"
    folder.mkdir()
    shutil.copy(FOLDER / "right.json", folder / "nyalette-helper.json")
    whole = (FOLDER / "nyalette-helper.so").read_bytes()
    (folder / "nyalette-helper.so").write_bytes(whole[:-1000] + bytes(1000))
    damaged = Helper(folder, OUT / "state")
    t.check(not damaged.on and damaged.why == helper.UPDATED, f"it is used: {damaged.why}")
    yield 1


@case
def what_is_on_offer_stays(t):
    """in every window and drawing it is there as soon as nothing goes on without it"""
    second = app.openWindow()
    yield 1000
    other = next(d for d in second.dockers() if d.objectName() == "nyalette")
    other.show()
    app.activeWindow().qwindow().activateWindow()
    yield from t.ready()
    t.click(t.panel.again)
    yield 300
    lags = other.again.text() != panel.BUILDING or other.again.isEnabled()
    t.check(not lags, "the other window lags behind")
    yield from t.have(COPY, keep=False)
    yield until(lambda: t.nyalette.helper.on, 10)
    yield 600
    t.check(t.request.state == "showing", "the result is gone")
    for p in (t.panel, other):
        t.check(not p.again.isVisible() and not p.news.text(), "a panel still speaks about it")
    t.check(helper.UPDATED not in other.talk.invitation.text(), other.talk.invitation.text())
    t.click(t.panel.keep)
    yield from t.becomes("idle")
    yield 600
    t.check(type(t.request) is Request, f"it is still a {type(t.request)}")
    t.check(t.reads()[-1] == KEPT, f"what was said is gone: {t.reads()}")
    yield from t.have(COPY, keep=False)
    t.check(t.panel.was.isVisible(), "the result doesn't lie over the canvas")
    t.click(t.panel.discard)
    yield from t.becomes("idle")
    second.qwindow().close()
    yield 500


def run():
    # to look into Krita, the test uses the same library, only with the right number beside it
    own = OUT / "helper"
    own.mkdir()
    (own / "nyalette-helper.so").symlink_to(FOLDER / "nyalette-helper.so")
    shutil.copy(FOLDER / "right.json", own / "nyalette-helper.json")
    cases._own = Helper(own, OUT / "state")
    log("its own", on=cases._own.on, why=cases._own.why)
    yield from run_cases(Person)

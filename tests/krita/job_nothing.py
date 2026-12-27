# SPDX-License-Identifier: GPL-3.0-or-later
"""Only starts Krita, so that it unpacks its own brushes."""

from inside import app, log, until


def run():
    yield until(lambda: len(app.resources("preset")) > 50, 60)
    log("brushes", count=len(app.resources("preset")))
    yield 500

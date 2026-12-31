# SPDX-License-Identifier: GPL-3.0-or-later
"""Starts the job of a test as soon as Krita has a window."""

import os
import sys
from pathlib import Path

from krita import Extension, Krita

TESTS = Path(os.environ["NYALETTE_TESTS"])
sys.path[:0] = [str(TESTS), str(TESTS.parent / "worker")]


class Driver(Extension):
    started = False

    def setup(self):
        pass

    def createActions(self, window):
        if not Driver.started:
            Driver.started = True
            import inside

            inside.start(os.environ["NYALETTE_JOB"])


Krita.instance().addExtension(Driver(Krita.instance()))

# SPDX-License-Identifier: GPL-3.0-or-later
"""Starts the job of a test as soon as Krita has a window."""

import os
import sys

from krita import Extension, Krita

sys.path.insert(0, os.environ["KRITER_TESTS"])


class Driver(Extension):
    started = False

    def setup(self):
        pass

    def createActions(self, window):
        if not Driver.started:
            Driver.started = True
            import inside

            inside.start(os.environ["KRITER_JOB"])


Krita.instance().addExtension(Driver(Krita.instance()))

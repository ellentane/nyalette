# SPDX-License-Identifier: GPL-3.0-or-later
"""Is the panel there, and can it be seen?"""

from PyQt6.QtWidgets import QDockWidget

from inside import app, log


def run():
    yield 500
    window = app.activeWindow().qwindow()
    dock = window.findChild(QDockWidget, "nyalette")
    if dock:
        dock.show()
        dock.raise_()
        yield 300
    log(
        "panel",
        there=dock is not None,
        visible=bool(dock and dock.isVisible()),
        title=dock and dock.windowTitle(),
    )

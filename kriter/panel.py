# SPDX-License-Identifier: GPL-3.0-or-later
"""What you see of Kriter and what you press."""

from PyQt6.QtWidgets import QWidget

from krita import DockWidget


class Panel(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kriter")
        self.setWidget(QWidget(self))

    def canvasChanged(self, canvas):
        pass

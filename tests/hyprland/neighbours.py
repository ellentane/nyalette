# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows that do nothing, so that Krita has to share the screen. usage: neighbours.py COUNT FILE
FILE appears as soon as they are all there."""

import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QLabel

app, windows = QApplication([]), []


def more():
    if len(windows) == int(sys.argv[1]):
        Path(sys.argv[2]).touch()
        return
    w = QLabel(f"window {len(windows) + 1}")
    w.setWindowTitle(w.text())
    w.setStyleSheet("background: #334455; color: white; font-size: 40px")
    w.show()
    windows.append(w)
    QTimer.singleShot(450, more)


QTimer.singleShot(0, more)
app.exec()

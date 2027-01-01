# SPDX-License-Identifier: GPL-3.0-or-later
"""Nyalette herself. She looks over the edge of the field where you type and is sure that nobody can see
her. She says nothing, so her ears and eyes tell how things are."""

import time
from pathlib import Path

from PyQt6.QtCore import QPoint, QRectF, QVariantAnimation
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QStyle, QWidget

from .request import DISCARDED, FAILED, KEPT_IT, UNDONE

FACES = Path(__file__).with_name("faces")
WIDE, HIGH = 88, 62
FINGERS = 6  # so many pixels of them lie on the edge
CALM, CURIOUS, PAINTING, PLEASED = "calm", "curious", "painting", "pleased"
OFFENDED, CAUGHT, AWAY = "offended", "caught", "away"
SAYS = {
    CALM: "Nyalette. She is sure that you can't see her.",
    CURIOUS: "Nyalette. She isn't curious at all.",
    PAINTING: "Nyalette is at work. Please don't talk to her tail.",
    PLEASED: "Nyalette. As expected.",
    OFFENDED: "Nyalette. She isn't offended.",
    CAUGHT: "Nyalette. That was like this before.",
    AWAY: "Nyalette isn't looking. This drawing is private.",
}
ENDS = {KEPT_IT: PLEASED, DISCARDED: OFFENDED, UNDONE: OFFENDED, FAILED: CAUGHT}
LASTS = 8  # seconds, then she has forgotten about it. Not if something went wrong
POKED = 3  # seconds that she takes it amiss
DUCKS = 130  # thousandths of a second to go down, and again to come up with other ears


def mood(request, typed=False, off=False):
    """typed: something stands in the field. off: the helper stays off after a crash"""
    if not request:
        return CAUGHT if off else CALM
    if request.private:
        return AWAY
    if request.state in ("working", "keeping"):
        return PAINTING
    if typed:
        return CURIOUS
    now = ENDS.get(request.came, CALM)
    if request.state == "showing":  # an edit, perhaps after a change of it that didn't work
        return CAUGHT if now == CAUGHT else CALM
    if now != CAUGHT and time.monotonic() - request.came_at >= LASTS:
        now = CALM
    return CAUGHT if off and now == CALM else now


class Place(QWidget):
    """the room that she needs above the edge. She is a bit larger, because her fingers lie on it"""

    def __init__(self, body):
        super().__init__(body)
        self.her = Her(body)
        self.setFixedSize(WIDE, HIGH - FINGERS)

    def moveEvent(self, e):
        self.follow()

    def showEvent(self, e):
        self.her.show()
        self.follow()

    def hideEvent(self, e):
        self.her.hide()

    def follow(self):
        self.her.move(self.mapTo(self.her.parentWidget(), QPoint(0, 0)))
        self.her.raise_()


class Her(QWidget):
    def __init__(self, body):
        super().__init__(body)
        self.mood, self.faces, self.poked = CALM, {}, -POKED
        self.way = QVariantAnimation(self)  # 0: she is down, 1: she looks over the edge
        self.way.setDuration(DUCKS)
        self.way.setStartValue(1.0)
        self.way.setEndValue(0.0)
        self.way.valueChanged.connect(lambda _: self.update())
        self.way.finished.connect(self._come_up)
        self.shown = CALM
        self.setFixedSize(WIDE, HIGH)
        self.setToolTip(SAYS[CALM])
        self.setAccessibleName(SAYS[CALM])

    def face(self, mood):
        if mood not in self.faces:
            self.faces[mood] = QPixmap(str(FACES / f"{PLEASED if mood == AWAY else mood}.png"))
        return self.faces[mood]

    def mousePressEvent(self, e):
        if self.mood != AWAY:
            self.poked = time.monotonic()
            self.feels(OFFENDED)

    def feels(self, mood):
        if mood != AWAY and time.monotonic() - self.poked < POKED:
            mood = OFFENDED
        if mood == self.mood:
            return
        self.mood = mood
        self.setToolTip(SAYS[mood])
        self.setAccessibleName(SAYS[mood])
        still = not self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration)
        if still or not self.isVisible():  # somebody has switched animations off
            self.shown = mood
            self.update()
        elif self.way.state() != QVariantAnimation.State.Running:
            self.way.setDirection(QVariantAnimation.Direction.Forward)
            self.way.start()

    def _come_up(self):
        if self.way.direction() == QVariantAnimation.Direction.Forward:
            self.shown = self.mood
            self.way.setDirection(QVariantAnimation.Direction.Backward)
            self.way.start()
        elif self.shown != self.mood:  # it has changed again in the meantime
            self.way.setDirection(QVariantAnimation.Direction.Forward)
            self.way.start()

    def paintEvent(self, e):
        face, up = self.face(self.shown), self.way.currentValue()
        if face.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setClipRect(0, 0, WIDE, HIGH if up == 1 else HIGH - FINGERS)  # on her way she is behind the edge
        high = WIDE * face.height() / face.width()
        p.drawPixmap(QRectF(0, HIGH - high * up, WIDE, high), face, QRectF(face.rect()))

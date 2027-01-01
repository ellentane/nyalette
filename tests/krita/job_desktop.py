# SPDX-License-Identifier: GPL-3.0-or-later
"""Somebody with a real mouse on a desktop like Hyprland. What counts here is only what the screen shows."""

import numpy as np
from PyQt6.QtCore import QAbstractAnimation, QPoint, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from inside import OUT, canvas, desktop, log, look, numbers, state, until
from nyalette.copies import top_step
from person import Person


def place(widget, x=0.5, y=0.5):
    """a point of a widget, as a part of its size, in Krita's window"""
    p = widget.mapTo(widget.window(), QPoint(int(widget.width() * x), int(widget.height() * y)))
    return p.x(), p.y()


def part(picture, widget):
    x, y = place(widget, 0, 0)
    return picture[y : y + widget.height(), x : x + widget.width()]


def far(a, b):
    """how much of two pictures differs so that a person would see it"""
    return float((np.abs(a - b).max(-1) > 40).mean())


def run():
    t = Person("desktop")
    p = t.panel
    yield 1500
    yield from t.make_room()
    yield from t.ready()
    log("window", canvas=canvas().testAttribute(Qt.WidgetAttribute.WA_NativeWindow))

    def still():
        """Nyalette has changed her face, and nothing of her moves"""
        return p.her.shown == p.her.mood and p.her.way.state() != QAbstractAnimation.State.Running

    def picture(name):
        yield 250
        yield until(still, 2)
        yield desktop(picture=name)
        screen = numbers(QImage(str(OUT / f"{name}.png")))
        body = p.widget()
        old = far(part(screen, body), numbers(body.grab().toImage()))
        t.check(old < 0.001, f"{name}: {old:.2%} of the panel wasn't drawn again")
        return part(screen, canvas())

    before = yield from picture("1-before")
    t.check(far(before, look()) < 0.001, "the screen shows something else than the canvas")

    yield desktop(press=[place(p.field.viewport())])
    yield until(lambda: QApplication.focusWidget() is p.field, 2)
    t.check(QApplication.focusWidget() is p.field, "after a click into the field the keys go elsewhere")
    QTest.keyClicks(QApplication.focusWidget(), "copy the bee")
    yield from picture("2-typed")
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    t.check(QApplication.focusWidget() is canvas(), "after Enter the keys don't go to the drawing")
    yield until(lambda: t.request.state == "showing", 20)
    shown = yield from picture("3-showing")
    new = far(shown, before)
    t.check(new > 0.002, "the result can't be seen on the screen")

    yield desktop(press=[place(p.was)], hold=True)
    held = yield from picture("4-before-is-held")
    t.check(far(held, before) < 0.001, "holding Before doesn't show the drawing as it was")
    yield desktop(press=[])
    t.check(far((yield from picture("5-let-go")), shown) < 0.001, "it isn't back after letting go of Before")

    t.doc.setActiveNode(t.doc.nodeByName("Lines"))
    yield 300
    top = top_step(t.helper, t.doc)
    yield desktop(press=[place(canvas(), *at) for at in ((0.3, 0.92), (0.5, 0.95), (0.7, 0.9), (0.9, 0.93))])
    yield until(lambda: top_step(t.helper, t.doc) != top, 3)
    t.check(top_step(t.helper, t.doc) != top, "a stroke with the mouse didn't arrive in the drawing")
    yield until(lambda: t.request.preview.old, 1)
    yield until(lambda: not t.request.preview.old, 5)
    painted = yield from picture("6-painted")
    t.check(far(painted, shown) > 0.002, "the stroke can't be seen")
    drawn = state(t.doc)

    yield desktop(press=[place(p.keep)])
    yield from t.becomes("idle")
    yield t.idle()
    t.check(far((yield from picture("7-kept")), painted) < 0.001, "after Keep it looks different")
    t.check(t.layers()[-1] == "Copy of bee", f"{t.layers()}")
    t.check(p.back.isVisible(), "there is nothing to take it back with")
    yield desktop(press=[place(p.back)])
    yield until(lambda: t.layers()[-1] != "Copy of bee", 3)
    yield t.idle()
    t.same(drawn, state(t.doc), "after Take it back")
    taken = yield from picture("8-taken-back")
    t.check(abs(far(taken, before) - (far(painted, before) - new)) < 0.002, "the bee is still on the screen")
    log("desktop", problems=t.problems)

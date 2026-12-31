# SPDX-License-Identifier: GPL-3.0-or-later
"""What the jobs use inside the throwaway Krita.

A job has a function run() that yields: milliseconds to wait, or until(...) for a condition. In between,
Krita's own event loop goes on, as it would for a person.
"""

import hashlib
import itertools
import json
import os
import runpy
import sys
import time
import traceback
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QObject, QPointF, QTimer
from PyQt6.QtGui import QColor, QImage, QPainterPath
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QMdiArea, QMenu, QMessageBox, QWidget

from krita import Krita, ManagedColor

OUT = Path(os.environ["NYALETTE_OUT"])
app = Krita.instance()


def log(what=None, **row):
    with open(OUT / "log.jsonl", "a") as f:
        f.write(json.dumps({"what": what, **row}, default=str) + "\n")


class until:
    """waits for a condition; the job gets back whether it came true in time"""

    def __init__(self, test, seconds=20, every=10):
        self.test, self.end, self.every = test, time.monotonic() + seconds, every

    def done(self):
        return True if self.test() else False if time.monotonic() > self.end else None


class Runner(QObject):
    def __init__(self, steps):
        super().__init__()
        self.steps, self.waiting = steps, None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.step)
        self.beat = QTimer(self)
        self.beat.timeout.connect(lambda: (OUT / "heartbeat").touch())
        self.beat.start(200)
        self.timer.start(1000)

    def step(self):
        answer = None
        try:
            if self.waiting:
                answer = self.waiting.done()
                if answer is None:
                    self.timer.start(self.waiting.every)
                    return
                self.waiting = None
            r = self.steps.send(answer)
        except StopIteration:
            end(0)
        except BaseException:
            log(error=traceback.format_exc()[-3000:])
            end(1)
        if hasattr(r, "done"):  # until(...), or something that Nyalette itself waits for
            self.waiting, r = r, r.every
        self.timer.start(int(r or 0))


def end(code):
    """leaves at once, without Krita's questions about unsaved drawings"""
    (OUT / "exit").write_text(str(code))
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


unexpected = []  # errors in a slot, since somebody last looked


def in_a_slot(*error):
    """Krita would show a window for it, and wait for somebody to press OK"""
    unexpected.append("".join(traceback.format_exception(*error))[-3000:])
    log(error=unexpected[-1])


def start(job):
    global runner
    sys.excepthook = in_a_slot
    try:
        runner = Runner(runpy.run_path(job)["run"]())
    except BaseException:
        log(error=traceback.format_exc()[-3000:])
        end(1)


class Dialogs(QObject):
    """notes every dialog or menu that opens and closes it again, because nobody is there to press anything"""

    def __init__(self, hold=150):
        super().__init__()
        self.seen, self.hold, self.first = [], hold, None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.look)
        self.timer.start(30)

    def look(self):
        w = QApplication.activeModalWidget() or QApplication.activePopupWidget()
        if w is None:
            self.first = None
        elif self.first is None or self.first[0] is not w:
            self.first = (w, time.monotonic())
        elif (time.monotonic() - self.first[1]) * 1000 > self.hold:
            text = [x.text()[:120] for x in w.findChildren(QLabel) if x.text().strip()][:6]
            if isinstance(w, QMessageBox):
                text = [w.text()[:300]]
            self.seen.append({"class": w.metaObject().className(), "title": w.windowTitle(), "text": text})
            self.first = None
            if isinstance(w, QDialog) and not isinstance(w, QMenu):
                w.reject()
            else:
                w.close()


class Pauses(QObject):
    """the longest gaps between the ticks of a 5 ms timer: while a gap lasts, Krita stands still"""

    def __init__(self):
        super().__init__()
        self.timer = QTimer(self)
        self.timer.setTimerType(self.timer.timerType().PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.reset()
        self.timer.start(5)

    def reset(self):
        self.last, self.gaps = time.perf_counter(), []

    def tick(self):
        now = time.perf_counter()
        self.gaps.append((now - self.last) * 1000)
        self.last = now

    def longest(self):
        self.tick()
        return round(max(self.gaps), 1)


def kids(node):
    """childNodes() without its leak: nobody owns the nodes in the list that Krita returns, so every layer
    ever looked at would stay in memory with all its pixels"""
    r = node.childNodes()
    for n in r:
        sip.transferback(n)
    return r


def nodes(root):
    for n in kids(root):
        if n.name() == "decorations-wrapper-layer":
            continue  # Krita's own: it is there as long as there are guides
        yield n
        yield from nodes(n)


def uid(node):
    return node.uniqueId().toString()


def sha(data):
    return hashlib.sha1(bytes(data)).hexdigest()[:16]


def guides(doc):
    """where the vanishing points of a drawing are, in pixels"""
    import ctypes

    from nyalette.partner import nyalette

    if not nyalette().helper.on:
        return []
    n = nyalette().helper.call("ny_guided", doc, None, 0)
    points = (ctypes.c_double * (2 * n))()
    nyalette().helper.call("ny_guided", doc, points, n)
    return [[round(points[2 * i], 3), round(points[2 * i + 1], 3)] for i in range(n)]


def state(doc):
    """everything about a drawing that one undo has to bring back"""
    doc.waitForDone()
    rows = []
    for n in nodes(doc.rootNode()):
        x, y, w, h = n.bounds().getRect()
        if n.type() == "vectorlayer":
            pixels = sha("".join(s.toSvg() for s in n.shapes()).encode())
        else:
            pixels = sha(n.pixelData(x, y, w, h)) if w > 0 and h > 0 else "empty"
        parent = n.parentNode()
        rows.append(
            {
                "id": uid(n),
                "name": n.name(),
                "type": n.type(),
                "visible": n.visible(),
                "locked": n.locked(),
                "opacity": n.opacity(),
                "blend": n.blendingMode(),
                "bounds": [x, y, w, h],
                "alpha_locked": n.alphaLocked(),
                "inherit_alpha": n.inheritAlpha(),
                "parent": uid(parent) if parent else None,
                "pixels": pixels,
            }
        )
    s = doc.selection()
    active = doc.activeNode()
    return {
        "size": [doc.width(), doc.height()],
        "colour": [doc.colorModel(), doc.colorDepth(), doc.colorProfile()],
        "picture": sha(doc.pixelData(0, 0, doc.width(), doc.height())),
        "layers": rows,
        "active": uid(active) if active else None,
        "selection": [s.x(), s.y(), s.width(), s.height()] if s else None,
        "guides": guides(doc),
    }


def differences(a, b, path=""):
    """the places where two states differ"""
    if isinstance(a, dict) and isinstance(b, dict):
        at = [(k, f"{path}.{k}" if path else k) for k in sorted(a.keys() | b.keys())]
        return [d for k, p in at for d in differences(a.get(k), b.get(k), p)]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and a and isinstance(a[0], dict):
        return [
            d for i, (x, y) in enumerate(zip(a, b, strict=True)) for d in differences(x, y, f"{path}[{i}]")
        ]
    return [] if a == b else [path]


def open_drawing(path):
    d = app.openDocument(str(path))
    d.setBatchmode(True)
    window = app.activeWindow()
    view = window.addView(d)
    window.showView(view)
    return d, view


def outdated(widget):
    """how many pixels of a widget look different on the screen from what it would draw now"""
    at = widget.mapToGlobal(widget.rect().topLeft())
    screen = widget.screen().grabWindow(0, at.x(), at.y(), widget.width(), widget.height())
    if screen.isNull():  # on Wayland no program may look at the screen; job_desktop.py does it from outside
        return 0
    far = abs(numbers(screen.toImage()) - numbers(widget.grab().toImage())).max(-1) > 60
    return int(far.sum())


ORDERS = itertools.count()


def desktop(**order):
    """asks the desktop outside for something, see desktop.py: picture="name" of Krita's window, or
    press=[(x, y), ...] with the mouse in that window, and hold=True not to let go"""
    part, f = OUT / "order", OUT / f"desktop-{next(ORDERS)}"
    part.write_text(json.dumps(order))
    part.rename(f)
    return until(lambda: not f.exists(), 10)


def tabs():
    return app.activeWindow().qwindow().findChild(QMdiArea)


def close(doc):
    """closes a drawing without questions. The pause is for a mistake in Krita, see krita/job_close.py"""
    yield 200
    doc.setModified(False)
    doc.close()


def press(name):
    """as if you had pressed its key. While anything goes on in a drawing, Krita drops an undo without a word.
    Even when all is quiet it draws the small pictures of the layers now and then, for some milliseconds"""
    action = app.action(name)
    if name in ("edit_undo", "edit_redo"):
        settle(app.activeDocument())
    if not action.isEnabled():
        log("pressed in vain", action=name, text=action.text())
    action.trigger()


def settle(doc, seconds=1):
    """waits until nothing goes on in a drawing, and lets nothing new begin meanwhile"""
    from nyalette.partner import nyalette

    helper, end = nyalette().helper, time.monotonic() + seconds
    if not helper.on:
        doc.waitForDone()
    while helper.on and helper.call("ny_idle", doc) == 0 and time.monotonic() < end:
        time.sleep(0.002)


def canvas():
    """the part of the window in which the drawing is"""
    names = "KisOpenGLCanvas2", "KisQPainterCanvas"
    inside = tabs().activeSubWindow().findChildren(QWidget)
    return next(w for w in inside if w.metaObject().className() in names)


def numbers(im):
    """a picture as height x width x 3"""
    import numpy

    im = im.convertToFormat(im.Format.Format_RGB888)
    bits = im.constBits()
    bits.setsize(im.sizeInBytes())
    rows = numpy.frombuffer(bytes(bits), numpy.uint8).reshape(im.height(), im.bytesPerLine())
    return rows[:, : im.width() * 3].reshape(im.height(), im.width(), 3).astype(int)


def save(name, pixels):
    """numbers as a picture in the job's folder"""
    data = pixels.clip(0, 255).astype("uint8")
    h, w, _ = data.shape
    QImage(data.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888).save(str(OUT / name))


def look():
    """what is on the canvas right now"""
    from PyQt6.QtOpenGLWidgets import QOpenGLWidget

    c = canvas()
    return numbers(c.grabFramebuffer() if isinstance(c, QOpenGLWidget) else c.grab().toImage())


def box(node, colour, x, y, w, h):
    """a rectangle of one colour, #rrggbb or #aarrggbb, without an undo step"""
    c = QColor(colour)
    node.setPixelData(bytes([c.blue(), c.green(), c.red(), c.alpha()]) * (w * h), x, y, w, h)


def paint(view, node, points, size=24, colour="#d03030", brush="b) Basic-5 Size"):
    """one stroke of yours, with your brush and one undo step"""
    view.setCurrentBrushPreset(app.resources("preset")[brush])
    view.setBrushSize(size)
    view.setForeGroundColor(ManagedColor.fromQColor(QColor(colour), view.canvas()))
    path = QPainterPath(QPointF(*points[0]))
    for p in points[1:]:
        path.lineTo(QPointF(*p))
    node.paintPath(path, "ForegroundColor", "None")

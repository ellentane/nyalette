# SPDX-License-Identifier: GPL-3.0-or-later
"""What you see and what you press: the Request of the drawing in front, in Krita's own colours."""

import re
import shutil
import time
from pathlib import Path

from PyQt6.QtCore import QPoint, QPointF, QRectF, QSize, QStandardPaths, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QActionGroup, QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from krita import DockWidget, Krita

from . import assistants, store
from .helper import CRASHED
from .her import Place, mood
from .partner import nyalette

PINK, INK = "#e270d6", "#2d1c37"
QUIET = QPalette.ColorRole.PlaceholderText
CANVASES = "KisOpenGLCanvas2", "KisQPainterCanvas"
TALL = 430  # pixels that a conversation needs
ROOM = 300  # in a lower panel Nyalette only shows herself while nothing has to be scrolled for it,
LONG = 80  # and never beside a message with more letters

START = (
    "Say what you would like to have changed in this drawing, or what Nyalette should paint, and go on "
    "drawing while she works. Nothing changes until you have seen it and pressed Keep."
)
ON_TOP = "You can ask for a copy of something in the drawing, or for colour over a part of it."
NO_DRAWING = "Open a drawing, then you can ask Nyalette for a change."
ASK, CHANGE = "Ask Nyalette for a change", "What should be different?"
HUSH = "This drawing is private"
AGAIN, BUILDING = "Build it again", "Building it…"
INSTEAD = "Ask {} instead"
FILM, SAVING = "Save the film", "Saving the film…"
ALL_OF_IT, OVER_HER = "All of the painting", "Over her shoulder"
MOVING, VIDEO = "Moving picture (*.webp)", "Video (*.mp4)"
FROM_NOW = "The same question. It also gets the next ones, until you change that in the menu"
PAINTS = {"carefully": "Like a person, about eight minutes", "quickly": "Quickly, about three minutes"}
SAFE = " The menu below has safety copies of your drawings."


class Words(QLabel):
    """text in the conversation that can be selected; what you said has a pink line beside it"""

    def __init__(self, yours=False, quiet=False):
        super().__init__()
        self.yours = yours
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setContentsMargins(11 if yours else 0, 0, 0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        if quiet:
            self.setForegroundRole(QUIET)

    def say(self, text):
        if text != self.text():  # a selection would be lost
            self.setText(text)
        self.setVisible(bool(text))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.yours:
            QPainter(self).fillRect(QRectF(0, 1, 3, self.height() - 2), QColor(PINK))


class StepLine(QWidget):
    """one thing that Nyalette does: dots while it is at it, then a tick, and on the right what came of it"""

    def __init__(self):
        super().__init__()
        self.step = None
        self.setFixedHeight(self.fontMetrics().height() + 4)

    def show_step(self, step):
        self.step = step
        self.setToolTip(step.text)
        self.update()

    def paintEvent(self, e):
        s, m = self.step, self.fontMetrics()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = self.height() / 2
        quiet, seconds = self.palette().color(QUIET), time.monotonic() - s.began
        if s.done:
            round_ = Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
            p.setPen(QPen(QColor(PINK), 1.7, Qt.PenStyle.SolidLine, *round_))
            points = (2, middle), (5.5, middle + 3.5), (12, middle - 4)
            p.drawPolyline(QPolygonF([QPointF(*q) for q in points]))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(3):
                p.setBrush(QColor(PINK) if int(seconds * 3) % 3 == i else quiet)
                p.drawEllipse(QPointF(3 + 4.5 * i, middle + 0.5), 1.4, 1.4)
        more = s.more or (f"{seconds:.0f} s" if not s.done and seconds >= 2 else "")
        area, end = QRectF(self.rect()).adjusted(20, 0, 0, 0), m.horizontalAdvance(more)
        p.setPen(quiet)
        p.drawText(area, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, more)
        p.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        text = m.elidedText(s.text, Qt.TextElideMode.ElideRight, int(area.width() - end - 8))
        p.drawText(area, Qt.AlignmentFlag.AlignVCenter, text)


class Picture(QWidget):
    """what the drawing would look like, as wide as the panel"""

    def __init__(self):
        super().__init__()
        self.image = None
        fit = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        fit.setHeightForWidth(True)
        self.setSizePolicy(fit)

    def show_image(self, image):
        if image is not self.image:
            self.image = image
            self.updateGeometry()
            self.update()
        self.setVisible(bool(image))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return round(w * self.image.height() / self.image.width()) if self.image else 0

    def sizeHint(self):
        return QSize(100, self.heightForWidth(100))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self.rect(), self.image)


class TurnView(QWidget):
    def __init__(self):
        super().__init__()
        self.you, self.words, self.note = Words(yours=True), Words(), Words(quiet=True)
        self.picture = Picture()
        self.lines = []
        self.steps = QVBoxLayout()
        self.steps.setSpacing(1)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(7)
        rows.addWidget(self.you)
        rows.addLayout(self.steps)
        rows.addWidget(self.words)
        rows.addWidget(self.picture)
        rows.addWidget(self.note)

    def show_turn(self, turn):
        self.you.say(turn.you)
        while len(self.lines) > len(turn.steps):
            self.lines.pop().deleteLater()
        while len(self.lines) < len(turn.steps):
            self.lines.append(StepLine())
            self.steps.addWidget(self.lines[-1])
        for line, step in zip(self.lines, turn.steps, strict=True):
            line.show_step(step)
        self.words.say(turn.words)
        self.picture.show_image(turn.picture)
        self.note.say(turn.note)


class Talk(QScrollArea):
    """the conversation, with the newest at the bottom"""

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.invitation, self.views = Words(quiet=True), []
        inside = QWidget()
        self.rows = QVBoxLayout(inside)
        self.rows.setContentsMargins(2, 2, 6, 6)
        self.rows.setSpacing(16)
        self.rows.addWidget(self.invitation)
        self.rows.addStretch(1)
        self.setWidget(inside)
        self.verticalScrollBar().rangeChanged.connect(self.follow)
        self.clock = QTimer(self)  # only while there are dots to move
        self.clock.timeout.connect(self.tick)

    def show_turns(self, turns, invitation=""):
        self.invitation.say("" if turns else invitation)
        while len(self.views) > len(turns):
            self.views.pop().deleteLater()
        for i, turn in enumerate(turns):
            if i == len(self.views):
                self.views.append(TurnView())
                self.rows.insertWidget(self.rows.count() - 1, self.views[i])
            self.views[i].show_turn(turn)
        if self.open_steps():
            self.clock.start(330)
        else:
            self.clock.stop()

    def needs(self):
        """how high it has to be, so that there is no scroll bar"""
        return max(self.rows.heightForWidth(self.width()), self.rows.minimumSize().height())

    def open_steps(self):
        return [x for v in self.views[-1:] for x in v.lines if not x.step.done]

    def tick(self):
        for x in self.open_steps():
            x.update()

    def follow(self):
        """the newest in view, but a long answer from its beginning"""
        bar = self.verticalScrollBar()
        top = bar.maximum()
        if self.views and self.views[-1].words.isVisible():
            top = min(top, self.views[-1].y() + self.views[-1].words.y() - 4)
        bar.setValue(top)


class Field(QPlainTextEdit):
    """what you type. Enter sends it, Shift and Enter begin a new line, Escape goes back to the drawing"""

    sent, left = pyqtSignal(), pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.textChanged.connect(self.fit)
        self.fit()

    def fit(self):
        lines = max(1, min(6, round(self.document().size().height())))
        self.setFixedHeight(self.fontMetrics().lineSpacing() * lines + 10)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def keyPressEvent(self, e):
        enter = e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if enter and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.sent.emit()
        elif e.key() == Qt.Key.Key_Escape:
            self.left.emit()
        else:
            super().keyPressEvent(e)


def drawn(paint):
    """an icon in Nyalette's pink"""
    pixels = QPixmap(48, 48)
    pixels.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixels)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(PINK), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    paint(p)
    p.end()
    return QIcon(pixels)


def arrow(p):
    p.drawPolyline(QPolygonF([QPointF(12, 22), QPointF(24, 10), QPointF(36, 22)]))
    p.drawLine(QPointF(24, 11), QPointF(24, 38))


def square(p):
    p.fillRect(QRectF(14, 14, 20, 20), QColor(PINK))
    p.drawRect(QRectF(14, 14, 20, 20))


def dots(p):
    p.setBrush(QColor(PINK))
    for x in (12, 24, 36):
        p.drawEllipse(QPointF(x, 24), 1, 1)


def only_canvas():
    """does Krita hide all its panels for a while?"""
    action = Krita.instance().action
    return action("view_show_canvas_only").isChecked() or not action("view_toggledockers").isChecked()


class Panel(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nyalette")
        self.nyalette, self.request = nyalette(), None
        self.nyalette.panels.append(self)
        self.put_away = True  # until Krita shows it
        body = QWidget(self)
        rows = QVBoxLayout(body)
        rows.setContentsMargins(8, 8, 8, 8)
        rows.setSpacing(8)
        self.talk = Talk()
        rows.addWidget(self.talk, 1)

        self.choice = QWidget()
        row = QHBoxLayout(self.choice)
        row.setContentsMargins(0, 0, 0, 0)
        self.keep = self.button("Keep", "Put it into your drawing", lambda: self.request.keep())
        self.keep.setStyleSheet(
            f"QPushButton {{ background: {PINK}; color: {INK}; border: 0; border-radius: 4px; "
            "padding: 5px 16px; font-weight: 600 } QPushButton:hover { background: #ee92e4 } "
            "QPushButton:pressed { background: #c75cbc } QPushButton:disabled { background: #8a6a87 }"
        )
        self.discard = self.button("Discard", "Your drawing stays as it is", lambda: self.request.discard())
        self.was = self.button("Before", "Hold it down to see your drawing without the change")
        for held in (self.was.pressed, self.was.released):  # that can be when the drawing is gone
            held.connect(lambda: self.request and self.request.cover())
        for x in (self.keep, self.discard):
            row.addWidget(x)
        row.addStretch(1)
        row.addWidget(self.was)
        rows.addWidget(self.choice)

        self.after = QWidget()
        row = QHBoxLayout(self.after)
        row.setContentsMargins(0, 0, 0, 0)
        self.back = self.button("Take it back", "The same as Ctrl+Z", lambda: self.request.undo())
        self.film = self.button(FILM, "How it was painted, to show somebody", self.ask_which)
        for x in (self.back, self.film):
            row.addWidget(x)
        row.addStretch(1)
        rows.addWidget(self.after)
        self.on = self.button("Switch it on again", "", lambda: self.nyalette.switch_on())
        self.again = self.button(AGAIN, "", self.build)
        self.instead = self.button("", FROM_NOW, self.ask_instead)
        for x in (self.on, self.again, self.instead):
            rows.addWidget(x, 0, Qt.AlignmentFlag.AlignLeft)
        self.news, self.hint = Words(quiet=True), Words(quiet=True)
        self.said = said = QVBoxLayout()
        said.setSpacing(8)
        said.addStretch(1)
        for x in (self.news, self.hint):
            x.setContentsMargins(2, 0, 2, 0)  # below each other with the conversation
            said.addWidget(x)
        said.addSpacing(8)
        self.place = Place(body)
        self.her = self.place.her
        self.edge = QHBoxLayout()
        self.edge.setSpacing(6)
        self.edge.addLayout(said, 1)
        self.edge.addWidget(self.place, 0, Qt.AlignmentFlag.AlignBottom)
        # she looks over the edge of the field, so there is no room between them
        self.below = below = QVBoxLayout()
        below.setSpacing(0)
        below.addLayout(self.edge)
        rows.addLayout(below)

        self.frame = frame = QFrame()
        frame.setObjectName("field")
        frame.setStyleSheet(
            "#field { background: palette(base); border: 1px solid palette(mid); border-radius: 6px }"
        )
        row = QHBoxLayout(frame)
        row.setContentsMargins(5, 3, 3, 3)
        row.setSpacing(2)
        self.field = Field()
        self.field.setPlaceholderText(ASK)
        self.field.sent.connect(self.send)
        self.field.left.connect(self.to_drawing)
        self.field.textChanged.connect(self.typing)
        self.more = self.menu_button()
        row.addWidget(self.more, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.field, 1)
        self.go = QToolButton()
        self.go.setAutoRaise(True)
        self.go.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.go.clicked.connect(self.press_go)
        self.icons = {"Send (Enter)": drawn(arrow), "Stop": drawn(square)}
        row.addWidget(self.go, 0, Qt.AlignmentFlag.AlignBottom)
        below.addWidget(frame)
        self.setWidget(body)

        self.timer = QTimer(self)  # Krita doesn't say when the undo history changes
        self.timer.timeout.connect(self.look)
        self.timer.start(250)
        self.show_request()

    def button(self, text, tip, press=None):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # so that the keys go on working in the drawing
        if press:
            b.clicked.connect(press)
        return b

    def menu_button(self):
        b = QToolButton()
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setIcon(drawn(dots))
        b.setToolTip("Private drawings, safety copies, the log, who thinks, and how Nyalette paints")
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setStyleSheet("QToolButton::menu-indicator { image: none }")
        menu = QMenu(b)
        self.private = menu.addAction("Keep this drawing private")
        self.private.setCheckable(True)
        self.private.triggered.connect(lambda on: self.hint.say(self.request.keep_private(on)))
        self.saved = menu.addMenu("Open a safety copy")
        self.unlog = menu.addAction("Delete the log")
        self.unlog.triggered.connect(lambda: self.nyalette.log.delete())
        self.thinks = self.one_of(menu.addMenu("Think with"), assistants.NAMES, assistants.choose)
        pictures = menu.addMenu("Reference pictures from")
        self.makes = self.one_of(pictures, assistants.PICTURES, assistants.choose_pictures)
        self.paints = self.one_of(menu.addMenu("Paint"), PAINTS, lambda x: store.change("paints", x))
        self.follows = menu.addAction("Canvas follows Nyalette")
        self.follows.setCheckable(True)
        self.follows.triggered.connect(self.follow_her)
        self.shows_her = menu.addAction("Show Nyalette")
        self.shows_her.setCheckable(True)
        self.shows_her.triggered.connect(self.show_her)
        menu.aboutToShow.connect(self.fill_menu)
        b.setMenu(menu)
        return b

    def follow_her(self, on):
        self.hint.say(store.change("follows", "yes" if on else "no"))

    def one_of(self, menu, names, choose):
        """one of these is the one"""
        actions, group = {}, QActionGroup(menu)
        for name, title in names.items():
            actions[name] = group.addAction(menu.addAction(title))
            actions[name].setCheckable(True)
            actions[name].triggered.connect(lambda _, x=name: self.hint.say(choose(x)))
        return actions

    def fill_menu(self):
        self.private.setEnabled(bool(self.request))
        self.private.setChecked(bool(self.request) and self.request.private)
        self.saved.clear()
        for f in store.copies():
            self.saved.addAction(f.stem).triggered.connect(lambda _, f=f: store.open_copy(f))
        self.saved.setEnabled(not self.saved.isEmpty())
        self.unlog.setEnabled(not self.nyalette.log.empty)
        self.follows.setChecked(store.settings()["follows"] == "yes")
        self.shows_her.setChecked(self.nyalette.wants_her)
        for actions, there, who in (
            (self.thinks, assistants.installed(), assistants.chosen()),
            (self.makes, assistants.makers(), assistants.pictures_from()),
            (self.paints, PAINTS, store.settings()["paints"]),
        ):
            for name, action in actions.items():
                action.setEnabled(name in there)
                action.setChecked(name == who)

    # ---- Krita
    def canvasChanged(self, canvas):
        view = canvas.view() if canvas else None
        self.attend(view.document() if view else None)

    def attend(self, doc):
        """from now on it is about this drawing"""
        request = self.nyalette.of(doc) if doc else None
        if request is self.request:
            return
        if self.request:
            self.request.changed.disconnect(self.show_request)
        self.request = request
        if request:
            request.changed.connect(self.show_request)
            QTimer.singleShot(0, self.introduce)
        self.talk.show_turns([])
        self.hint.say("")
        self.show_request()

    def introduce(self):
        """the very first time the panel comes by itself. Later it is where you have left it"""
        if store.INTRODUCED.exists():
            return
        store.INTRODUCED.touch()
        self.show()
        self.raise_()
        self.parentWidget().resizeDocks([self], [TALL], Qt.Orientation.Vertical)

    def showEvent(self, e):
        super().showEvent(e)
        self.put_away = False
        self.show_request()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.put_away = self.isHidden() and not only_canvas()
        self.show_request()

    # ---- what there is to see
    def show_request(self):
        r = self.request
        state, private = r.state if r else "idle", bool(r) and r.private
        self.talk.show_turns(r.turns if r else [], self.invitation())
        self.choice.setVisible(state in ("showing", "keeping"))
        self.choice.setEnabled(state == "showing")
        self.was.setVisible(bool(r) and r.over_canvas)
        self.field.setEnabled(bool(r) and not private)
        self.field.setPlaceholderText(HUSH if private else CHANGE if state == "showing" else ASK)
        self.field.viewport().update()  # Qt forgets this when one question follows another
        go = "Stop" if state == "working" else "Send (Enter)"
        self.go.setIcon(self.icons[go])
        self.go.setToolTip(go)
        self.go.setEnabled(bool(r) and not private and state != "keeping")
        if r:
            r.cover()
        self.look()

    def invitation(self):
        """what stands there before you have asked for anything"""
        why = self.nyalette.helper.why
        r = self.request
        rest = NO_DRAWING if not r else r.about_private if r.private else ON_TOP if why else START
        safe = SAFE if why == CRASHED and store.copies() else ""
        return f"{why}{safe}\n\n{rest}" if why else rest

    def look(self):
        k, r = self.nyalette, self.request
        back, film = bool(r) and r.can_undo, bool(r and r.film)
        self.back.setVisible(back)
        self.film.setVisible(film)
        self.after.setVisible(back or film)
        self.film.setEnabled(not k.saving)
        self.film.setText(SAVING if k.saving else FILM)
        self.on.setVisible(k.helper.why == CRASHED)
        self.again.setVisible(k.can_build)
        self.again.setEnabled(not k.building)
        self.again.setText(BUILDING if k.building else AGAIN)
        other = self.other()
        self.instead.setText(INSTEAD.format(assistants.NAMES.get(other)))
        self.instead.setVisible(bool(other))
        self.news.say(k.news or k.about_film.get(r) or k.about_film.get(None, ""))
        self.her.feels(mood(r, bool(self.field.toPlainText()), k.helper.why == CRASHED))
        self.place.setVisible(k.wants_her and self.has_room())

    def has_room(self):
        """for her, above the field?"""
        if len(self.news.text() + self.hint.text()) > LONG:
            return False
        if self.widget().height() >= ROOM:
            return True
        # reckoned as if she were there, whether she is or not. Or else she would come and go by herself
        row = self.below.geometry()
        beside = self.said.heightForWidth(row.width() - self.edge.spacing() - self.place.width())
        high = self.talk.height() + self.frame.y() - row.y()
        return self.talk.needs() + max(beside, self.place.height()) <= high

    def other(self):
        """who could think about what you have asked last, if the one who should have can't at the moment"""
        r = self.request
        waits = r and r.turns and r.state in ("idle", "showing") and not r.private
        return r.turn.instead if waits else ""

    # ---- what you do
    def typing(self):
        self.hint.say("")
        if self.field.toPlainText():
            self.nyalette.link.wake()
        self.look()

    def press_go(self):
        if self.request.state == "working":
            self.request.stop()
        else:
            self.send()

    def send(self):
        words = self.field.toPlainText().strip()
        if not words or not self.request or self.request.state in ("working", "keeping"):
            return
        problem = self.request.ask(words)
        if problem:
            self.hint.say(problem)
        else:
            self.field.clear()
            self.to_drawing()

    def ask_instead(self):
        if other := self.other():
            self.hint.say(assistants.choose(other) or self.request.ask(self.request.turn.you))

    def ask_which(self):
        """an artist has made two films of it"""
        if not (film := self.request.film) or not film.over_her:
            return self.ask_where()
        self.which = menu = QMenu(self)
        menu.addAction(ALL_OF_IT, self.ask_where)
        menu.addAction(OVER_HER, lambda: self.ask_where(True))
        menu.popup(self.film.mapToGlobal(QPoint(0, self.film.height())))

    def ask_where(self, over_her=False):
        """the film becomes a file where you want to have it. over_her: the one of what she saw"""
        request, film = self.request, self.request.film
        if not film:  # you have taken the painting back at this moment
            return
        self.where = d = QFileDialog(self, FILM)
        d.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        d.setNameFilters([MOVING, VIDEO] if shutil.which("ffmpeg", path=assistants.path()) else [MOVING])
        d.setDefaultSuffix("webp")
        d.filterSelected.connect(lambda kind: d.setDefaultSuffix("mp4" if kind == VIDEO else "webp"))
        file = request.doc.fileName()
        films = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
        d.setDirectory(str(Path(file).parent) if file else films)
        title = f"{film.title}, over her shoulder" if over_her else film.title
        d.selectFile(re.sub(r'[/\\:*?"<>|]', " ", title).strip() + ".webp")
        d.fileSelected.connect(lambda file: self.save_film(request, film, file, over_her))
        d.open()

    def save_film(self, request, film, file, over_her=False):
        self.nyalette.save_film(request, film, file, over_her)
        self.look()

    def show_her(self, yes):
        self.nyalette.wants_her = yes
        self.look()
        self.hint.say(store.change("her", "shown" if yes else "hidden"))

    def build(self):
        self.nyalette.build()
        self.look()

    def to_drawing(self):
        """the keys belong to the drawing again"""
        for w in Krita.instance().activeWindow().qwindow().findChildren(QWidget):
            if w.metaObject().className() in CANVASES and w.isVisible():
                w.setFocus()
                return

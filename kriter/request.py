# SPDX-License-Identifier: GPL-3.0-or-later
"""What goes on between you and Kriter.

Every drawing has one Request, from your words to Keep or Discard. All windows of Krita share one Kriter,
which has the helper and the worker. It does one thing at a time.

Nothing here waits in a loop: what takes longer is a Flow, and whatever you press ends the Flow that is
running and starts another one.
"""

import time
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer, QUuid, pyqtSignal
from PyQt6.sip import isdeleted

from krita import Krita

from . import store
from .copies import Changed, Copies, idle, top_step
from .flow import ALIVE, Flow, Until, otherwise
from .helper import Helper
from .host import Host
from .link import Link
from .preview import Preview

FOREVER = float("inf")
PAUSE = 300  # milliseconds without a change, after which you are taken to have finished a stroke
REMEMBERED = 5  # so many of your last questions does the model hear about

COLOURS = (
    "Kriter can only work with RGB colours in 8 bits so far, and this drawing has {colours}. "
    "Image > Convert Image Color Space changes that."
)
BUSY = "Kriter is still busy with {name}. Wait for it, or stop it there."
PRIVATE = "This drawing is private, so Kriter sends nothing of it. You can change that in the menu."
WRONG = "Something in Kriter went wrong. Your drawing is as it was."
KEPT = "Kept. One Ctrl+Z takes all of it back."
SNAPS = "Your brush now snaps to the vanishing points; {how} switches that off."
TAKEN = "Taken back."
NOTHING = "Nothing changed. It was like that already."
MEANWHILE = {  # what you did while Kriter was working, and what became of its part
    "clash": "Where you have painted since, yours stays.",
    "gone": "You deleted {names}, so what Kriter did there is left out.",
    "locked": "You locked {names}, so what Kriter did there is left out.",
    "moved": "You moved {names}, so what Kriter did there is left out.",
    "yours": "What you have changed about {names} stays.",
}
UNDECIDED = "not decided yet"


def arrived(report):
    """is anything of the edit in the drawing? Not if it was like that already, or if you are in its way"""
    return any(report[x] for x in ("added", "changed", "guides"))


@dataclass
class Step:
    text: str
    more: str = ""
    done: bool = False
    began: float = field(default_factory=time.monotonic)


@dataclass
class Turn:
    """one thing you have said, and what came of it"""

    you: str
    steps: list[Step] = field(default_factory=lambda: [Step("Looking at the drawing")])
    words: str = ""  # Kriter's answer
    hints: list[str] = field(default_factory=list)  # what the worker has found out about it
    note: str = ""  # what you should know at the moment
    became: str = UNDECIDED  # the same for the model


class Kriter(QObject):
    def __init__(self):
        super().__init__()
        self.helper, self.link, self.log = Helper(), Link(self), store.Log()
        self.link.said.connect(self._said)
        self.link.broke.connect(self._broke)
        self.requests, self.panels = [], []
        self.busy = None  # the request that the worker is on
        self.jobs = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._look_after)
        self.timer.start(250)
        QCoreApplication.instance().aboutToQuit.connect(self.close)

    def of(self, doc):
        """the request of a drawing"""
        for r in self.requests:
            if r.doc == doc:
                return r
        self.requests.append(Request(self, doc))
        return self.requests[-1]

    def ask(self, request, **message):
        self.jobs += 1
        request.job = self.jobs
        self.link.wake()
        request.host = Host(self.helper, request.copies, self.link.folder, request.watch)
        self.link.send("ask", job=self.jobs, **store.settings(), **message)

    def free(self, request, stop=False):
        """the worker has finished with this request, or has to stop"""
        if self.busy is request:
            self.busy = None
            if stop and self.link.open:
                self.link.send("stop")

    def close(self):
        """Krita ends"""
        self.timer.stop()
        end = time.monotonic() + 10
        while store.saving() and time.monotonic() < end:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 20)
        self.helper.finish()
        for r in self.requests:
            r.closed()
        self.link.close()
        for f in list(ALIVE):
            f.stop()

    def _said(self, message):
        # an order from a request that was stopped can still be on its way
        if self.busy and message.get("job") == self.busy.job:
            self.busy.hear(message)

    def _broke(self, why):
        if self.busy:
            self.busy.hear({"what": "sorry", "why": why})

    def _look_after(self):
        for r in list(self.requests):
            if r.open:
                r.look()
            else:
                self.requests.remove(r)
                r.closed()


class Request(QObject):
    changed = pyqtSignal()  # there is something new to see: a step, words, another state

    def __init__(self, kriter, doc):
        super().__init__(kriter)
        self.kriter, self.helper, self.doc = kriter, kriter.helper, doc
        self.preview, self.safety = Preview(self.helper, doc), store.Safety(self.helper, doc)
        self.private = store.private(doc)
        self.state = "idle"  # working, showing (you decide), keeping
        self.turns = []
        self.flow = self.copies = self.shown = self.host = self.end = None
        self.job = 0
        self.edit = []  # the turns that this edit is about: the first words, then the changes
        self.kept, self.under = b"", b""  # the undo step of the last edit you kept, and the one before it
        self.kept_in = None  # the turn in which that was
        self.kept_note, self.snaps = KEPT, False  # snaps: with it your brush began to snap to guides

    @property
    def open(self):
        """is the drawing still open?"""
        return bool(self.helper.call("kr_fits", self.doc, self.doc)) if self.helper.on else True

    @property
    def file(self):
        return Path(self.doc.fileName()).name

    @property
    def name(self):
        return self.file or "another drawing"

    @property
    def turn(self):
        return self.turns[-1]

    # ---- what you do
    def ask(self, words):
        """something new, or what should be different about what you see. Returns why it isn't possible"""
        if self.state not in ("idle", "showing"):
            return "Kriter is still working on this."
        if problem := self._problem():
            return problem
        change = self.state == "showing"
        self.kriter.log.add("asked", drawing=self.file, words=words, change=change)
        self.kriter.busy = self
        self.turns.append(Turn(words))
        self.edit = [*(self.edit if change else []), self.turn]
        self._go("working", self._ask(words, change))
        return ""

    def stop(self):
        """what you saw before comes back"""
        if self.state != "working":
            return
        self.kriter.free(self, stop=True)
        self.turn.hints = ["Stopped."]
        self._came_to(self.turn, "they stopped you")
        self._finish()

    def keep(self):
        if self.state == "showing":
            self.doc.setModified(True)  # so that Krita asks about saving, even if you quit at this moment
            self._go("keeping", self._keep())

    def discard(self):
        if self.state == "showing":
            self._over("Discarded.", "they discarded it")

    def keep_private(self, on):
        """nothing of this drawing is sent any more, or it may be again"""
        if on:
            self.stop()
        store.set_private(self.doc, on)
        self.private = on
        self.changed.emit()

    def watch(self):
        """you can watch the work while it goes on"""
        if self.state == "working":
            self.preview.grow(self.copies)

    def cover(self):
        """your drawing as it is, while you hold Before or have put away the panel with the buttons"""
        panels = [p for p in self.kriter.panels if not isdeleted(p) and p.request is self]
        away = bool(panels) and all(p.put_away for p in panels)
        self.preview.before(away or any(p.was.isDown() for p in panels))

    def undo(self):
        if self.can_undo:
            self._go("idle", self._undo())

    @property
    def can_undo(self):
        """is the edit you have kept the step that Ctrl+Z would take back?"""
        return self.state == "idle" and bool(self.kept) and top_step(self.helper, self.doc) == self.kept

    def closed(self):
        """the drawing isn't there any more"""
        if self.state != "idle":
            self.kriter.free(self, stop=True)
            self._over()

    # ---- what the worker says
    def hear(self, message):
        what, turn = message["what"], self.turn
        if what == "do":
            self.host.answer(self.kriter.link, message, self._failed)
        elif what == "step":
            n = message["n"]
            del turn.steps[n + 1 :]
            if n == len(turn.steps):
                turn.steps.append(Step(message["text"]))
            step = turn.steps[n]
            step.text, step.more, step.done = message["text"], message["more"], message["done"]
        elif what == "steps":
            del turn.steps[message["n"] :]
        elif what == "words":
            turn.words = message["text"]
        elif what == "log":
            self.kriter.log.add("answered", **{k: v for k, v in message.items() if k not in ("what", "job")})
        elif what in ("done", "sorry", "stopped"):
            self.end = message
        self.changed.emit()

    def look(self):
        """several times a second: have you taken the edit back yourself, or put it back again?"""
        if self.kept and self.state == "idle":
            top, turn = top_step(self.helper, self.doc), self.kept_in
            note = {self.kept: self.kept_note, self.under: TAKEN}.get(top, turn.note)
            if note != turn.note:
                turn.note = note
                self._came_to(turn, "they took it back" if note == TAKEN else "they kept it")
                if self.snaps:
                    self.helper.call("kr_snap", self.doc, note != TAKEN)
                self.changed.emit()

    # ---- how it goes on
    def _problem(self):
        if self.private:
            return PRIVATE
        if not self.helper.on:
            return self.helper.why
        if not self.helper.call("kr_plain", self.doc, ""):
            bits = {"U8": "8 bits", "U16": "16 bits", "F16": "16 bits", "F32": "32 bits"}
            colours = f"{self.doc.colorModel()} in {bits.get(self.doc.colorDepth(), self.doc.colorDepth())}"
            return COLOURS.format(colours=colours)
        busy = self.kriter.busy
        return BUSY.format(name=busy.name) if busy and busy is not self else ""

    def _go(self, state, steps):
        if self.flow:
            self.flow.stop()
        self.flow = Flow(steps, self._failed, self)
        self.state = state
        self.changed.emit()

    def _ask(self, words, change):
        if change:
            shown = yield from self.copies.show()
            yield from self.copies.go_on(shown)
        else:
            self.copies = yield from Copies.make(self.helper, self.doc)
        self.safety.begin(self.copies.start)
        before = [{"you": t.you, "kriter": t.words, "became": t.became} for t in self.turns[:-1] if t.words]
        self.end = None
        self.kriter.ask(self, words=words, change=change, before=before[-REMEMBERED:])
        yield Until(lambda: self.end, FOREVER)
        self.kriter.free(self)
        if self.end["what"] == "done":
            self.turn.words, self.turn.hints = self.end["message"], self.end["notes"]
            if self.end["edit"]:
                yield from self._offer()
                return
            self._came_to(self.turn, "that was all")
        else:
            self.turn.hints = [self.end.get("why", "Stopped.")]
            self._came_to(self.turn, "it did not work", why=self.turn.hints[0])
        self._finish()

    def _came_to(self, turn, what, **more):
        """for the model, when you ask the next time, and for the log"""
        turn.became = what
        self.kriter.log.add("ended", words=turn.you, how=what, **more)

    def _finish(self):
        """nothing new came of it. If you were looking at an edit, you are again"""
        if not self.shown:
            self._over(" ".join(self.turn.hints), self.turn.became)
            return
        self._tidy(self.host)
        self.host = None
        self.turn.steps = [s for s in self.turn.steps if s.done]
        if self.copies.safe:
            self.copies.give_up()
        self._go("showing", self._offer())

    def _offer(self):
        """over the canvas until you have decided, always on top of the drawing as it is at the moment"""
        while True:
            shown = yield from self.copies.show()
            meanwhile = list(self._meanwhile(shown.report))
            if not arrived(shown.report):
                self._tidy(shown)
                self._over(" ".join(meanwhile) or NOTHING, "nothing changed")
                return
            if (yield from self._put_over(shown)):
                self.turn.note = " ".join(filter(None, [*self.turn.hints, *meanwhile, self.safety.problem]))
                self.copies.accept()  # not earlier: until you see it, Stop brings back what was before
                self.state = "showing"
                self.changed.emit()
                yield Until(lambda: self.preview.old, FOREVER, every=40)
            last = None
            while last != (now := self.helper.call("kr_updates", self.doc)):
                last = now
                yield PAUSE

    def _put_over(self, shown):
        """False if you have painted while it was being prepared"""
        with otherwise(lambda: self._tidy(shown)):
            fits = yield from self.preview.show(shown)
        self._tidy(self.shown if fits else shown)
        self.shown = shown if fits else self.shown
        return fits

    def _meanwhile(self, report):
        """what of the edit doesn't fit any more, because of something that you have done since"""
        for what, text in MEANWHILE.items():
            if report[what]:
                yield text.format(names=" and ".join(map(self._name_of, report[what])))

    def _name_of(self, layer):
        """as you call it now, or as you did before you deleted it"""
        found = (d.nodeByUniqueID(QUuid(layer)) for d in (self.doc, self.copies.start))
        return next((x.name() for x in found if x), "a layer")

    def _secure(self):
        """before the drawing changes, there has to be a safety copy that isn't too old"""
        self.safety.begin(self.doc)
        if self.safety.running:
            step = Step("Saving a safety copy")
            self.turn.steps.append(step)
            self.changed.emit()
            yield Until(lambda: not self.safety.running, FOREVER, every=20)
            step.done = True
            self.changed.emit()

    def _keep(self):
        yield from self._secure()
        self.under = top_step(self.helper, self.doc)
        name = " ".join(self.edit[0].you.split())
        name = name if len(name) <= 40 else name[:39] + "…"
        report = yield from self.copies.keep(f"Kriter: {name}")
        yield idle(self.helper, self.doc)
        self.kept, self.kept_in = top_step(self.helper, self.doc), self.turn
        self.snaps = bool(report["guides"]) and self.helper.call("kr_snap", self.doc, 1) == 1
        said = [KEPT] if arrived(report) else []
        said += self._meanwhile(report)
        if self.snaps:
            action = Krita.instance().action("toggle_assistant")
            key = action.shortcut().toString() if action else ""
            said.append(SNAPS.format(how=key or f"its option {Krita.krita_i18n('Snap to Assistants')!r}"))
        self.kept_note = " ".join(said) or NOTHING
        self._over(self.kept_note, "they kept it")

    def _undo(self):
        yield idle(self.helper, self.doc)  # Krita would drop it without a word
        krita = Krita.instance()
        if self.can_undo and krita.activeDocument() == self.doc:
            krita.action("edit_undo").trigger()

    def _over(self, note="", became="it did not work"):
        """back to the beginning, with nothing hidden left"""
        if self.flow:
            self.flow.stop()
        self.preview.close()
        self._tidy(self.host, self.shown, self.copies)
        self.host = self.shown = self.copies = None
        self.turn.note = note
        self.turn.steps = [s for s in self.turn.steps if s.done]
        for t in self.edit:
            if t.became == UNDECIDED:
                self._came_to(t, became)
        self.state = "idle"
        self.changed.emit()

    def _failed(self, error):
        self.kriter.free(self, stop=True)
        self._over(str(error) if isinstance(error, Changed) else WRONG)

    def _tidy(self, *rest):
        """closes what isn't needed any more, one after the other, while everything else goes on"""

        def steps():
            for x in filter(None, rest):
                yield from x.close()

        Flow(steps())


_one = None


def kriter():
    global _one
    _one = _one or Kriter()
    return _one

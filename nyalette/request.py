# SPDX-License-Identifier: GPL-3.0-or-later
"""What goes on between you and Nyalette about one drawing, from your words to Keep or Discard.

Nothing here waits in a loop: what takes longer is a Flow, and whatever you press ends the Flow that is
running and starts another one.
"""

import time
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QObject, QUuid, pyqtSignal
from PyQt6.sip import isdeleted

from krita import Krita

from . import assistants, store
from .copies import BELOW, LOST, TAKEN_BACK, TOPMOST, UNKNOWN, Changed, Copies, idle
from .flow import Flow, Until, otherwise
from .follow import Follow
from .host import Host
from .preview import Preview

FOREVER = float("inf")
PLAIN = "RGBA", "U8"  # the colours that Nyalette can work with
PAUSE = 300  # milliseconds without a change, after which you are taken to have finished a stroke
REMEMBERED = 5  # so many of your last questions does the model hear about

COLOURS = (
    "Nyalette can only work with RGB colours in 8 bits so far, and this drawing has {colours}. "
    "Image > Convert Image Color Space changes that."
)
BUSY = "Nyalette is still busy with {name}. Wait for her, or stop her there."
PRIVATE = "This drawing is private, so Nyalette sends nothing of it. You can change that in the menu."
ONLY_HERE = (
    "Krita can save that only in .kra files, so Nyalette remembers it for this file, as long as it stays "
    "where it is."
)
WRONG = "Something in Nyalette went wrong. Your drawing is as it was."
KEPT = "Kept. One Ctrl+Z takes all of it back."
SNAPS = "Your brush now snaps to the vanishing points; {how} switches that off."
TAKEN = "Taken back."
NOTHING = "Nothing changed. It was like that already."
MEANWHILE = {  # what you did while Nyalette was working, and what became of its part
    "clash": "Where you have painted since, yours stays.",
    "gone": "You deleted {names}, so what Nyalette did there is left out.",
    "locked": "You locked {names}, so what Nyalette did there is left out.",
    "moved": "You moved {names}, so what Nyalette did there is left out.",
    "yours": "What you have changed about {names} stays.",
}
UNDECIDED, KEPT_IT, DISCARDED = "not decided yet", "they kept it", "they discarded it"
UNDONE, FAILED = "they took it back", "it did not work"
OPEN = "Waiting until you have finished what is open, like a move or a filter"
FRAME = "Waiting until you are back in frame {n} of your animation"


def arrived(report):
    """is anything of the edit in the drawing? Not if it was like that already, or if you are in its way"""
    return any(report[x] for x in ("added", "changed", "guides"))


@dataclass
class Step:
    text: str
    more: str = ""
    done: bool = False
    waits: bool = False  # for something that you have to do
    began: float = field(default_factory=time.monotonic)


@dataclass
class Turn:
    """one thing you have said, and what came of it"""

    you: str
    steps: list[Step] = field(default_factory=lambda: [Step("Looking at the drawing")])
    words: str = ""  # Nyalette's answer
    hints: list[str] = field(default_factory=list)  # what the worker has found out about it
    note: str = ""  # what you should know at the moment
    picture: object = None  # what it would look like, if that can't be shown over the canvas
    became: str = UNDECIDED  # the same for the model
    instead: str = ""  # who else could think about it, if the one who should have can't at the moment


@dataclass
class Film:
    """how a painting came about. The worker has the pictures"""

    title: str  # what the painting is called
    key: str  # what the worker knows it by
    over_her: bool = False  # there is a second one: what she saw on her own screen
    step: str = ""  # the undo step that brought the painting into the drawing,
    layer: object = None  # or its layer, without the helper
    where: int = BELOW  # that step was when somebody last could tell


class Request(QObject):
    changed = pyqtSignal()  # there is something new to see: a step, words, another state
    over_canvas = True  # that is where you see the result

    def __init__(self, nyalette, doc):
        super().__init__(nyalette)
        self.nyalette, self.helper, self.doc = nyalette, nyalette.helper, doc
        self.preview, self.safety = Preview(self.helper, doc), store.Safety(self.helper, doc)
        self.private, self.known_as = store.private(doc), ""  # and under which name that is remembered
        self.state = "idle"  # working, showing (you decide), keeping
        self.turns = []
        self.flow = self.copies = self.shown = self.host = self.end = None
        self.job, self.thinks = 0, ""  # and who that is, see assistants.py
        self.follow = self.followed = None  # the canvas on her way through a painting, and the last one
        self.edit = []  # the turns that this edit is about: the first words, then the changes
        # the last edit you kept: its undo step, or the id of its layer without the helper, and the turn of it
        self.kept, self.layer, self.kept_in = "", None, None
        self.where = BELOW  # that step was when somebody last could tell
        self.filming = self.filmed = None  # the Film of what you see, and that of the last painting you kept
        self.kept_note, self.snaps = KEPT, False  # snaps: with it your brush began to snap to guides
        self.came, self.came_at = "", 0.0  # what became of the last thing that was decided here, and when

    @property
    def open(self):
        """is the drawing still open?"""
        return bool(self.helper.call("ny_fits", self.doc, self.doc)) if self.helper.on else True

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
            return "Nyalette is still working on this."
        if problem := self._problem():
            return problem
        change = self.state == "showing"
        self._settle()
        self._log("asked", drawing=self.file, words=words, change=change)
        self.nyalette.busy = self
        self.turns.append(Turn(words))
        self.edit = [*(self.edit if change else []), self.turn]
        self.came = ""
        self._go("working", self._ask(words, change))
        return ""

    def stop(self):
        """what you saw before comes back"""
        if self.state != "working":
            return
        self._stop_following()
        self.nyalette.free(self, stop=True)
        self.turn.hints = ["Stopped."]
        self._came_to(self.turn, "they stopped you")
        self._finish()

    def keep(self):
        if self.state == "showing":
            self._settle()
            self.doc.setModified(True)  # so that Krita asks about saving, even if you quit at this moment
            self._go("keeping", self._keep())

    def discard(self):
        if self.state == "showing":
            self._over("Discarded.", DISCARDED)

    def keep_private(self, on):
        """nothing of this drawing is sent any more, or it may be again. Returns what is wrong with that"""
        self.private, self.known_as = on, self.doc.fileName()  # before anything about it gets into the log
        if on:
            self.stop()
        if store.holds_mark(self.doc):
            self.doc.setModified(True)  # so that Krita asks about saving, and with it goes the mark
        problem = store.set_private(self.doc, on)
        self.changed.emit()
        return problem

    def stay_private(self):
        """several times a second: the mark gets lost when you go back to one of Krita's snapshots, and you
        can save the drawing under another name"""
        if self.private and not (store.marked(self.doc) and self.doc.fileName() == self.known_as):
            self.known_as = self.doc.fileName()
            store.set_private(self.doc, True)
            self.changed.emit()

    @property
    def about_private(self):
        return PRIVATE if store.holds_mark(self.doc) else f"{PRIVATE} {ONLY_HERE}"

    def new_host(self, folder):
        """whoever carries out the worker's orders for this request"""
        return Host(self.helper, self.copies, folder, self.watch)

    def watch(self):
        """you can watch the work while it goes on"""
        if self.state == "working":
            self.preview.grow(self.copies)

    def cover(self):
        """your drawing as it is, while you hold Before, have put away the panel with the buttons, or are in
        another frame of your animation"""
        panels = [p for p in self.nyalette.panels if not isdeleted(p) and p.request is self]
        away = bool(panels) and all(p.put_away for p in panels)
        elsewhere = bool(self.copies) and self.copies.frame is not None
        self.preview.before(away or elsewhere or any(p.was.isDown() for p in panels))

    def undo(self):
        if self.can_undo:
            self._go("idle", self._undo())

    @property
    def can_undo(self):
        """is the edit you have kept the step that Ctrl+Z would take back?"""
        return self.state == "idle" and bool(self.kept) and self._look_for_it() == TOPMOST

    @property
    def film(self):
        """the one of the last painting, if you have kept that, it is still there and nothing is open"""
        film = self.filmed
        if not film or self.state != "idle" or film.key != self.nyalette.film:
            return None
        if film.layer:
            return film if self.doc.nodeByUniqueID(film.layer) else None
        film.where = self._where(film.step, film.where)
        if film.where == LOST:  # you have taken it back and then done something else
            self.nyalette.forget(film)
        return film if film.where in (BELOW, TOPMOST) else None

    def closed(self):
        """the drawing isn't there any more"""
        for film in (self.filming, self.filmed):
            self.nyalette.forget(film)
        if self.state != "idle":
            self.nyalette.free(self, stop=True)
            self._over()

    # ---- what the worker says
    def hear(self, message):
        what, turn = message["what"], self.turn
        if what == "do":
            self.host.answer(self.nyalette.link, message, self._failed)
            return  # thousands of these in a painting, and nothing for the panel to show
        if what == "view":
            self._follow(**{k: v for k, v in message.items() if k not in ("what", "job")})
            return
        if what == "step":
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
            self._log("answered", **{k: v for k, v in message.items() if k not in ("what", "job")})
        elif what in ("done", "sorry", "stopped"):
            self.end = message
            self._stop_following()
        self.changed.emit()

    def _follow(self, **where):
        """the canvas goes where she looks, if you like that"""
        if self.state == "working" and store.settings()["follows"] == "yes":
            self.follow = self.follow or Follow(self.doc)
            self.follow.look(**where)

    def _stop_following(self):
        """the next painting begins anew"""
        if self.follow:
            self.follow.end()
            self.followed, self.follow = self.follow, None  # it still glides back

    def look(self):
        """several times a second: have you taken the edit back yourself, or put it back again? And are you
        still in the same frame?"""
        if self.copies:
            self.cover()
        there = self._there() if self.kept_in else None
        if there is None or not self._now_reads(self.kept_in, self.kept_note if there else TAKEN):
            return
        if self.snaps:
            self.helper.call("ny_snap", self.doc, there)

    def _there(self):
        """is what you have kept in the drawing at the moment? None if nobody can tell any more"""
        if self.layer:
            return bool(self.doc.nodeByUniqueID(self.layer))
        where = self._look_for_it()
        return None if where == LOST else where != TAKEN_BACK

    def _look_for_it(self):
        self.where = self._where(self.kept, self.where)
        return self.where

    def _where(self, step, before):
        now = self.helper.call("ny_step", self.doc, step)
        return before if now == UNKNOWN else now  # somebody can only tell while you aren't drawing

    def _now_reads(self, turn, note):
        """what you have done since with an edit that you kept. False if that is known already"""
        if note == turn.note:
            return False
        turn.note = note
        self._came_to(turn, UNDONE if note == TAKEN else KEPT_IT)
        self.changed.emit()
        return True

    # ---- how it goes on
    def _settle(self):
        """ends a transformation that is still open, because the drawing can't be copied or changed before.
        Only for the moment in which you press something in the panel: then you aren't dragging anything"""
        if self.helper.on:
            self.helper.call("ny_settle", self.doc, 1)

    def _busy(self):
        """nothing can be copied or kept at the moment, because you have something open in your drawing or are
        in another frame of it"""
        frame, turn = self.copies.frame if self.copies else None, self.turn
        text = OPEN if frame is None else FRAME.format(n=frame)
        if self.state == "showing":
            if frame is None or turn.note == text:
                return
            turn.note = text  # until it can be shown again
        elif any(s.waits and s.text == text for s in turn.steps):
            return
        else:
            self._goes_on()
            turn.steps.append(Step(text, waits=True))
        self.changed.emit()

    def _goes_on(self):
        self.turn.steps = [s for s in self.turn.steps if not s.waits]

    def _problem(self):
        if self.private:
            return PRIVATE
        if (self.doc.colorModel(), self.doc.colorDepth()) != PLAIN:
            bits = {"U8": "8 bits", "U16": "16 bits", "F16": "16 bits", "F32": "32 bits"}
            colours = f"{self.doc.colorModel()} in {bits.get(self.doc.colorDepth(), self.doc.colorDepth())}"
            return COLOURS.format(colours=colours)
        busy = self.nyalette.busy
        return BUSY.format(name=busy.name) if busy and busy is not self else ""

    def _go(self, state, steps):
        if self.flow:
            self.flow.stop()
        self.flow = Flow(steps, self._failed, self)
        self.state = state
        self.changed.emit()

    def _copy(self, change):
        """what the worker works on"""
        if change:
            shown = yield from self.copies.show()
            yield from self.copies.go_on(shown)
        else:
            self.copies = yield from Copies.make(self.helper, self.doc, self._busy)
        self.safety.begin(self.copies.start)

    def _ask(self, words, change, **more):
        yield from self._copy(change)
        self._goes_on()
        before = [{"you": t.you, "nyalette": t.words, "became": t.became} for t in self.turns[:-1] if t.words]
        self.end = None
        if change and self.filming:
            more["film"] = self.filming.key  # it goes on with that one
        self.nyalette.ask(self, words=words, change=change, before=before[-REMEMBERED:], **more)
        yield Until(lambda: self.end, FOREVER)
        self.nyalette.free(self)
        if self.end["what"] == "done":
            self.turn.words, self.turn.hints = self.end["message"], self.end["notes"]
            if film := self.end.get("film"):
                self.filming, self.nyalette.film = Film(**film), film["key"]
            elif self.end["edit"]:
                self.nyalette.forget(self.filming)
                self.filming = None
            if self.end["edit"]:
                yield from self._offer()
                return
            self._came_to(self.turn, "that was all")
        else:
            self.turn.hints = [self.end.get("why", "Stopped.")]
            if self.end.get("unable"):
                self.turn.instead = next((x for x in assistants.installed() if x != self.thinks), "")
            self._came_to(self.turn, FAILED, why=self.turn.hints[0])
        self._finish()

    def _came_to(self, turn, what, **more):
        """for the model, when you ask the next time, and for the log"""
        turn.became = self.came = what
        self.came_at = time.monotonic()
        self._log("ended", words=turn.you, how=what, **more)

    def _log(self, what, **more):
        if not self.private:
            self.nyalette.log.add(what, **more)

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
            self._goes_on()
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
            while last != (now := self.helper.call("ny_updates", self.doc)):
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
        """Before the drawing changes, there has to be a safety copy that isn't too old. Returns what you
        don't know yet about one that couldn't be saved"""
        self.safety.begin(self.doc)
        if self.safety.running:
            step = Step("Saving a safety copy")
            self.turn.steps.append(step)
            self.changed.emit()
            yield Until(lambda: not self.safety.running, FOREVER, every=20)
            step.done = not self.safety.problem
            self.changed.emit()
        return self.safety.problem if self.safety.problem not in self.turn.note else ""

    def _keep(self):
        unsaved = yield from self._secure()
        name = " ".join(self.edit[0].you.split())
        name = name if len(name) <= 40 else name[:39] + "…"
        report = yield from self.copies.keep(f"Nyalette: {name}")
        yield idle(self.helper, self.doc)
        self.kept, self.layer, self.kept_in, self.where = report["step"], None, self.turn, BELOW
        self.snaps = bool(report["guides"]) and self.helper.call("ny_snap", self.doc, 1) == 1
        said = [KEPT] if arrived(report) else []
        said += self._meanwhile(report)
        if self.snaps:
            action = Krita.instance().action("toggle_assistant")
            key = action.shortcut().toString() if action else ""
            said.append(SNAPS.format(how=key or f"its option {Krita.krita_i18n('Snap to Assistants')!r}"))
        self.kept_note = " ".join([*(said or [NOTHING]), unsaved]).strip()
        self._over(self.kept_note, KEPT_IT)

    def _undo(self):
        yield idle(self.helper, self.doc)  # Krita would drop it without a word
        krita = Krita.instance()
        if self.can_undo and krita.activeDocument() == self.doc:
            krita.action("edit_undo").trigger()

    def _over(self, note="", became=FAILED):
        """back to the beginning, with nothing hidden left"""
        if self.flow:
            self.flow.stop()
        self._stop_following()
        self.preview.close()
        self._tidy(self.host, self.shown, self.copies)
        self.host = self.shown = self.copies = None
        self.turn.note = note
        self.turn.steps = [s for s in self.turn.steps if s.done]
        if self.filming and became == KEPT_IT:
            self.filming.step, self.filming.layer = self.kept, self.layer
            self.filmed = self.filming
        elif self.filming:
            self.nyalette.forget(self.filming)
        self.filming = None
        for t in self.edit:
            if t.became == UNDECIDED:
                self._came_to(t, became)
        self.came, self.came_at = became, time.monotonic()  # the last turn can have come to nothing before
        self.state = "idle"
        self.changed.emit()

    def _failed(self, error):
        self.nyalette.free(self, stop=True)
        self._over(str(error) if isinstance(error, Changed) else WRONG)

    def _tidy(self, *rest):
        """closes what isn't needed any more, one after the other, while everything else goes on"""

        def steps():
            for x in filter(None, rest):
                yield from x.close()

        Flow(steps())

# SPDX-License-Identifier: GPL-3.0-or-later
"""Hidden copies of a drawing.

Nyalette never works on your drawing. It changes `work`, a copy, and compares it with `start`, which stays as
the drawing was when you asked. Copies share everything that nobody has changed, so they cost almost nothing.

The functions here are generators, to be run by a Flow: while they wait, Krita goes on.
"""

import ctypes

from .flow import Flow, Until, otherwise

PATIENCE = 60  # seconds for what Krita still has to do in a hidden copy
TOPMOST, BELOW, TAKEN_BACK, LOST, UNKNOWN = 2, 1, 0, -1, -2  # where a step is, as ny_step says
GONE = "The drawing was closed."
RESIZED = "The size or the colours of the drawing changed, or it was closed."


class Changed(Exception):
    """You have changed the drawing in a way that an edit no longer fits."""


def locked(lock, there, busy=None):
    """waits for a moment in which nothing changes the drawing. That can take as long as somebody leaves
    a move or a filter open. busy() is called every second until then"""
    while not (yield Until(lock, 1)):
        if not there():
            raise Changed(GONE)
        if busy:
            busy()


def at_rest(helper, doc, what, busy=None, start=None):
    """calls what() at such a moment. start: a copy; then the drawing also has to be in the same frame of its
    animation as that"""

    def lock():
        if not helper.call("ny_lock", doc):
            return False
        if start is None or helper.call("ny_here", doc, start):
            return True
        helper.call("ny_unlock", doc)
        return False

    helper.call("ny_settle", doc, 0)
    yield from locked(lock, lambda: helper.call("ny_idle", doc) != -1, busy)
    try:
        return what()
    finally:
        helper.call("ny_unlock", doc)


def hidden(doc):
    """a copy that nobody sees. To Krita it is the same file, so every few minutes it would save it in the
    very place where it keeps what you have painted since you last saved"""
    copy = doc.clone()
    copy.setAutosave(False)
    copy.setFileName("")  # when it is closed, Krita tells all plugins that a drawing of this name is gone
    return copy


def copy(helper, doc, count, busy=None):
    """copies of the drawing as it is now, all of the same moment"""
    return (yield from at_rest(helper, doc, lambda: [hidden(doc) for _ in range(count)], busy))


def idle(helper, doc):
    return Until(lambda: helper.call("ny_idle", doc), PATIENCE)


def _text(helper, function, doc):
    text = ctypes.create_string_buffer(400)
    found = helper.call(function, doc, text, len(text))
    return None if found == UNKNOWN else text.value.decode()


def top_step(helper, doc):
    """which step Ctrl+Z would take back next, or None if nobody can tell while something goes on. Two steps
    never have the same name here"""
    return _text(helper, "ny_top", doc)


def active_layer(helper, doc):
    """the id of the layer that you are on"""
    return _text(helper, "ny_active", doc)


def close(helper, *docs):
    for d in docs:
        yield Until(
            lambda d=d: not helper.reads(d), PATIENCE
        )  # Krita takes it apart at once, and would crash
        yield idle(helper, d)  # closing a drawing that is still being worked on would make Krita wait
        if helper.call("ny_idle", d) != -1:  # closing one a second time would crash it
            d.close()


class Shown:
    """what the drawing would look like: `now` without the edit and `after` with it. updates: how often the
    drawing had changed until then"""

    def __init__(self, helper, now, after, report, updates):
        self.helper, self.now, self.after = helper, now, after
        self.report, self.updates = report, updates

    def close(self):
        return close(self.helper, self.now, self.after)


class Copies:
    def __init__(self, helper, doc, start, work, active="", busy=None):
        """active: the id of the layer that you were on. busy: see locked()"""
        self.helper, self.doc, self.start, self.work, self.active = helper, doc, start, work, active
        self.busy = busy
        self.marked = None  # before the step that is being done
        self.safe = None  # before the change that is being worked on

    @property
    def before(self):
        """what you saw when you asked: your drawing, or an edit that you want to be different"""
        return self.safe or self.start

    @classmethod
    def make(cls, helper, doc, busy=None):
        start, work = yield from copy(helper, doc, 2, busy)
        helper.call("ny_watch", doc)
        return cls(helper, doc, start, work, active_layer(helper, doc), busy)

    @property
    def frame(self):
        """the one of an animation that this belongs to, if you are in another one"""
        here = self.helper.call("ny_here", self.doc, self.start)
        return None if here else self.start.currentTime()

    def go_on(self, shown):
        """a change starts from what you see, with everything that you have drawn in the meantime"""
        with otherwise(lambda: self._drop(shown.now, shown.after)):
            [safe] = yield from copy(self.helper, shown.after, 1)
        self._drop(self.start, self.work, self.marked, self.safe)
        self.start, self.work, self.marked, self.safe = shown.now, shown.after, None, safe
        self.active = active_layer(self.helper, self.doc)

    def accept(self):
        """the change has worked"""
        if self.safe:
            self._drop(self.safe)
            self.safe = None

    def give_up(self):
        """the change came to nothing: back to what you saw before it"""
        self._drop(self.work, self.marked)
        self.work, self.marked, self.safe = self.safe, None, None

    def restart(self):
        """takes back every step of this request"""
        [fresh] = yield from copy(self.helper, self.before, 1)
        self._drop(self.work, self.marked)
        self.work, self.marked = fresh, None

    def mark(self):
        """remembers the edit as it is now, in case the next step fails"""
        [new] = yield from copy(self.helper, self.work, 1)
        self._drop(self.marked)
        self.marked = new

    def back(self):
        """takes back everything since the mark"""
        self._drop(self.work)
        self.work, self.marked = self.marked, None

    def _drop(self, *docs):
        """closes them as soon as nothing works on them any more, while everything else goes on"""
        Flow(close(self.helper, *filter(None, docs)))

    def show(self):
        """the edit on top of the drawing as it is at this moment, also if you have gone on drawing"""

        def take():
            self._check()
            return self.helper.call("ny_watch", self.doc), hidden(self.doc), hidden(self.doc)

        yield idle(self.helper, self.work)
        updates, now, after = yield from at_rest(self.helper, self.doc, take, self.busy, self.start)
        with otherwise(lambda: self._drop(now, after)):
            report = yield from self._end(self._start(after))
            yield idle(self.helper, after)
        return Shown(self.helper, now, after, report, updates)

    def keep(self, name):
        """the edit arrives in your drawing as one undo step"""

        def begin():
            self._check()
            return self._start(self.doc, name, active_layer(self.helper, self.doc))

        yield idle(self.helper, self.work)
        job = yield from at_rest(self.helper, self.doc, begin, self.busy, self.start)
        return (yield from self._end(job))

    def close(self):
        return close(self.helper, *filter(None, (self.start, self.work, self.marked, self.safe)))

    def _check(self):
        if not self.helper.call("ny_fits", self.doc, self.start):
            raise Changed(RESIZED)

    def _start(self, target, name="", active=""):
        """carries the edit over"""
        return self.helper.start("ny_keep", target, self.start, self.work, name, active)

    def _end(self, job):
        if not (yield job):
            raise Changed(GONE)
        return job.report()

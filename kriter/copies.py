# SPDX-License-Identifier: GPL-3.0-or-later
"""Hidden copies of a drawing.

Kriter never works on your drawing. It changes `work`, a copy, and compares it with `start`, which stays as
the drawing was when you asked. Copies share everything that nobody has changed, so they cost almost nothing.

The functions here are generators, to be run by a Flow: while they wait, Krita goes on.
"""

from .flow import Until

PATIENCE = 60  # seconds without a single moment in which nobody paints


class Changed(Exception):
    """You have changed the drawing in a way that an edit no longer fits."""


def at_rest(helper, doc, what):
    """calls what() at a moment in which nothing changes the drawing"""
    if not (yield Until(lambda: helper.call("kr_lock", doc), PATIENCE)):
        raise Changed("The drawing is busy or was closed.")
    try:
        return what()
    finally:
        helper.call("kr_unlock", doc)


def copy(helper, doc, count):
    """copies of the drawing as it is now, all of the same moment"""
    return (yield from at_rest(helper, doc, lambda: [doc.clone() for _ in range(count)]))


def idle(helper, doc):
    return Until(lambda: helper.call("kr_idle", doc), PATIENCE)


def active_layer(doc):
    active = doc.activeNode()
    return active.uniqueId().toString() if active else ""


def close(helper, *docs):
    for d in docs:
        yield idle(helper, d)  # closing a drawing that is still being worked on would make Krita wait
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
    def __init__(self, helper, doc, start, work, active=""):
        """active: the id of the layer that you were on"""
        self.helper, self.doc, self.start, self.work, self.active = helper, doc, start, work, active
        self.marked = None

    @classmethod
    def make(cls, helper, doc):
        helper.call("kr_settle", doc)
        start, work = yield from copy(helper, doc, 2)
        return cls(helper, doc, start, work, active_layer(doc))

    def go_on(self, shown):
        """the next change starts from what you see, with everything that you have drawn in the meantime"""
        old = self.start, self.work
        self.start, self.work, self.active = shown.now, shown.after, active_layer(self.doc)
        yield from self._forget_mark()
        yield from close(self.helper, *old)

    def mark(self):
        """remembers the edit as it is now, in case the next step fails"""
        yield from self._forget_mark()
        [self.marked] = yield from copy(self.helper, self.work, 1)

    def back(self):
        """takes back everything since the mark"""
        broken, self.work, self.marked = self.work, self.marked, None
        yield from close(self.helper, broken)

    def _forget_mark(self):
        old, self.marked = self.marked, None
        if old:
            yield from close(self.helper, old)

    def show(self):
        """the edit on top of the drawing as it is at this moment, also if you have gone on drawing"""
        self._check()
        yield idle(self.helper, self.work)
        updates, now, after = yield from at_rest(
            self.helper,
            self.doc,
            lambda: (self.helper.call("kr_updates", self.doc), self.doc.clone(), self.doc.clone()),
        )
        report = yield from self._carry(after)
        yield idle(self.helper, after)
        return Shown(self.helper, now, after, report, updates)

    def keep(self, name):
        """the edit arrives in your drawing as one undo step"""
        self.helper.call("kr_settle", self.doc)
        yield idle(self.helper, self.work)
        yield idle(self.helper, self.doc)
        self._check()
        return (yield from self._carry(self.doc, name, active_layer(self.doc)))

    def close(self):
        yield from self._forget_mark()
        yield from close(self.helper, self.start, self.work)

    def _check(self):
        if not self.helper.call("kr_fits", self.doc, self.start):
            raise Changed("The size or the colours of the drawing changed, or it was closed.")

    def _carry(self, target, name="", active=""):
        job = self.helper.start("kr_keep", target, self.start, self.work, name, active)
        if not (yield job):
            raise Changed("The drawing was closed.")
        return job.report()

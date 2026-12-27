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


def copy(helper, doc, count):
    """copies of the drawing as it is now, all of the same moment"""
    if not (yield Until(lambda: helper.call("kr_lock", doc), PATIENCE)):
        raise Changed("The drawing is busy or was closed.")
    try:
        return [doc.clone() for _ in range(count)]
    finally:
        helper.call("kr_unlock", doc)


def idle(helper, doc):
    return Until(lambda: helper.call("kr_idle", doc), PATIENCE)


def close(helper, *docs):
    for d in docs:
        yield idle(helper, d)  # closing a drawing that is still being worked on would make Krita wait
        d.close()


class Shown:
    """what the drawing would look like: `now` without the edit and `after` with it"""

    def __init__(self, helper, now, after, report):
        self.helper, self.now, self.after, self.report = helper, now, after, report

    def close(self):
        return close(self.helper, self.now, self.after)


class Copies:
    def __init__(self, helper, doc, start, work):
        self.helper, self.doc, self.start, self.work = helper, doc, start, work

    @classmethod
    def make(cls, helper, doc):
        start, work = yield from copy(helper, doc, 2)
        return cls(helper, doc, start, work)

    def show(self):
        """the edit on top of the drawing as it is at this moment, also if you have gone on drawing"""
        self._check()
        yield idle(self.helper, self.work)
        helper.call("kr_settle", doc)
        now, after = yield from copy(self.helper, self.doc, 2)
        report = yield from self._carry(after)
        yield idle(self.helper, after)
        return Shown(self.helper, now, after, report)

    def keep(self, name):
        """the edit arrives in your drawing as one undo step"""
        yield idle(self.helper, self.work)
        yield idle(self.helper, self.doc)
        self._check()
        active = self.doc.activeNode()
        return (yield from self._carry(self.doc, name, active.uniqueId().toString() if active else ""))

    def close(self):
        return close(self.helper, self.start, self.work)

    def _check(self):
        if not self.helper.call("kr_fits", self.doc, self.start):
            raise Changed("The size or the colours of the drawing changed, or it was closed.")

    def _carry(self, target, name="", active=""):
        job = self.helper.start("kr_keep", target, self.start, self.work, name, active)
        if not (yield job):
            raise Changed("The drawing was closed.")
        return job.report()
        self.helper.call("kr_settle", self.doc)

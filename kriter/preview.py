# SPDX-License-Identifier: GPL-3.0-or-later
"""The result over the canvas, before you have kept it, and how it comes about. The helper draws it, this says
when.

Your drawing itself doesn't change. Where you go on painting, the preview gives way at once, and comes back
with your stroke in it as soon as show() is called again.
"""

from .flow import Flow


class Preview:
    def __init__(self, helper, doc):
        self.helper, self.doc = helper, doc
        self.rects = []  # the parts of the picture that differ: left, top, width, height
        self.growing = None

    def grow(self, copies):
        """shows what is done by now, while the work goes on. The hidden copy has to be at rest right now. If
        the last look isn't ready yet, this one is left out"""
        if self.growing and self.growing.running:
            return
        job = self.helper.start("kr_compare", self.doc, copies.start, copies.work, 1)

        def steps():
            if (yield job):
                self.helper.call("kr_show", self.doc, self.helper.call("kr_updates", self.doc))

        self.growing = Flow(steps())

    def show(self, shown):
        """False if you have painted while it was being prepared: then it needs a new `shown`"""
        self.stop()
        job = self.helper.start("kr_compare", self.doc, shown.now, shown.after, 0)
        if not (yield job):
            return False
        self.rects = job.report()["rects"]
        return bool(self.helper.call("kr_show", self.doc, shown.updates))

    @property
    def old(self):
        """has the drawing changed since?"""
        return self.helper.call("kr_shown", self.doc) == 2

    def before(self, on):
        """the drawing as it is, as long as `on`"""
        if self.helper.on:
            self.helper.call("kr_veil", self.doc, int(on))

    def stop(self):
        """it doesn't grow any more"""
        if self.growing:
            self.growing.stop()

    def close(self):
        self.stop()
        if self.helper.on:
            self.helper.call("kr_hide", self.doc)

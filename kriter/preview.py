# SPDX-License-Identifier: GPL-3.0-or-later
"""The result over the canvas, before you have kept it. The helper draws it, this says when.

Your drawing itself doesn't change. Where you go on painting, the preview gives way at once, and comes back
with your stroke in it as soon as show() is called again.
"""


class Preview:
    def __init__(self, helper, doc):
        self.helper, self.doc = helper, doc
        self.rects = []  # the parts of the picture that differ: left, top, width, height

    def show(self, shown):
        """False if you have painted while it was being prepared: then it needs a new `shown`"""
        job = self.helper.start("kr_compare", self.doc, shown.now, shown.after)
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
        self.helper.call("kr_veil", self.doc, int(on))

    def close(self):
        self.helper.call("kr_hide", self.doc)

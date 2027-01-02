# SPDX-License-Identifier: GPL-3.0-or-later
"""Questions to the assistant next to the conversation with the person. Each Aside is a conversation of its
own, which knows nothing of any other. They can go on at the same time, in a thread each.
"""

import io
import json
import time

from .assistant import EFFORT
from .talk import Sorry, from_threads

QUICK = "minimal", "low"  # who has chosen one of these wants it here, too


class Asking:
    """asks single questions. brain: the Assistant that talks with the person. tell: for the log"""

    def __init__(self, brain, tell):
        self.brain, self.tell, self.open = brain, from_threads(tell), []

    def __call__(self, what, rules, shape, pictures, words):
        """the answer to one question, as Aside.ask() gives it"""
        aside = self.talk()
        try:
            aside.begin(rules, shape)
            return aside.ask(what, pictures, words)
        finally:
            aside.done()

    def talk(self):
        """for more than one question"""
        self.open.append(new := Aside(self.brain, self.tell))
        return new

    def stop(self):
        """nobody needs an answer any more"""
        for aside in self.open:
            if aside.who:
                aside.who.close()


class Aside:
    def __init__(self, brain, tell):
        self.brain, self.tell, self.who = brain, tell, None

    def begin(self, rules, shape):
        """shape: a JSON schema for every answer"""
        self.who = self.brain.aside()
        effort = self.brain.effort if self.brain.effort in QUICK else EFFORT
        self.who.begin(rules, shape, self.brain.model, effort)

    def ask(self, what, pictures, words):
        """the answer, as its schema has it. what: in words, for the log. pictures: [(what it shows, a PIL
        image)]"""
        start = time.monotonic()
        answer = self.who.ask(words, [(shows, png(im)) for shows, im in pictures])
        self.tell("log", aside=what, seconds=round(time.monotonic() - start, 1), **self.who.used)
        try:
            return json.loads(answer)
        except ValueError:
            raise Sorry("The model's answer made no sense. Send it again.") from None

    def done(self):
        if self.who:
            self.who.done()


def png(im):
    out = io.BytesIO()
    im.convert("RGB").save(out, "PNG")
    return out.getvalue()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for the model: gives prepared answers, piece by piece, as a model does while it writes."""

import json
import time

from nyalette_worker.talk import Unable


def plan(message, *steps, scope="object"):
    """an answer. steps: (name of the tool, args)"""
    steps = [{"tool": name, "args": json.dumps(args)} for name, args in steps]
    return json.dumps({"message": message, "scope": scope, "steps": steps})


class Script:
    def __init__(self, answers, pause=0.0, aside=None):
        """answers: one after the other, or a function of the question. pause: seconds between two pieces.
        aside: a function of the rules and the question that answers whatever is asked beside it, with an
        object. Without it nobody can be asked"""
        self.answers, self.pause, self.knows = answers, pause, aside
        self.model = self.effort = ""
        self.beside = []  # the conversations next to this one
        self.asked = []  # (question, picture)
        self.begun = 0
        self.used = {"model": "a script", "effort": "", "tokens": {}}
        self.setting, self.settings = "model", {"model_provider": "none"}
        self.over = 0

    def begin(self, rules, shape=None, model="", effort=""):
        self.begun += 1
        self.rules, self.shape, self.wanted = rules, shape, (model, effort)

    def done(self):
        self.over += 1

    def aside(self):
        if self.knows is None:
            raise Unable("This script has nothing more to say.")
        other = Script(lambda text: json.dumps(self.knows(other.rules, text)))
        self.beside.append(other)
        return other

    def close(self):
        """ends this conversation"""

    def ask(self, text, pictures=(), words=None):
        self.asked.append((text, pictures[0][1] if pictures else None))
        answer = self.answers(text) if callable(self.answers) else self.answers.pop(0)
        for i in range(0, len(answer), 24):
            if words:
                words(answer[: i + 24])
            time.sleep(self.pause)
        return answer

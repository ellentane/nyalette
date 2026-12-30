# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for the model: gives prepared answers, piece by piece, as a model does while it writes."""

import json
import time


def plan(message, *steps, scope="object"):
    """an answer. steps: (name of the tool, args)"""
    steps = [{"tool": name, "args": json.dumps(args)} for name, args in steps]
    return json.dumps({"message": message, "scope": scope, "steps": steps})


class Script:
    def __init__(self, answers, pause=0.0):
        """answers: one after the other, or a function of the question. pause: seconds between two pieces"""
        self.answers, self.pause = answers, pause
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

    def ask(self, text, picture=None, words=None):
        self.asked.append((text, picture))
        answer = self.answers(text) if callable(self.answers) else self.answers.pop(0)
        for i in range(0, len(answer), 24):
            words(answer[: i + 24])
            time.sleep(self.pause)
        return answer

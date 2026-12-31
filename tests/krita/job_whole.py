# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole way with nothing prepared: the worker as it gets installed, and a codex outside, see relay.py.

REQUESTS is a JSON list of [what to type, what to press afterwards: "keep", "discard" or nothing].
WORKER=installed takes the worker that install.py has put there, instead of the one of these tests.
"""

import json
import os
import time

import numpy as np

from inside import OUT, log, look, save, until
from nyalette.link import command
from nyalette.partner import nyalette
from person import INSTALLED, Person


def run():
    t = Person("whole", command if os.environ.get("WORKER") == "installed" else INSTALLED)
    log("start", helper=nyalette().helper.why)
    yield from t.make_room()
    yield from t.ready()
    save("before.png", t.was)
    for i, (words, then) in enumerate(json.loads(os.environ["REQUESTS"])):
        start, was = time.monotonic(), look()
        t.type(words)
        yield until(lambda: t.panel.talk.views and t.panel.talk.views[-1].lines, 5)
        sign = time.monotonic() - start
        yield until(lambda: t.request.state != "working", 250, every=20)
        seconds = time.monotonic() - start
        yield 300
        now = look()
        save(f"{i}.png", now)
        t.panel.grab().save(str(OUT / f"{i}-panel.png"))
        state = t.request.state
        if state == "showing" and then:
            t.click(getattr(t.panel, then))
            yield from t.becomes("idle")
            yield t.idle()
        log(
            words,
            state=state,
            sign=round(sign, 2),
            seconds=round(seconds, 1),
            seen=round(float((np.abs(now - was).max(-1) > 12).mean()), 4),
            reads=t.reads(),
            layers=t.layers(),
            problems=t.problems,
        )

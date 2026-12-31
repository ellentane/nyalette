# SPDX-License-Identifier: GPL-3.0-or-later
"""When is the C++ library used, and when does it stay off?"""

import json
import os
import shutil
from pathlib import Path

from inside import OUT, log
from nyalette.flow import Flow, Until
from nyalette.helper import FOLDER, Helper

STATE = Path.home() / ".local/share/nyalette/state"


def run():
    part = os.environ["PART"]
    yield 300
    if part == "fits":
        h = Helper(FOLDER, STATE)
        log("fits", on=h.on, why=h.why, called=h.on and h.call("ny_settle", None, 0) == 0)
        log("no drawing yet", tiles=h.call("ny_squares"))
        h.finish()
        try:
            h.start("ny_squares")
        except RuntimeError as e:
            log("after the end", why=str(e), running=h.running)

        other = OUT / "other"
        shutil.copytree(FOLDER, other)
        about = json.loads((other / "nyalette-helper.json").read_text())
        about["krita_build"] = ("0" if about["krita_build"][0] != "0" else "1") + about["krita_build"][1:]
        (other / "nyalette-helper.json").write_text(json.dumps(about))
        h = Helper(other, STATE)
        log("another build", on=h.on, why=h.why)

        h = Helper(OUT / "nowhere", STATE)
        log("missing", on=h.on, why=h.why)
    if part == "crash":
        h = Helper(FOLDER, STATE)
        log("before", on=h.on)
        h.library.ny_shown = lambda *_: os._exit(139)
        h.call("ny_shown", None)
    if part == "after":
        h = Helper(FOLDER, STATE)
        log("next start", on=h.on, why=h.why)
        h.switch_on()
        log("switched on", on=h.on, why=h.why)
        h.call("ny_settle", None, 0)
    if part == "flow":
        yield from flow()


def flow():
    seen, failed = [], []

    def steps():
        seen.append("begin")
        yield 20
        seen.append((yield Until(lambda: len(seen) > 0, 1)))
        seen.append((yield Until(lambda: False, 0.1)))
        try:
            yield Until(lambda: 1 / 0)
        except ZeroDivisionError:
            seen.append("a wait can fail")
        raise ValueError("on purpose")

    def endless():
        try:
            while True:
                yield 10
        finally:
            seen.append("cleaned up")

    Flow(steps(), failed.append)
    yield 400
    f = Flow(endless(), failed.append)
    yield 50
    f.stop()
    yield 50
    log("flow", seen=seen, failed=[str(e) for e in failed])

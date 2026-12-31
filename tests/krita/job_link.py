# SPDX-License-Identifier: GPL-3.0-or-later
"""The line to the worker: a program of its own changes the hidden copy, breaks, and starts again."""

import os
from pathlib import Path

from inside import OUT, differences, kids, log, open_drawing, state, until
from nyalette import link as line
from nyalette.copies import Copies
from nyalette.helper import Helper
from nyalette.host import Host

REPO = Path(os.environ["NYALETTE_TESTS"]).parent


def worker(name="worker_echo.py"):
    return [str(REPO / ".venv/bin/python"), str(REPO / "tests/krita" / name)], str(REPO / "worker")


def alive(pid):
    return Path(f"/proc/{pid}").exists() and "zombie" not in Path(f"/proc/{pid}/status").read_text()


def run():
    helper = Helper()
    doc, _ = open_drawing(OUT / "drawing.ora")
    yield 500
    before = state(doc)
    copies = yield from Copies.make(helper, doc)
    said, broke, failed = [], [], []
    link = line.Link(start=worker, log=OUT / "log/worker.txt")
    host = None

    def hear(message):
        if message["what"] == "do":
            host.answer(link, message, failed.append)
        else:
            said.append(message)

    link.said.connect(hear)
    link.broke.connect(broke.append)

    def ask(do, **details):
        said.clear()
        link.send(do, **details)
        return until(lambda: said or broke, 15)

    link.send("noise")
    host = Host(helper, copies, link.folder)
    yield until(lambda: said, 15)
    log("noise", said=said, broke=broke)

    yield ask("start")
    log("start", said=said)

    yield ask("paint", value=90)
    names = [n.name() for n in kids(copies.work.rootNode())]
    pid = said[0].pop("pid")
    log("paint", said=said, names=names, left=[f.name for f in link.folder.iterdir()], failed=failed)

    yield ask("think")
    link.send("stop")
    yield until(lambda: len(said) > 1, 5)
    log("stop", said=said)

    yield ask("wrong")
    log("wrong", said=said, log="on purpose" in (OUT / "log/worker.txt").read_text())
    yield ask("unheard of")
    log("unknown", said=said)

    folder = link.folder
    yield ask("die")
    log("died", broke=broke, open=link.open, folder=folder.exists(), pid=alive(pid))
    broke.clear()
    link.send("noise")
    host.folder = link.folder
    said.clear()
    yield until(lambda: said, 15)
    log("next one", said=said, broke=broke)

    yield ask("paint", value=120)
    pid, folder = said[0]["pid"], link.folder
    link.close()
    log("closed", pid=alive(pid), folder=folder.exists(), broke=broke)

    link = line.Link(start=lambda: (["/nowhere/python"], ""), log=OUT / "log/worker.txt")
    link.broke.connect(broke.append)
    link.send("noise")
    yield until(lambda: broke, 5)
    log("missing", broke=broke, open=link.open)
    yield from copies.close()
    log("yours", differences=differences(before, state(doc)))

# SPDX-License-Identifier: GPL-3.0-or-later
"""A worker for the tests of the line between Krita and its worker. It needs no model."""

import os
import sys
import time

import numpy as np

from nyalette_worker.drawing import Drawing, Rect
from nyalette_worker.talk import Krita


def paint(krita, message):
    d = Drawing(krita)
    square = np.full((50, 60, 4), message["value"], np.uint8)
    d.put(d.add("From outside"), Rect(10, 20, 70, 70), square)
    krita.tell("done", picture=[int(v) for v in d.small()[30, 30]], pid=os.getpid())


def noise(krita, message):
    print("a library says something")
    os.system("echo and a program as well")
    krita.tell("done")


def think(krita, message):
    krita.tell("thinking")
    while True:
        time.sleep(0.02)
        krita.check()


def wrong(krita, message):
    raise ValueError("on purpose")


def die(krita, message):
    os._exit(3)


def start(krita, message):
    krita.tell("done", args=sys.argv[1:], path=os.environ["PATH"].split(":"))


Krita().serve({"start": start, "paint": paint, "noise": noise, "think": think, "wrong": wrong, "die": die})

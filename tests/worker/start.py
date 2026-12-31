# SPDX-License-Identifier: GPL-3.0-or-later
"""How the tests of the tools begin: with the test drawing, in which it is known what belongs to what."""

import numpy as np

import scene
from fake_krita import FakeKrita
from nyalette_worker.drawing import Drawing
from nyalette_worker.tools import Tools

BEE = [0.672, 0.165, 0.79, 0.325]
FLOWER = [0.21, 0.11, 0.565, 0.905]
THERE = [0.437, 0.405, 0.539, 0.555]  # the bee in the meadow


def start(eye, d=None):
    krita = FakeKrita(d or scene.read(scene.make("flower")))
    return krita, Tools(Drawing(krita), eye)


def shifted(rgba, x, y):
    """moves a layer by whole pixels; what leaves the picture is gone"""
    out = np.roll(rgba, (y, x), (0, 1))
    out[slice(0, y) if y >= 0 else slice(y, None)] = 0
    out[:, slice(0, x) if x >= 0 else slice(x, None)] = 0
    return out


def untouched(krita, but=()):
    """is every layer that was there as it was, with the exception of some?"""
    now = {x.id: x for x in krita.work.layers}
    but = [but] if isinstance(but, str) else but
    return all(
        (now[x.id].rgba == x.rgba).all() and now[x.id].name == x.name
        for x in krita.start.layers
        if x.name not in but
    )

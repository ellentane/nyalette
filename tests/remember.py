# SPDX-License-Identifier: GPL-3.0-or-later
"""What the models once said about a picture, for the tests of everything that comes after them. The same
picture, question, program and model always give the same answer. NYALETTE_TEST_FRESH=1 asks them anyway."""

import hashlib
import inspect
import os
from pathlib import Path

import numpy as np
import onnxruntime
import PIL

import scene
from nyalette_worker import fill as filling
from nyalette_worker import find
from nyalette_worker import models as list_of_models

FOLDER = scene.CACHE.parent / "answers"


def version(source):
    """changes with everything that could change an answer. source: the module or class that asks the model"""
    files = [Path(f).read_text() for f in (list_of_models.__file__, list_of_models.LIST)]
    known = onnxruntime.__version__, PIL.__version__, np.__version__, find.SIDE, find.MEAN, find.SPREAD
    text = "".join(map(str, [inspect.getsource(source), *files, *known]))
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def remembered(source, ask, *question):
    sha = hashlib.sha1()
    for x in question:
        x = np.ascontiguousarray(x)
        sha.update(f"{x.shape} {x.dtype} ".encode() + x.tobytes())
    file = FOLDER / f"{source.__name__}-{version(source)}" / f"{sha.hexdigest()}.npz"
    if file.exists() and not os.environ.get("NYALETTE_TEST_FRESH"):
        with np.load(file) as f:
            return f["answer"]
    answer = ask(*question)
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(f".{os.getpid()}.npz")
    np.savez_compressed(part, answer=answer)
    part.rename(file)
    return answer


class Eye:
    def __init__(self, real):
        self.real = real

    def look(self, rgb):
        """looking in advance saves time only with the real one"""

    def outlines(self, rgb, box):
        return remembered(find.Eye, self.real.outlines, rgb, np.asarray(box, float))


def fill(rgb, hole, front=None):
    return remembered(filling, filling.fill, rgb, hole, *(() if front is None else (front,)))

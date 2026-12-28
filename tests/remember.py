# SPDX-License-Identifier: GPL-3.0-or-later
"""What the models once said about a picture, for the tests of everything that comes after them. The same
picture, question, program and model always give the same answer. KRITER_TEST_FRESH=1 asks them anyway."""

import hashlib
import os
from pathlib import Path

import numpy as np
import onnxruntime
import PIL

import scene
from kriter_worker import fill as filling
from kriter_worker import find
from kriter_worker import models as list_of_models

FOLDER = scene.CACHE.parent / "answers"


def version(module):
    """changes with everything that could change an answer"""
    files = [module.__file__, list_of_models.__file__, list_of_models.LIST]
    known = f"{onnxruntime.__version__} {PIL.__version__} {np.__version__}".encode()
    return hashlib.sha1(b"".join(Path(f).read_bytes() for f in files) + known).hexdigest()[:10]


def remembered(module, ask, *question):
    sha = hashlib.sha1()
    for x in question:
        x = np.ascontiguousarray(x)
        sha.update(f"{x.shape} {x.dtype} ".encode() + x.tobytes())
    file = FOLDER / f"{module.__name__}-{version(module)}" / f"{sha.hexdigest()}.npz"
    if file.exists() and not os.environ.get("KRITER_TEST_FRESH"):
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

    def outline(self, rgb, box):
        return remembered(find, self.real.outline, rgb, np.asarray(box, float))


def fill(rgb, hole):
    return remembered(filling, filling.fill, rgb, hole)

# SPDX-License-Identifier: GPL-3.0-or-later
"""What the programs that Kriter is made of would tell others about you."""

import os
import subprocess
import sys

from kriter_worker import models

LOAD = "from kriter_worker import models; models.start('depth-anything-v2-small', 'model_fp16.onnx')"


def alone(home, **more):
    """the environment of somebody who hasn't switched anything off"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ORT_", "XDG_"))}
    return env | {"HOME": str(home), "PYTHONPATH": os.pathsep.join(sys.path)} | more


def test_onnxruntime_reports_nothing(tmp_path):
    """as it comes, it tells Microsoft where its Python lies, so your name, and what computer you have. The
    number that it gives your computer for that lands in the home folder, before anything is sent"""
    env = alone(tmp_path, KRITER_MODELS=str(models.folder()))
    subprocess.run([sys.executable, "-c", LOAD], env=env, check=True)
    assert [str(f) for f in tmp_path.rglob("*")] == []

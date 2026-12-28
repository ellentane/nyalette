# SPDX-License-Identifier: GPL-3.0-or-later
import os

import kriter_worker  # noqa: F401 it has to come before numpy
import scene

os.environ.setdefault("KRITER_MODELS", str(scene.CACHE.parent / "models"))

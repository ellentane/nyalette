# SPDX-License-Identifier: GPL-3.0-or-later
import os

import scene

os.environ.setdefault("KRITER_MODELS", str(scene.CACHE.parent / "models"))

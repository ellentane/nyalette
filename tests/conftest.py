# SPDX-License-Identifier: GPL-3.0-or-later
import os

import pytest

import scene

os.environ.setdefault("KRITER_MODELS", str(scene.CACHE.parent / "models"))


@pytest.fixture(scope="session")
def eye():
    """the real model; its files are fetched once"""
    from kriter_worker import find, models

    models.fetch()
    return find.Eye()

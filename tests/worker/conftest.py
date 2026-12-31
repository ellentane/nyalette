# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

import remember
from nyalette_worker import find, models, tools


@pytest.fixture(scope="session")
def real_eye():
    """the real model; its files are fetched once"""
    models.fetch()
    return find.Eye()


@pytest.fixture(scope="session")
def eye(real_eye):
    """answers from memory if it has seen the same picture before"""
    return remember.Eye(real_eye)


@pytest.fixture(autouse=True)
def quick_fill(monkeypatch):
    """the same for what is painted into holes"""
    monkeypatch.setattr(tools, "fill", remember.fill)

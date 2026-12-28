# SPDX-License-Identifier: GPL-3.0-or-later
"""How the models get onto this computer. Whether they are any good is for the tests that use them."""

import hashlib
import os

import pytest

from kriter_worker import models


@pytest.fixture
def there(tmp_path, monkeypatch):
    """a place from which two small models can be fetched"""
    there = tmp_path / "there"
    there.mkdir()
    wanted = {"eye": {"a": b"looks", "b": b"b" * 2_000_000}, "brush": {"c": b"c" * 5_000_000}}
    about = {}
    for model, files in wanted.items():
        for name, data in files.items():
            (there / name).write_bytes(data)
        about[model] = {
            name: {
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "url": (there / name).as_uri(),
            }
            for name, data in files.items()
        }
    monkeypatch.setattr(models, "wanted", lambda: about)
    monkeypatch.setenv("KRITER_MODELS", str(tmp_path / "here"))
    return there


def test_only_what_is_missing_is_fetched(there, capsys):
    models.fetch()
    assert capsys.readouterr().out == "Fetching eye, 2 MB\nFetching brush, 5 MB\n"
    models.fetch()
    assert capsys.readouterr().out == ""
    models.path("brush", "c").write_bytes(b"half of it")
    models.fetch()
    assert capsys.readouterr().out == "Fetching brush, 5 MB\n"
    assert models.path("brush", "c").read_bytes() == b"c" * 5_000_000


def test_a_wrong_file_is_thrown_away(there):
    (there / "a").write_bytes(b"other")
    with pytest.raises(OSError, match="not the file that it should be"):
        models.fetch()
    assert os.listdir(models.folder() / "eye") == []

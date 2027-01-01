# SPDX-License-Identifier: GPL-3.0-or-later
"""How the models get onto this computer. Whether they are any good is for the tests that use them."""

import errno
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from nyalette_worker import models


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
    monkeypatch.setenv("NYALETTE_MODELS", str(tmp_path / "here"))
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


def test_when_several_ask_at_a_time_one_fetches_for_all(there, capsys):
    with ThreadPoolExecutor(8) as pool:
        for asked in [pool.submit(models.fetch) for _ in range(8)]:
            asked.result()
    assert capsys.readouterr().out == "Fetching eye, 2 MB\nFetching brush, 5 MB\n"
    assert models.path("brush", "c").read_bytes() == b"c" * 5_000_000


def test_a_damaged_one_is_fetched_again(there, capsys):
    models.fetch()
    models.path("brush", "c").write_bytes(b"d" * 5_000_000)
    capsys.readouterr()
    models.fetch()
    assert capsys.readouterr().out == "Fetching brush, 5 MB\n"
    assert models.path("brush", "c").read_bytes() == b"c" * 5_000_000


def test_what_an_older_nyalette_has_is_not_fetched_again(there, monkeypatch, tmp_path, capsys):
    """and it stays with the older one as it was"""
    models.fetch()
    old = tmp_path / "here"
    (old / "eye/a").write_bytes(b"wrong")
    (old / "not used any more").mkdir()
    (old / "not used any more/x").write_bytes(b"x")
    monkeypatch.setenv("NYALETTE_MODELS", str(tmp_path / "new"))
    capsys.readouterr()
    models.fetch(old)
    assert capsys.readouterr().out == "Fetching eye, 0 MB\n"
    files = {str(f.relative_to(tmp_path / "new")): f.read_bytes() for f in (tmp_path / "new").glob("*/*")}
    assert files == {"eye/a": b"looks", "eye/b": b"b" * 2_000_000, "brush/c": b"c" * 5_000_000}
    assert (old / "eye/a").read_bytes() == b"wrong"


def test_an_older_nyalette_can_be_on_another_disk(there, monkeypatch, tmp_path, capsys):
    models.fetch()

    def another_disk(self, to):
        raise OSError(errno.EXDEV, "another disk")

    monkeypatch.setattr(Path, "hardlink_to", another_disk)
    monkeypatch.setenv("NYALETTE_MODELS", str(tmp_path / "new"))
    capsys.readouterr()
    models.fetch(tmp_path / "here")
    assert capsys.readouterr().out == ""
    assert sorted(f.name for f in (tmp_path / "new").glob("*/*")) == ["a", "b", "c"]


def test_a_wrong_file_is_thrown_away(there):
    (there / "a").write_bytes(b"other")
    with pytest.raises(OSError, match="not the file that it should be"):
        models.fetch()
    assert os.listdir(models.folder() / "eye") == []

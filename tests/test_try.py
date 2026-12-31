# SPDX-License-Identifier: GPL-3.0-or-later
"""What try.py does with files, without starting Krita: it may only read yours, and nothing that somebody has
saved in the trial may get lost."""

import importlib
import os
from pathlib import Path

import pytest

import install
import sandbox


@pytest.fixture
def trial(monkeypatch, tmp_path):
    """try.py for somebody with settings and brushes"""
    monkeypatch.syspath_prepend(sandbox.REPO)
    you = tmp_path / "you"
    monkeypatch.setattr(install, "SHARE", you / ".local/share")
    monkeypatch.setattr(install, "KRITARC", you / ".config/kritarc")
    write(you / ".config/kritarc", "sessionOnStartup=2\n\n[python]\nenable_other=true\n\n[Yours]\na=1\n")
    module = importlib.import_module("try")
    monkeypatch.setattr(module, "YOURS", you)
    return module


def write(file, text="something of yours"):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def files(folder):
    found = (f for f in Path(folder).rglob("*") if f.is_file())
    return {str(f.relative_to(folder)): f.read_bytes().decode(errors="replace") for f in found}


def test_the_first_time_it_gets_what_it_needs(trial, monkeypatch, tmp_path):
    """in there is no network, and a Nyalette without its models can't find anything in a drawing"""
    done, fitting = [], [False, True]
    monkeypatch.setattr(sandbox, "HELPER", tmp_path / "helper")
    monkeypatch.setattr(sandbox, "MODELS", tmp_path / "models")
    monkeypatch.setattr(trial.build, "fits", lambda folder: fitting.pop(0))
    monkeypatch.setattr(trial.build, "build", lambda folder: done.append(folder.name))
    monkeypatch.setattr(trial.models, "fetch", lambda: done.append(trial.models.folder().name))
    monkeypatch.setenv("NYALETTE_MODELS", "somewhere else")
    trial.prepare()
    assert done == ["helper", "models"]
    trial.prepare()
    assert done == ["helper", "models", "models"], "the models are only looked at again"


def test_it_needs_one_program_more(monkeypatch):
    """the one that closes its Krita off from everything else"""
    monkeypatch.setattr(install.shutil, "which", lambda name: name not in ("uv", "bwrap"))
    assert install.problem().endswith("sudo pacman -S --needed uv")
    assert install.problem({"bwrap": "bubblewrap"}).endswith("sudo pacman -S --needed uv bubblewrap")


@pytest.mark.parametrize("linked", ["", "pykrita", "sessions", "brushes"])
def test_it_only_reads_your_folders(trial, tmp_path, linked):
    """many people keep them elsewhere and only have links in their home folder"""
    real, usual = tmp_path / "elsewhere", install.SHARE / "krita"
    for name in ("pykrita/other/__init__.py", "sessions/drawings.ksn", "brushes/mine.gbr"):
        write((real if not linked or name.startswith(linked) else usual) / name)
    link = usual / linked
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(real / linked)
    before = files(tmp_path)
    home = tmp_path / "trial"
    home.mkdir()
    trial.furnish(home, driver=False)
    there = home / ".local/share/krita"
    assert sorted(os.listdir(there / "pykrita")) == ["nyalette", "nyalette.desktop"]
    assert not (there / "sessions").exists() and (there / "brushes/mine.gbr").exists()
    assert {f: x for f, x in files(tmp_path).items() if not f.startswith("trial/")} == before


def test_brushes_in_a_folder_of_your_choice(trial, tmp_path):
    write(tmp_path / "chosen/brushes/mine.gbr")
    rc = install.KRITARC.read_text()
    install.KRITARC.write_bytes(f"ResourceDirectory={tmp_path}/chosen\n{rc}".encode() + b"b=\xff\n")
    home = tmp_path / "trial"
    home.mkdir()
    trial.furnish(home, driver=False)
    assert (home / ".local/share/krita/brushes/mine.gbr").exists()
    now = (home / ".config/kritarc").read_bytes()
    assert now.split() == [b"[Yours]", b"a=1", b"b=\xff", b"[python]", b"enable_nyalette=true"]


@pytest.fixture
def ended(trial, tmp_path):
    """a session that has just ended: its home folder and the one for what is left of it"""
    home, out = tmp_path / "trial", tmp_path / "kept"
    write(out / "flower.ora", "saved where it was opened")
    write(home / "lock", "")
    (home / "out").symlink_to(out)
    write(home / ".local/share/nyalette/log/requests.jsonl", "{}")
    write(home / ".local/share/nyalette/safety/flower 2026-12-29 12.00.00.kra", "a safety copy")
    write(home / ".krita-12-1-autosave.kra", "never saved")
    write(home / "new.kra", "in the home folder")
    write(home / "flower.ora", "in the home folder, too")
    write(home / "Pictures/cats/new.kra", "in a folder that was made for it")
    return home, out


SAVED = {
    "flower.ora": "saved where it was opened",
    "flower (2).ora": "in the home folder, too",
    "new.kra": "in the home folder",
    "Pictures/cats/new.kra": "in a folder that was made for it",
    "requests.jsonl": "{}",
}


def test_what_you_save_is_in_the_folder_that_it_names(trial, ended):
    home, out = ended
    trial.tidy(home, out, crashed=False)
    assert files(out) == SAVED and not home.exists()


def test_after_a_crash_there_is_more_to_bring(trial, ended):
    home, out = ended
    trial.tidy(home, out, crashed=True)
    more = {
        "krita-12-1-autosave.kra": "never saved",
        "safety copies/flower 2026-12-29 12.00.00.kra": "a safety copy",
    }
    assert files(out) == SAVED | more


def test_the_folder_of_a_session_that_was_cut_off_is_gone(trial, ended, monkeypatch, tmp_path):
    home, out = ended
    monkeypatch.setattr(sandbox, "CACHE", tmp_path / "tests")
    sandbox.CACHE.mkdir()
    home.rename(sandbox.CACHE / "try-1")
    (out / "flower.ora").unlink()
    out.rmdir()
    trial.tidy_up()
    assert (out / "Pictures/cats/new.kra").exists() and not os.listdir(sandbox.CACHE)

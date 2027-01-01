# SPDX-License-Identifier: GPL-3.0-or-later
"""install.py in a throwaway home folder without a network. Only what would come from there is replaced by
stand-ins, which lie in tests/install."""

import errno
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

import build
import install
import sandbox
import scene
from fake_model import FakeModel
from nyalette_worker import models
from relay import Relay
from script import plan
from test_build import pack

STAND_INS, REPO = sandbox.REPO / "tests/install", sandbox.REPO
# the test driver takes the part of another plugin that you use
SETTINGS = (
    sandbox.KRITARC.replace("enable_nyalette=true\n", "").encode() + b"[Yours]\nname=\xff\xfe\nlast=1\n"
)
HERE, THERE = f"python3 {REPO}/install.py", "python3 /home/test/.local/share/nyalette/source/install.py"


class Home:
    def __init__(self, folder):
        self.folder, self.data = folder, folder / ".local/share/nyalette"
        self.plugins, self.kritarc = folder / ".local/share/krita/pykrita", folder / ".config/kritarc"

    def run(self, script, **env):
        """a line in a terminal"""
        out = self.folder / "out"
        out.mkdir(exist_ok=True)
        path = f"{STAND_INS}:{REPO}/tests/bin:/usr/bin:/bin"
        env = {"PATH": path, "REPO": REPO, "BUILT": "/home/built.so"} | env
        also = [(sandbox.HELPER / "nyalette-helper.so", "/home/built.so")]
        cmd = sandbox.command(self.folder, out, env, also=also, models=False)
        return subprocess.run([*cmd, "bash", "-c", script], capture_output=True, text=True)

    def files(self):
        """all of them, except the ones that belong to this test"""
        found = {}
        for f in sorted(self.folder.rglob("*")):
            name = str(f.relative_to(self.folder))
            if f.is_file() and name.split("/")[0] not in ("out", "uv.txt", "cmake.txt"):
                found[name] = hashlib.sha1(f.read_bytes()).hexdigest()
        return found


@pytest.fixture
def home():
    """of somebody who uses Krita, but not Nyalette"""
    sandbox.CACHE.mkdir(parents=True, exist_ok=True)
    h = Home(Path(tempfile.mkdtemp(prefix="home-", dir=sandbox.CACHE)))
    h.plugins.parent.parent.mkdir(parents=True)
    subprocess.run(["cp", "-r", "--reflink=auto", sandbox.template(), h.plugins.parent], check=True)
    h.plugins.mkdir()
    sandbox.add_driver(h.folder)
    h.kritarc.parent.mkdir()
    h.kritarc.write_bytes(SETTINGS)
    yield h
    shutil.rmtree(h.folder)


@pytest.fixture
def downloaded(home):
    """what comes from the network is there already, except for Python and its packages"""
    headers = home.folder / f".cache/nyalette/krita-{build.krita_version()}"
    headers.mkdir(parents=True)
    for name in build.PACKAGES:
        pack(headers, name)
    models.fetch()
    home.data.mkdir()
    subprocess.run(["cp", "-rl", sandbox.MODELS, home.data / "models"], check=True)
    return home


def test_in_and_out_again(downloaded):
    home = downloaded
    before = {f: x for f, x in home.files().items() if "/nyalette/" not in f}
    r = home.run(HERE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Nyalette is in your Krita" in r.stdout
    assert (home.plugins / "nyalette/panel.py").exists() and (home.plugins / "nyalette.desktop").exists()
    assert build.fits(home.data / "helper")
    assert home.kritarc.read_bytes() == SETTINGS.replace(b"[python]\n", b"[python]\nenable_nyalette=true\n")
    assert not (home.data / "new").exists() and not (home.data / "old").exists()
    assert home.data.stat().st_mode & 0o777 == 0o700, "others could look at your drawings in there"
    assert not list(home.folder.rglob(".local/share/[kn]*/**/__pycache__"))

    (home.data / "safety").mkdir()
    (home.data / "safety/cat 2026-12-28 12.00.00.kra").write_text("a drawing")
    r = home.run(f"cd / && {THERE} --remove")  # the folder that it came from isn't needed for that
    assert r.returncode == 0, r.stdout + r.stderr
    assert "/home/test/.local/share/nyalette/safety" in r.stdout
    after = home.files()
    assert after.pop(".local/share/nyalette/safety/cat 2026-12-28 12.00.00.kra")
    assert after == before


def test_an_update_keeps_what_is_yours(downloaded):
    home = downloaded
    assert home.run(HERE).returncode == 0
    yours = {"settings.json": '{"effort": "high"}', "log/requests.jsonl": "{}\n", "safety/a.kra": "a drawing"}
    for name, text in yours.items():
        (home.data / name).parent.mkdir(exist_ok=True)
        (home.data / name).write_text(text)
    (home.data / "models/unused").mkdir()
    for old in ("models/unused", "worker", "source", "../krita/pykrita/nyalette"):
        (home.data / old / "old.py").write_text("raise Exception('from an older Nyalette')")
    r = home.run(f"cd / && {THERE}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not list(home.folder.rglob("old.py"))
    assert {name: (home.data / name).read_text() for name in yours} == yours
    assert home.kritarc.read_text(errors="replace").count("enable_nyalette=true") == 1
    assert (home.folder / "cmake.txt").read_text().count("--build") == 1, "the helper still fits"


def kriter(home):
    """what version 1.1 has left behind, when it was still called Kriter"""
    data = home.data.with_name("kriter")
    home.data.rename(data)  # the models
    (home.plugins / "kriter").mkdir()
    (home.plugins / "kriter/__init__.py").write_text("raise Exception('from Kriter')")
    (home.plugins / "kriter.desktop").write_text("[Desktop Entry]")
    home.kritarc.write_bytes(SETTINGS.replace(b"[python]\n", b"[python]\nenable_kriter=true\n"))
    yours = {"settings.json": '{"effort": "high"}', "private.json": '[\n "/home/test/me.png"\n]\n'}
    yours |= {"log/requests.jsonl": "{}\n", "safety/a.kra": "a drawing"}
    for name, text in yours.items() | {("source/install.py", ""), ("worker/x.py", ""), ("env/x", "")}:
        (data / name).parent.mkdir(exist_ok=True)
        (data / name).write_text(text)
    return data, yours


def test_it_takes_over_from_kriter(downloaded):
    home = downloaded
    data, yours = kriter(home)
    r = home.run(HERE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert {name: (home.data / name).read_text() for name in yours} == yours
    assert "Fetching" not in r.stdout, "the models were there"
    assert not data.exists() and not list(home.plugins.glob("kriter*"))
    assert home.kritarc.read_bytes() == SETTINGS.replace(b"[python]\n", b"[python]\nenable_nyalette=true\n")


def test_what_you_have_told_nyalette_counts_more(downloaded):
    home = downloaded
    data, _ = kriter(home)
    (data / "safety/b.kra").write_text("an older drawing with the same name")
    newer = {"settings.json": "{}", "private.json": '["/home/test/you.png"]', "safety/b.kra": "a drawing"}
    for name, text in newer.items():
        (home.data / name).parent.mkdir(parents=True, exist_ok=True)
        (home.data / name).write_text(text)
    r = home.run(HERE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (home.data / "settings.json").read_text() == "{}"
    assert json.loads((home.data / "private.json").read_text()) == ["/home/test/me.png", "/home/test/you.png"]
    assert sorted(f.name for f in (home.data / "safety").iterdir()) == ["a.kra", "b.kra"]
    assert (home.data / "safety/b.kra").read_text() == "a drawing"
    assert [f.name for f in data.rglob("*")] == ["safety", "b.kra"], "no safety copy gets lost"


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """Kriter's and Nyalette's, and an installation without everything that takes long"""
    old, new = tmp_path / "share/kriter", tmp_path / "share/nyalette"
    for name, where in {"SHARE": old.parent, "DATA": new, "OLD": old}.items():
        monkeypatch.setattr(install, name, where)
    monkeypatch.setattr(install, "KRITARC", tmp_path / "kritarc")
    monkeypatch.setattr(install.build, "CACHE", tmp_path / "cache/nyalette")
    monkeypatch.setattr(install, "wait_until_closed", lambda why: None)
    monkeypatch.setattr(install.signal, "signal", lambda *how: None)

    def prepare(there):
        for name in install.PLUGIN:
            (there / "source" / name).mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(install, "prepare", prepare)
    (old / "log").mkdir(parents=True)
    (old / "safety").mkdir()
    for name, text in YOURS.items():
        (old / name).write_text(text)
    return old, new


YOURS = {"settings.json": '{"effort": "high"}', "private.json": '[\n "/home/test/me.png"\n]\n'}
YOURS |= {"log/requests.jsonl": "{}\n", "log/worker.txt": "it began", "safety/a.kra": "a drawing"}


def there(folder):
    return {name: (folder / name).read_text() for name in YOURS if (folder / name).exists()}


@pytest.mark.parametrize("link", ["kriter", "nyalette"])
def test_both_folders_can_be_the_same(folders, link):
    """because you have made one of them a link to the other"""
    old, new = folders
    if link == "kriter":
        old.rename(new)
        old.symlink_to(new)
    else:
        new.symlink_to(old)
    install.install()
    assert there(new) == YOURS
    assert (new / "source").exists() and not (link == "kriter" and old.is_symlink())


@pytest.mark.parametrize("name", ["settings.json", "log", "safety/a.kra"])
def test_a_full_disk_while_it_takes_over(folders, monkeypatch, name):
    """what was written by then is no reason to think that it is all there"""
    old, new = folders
    rename = Path.rename

    def another_disk(self, to):
        if old / "safety" in self.parents:
            raise OSError(errno.EXDEV, "another disk")
        return rename(self, to)

    def full(how):
        def copy(what, to):
            if what != old / name:
                return how(what, to)
            if what.is_dir():
                to.mkdir()
                to /= "worker.txt"
            to.write_text("it b")
            raise OSError(errno.ENOSPC, "no space left")

        return copy

    monkeypatch.setattr(Path, "rename", another_disk)
    with monkeypatch.context() as m:
        m.setattr(install, "copy", full(install.copy))
        m.setattr(shutil, "copy2", full(shutil.copy2))
        with pytest.raises(OSError, match="no space left"):
            install.install()
    assert there(old).keys() | there(new).keys() == YOURS.keys()
    install.install()
    assert there(new) == YOURS and not old.exists()
    assert not list(new.rglob("*.new"))


def test_who_was_told_last(folders, monkeypatch):
    """the first try fails, you go on with Kriter and change something, and try again"""
    old, new = folders
    with monkeypatch.context() as m:
        m.setattr(install, "switch", lambda on: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            install.install()
    later = time.time() + 5
    (old / "settings.json").write_text('{"effort": "low"}')
    os.utime(old / "settings.json", (later, later))
    install.install()
    assert (new / "settings.json").read_text() == '{"effort": "low"}'


def test_a_list_that_nobody_can_read(folders, capsys):
    """the drawings on it are private no more, so at least you have to know"""
    old, new = folders
    (old / "private.json").write_text('["/home/test/me.png",]')
    install.install()
    assert (new / "private-kriter.json").read_text() == '["/home/test/me.png",]'
    assert str(new / "private-kriter.json") in capsys.readouterr().out


def test_kriter_can_be_removed_too(downloaded):
    """whoever has fetched the new version, but not installed it, may want to be rid of the old one"""
    home = downloaded
    data, _ = kriter(home)
    r = home.run(f"{HERE} --remove")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "/home/test/.local/share/kriter/safety" in r.stdout and not home.data.exists()
    assert [f.name for f in data.rglob("*")] == ["safety", "a.kra"] and not list(home.plugins.glob("kriter*"))
    assert home.kritarc.read_bytes() == SETTINGS


def test_krita_has_to_be_closed_only_at_the_end(downloaded):
    home = downloaded
    r = home.run(
        f"cp /usr/bin/sleep krita; ./krita 6 & {HERE} > said.txt; echo $? >> said.txt; "
        '[ -z "$(jobs -r)" ] && echo closed >> said.txt'
    )
    said = (home.folder / "said.txt").read_text()
    assert said.index("Setting up Nyalette's own Python") < said.index("Please close Krita")
    assert said.endswith("0\nclosed\n"), said + r.stderr


@pytest.mark.parametrize("trouble", ["cmake", "uv", "models", "ctrl+c"])
def test_an_update_that_fails_changes_nothing(downloaded, trouble):
    """the older Nyalette goes on working, even in a Krita that is open"""
    home = downloaded
    assert home.run(HERE).returncode == 0
    newer = home.folder / "newer"
    shutil.copytree(home.data / "source", newer)
    with open(newer / "helper/keep.cpp", "a") as f:
        f.write("\n")
    if trouble == "models":
        file = newer / "worker/nyalette_worker/models.json"
        wanted = json.loads(file.read_text())
        next(iter(next(iter(wanted.values()))["files"].values()))["sha256"] = "another"
        file.write_text(json.dumps(wanted))

    def now():
        return {f: x for f, x in home.files().items() if "/nyalette/new/" not in f}

    before, run = now(), "python3 newer/install.py"
    if trouble == "ctrl+c":
        run = f"cp /usr/bin/sleep krita; ./krita 9 & timeout -s INT 6 {run}; code=$?; kill %1; rm krita; "
        run += "exit $code"
    r = home.run(run, BROKEN=trouble)
    assert r.returncode == (124 if trouble == "ctrl+c" else 1), r.stdout + r.stderr
    assert ("Your Krita is as it was" if trouble == "ctrl+c" else "That didn't work") in r.stderr
    assert "Traceback" not in r.stderr, r.stderr
    assert now() == before
    if trouble != "models":
        r = home.run("python3 newer/install.py")
        assert r.returncode == 0, r.stdout + r.stderr
        assert build.fits(home.data / "helper") is False and not (home.data / "new").exists()


def test_two_at_once(downloaded):
    home = downloaded
    one = f"{HERE} > one.txt 2>&1"
    r = home.run(f"{one} & sleep 0.5; {HERE} > two.txt 2>&1; echo $?; wait $!; echo $?", SLOW="2")
    said = [(home.folder / f"{x}.txt").read_text() for x in ("one", "two")]
    assert r.stdout == "0\n0\n", said
    assert "is already" not in said[0] and "is already" in said[1]
    assert build.fits(home.data / "helper") and not (home.data / "new").exists()
    assert (home.folder / "cmake.txt").read_text().count("--build") == 1, (
        "the second one has nothing to build"
    )


def test_removed_while_the_helper_is_built_again(downloaded):
    """the panel can start that, and it goes on when Krita is closed"""
    home = downloaded
    assert home.run(HERE).returncode == 0
    (home.data / "helper/nyalette-helper.json").write_text("{}")
    data = "/home/test/.local/share/nyalette"
    again = f"{data}/env/bin/python {data}/source/helper/build.py {data}/helper > built.txt 2>&1"
    r = home.run(f"{again} & sleep 0.5; {THERE} --remove; echo $?; wait $!; echo $?", SLOW="2")
    assert r.stdout.endswith("Nyalette is gone.\n0\n0\n"), r.stdout + r.stderr
    assert not home.data.exists(), sorted(home.data.rglob("*"))


@pytest.mark.parametrize("trouble", ["cmake", "uv"])
def test_what_goes_wrong_changes_nothing(downloaded, trouble):
    home = downloaded
    before = {f: x for f, x in home.files().items() if "/nyalette/" not in f}
    r = home.run(HERE, BROKEN=trouble)
    assert r.returncode == 1 and "That didn't work" in r.stderr and "Traceback" not in r.stderr
    assert {f: x for f, x in home.files().items() if "/nyalette/" not in f} == before
    r = home.run(HERE)
    assert r.returncode == 0, r.stdout + r.stderr


def test_it_says_what_is_missing(home):
    before = home.files()
    few = "mkdir few && for x in python3 bash env dbus-run-session git c++; do ln -s /usr/bin/$x few; done; "
    r = home.run(f"{few} PATH=$HOME/few {HERE}")
    assert r.returncode == 1 and r.stderr.endswith("sudo pacman -S --needed cmake uv\n"), r.stderr
    shutil.rmtree(home.folder / "few")
    assert home.files() == before


@pytest.mark.parametrize(("there", "says"), [(True, install.GEMINI), (False, install.NO_PICTURES)])
def test_it_says_who_gets_your_words(monkeypatch, capsys, there, says):
    for name in ("problem", "install", "nobody_thinks"):
        monkeypatch.setattr(install, name, lambda: "")
    monkeypatch.setattr(install, "gemini", lambda: there)
    monkeypatch.setattr("sys.argv", ["install.py"])
    install.main()
    assert says in capsys.readouterr().out


def test_an_installed_nyalette_works(downloaded, tmp_path):
    home = downloaded
    assert home.run(HERE).returncode == 0
    bee = {"what": "the bee", "box": [0.672, 0.165, 0.79, 0.325], "places": [{"by": [0.1, 0.5]}]}
    model = FakeModel([plan("I copied the bee.", ("copy", bee))])
    (tmp_path / "codex").mkdir()
    (tmp_path / "codex/config.toml").write_text(model.settings())
    asks = json.dumps([["copy the bee", "keep"]])
    with Relay(home.folder, env={"CODEX_HOME": str(tmp_path / "codex")}):
        r = sandbox.krita(
            REPO / "tests/krita/job_whole.py",
            tmp_path / "whole",
            drawing=scene.make("flower"),
            keep_home=home.folder,
            installed=True,
            env={"REQUESTS": asks, "WORKER": "installed"},
        )
    assert r.ok, f"{r.why}\n{r.tail()}"
    [start], [copy] = [[x for x in r.rows if x["what"] == what] for what in ("start", "copy the bee")]
    assert start == {"what": "start", "helper": ""}
    assert copy["problems"] == [] and copy["layers"][-1] == "Copy of bee"
    r = home.run(f"{THERE} --remove")
    assert r.returncode == 0 and not (home.plugins / "nyalette").exists()
    assert (home.data / "safety").exists() and [f.name for f in home.data.iterdir()] == ["safety"]


@pytest.mark.parametrize(
    "before, on, off",
    [
        ("", "[python]\nenable_nyalette=true\n", ""),
        ("[a]\nx=1\n", "[a]\nx=1\n\n[python]\nenable_nyalette=true\n", "[a]\nx=1\n"),
        ("[a]\nx=1", "[a]\nx=1\n\n[python]\nenable_nyalette=true\n", "[a]\nx=1"),
        ("[a]\nx=1\n[python]\n", "[a]\nx=1\n[python]\nenable_nyalette=true\n", "[a]\nx=1\n"),
        (
            "[python]\nenable_a=true\n\n[z]\nenable_nyalette=no\n",
            "[python]\nenable_nyalette=true\nenable_a=true\n\n[z]\nenable_nyalette=no\n",
            "[python]\nenable_a=true\n\n[z]\nenable_nyalette=no\n",
        ),
        (
            "[a]\nx=1\n\n[python]\nenable_nyalette=false\n\n[z]\ny=2\n",
            "[a]\nx=1\n\n[python]\nenable_nyalette=true\n\n[z]\ny=2\n",
            "[a]\nx=1\n\n[z]\ny=2\n",
        ),
    ],
)
def test_the_settings_of_krita(before, on, off):
    rows = before.split("\n") if before else []
    assert "\n".join(install.switched(rows, True)) == on
    assert "\n".join(install.switched(rows, False)) == off


def test_where_your_settings_and_plugins_are(tmp_path, monkeypatch):
    real, link = tmp_path / "dotfiles/kritarc", tmp_path / "kritarc"
    real.parent.mkdir()
    real.write_text(f"ResourceDirectory={tmp_path}/brushes\n\n[python]\nenable_a=true\n")
    real.chmod(0o600)
    link.symlink_to(real)
    monkeypatch.setattr(install, "KRITARC", link)
    assert install.plugins() == tmp_path / "brushes/pykrita"
    install.switch(True)
    assert link.is_symlink() and "enable_nyalette=true" in real.read_text()
    assert real.stat().st_mode & 0o777 == 0o600
    assert os.listdir(real.parent) == ["kritarc"]

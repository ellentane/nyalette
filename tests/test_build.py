# SPDX-License-Identifier: GPL-3.0-or-later
"""When the helper is built, and from what. Whether it works is for the tests inside Krita."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import build

STAND_INS = Path(__file__).parent / "install"
PARTS = {"boost": "boost/version.hpp", "eigen": "eigen3/Eigen/Core"}


def pack(to, name):
    """a package with one header in it"""
    header = to / "unpacked" / name / "usr/include" / PARTS[name]
    header.parent.mkdir(parents=True)
    header.write_text("// for the test\n")
    subprocess.run(["bsdtar", "--zstd", "-cf", to / name, "-C", to / "unpacked" / name, "usr"], check=True)
    shutil.rmtree(to / "unpacked")


def krita(to, version):
    """a repository like Krita's own"""
    for file in ("libs/image/kis_image.h", "libs/image/kis_image.cpp", "krita/main.cc"):
        (to / file).parent.mkdir(parents=True, exist_ok=True)
        (to / file).write_text(file)
    settings = {"user.name": "x", "user.email": "x", "tag.gpgSign": "false", "commit.gpgSign": "false"}
    settings |= {"uploadpack.allowFilter": "true", "uploadpack.allowAnySHA1InWant": "true"}
    git = ["git", "-C", to]
    subprocess.run([*git, "init", "-q"], check=True)
    for name, value in settings.items():
        subprocess.run([*git, "config", name, value], check=True)
    for what in (["add", "."], ["commit", "-qm", "all"], ["tag", "-am", "a version", f"v{version}"]):
        subprocess.run([*git, *what], check=True)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    """a computer of its own, with copies of the sources and a stand-in for cmake. Nothing is fetched yet"""
    here, there = tmp_path / "helper", tmp_path / "there"
    shutil.copytree(build.HERE, here, ignore=shutil.ignore_patterns("__pycache__"))
    krita(there / "krita", build.krita_version())
    packages = {}
    for name, about in build.PACKAGES.items():
        pack(there, name)
        sha = hashlib.sha256((there / name).read_bytes()).hexdigest()
        packages[name] = {**about, "address": (there / name).as_uri(), "sha256": sha}
    (tmp_path / "built").write_text("the library")
    monkeypatch.setattr(build, "HERE", here)
    monkeypatch.setattr(build, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(build, "SOURCE", (there / "krita").as_uri())
    monkeypatch.setattr(build, "PACKAGES", packages)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", f"{STAND_INS}:{os.environ['PATH']}")
    monkeypatch.setenv("BUILT", str(tmp_path / "built"))
    return tmp_path / "cache"


def test_it_is_built_only_when_it_has_to(cache, tmp_path, monkeypatch):
    out = tmp_path / "out"
    assert not build.fits(out)
    build.build(out)
    assert build.fits(out)
    assert (out / "nyalette-helper.so").read_text() == "the library"
    assert json.loads((out / "nyalette-helper.json").read_text())["krita"] == build.krita_version()
    assert sorted(os.listdir(out)) == ["nyalette-helper.json", "nyalette-helper.so"]

    source = build.HERE / "keep.cpp"
    was = source.read_text()
    source.write_text(was + "\n")
    assert not build.fits(out), "it was built from something else"
    source.write_text(was)
    assert build.fits(out)
    with monkeypatch.context() as m:
        m.setattr(build, "build_number", lambda _: "another Krita")
        assert not build.fits(out)
    (out / "nyalette-helper.so").write_text("the lib")
    assert not build.fits(out), "it is damaged"
    (out / "nyalette-helper.so").unlink()
    assert not build.fits(out)


def test_krita_is_updated_while_it_is_built(cache, tmp_path, monkeypatch):
    out = tmp_path / "out"
    build.build(out)
    was, numbers = {f.name: f.read_bytes() for f in out.iterdir()}, iter(["one Krita", "the next one"])
    monkeypatch.setattr(build, "build_number", lambda _: next(numbers))
    with pytest.raises(OSError, match="Krita was updated"):
        build.build(out)
    assert {f.name: f.read_bytes() for f in out.iterdir()} == was


def test_only_the_headers_are_fetched_and_only_once(cache, tmp_path, monkeypatch):
    for old in ("krita-5.3.0", "krita-6.0.4.part", "tests", "try"):
        (cache / old).mkdir(parents=True)
    build.build(tmp_path / "out")
    [ours, *others] = sorted(os.listdir(cache))
    assert (ours, others) == (f"krita-{build.krita_version()}", ["tests", "try"])
    files = sorted(str(f.relative_to(cache / ours)) for f in (cache / ours).rglob("*") if f.is_file())
    assert files == ["boost", "eigen", "libs/image/kis_image.h"]
    said = (tmp_path / "cmake.txt").read_text()
    assert f"-DKRITA_SOURCE={cache / ours} " in said
    shutil.rmtree(tmp_path / "there")
    build.build(tmp_path / "again")
    assert build.fits(tmp_path / "again")


@pytest.mark.parametrize("wrong", ["a file", "a version"])
def test_what_is_not_as_it_should_be_is_not_used(cache, tmp_path, monkeypatch, wrong):
    if wrong == "a file":
        (tmp_path / "there/eigen").write_text("something else")
        why = "is not the file that it should be"
    else:
        monkeypatch.setattr(build, "krita_version", lambda: "7.0.0")
        why = "Remote branch v7.0.0 not found"
    with pytest.raises(OSError, match=why):
        build.build(tmp_path / "out")
    assert not (tmp_path / "out").exists() and not (tmp_path / "cmake.txt").exists()
    assert not [f for f in os.listdir(cache) if not f.endswith(".part")]


def test_the_old_one_stays_if_the_new_one_does_not_build(cache, tmp_path, monkeypatch):
    out = tmp_path / "out"
    build.build(out)
    monkeypatch.setenv("BROKEN", "cmake")
    with pytest.raises(subprocess.CalledProcessError):
        build.build(out)
    assert build.fits(out)


def test_krita_writes_nothing_into_its_log(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert build.krita_version()
    assert list(tmp_path.rglob("*")) == []

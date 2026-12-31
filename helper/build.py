#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds the helper for the Krita that is installed on this computer.

usage: build.py OUT

It needs cmake, a C++ compiler and git, and fetches the headers that are missing. If the helper in OUT still
fits, nothing happens.
"""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "nyalette"
KRITA, UI = Path("/usr/bin/krita"), Path("/usr/lib/libkritaui.so.21")
SOURCE = "https://invent.kde.org/graphics/krita.git"
ARCHIVE = "https://archive.archlinux.org/packages"
# only headers are taken from these, so their version doesn't have to be the one that Krita was built with
PACKAGES = {
    "boost": {
        "address": f"{ARCHIVE}/b/boost/boost-1.93.0-1-x86_64.pkg.tar.zst",
        "sha256": "8ee1e13f9e47d11f304e4456e7907ca044924c9bc40e6b9501bc8edf6d5d1ae9",
        "headers": "usr/include",
    },
    "eigen": {
        "address": f"{ARCHIVE}/e/eigen/eigen-5.0.1-2-x86_64.pkg.tar.zst",
        "sha256": "d2aa0db929ba7a72cebd2675d74526a31302fc921fe6b846f173d6392e89cfd4",
        "headers": "usr/include/eigen3",
    },
}
WAITING = "Nyalette is already being installed, built or removed. I go on when that is done."
sys.path.insert(0, str(HERE.parent / "nyalette"))
from elf import build_number, checksum  # noqa: E402


def krita_version():
    """Krita thinks that it is alone on a computer without a screen, so its own log stays as it is"""
    with tempfile.TemporaryDirectory() as folder:
        env = {"HOME": folder, "QT_QPA_PLATFORM": "offscreen"}
        said = subprocess.run([KRITA, "--version"], capture_output=True, text=True, check=True, env=env)
    return re.search(r"\d+\.\d+\.\d+\S*", said.stdout).group()


def wanted():
    """what a helper has to be made for and made from"""
    sources = hashlib.sha256()
    for f in sorted([*HERE.glob("*.cpp"), *HERE.glob("*.h"), HERE / "CMakeLists.txt"]):
        sources.update(f.read_bytes())
    return {"krita_build": build_number(UI), "sources": sources.hexdigest()}


def fits(folder):
    try:
        about = json.loads((folder / "nyalette-helper.json").read_text())
        return about == about | wanted() | {"sha256": checksum(folder / "nyalette-helper.so")}
    except (OSError, ValueError, TypeError):
        return False


@contextlib.contextmanager
def alone():
    """one after the other: whoever installs, builds or removes it at the same time would be in the way"""
    CACHE.mkdir(parents=True, exist_ok=True)
    place = os.open(CACHE, os.O_RDONLY)
    try:
        try:
            fcntl.flock(place, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(WAITING, flush=True)
            fcntl.flock(place, fcntl.LOCK_EX)
        yield
    finally:
        os.close(place)


def git(*what):
    """nobody needs to read what it says, unless it fails"""
    done = subprocess.run(["git", *what], stderr=subprocess.PIPE, text=True)
    if done.returncode:
        raise OSError(done.stderr.strip())


def fetched(version):
    """the headers of Krita, Boost and Eigen. They stay for the next time, and those of other versions go"""
    folder = CACHE / f"krita-{version}"
    for old in CACHE.glob("krita-*"):
        if old != folder:
            shutil.rmtree(old)
    if not folder.exists():
        print("Fetching what the helper is built with, 20 MB", flush=True)
        part = folder.with_name(folder.name + ".part")
        git("clone", "--depth=1", "--filter=blob:none", "--no-checkout", f"--branch=v{version}", SOURCE, part)
        git("-C", part, "sparse-checkout", "set", "--no-cone", "/libs/**/*.h")
        git("-C", part, "checkout")
        shutil.rmtree(part / ".git")
        for name, package in PACKAGES.items():
            with urllib.request.urlopen(package["address"], timeout=60) as coming:
                data = coming.read()
            if hashlib.sha256(data).hexdigest() != package["sha256"]:
                raise OSError(f"{package['address']} is not the file that it should be")
            (part / name).write_bytes(data)
        part.rename(folder)
    return folder


def at_once():
    """how many files can be compiled at the same time. One of them takes up to a gigabyte"""
    free = next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable"))
    return max(1, min(os.cpu_count(), int(free.split()[1]) // 1_000_000))


def build(out):
    """from scratch every time, so that nothing slips in that was compiled for another Krita"""
    CACHE.mkdir(parents=True, exist_ok=True)
    made_for = wanted()
    version = krita_version()
    source = fetched(version)
    with tempfile.TemporaryDirectory(prefix="build-", dir=CACHE) as folder:
        print(f"Building the helper for Krita {version}", flush=True)
        folder, headers = Path(folder), []
        for name, package in PACKAGES.items():
            (folder / name).mkdir()
            subprocess.run(["bsdtar", "-xf", source / name, "-C", folder / name, "usr/include"], check=True)
            headers.append(str(folder / name / package["headers"]))
        ninja = ["-G", "Ninja"] if shutil.which("ninja") else []
        options = [f"-DKRITA_SOURCE={source}", f"-DEXTRA_HEADERS={';'.join(headers)}", "--log-level=WARNING"]
        subprocess.run(["cmake", "-S", HERE, "-B", folder / "build", *ninja, *options], check=True)
        subprocess.run(["cmake", "--build", folder / "build", "--parallel", str(at_once())], check=True)
        if wanted() != made_for:
            raise OSError("Krita was updated while the helper was being built for the one before.")
        out.mkdir(parents=True, exist_ok=True)
        # a new file instead of an overwritten one: a Krita that is open goes on using the old one. As long as
        # only one of the two is in its place, the checksum doesn't fit
        new = out / "nyalette-helper.new"
        shutil.copy(folder / "build/nyalette-helper.so", new)
        about = {"krita": version, **made_for, "sha256": checksum(new)}
        new.rename(out / "nyalette-helper.so")
        new.write_text(json.dumps(about, indent=1) + "\n")
        new.rename(out / "nyalette-helper.json")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("out", type=Path)
    out = a.parse_args().out
    with alone():
        if fits(out):
            print(f"The helper in {out} still fits.")
            return
        os.nice(10)  # somebody may be drawing meanwhile
        build(out)
    print(f"It is in {out}")


if __name__ == "__main__":
    main()

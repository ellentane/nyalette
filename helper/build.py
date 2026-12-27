#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds the helper for the Krita that is installed on this computer.

usage: build.py OUT [--source KRITA] [--headers DIR]...

It needs cmake, a C++ compiler, the headers of Qt 6 and KDE Frameworks 6, and Boost and Eigen. Krita's source
code is fetched if you don't say where it is.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache/kriter"
UI = Path("/usr/lib/libkritaui.so.21")
sys.path.insert(0, str(HERE.parent / "kriter"))
from elf import build_number  # noqa: E402


def krita_version():
    said = subprocess.run(["krita", "--version"], capture_output=True, text=True, check=True).stdout
    return re.search(r"\d+\.\d+\.\d+\S*", said).group()


def source(version):
    folder = CACHE / f"krita-{version}"
    if not folder.exists():
        print(f"Fetching the source code of Krita {version} (about 200 MB)", flush=True)
        part = folder.with_suffix(".part")
        shutil.rmtree(part, ignore_errors=True)
        part.parent.mkdir(parents=True, exist_ok=True)
        address = "https://invent.kde.org/graphics/krita.git"
        git = ["git", "-c", "advice.detachedHead=false", "clone", "-q", "--depth", "1", "--filter=blob:none"]
        subprocess.run([*git, "--sparse", "--branch", f"v{version}", address, str(part)], check=True)
        subprocess.run(["git", "-C", str(part), "sparse-checkout", "set", "libs"], check=True)
        part.rename(folder)
    return folder


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("--source", type=Path)
    a.add_argument("--headers", type=Path, action="append", default=[])
    x = a.parse_args()
    version = krita_version()
    build = HERE / "build"
    options = [
        f"-DKRITA_SOURCE={x.source or source(version)}",
        f"-DEXTRA_HEADERS={';'.join(map(str, x.headers))}",
    ]
    ninja = ["-G", "Ninja"] if shutil.which("ninja") else []
    subprocess.run(
        ["cmake", "-S", str(HERE), "-B", str(build), *ninja, *options, "--log-level=WARNING"], check=True
    )
    subprocess.run(["cmake", "--build", str(build), "--parallel", "8"], check=True)
    x.out.mkdir(parents=True, exist_ok=True)
    # a new file instead of an overwritten one: a Krita that is open goes on using the old one
    new = x.out / "kriter-helper.new"
    shutil.copy(build / "kriter-helper.so", new)
    new.rename(x.out / "kriter-helper.so")
    about = {"krita": version, "krita_build": build_number(UI)}
    (x.out / "kriter-helper.json").write_text(json.dumps(about, indent=1) + "\n")
    print(f"Built for Krita {version} in {x.out}")


if __name__ == "__main__":
    main()

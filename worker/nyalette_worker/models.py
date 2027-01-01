# SPDX-License-Identifier: GPL-3.0-or-later
"""The models that run on this computer, on the processor. Every file has a fixed version and checksum."""

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

import onnxruntime

from .talk import Sorry

THREADS = 4  # more isn't faster when Krita and other programs are busy as well
LIST = Path(__file__).with_name("models.json")
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nyalette"


def folder() -> Path:
    return Path(os.environ.get("NYALETTE_MODELS") or DATA / "models")


def wanted():
    """{model: {file: {"size", "sha256", "url"}}}"""
    found = {}
    for name, about in json.loads(LIST.read_text()).items():
        found[name] = {
            Path(f).name: {**x, "url": f"{about['address']}/{about['version']}/{f}"}
            for f, x in about["files"].items()
        }
    return found


def path(model, file) -> Path:
    p = folder() / model / file
    if not p.exists():
        raise Sorry(
            "A file that Nyalette needs to find things in a drawing is missing. Run install.py again."
        )
    return p


def start(model, file):
    """a model, ready to run"""
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = THREADS
    options.log_severity_level = 3  # errors only
    options.enable_cpu_mem_arena = False  # it would keep more than a gigabyte for the next time
    return onnxruntime.InferenceSession(str(path(model, file)), options, providers=["CPUExecutionProvider"])


def right(file, about):
    """is it there, and is it the one that it should be?"""
    if not file.exists() or file.stat().st_size != about["size"]:
        return False
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == about["sha256"]


@contextlib.contextmanager
def alone(folder):
    """while one is in here, all others wait, in this process and in every other"""
    place = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(place, fcntl.LOCK_EX)
        yield
    finally:
        os.close(place)


def fetch(older=None):
    """gets whatever isn't there yet, or isn't as it should be: from the folder of an older Nyalette, or else
    from the network. When several ask for it at a time, one fetches for all"""
    folder().mkdir(parents=True, exist_ok=True)
    with alone(folder()):
        for model, files in wanted().items():
            fetch_one(model, files, folder() / model, older and older / model)


def fetch_one(model, files, here, older):
    here.mkdir(exist_ok=True)
    missing = {}
    for name, about in files.items():
        if right(here / name, about):
            continue
        if older and right(older / name, about):
            (here / name).unlink(missing_ok=True)
            try:
                (here / name).hardlink_to(older / name)
            except OSError:  # it lies on another disk
                shutil.copy(older / name, here / f"{name}.part")
                (here / f"{name}.part").rename(here / name)
        else:
            missing[name] = about
    if missing:
        print(f"Fetching {model}, {sum(x['size'] for x in missing.values()) / 1e6:.0f} MB", flush=True)
    for name, about in missing.items():
        part, sha = here / f"{name}.part", hashlib.sha256()
        with urllib.request.urlopen(about["url"], timeout=60) as coming, open(part, "wb") as f:
            while block := coming.read(1 << 20):
                sha.update(block)
                f.write(block)
        if sha.hexdigest() != about["sha256"]:
            part.unlink()
            raise OSError(f"{about['url']} is not the file that it should be")
        part.rename(here / name)


if __name__ == "__main__":
    try:
        fetch(Path(sys.argv[1]))
    except OSError as e:
        sys.exit(str(e))

# SPDX-License-Identifier: GPL-3.0-or-later
"""The models that run on this computer, on the processor. Every file has a fixed version and checksum."""

import hashlib
import json
import os
import urllib.request
from pathlib import Path

from .talk import Sorry

LIST = Path(__file__).with_name("models.json")
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "kriter"


def folder() -> Path:
    return Path(os.environ.get("KRITER_MODELS") or DATA / "models")


def wanted():
    """{model: {file: {"size", "sha256", "url"}}}"""
    found = {}
    for name, about in json.loads(LIST.read_text()).items():
        found[name] = {
            Path(f).name: {**x, "url": f"{about['address']}/resolve/{about['version']}/{f}"}
            for f, x in about["files"].items()
        }
    return found


def path(model, file) -> Path:
    p = folder() / model / file
    if not p.exists():
        raise Sorry("A file that Kriter needs to find things in a drawing is missing. Run install.py again.")
    return p


def fetch(say=print, only=None):
    """downloads whatever isn't there yet; a file with a wrong checksum is thrown away"""
    for model, files in wanted().items():
        for name, about in files.items():
            to = folder() / model / name
            if (only and model not in only) or (to.exists() and to.stat().st_size == about["size"]):
                continue
            say(f"Fetching {model}/{name}, {about['size'] / 1e6:.0f} MB")
            to.parent.mkdir(parents=True, exist_ok=True)
            part, sha = to.with_name(name + ".part"), hashlib.sha256()
            with urllib.request.urlopen(about["url"], timeout=60) as coming, open(part, "wb") as f:
                while block := coming.read(1 << 20):
                    sha.update(block)
                    f.write(block)
            if sha.hexdigest() != about["sha256"]:
                part.unlink()
                raise OSError(f"{about['url']} is not the file that it should be")
            part.rename(to)

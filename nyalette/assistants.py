# SPDX-License-Identifier: GPL-3.0-or-later
"""Who can think for Nyalette, and who makes the pictures that its paintings follow: programs that you have
installed and signed in to. The worker starts them."""

import os
import shutil

from . import store

NAMES = {"codex": "Codex", "claude": "Claude"}  # until you choose, it is the first one that is there
# Gemini comes through agy, the program of Google's Antigravity. The other one has an address, see store.py
PICTURES = {"gemini": "Gemini", "address": "Another image model"}
# Krita may know fewer folders than your terminal
PLACES = (
    "~/.local/bin",
    "~/.codex/packages/standalone/current/bin",
    "~/.claude/local",
    "~/.npm-global/bin",
    "~/.bun/bin",
)


def path():
    """where to look for them, and for the worker as well"""
    return os.pathsep.join([os.environ.get("PATH", os.defpath), *map(os.path.expanduser, PLACES)])


def installed():
    return [x for x in NAMES if shutil.which(x, path=path())]


def chosen():
    """If the one that you have chosen is gone, it is still the one: another company would get your drawing"""
    yours = store.settings()["thinks_with"]
    return yours if yours in NAMES else next(iter(installed()), "codex")


def choose(name):
    """from now on. Returns what went wrong, if anything did"""
    return store.change("thinks_with", name)


def makers():
    return [x for x in PICTURES if x != "gemini" or shutil.which("agy", path=path())]


def pictures_from():
    """Until you choose, it is the address that you have given, or else Gemini if it is there. What you have
    chosen stays, for the same reason"""
    yours = store.settings()
    if yours["pictures_from"] in PICTURES:
        return yours["pictures_from"]
    return "address" if yours["pictures"] else makers()[0]


def choose_pictures(name):
    return store.change("pictures_from", name)

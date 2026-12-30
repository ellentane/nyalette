# SPDX-License-Identifier: GPL-3.0-or-later
"""Who can think for Kriter: programs that you have installed and signed in to. The worker starts them."""

import os
import shutil

from . import store

NAMES = {"codex": "Codex", "claude": "Claude"}  # until you choose, it is the first one that is there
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

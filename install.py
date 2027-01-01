#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Puts Nyalette into the Krita on this computer.

    python3 install.py            the first time, and after every update of Nyalette
    python3 install.py --remove   takes all of it out again, except the safety copies of your drawings

It needs no root. The plugin goes where Krita looks for plugins, and everything else into
~/.local/share/nyalette: the helper, which is built for exactly your Krita, a Python of its own, and the
models that run on this computer. You can go on drawing. Only at the end Krita has to be closed for a moment.

Until version 1.1 it was called Kriter. If you have that one, Nyalette takes its place and knows what you
have told it.
"""

import argparse
import contextlib
import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "helper"))
import build  # noqa: E402

SHARE = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
DATA = SHARE / "nyalette"
KRITARC = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kritarc"
PLUGIN = "nyalette", "nyalette.desktop"
OLD_NAME, OLD = "kriter", SHARE / "kriter"
# with these it can be installed again, built for the next Krita or removed, wherever this folder has gone
SOURCE = *PLUGIN, "worker", "helper", "install.py", "pyproject.toml", "uv.lock", "LICENSE"
PROGRAMS = {"cmake": "cmake", "c++": "gcc", "git": "git", "uv": "uv"}  # and the packages that they are in

NO_ROOT = "Start it without sudo. Nyalette goes into your own home folder."
NO_KRITA = (
    "There is no Krita here that Nyalette fits into. It has to be the one from the packages of Arch Linux or "
    "CachyOS. With the AppImage and the Flatpak it doesn't work yet."
)
NO_PROGRAMS = (
    "Something that Nyalette is built with is missing. Install it first:\n\n    sudo pacman -S --needed {}"
)
NOBODY = (
    "Nyalette thinks with Codex or Claude Code, and I can't find either of them. Install one and sign in: "
    "run `codex login`, or `claude`."
)
GEMINI = (
    "When you ask for a painting, Gemini makes a reference picture for it, through your Antigravity. It gets "
    "a description, and also your drawing if the painting is to follow it. The menu in the panel can change "
    "that."
)
UNREADABLE = (
    "{name} keeps a list of your private drawings, and I can't read it. It is in {file} now. Please open "
    "those drawings once more and switch on “Keep this drawing private” again. That is only needed for files "
    "like PNG, because a KRA file knows it by itself."
)
NO_PICTURES = (
    "For paintings Nyalette needs somebody who makes a reference picture. Install Google's Antigravity and "
    "run `agy` once to sign in, then Gemini does. docs/using.md tells what else is possible."
)


def problem(more=None):
    """why it can't be installed here. more: programs that are needed as well, and their packages"""
    if os.getuid() == 0:
        return NO_ROOT
    if not build.KRITA.exists() or not build.UI.exists():
        return NO_KRITA
    if packages := [package for name, package in (PROGRAMS | (more or {})).items() if not shutil.which(name)]:
        return NO_PROGRAMS.format(" ".join(packages))
    return ""


def assistants():
    """who can think for it"""
    return [x for x in ("codex", "claude") if shutil.which(x)]


def gemini():
    """can it make the pictures that paintings follow?"""
    return bool(shutil.which("agy"))


def nobody_thinks():
    return "" if assistants() else NOBODY


# ---- getting everything ready, beside a Nyalette that may be there already
def copy(what, to):
    if what.is_dir():
        shutil.copytree(what, to, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy(what, to)


def delete(what):
    if what.is_dir() and not what.is_symlink():
        shutil.rmtree(what)
    else:
        what.unlink(missing_ok=True)


def python(project, env, *how):
    """a Python of its own for this folder, with nothing of another one that may be in use here. Returns the
    variables that go with it"""
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")} | env
    subprocess.run(["uv", "sync", "--frozen", "--no-dev", *how], cwd=project, env=env, check=True)
    return env


def prepare(new):
    """everything that takes long or can go wrong. What you have now stays as it is, and models that were
    fetched the last time, before something went wrong, don't have to come again"""
    new.mkdir(exist_ok=True)
    for part in new.iterdir():
        if part.name != "models":
            delete(part)
    (new / "source").mkdir()
    for name in SOURCE:
        copy(HERE / name, new / "source" / name)
    copy(HERE / "worker", new / "worker")
    if not build.fits(DATA / "helper"):
        build.build(new / "helper")

    print("Setting up Nyalette's own Python", flush=True)
    env = {"UV_PROJECT_ENVIRONMENT": str(new / "env"), "UV_PYTHON_INSTALL_DIR": str(DATA / "python")}
    env = python(new / "source", env | {"UV_PYTHON_PREFERENCE": "only-managed"})

    env |= {"PYTHONPATH": str(new / "worker"), "PYTHONDONTWRITEBYTECODE": "1"}
    env |= {"NYALETTE_MODELS": str(new / "models")}
    older = next((x for x in (DATA, OLD) if (x / "models").exists()), DATA) / "models"
    fetch = [new / "env/bin/python", "-m", "nyalette_worker.models", older]
    subprocess.run(fetch, env=env, check=True)


def exchange(new):
    """the new parts take the places of the old ones. They only get other names, so it is done in no time"""
    old = DATA / "old"
    delete(old)
    old.mkdir()
    for part in list(new.iterdir()):
        with contextlib.suppress(FileNotFoundError):  # there is no older one
            (DATA / part.name).rename(old / part.name)
        part.rename(DATA / part.name)
    new.rmdir()
    shutil.rmtree(old, ignore_errors=True)  # what can't be deleted now goes the next time


def replace(what, to):
    beside = to.with_name(f"{to.name}.new")
    delete(beside)
    copy(what, beside)
    delete(to)
    beside.rename(to)


# ---- what Kriter knows about you
def same(a, b):
    """is one of these folders a link to the other?"""
    return a.exists() and b.exists() and a.samefile(b)


def told_last(a, b):
    """was the first of these files written after the second?"""
    return a.exists() and (not b.exists() or a.stat().st_mtime_ns > b.stat().st_mtime_ns)


def private(folder):
    """the files that nothing is sent of, see store.py. A list that nobody can read is put aside"""
    try:
        return set(json.loads((folder / "private.json").read_text()))
    except FileNotFoundError:
        return set()
    except (ValueError, TypeError):
        aside = DATA / f"private-{folder.name}.json"
        replace(folder / "private.json", aside)
        print(UNREADABLE.format(name=folder.name.capitalize(), file=aside))
        return set()


def move(drawing, to):
    try:
        drawing.rename(to)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        beside = to.with_name(f"{to.name}.new")  # it lies on another disk
        shutil.copy2(drawing, beside)
        beside.rename(to)
        drawing.unlink()


def take_over():
    """what you have told Kriter still counts, unless you have told Nyalette something else since then. When
    this is interrupted, nothing is there by half, so the next time it goes on from there"""
    if not OLD.exists() or same(OLD, DATA):
        return
    if told_last(OLD / "settings.json", DATA / "settings.json"):
        replace(OLD / "settings.json", DATA / "settings.json")
    if (OLD / "log").exists() and not (DATA / "log").exists():
        replace(OLD / "log", DATA / "log")
    old, ours = private(OLD), private(DATA)
    if old - ours:  # what is on either list is private
        new = DATA / "private.json.new"
        new.touch(mode=0o600)
        new.write_text(json.dumps(sorted(old | ours), ensure_ascii=False, indent=1) + "\n")
        new.replace(DATA / "private.json")
    for drawing in list((OLD / "safety").glob("*")):
        to = DATA / "safety" / drawing.name
        if not to.exists():
            to.parent.mkdir(mode=0o700, exist_ok=True)
            move(drawing, to)
    os.sync()  # what Kriter has is deleted soon, and a power cut must not leave you with neither


# ---- Krita
def open_now():
    """is a Krita of yours open? It writes its settings when it ends, and the new ones would be lost"""
    yours = b"HOME=" + os.fsencode(Path.home())
    for p in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):  # it belongs to somebody else, or has just ended
            if (p / "comm").read_text() == "krita\n" and yours in (p / "environ").read_bytes().split(b"\0"):
                return True
    return False


def wait_until_closed(why):
    if open_now():
        print(f"\nPlease close Krita, so that I can {why}. I go on by myself then.", flush=True)
        while open_now():
            time.sleep(0.3)


def rows(file):
    """whatever stands in there, even if it isn't proper text, so that it can be written back as it was"""
    return file.read_bytes().decode(errors="surrogateescape").split("\n") if file.exists() else []


def plugins():
    """the folder with Krita's plugins. It isn't the usual one if you have told Krita to use another"""
    chosen = ""
    for row in rows(KRITARC):
        if row.startswith("["):
            break
        if row.startswith("ResourceDirectory="):
            chosen = row.partition("=")[2]
    return Path(chosen or SHARE / "krita") / "pykrita"


def switched(rows, on):
    """Krita's settings with Nyalette switched on, or without a trace of it, and always without Kriter"""
    kept, section = [], ""
    for row in rows:
        section = row if row.startswith("[") else section
        if section != "[python]" or not row.startswith(("enable_nyalette=", f"enable_{OLD_NAME}=")):
            kept.append(row)
    if on:
        if "[python]" not in kept:
            kept += [""] * bool(kept and kept[-1]) + ["[python]", ""]
        kept.insert(kept.index("[python]") + 1, "enable_nyalette=true")
    elif "[python]" in kept:
        at = kept.index("[python]")
        if not any(kept[at + 1 : at + 2]):  # there is no other plugin
            blank = at > 0 and not kept[at - 1]
            del kept[at - blank : at + 1]
    return kept


def switch(on):
    file = KRITARC.resolve()  # it can be a link to where you keep your settings
    was = rows(file)
    now = switched(was, on)
    if now != was:
        file.parent.mkdir(parents=True, exist_ok=True)
        new = file.with_name("kritarc.nyalette")
        with open(new, "wb") as f:
            f.write("\n".join(now).encode(errors="surrogateescape"))
            f.flush()
            os.fsync(f.fileno())  # or a power cut now could leave you without any settings
        if file.exists():
            shutil.copymode(file, new)
        new.replace(file)


# ---- in and out
def install():
    DATA.mkdir(parents=True, exist_ok=True)
    DATA.chmod(0o700)  # copies of your drawings will be in there
    prepare(DATA / "new")
    wait_until_closed("add Nyalette to it")
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # it takes only a moment now, and half of it would be bad
    take_over()
    exchange(DATA / "new")
    folder = plugins()
    folder.mkdir(parents=True, exist_ok=True)
    for name in PLUGIN:
        replace(DATA / "source" / name, folder / name)
    switch(True)
    take_out(OLD_NAME)


def remove():
    wait_until_closed("take Nyalette out of it")
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    switch(False)
    take_out("nyalette")
    take_out(OLD_NAME)


def take_out(name):
    """everything that is there under this name, except safety copies and what Nyalette uses, too"""
    data, cache = SHARE / name, build.CACHE.with_name(name)
    for what in (plugins() / name, plugins() / f"{name}.desktop"):
        delete(what)
    for folder, ours in ((data, DATA), (cache, build.CACHE)):
        if name == OLD_NAME and same(folder, ours):
            if folder.is_symlink():
                folder.unlink()
        else:
            for part in folder.glob("*" if folder == data else "krita-*"):
                if part.name != "safety":
                    delete(part)
    for empty in (data / "safety", data, cache):
        with contextlib.suppress(OSError):  # or not
            empty.rmdir()


def main():
    words = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words.add_argument("--remove", action="store_true")
    out = words.parse_args().remove
    if not out and (why := problem()):
        sys.exit(why)
    try:
        with build.alone():
            remove() if out else install()
    except KeyboardInterrupt:
        sys.exit("\nStopped. Your Krita is as it was.")
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"\n{e}\n\nThat didn't work. Start it again, and it goes on with what is still missing.")
    if out:
        print("Nyalette is gone.")
        for safety in (DATA / "safety", OLD / "safety"):
            if safety.exists():
                print(f"The safety copies of your drawings are still in {safety}")
        return
    print("\nNyalette is in your Krita. Its panel comes by itself when you open a drawing.")
    if why := nobody_thinks():
        print(why)
    print(GEMINI if gemini() else NO_PICTURES)
    print(f"To take it out again:  python3 {DATA / 'source/install.py'} --remove")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try Nyalette without installing it.

    python3 try.py                      with a small drawing that is made for this
    python3 try.py ~/Pictures/cat.kra   with a copy of yours
    python3 try.py --with claude        if you have both codex and claude. Without this it is codex

This opens a Krita of its own, with copies of your brushes and settings. It has no network and sees neither
your files nor a Krita that is already open. Only codex or claude runs outside of it, with your sign-in. It
gets what you ask for and a picture of the drawing. When you ask for a painting, Gemini gets a description of
it through agy, the program of Google's Antigravity, and also the drawing if the painting is to follow it.
Without agy it is the image model that comes with your codex, if that has one.

What you save there is still in the folder that it names at the end.

The first time it gets what it needs, about 900 MB, and builds a small library for your Krita. That takes
about a minute. None of it is installed. It lies in this folder, in ~/.cache/nyalette and in the cache of uv.
"""

import argparse
import contextlib
import fcntl
import itertools
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = HERE / ".venv/bin/python"
sys.path[:0] = [str(HERE / "tests"), str(HERE / "worker"), str(HERE / "helper")]
import install  # noqa: E402  it needs nothing but the Python that is there anyway

if Path(sys.prefix) != HERE / ".venv":
    if why := install.problem({"bwrap": "bubblewrap"}) or install.nobody_thinks():
        sys.exit(why)
    if not PYTHON.exists():
        print("Setting up Nyalette's own Python", flush=True)
    try:  # inexact: whoever works on Nyalette has more in there
        install.python(HERE, {}, "--inexact", *["--quiet"] * PYTHON.exists())
    except subprocess.CalledProcessError as e:
        sys.exit(f"\n{e}\n\nThat didn't work. Start it again, and it goes on with what is still missing.")
    os.execv(PYTHON, [str(PYTHON), *sys.argv])

import build  # noqa: E402
import relay  # noqa: E402
import sandbox  # noqa: E402
import scene  # noqa: E402
from nyalette_worker import models  # noqa: E402
from nyalette_worker.pictures import codex_settings, source  # noqa: E402

YOURS = Path.home()
KEPT = YOURS / ".cache/nyalette/try"
# so that it looks like the Krita you know
LIKE_YOURS = "LANG", "LC_NUMERIC", "LC_TIME", "QT_QPA_PLATFORMTHEME", "XDG_CURRENT_DESKTOP", "QT_SCALE_FACTOR"
LOOKS = ".config/kdeglobals", ".config/fontconfig", ".local/share/fonts", ".local/share/color-schemes"


def prepare():
    """what the first trial needs, and what doesn't fit any more after an update"""
    os.environ["NYALETTE_MODELS"] = str(sandbox.MODELS)
    with build.alone():
        if not build.fits(sandbox.HELPER):
            build.build(sandbox.HELPER)
        models.fetch()


def settings():
    """your kritarc, but with Nyalette as the only plugin, and without opening what you had open"""
    rows, section = [], ""
    for line in install.rows(install.KRITARC):
        section = line if line.startswith("[") else section
        elsewhere = line.startswith(("sessionOnStartup=", "ResourceDirectory="))
        if section not in ("[python]", "[RecentFiles]") and not elsewhere:
            rows.append(line)
    return "\n".join([*rows, "[python]", "enable_nyalette=true", ""])


def furnish(home, driver):
    """a home folder in which Nyalette is installed"""
    yours, share = install.plugins().parent, home / ".local/share/krita"
    share.mkdir(parents=True)
    all_of_it = yours.iterdir() if yours.exists() else ()  # somebody who has never opened Krita
    if needed := [x for x in all_of_it if x.name not in ("pykrita", "sessions") and x.exists()]:
        # -H: some of it may be links, and then this has to be a copy of what is behind them
        subprocess.run(["cp", "-rH", "--reflink=auto", *needed, share], check=True)
    (home / ".config").mkdir()
    more = "enable_nyalette_test=true\n" if driver else ""
    (home / ".config/kritarc").write_bytes((settings() + more).encode(errors="surrogateescape"))
    sandbox.install(home, driver)
    data = home / ".local/share/nyalette"
    (data / "env").symlink_to(HERE / ".venv")
    shutil.copytree(HERE / "worker", data / "worker")  # so that you can go on changing the original


def desktop():
    """the socket of the desktop that you are looking at"""
    folder = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    return folder / os.environ.get("WAYLAND_DISPLAY", "wayland-0")


def bring(file, to):
    """a copy, beside another file of that name if there is one"""
    to.parent.mkdir(parents=True, exist_ok=True)
    others = (to.with_stem(f"{to.stem} ({n})") for n in itertools.count(2))
    shutil.copy(file, next(x for x in itertools.chain([to], others) if not x.exists()))


def tidy(home, out, crashed):
    """brings what somebody may want to have from the home folder, and deletes the rest"""
    nyalette = home / ".local/share/nyalette"
    for x in home.iterdir():  # saved beside the folder that was meant for it, or in a new one
        if not x.name.startswith(".") and x.name not in ("lock", "out"):
            for f in x.rglob("*") if x.is_dir() else [x]:
                if f.is_file():
                    bring(f, out / f.relative_to(home))
    for f in nyalette.glob("log/*"):
        bring(f, out / f.name)
    if crashed:
        for f in home.glob(".*-autosave.kra"):  # Krita's own copies of what was never saved
            bring(f, out / f.name.lstrip("."))
        for f in nyalette.glob("safety/*"):
            bring(f, out / "safety copies" / f.name)
    shutil.rmtree(home)


def tidy_up():
    """what is left of a session that was cut off, for example because the computer was switched off"""
    for out in sandbox.CACHE.glob("try-*/out"):
        with open(out.parent / "lock", "a") as lock, contextlib.suppress(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # fails if that one is still running
            tidy(out.parent, out.readlink(), crashed=True)


def session(drawing, out, thinks="", driver=None):
    """one Krita, from its start until somebody closes it. out: a new folder for what will be left of it.
    thinks: codex or claude, or else the first that is there. driver: settings for a test that sits inside.
    Returns how Krita ended"""
    out.mkdir(parents=True, mode=0o700)
    mine = out / drawing.name
    shutil.copyfile(drawing, mine)
    before = mine.stat().st_mtime_ns
    sandbox.CACHE.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="try-", dir=sandbox.CACHE))
    lock, ended = open(home / "lock", "w"), 0  # noqa: SIM115
    fcntl.flock(lock, fcntl.LOCK_EX)
    (home / "out").symlink_to(out)
    try:
        furnish(home, bool(driver))
        gemini = install.gemini()
        url, key = ("", "") if gemini else source({}, codex_settings())
        pictures = relay.on_this_computer(url)
        yours = {"thinks_with": thinks} | ({"pictures": url, "pictures_key": key} if pictures else {})
        (home / ".local/share/nyalette/settings.json").write_text(json.dumps(yours))
        env = {x: os.environ[x] for x in LIKE_YOURS if x in os.environ} | (driver or {})
        also = [(YOURS / x, f"/home/test/{x}") for x in LOOKS if (YOURS / x).exists()]
        krita = ["/usr/bin/krita", "--nosplash", f"/home/out/{mine.name}"]
        if pictures:
            krita = [str(HERE / "tests/bin/with-pictures"), str(pictures[1]), *krita]
        krita = [*sandbox.command(home, out, env, desktop(), also), *krita]
        with relay.Relay(home, pictures=pictures, gemini=gemini), open(out / "krita.log", "wb") as log:
            ended = subprocess.run(krita, stdout=log, stderr=log).returncode
    except KeyboardInterrupt:  # Ctrl+C in the terminal ends Krita as well
        pass
    finally:
        tidy(home, out, crashed=ended != 0)
        lock.close()
    if mine.exists() and mine.stat().st_mtime_ns == before:
        mine.unlink()  # you have the original
    return ended


def main():
    words = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words.add_argument("drawing", nargs="?", type=Path, help="a drawing of yours; it is copied")
    words.add_argument("--with", dest="thinks", choices=install.assistants(), default="", help="who thinks")
    drawing, thinks = (yours := words.parse_args()).drawing, yours.thinks
    if drawing and not drawing.is_file():
        sys.exit(f"There is no drawing {drawing}.")
    if not desktop().exists():
        sys.exit("This needs a Wayland desktop to show a window on.")
    try:
        prepare()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"\n{e}\n\nThat didn't work. Start it again, and it goes on with what is still missing.")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # Krita stays open if you close this terminal
    tidy_up()
    print("Opening a Krita of its own, which takes a few seconds. Close it when you are done.", flush=True)
    out = KEPT / f"{datetime.now():%Y-%m-%d %H.%M.%S}"
    ended = session(drawing.resolve() if drawing else scene.make("flower"), out, thinks)
    with contextlib.suppress(OSError):  # there may be no terminal any more
        print(
            "Closed."
            if ended == 0
            else f"Krita ended with {ended}. That is a mistake in Nyalette, not yours."
        )
        print(f"What you have saved, and what Nyalette has noted, is in {out}")


if __name__ == "__main__":
    main()

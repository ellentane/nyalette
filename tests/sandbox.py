# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs a job inside a throwaway Krita.

Krita gets a home folder of its own, no network and no desktop. Nothing a test does can reach your
drawings, your settings or a Krita that is open.

By hand:  uv run python tests/sandbox.py tests/krita/job_loads.py /tmp/out
"""

import argparse
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "helper"))
import build  # noqa: E402

CACHE = Path(os.environ.get("KRITER_TEST_CACHE", Path.home() / ".cache/kriter/tests"))
HELPER = Path(os.environ.get("KRITER_TEST_HELPER", CACHE / "helper"))  # made with helper/build.py
MODELS = CACHE / "models"  # fetched by the tests of the worker
AT_ONCE = 3  # one Krita takes about 1 GB
SKIP = shutil.ignore_patterns("__pycache__")

KRITARC = """[python]
enable_kriter=true
enable_kriter_test=true
[General]
useOpenGL=false
canvasState=OPENGL_NOT_TRIED
AutoSaveInterval=0
FirstRun=false
undoStackLimit=200
[theme]
Theme=Krita dark
"""


@dataclass
class Result:
    ok: bool
    why: str | None
    out: Path
    seconds: float
    rows: list[dict] = field(default_factory=list)
    code: int = 0  # how Krita itself ended; a job that has logged its end leaves without waiting for that

    def row(self, what: str) -> dict:
        """what the job logged under this name"""
        found = [r for r in self.rows if r.get("what") == what]
        assert found, f"the job never logged {what!r}: {self.why}\n{self.tail()}"
        return found[-1]

    def tail(self, lines=30) -> str:
        log = self.out / "krita.log"
        errors = "\n".join(r["error"] for r in self.rows if r.get("error"))
        return errors + "\n" + "\n".join(log.read_text(errors="replace").splitlines()[-lines:])


@contextmanager
def slot():
    """waits until fewer than three Kritas are running and there is memory for another one"""
    CACHE.mkdir(parents=True, exist_ok=True)
    files = [open(CACHE / f"slot-{i}", "w") for i in range(AT_ONCE)]  # noqa: SIM115
    mine = None
    try:
        while mine is None:
            for f in files:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                mine = f
                break
            else:
                time.sleep(0.3)
        end = time.monotonic() + 300
        while free_mb() < 2400 and time.monotonic() < end:
            time.sleep(1)
        yield
    finally:
        for f in files:
            f.close()


def free_mb() -> int:
    line = next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable"))
    return int(line.split()[1]) // 1024


def template() -> Path:
    """a home folder in which Krita has already unpacked its own brushes, made once for every version"""
    done = CACHE / f"home-{build.krita_version()}"
    with open(CACHE / "template.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not done.exists():
            part = Path(tempfile.mkdtemp(prefix="template-", dir=CACHE))
            out = part / "out"
            job = REPO / "tests/krita/job_nothing.py"
            r = _run(job, out, part / "home", timeout=90, env={}, screen="1600x1000", wayland=None)
            assert r.ok, f"Krita did not start: {r.why}\n{r.tail()}"
            keep = part / "home/.local/share/krita"
            shutil.rmtree(keep / "pykrita")
            keep.rename(done)
            shutil.rmtree(part)
    return done


def add_driver(home: Path):
    """the plugin that carries out the jobs"""
    py = home / ".local/share/krita/pykrita"
    shutil.copytree(REPO / "tests/driver/kriter_test", py / "kriter_test", ignore=SKIP)
    shutil.copy(REPO / "tests/driver/kriter_test.desktop", py)


def install(home: Path, driver=True):
    """the plugin and the test driver, the way an installed Kriter lies in a home folder"""
    py = home / ".local/share/krita/pykrita"
    py.mkdir(parents=True)
    shutil.copytree(REPO / "kriter", py / "kriter", ignore=SKIP)
    shutil.copy(REPO / "kriter.desktop", py)
    if driver:
        add_driver(home)
    data = home / ".local/share/kriter"
    shutil.rmtree(data / "helper", ignore_errors=True)
    if HELPER.exists():
        shutil.copytree(HELPER, data / "helper")
    (home / ".config").mkdir(exist_ok=True)
    rc = home / ".config/kritarc"
    if not rc.exists():
        rc.write_text(KRITARC)


def krita(
    job,
    out,
    *,
    drawing=None,
    timeout=120,
    env=None,
    screen="1600x1000",
    keep_home=None,
    installed=False,
    wayland=None,
) -> Result:
    """drawing: a file that the job finds as drawing.ora or drawing.kra in its folder.
    keep_home: a folder that stays, so that Krita can be started again as the same person.
    installed: install.py and add_driver() have been there, so nothing is put into it here.
    wayland: the socket of a desktop to use instead of an invisible X server"""
    out = Path(out).resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    if drawing:
        shutil.copy(drawing, out / f"drawing{Path(drawing).suffix}")
    with slot():
        base = template()
        home = Path(keep_home) if keep_home else Path(tempfile.mkdtemp(prefix="home-", dir=CACHE))
        try:
            share = home / ".local/share/krita"
            if not share.exists():
                share.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["cp", "-r", "--reflink=auto", str(base), str(share)], check=True)
            if not installed:
                shutil.rmtree(share / "pykrita", ignore_errors=True)
            how = {"timeout": timeout, "env": env or {}, "screen": screen, "wayland": wayland}
            return _run(job, out, home, **how, installed=installed)
        finally:
            if not keep_home:
                shutil.rmtree(home, ignore_errors=True)


def command(home: Path, out: Path, env, wayland=None, also=(), models=True):
    """what a program is started with so that it has no network and sees nothing but its own two folders.
    also: more that it may read, as (where it is, where it finds it). models: if this home has none"""
    python = REPO / ".venv/bin/python"
    pythons = {python.resolve().parents[1], python.readlink().parents[1]}  # uv puts one more link in between
    cmd = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-net", "--unshare-ipc"]
    cmd += ["--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    cmd += ["--tmpfs", "/tmp", "--dir", "/tmp/.X11-unix", "--chmod", "1777", "/tmp/.X11-unix"]
    cmd += ["--tmpfs", "/run", "--dir", "/run/test", "--chmod", "0700", "/run/test"]
    cmd += ["--tmpfs", "/home", "--tmpfs", "/root", "--tmpfs", "/mnt"]
    cmd += ["--bind", str(home), "/home/test", "--bind", str(out), "/home/out"]
    for folder in [REPO, *pythons]:
        cmd += ["--ro-bind", str(folder), str(folder)]
    if models and MODELS.exists():
        cmd += ["--ro-bind", str(MODELS), "/home/test/.local/share/kriter/models"]
    for there, here in also:
        cmd += ["--ro-bind", str(there), here]
    cmd += ["--chdir", "/home/test", "--clearenv"]
    variables = {
        "HOME": "/home/test",
        "USER": "test",
        "LOGNAME": "test",
        "PATH": "/home/test/.local/bin:/usr/bin:/bin",
        "LANG": "en_US.UTF-8",
        "XDG_RUNTIME_DIR": "/run/test",
        "XDG_DATA_DIRS": "/usr/local/share:/usr/share",
        "PYTHONDONTWRITEBYTECODE": "1",
        "QT_LOGGING_RULES": "*.debug=false;krita.*=false",
        # drawing in software is repeatable, and it leaves every graphics card alone
        "QT_QPA_PLATFORM": "xcb",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
        "__GLX_VENDOR_LIBRARY_NAME": "mesa",
    }
    if wayland:
        cmd[cmd.index("/dev") + 1 : cmd.index("/dev") + 1] = ["--dev-bind", "/dev/dri", "/dev/dri"]
        cmd += ["--ro-bind", str(wayland), "/run/test/wayland-0"]
        variables.pop("LIBGL_ALWAYS_SOFTWARE")
        variables |= {"QT_QPA_PLATFORM": "wayland", "WAYLAND_DISPLAY": "wayland-0"}
    for name, value in (variables | env).items():
        cmd += ["--setenv", name, str(value)]
    return [*cmd, "dbus-run-session", "--"]


def _run(job, out: Path, home: Path, *, timeout, env, screen, wayland, installed=False) -> Result:
    out.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    if not installed:
        install(home)
    job = {"KRITER_JOB": Path(job).resolve(), "KRITER_TESTS": REPO / "tests", "KRITER_OUT": "/home/out"}
    cmd = command(home, out, job | env, wayland, models=not installed)
    if not wayland:
        cmd += ["xvfb-run", "-a", "-s", f"-screen 0 {screen}x24"]
    cmd += ["/usr/bin/krita", "--nosplash"]

    beat, end = out / "heartbeat", out / "exit"
    start = time.monotonic()
    why = None
    with open(out / "krita.log", "wb") as log:
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        while p.poll() is None:
            time.sleep(0.05)
            ran = time.monotonic() - start
            if ran > timeout:
                why = f"not finished after {timeout} s"
            elif beat.exists() and time.time() - beat.stat().st_mtime > 25:
                why = "Krita hung for 25 s"
            elif not beat.exists() and ran > 80:
                why = "Krita never got as far as the job"
            if why:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
    said = home / ".local/share/kriter/log/worker.txt"  # what went wrong in the worker, if anything
    if said.exists() and said.stat().st_size:
        shutil.copy(said, out / "worker.txt")
    code = end.read_text().strip() if end.exists() else None
    if why is None and code != "0":
        why = f"the job ended with {code}, Krita with {p.returncode}"
    rows = []
    if (out / "log.jsonl").exists():
        rows = [json.loads(x) for x in (out / "log.jsonl").read_text().splitlines()]
    return Result(why is None, why, out, round(time.monotonic() - start, 1), rows, p.returncode)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("job")
    a.add_argument("out")
    a.add_argument("--drawing", type=Path)
    a.add_argument("--timeout", type=int, default=120)
    a.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    x = a.parse_args()
    r = krita(x.job, x.out, drawing=x.drawing, timeout=x.timeout, env=dict(s.split("=", 1) for s in x.set))
    for row in r.rows:
        print(json.dumps(row))
    print(f"{'ok' if r.ok else r.why} after {r.seconds} s")
    if not r.ok:
        print(r.tail())
    sys.exit(not r.ok)

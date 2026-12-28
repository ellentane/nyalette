# SPDX-License-Identifier: GPL-3.0-or-later
"""An invisible desktop with a real mouse: Hyprland inside an invisible KWin inside a sandbox.

Krita is one tile among others there, and its canvas is a window of its own. On a plain X server it isn't,
and mistakes stay hidden that way.

    with Desktop() as desktop:
        desktop.krita(job, out, drawing=...)

A job asks for what only a desktop can do with inside.desktop().
"""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import sandbox

PARTS = Path(__file__).parent / "hyprland"
NEEDED = "Hyprland", "kwin_wayland", "grim", "gcc", "wayland-scanner"


def missing():
    """what this computer lacks for it"""
    return [x for x in NEEDED if not shutil.which(x)] or ["/dev/dri"] * (not Path("/dev/dri").exists())


def mouse():
    """the program that moves and presses the mouse, built anew when its source has changed"""
    done, source = sandbox.CACHE / "mouse", PARTS / "mouse.c"
    if not done.exists() or done.stat().st_mtime < source.stat().st_mtime:
        with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as d:
            for kind, name in (("client-header", "virtual-pointer.h"), ("private-code", "virtual-pointer.c")):
                xml = str(PARTS / "virtual-pointer.xml")
                subprocess.run(["wayland-scanner", kind, xml, f"{d}/{name}"], check=True)
            code = [str(source), f"{d}/virtual-pointer.c", "-lwayland-client"]
            subprocess.run(["gcc", "-O1", "-w", "-I", d, "-o", f"{d}/mouse", *code], check=True)
            os.replace(f"{d}/mouse", done)
    return done


class Desktop:
    def __init__(self, size=(2560, 1600), neighbours=3):
        self.size, self.neighbours, self.pointer = size, neighbours, None

    def __enter__(self):
        sandbox.CACHE.mkdir(parents=True, exist_ok=True)
        pointer = mouse()
        self.folder = Path(tempfile.mkdtemp(prefix="desktop-", dir=sandbox.CACHE))
        self.runtime, home = self.folder / "run", self.folder / "home"
        self.runtime.mkdir(mode=0o700)
        home.mkdir()
        width, height = map(str, self.size)
        for name in ("neighbours.py", "session.sh"):
            shutil.copy(PARTS / name, home)
        config = (PARTS / "config.lua").read_text().replace("SIZE", f"{width}x{height}")
        (home / "config.lua").write_text(config)

        cmd = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-net", "--unshare-ipc"]
        cmd += ["--ro-bind", "/", "/", "--proc", "/proc"]
        cmd += ["--dev", "/dev", "--dev-bind", "/dev/dri", "/dev/dri"]
        cmd += ["--tmpfs", "/tmp", "--tmpfs", "/run", "--bind", str(self.runtime), "/run/test"]
        cmd += ["--tmpfs", "/home", "--tmpfs", "/root", "--tmpfs", "/mnt", "--bind", str(home), "/home/test"]
        cmd += ["--chdir", "/home/test", "--clearenv"]
        variables = {
            "HOME": "/home/test",
            "USER": "test",
            "PATH": "/usr/bin:/bin",
            "LANG": "en_US.UTF-8",
            "XDG_RUNTIME_DIR": "/run/test",
            "XDG_DATA_DIRS": "/usr/local/share:/usr/share",
            "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
            "PYTHONDONTWRITEBYTECODE": "1",
            "NEIGHBOURS": str(self.neighbours),
        }
        for name, value in variables.items():
            cmd += ["--setenv", name, value]
        cmd += ["dbus-run-session", "--", "kwin_wayland", "--virtual", "--width", width, "--height", height]
        cmd += ["--socket", "outer", "--no-lockscreen", "--no-global-shortcuts", "--no-kactivities"]
        cmd += ["--exit-with-session", "/home/test/session.sh"]
        with open(self.folder / "kwin.log", "wb") as log:
            self.process = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        end = time.monotonic() + 20
        while not (home / "ready").exists():
            if time.monotonic() > end or self.process.poll() is not None:
                log = (self.folder / "kwin.log").read_text(errors="replace")[-600:]
                self.__exit__()
                raise RuntimeError(f"the invisible desktop didn't start: {log}")
            time.sleep(0.05)
        self.env = os.environ | {"XDG_RUNTIME_DIR": str(self.runtime), "WAYLAND_DISPLAY": "wayland-1"}
        pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "text": True, "bufsize": 1}
        self.pointer = subprocess.Popen([str(pointer), width, height], env=self.env, **pipes)
        self.pointer.stdout.readline()
        if self.neighbours:  # so that Krita takes half of its place
            self.hyprland('dispatch hl.dsp.focus({ window = "title:window 1" })')
        return self

    def __exit__(self, *_):
        if self.pointer:
            self.pointer.stdin.close()
            self.pointer.wait()
        self.process.terminate()
        self.process.wait()
        shutil.rmtree(self.folder, ignore_errors=True)

    def hyprland(self, what):
        """asks Hyprland something, as hyprctl does"""
        # by way of the open folder, because the path is too long for a socket
        folder = os.open(next((self.runtime / "hypr").iterdir()), os.O_RDONLY)
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(3)
                s.connect(f"/proc/self/fd/{folder}/.socket.sock")
                s.sendall(what.encode())
                answer = b""
                while part := s.recv(65536):
                    answer += part
            return answer.decode(errors="replace")
        finally:
            os.close(folder)

    @contextmanager
    def serving(self, out):
        """does what a job asks for that has this folder"""
        over = threading.Event()

        def serve():
            while not over.is_set():
                for f in out.glob("desktop-*"):
                    self.do(json.loads(f.read_text()), out)
                    f.unlink()
                time.sleep(0.01)

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            yield
        finally:
            over.set()
            thread.join()

    def krita(self, job, out, **kw):
        """sandbox.krita() on this desktop"""
        with self.serving(Path(out)):
            return sandbox.krita(job, out, wayland=self.runtime / "wayland-1", **kw)

    def do(self, order, out):
        windows = json.loads(self.hyprland("j/clients"))
        (left, top), size = next((w["at"], w["size"]) for w in windows if "krita" in w["class"].lower())
        if "picture" in order:
            place = f"{left},{top} {size[0]}x{size[1]}"
            picture = str(out / f"{order['picture']}.png")
            subprocess.run(["grim", "-g", place, picture], env=self.env, check=True, capture_output=True)
        else:
            places = " ".join(f"{left + x} {top + y}" for x, y in order["press"])
            self.pointer.stdin.write(f"{'hold ' * order.get('hold', False)}{places}\n")
            self.pointer.stdout.readline()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Films Nyalette for its page: somebody with a mouse and a keyboard, in a throwaway Krita. The panel, the
helper, the worker and codex are the real ones, so what the film shows is what Nyalette does.

    uv run python tests/film.py record NAME OUT --live           asks the real model, for a cent or ten
    uv run python tests/film.py record NAME OUT --answer LOG     what it answered in that log (requests.jsonl)
                                                                 comes again, after as long as it took then
    uv run python tests/film.py cut NAME OUT PICTURE.webp        makes a moving picture out of it

It needs what the other tests need, and ffmpeg and xdotool.
"""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import install
import sandbox
from fake_model import FakeModel
from relay import Relay, on_this_computer

sys.path.insert(0, str(sandbox.REPO / "worker"))
from nyalette_worker.pictures import codex_settings, source

EXAMPLES = sandbox.REPO / "docs/examples"
BACK, WORDS, DIM, PINK = (27, 25, 31), (244, 238, 246), (128, 120, 134), (226, 112, 214)
STEPS = "Ask", "See", "Keep", "Undo"
SHARP = 2  # Krita is filmed this much larger, so that it is still sharp when the camera is close

# she paints for minutes. These parts of it are shown, from 0 for the first stroke to 1 for the last
PARTS = [[0, 0.06], [0.2, 0.25], [0.4, 0.46], [0.62, 0.67], [0.8, 0.85], [0.96, 1]]

# drawing: a file in docs/examples. acts: see krita/job_film.py. A place in time is the name of a mark, and
# seconds after it. fast: from, to, how many times faster. look: from when on the camera looks where.
# parts: from, to, and which parts of that are shown. from, to: what of all of it is shown. Below it are the
# four STEPS, with "steps" saying from when on which one is lit, or, with "says", what the panel says then
FILMS = {
    "remove": {
        "drawing": "lighthouse.ora",
        "active": "Paint Layer 1",
        "screen": "1280x800x20",
        "acts": [
            ["wait", 0.4],
            ["ask", "can u take out the boat with the stripy sail?"],
            ["wait", 1.6],
            ["before"],
            ["wait", 0.7],
            ["keep"],
            ["wait", 1.2],
            ["undo"],
            ["wait", 1.5],
            ["redo"],
            ["wait", 1.8],
        ],
        "fast": [["sign", 0.6, "showing", -0.4, 4]],
        "look": [["start", 0, "all"], ["typing", -0.5, "panel"], ["asked", 0.5, "all"]],
        "steps": [
            *(["start", 0, 0], ["showing", 0, 1], ["keep", -0.2, 2]),
            *(["undo", -0.3, 3], ["redo", -0.1, 2]),
        ],
    },
    "hats": {
        "drawing": "gnomes.ora",
        "screen": "1280x800x20",
        "acts": [
            ["wait", 0.4],
            ["ask", "swap the colors of their hats"],
            ["wait", 1.6],
            ["before"],
            ["wait", 0.7],
            ["keep"],
            ["wait", 1.2],
            ["undo"],
            ["wait", 1.5],
            ["redo"],
            ["wait", 1.8],
        ],
        "fast": [["sign", 0.6, "showing", -0.4, 4]],
        "look": [["start", 0, "all"], ["typing", -0.5, "panel"], ["asked", 0.5, "all"]],
        "steps": [
            *(["start", 0, 0], ["showing", 0, 1], ["keep", -0.2, 2]),
            *(["undo", -0.3, 3], ["redo", -0.1, 2]),
        ],
    },
    "locked": {
        "drawing": "locked.ora",
        "active": "Lines",
        "screen": "1280x800x10",
        "acts": [["ask", "why cant i draw on this??", "idle"], ["wait", 1.5]],
        "look": [["start", 0, "panel"]],
    },
    "paint": {
        "drawing": "canvas.ora",
        "screen": "1280x920x12",
        "acts": [
            ["wait", 0.6],
            ["ask", "paint a self-portrait"],
            ["wait", 3],
            ["keep"],
            ["wait", 3],
        ],
        "from": ["asked", -0.9],
        "to": ["kept", 1.6],
        "fast": [
            ["sign", 0.4, "Toning the canvas", 0, 40],
            ["Toning the canvas", 0, "Painting the details", 0, 12],
            ["Painting the details", 0, "showing", -0.6, 30],
        ],
        "look": [["start", 0, "all"], ["Imagining the picture", 0, "drawing"], ["showing", 0.3, "all"]],
        "says": True,
    },
    "person": {
        "drawing": "canvas.ora",
        "screen": "1280x800x10",
        "acts": [
            ["wait", 0.6],
            ["ask", "paint a manul in a really bad mood"],
            ["wait", 2.5],
            ["keep"],
            ["wait", 2.5],
        ],
        "from": ["asked", -0.9],
        "to": ["kept", 1.6],
        "fast": [
            ["sign", 0.4, "Sketching", 0, 40],
            ["Sketching", 0, "Painting", 0, 7],
            ["Painting", 0, "showing", -0.6, 7],
        ],
        "parts": ["Painting", "showing", PARTS],
        "look": [["start", 0, "all"]],
        "says": True,
    },
}


# ---- record
def record(film, out, *, live, answer, picture, timeout):
    home, model = Path(tempfile.mkdtemp(prefix="home-", dir=sandbox.CACHE)), None
    env = {"ACTS": json.dumps(film["acts"]), "SCREEN": film["screen"], "ACTIVE": film.get("active", "")}
    env |= {"XCURSOR_THEME": "breeze_cursors", "XCURSOR_SIZE": str(24 * SHARP), "QT_SCALE_FACTOR": str(SHARP)}
    screen = "x".join(str(int(n) * SHARP) for n in film["screen"].split("x")[:2])
    try:
        if not live:
            model = again(answer, picture)
            (home / "model").mkdir()
            (home / "model/config.toml").write_text(model.settings())
        there = {"CODEX_HOME": str(home / "model")} if model else {}
        gemini = live and install.gemini()
        pictures = None if gemini else on_this_computer(source({}, codex_settings(os.environ | there))[0])
        env |= {"PICTURES": str(pictures[1])} if pictures else {}
        with Relay(home, env=there, pictures=pictures, gemini=gemini):
            job, drawing = sandbox.REPO / "tests/krita/job_film.py", EXAMPLES / film["drawing"]
            how = {"timeout": timeout, "env": env, "screen": screen, "keep_home": home}
            r = sandbox.krita(job, out, drawing=drawing, **how)
        log = home / ".local/share/nyalette/log/requests.jsonl"
        if log.exists():
            shutil.copy(log, out)
    finally:
        if model:
            model.close()
        shutil.rmtree(home)
    print("filmed" if r.ok else f"{r.why}\n{r.tail()}", r.rows[-1] if r.rows else "")
    return r.ok


def again(log, picture):
    """a model that says what the real one said in this log, and takes as long as it did"""
    rows = [json.loads(x) for x in Path(log).read_text().splitlines()]
    rows = [r for r in rows if r["what"] == "answered"]
    old = [(r["answer"], r["seconds"]) for r in rows if "answer" in r]
    drawn = [r["seconds"] for r in rows if "picture" in r]

    def answers(_):
        said, seconds = old.pop(0)
        time.sleep(seconds)
        return said

    model = FakeModel(answers, picture=np.asarray(Image.open(picture).convert("RGB")) if picture else None)
    if picture:
        make = model.make
        model.make = lambda h: (time.sleep(drawn.pop(0)), make(h))
    return model


# ---- cut
class Cut:
    def __init__(self, film, out, wide, rate):
        self.film, self.out, self.rate = film, Path(out), rate
        rows = [json.loads(x) for x in (self.out / "log.jsonl").read_text().splitlines()]
        self.places = next(r for r in rows if r["what"] == "places")
        self.words = next(a[1] for a in film["acts"] if a[0] == "ask")
        self.marks = {}
        for r in rows:
            if r["what"] == "mark":
                times = sum(n.split()[0] == r["name"] for n in self.marks)
                self.marks[r["name"] + f" {times + 1}" * (times > 0)] = r["at"]
        w, h, self.filmed = map(int, film["screen"].split("x"))
        self.w, self.h = w * SHARP, h * SHARP
        self.size = wide, round(wide * self.h / self.w)
        self.foot = round(wide / 23) if film.get("steps") or film.get("says") else 0
        self.font = font(round(self.foot * 0.44)) if self.foot else None

    def when(self, mark, more):
        return self.marks[mark] + more

    def times(self):
        """for every picture of the result, when it was filmed"""
        t, end = (self.when(*self.film.get(k, [k2, 0])) for k, k2 in (("from", "start"), ("to", "end")))
        fast = [(self.when(a, b), self.when(c, d), n) for a, b, c, d, n in self.film.get("fast", [])]
        begin, done, parts = self.film.get("parts", ("start", "start", []))
        begin, done = self.when(begin, 0), self.when(done, 0)
        parts = [[begin + x * (done - begin) for x in part] for part in parts]
        while t < end:
            if begin <= t < done and not any(a <= t < b for a, b in parts):
                t = min((a for a, _ in parts if a > t), default=done)
            yield t
            t += next((n for a, b, n in fast if a <= t < b), 1) / self.rate

    def at(self, t, plan):
        """what the plan says for this moment"""
        return [what for mark, more, what in plan if self.when(mark, more) <= t][-1]

    def view(self, name):
        """the part of the screen that is looked at, as left, top, right, bottom"""
        if name == "all":
            return np.array([0.0, 0, self.w, self.h])
        x, y, w, h = self.places[name] if isinstance(name, str) else name
        high = max(h, w * self.h / self.w) * 1.04
        wide = high * self.w / self.h
        x = min(max(0, x + w / 2 - wide / 2), self.w - wide)
        y = min(max(0, y + h / 2 - high / 2), self.h - high)
        return np.array([x, y, x + wide, y + high])

    def pictures(self):
        command = ["ffmpeg", "-v", "error", "-i", str(self.out / "film.mkv"), "-vf", f"fps={self.filmed}"]
        p = subprocess.Popen([*command, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        ask = ["ffprobe", "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0"]
        said = subprocess.run([*ask, str(self.out / "film.mkv")], capture_output=True, text=True, check=True)
        first, number, frame = float(said.stdout), -1, None
        eye = wanted = self.view("all")  # it follows itself, so it starts and stops softly
        for t in self.times():
            while number < round((t - first) * self.filmed):
                data = p.stdout.read(self.w * self.h * 3)
                if len(data) < self.w * self.h * 3:
                    break
                frame, number = data, number + 1
            goal, ease = self.view(self.at(t, self.film["look"])), 1 - math.exp(-6.5 / self.rate)
            wanted = wanted + (goal - wanted) * ease
            eye = goal if np.abs(eye - goal).max() < 0.8 else eye + (wanted - eye) * ease
            im = Image.frombytes("RGB", (self.w, self.h), frame)
            im = im.resize(self.size, Image.Resampling.LANCZOS, box=tuple(eye))
            yield self.under(im, t)
        p.kill()

    def under(self, im, t):
        """with a line of words below it, and what is faster than it was"""
        if not self.foot:
            return im
        whole = Image.new("RGB", (im.width, im.height + self.foot), BACK)
        whole.paste(im)
        d, y, x = ImageDraw.Draw(whole), im.height + self.foot / 2, self.foot * 0.6
        now = self.at(t, self.film["steps"]) if self.film.get("steps") else None
        if now is None:
            works = self.when("sign", 0) <= t < self.when("showing", 0)
            said = max((at, name) for name, at in self.marks.items() if at <= t)[1] if works else None
            d.text((x, y), said or f"“{self.words}”", WORDS, self.font, anchor="lm")
        for i, word in enumerate(STEPS if now is not None else ()):
            d.text((x, y), word, WORDS if i == now else DIM, self.font, anchor="lm")
            w = d.textlength(word, self.font)
            if i == now:
                d.rounded_rectangle((x, y + self.foot * 0.29, x + w, y + self.foot * 0.35), 2, PINK)
            x += w + self.foot * 0.9
        for a, b, c, e, n in self.film.get("fast", []):
            if self.when(a, b) <= t < self.when(c, e):
                how = f"{n} times faster" + ", and parts left out" * (self.film.get("parts", [""])[0] == a)
                d.text((im.width - self.foot * 0.6, y), how, DIM, self.font, anchor="rm")
        return whole


def font(size):
    ask = ["fc-match", "-f", "%{file}", "Rubik:medium"]
    f = ImageFont.truetype(subprocess.run(ask, capture_output=True, text=True, check=True).stdout, size)
    if f.getname()[0] == "Rubik":
        f.set_variation_by_axes([500])
    return f


def cut(film, out, to, wide, rate, quality):
    pictures, p, count = Cut(film, out, wide, rate), None, 0
    for im in pictures.pictures():
        if p is None:
            take = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{im.width}x{im.height}", "-r", str(rate)]
            how = ["-c:v", "libwebp_anim", "-q:v", str(quality), "-compression_level", "5", "-loop", "0"]
            if Path(to).suffix == ".mp4":  # for the website. Its sides have to be even
                how = ["-c:v", "libx264", "-crf", str(100 - quality), "-pix_fmt", "yuv420p", "-an"]
                how += ["-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2", "-movflags", "+faststart"]
            command = ["ffmpeg", "-v", "error", "-y", *take, "-i", "-", *how, str(to)]
            p = subprocess.Popen(command, stdin=subprocess.PIPE)
        p.stdin.write(im.tobytes())
        count += 1
    p.communicate()
    print(f"{to}: {count / rate:.1f} s, {im.width}x{im.height}, {Path(to).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("do", choices=["record", "cut"])
    a.add_argument("name", choices=FILMS)
    a.add_argument("out", type=Path)
    a.add_argument("to", type=Path, nargs="?")
    a.add_argument("--live", action="store_true")
    a.add_argument("--answer", type=Path, metavar="LOG")
    a.add_argument("--picture", type=Path, help="the guide for a painting, when nothing is live")
    a.add_argument("--timeout", type=int, default=600)
    a.add_argument("--wide", type=int, default=1280)
    a.add_argument("--rate", type=int, default=20)
    a.add_argument("--quality", type=int, default=78)
    x = a.parse_args()
    if x.do == "cut":
        cut(FILMS[x.name], x.out, x.to, x.wide, x.rate, x.quality)
    elif x.live == bool(x.answer):
        a.error("either --live or --answer")
    else:
        how = {"live": x.live, "answer": x.answer, "picture": x.picture, "timeout": x.timeout}
        raise SystemExit(not record(FILMS[x.name], x.out, **how))

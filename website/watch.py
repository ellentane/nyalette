# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes what the website plays out of everything that happened on her screen: every stroke, also those that
she took back, where she looked, how the page was turned, and what she was up to.

    uv run python -m website.watch EVENTS OUT --title "..." --typed "..."

EVENTS is what the artist tells while she paints, one pickle after the other. Of every stroke it has the
pixels before and after, so the canvas can be put together as it was at any moment. About seventy such moments
go into the file, and only what has changed since the one before. In between, the page draws the strokes.

OUT.json   size, words, and where in OUT.bin everything is
OUT.bin    the strokes and views, packed with deflate, and then the pictures, as WebP

and the same small files that pack.py makes: OUT.webp, OUT-film.webp, OUT-large.webp, OUT-guide.webp
"""

import argparse
import json
import pickle
import re
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

from website.pack import (
    CLOSE,
    GRID,
    STAGES,
    USUAL,
    WALL,
    WIDTH,
    beside,
    changes,
    packed,
    smaller,
    straight,
    strip,
)

MOMENTS = 70
TICKS = 50  # in a second of hers
FOREVER = 0xFFFFFFFF
PAUSE = 0.5  # seconds that a pause of hers may last on the website
SKETCH = (
    0.22  # this part of the playing time goes to the sketch, which is done quickly and has the most to see
)
PACE = 800  # steps of the playing time
WHATS = """darker|lighter|warmer|colder|stronger colour|greyer|larger|smaller|move it|more detail|simpler|\
softer edge|paint it again"""
KINDS = {  # what she says when she begins with something, and what the page calls it
    "a guideline": "Guidelines",
    "where it goes": "Where everything goes",
    "draw it properly": "The drawing",
    "one big shape": "Big shapes",
    "light and shadow": "Light and shadow",
    "work out the form": "Forms",
    "details": "Details",
    "the smallest things": "The smallest things",
}


def load(file):
    with open(file, "rb") as f:
        while True:
            try:
                yield pickle.load(f)
            except EOFError:
                return


class Canvas:
    """the layers, and what they look like on top of each other"""

    def __init__(self, w, h):
        self.w, self.h, self.pages, self.order = w, h, {}, []
        self.seen, self.old = np.full((h, w, 3), 255, np.uint8), []

    def layer(self, number, below):
        self.order = [n for n in self.order if n != number]
        self.order.insert(self.order.index(below) if below in self.order else len(self.order), number)
        self.old.append((0, 0, self.w, self.h))

    def change(self, number, rect, patch):
        if number not in self.pages:
            self.pages[number] = np.zeros((self.h, self.w, 4), np.uint8)
            if number not in self.order:
                self.order.append(number)
        x0, y0, x1, y1 = rect
        self.pages[number][y0:y1, x0:x1] ^= np.frombuffer(zlib.decompress(patch), np.uint8).reshape(
            y1 - y0, x1 - x0, 4
        )
        self.old.append(rect)

    def picture(self):
        if self.old:
            x0, y0, x1, y1 = (f(r[i] for r in self.old) for i, f in enumerate((min, min, max, max)))
            out = np.full((y1 - y0, x1 - x0, 3), 255, np.float32)
            for n in self.order:
                if n in self.pages:
                    part = self.pages[n][y0:y1, x0:x1].astype(np.float32)
                    out += (part[..., :3] - out) * (part[..., 3:] / 255)
            self.seen[y0:y1, x0:x1], self.old = out.round(), []
        return self.seen.copy()


def ticks(seconds):
    return np.round(np.asarray(seconds, float) * TICKS).astype(np.int64)


def pace(strokes, views, end):
    """her time at every step of the playing time"""
    busy = sorted([(s["start"], s["start"] + s["took"]) for s in strokes] + [(v[0], v[0]) for v in views])
    hers, ours = [0.0], [0.0]
    for begins, ends in [*busy, (end, end)]:
        for to, most in ((begins, PAUSE), (ends, np.inf)):
            if to > hers[-1]:
                ours.append(ours[-1] + min(most, to - hers[-1]))
                hers.append(to)
    hers, ours = np.array(hers), np.array(ours)
    paint = next((s["start"] for s in strokes if s["brush"] != "pencil"), 0.0)
    until = np.interp(paint, hers, ours)
    if until > 0:
        ours = np.where(
            ours <= until, SKETCH * ours / until, SKETCH + (1 - SKETCH) * (ours - until) / (ours[-1] - until)
        )
    return np.interp(np.linspace(0, 1, PACE + 1), ours / ours[-1], hers)


def told(events):
    """all strokes, with the moment when each is taken back, and everything else by its kind"""
    strokes, there, rest = [], [], {"view": [], "say": [], "jobs": []}  # there: what can still be taken back
    for what, start, took, *more in events:
        if what == "stroke":
            number, brush, opacity, those, rect, patch = more
            new = [
                {
                    "points": points,
                    "size": size,
                    "colour": colour,
                    "start": begins,
                    "took": lasts,
                    "brush": brush,
                    "opacity": opacity,
                    "gone": None,
                }
                for points, size, colour, begins, lasts in those
            ]
            strokes += new
            there.append(new)
            rest["jobs"].append((start + took, "change", (number, rect, patch), len(strokes)))
        elif what == "undo":
            for s in there.pop():
                s["gone"] = start
            rest["jobs"].append((start, "change", tuple(more), len(strokes)))
        elif what in ("fill", "lasso"):
            number, *_, rect, patch = more
            there.append([])
            rest["jobs"].append((start + took, "whole", (number, rect, patch), len(strokes)))
        elif what == "layer":
            number, _, _, below, _ = more
            rest["jobs"].append((start, "layer", (number, below), len(strokes)))
        elif what == "view":
            rest["view"] += [(start + s[0], *s[1:]) for s in more[1]]
        elif what == "say":
            rest["say"].append((start, more[0]))
    return strokes, rest


def moments(strokes, jobs):
    """after which of the jobs there is a picture: about as much happens between two of them everywhere, a
    change of the whole page has one of its own, and no stroke is there that is going to be taken back"""
    passing = []
    for s in strokes:
        if s["gone"] is not None:
            passing.append((s["start"], s["gone"]))
    passing = np.array(passing or [(-1, -1)])
    much = []
    for _, kind, more, _ in jobs:
        rect = more[1] if kind != "layer" else None
        much.append(0 if rect is None else 1 + ((rect[2] - rect[0]) * (rect[3] - rect[1])) ** 0.5 / 60)
    way = np.cumsum(much) / sum(much)
    clear = np.array([not ((passing[:, 0] <= t + 1e-6) & (passing[:, 1] > t + 1e-6)).any() for t, *_ in jobs])
    good = np.flatnonzero(clear)
    wanted = {int(good[np.abs(way[good] - v).argmin()]) for v in np.linspace(0, 1, MOMENTS)}
    return sorted(wanted | {i for i, j in enumerate(jobs) if j[1] == "whole"} | {len(jobs) - 1})


def minded(says):
    """what bothers her when she steps back, in her own words, and everything else that she says"""
    thinks, rest = [], []
    for t, text in says:
        found = re.fullmatch(rf"(.+), ({WHATS}): (.+)", text)
        (thinks if found else rest).append((t, found[3].strip() if found else text))
    return thinks, rest


def stages(says, hers):
    """when each kind of work begins, in parts of the playing time"""
    found = {}
    for t, text in says:
        for what, name in KINDS.items():
            if text.startswith(what + ":") or text.endswith(": " + what):
                found.setdefault(name, t)
    at = {name: float(np.interp(t, hers, np.linspace(0, 1, len(hers)))) for name, t in found.items()}
    return [[name, 0, round(u, 4)] for name, u in sorted(at.items(), key=lambda x: x[1])]


def pack(events, **about):
    events = list(events)
    w, h = events[0][3:5]
    strokes, rest = told(events)
    jobs, long = rest["jobs"], max(w, h)
    end = max(e[1] + e[2] for e in events)
    lines = []
    for s in strokes:
        light, hard = WIDTH.get(s["brush"], USUAL)
        p = np.asarray(s["points"], float)
        wide = s["size"] * (light + (hard - light) * p[:, 2].clip(0, 1))
        lines.append(straight(np.column_stack([p[:, :2], wide]) / long, CLOSE)[:255])
    counts = np.uint8([len(p) for p in lines])
    points = np.concatenate(lines)
    xy = (points[:, :2] * GRID).round().astype(np.int32).clip(-GRID // 2, GRID * 3 // 2)
    first = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(int)
    step = np.diff(xy, axis=0, prepend=xy[:1] * 0)
    step[first[1:]] = xy[first[1:]] - xy[first[:-1]]
    start = ticks([s["start"] for s in strokes])
    gone = np.array(
        [
            0 if s["gone"] is None else max(1, ticks(s["gone"]) - a)
            for s, a in zip(strokes, start, strict=True)
        ],
        np.uint32,
    )
    brushes = sorted({s["brush"] for s in strokes})
    views = np.array([v[:5] for v in rest["view"]], float)
    shown = np.round(views[:, 1:] * (4, 4, 4096, 50)).astype(np.int32)
    parts = {
        "counts": counts,
        "x": step[:, 0].astype(np.int16),
        "y": step[:, 1].astype(np.int16),
        "wide": (np.log2((points[:, 2] * GRID).clip(1)) * 18).round().clip(0, 255).astype(np.uint8),
        "colour": np.array([(128, 128, 128) if s["colour"] is None else s["colour"] for s in strokes])
        .astype(np.uint8)
        .T,
        "plain": np.uint8(
            [s["colour"] is not None and s["brush"] not in ("blender", "smudge") for s in strokes]
        ),
        "when": np.diff(start, prepend=0).astype(np.uint16),
        "took": ticks([s["took"] for s in strokes]).clip(1, 65535).astype(np.uint16),
        "gone": gone,
        "brush": np.uint8([brushes.index(s["brush"]) for s in strokes]),
        "dense": np.uint8([round(255 * s["opacity"]) for s in strokes]),
        "moved": np.diff(ticks(views[:, 0]), prepend=0).astype(np.uint16),
        "view": np.diff(shown, axis=0, prepend=0).astype(np.int32).T,
        "mirrored": np.uint8([bool(v[5]) for v in rest["view"]]),
    }
    blob, where = b"", {}
    for name, numbers in parts.items():
        data = packed(numbers)
        where[name], blob = [len(blob), len(data)], blob + data
    pick, canvas, pictures, after = (
        set(moments(strokes, jobs)),
        Canvas(w, h),
        [np.full((h, w, 3), 255, np.uint8)],
        [(0, 0)],
    )
    for i, (at, kind, more, n) in enumerate(jobs):
        canvas.layer(*more) if kind == "layer" else canvas.change(*more)
        if i in pick:
            pictures.append(canvas.picture())
            after.append((int(ticks(at)), n))
    stills = []
    for (at, n), (rect, data) in zip(after, changes(pictures), strict=True):
        stills.append([at, n, *rect, len(blob), len(data)])
        blob += data
    hers = pace(strokes, rest["view"], end)
    thinks, says = minded(rest["say"])
    here = np.interp([s["start"] for s in strokes], hers, np.linspace(0, 1, len(hers)))
    coloured = [
        (p, None if s["colour"] is None else np.array(s["colour"], float), s["brush"], "", u)
        for p, s, u in zip(lines, strokes, here, strict=True)
    ]
    return (
        about
        | {
            "w": w,
            "h": h,
            "ticks": TICKS,
            "end": int(ticks(end)) + 1,
            "strokes": len(strokes),
            "undone": int((gone > 0).sum()),
            "points": len(points),
            "grid": GRID,
            "brushes": brushes,
            "says": [[int(ticks(t)), text] for t, text in says],
            "thinks": [[int(ticks(t)), text] for t, text in thinks],
            "stages": stages(says, hers),
            "parts": where,
            "pictures": stills,
            "strip": strip(coloured, 1),
            "pace": np.diff(ticks(hers), prepend=0).tolist(),
        },
        blob,
        film(pictures, np.interp([at for at, _ in after], ticks(hers), np.linspace(0, 1, len(hers)))),
        pictures[-1],
    )


def film(pictures, when):
    """ten of them side by side, as far apart as they are on the page. when: in parts of the playing time"""
    return beside([pictures[int(np.abs(when - u).argmin())] for u in np.linspace(0, 1, STAGES + 1)[1:]])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("events", type=Path)
    p.add_argument("out", type=Path)
    for name in ("title", "typed"):
        p.add_argument(f"--{name}", default="")
    for name in ("painted", "guide"):
        p.add_argument(f"--{name}", type=Path)
    a = p.parse_args()
    about, blob, short, last = pack(load(a.events), title=a.title, typed=a.typed)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.with_suffix(".bin").write_bytes(blob)
    a.out.with_suffix(".json").write_text(json.dumps(about, separators=(",", ":"), ensure_ascii=False))
    large = Image.open(a.painted).convert("RGB") if a.painted else Image.fromarray(last)
    pictures = {"": (smaller(large, WALL), 80), "-film": (short, 62), "-large": (large, 72)}
    if a.guide:
        pictures["-guide"] = smaller(Image.open(a.guide).convert("RGB"), 1200), 72
    for name, (picture, quality) in pictures.items():
        picture.save(a.out.with_name(f"{a.out.name}{name}.webp"), quality=quality, method=6)
    print(
        f"{about['strokes']} strokes, {about['undone']} taken back, {len(about['pictures'])} pictures, "
        f"{len(blob) / 1e6:.2f} MB"
    )

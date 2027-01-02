# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes what the website plays out of a recording: two small files for a painting.

    uv run python website/pack.py RECORDING OUT --title "..." --typed "..." --style oil

RECORDING.pickle has every stroke and up to 128 real pictures of the canvas. About forty of them go into the
file. Of each there is only what has changed since the one before, so all of them together are hardly larger
than one or two whole pictures. In between, the page draws the strokes, and each uncovers the next picture.

OUT.json        size, words, stages, the colours of the paint over time, and where in OUT.bin everything is
OUT.bin         the strokes, packed with deflate, and then the pictures, as WebP
OUT.webp        the finished painting, small, for the wall
OUT-film.webp   ten stages of it side by side, for when the mouse is on it
OUT-large.webp  with --painted FILE: all of its pixels, for the magnifying glass
OUT-guide.webp  with --guide FILE: the picture that it follows
"""

import argparse
import io
import json
import pickle
import zlib
from itertools import pairwise
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

PICTURES = 42
CHANGED = 2  # levels of 255; what differs by less than this hasn't been painted on
DRIFTED = 8  # and what has changed in such small steps by this much is sent all the same
GOOD, LAST = 62, 84  # how good the pictures are, and the last one, from 0 to 100
GRID = 16383  # steps along the longer side for the points of a stroke
CLOSE = 0.5 / 1200  # a point that is no further than this from a straight line isn't needed
COLUMNS, ROWS = 360, 5  # of the strip that shows the paint over time
WALL, FILM, STAGES = 800, 400, 10  # the longer side on the wall, and of one stage; how many stages

# how wide a brush really paints, as a part of its size, when it is pressed lightly and when hard
WIDTH = {
    "pencil": (0.5, 1),
    "ink": (0.3, 1),
    "air": (0.8, 0.8),
    "blender": (0.7, 0.9),
    "flat": (0.7, 0.9),
}
USUAL = 0.55, 1.0


def straight(points, close):
    """the points that a line needs: Douglas and Peucker's way"""
    keep, left = np.zeros(len(points), bool), [(0, len(points) - 1)]
    keep[[0, -1]] = True
    while left:
        a, b = left.pop()
        if b - a < 2:
            continue
        way, off = points[b, :2] - points[a, :2], points[a + 1 : b, :2] - points[a, :2]
        long = float(np.hypot(*way))
        far = np.hypot(*off.T) if long < 1e-6 else np.abs(off[:, 0] * way[1] - off[:, 1] * way[0]) / long
        far = np.maximum(
            far,
            0.25 * np.abs(points[a + 1 : b, 2] - np.interp(np.arange(a + 1, b), (a, b), points[[a, b], 2])),
        )
        i = int(far.argmax())
        if far[i] > close:
            keep[a + 1 + i] = True
            left += [(a, a + 1 + i), (a + 1 + i, b)]
    return points[keep]


def strokes_of(record):
    """every stroke as points with a width, parts of the longer side, its colour and when it was made"""
    long = max(record["w"], record["h"])
    for seconds, does, brush, _, strokes in record["batches"]:
        light, hard = WIDTH.get(brush, USUAL)
        for points, size, colour in strokes:
            wide = size * (light + (hard - light) * points[:, 2].clip(0, 1))
            line = np.column_stack([points[:, :2], wide]) / long
            rgb = None if colour is None else np.clip(np.asarray(colour, float), 0, 255)
            yield straight(line, CLOSE)[:255], rgb, brush, does, seconds


def packed(numbers):
    """differences are small, and small numbers pack well"""
    return zlib.compress(np.asarray(numbers).tobytes(), 9)[2:-4]  # without the frame, as "deflate-raw"


def chosen(pictures, seconds):
    """about forty of the pictures, so that about as much happens between two of them everywhere"""
    small = [p[::6, ::6].astype(np.int16) for _, p in pictures]
    much = np.array([0, *(np.abs(b - a).mean() for a, b in pairwise(small))])
    at = np.array([seconds[max(0, n - 1)] for n, _ in pictures], float)
    way = np.cumsum(much) / max(much.sum(), 1e-6) + (at - at[0]) / max(float(np.ptp(at)), 1e-6)
    wanted = np.linspace(way[0], way[-1], PICTURES)
    return sorted({int(np.abs(way - v).argmin()) for v in wanted} | {0, len(pictures) - 1})


def webp(pixels, quality):
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "WEBP", quality=quality, method=4, alpha_quality=100, exact=False)
    return out.getvalue()


def apart(a, b):
    return np.abs(a.astype(np.int16) - b.astype(np.int16)).max(2)


def changes(pictures):
    """for every picture what the page has to put over the one before: where, and as a WebP"""
    before = np.full_like(pictures[0], 255)
    sent = before.copy()  # what each place looked like when it was sent
    for picture in pictures:
        last = picture is pictures[-1]
        new = (apart(picture, before) > CHANGED) | (apart(picture, sent) > DRIFTED) | last
        new = ndi.binary_dilation(ndi.binary_closing(new, iterations=2) | new)
        before = picture
        if not new.any():
            yield [0, 0, 0, 0], b""
            continue
        ys, xs = np.nonzero(new.any(1))[0], np.nonzero(new.any(0))[0]
        y, x, y1, x1 = int(ys[0]), int(xs[0]), int(ys[-1]) + 1, int(xs[-1]) + 1
        part, mask = picture[y:y1, x:x1], new[y:y1, x:x1]
        data = webp(part if mask.all() else np.dstack([part, np.uint8(255 * mask)]), LAST if last else GOOD)
        sent[y:y1, x:x1][mask] = part[mask]
        yield [x, y, x1 - x, y1 - y], data


def strip(strokes, seconds):
    """the paint over time: for each moment the colours that were used, the lightest above"""
    moments = [[] for _ in range(COLUMNS)]
    for line, rgb, brush, _, at in strokes:
        if rgb is not None and brush != "blender":
            long = float(np.hypot(*np.diff(line[:, :2], axis=0).T).sum())
            much = line[:, 2].mean() * (0.02 + long)
            moments[min(COLUMNS - 1, int(at / seconds * COLUMNS))].append(
                (-rgb @ (0.3, 0.59, 0.11), much, rgb)
            )
    found, now = [], ["f1f0f6"] * ROWS
    for used in moments:
        if used:
            used.sort(key=lambda u: u[0])
            share = np.cumsum([u[1] for u in used]) / sum(u[1] for u in used)
            rows = [int(np.searchsorted(share, (r + 0.5) / ROWS)) for r in range(ROWS)]
            now = [bytes(used[i][2].round().astype(np.uint8)).hex() for i in rows]
        found.append(now)
    return found


def pack(record, **about):
    strokes = list(strokes_of(record))
    ends = np.cumsum([len(b[4]) for b in record["batches"]])
    seconds = [b[0] for b in record["batches"]]
    all = seconds[-1] + 0.5
    pick = chosen(record["pictures"], seconds)
    pictures = [record["pictures"][i] for i in pick]
    counts = np.uint8([len(s[0]) for s in strokes])
    points = np.concatenate([s[0] for s in strokes])
    xy = (points[:, :2] * GRID).round().astype(np.int32).clip(-GRID // 2, GRID * 3 // 2)
    first = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(int)
    step = np.diff(xy, axis=0, prepend=xy[:1] * 0)
    step[first[1:]] = xy[first[1:]] - xy[first[:-1]]  # a stroke begins close to where the one before began
    wide = (np.log2((points[:, 2] * GRID).clip(1)) * 18).round().clip(0, 255).astype(np.uint8)
    grey = np.array([(128, 128, 128) if s[1] is None else s[1] for s in strokes]).round().astype(np.uint8)
    plain = np.uint8([s[1] is not None for s in strokes])  # what only blends has no colour
    when = np.uint16(np.array([s[4] for s in strokes]) / all * 65535)
    parts = {
        "counts": counts, "x": step[:, 0].astype(np.int16), "y": step[:, 1].astype(np.int16), "wide": wide,
        "colour": grey.T, "plain": plain, "when": np.diff(when.astype(np.int32), prepend=0).astype(np.uint16),
    }  # fmt: skip
    blob, where = b"", {}
    for name, numbers in parts.items():
        data = packed(numbers)
        where[name], blob = [len(blob), len(data)], blob + data
    shown = []
    for (n, _), (rect, data) in zip(pictures, changes([p for _, p in pictures]), strict=True):
        after = int(ends[n - 1]) if n else 0
        shown.append([after, *rect, len(blob), len(data)])
        blob += data
    stages = []
    for s, (_, _, _, does, at) in enumerate(strokes):
        if not stages or stages[-1][0] != does:
            stages.append([does, s, round(at / all, 4)])
    h, w = pictures[0][1].shape[:2]
    return about | {
        "w": w, "h": h, "seconds": round(all), "strokes": len(strokes), "points": len(points), "grid": GRID,
        "stages": stages, "parts": where, "pictures": shown, "strip": strip(strokes, all),
    }, blob  # fmt: skip


def smaller(picture, long):
    """as wide as it has to be, so that its longer side is this long"""
    k = min(1, long / max(picture.size))
    size = round(picture.width * k), round(picture.height * k)
    return picture.resize(size, Image.Resampling.LANCZOS) if k < 1 else picture


def film(record):
    """ten of the pictures side by side. The last is the finished one"""
    pick = chosen(record["pictures"], [b[0] for b in record["batches"]])
    # without the first, which is an empty canvas
    at = np.linspace(0, len(pick) - 1, STAGES + 1).round().astype(int)[1:]
    return beside([record["pictures"][pick[i]][1] for i in at])


def beside(pictures):
    """all of them in one, side by side"""
    stages = [smaller(Image.fromarray(p), FILM) for p in pictures]
    w, h = stages[0].size
    strip = Image.new("RGB", (w * len(stages), h))
    for i, stage in enumerate(stages):
        strip.paste(stage, (i * w, 0))
    return strip


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("recording", type=Path)
    p.add_argument("out", type=Path)
    for name in ("title", "typed", "style"):
        p.add_argument(f"--{name}", default="")
    for name in ("painted", "guide"):
        p.add_argument(f"--{name}", type=Path)
    a = p.parse_args()
    record = pickle.loads(a.recording.read_bytes())
    about, blob = pack(record, title=a.title, typed=a.typed, style=a.style)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    pictures = {
        "": (smaller(Image.fromarray(record["pictures"][-1][1]), WALL), 80),
        "-film": (film(record), 62),
    }
    if a.painted:
        pictures["-large"] = Image.open(a.painted).convert("RGB"), 68
    if a.guide:
        pictures["-guide"] = smaller(Image.open(a.guide).convert("RGB"), 1200), 72
    for name, (picture, quality) in pictures.items():
        picture.save(a.out.with_name(f"{a.out.name}{name}.webp"), quality=quality, method=6)
    a.out.with_suffix(".bin").write_bytes(blob)
    a.out.with_suffix(".json").write_text(json.dumps(about, separators=(",", ":"), ensure_ascii=False))
    small = len(zlib.compress(a.out.with_suffix(".json").read_bytes()))
    print(
        f"{about['strokes']} strokes, {len(about['pictures'])} pictures, {(len(blob) + small) / 1e6:.2f} MB"
    )

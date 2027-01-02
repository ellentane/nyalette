# SPDX-License-Identifier: GPL-3.0-or-later
"""How a pencil draws fur: a calm contour with a few tufts on it, and dark stripes in two or three
strokes side by side."""

import itertools

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from .curves import even, length, normals


def bow(a, c, b, n=9):
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * a + 2 * t * (1 - t) * c + t**2 * b


def locks(base, v, chance, many=None):
    """a tuft in one stroke: pointed locks one behind the other along `base`, a piece of a contour. Each
    leaves the contour slowly, as the fur lies, and comes back from its tip in a short notch. v: from a
    root to a tip"""
    if (base[-1] - base[0]) @ v < 0:
        base = base[::-1]
    whole = length(base)
    way = (base[-1] - base[0]) / max(1e-6, float(np.linalg.norm(base[-1] - base[0])))
    out = np.float32([-way[1], way[0]])
    out = out if out @ v > 0 else -out
    steep = float(np.clip(abs(v @ out) / max(1e-6, float(np.linalg.norm(v))), 0.35, 1))
    n = many or int(chance.integers(2, 4))
    cut = np.r_[0, np.cumsum(chance.dirichlet([9] * n))]

    def at(t):
        return np.float32([np.interp(t, np.linspace(0, 1, len(base)), base[:, i]) for i in (0, 1)])

    line = []
    for i in range(n):
        a, b = at(cut[i]), at(cut[i + 1])
        wide = (cut[i + 1] - cut[i]) * whole
        high = float(np.clip(0.9 * abs(v @ out), 0.22 * wide, 0.7 * wide)) * chance.uniform(0.7, 1.15)
        tip = b + high * out + wide * (0.36 - 0.4 * steep) * way
        start = line[-1][-1] if line else a
        line.append(bow(start, start + (0.55 * wide * (1 - 0.4 * steep)) * way + 0.16 * high * out, tip, 12))
        root = b - 0.16 * wide * way - 0.1 * high * out if i < n - 1 else b
        line.append(bow(tip, root + 0.45 * (tip - root) + 0.1 * high * way * (1 - steep), root, 6)[1:])
    return np.concatenate(line)


def haired(strokes, tall, chance, size):
    """contours of fur: the calm line stops where a tuft stands and goes on behind it, and a long one is
    drawn in more than one sweep. size: how large the part of a stroke is"""
    tufts = [s for s in strokes if s["how"] == "tuft"]
    lines = [s for s in strokes if s["how"] != "tuft"]
    if not tufts:
        return strokes
    trees = [
        cKDTree(s["p"]) if s["kind"] == "line" and s["how"] == "curve" and len(s["p"]) > 8 else None
        for s in lines
    ]
    holes, alone, out, taken = [[] for _ in lines], [], [], []
    for s in sorted(tufts, key=lambda s: -length(s["p"])):
        root, v = s["p"][0], s["p"][-1] - s["p"][0]
        long = float(np.linalg.norm(v))
        one = max(13.0, min(1.3 * long, 0.065 * tall, 0.2 * size(s)))  # how wide one lock is
        one = max(one, min(0.026 * tall, 0.2 * size(s)))
        if any(np.linalg.norm(root - q) < 0.45 * (one + other) for q, other in taken):
            continue
        taken.append((root, one))
        d, i = min(((t.query(root)[0], i) for i, t in enumerate(trees) if t), default=(1e9, 0))
        if d < 0.7 * one + 8 and len(lines):
            p = lines[i]["p"]
            step = length(p) / (len(p) - 1)
            for many in range(
                min(int(chance.integers(2, 4)), int(0.6 * length(p) / one)), 0, -1
            ):  # fewer where others stand near
                half = int(many * one / step / 2)
                m = min(max(int(trees[i].query(root)[1]), half), len(p) - 1 - half)
                if all(m + half <= a or m - half >= b for a, b, *_ in holes[i]):
                    holes[i].append((m - half, m + half, v, s, many))
                    break
            continue
        across, v = np.float32([-v[1], v[0]]) / max(1e-6, long), v * max(1, 0.03 * tall / max(1e-6, long))
        for j in (-1, 0, 1):
            a, tip = (
                root + across * 0.38 * one * (j + chance.normal(0, 0.15)),
                root + v * chance.uniform(0.7, 1.1) + across * 0.5 * one * (j + chance.normal(0, 0.2)),
            )
            alone.append(
                {
                    **s,
                    "p": bow(a, a + 0.5 * v - across * 0.12 * long * (j or 1), tip),
                    "how": "fur",
                    "what": "hair",
                }
            )
    for s, cuts in zip(lines, holes, strict=True):
        p, last, step = s["p"], 0, length(s["p"]) / (len(s["p"]) - 1)
        for a, b, v, tuft, many in [*sorted(cuts, key=lambda c: c[0]), (len(p) - 1, None, None, None, 0)]:
            piece = p[max(0, last - int(4 / step) * (last > 0)) : a + 1]
            if length(piece) > 0.02 * tall or not cuts:
                out += [{**s, "p": q} for q in sweeps(piece, tall, chance, bool(cuts))]
            if b is not None:
                out.append(
                    {
                        **tuft,
                        "p": locks(p[a : b + 1], v, chance, many),
                        "weight": max(s["weight"], tuft["weight"]),
                        "how": "fur",
                        "what": "tuft",
                        "of": s["of"],
                    }
                )
                last = b
    return out + alone


def sweeps(p, tall, chance, fur):
    """a long calm contour in two or three strokes that overlap"""
    n = min(3, round(length(p) / (0.42 * tall))) if fur else 1
    if n < 2:
        return [p]
    cut = np.clip(np.cumsum(chance.dirichlet([9] * n))[:-1], 0.15, 0.85) * (len(p) - 1)
    over = 0.02 * tall / (length(p) / (len(p) - 1))
    ends = [0, *cut, len(p) - 1]
    return [
        p[max(0, int(a - over * (i > 0))) : int(b + over * (i < n - 1)) + 1]
        for i, (a, b) in enumerate(itertools.pairwise(ends))
    ]


def striped(s, light, chance):
    """a dark stripe has a width: two or three strokes side by side that meet at its ends, instead of one"""
    p = even(s["p"], 3)
    if len(p) < 6:
        return [s]
    n, off = normals(p), np.arange(-14, 15)
    at = p[:, None] + n[:, None] * off[None, :, None]
    row = ndi.map_coordinates(light, at[..., ::-1].transpose(2, 0, 1), order=1, mode="nearest").mean(0)
    mid = int(row[9:20].argmin()) + 9
    sides = [row[:mid].max(), row[mid + 1 :].max()]
    dark = row < (row[mid] + min(sides)) / 2
    a, b = mid, mid
    while a > 0 and dark[a - 1]:
        a -= 1
    while b < len(row) - 1 and dark[b + 1]:
        b += 1
    wide = b - a + 1
    if min(sides) - row[mid] < 0.04 or wide < 5:
        return [s]
    if length(p) < 6 * wide:
        return [{**s, "weight": s["weight"] + 0.2}]
    many, t = (3 if wide > 11 else 2), np.linspace(0, 1, len(p))
    swell, out = np.sin(np.pi * np.clip(t * 0.94 + 0.03, 0, 1)) ** 0.7, []
    for i in range(many):
        o = (i - (many - 1) / 2) / (many - 1) * 0.62 * wide * swell + (a + b) / 2 - 14
        lo, hi = sorted((chance.uniform(0, 0.12), chance.uniform(0.86, 1)))
        out.append({**s, "p": (p + n * o[:, None])[int(lo * len(p)) : int(hi * len(p)) + 1], "how": "curve"})
    return out

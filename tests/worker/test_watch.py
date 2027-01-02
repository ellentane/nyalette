# SPDX-License-Identifier: GPL-3.0-or-later
"""What the website shows over her shoulder is what happened on her screen, also what she took back."""

import json
import pickle
import shutil
import subprocess
import zlib
from pathlib import Path

import numpy as np
import pytest

from website.pack import STAGES
from website.watch import PACE, Canvas, load, minded, pack

SITE = Path(__file__).parents[2] / "website"
W, H = 240, 160
READ = """
import fs from "node:fs";
import zlib from "node:zlib";
import { pathToFileURL } from "node:url";
const [watch, folder] = process.argv.slice(2);
globalThis.document = { createElement: () => ({ getContext: () => ({}) }) };
const { decoded, Session } = await import(pathToFileURL(watch));
const about = JSON.parse(fs.readFileSync(folder + "/about.json"));
const data = fs.readFileSync(folder + "/data.bin");
const kinds = {
  counts: Uint8Array, x: Int16Array, y: Int16Array, wide: Uint8Array, colour: Uint8Array, plain: Uint8Array,
  when: Uint16Array, took: Uint16Array, gone: Uint32Array, brush: Uint8Array, dense: Uint8Array,
  moved: Uint16Array, view: Int32Array, mirrored: Uint8Array,
};
const parts = Object.fromEntries(Object.entries(kinds).map(([name, Kind]) => {
  const [at, long] = about.parts[name];
  return [name, new Kind(new Uint8Array(zlib.inflateRawSync(data.subarray(at, at + long))).buffer)];
}));
const s = decoded(about, parts), shown = new Session(about, data, s);
console.log(JSON.stringify({
  n: s.n, starts: [...s.starts], gone: [...s.gone], views: s.views, moved: [...s.at],
  begin: [...s.first].slice(0, -1).map((i) => [s.xs[i], s.ys[i]]),
  round: [0, 0.1, 0.5, 0.9, 1].map((u) => shown.ours(shown.hers(u) / about.ticks)),
  end: shown.at(1), early: shown.at(0),
}));
"""


class Recorder:
    """somebody paints squares on two layers, looks around, and takes every seventh back"""

    def __init__(self):
        self.pages = np.zeros((2, H, W, 4), np.uint8)
        self.events, self.clock, self.seen, self.undone = [("start", 0.0, 0.0, W, H)], 0.0, [], []
        self.add("layer", 0.0, 0, "Sketch", None, None, None)
        self.add("layer", 0.0, 1, "Paint", None, None, None)
        self.look(120.0, 80.0, 1.0, 0.0, False)

    def add(self, what, took, *more):
        self.events.append((what, self.clock, took, *more))
        self.clock += took

    def look(self, *view):
        self.add("view", 0.5, "why", [(0.0, *view), (0.5, *view)])

    def patch(self, number, rect, new):
        x0, y0, x1, y1 = rect
        old = self.pages[number, y0:y1, x0:x1].copy()
        self.pages[number, y0:y1, x0:x1] = new
        return zlib.compress((old ^ self.pages[number, y0:y1, x0:x1]).tobytes())

    def stroke(self, number, x, y, colour):
        rect = (x, y, x + 30, y + 20)
        points = np.array([[x + 5, y + 10, 1, 0], [x + 25, y + 10, 1, 0.3]], np.float32)
        patch = self.patch(number, rect, (*colour, 255))
        line = (points, 20.0, colour, self.clock, 0.3)
        self.add("stroke", 0.3, number, "pencil" if number == 0 else "marker", 1.0, [line], rect, patch)
        return number, rect, patch

    def undo(self, number, rect, patch):
        x0, y0, x1, y1 = rect
        flip = np.frombuffer(zlib.decompress(patch), np.uint8).reshape(y1 - y0, x1 - x0, 4)
        self.pages[number, y0:y1, x0:x1] ^= flip
        self.add("undo", 0.0, number, rect, patch)

    def picture(self):
        out = np.full((H, W, 3), 255, np.float32)
        for page in self.pages.astype(np.float32):
            out += (page[..., :3] - out) * (page[..., 3:] / 255)
        return out.round().astype(np.uint8)


@pytest.fixture(scope="module")
def recorded():
    dice, r = np.random.default_rng(4), Recorder()
    r.add("say", 0.0, "a guideline: the flow of the body")
    for i in range(140):
        if i == 30:
            r.add("say", 0.0, "sky: one big shape")
        if i % 20 == 10:
            r.look(
                *(float(v) for v in dice.uniform((40, 40, 0.5, -40), (200, 120, 3, 40))), bool(i % 40 == 10)
            )
        x, y = (int(v) for v in dice.integers(0, (W - 30, H - 20)))
        last = r.stroke(int(i >= 30), x, y, tuple(int(v) for v in dice.integers(0, 256, 3)))
        r.clock += float(dice.uniform(0.1, 5))
        if i % 7 == 3:
            r.undone.append(i)
            r.undo(*last)
    r.add("say", 0.0, "the sky, darker: it is far too pale")
    return r


@pytest.fixture(scope="module")
def packed(recorded):
    return pack(recorded.events, title="Squares", typed="squares")


def test_it_ends_with_what_was_painted(recorded, packed):
    about, _, short, last = packed
    assert np.array_equal(last, recorded.picture())
    assert about["strokes"] == 140 and about["undone"] == len(recorded.undone) == 20
    assert short.width == STAGES * W and short.height == H


def test_no_picture_shows_what_she_takes_back(recorded, packed):
    """because it would stay there until the next one"""
    about, _ = packed[:2]
    gone = {i: s for i, s in enumerate(recorded.undone)}
    starts = [e[1] for e in recorded.events if e[0] == "stroke"]
    ends = [e[1] for e in recorded.events if e[0] == "undo"]
    for at, *_ in about["pictures"][1:]:
        t = at / about["ticks"]
        for i, stroke in gone.items():
            assert not starts[stroke] + 0.31 < t < ends[i] - 0.03


def test_a_recording_can_be_read_back(recorded, tmp_path):
    with open(tmp_path / "events.pickle", "wb") as f:
        for e in recorded.events:
            pickle.dump(e, f)
    assert len(list(load(tmp_path / "events.pickle"))) == len(recorded.events)


def test_layers_lie_as_she_has_them():
    """also if one comes between two others later"""
    canvas, full = Canvas(4, 4), lambda *c: zlib.compress(np.full((4, 4, 4), (*c, 255), np.uint8).tobytes())
    canvas.layer(0, None)
    canvas.layer(1, 0)  # below the first
    canvas.change(0, (0, 0, 2, 4), zlib.compress(np.full((4, 2, 4), (9, 9, 9, 255), np.uint8).tobytes()))
    canvas.change(1, (0, 0, 4, 4), full(200, 0, 0))
    assert (canvas.picture()[:, :2] == 9).all() and (canvas.picture()[:, 2:] == (200, 0, 0)).all()


def test_what_bothers_her_is_told_apart(packed):
    about = packed[0]
    assert [text for _, text in about["thinks"]] == ["it is far too pale"]
    assert [s[0] for s in about["stages"]] == ["Guidelines", "Big shapes"]
    assert minded([(1, "mirror it, to see the cat with fresh eyes")])[0] == []


@pytest.mark.skipif(not shutil.which("node"), reason="this computer has no Node")
def test_the_page_sees_the_same(recorded, packed, tmp_path):
    about, blob = packed[:2]
    (tmp_path / "about.json").write_text(json.dumps(about))
    (tmp_path / "data.bin").write_bytes(blob)
    (tmp_path / "read.mjs").write_text(READ)
    command = ["node", tmp_path / "read.mjs", SITE / "watch.js", tmp_path]
    ran = subprocess.run(command, capture_output=True, text=True)
    assert not ran.returncode, ran.stderr
    said, strokes = json.loads(ran.stdout), [e for e in recorded.events if e[0] == "stroke"]
    assert said["n"] == 140 and len(about["pace"]) == PACE + 1
    assert np.allclose(np.array(said["starts"]) / about["ticks"], [e[1] for e in strokes], atol=0.02)
    assert np.allclose(said["begin"], [e[6][0][0][0, :2] for e in strokes], atol=0.05)
    assert [i for i, t in enumerate(said["gone"]) if t < 2**31 - 1] == recorded.undone
    views = [(e[1] + t, *v) for e in recorded.events if e[0] == "view" for t, *v in e[4]]
    assert np.allclose([[*v[:4], v[4]] for v in said["views"]], [v[1:] for v in views], atol=0.2)
    assert np.allclose(said["round"], [0, 0.1, 0.5, 0.9, 1], atol=0.003), "the two clocks don't agree"
    assert said["end"]["strokes"] == 140 and said["end"]["back"] == 20
    assert said["early"]["strokes"] == 0

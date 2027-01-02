# SPDX-License-Identifier: GPL-3.0-or-later
"""What the website plays is what was recorded, and the page has everything it asks for. How it works is in
website/README.md."""

import html.parser
import io
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from website.pack import GOOD, GRID, STAGES, film, pack, webp

SITE = Path(__file__).parents[2] / "website"
W, H = 600, 400  # of the drawing. The pictures of it are half as large


READ = """
import fs from "node:fs";
import zlib from "node:zlib";
import { pathToFileURL } from "node:url";
const [player, folder] = process.argv.slice(2);
const { decoded, strokeAt } = await import(pathToFileURL(player));
const about = JSON.parse(fs.readFileSync(folder + "/about.json"));
const data = fs.readFileSync(folder + "/data.bin");
const kinds = { counts: Uint8Array, wide: Uint8Array, colour: Uint8Array, plain: Uint8Array };
Object.assign(kinds, { x: Int16Array, y: Int16Array, when: Uint16Array });
const parts = Object.fromEntries(Object.entries(kinds).map(([name, Kind]) => {
  const [at, long] = about.parts[name], packed = data.subarray(at, at + long);
  return [name, new Kind(new Uint8Array(zlib.inflateRawSync(packed)).buffer)];
}));
const s = decoded(about, parts), first = [...s.first];
console.log(JSON.stringify({
  n: s.n,
  begin: first.slice(0, -1).map((i) => [s.xs[i], s.ys[i]]),
  end: first.slice(1).map((i) => [s.xs[i - 1], s.ys[i - 1], s.ws[i - 1]]),
  now: [0, 0.49, 1].map((t) => strokeAt(s.times, t)),
}));
"""


@pytest.fixture(scope="module")
def recording():
    """forty batches of three strokes, drawn with simple lines"""
    dice = np.random.default_rng(3)
    canvas = Image.new("RGB", (W // 2, H // 2), "white")
    pen, batches, pictures = ImageDraw.Draw(canvas), [], [(0, np.asarray(canvas).copy())]
    for i in range(40):
        strokes = []
        for _ in range(3):
            way = np.cumsum(dice.normal(0, 25, (6, 2)), 0) + dice.uniform((60, 60), (W - 60, H - 60))
            points = np.column_stack([way, np.linspace(0.4, 1, 6)]).astype(np.float32)
            colour = None if i == 20 else tuple(float(v) for v in dice.integers(0, 256, 3))
            strokes.append((points, 24.0, colour))
            pen.line([tuple(p / 2) for p in way], fill=tuple(map(int, colour or (0, 0, 0))), width=10)
        batches.append((i * 0.5, "Shapes" if i < 30 else "Details", "marker", 1.0, strokes))
        pictures.append((i + 1, np.asarray(canvas).copy()))
    return {"w": W, "h": H, "batches": batches, "pictures": pictures}


@pytest.fixture(scope="module")
def packed(recording):
    return pack(recording, title="Lines", typed="paint lines", style="realistic")


def part(packed, name, kind):
    about, blob = packed
    at, long = about["parts"][name]
    return np.frombuffer(zlib.decompress(blob[at : at + long], -15), kind)


def off(a, b):
    return np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).max(2).mean()


def test_every_picture_is_the_one_that_was_recorded(recording, packed):
    """put together from the changes it is as good as if each had been saved whole"""
    about, blob = packed
    canvas = Image.new("RGB", (about["w"], about["h"]), "white")
    real = {3 * n: p for n, p in recording["pictures"]}
    for after, x, y, w, h, at, long in about["pictures"]:
        if long:
            change = Image.open(io.BytesIO(blob[at : at + long])).convert("RGBA")
            assert change.size == (w, h)
            canvas.paste(change, (x, y), change)
        whole = Image.open(io.BytesIO(webp(real[after], GOOD))).convert("RGB")
        assert off(canvas, real[after]) < 1.25 * off(whole, real[after]) + 0.5, f"after {after} strokes"
    assert about["pictures"][-1][0] == about["strokes"] == 120
    assert len(blob) < 12 * long, "pictures that only change a little need as much as whole ones"


def test_the_short_film_ends_with_the_finished_painting(recording):
    strip = film(recording)
    w = strip.width // STAGES
    last = Image.fromarray(recording["pictures"][-1][1])
    assert (w, strip.height) == last.size
    assert np.array_equal(strip.crop((w * (STAGES - 1), 0, strip.width, strip.height)), last)
    assert off(strip.crop((0, 0, w, strip.height)), last) > 1


def test_every_stroke_is_there(recording, packed):
    about, _ = packed
    counts, x, y = part(packed, "counts", "u1"), part(packed, "x", "<i2"), part(packed, "y", "<i2")
    begins = np.cumsum([0, *counts[:-1]])
    ways = [np.cumsum(v.astype(int)[begins]) for v in (x, y)]
    strokes = [s for batch in recording["batches"] for s in batch[4]]
    for i, (points, _, _) in enumerate(strokes):
        assert np.allclose([w[i] * W / GRID for w in ways], points[0, :2], atol=0.1)
    plain = part(packed, "plain", "u1")
    assert [i for i, p in enumerate(plain) if not p] == [60, 61, 62]
    assert [s[:2] for s in about["stages"]] == [["Shapes", 0], ["Details", 90]]
    when = np.cumsum(part(packed, "when", "<u2").astype(int)) / 65535 * (39 * 0.5 + 0.5)
    assert np.allclose(when, np.repeat(np.arange(40) * 0.5, 3), atol=0.01)


@pytest.mark.skipif(not shutil.which("node"), reason="this computer has no Node")
def test_the_page_reads_the_same_strokes(recording, packed, tmp_path):
    about, blob = packed
    (tmp_path / "about.json").write_text(json.dumps(about))
    (tmp_path / "data.bin").write_bytes(blob)
    (tmp_path / "read.mjs").write_text(READ)
    command = ["node", tmp_path / "read.mjs", SITE / "player.js", tmp_path]
    said = json.loads(subprocess.run(command, capture_output=True, check=True).stdout)
    strokes = [s for batch in recording["batches"] for s in batch[4]]
    assert said["n"] == 120 and said["now"] == [3, 60, 120]
    for i, (points, size, _) in enumerate(strokes):
        assert np.allclose(said["begin"][i], points[0, :2] / 2, atol=0.05)
        assert np.allclose(said["end"][i], [*points[-1, :2] / 2, size / 2], atol=(0.05, 0.05, 0.5))


class Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.asks, self.ids, self.bare = [], [], []
        self.feed((SITE / "index.html").read_text())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.ids += filter(None, [attrs.get("id")])
        asks = [attrs.get(x) for x in ("src", "poster")]
        if tag == "link" or attrs.get("href", "").startswith("#"):
            asks.append(attrs["href"])
        self.asks += filter(None, asks)
        if tag == "img" and not attrs.get("alt"):
            self.bare.append(attrs.get("src"))


def test_the_page_needs_nothing_from_elsewhere():
    page = Page()
    # she is described by what the time line says, and what she followed gets its picture and its words later
    assert page.bare == [None, *(f"pictures/{x}.webp" for x in ("back", "offended", "hang"))]
    for asks in page.asks:
        assert asks.startswith("#") or (SITE / asks).exists(), asks
        assert not asks.startswith("#") or asks[1:] in page.ids, asks
    style = (SITE / "style.css").read_text()
    assert all((SITE / f).exists() for f in re.findall(r"url\(([^)]+)\)", style))
    for file in ("style.css", *(f.name for f in SITE.glob("*.js"))):
        assert "http" not in (SITE / file).read_text().replace("http://www.w3.org", ""), file


def test_all_of_it_goes_online():
    """and the tools don't"""
    steps = (SITE.parent / ".github/workflows/website.yml").read_text()
    goes = set(re.search(r"cp -r (.+) \.\./site", steps)[1].split())
    tools = {"README.md", "__pycache__", *(f.name for f in SITE.glob("*.py"))}
    assert goes == {f.name for f in SITE.iterdir()} - tools


def shape(file):
    with Image.open(file) as picture:
        return picture.width / picture.height


def test_every_painting_is_there():
    listed = json.loads((SITE / "paintings/list.json").read_text())
    paintings = listed["paintings"]
    assert paintings and set(paintings) == {f.stem for f in (SITE / "paintings").glob("*.bin")}
    hung = [name for room in listed["rooms"] for row in room["hang"] for name in row]
    assert len(hung) == len(set(hung)) and set(hung) | set(listed["five"]) == set(paintings)
    assert listed["first"] in paintings and len(listed["five"]) == 5
    for name, painting in paintings.items():
        about = json.loads((SITE / f"paintings/{name}.json").read_text())
        at, long = about["pictures"][-1][-2:]
        assert at + long == (SITE / f"paintings/{name}.bin").stat().st_size
        assert about["title"] == painting["alt"] and painting["name"] and painting["says"]
        assert {k: about[k] for k in ("w", "h", "strokes")} == {k: painting[k] for k in ("w", "h", "strokes")}
        assert ("after" in painting) != ("by" in painting), f"who drew what {name} follows?"
        assert (about.get("undone", 0) > 0) == painting.get("live", False), f"is {name} over her shoulder?"
        for which, times in (("", 1), ("-large", 1), ("-guide", 1), ("-film", STAGES)):
            wide = shape(SITE / f"paintings/{name}{which}.webp") / times
            assert abs(wide - about["w"] / about["h"]) < 0.02, name + which


def test_every_pair_is_there():
    listed = json.loads((SITE / "paintings/list.json").read_text())
    for pair in (*listed["doodles"], *listed["pairs"]):
        for which in ("before", "after"):
            assert Image.open(SITE / f"pictures/{pair['name']}-{which}.webp").size == (pair["w"], pair["h"])


def test_what_it_says_about_the_first_painting_is_from_its_recording():
    """the notes below it lead to moments of hers, in the order in which they happened"""
    listed = json.loads((SITE / "paintings/list.json").read_text())
    about = json.loads((SITE / f"paintings/{listed['first']}.json").read_text())
    when = [seconds * about["ticks"] for seconds, _ in listed["notes"]]
    assert listed["paintings"][listed["first"]]["live"] and about["undone"] > 0
    assert when == sorted(when) and when[0] >= 0 and when[-1] < about["end"]


def test_it_stays_light():
    """for those who visit the page, and for those who clone the repository"""
    first = json.loads((SITE / "paintings/list.json").read_text())["first"]
    assert sum((SITE / f"paintings/{first}{x}").stat().st_size for x in (".bin", ".json")) < 2_000_000
    assert sum(f.stat().st_size for f in SITE.rglob("*") if f.is_file()) < 100_000_000


def test_it_opens_with_one_command():
    shown = subprocess.Popen([sys.executable, SITE / "show.py", "--quiet"], stdout=subprocess.PIPE, text=True)
    try:
        where = re.search(r"http://127\.0\.0\.1:\d+/", shown.stdout.readline())[0]
        page = urllib.request.urlopen(where, timeout=5).read()
        assert page == (SITE / "index.html").read_bytes()
        kinds = {"player.js": "text/javascript", "pictures/icon.png": "image/png"}
        for file, kind in kinds.items():
            assert urllib.request.urlopen(where + file, timeout=5).headers["Content-Type"] == kind
    finally:
        shown.kill()
        shown.wait()
        shown.stdout.close()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawings for the tests, made by script, so that the right answer is always known exactly.

make("flower") writes an OpenRaster file and returns its path. read(path) gives the layers back.
"""

import hashlib
import io
import os
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from PIL import Image, ImageDraw
from scipy.interpolate import CubicSpline

CACHE = Path(os.environ.get("NYALETTE_TEST_CACHE", Path.home() / ".cache/nyalette/tests")) / "scenes"
FINE = 3  # strokes are drawn three times as large and averaged down, which gives them soft edges
INK, WHITE = (34, 32, 40), (255, 255, 255)


@dataclass(eq=False)
class Layer:
    name: str
    rgba: np.ndarray  # height x width x 4, 8 bit, not premultiplied, as Krita keeps it
    visible: bool = True
    locked: bool = False
    opacity: float = 1.0
    depth: int = 1  # everything that is in a group comes right after it and is one deeper
    type: str = "KisPaintLayer"
    blend: str = "normal"  # or "multiply", as shadows often are
    clipped: bool = False  # it can only be seen on what lies below it in its group: Krita's Inherit Alpha


@dataclass
class Drawing:
    w: int
    h: int
    layers: list[Layer] = field(default_factory=list)  # from the bottom to the top

    def group(self, name, *inside):
        """puts these layers into a group, where the first of them was"""
        inside = [self[x] for x in inside]
        at = self.layers.index(inside[0])
        new = Layer(name, np.zeros_like(inside[0].rgba), type="KisGroupLayer")
        self.layers = [x for x in self.layers if x not in inside]
        self.layers[at:at] = [new, *(replace(x, depth=2) for x in inside)]

    def layer(self, name, **more) -> Layer:
        self.layers.append(Layer(name, np.zeros((self.h, self.w, 4), np.uint8), **more))
        return self.layers[-1]

    def __getitem__(self, name) -> Layer:
        return next(x for x in self.layers if x.name == name)


def curve(points, step=1.5, closed=False):
    """a smooth line through the points"""
    p = np.asarray(points, float)
    if closed:
        p = np.vstack([p, p[:1]])
    way = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    along = np.linspace(0, way[-1], max(2, int(way[-1] / step)))
    if len(p) == 2:
        return p[0] + (p[1] - p[0]) * (along / way[-1])[:, None]
    return CubicSpline(way, p, bc_type="periodic" if closed else "natural")(along)


def ring(x, y, rx, ry, tilt=0.0, n=24, start=0.0, end=360.0):
    a = np.radians(np.linspace(start, end, n, endpoint=end - start < 360))
    t = np.radians(tilt)
    px, py = rx * np.cos(a), ry * np.sin(a)
    return np.c_[x + px * np.cos(t) - py * np.sin(t), y + px * np.sin(t) + py * np.cos(t)]


def lay(layer, mask, box, colour):
    """paints a colour through a mask over what is already there"""
    x0, y0, x1, y1 = box
    old = layer.rgba[y0:y1, x0:x1].astype(np.float32) / 255
    a = old[..., 3:]
    m = mask[..., None]
    alpha = m + a * (1 - m)
    rgb = np.asarray(colour, np.float32) / 255 * m + old[..., :3] * a * (1 - m)
    rgb = np.divide(rgb, alpha, out=np.zeros_like(rgb), where=alpha > 0)
    new = np.rint(np.dstack([rgb, alpha]) * 255).astype(np.uint8)
    new[new[..., 3] == 0] = 0
    layer.rgba[y0:y1, x0:x1] = new


def _mask(layer, points, pad, draw):
    h, w = layer.rgba.shape[:2]
    lo = np.clip(np.floor(points.min(0) - pad), 0, [w - 1, h - 1]).astype(int)
    hi = np.clip(np.ceil(points.max(0) + pad), 1, [w, h]).astype(int)
    size = hi - lo
    image = Image.new("L", tuple(int(v) for v in size * FINE))
    draw(ImageDraw.Draw(image), (points - lo) * FINE)
    small = image.resize(tuple(int(v) for v in size), Image.Resampling.BOX)
    return np.asarray(small, np.float32) / 255, (*lo, *hi)


def stroke(layer, points, width=6.0, colour=INK, closed=False, taper=True):
    p = curve(points, closed=closed)
    t = np.linspace(0, 1, len(p))
    r = np.full(len(p), width / 2)
    if taper and not closed:
        r = r * (0.35 + 0.65 * np.clip(np.minimum(t, 1 - t) * 6, 0, 1))

    def draw(d, q):
        for (x, y), s in zip(q, r * FINE, strict=True):
            d.ellipse((x - s, y - s, x + s, y + s), fill=255)

    lay(layer, *_mask(layer, p, width + 2, draw), colour)


def fill(layer, points, colour):
    p = curve(points, closed=True)
    lay(layer, *_mask(layer, p, 2, lambda d, q: d.polygon([tuple(v) for v in q], fill=255)), colour)


def flower() -> Drawing:
    """a coloured line drawing: a flower, its leaf and a bee, on locked paper"""
    d = Drawing(1600, 1200)
    d.layer("Paper", locked=True).rgba[:] = (*WHITE, 255)
    colour, lines = d.layer("Colour"), d.layer("Lines")
    centre, petals = (620, 420), 7
    stroke(lines, [(620, 520), (640, 760), (600, 1080)], 9)
    leaf = [(625, 860), (720, 760), (900, 740), (820, 860), (700, 900)]
    fill(colour, leaf, (110, 178, 96))
    stroke(lines, leaf, 7, closed=True)
    stroke(lines, [(635, 868), (740, 820), (860, 762)], 4)
    for i in range(petals):
        a = 2 * np.pi * i / petals
        at = (centre[0] + 165 * np.cos(a), centre[1] + 165 * np.sin(a))
        petal = ring(*at, 105, 58, np.degrees(a))
        fill(colour, petal, (242, 150, 178))
        stroke(lines, petal, 7, closed=True)
    fill(colour, ring(*centre, 72, 72), (250, 206, 92))
    stroke(lines, ring(*centre, 72, 72), 7, closed=True)
    bee(d.layer("Bee"), 1180, 330)
    return d


def bee(layer, x, y):
    fill(layer, ring(x, y, 74, 46, 12), (246, 196, 60))
    fill(layer, ring(x - 20, y - 68, 30, 52, -20), (222, 236, 246))
    fill(layer, ring(x + 32, y - 62, 28, 50, 24), (222, 236, 246))
    for i in (x - 30, x + 2, x + 34):
        stroke(layer, [(i, y - 40), (i + 6, y + 2), (i - 4, y + 42)], 12, taper=False)
    stroke(layer, ring(x, y, 74, 46, 12), 6, closed=True)
    stroke(layer, ring(x - 20, y - 68, 30, 52, -20), 4, closed=True)
    stroke(layer, ring(x + 32, y - 62, 28, 50, 24), 4, closed=True)


def room(w=1000, h=750):
    """a wall and a table of wood, as one painting without transparency"""
    y, x = np.mgrid[:h, :w]
    out = np.full((h, w, 3), (214, 204, 190), np.float32)
    table = np.float32([170, 124, 84]) + 6 * np.sin(y / 3 + 2 * np.sin(x / 150))[..., None]
    out[y > 0.44 * h] = table[y > 0.44 * h]
    return out


def meadow(with_bee=True) -> Drawing:
    """a painting on a single layer. Behind the bee there are hills, whose outlines go on"""
    d = Drawing(1600, 1200)
    p = d.layer("Painting")
    p.rgba[:] = 255
    p.rgba[..., :3] = np.linspace((150, 200, 236), (232, 240, 240), d.h).round()[:, None]
    for colour, y in (((150, 190, 160), 560), ((116, 168, 104), 700)):
        ridge = curve([(-60, y), (300, y - 70), (760, y + 20), (1200, y - 60), (1660, y + 10)])
        fill(p, np.vstack([ridge[::20], [(1660, 1300), (-60, 1300)]]), colour)
        stroke(p, ridge[::20], 7, taper=False)
    if with_bee:
        bee(p, 780, 610)
    return d


def half(d: Drawing) -> Drawing:
    """the same drawing with every four pixels made one"""
    small = Drawing(d.w // 2, d.h // 2)
    for x in d.layers:
        a = x.rgba[..., 3:].astype(np.float32)
        parts = np.dstack([x.rgba[..., :3] * a, a]).reshape(small.h, 2, small.w, 2, 4).mean((1, 3))
        rgb = np.divide(
            parts[..., :3], parts[..., 3:], out=np.zeros((small.h, small.w, 3)), where=parts[..., 3:] > 0
        )
        rgba = np.dstack([rgb, parts[..., 3:]]).round().astype(np.uint8)
        small.layers.append(replace(x, rgba=rgba))
    return small


def large(d: Drawing, times=3) -> Drawing:
    """the same drawing with every pixel made a square"""
    big = Drawing(d.w * times, d.h * times)
    for x in d.layers:
        rgba = x.rgba.repeat(times, 0).repeat(times, 1)
        big.layers.append(replace(x, rgba=rgba))
    return big


def page() -> Drawing:
    """A4 for print, at 600 dpi: the flower four times as large, on paper with grain, with shading over it"""
    d, small, grain = Drawing(7016, 4961), flower(), np.random.default_rng(1)

    def full(layer, top, bottom):
        fall = np.linspace(top, bottom, d.h).round().astype(np.int16)[:, None]
        layer.rgba[..., :3] = (fall + grain.integers(-4, 5, (d.h, d.w, 1), np.int16)).clip(0, 255)
        layer.rgba[..., 3] = 255

    full(d.layer("Paper", locked=True), (250, 249, 244), (244, 240, 232))
    for name in ("Colour", "Shading", "Lines", "Bee"):
        if name == "Shading":
            full(d.layer(name, opacity=0.35, blend="multiply"), (255, 250, 240), (170, 160, 200))
        else:
            big = small[name].rgba.repeat(4, 0).repeat(4, 1)
            d.layer(name).rgba[80 : 80 + big.shape[0], 308 : 308 + big.shape[1]] = big
    stroke(d.layer("Notes"), [(200, 700), (500, 620), (800, 720), (1100, 640)], 12)
    return d


SCENES = {
    "flower": flower,
    "flower-half": lambda: half(flower()),
    "flower-large": lambda: large(flower()),
    "meadow": meadow,
    "meadow-without": lambda: meadow(False),
    "page": page,
}


def house(w=420, h=300):
    """what an image model could make of "a house on a hill": the picture, red green blue, and what is where
    in it: 0 for the sky, 1 for the hill, 2 for the house, 3 for its window"""
    y, x = np.mgrid[:h, :w].astype(np.float32)
    x, y = x * 420 / w, y * 300 / h
    rgb = np.stack([150 + y / 3, 180 + y / 6, 230 - y / 5], 2)
    hill = y > 190 - 40 * np.exp(-(((x - 120) / 120) ** 2))
    rgb[hill] = np.stack([60 + x / 8, 110 + y / 10, 50 + 0 * x], 2)[hill]
    walls = (abs(x - 260) < 60) & (y > 90) & (y < 230)
    rgb[walls] = [196, 120, 84]
    rgb[walls & (x > 290)] = [120, 66, 56]
    window = (abs(x - 240) < 14) & (abs(y - 140) < 18)
    rgb[window] = [252, 226, 130]
    rgb[window & ((abs(x - 240) < 2) | (abs(y - 140) < 2))] = [70, 40, 36]
    rgb += np.random.default_rng(5).normal(0, 3, (h, w, 1))
    return rgb.clip(0, 255).astype(np.uint8), np.select([window, walls, hill], [3, 2, 1], 0)


def balloon(w=420, h=300, paper=(255, 255, 255)):
    """the same for "a balloon, nothing behind it": the picture, and what is where in it: 0 for the empty
    paper, 1 for the balloon, 2 for its string"""
    y, x = np.mgrid[: 2 * h, : 2 * w].astype(np.float32)
    x, y = x * 210 / w, y * 150 / h
    away = np.hypot(x - 205, y - 110)
    light = (1 - np.hypot(x - 180, y - 85) / 130).clip(0, 1)[..., None]
    ball, string = away < 70, (abs(x - 205 - 6 * np.sin(y / 22)) < 2.6) & (y > 178) & (y < 280)
    rgb = np.empty((2 * h, 2 * w, 3), np.float32)
    rgb[:] = paper
    rgb[ball] = (light * [250, 120, 90] + (1 - light) * [110, 14, 24])[ball]
    rgb[string] = [90, 70, 50]
    rgb, number = rgb.reshape(h, 2, w, 2, 3).mean((1, 3)), np.select([ball, string], [1, 2], 0)[::2, ::2]
    rgb += np.random.default_rng(5).normal(0, 0.6, (h, w, 1))
    return rgb.clip(0, 255).astype(np.uint8), number


def make(name) -> Path:
    """the file is made once and again whenever this script has changed"""
    version = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:10]
    path = CACHE / version / f"{name}.ora"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        write(SCENES[name](), part)
        part.rename(path)
    return path


def png(pixels) -> bytes:
    b = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(pixels)).save(b, "PNG", compress_level=1)
    return b.getvalue()


def write(d: Drawing, path):
    rows, files = [], {}
    for i, x in enumerate(d.layers):
        ys, xs = np.nonzero(x.rgba[..., 3])
        x0, y0, x1, y1 = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) if len(ys) else (0, 0, 1, 1)
        files[f"data/{i}.png"] = png(x.rgba[y0:y1, x0:x1])
        rows.append(
            f'<layer name="{x.name}" src="data/{i}.png" x="{x0}" y="{y0}" opacity="{x.opacity}" '
            f'visibility="{"visible" if x.visible else "hidden"}" edit-locked="{str(x.locked).lower()}" '
            f'composite-op="svg:{"src-over" if x.blend == "normal" else x.blend}"/>'
        )
    stack = f'<image version="0.0.1" w="{d.w}" h="{d.h}" xres="300" yres="300"><stack>'
    stack = f'<?xml version="1.0" encoding="UTF-8"?>\n{stack}{"".join(reversed(rows))}</stack></image>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "image/openraster")
        z.writestr("stack.xml", stack)
        for name, data in files.items():
            z.writestr(name, data)
        z.writestr("mergedimage.png", png(flat(d)))
        z.writestr("Thumbnails/thumbnail.png", png(flat(d)[::8, ::8]))


def read(path) -> Drawing:
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("stack.xml"))
        d = Drawing(int(root.get("w")), int(root.get("h")))
        for e in reversed(list(root.iter("layer"))):
            x = d.layer(
                e.get("name"),
                visible=e.get("visibility") == "visible",
                locked=e.get("edit-locked") == "true",
                opacity=float(e.get("opacity")),
                blend=e.get("composite-op", "svg:src-over")[4:].replace("src-over", "normal"),
            )
            part = np.asarray(Image.open(io.BytesIO(z.read(e.get("src")))).convert("RGBA"))
            at = int(e.get("y")), int(e.get("x"))
            x.rgba[at[0] : at[0] + part.shape[0], at[1] : at[1] + part.shape[1]] = part
    return d


def groups(d: Drawing, layer: Layer) -> list[Layer]:
    """a layer and all groups that it is in, from the inside to the outside"""
    found = [layer]
    for x in reversed(d.layers[: d.layers.index(layer)]):
        if x.depth < found[-1].depth:
            found.append(x)
    return found


def clip(d: Drawing, layer: Layer):
    """how much of a layer can be seen, 0 to 1. What is clipped is only seen on what lies below it in its
    group"""
    seen = np.ones((d.h, d.w, 1), np.float32)
    for x in groups(d, layer):
        if x.clipped:
            rest, inside = np.ones_like(seen), groups(d, x)[1:]
            for y in d.layers[: d.layers.index(x)]:
                way = [z for z in groups(d, y) if z not in inside]
                if groups(d, y)[len(way) :] == inside and all(z.visible and not z.clipped for z in way):
                    rest *= 1 - y.rgba[..., 3:].astype(np.float32) / 255 * y.opacity
            seen *= 1 - rest
    return seen


def flat(d: Drawing) -> np.ndarray:
    """the finished picture"""
    rgb, alpha = np.zeros((d.h, d.w, 3), np.float32), np.zeros((d.h, d.w, 1), np.float32)
    for x in d.layers:
        if x.visible:
            a = x.rgba[..., 3:].astype(np.float32) / 255 * x.opacity
            a = a * clip(d, x)
            if x.blend == "multiply":
                rgb = x.rgba[..., :3] * a * (rgb / 255 + 1 - alpha) + rgb * (1 - a)
            else:
                rgb = x.rgba[..., :3] * a + rgb * (1 - a)
            alpha = a + alpha * (1 - a)
    rgb = np.divide(rgb, alpha, out=np.zeros_like(rgb), where=alpha > 0)
    return np.dstack([rgb, alpha * 255]).round().astype(np.uint8)


if __name__ == "__main__":
    import sys

    Image.fromarray(flat(read(make(sys.argv[1])))).save(sys.argv[2])

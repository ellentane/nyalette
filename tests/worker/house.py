# SPDX-License-Identifier: GPL-3.0-or-later
"""A small picture in which everything is known: a house on a hill in the evening, and all its lines."""

import numpy as np
from PIL import Image, ImageDraw

import scene
from fake_krita import FakeKrita
from nyalette_worker.drawing import Drawing
from nyalette_worker.hand import seen
from nyalette_worker.pixels import on_white
from nyalette_worker.things import Scene, Thing

W, H = 780, 560
K = 4  # it is drawn so much larger, or its lines would have steps
DARK = (44, 34, 52)

HILL = [(0, 420), (140, 370), (330, 350), (560, 372), (780, 440)]
WALL = [(390, 190), (390, 400), (590, 400), (590, 190)]
ROOF = [(366, 196), (490, 90), (614, 196), (366, 196)]
WINDOW = [(450, 240), (530, 240), (530, 320), (450, 320), (450, 240)]
WIRE = [(20, 60), (200, 96), (372, 190)]
LINES = (HILL, 2.2), (WALL, 2.2), (ROOF, 2.5), (WINDOW, 1.8), (WIRE, 1.5)
SHADE = [(540, 190), (540, 400), (590, 400), (590, 190)]  # on the wall, with a hard edge


def shape(points, colour, pen):
    pen.polygon([(x * K, y * K) for x, y in points], colour)


def picture():
    """what it looks like, what is in it, and where its lines are"""
    down = np.linspace(0, 1, H * K)[:, None, None]
    sky = np.broadcast_to((1 - down) * (120, 150, 214) + down * (250, 190, 160), (H * K, W * K, 3))
    image, number = Image.fromarray(sky.astype(np.uint8)), Image.new("L", (W * K, H * K))
    lines = Image.new("L", number.size)
    for x in image, number:
        pen, own = ImageDraw.Draw(x), x is image
        shape([*HILL, (W, H), (0, H)], (104, 160, 104) if own else 1, pen)
        shape(WALL, (236, 214, 190) if own else 2, pen)
        if own:
            shape(SHADE, (176, 146, 160), pen)
        shape(ROOF, (196, 92, 84) if own else 2, pen)
        shape(WINDOW, (255, 226, 140) if own else 3, pen)
    for points, wide in LINES:
        for x, colour in (image, DARK), (lines, 255):
            at = [(x * K, y * K) for x, y in points]
            ImageDraw.Draw(x).line(at, colour, round(wide * K), joint="curve")
    pen = ImageDraw.Draw(image)
    pen.ellipse([v * K for v in (510, 147, 514, 153)], (255, 250, 245))  # a glint on the roof
    guide = np.asarray(image.resize((W, H), Image.Resampling.BOX))
    number = np.asarray(number.resize((W // 2, H // 2), Image.Resampling.NEAREST)).astype(int)
    things = [
        Thing(number == 0, 1.0, 0.5, 0.6, 0.1),
        Thing(number == 1, 0.6, 0.3, 0.3, 0.2),
        home := Thing(number == 2, 0.2, 0.13, 0.33, 0.9),
        Thing(number == 3, 0.18, 0.015, 0.1, 1.0, within=home, part=True),
    ]
    focus = np.float32([0.05, 0.12, 0.6, 1.0])[number]
    drawn = np.asarray(lines.resize((W, H), Image.Resampling.BOX)) > 127
    return guide, Scene(things, number, focus), drawn


def within(points):
    """all pixels in a shape"""
    image = Image.new("1", (W, H))
    ImageDraw.Draw(image).polygon(points, 1)
    return np.asarray(image)


def paint(kind, finish="detailed", what=None, watch=None):
    """a painting of it by one of the painters: Krita, the painter and what it said. what: another picture,
    and what is in it. watch: is called with Krita after every few strokes and gets told the stage"""
    rgba = np.full((H, W, 4), 255, np.uint8)
    krita = FakeKrita(scene.Drawing(W, H, [scene.Layer("Paper", rgba)]))
    d, (guide, there) = Drawing(krita), what or picture()[:2]
    painter = kind(d, d.add("House"), guide, there, 1)
    painter.rush, said = 4, []
    for stage in painter.paint(finish):
        for some in krita.drawn:
            some.setdefault("stage", stage)
        said.append(stage)
        if watch:
            watch(krita, stage)
    return krita, painter, said


def looks(krita):
    """the whole picture, red green blue, but without the grain of paper that may lie over it"""
    now = np.full((H, W, 3), 255, np.uint8)
    for layer in krita.work.layers:
        if layer.name != "House, paper":
            now = on_white(layer.rgba, now)
    return now


def off(krita, guide):
    """how different it looks from this picture, everywhere"""
    return np.linalg.norm(seen(looks(krita)) - seen(guide), axis=2)

# SPDX-License-Identifier: GPL-3.0-or-later
"""An anime illustration after a small drawing in which every line is known. Krita and the models that look
at a picture are stand-ins."""

import itertools
from dataclasses import replace

import numpy as np
import pytest
from house import DARK, H, K, W, looks, off, paint, picture
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from nyalette_worker import anime
from nyalette_worker.hand import seen

STAGES = list(anime.STAGES)


def watch_later(watch):
    """watches only what lies over the lines"""
    return lambda krita, stage: watch(krita, stage) if stage in (anime.SHINE, anime.TOUCH) else None


@pytest.fixture(scope="module")
def painting():
    return paint(anime.Illustrator)


def test_the_order_of_work(painting):
    assert [stage for stage, _ in itertools.groupby(painting[2])] == STAGES


@pytest.mark.parametrize(("finish", "stages"), [("rough", STAGES[:4]), ("loose", STAGES[:6])])
def test_how_far_it_goes(finish, stages):
    _, painter, said = paint(anime.Illustrator, finish)
    assert [stage for stage, _ in itertools.groupby(said)] == stages
    assert [x.name for x in painter.layers] == ["House", "House, lines"]


def test_lines_colours_and_light_are_layers_of_their_own(painting):
    krita, painter, _ = painting
    assert [x.name for x in krita.work.layers] == ["Paper", "House", "House, lines", "House, light"]
    assert [x.name for x in painter.layers] == ["House", "House, lines", "House, light"]
    colours, lines = (seen(krita.work[name].rgba[..., :3])[..., 0] for name in ("House", "House, lines"))
    drawn = picture()[2]
    assert (krita.work["House"].rgba[..., 3] == 255).all(), "there are colours below the lines, too"
    assert np.quantile(colours[drawn], 0.05) > 45, "but not the lines themselves"
    assert np.median(lines[krita.work["House, lines"].rgba[..., 3] > 200]) < 35


def test_every_line_is_there_and_no_other(painting):
    ink, drawn = painting[0].work["House, lines"].rgba[..., 3] > 127, picture()[2]
    near = ndi.distance_transform_edt(~ink)
    assert (near[drawn] <= 1.5).mean() > 0.97
    assert (ndi.distance_transform_edt(~drawn)[ink] <= 2).mean() > 0.97
    assert ink.sum() == pytest.approx(drawn.sum(), rel=0.35), "about as wide"


def test_a_line_is_drawn_in_one_go(painting):
    krita, _, said = painting
    lines = [
        line for d, does in zip(krita.drawn, said, strict=True) if does == anime.INK for line in d["lines"]
    ]
    assert len(lines) < 30, "there are six of them, and seven corners"
    wire = [line for line in lines if np.ptp(line[:, 0]) > 320 and line[:, 1].max() < 200]
    assert len(wire) == 1


def test_it_looks_like_the_picture(painting):
    krita, _, _ = painting
    wrong = off(krita, picture()[0])
    assert np.median(wrong) < 2.5 and np.quantile(wrong, 0.95) < 9
    assert seen(looks(krita)[148:152, 511:513]).mean((0, 1))[0] > 92, "with the glint"


def with_an_eye():
    """the same house, and on its wall an eye, in which every line is beside another one"""
    guide, there, _ = picture()
    image = Image.new("RGB", (W * K, H * K))
    image.paste(Image.fromarray(guide).resize(image.size, Image.Resampling.NEAREST))
    pen = ImageDraw.Draw(image)
    for box, colour in (
        ((412, 334, 440, 350), DARK),
        ((414, 337, 438, 349), (250, 248, 244)),
        ((420, 335, 433, 350), DARK),
        ((421.5, 336.5, 431.5, 348.5), (70, 150, 84)),
        ((424.5, 339, 429, 346), DARK),
    ):
        pen.ellipse([v * K for v in box], colour)
    focus, eye = there.focus.copy(), np.zeros(there.focus.shape, bool)
    eye[165:177, 204:222] = True
    focus[eye] = 1
    return (np.asarray(image.resize((W, H), Image.Resampling.BOX)), replace(there, focus=focus)), eye


def test_the_last_look_is_for_what_is_small():
    what, eye = with_an_eye()
    at, before = np.repeat(np.repeat(eye, 2, 0), 2, 1), {}

    def watch(krita, stage):
        before[stage] = off(krita, what[0])[at].mean(), krita.work["House, lines"].rgba.copy()

    paint(anime.Illustrator, what=what, watch=watch_later(watch))
    (shone, _), (touched, lines) = before[anime.SHINE], before[anime.TOUCH]
    assert touched < 0.6 * shone and touched < 4, f"{shone:.1f}, and then {touched:.1f}"
    assert (lines == before[anime.SHINE][1]).all(), "the lines stay as they are, and it lies over them"


def test_a_glint_lies_over_the_lines_on_a_layer_of_its_own():
    light = {}

    def watch(krita, stage):
        light[stage] = krita.work["House, light"].rgba[..., 3] > 127

    krita, _, _ = paint(anime.Illustrator, watch=watch_later(watch))
    y, x = np.nonzero(light[anime.SHINE])
    assert 10 < len(x) < 50 and np.hypot(x - 511.5, y - 149.5).max() < 6, "nothing but the glint"
    roof = seen(krita.work["House"].rgba[144:156, 506:518, :3])
    assert roof[..., 0].max() < 65, "and below it, there is only the roof"


def test_flat_colours_first(painting):
    """up to the shadows, every thing has one colour, or two if there is a hard edge"""
    flat = paint(anime.Illustrator, "rough")[0].work["House"].rgba
    for box in ((400, 330, 530, 395), (60, 450, 700, 540), (420, 215, 445, 390)):
        x0, y0, x1, y1 = box
        assert seen(flat[y0:y1, x0:x1, :3]).std((0, 1)).max() < 1.2, box


def test_planes():
    guide = picture()[0]
    noisy = (guide + np.random.default_rng(0).normal(0, 4, guide.shape)).round().clip(0, 255).astype(np.uint8)
    flat = anime.planes(noisy, anime.FEW).astype(int)
    hill = flat[460:540, 60:700].reshape(-1, 3)
    assert np.ptp(np.quantile(hill, (0.02, 0.98), axis=0), axis=0).max() <= 5, "one colour"
    assert (
        np.abs(flat[300, 420] - (236, 214, 190)).max() < 8
        and np.abs(flat[300, 565] - (176, 146, 160)).max() < 8
    )
    assert np.abs(flat[300, 536] - flat[300, 543]).max() > 30, "and a sharp edge"


def test_colours_go_on_below_the_lines():
    guide, _, drawn = picture()
    colours = anime.without(guide, anime.inked(guide, np.ones(drawn.shape))[2])
    assert np.quantile(seen(colours)[..., 0][drawn], 0.02) > 45
    assert np.abs(colours[395, 480].astype(int) - (236, 214, 190)).max() < 12
    assert np.abs(colours[406, 480].astype(int) - (104, 160, 104)).max() < 12
    assert anime.without(guide, drawn | True) is guide, "nothing to take it from"


def test_a_dark_lock_between_two_lines_keeps_its_colour():
    lock, image = (92, 72, 60), Image.new("RGB", (400 * K, 300 * K), (240, 226, 214))
    pen = ImageDraw.Draw(image)
    pen.polygon([(x * K, y * K) for x, y in ((180, 30), (189, 30), (229, 270), (220, 270))], lock)
    for x in (180, 189):
        pen.line([(x * K, 30 * K), ((x + 40) * K, 270 * K)], DARK, 2 * K)
    guide = np.asarray(image.resize((400, 300), Image.Resampling.BOX))
    lines, _, there = anime.inked(guide, np.zeros((300, 400)))
    assert len(lines) == 2, "one on each side"
    colours = anime.without(guide, there).astype(int)
    for y in range(60, 240, 20):
        x = round(184.5 + 40 * (y - 30) / 240)
        assert np.abs(colours[y, x] - lock).max() < 16, y
        assert np.abs(colours[y, [x - 12, x + 12]] - (240, 226, 214)).max() < 8, y

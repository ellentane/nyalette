# SPDX-License-Identifier: GPL-3.0-or-later
"""Large drawings. A page at 600 dpi has 35 million pixels, and mixing colours takes 16 bytes for each of
them, so only a part of a layer may be worked on at once."""

import tracemalloc
from pathlib import Path

import numpy as np
import pytest

import scene
from fake_krita import FakeKrita
from nyalette_worker import drawing
from nyalette_worker.drawing import Drawing, Rect
from nyalette_worker.pixels import Placing, light
from nyalette_worker.tools import Tools

W, H, LAYERS = 3000, 2000, 5
BOX = [0.05, 0.05, 0.95, 0.95]


class Large(FakeKrita):
    """needs next to nothing itself: no copy of everything before each step, and no picture"""

    def do_mark(self):
        pass

    def do_read(self, rect, id="", step=1, **how):
        file, (x, y, w, h) = self.folder / "large", rect
        with open(file, "wb") as f:
            for top in range(y, y + h, 64 * step):
                rows = min(64 * step, y + h - top)
                part = np.full((-(-rows // step), -(-w // step), 4), 255, np.uint8)
                if id:
                    found = super().do_read([x, top, w, rows], id=id, step=step, **how)["file"]
                    part = np.fromfile(found, np.uint8)
                    Path(found).unlink()
                f.write(part)
        return {"file": str(file)}


@pytest.mark.parametrize(
    ("tool", "how"),
    [
        ("move", {"by": [0.02, 0.01]}),
        ("move", {"rotate": 7, "scale": 0.9}),
        ("copy", {"places": [{"by": [0.02, 0.01], "scale": 1.1}]}),
        ("recolour", {"colour": "#3060d0"}),
        ("remove", {}),
    ],
)
def test_a_large_object_on_many_layers(tool, how, monkeypatch):
    monkeypatch.setattr(drawing, "LONG", W // 4)
    y, x = np.ogrid[:H, :W]
    ball = np.hypot((x - W / 2) / (0.45 * W), (y - H / 2) / (0.45 * H)) < 1
    d = scene.Drawing(W, H)
    for i in range(LAYERS):
        d.layer(f"Layer {i}").rgba[ball] = (200 - 30 * i, 90 + 20 * i, 60, 255)

    class Eye:
        def outlines(self, rgb, box):
            return ball[None, ::4, ::4]

    t = Tools(Drawing(Large(d)), Eye())
    tracemalloc.start()
    try:
        t.run(tool, {"what": "the ball", "box": BOX, **how})
        most = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    layer = 4 * W * H  # bytes, as Krita keeps it
    assert most < 10 * layer, f"{most / layer:.1f} times as much as one layer"


@pytest.mark.parametrize(
    "how",
    [{}, {"mirror": True}, {"rotate": 33}, {"rotate": 90, "scale": 1.7}, {"scale": 0.3, "mirror": True}],
)
def test_the_parts_of_a_piece_fit_together(how):
    """no edges where they meet, and the same as if it had been turned at once"""
    r = np.random.default_rng(1)
    rgba = r.integers(0, 256, (900, 1300, 4), np.uint8)
    rgba[..., 3] = np.where(r.random((900, 1300)) > 0.3, 255, 90)
    old, room = Rect(-100, 50, 1200, 950), Rect(-3000, -3000, 5000, 5000)
    placing = Placing(old, np.array([600.0, 400]), np.array([700.5, 300]), room, **how)
    everything = light(rgba)

    def piece(rect):
        return everything[rect.moved(100, -50).cut]

    parts = placing.parts()
    whole = np.zeros((placing.rect.h, placing.rect.w, 4), np.float32)
    seen = np.zeros(whole.shape[:2], int)
    for part in parts:
        at = part.moved(-placing.rect.x0, -placing.rect.y0).cut
        whole[at] = placing.light(part, piece)
        seen[at] += 1
    assert len(parts) > 1 and (seen == 1).all()
    assert np.abs(whole - placing.light(placing.rect, piece)).max() < 0.01

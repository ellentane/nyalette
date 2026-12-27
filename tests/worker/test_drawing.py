# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np
import pytest

import scene
from fake_krita import FakeKrita
from kriter_worker.drawing import Drawing, Rect


def small_scene(w=200, h=120):
    d = scene.Drawing(w, h)
    d.layer("Paper").rgba[:] = 255
    d.layer("Lines").rgba[30:60, 40:90] = (10, 20, 30, 200)
    return d


@pytest.mark.parametrize(
    ("w", "h", "k"), [(1600, 1200, 1), (3000, 2000, 1), (3001, 2000, 2), (4960, 7016, 3)]
)
def test_large_drawings_are_looked_at_smaller(w, h, k):
    class Empty:
        def do(self, order):
            return {"w": w, "h": h, "active": "", "layers": []}

    d = Drawing(Empty())
    assert d.k == k
    assert max(d.shape) <= 3000


def test_only_what_changed_is_read_again():
    krita = FakeKrita(small_scene())
    d = Drawing(krita)
    lines, paper = d.named("Lines"), d.named("Paper")
    for _ in range(3):
        d.small(lines), d.small(paper), d.small()
    assert (krita.asked["read Lines"], krita.asked["read Paper"], krita.asked["read picture"]) == (1, 1, 1)
    d.put(lines, Rect(0, 0, 10, 10), np.full((10, 10, 4), 99, np.uint8))
    d.small(lines), d.small(paper), d.small()
    # what was written is known without asking, only the finished picture is new
    assert (krita.asked["read Lines"], krita.asked["read Paper"], krita.asked["read picture"]) == (1, 1, 2)
    assert (d.small(lines)[:10, :10] == 99).all()


def test_reading_back_gives_what_was_written():
    for w in (200, 7000):
        krita = FakeKrita(small_scene(w))
        d = Drawing(krita)
        lines = d.named("Lines")
        new = np.random.default_rng(1).integers(0, 256, (31, 47, 4), np.uint8)
        d.put(lines, Rect(50, 20, 97, 51), new)
        assert (d.crop(lines, Rect(50, 20, 97, 51)) == new).all()
        assert (d.crop(lines, Rect(40, 52, 50, 60)) == (10, 20, 30, 200)).all()
        assert (d.crop(lines, Rect(40, 30, 50, 40), of="start") == (10, 20, 30, 200)).all()
        assert not list(krita.folder.iterdir()), "files are left behind"


def test_a_failed_step_can_be_taken_back():
    krita = FakeKrita(small_scene())
    d = Drawing(krita)
    before = d.small().copy()
    d.mark()
    d.put(d.named("Lines"), Rect(0, 0, 50, 50), np.full((50, 50, 4), 77, np.uint8))
    d.add("New")
    d.set(d.named("Paper"), visible=False)
    assert (d.small() != before).any()
    d.back()
    assert [x.name for x in d.layers] == ["Paper", "Lines"]
    assert (d.small() == before).all()
    assert (d.small(d.named("Lines")) == krita.start["Lines"].rgba).all()


def test_the_smaller_version_covers_every_pixel():
    s = small_scene(7000, 300)
    s["Lines"].rgba[200, 5000] = (255, 0, 0, 3)  # hardly visible, but there
    d = Drawing(FakeKrita(s))
    assert d.k == 3
    lines = d.named("Lines")
    ink = d.small(lines)[..., 3] > 0
    everything = d.all
    assert d.enlarge(ink, everything)[s["Lines"].rgba[..., 3] > 0].all()
    r = d.full(Rect.of(ink))
    assert r.x0 <= 40 and r.x1 >= 5001 and r.y0 <= 30 and r.y1 >= 201


def test_what_was_edited():
    d = Drawing(FakeKrita(small_scene()))
    assert d.edited() == {}
    d.put(d.named("Lines"), Rect(70, 10, 80, 20), np.full((10, 10, 4), 50, np.uint8))
    new = d.add("New")
    d.put(new, Rect(0, 0, 5, 5), np.full((5, 5, 4), 50, np.uint8))
    assert d.edited() == {d.named("Lines"): [Rect(64, 0, 128, 64)], new: [Rect(0, 0, 64, 64)]}

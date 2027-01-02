# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np
import pytest

import scene
from fake_krita import FakeKrita
from nyalette_worker.drawing import Drawing, Rect
from nyalette_worker.talk import Stopped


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
        assert (d.crop(lines, Rect(40, 30, 50, 40), of="before") == (10, 20, 30, 200)).all()
        assert not list(krita.folder.iterdir()), "files are left behind"


def test_a_stroke_brings_back_what_it_left():
    krita = FakeKrita(small_scene())
    d = Drawing(krita)
    lines, part = d.named("Lines"), Rect(60, 60, 110, 90)
    line = np.array([[70, 70, 1.0], [100, 80, 1.0]])
    new = d.draw(lines, "ink", 6, 1.0, 0x204060, [line], then=part)
    assert (new == krita.work["Lines"].rgba[part.cut]).all() and (new == (32, 64, 96, 255)).all(2).any()
    assert krita.asked["strokes"] == 1 and krita.asked["read"] == 0, "it asks a second time"
    assert d.draw(lines, "ink", 6, 1.0, 0x204060, [line]) is None
    assert not list(krita.folder.iterdir()), "files are left behind"


def test_stop_leaves_no_large_files_behind(monkeypatch):
    krita, new = FakeKrita(small_scene()), np.full((10, 10, 4), 99, np.uint8)
    d = Drawing(krita)
    lines, points = d.named("Lines"), np.array([[1.0, 1, 1], [9, 9, 1]])

    def stop(order, **details):
        assert (krita.folder / details["file"]).exists()
        raise Stopped

    with monkeypatch.context() as m:
        m.setattr(krita, "do", stop)
        for change in (
            lambda: d.put(lines, Rect(0, 0, 10, 10), new),
            lambda: d.draw(lines, "ink", 5, 1, 0, [points]),
        ):
            with pytest.raises(Stopped):
                change()
            assert not list(krita.folder.iterdir())
    d.put(lines, Rect(0, 0, 10, 10), new)
    assert (krita.work["Lines"].rgba[:10, :10] == 99).all()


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


def order(krita):
    """the layers from the bottom to the top, those in groups with their depth"""
    return " ".join(x.name + "'" * (x.depth - 1) for x in krita.work.layers)


@pytest.mark.parametrize(
    ("layer", "where", "of", "want"),
    [
        ("Paper", "top", None, "Flower Colour' Lines' Bee Paper"),
        ("Bee", "top", None, "Paper Flower Colour' Lines' Bee"),
        ("Bee", "bottom", None, "Bee Paper Flower Colour' Lines'"),
        ("Lines", "bottom", None, "Lines Paper Flower Colour' Bee"),
        ("Bee", "above", "Colour", "Paper Flower Colour' Bee' Lines'"),
        ("Bee", "below", "Colour", "Paper Flower Bee' Colour' Lines'"),
        ("Bee", "below", "Lines", "Paper Flower Colour' Bee' Lines'"),
        ("Bee", "below", "Flower", "Paper Bee Flower Colour' Lines'"),
        ("Paper", "above", "Flower", "Flower Colour' Lines' Paper Bee"),
        ("Flower", "top", None, "Paper Bee Flower Colour' Lines'"),
        ("Flower", "below", "Paper", "Flower Colour' Lines' Paper Bee"),
        ("Colour", "below", "Lines", "Paper Flower Colour' Lines' Bee"),
    ],
)
def test_places(layer, where, of, want):
    scenery = scene.read(scene.make("flower"))
    scenery.group("Flower", "Colour", "Lines")
    krita = FakeKrita(scenery)
    d = Drawing(krita)
    d.move(d.named(layer), where, of and d.named(of))
    assert order(krita) == want
    assert [x.name for x in d.layers] == [x.name for x in krita.work.layers]


def test_a_new_layer_goes_where_it_is_wanted():
    scenery = scene.read(scene.make("flower"))
    scenery.group("Flower", "Colour", "Lines")
    krita = FakeKrita(scenery)
    d = Drawing(krita)
    d.add("A")
    d.add("B", "below", d.named("Colour"))
    d.add("C", "below", d.named("Paper"))
    assert order(krita) == "C Paper Flower B' Colour' Lines' Bee A"


def called(*names):
    """a drawing with these layers, from the bottom to the top"""
    d = scene.Drawing(40, 30)
    for name in names:
        d.layer(name).rgba[5:9, 5:9] = 90
    return Drawing(FakeKrita(d))


def test_layers_with_the_same_name_get_numbers():
    d = called("Paper", "Layer 1", "Layer 1", "Layer 1 #2", "Ink")
    assert [x.label for x in d.layers] == ["Paper", "Layer 1 #3", "Layer 1 #1", "Layer 1 #2", "Ink"]
    for x in d.layers:
        assert d.named(x.label) == x
    with pytest.raises(ValueError, match="'layer 1' can be 'Layer 1 #1' or 'Layer 1 #3'; say which"):
        d.named("layer 1")
    with pytest.raises(ValueError, match="no layer called 'Lines'; there are"):
        d.named("Lines")


def test_a_number_stays_while_the_drawing_changes():
    d = called("Ink", "Layer", "Layer", "Layer")
    top, middle, low = d.named("Layer #1"), d.named("Layer #2"), d.named("Layer #3")
    d.set(top, name="Eyes")
    d.move(low, "top", None)
    assert d.named("eyes") == top and d.named("Layer #2") == middle and d.named("Layer #3") == low
    new = d.add("Ink")
    assert d.layer(new.id).label == "Ink #2"
    assert d.named("Ink").id == "Ink", "the first one is still called what the model has read"
    d.mark()
    d.set(middle, name="Low")
    d.back()
    assert d.named("Layer #2") == middle
    d.set(middle, name="Low")
    d.restart()
    assert d.named("Layer #1") == top and d.named("Layer #2") == middle and d.named("Ink").id == "Ink"


@pytest.mark.parametrize("name", ["Sky", "sky", " Sky ", "'Sky'", '"sky"'])
def test_nearly_the_right_name(name):
    assert called("Paper", "Sky ", "Trees").named(name).name == "Sky "


def test_the_exact_name_goes_first():
    d = called("sky", "'Sky'", "Sky", "Sky ")
    for x in d.layers:
        assert x.label == x.name and d.named(x.name) == x

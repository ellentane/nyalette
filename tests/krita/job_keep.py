# SPDX-License-Identifier: GPL-3.0-or-later
"""Nyalette's edit arrives as one step, and whatever you did meanwhile stays yours.

In every case Nyalette changes its hidden copy, "you" change the drawing, and then the edit is previewed,
kept, undone and done again.
"""

import time

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtTest import QTest

from cases import Case, case, run_cases
from inside import (
    OUT,
    app,
    canvas,
    close,
    differences,
    kids,
    nodes,
    open_drawing,
    paint,
    press,
    sha,
    state,
    uid,
    until,
)
from krita import Selection
from nyalette.copies import Changed, Copies, top_step

NAME = "Nyalette: test"


class Edit(Case):
    def same(self, a, b, text, but=()):
        found = [d for d in differences(a, b) if d not in but]
        if "active" in found:
            names = {x["id"]: x["name"] for x in a["layers"] + b["layers"]}
            found.append(f"active: {names.get(a['active'])} -> {names.get(b['active'])}")
        self.check(not found, f"{text}: {found[:8]}")

    def node(self, name, doc=None):
        return next(n for n in nodes((doc or self.doc).rootNode()) if n.name() == name)

    def begin(self):
        self.copies = yield from Copies.make(self.helper, self.doc)

    def mine(self, name):
        """a layer in Nyalette's hidden copy"""
        return self.node(name, self.copies.work)

    def keep(self):
        """preview, keep, undo, redo. Leaves the drawing in the kept state"""
        doc, copies = self.doc, self.copies
        shown = yield from copies.show()
        picture = sha(shown.after.pixelData(0, 0, doc.width(), doc.height()))
        yield from shown.close()
        before = state(doc)
        yield from self.fresh(before, "before Keep, so the test is wrong:")
        report = yield from copies.keep(NAME)
        after = state(doc)
        self.check(after["picture"] == picture, "the preview was not what came out")
        said, came = ({**r, "step": ""} for r in (shown.report, report))
        self.same(said, came, "the preview said something else than Keep")
        yield from self.fresh(after, "after Keep")
        yield self.quiet()
        press("edit_undo")
        yield self.quiet()
        self.same(before, state(doc), "after one undo")
        yield from self.fresh(before, "after undo")
        yield self.quiet()
        press("edit_redo")
        yield self.quiet()
        self.same(after, state(doc), "after redo")
        yield from self.fresh(after, "after redo")
        self.before, self.after = before, after
        return report

    def quiet(self):
        return until(lambda: self.helper.call("ny_idle", self.doc))

    def fresh(self, was, when):
        """Krita put only the changed parts of the picture together again. Were these all of them?"""
        self.doc.refreshProjection()
        self.check(state(self.doc)["picture"] == was["picture"], f"{when} a part of the picture was old")
        yield 0

    def end(self):
        yield from self.copies.close()
        yield from close(self.doc)


def square(node, x, y, w, h, colour):
    """a filled square, colour as 0xAARRGGBB"""
    node.setPixelData(colour.to_bytes(4, "little") * (w * h), x, y, w, h)


def pixels(node, rect):
    return memoryview(bytes(node.pixelData(*rect.getRect()))).cast("I").tolist()


def merged(start, mine, yours):
    """what has to come out, pixel by pixel, and how many both of us changed"""

    def differ(a, b):
        return a != b and (a >> 24 or b >> 24)

    out, both = [], 0
    for s, m, y in zip(start, mine, yours, strict=True):
        if not differ(s, m):
            out.append(y)
        elif not differ(s, y):
            out.append(m)
        else:
            out.append(y)
            both += bool(differ(m, y))
    return out, both


@case
def everything_in_one_undo(t):
    yield from t.begin()
    work = t.copies.work
    square(t.mine("Lines"), 100, 100, 300, 200, 0xFF2040C0)
    new = work.createNode("Shadows", "paintlayer")
    work.rootNode().addChildNode(new, t.mine("Colour"))
    square(new, 500, 500, 90, 90, 0x80102030)
    t.mine("Colour").setName("Paint")
    t.mine("Paint").setOpacity(153)
    t.mine("Lines").setLocked(True)
    yield t.helper.start("ny_put", work, uid(t.mine("Bee")), uid(t.mine("Paper")), "")
    wanted = state(work)
    report = yield from t.keep()
    t.same(wanted, t.after, "not what Nyalette had made", but=("active", "picture"))
    t.check(t.before["active"] == t.after["active"], "your active layer changed")
    names = [n.name() for n in kids(t.doc.rootNode())]
    t.check(names == ["Paper", "Bee", "Paint", "Shadows", "Lines"], f"wrong order: {names}")
    t.check(report["added"] == [uid(t.node("Shadows"))], "the new layer has another id")
    t.check(not any(report[k] for k in ("clash", "gone", "locked", "moved", "yours")), f"{report}")


@case
def only_a_new_layer(t):
    yield from t.begin()
    new = t.copies.work.createNode("Copy", "paintlayer")
    t.copies.work.rootNode().addChildNode(new, t.mine("Lines"))
    square(new, 900, 200, 400, 300, 0xC02040C0)
    report = yield from t.keep()
    names = [n.name() for n in kids(t.doc.rootNode())]
    t.check(names == ["Paper", "Colour", "Lines", "Copy", "Bee"], f"{names}")
    t.check(t.before["active"] == t.after["active"], "your active layer changed")
    t.check(report["added"] == [uid(t.node("Copy"))] and not report["changed"], f"{report}")


def several(t, above, group):
    """layers over and beside each other, and some in a group of yours"""
    work, root = t.copies.work, t.copies.work.rootNode()
    w, h = work.width(), work.height()
    for name, into, blending, *what in (
        ("Sheet", root, "multiply", 0, 0, w, h, 0xFFF0E0C8),
        ("Wash", root, "normal", 0, 0, w, h, 0x402060A0),
        ("Far", root, "normal", 20, 20, 60, 60, 0xFF20C040),
        ("Light", root, "screen", w - 90, h - 90, 80, 80, 0xC0FFD060),
        ("Low", group, "normal", 200, 200, 300, 300, 0xC0C02040),
        ("High", group, "multiply", 350, 350, 300, 300, 0x8040C020),
    ):
        new = work.createNode(name, "paintlayer")
        new.setBlendingMode(blending)
        into.addChildNode(new, above if into is root else group.childNodes()[-1])
        square(new, *what)
        above = new if into is root else above
    return ["Sheet", "Wash", "Far", "Light"], ["Low", "High"]


def your_group(t, above):
    group = t.doc.createGroupLayer("Group")
    t.doc.rootNode().addChildNode(group, above)
    group.addChildNode(t.doc.createNode("Inside", "paintlayer"), None)
    yield 300
    square(t.node("Inside"), 250, 250, 300, 300, 0xFF8060C0)
    t.doc.refreshProjection()
    yield t.quiet()


@case
def several_new_layers(t):
    yield from your_group(t, t.node("Lines"))
    yield from t.begin()
    new, inside = several(t, t.mine("Colour"), t.mine("Group"))
    report = yield from t.keep()
    want = ["Paper", "Colour", *new, "Lines", ["Group", "Inside", *inside], "Bee"]
    t.check(tree(t.doc) == want, f"wrong order: {tree(t.doc)}")
    t.check(len(report["added"]) == 6 and not report["changed"], f"{report}")
    t.check(t.before["active"] == t.after["active"], "your active layer changed")


@case
def several_below_a_blur(t):
    """a filter reaches beyond the new layers, so more has to be made anew than what they cover"""
    doc, root = t.doc, t.doc.rootNode()
    yield from your_group(t, t.node("Lines"))
    everything = Selection()
    everything.select(0, 0, doc.width(), doc.height(), 255)
    through = doc.createGroupLayer("Through")
    root.addChildNode(through, t.node("Group"))
    for name, group in ("Blur", through), ("Blur inside", t.node("Group")):
        group.addChildNode(doc.createFilterLayer(name, blur(40), everything), None)
    t.node("Through").setPassThroughMode(True)
    yield 300
    doc.refreshProjection()
    yield t.quiet()
    yield from t.begin()
    several(t, t.mine("Colour"), t.mine("Group"))
    # right at the edge of the squares that Krita stores, so that the blur leaves them
    new = t.copies.work.createNode("Edge", "paintlayer")
    t.copies.work.rootNode().addChildNode(new, t.mine("Paper"))
    square(new, 704, 704, 64, 64, 0xFF101010)
    yield from t.keep()


@case
def one_below_a_blur(t):
    """the same with a single new layer, and nothing else that would hide a mistake"""
    everything = Selection()
    everything.select(0, 0, t.doc.width(), t.doc.height(), 255)
    t.doc.rootNode().addChildNode(t.doc.createFilterLayer("Blur", blur(40), everything), t.node("Lines"))
    yield 300
    t.doc.refreshProjection()
    yield t.quiet()
    yield from t.begin()
    new = t.copies.work.createNode("Edge", "paintlayer")
    t.copies.work.rootNode().addChildNode(new, t.mine("Colour"))
    square(new, 704, 704, 64, 64, 0xFF101010)
    yield from t.keep()


@case
def several_above_the_only_layer(t):
    yield from t.only("Paper")
    yield from t.begin()
    root = t.copies.work.rootNode()
    for name, colour in ("Sheet", 0x80F0E0C8), ("Wash", 0x402060A0):
        new = t.copies.work.createNode(name, "paintlayer")
        root.addChildNode(new, root.childNodes()[-1])
        square(new, 100, 100, 500, 400, colour)
    yield from t.keep()
    t.check(tree(t.doc) == ["Paper", "Sheet", "Wash"], f"wrong order: {tree(t.doc)}")


@case
def drawing_right_after_undo(t):
    """Your next line throws the undone step away, and its layers with it. Nothing may still draw them then:
    Krita crashed here when it was asked for a new picture after each layer"""
    w, h = t.doc.width(), t.doc.height()
    yield from your_group(t, t.node("Colour"))
    lines = t.node("Lines")
    for turn in range(12):
        yield from t.begin()
        for i in range(8):
            new = t.copies.work.createNode(f"Sheet {i}", "paintlayer")
            new.setBlendingMode("multiply")
            below = t.mine("Inside" if i % 2 else "Lines")
            below.parentNode().addChildNode(new, below)
            square(new, 0, 0, w, h, 0x80F0E0C8)
        before = state(t.doc)
        yield from t.copies.keep(NAME)
        yield from t.copies.close()
        yield t.quiet()
        press("edit_undo")
        paint(t.view, lines, [(40, 40 + 9 * turn), (90, 44 + 9 * turn)])
        yield t.quiet()
        press("edit_undo")
        yield t.quiet()
        t.same(before, state(t.doc), "after both undos")
        yield from t.fresh(before, "after both undos")
    yield from t.begin()  # for the end


@case
def several_and_you_sorted_yours(t):
    """their neighbours lie the other way round by now, so the lowest new layer isn't the first one"""
    everything = Selection()
    everything.select(0, 0, t.doc.width(), t.doc.height(), 255)
    t.doc.rootNode().addChildNode(t.doc.createFilterLayer("Blur", blur(40), everything), t.node("Paper"))
    yield 300
    t.doc.refreshProjection()
    yield t.quiet()
    yield from t.begin()
    work, root = t.copies.work, t.copies.work.rootNode()
    for name, above, colour in ("One", "Colour", 0xFF2040C0), ("Two", "Lines", 0x80C04020):
        new = work.createNode(name, "paintlayer")
        root.addChildNode(new, t.mine(above))
        square(new, 300, 300, 500, 400, colour)
    yield t.helper.start("ny_put", t.doc, uid(t.node("Lines")), uid(t.node("Paper")), "")
    yield t.quiet()
    yield from t.keep()
    want = ["Paper", "Lines", "Two", "Blur", "Colour", "One", "Bee"]
    t.check(tree(t.doc) == want, f"{tree(t.doc)}")


@case
def above_the_only_layer(t):
    """Krita takes the pixels of an only layer for the whole picture, until there is a second one"""
    yield from t.only("Paper")
    yield from t.begin()
    new = t.copies.work.createNode("Above", "paintlayer")
    t.copies.work.rootNode().addChildNode(new, t.mine("Paper"))
    square(new, 900, 200, 400, 300, 0xC02040C0)
    yield from t.keep()
    t.check([n.name() for n in kids(t.doc.rootNode())] == ["Paper", "Above"], "wrong layers")


@case
def the_only_layer_fades(t):
    """Krita still has a picture from the time when there were others, and they must not come back"""
    for name in ("Paper", "Colour", "Bee"):
        t.node(name).remove()
    yield t.quiet()
    yield from t.begin()
    t.mine("Lines").setOpacity(100)
    yield from t.keep()
    t.check(t.node("Lines").opacity() == 100, "it didn't fade")


@case
def your_active_layer_is_moved(t):
    t.doc.setActiveNode(t.node("Bee"))
    yield 100
    yield from t.begin()
    yield t.helper.start("ny_put", t.copies.work, uid(t.mine("Bee")), uid(t.mine("Paper")), "")
    yield from t.keep()
    t.check(t.before["active"] == t.after["active"] == uid(t.node("Bee")), "your active layer changed")


def tree(doc):
    """names of the layers, those in a group behind its name"""
    return [
        n.name() if n.type() != "grouplayer" else [n.name(), *(x.name() for x in kids(n))]
        for n in kids(doc.rootNode())
    ]


@case
def new_layer_beside_a_moved_one(t):
    """found by the endurance test: the new layer has to follow the layer that it was put on"""
    yield from t.begin()
    work = t.copies.work
    new = work.createNode("Copy", "paintlayer")
    work.rootNode().addChildNode(new, t.mine("Paper"))
    yield t.helper.start("ny_put", work, uid(t.mine("Bee")), uid(t.mine("Paper")), "")
    yield from t.keep()
    t.check(tree(t.doc) == ["Paper", "Bee", "Copy", "Colour", "Lines"], f"wrong order: {tree(t.doc)}")


@case
def into_and_out_of_a_group(t):
    doc, root = t.doc, t.doc.rootNode()
    group = doc.createGroupLayer("Group")
    root.addChildNode(group, t.node("Colour"))
    for name in ("Below", "Inside"):
        group.addChildNode(doc.createNode(name, "paintlayer"), None)
    yield 300
    yield from t.begin()
    work = t.copies.work
    yield t.helper.start("ny_put", work, uid(t.mine("Bee")), uid(t.mine("Below")), "")
    yield t.helper.start("ny_put", work, uid(t.mine("Inside")), uid(t.mine("Paper")), "")
    yield t.helper.start("ny_put", work, uid(t.mine("Lines")), uid(t.mine("Paper")), "")
    root.removeChildNode(t.node("Lines"))  # you put it somewhere else at the same time
    yield from t.keep()
    want = ["Paper", "Inside", "Colour", ["Group", "Below", "Bee"]]
    t.check(tree(doc) == want, f"wrong order: {tree(doc)}")
    t.check(t.before["active"] == t.after["active"], "your active layer changed")


@case
def you_moved_the_same_layer(t):
    doc, root = t.doc, t.doc.rootNode()
    group = doc.createGroupLayer("Group")
    root.addChildNode(group, t.node("Colour"))
    yield 300
    yield from t.begin()
    yield t.helper.start("ny_put", t.copies.work, uid(t.mine("Bee")), uid(t.mine("Paper")), "")
    bee = t.node("Bee")
    root.removeChildNode(bee)
    group.addChildNode(bee, None)
    yield 300
    report = yield from t.keep()
    t.check(tree(doc) == ["Paper", "Colour", ["Group", "Bee"], "Lines"], f"wrong order: {tree(doc)}")
    t.check(report["yours"] == [uid(bee)], f"{report}")


@case
def you_drew_elsewhere(t):
    yield from t.begin()
    square(t.mine("Lines"), 100, 100, 64, 64, 0xFF2040C0)
    at = QRect(1000, 700, 400, 200)
    paint(t.view, t.node("Lines"), [(1050, 750), (1350, 850)])
    yield t.quiet()
    yours = pixels(t.node("Lines"), at)
    report = yield from t.keep()
    t.check(pixels(t.node("Lines"), at) == yours, "your stroke changed")
    t.check(pixels(t.node("Lines"), QRect(100, 100, 64, 64)) == [0xFF2040C0] * 4096, "mine is missing")
    t.check(report["clash"] == {}, f"{report}")


def both_draw(t, at, mine, yours):
    yield from t.begin()
    start = pixels(t.node("Lines"), at)
    square(t.mine("Lines"), *mine.getRect(), 0xFF2040C0)
    paint(t.view, t.node("Lines"), yours)
    yield t.quiet()
    wanted, both = merged(start, pixels(t.mine("Lines"), at), pixels(t.node("Lines"), at))
    report = yield from t.keep()
    t.check(pixels(t.node("Lines"), at) == wanted, "not merged pixel by pixel")
    return report["clash"].get(uid(t.node("Lines")), 0), both


@case
def same_square_other_pixels(t):
    at = QRect(1280, 768, 128, 128)
    clash, both = yield from both_draw(t, at, QRect(1290, 780, 20, 100), [(1350, 790), (1390, 870)])
    t.check(clash == both == 0, f"clash {clash}, expected {both}")


@case
def same_pixels(t):
    at = QRect(1000, 700, 400, 200)
    clash, both = yield from both_draw(t, at, QRect(1100, 720, 150, 150), [(1050, 750), (1350, 850)])
    t.check(clash == both > 100, f"clash {clash}, expected {both}")


@case
def layer_deleted_meanwhile(t):
    yield from t.begin()
    gone = uid(t.node("Bee"))
    square(t.mine("Bee"), 1100, 300, 80, 80, 0xFF2040C0)
    square(t.mine("Lines"), 100, 100, 80, 80, 0xFF2040C0)
    t.doc.setActiveNode(t.node("Bee"))
    yield 100
    press("remove_layer")
    yield until(lambda: "Bee" not in [n.name() for n in kids(t.doc.rootNode())])
    report = yield from t.keep()
    t.check(report["gone"] == [gone], f"{report}")
    t.check(pixels(t.node("Lines"), QRect(100, 100, 80, 80)) == [0xFF2040C0] * 6400, "the rest is missing")
    t.check("Bee" not in [n.name() for n in kids(t.doc.rootNode())], "your deleted layer is back")


@case
def you_just_deleted_a_layer(t):
    """after that, Krita waits for more than four seconds whether you delete another one"""
    yield from t.begin()
    square(t.mine("Lines"), 100, 100, 64, 64, 0xFF2040C0)
    t.doc.setActiveNode(t.node("Bee"))
    yield 100
    press("remove_layer")
    yield 30
    began = time.monotonic()
    yield from t.copies.keep(NAME)
    took = time.monotonic() - began
    t.check(took < 0.5, f"Keep took {took:.1f} s")
    t.check(tree(t.doc) == ["Paper", "Colour", "Lines"], f"{tree(t.doc)}")
    press("remove_layer")  # the same when you ask
    yield 30
    began = time.monotonic()
    more = yield from Copies.make(t.helper, t.doc)
    took = time.monotonic() - began
    t.check(took < 0.5, f"copying took {took:.1f} s")
    yield from more.close()


@case
def you_press_esc(t):
    """Krita then stops whatever isn't finished yet, but half an edit is of no use"""
    yield from t.begin()
    for name in ("Colour", "Lines", "Bee"):  # both of us everywhere, so that it takes a moment
        square(t.mine(name), 0, 0, 1600, 1200, 0xFF2040C0)
        square(t.node(name), 0, 0, 1600, 600, 0xFF30A060)
    t.doc.refreshProjection()
    yield t.quiet()
    before = state(t.doc)
    job = t.helper.start("ny_keep", t.doc, t.copies.start, t.copies.work, NAME, "")
    QTest.keyClick(canvas(), Qt.Key.Key_Escape)
    t.check(t.helper.library.ny_job(job.number) == 0, "it was over before Esc, so the test is wrong")
    t.check((yield job), "it was stopped")
    yield t.quiet()
    t.check(pixels(t.node("Bee"), QRect(0, 600, 1600, 600)) == [0xFF2040C0] * 960000, "a part is missing")
    press("edit_undo")
    yield t.quiet()
    t.same(before, state(t.doc), "after one undo")


@case
def layers_changed_meanwhile(t):
    yield from t.begin()
    square(t.mine("Colour"), 100, 100, 80, 80, 0xFF2040C0)
    t.mine("Colour").setName("Paint")
    t.mine("Bee").setName("Wasp")
    t.mine("Wasp").setOpacity(100)
    t.doc.setActiveNode(t.node("Bee"))
    yield 100
    press("add_new_paint_layer")
    yield until(lambda: len(kids(t.doc.rootNode())) == 5)
    t.doc.setActiveNode(t.node("Colour"))
    yield 100
    press("move_layer_up")
    order = ["Paper", "Lines", "Colour", "Bee"]
    yield until(lambda: [n.name() for n in kids(t.doc.rootNode())][:4] == order)
    t.node("Colour").setName("My colours")
    t.node("Lines").setVisible(False)
    t.doc.refreshProjection()
    report = yield from t.keep()
    names = [n.name() for n in kids(t.doc.rootNode())]
    t.check(names[:4] == ["Paper", "Lines", "My colours", "Wasp"] and len(names) == 5, f"{names}")
    t.check(not t.node("Lines").visible(), "your hidden layer is visible again")
    t.check(t.node("Wasp").opacity() == 100, "my opacity is missing")
    t.check(report["yours"] == [uid(t.node("My colours"))], f"{report}")
    t.check(pixels(t.node("My colours"), QRect(100, 100, 80, 80)) == [0xFF2040C0] * 6400, "mine is missing")


@case
def layer_locked_or_moved_meanwhile(t):
    yield from t.begin()
    for name in ("Lines", "Bee", "Colour"):
        square(t.mine(name), 100, 100, 80, 80, 0xFF2040C0)
    t.node("Lines").setLocked(True)
    t.node("Bee").move(30, 40)
    t.doc.refreshProjection()
    lines, bee = state(t.doc)["layers"][2:4]
    report = yield from t.keep()
    t.check(report["locked"] == [uid(t.node("Lines"))], f"{report}")
    t.check(report["moved"] == [uid(t.node("Bee"))], f"{report}")
    t.same([lines, bee], t.after["layers"][2:4], "a layer you locked or moved changed")


@case
def groups_masks_vectors(t):
    doc, root = t.doc, t.doc.rootNode()
    group = doc.createGroupLayer("Group")
    root.addChildNode(group, t.node("Colour"))
    for name in ("Below", "Inside"):
        inner = doc.createNode(name, "paintlayer")
        group.addChildNode(inner, None)
        square(inner, 1000, 900, 200, 120, 0xFF30A060)
    group.addChildNode(doc.createFilterMask("Blur", blur(25), group), t.node("Inside"))
    t.node("Colour").addChildNode(doc.createTransparencyMask("Mask"), None)
    vector = doc.createVectorLayer("Vector")
    root.addChildNode(vector, t.node("Lines"))
    vector.addShapesFromSvg(
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400">'
        '<circle cx="200" cy="200" r="90" fill="#c03050"/></svg>'
    )
    doc.refreshProjection()
    selection = Selection()
    selection.select(300, 300, 250, 250, 255)
    doc.setSelection(selection)
    yield 300
    yield from t.begin()
    square(t.mine("Inside"), 1100, 950, 200, 120, 0xFF2040C0)
    new = t.copies.work.createNode("Shadows", "paintlayer")
    t.mine("Group").addChildNode(new, t.mine("Below"))
    square(new, 200, 200, 90, 90, 0x80102030)
    square(t.mine("Colour"), 280, 280, 60, 60, 0xFF2040C0)
    report = yield from t.keep()
    kept = untouched(t)
    press("edit_undo")
    yield until(lambda: t.helper.call("ny_idle", doc))
    t.same(untouched(t), kept, "something that Nyalette never touched changed")
    press("edit_redo")
    yield until(lambda: t.helper.call("ny_idle", doc))
    t.check(t.before["selection"] == t.after["selection"] == [300, 300, 250, 250], "your selection changed")
    names = [n.name() for n in kids(t.node("Group"))]
    t.check(sorted(names) == ["Below", "Blur", "Inside", "Shadows"], f"{names}")
    t.check(
        names.index("Shadows") == names.index("Below") + 1, f"the new layer is in the wrong place: {names}"
    )
    t.check(pixels(t.node("Colour"), QRect(280, 280, 60, 60)) == [0xFF2040C0] * 3600, "cut by your selection")
    t.check(report["clash"] == {}, f"{report}")


@case
def canvas_resized_meanwhile(t):
    yield from t.begin()
    square(t.mine("Lines"), 100, 100, 80, 80, 0xFF2040C0)
    t.doc.resizeImage(0, 0, 1700, 1300)
    t.doc.waitForDone()
    before = state(t.doc)
    for what in (t.copies.show(), t.copies.keep(NAME)):
        try:
            yield from what
            t.problems.append("Nyalette changed a drawing of another size")
        except Changed:
            pass
    t.same(before, state(t.doc), "the drawing changed")


@case
def nothing_changed(t):
    yield from t.begin()
    square(t.mine("Lines"), 100, 100, 80, 80, 0)  # writes what was there anyway
    shown = yield from t.copies.show()
    yield from shown.close()
    r = shown.report
    t.check(r["tiles"] == 0 and not r["added"] and not r["changed"], f"{r}")


def untouched(t):
    """the layers and masks that Nyalette had no business with, with all their pixels"""
    whole = (0, 0, t.doc.width(), t.doc.height())
    rows = {}
    for n in nodes(t.doc.rootNode()):
        if n.name() in ("Paper", "Lines", "Bee", "Below", "Blur", "Mask", "Vector"):
            content = (
                "".join(s.toSvg() for s in n.shapes()).encode()
                if n.type() == "vectorlayer"
                else n.pixelData(*whole)
            )
            rows[n.name()] = [n.type(), n.visible(), n.locked(), n.opacity(), n.blendingMode(), sha(content)]
    return rows


def blur(size):
    f = app.filter("blur")
    settings = f.configuration()
    settings.setProperty("halfWidth", size)
    settings.setProperty("halfHeight", size)
    f.setConfiguration(settings)
    return f


@case
def the_history_while_you_draw(t):
    """each stroke puts its step there from a thread of its own, and Krita forgets the oldest one"""
    app.writeSetting("", "undoStackLimit", "3")
    doc, view = open_drawing(OUT / "drawing.ora")
    yield 300
    lines, end, known, asked = t.node("Lines", doc), time.monotonic() + 5, set(), 0
    while time.monotonic() < end:
        for i in range(4):
            paint(view, lines, [(100, 100 + 40 * i), (160, 120 + 40 * i)], size=6)
        top, late = None, time.monotonic() + 0.3
        while top is None and time.monotonic() < late:
            top = top_step(t.helper, doc)
            t.helper.call("ny_step", doc, top or "")
            known.add(top)
            asked += 1
        yield 1
    t.notes["asked"], t.notes["steps"] = asked, len(known)
    t.check(None in known and len(known) > 20, f"only {len(known)} steps, that proves nothing")
    yield until(lambda: t.helper.call("ny_idle", doc))
    t.check(t.helper.call("ny_step", doc, top_step(t.helper, doc)) == 2, "the topmost step isn't on top")
    app.writeSetting("", "undoStackLimit", "200")
    yield from close(doc)
    yield from t.begin()  # what end() closes


def run():
    return run_cases(Edit)

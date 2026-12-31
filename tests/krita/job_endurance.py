# SPDX-License-Identifier: GPL-3.0-or-later
"""Hundreds of edits in a row, while somebody paints, adds and deletes layers. Run by tests/endurance.py.

What has to come out is worked out here with numpy from the pixels alone, not with Nyalette's own library.
Needs numpy for Krita's own Python.
"""

import os
import random
import time

import numpy as np

from inside import (
    OUT,
    Dialogs,
    Pauses,
    close,
    differences,
    kids,
    log,
    open_drawing,
    paint,
    press,
    sha,
    state,
    uid,
    until,
)
from nyalette.copies import Copies
from nyalette.helper import Helper

EDITS, SEED = int(os.environ.get("EDITS", 12)), int(os.environ.get("SEED", 1))
r = random.Random(SEED)
BRUSHES = ["b) Basic-5 Size", "d) Ink-3 Gpen", "c) Pencil-2", "b) Airbrush Soft"]


def layers(doc):
    return {uid(n): n for n in kids(doc.rootNode()) if n.type() == "paintlayer"}


def raw(doc):
    """the pixels of every layer, as height x width"""
    whole = (0, 0, doc.width(), doc.height())
    return {
        i: np.frombuffer(bytes(n.pixelData(*whole)), "<u4").reshape(doc.height(), doc.width())
        for i, n in layers(doc).items()
    }


def differ(a, b):
    """what can't be seen has no colour"""
    return (a != b) & ((a >> 24 > 0) | (b >> 24 > 0))


def visible(pixels):
    """the same for a whole picture. Krita may leave other colours in the holes after every redrawing"""
    a = np.frombuffer(bytes(pixels), "<u4")
    return sha(np.where(a >> 24 > 0, a, 0).tobytes())


def whole(doc):
    return state(doc) | {"picture": visible(doc.pixelData(0, 0, doc.width(), doc.height()))}


def settings(doc):
    return {
        i: [n.name(), n.opacity(), n.visible(), n.locked(), n.blendingMode()] for i, n in layers(doc).items()
    }


def spot(doc, largest):
    w, h = (r.randrange(8, min(largest, side // 2)) for side in (doc.width(), doc.height()))
    return r.randrange(0, doc.width() - w), r.randrange(0, doc.height() - h), w, h


def nyalette_edits(helper, copies, i, spots):
    """a random edit in the hidden copy. spots: where it painted"""
    work = copies.work
    mine = list(layers(work).values())
    free = [n for n in mine if not n.locked()]
    for _ in range(r.randrange(0, 4)):
        x, y, w, h = spot(work, 500)
        node = r.choice(free)
        spots.append((uid(node), x, y, w, h))
        colour = r.choice([0, 0xFF000000, 0x80000000]) | r.randrange(1 << 24)
        pixels = np.full((h, w), colour if colour >> 24 else 0, "<u4")
        if r.random() < 0.5:  # single pixels all over the place instead of a square
            old = np.frombuffer(bytes(node.pixelData(x, y, w, h)), "<u4").reshape(h, w)
            pixels = np.where(np.random.default_rng(i).random((h, w)) < 0.3, pixels, old)
        node.setPixelData(pixels.tobytes(), x, y, w, h)
    if r.random() < 0.5:
        new = work.createNode(f"Nyalette {i}", "paintlayer")
        work.rootNode().addChildNode(new, r.choice(mine))
        x, y, w, h = spot(work, 700)
        new.setPixelData(np.full((h, w), 0xC0408020 + i, "<u4").tobytes(), x, y, w, h)
    if r.random() < 0.2:
        r.choice(mine).setName(f"Name {i}")
    if r.random() < 0.2:
        r.choice(mine).setOpacity(r.randrange(60, 256))
    if r.random() < 0.2:
        a, b = r.sample(mine, 2)
        yield helper.start("ny_put", work, uid(a), uid(b), "")


def you_paint(doc, view, spots):
    """a stroke with one of your brushes, often right where Nyalette works. It may outlast this function"""
    free = {i: n for i, n in layers(doc).items() if not n.locked() and n.visible()}
    n = r.choice(list(free.values()))
    x, y = r.randrange(doc.width()), r.randrange(doc.height())
    here = [s for s in spots if s[0] in free]
    if here and r.random() < 0.6:
        i, left, top, w, h = r.choice(here)
        n, x, y = free[i], left + w // 2, top + h // 2
    points = [(x, y)]
    for _ in range(r.randrange(1, 4)):
        x, y = x + r.randrange(-150, 150), y + r.randrange(-150, 150)
        points.append((x, y))
    paint(
        view,
        n,
        points,
        size=r.choice([4, 18, 60]),
        colour=f"#{r.randrange(1 << 24):06x}",
        brush=r.choice(BRUSHES),
    )


def expected(start, mine, yours):
    """pixels that have to come out, and how many both of us changed"""
    a, b = differ(start, mine), differ(start, yours)
    return np.where(a & ~b, mine, yours), int((a & b & differ(mine, yours)).sum())


def wrong(start, work, report, before, after):
    """everything about a kept edit that is not as it has to be"""
    found = []
    s, w, b, a = start["raw"], work["raw"], before["raw"], after["raw"]
    clash = {}
    for i in a:
        if i in s and i in w and i in b:
            want, both = expected(s[i], w[i], b[i])
            if both:
                clash[i] = both
            if differ(want, a[i]).any():
                found.append(f"pixels of {i}: {int(differ(want, a[i]).sum())} wrong")
        elif i in b:
            if (a[i] != b[i]).any():
                found.append(f"your new layer {i} changed")
        elif differ(w[i], a[i]).any():
            found.append(f"new layer {i} differs from the copy")
    if set(a) != (set(b) | (set(w) - set(s))):
        found.append("wrong set of layers")
    if clash != report["clash"]:
        found.append(f"clash {report['clash']}, expected {clash}")
    for i in set(s) & set(w) & set(b):
        want = [
            m if m != old and yours == old else yours
            for old, m, yours in zip(start["set"][i], work["set"][i], before["set"][i], strict=True)
        ]
        if after["set"][i] != want:
            found.append(f"settings of {i}: {after['set'][i]}, expected {want}")
    order = [i for i in work["order"] if i in after["order"]]
    if [i for i in after["order"] if i in order] != order:
        found.append("wrong order")
    return found


def everything(doc):
    return {"raw": raw(doc), "set": settings(doc), "order": list(layers(doc))}


def run():
    dialogs, pauses, helper = Dialogs(), Pauses(), Helper()
    empty = helper.call("ny_squares")
    doc, view = open_drawing(OUT / "drawing.ora")
    yield 1000
    problems, waits = [], {"copy": [], "show": [], "keep": [], "close": []}
    count = {"edits": 0, "clashes": 0, "gone": 0, "kept": 0, "strokes": 0}

    def quiet():
        helper.call("ny_settle", doc, 0)
        return until(lambda: helper.call("ny_idle", doc))

    def timed(what, steps):
        yield 10
        pauses.reset()
        began = time.perf_counter()
        result = yield from steps
        waits[what].append((pauses.longest(), (time.perf_counter() - began) * 1000))
        return result

    started = helper.call("ny_squares")
    for i in range(EDITS):
        copies = yield from timed("copy", Copies.make(helper, doc))
        spots = []
        yield from nyalette_edits(helper, copies, i, spots)
        yield until(lambda: helper.call("ny_idle", copies.work))  # noqa: B023
        start, work = everything(copies.start), everything(copies.work)

        for _ in range(r.randrange(0, 3)):
            you_paint(doc, view, spots)
            count["strokes"] += 1
        if r.random() < 0.15:
            yield quiet()
            press("add_new_paint_layer")
        yield quiet()
        if len(layers(doc)) > 7 or r.random() < 0.1:
            victims = [n for n in layers(doc).values() if not n.locked()]
            if len(victims) > 2:
                doc.setActiveNode(r.choice(victims))
                yield 60
                press("remove_layer")
                yield quiet()
            victims = None  # as long as Python holds a layer, its pixels stay
        shown = yield from timed("show", copies.show())
        picture = visible(shown.after.pixelData(0, 0, doc.width(), doc.height()))
        yield from shown.close()
        late = r.random() < 0.4
        if late:  # you are still painting when Keep is pressed
            you_paint(doc, view, spots)
            count["strokes"] += 1
        report = yield from timed("keep", copies.keep(f"Nyalette: edit {i}"))
        yield quiet()
        kept, after = whole(doc), everything(doc)
        if not late and kept["picture"] != picture:
            problems.append(f"{i}: the preview was wrong")
        press("edit_undo")
        yield quiet()
        undone, before = whole(doc), everything(doc)
        problems += [f"{i}: {x}" for x in wrong(start, work, report, before, after)]
        press("edit_redo")
        yield quiet()
        if d := differences(kept, whole(doc)):
            problems.append(f"{i}: redo differs: {d[:5]}")
        if i % 3:
            press("edit_undo")
            yield quiet()
            if d := differences(undone, whole(doc)):
                problems.append(f"{i}: the second undo differs: {d[:5]}")
        else:
            count["kept"] += 1
        yield from timed("close", copies.close())
        count["edits"] += 1
        count["clashes"] += bool(report["clash"])
        count["gone"] += bool(report["gone"])
        if i % 25 == 24:
            log(
                "round",
                edit=i + 1,
                squares=helper.call("ny_squares"),
                layers=len(layers(doc)),
                wrong=len(problems),
            )
    held = helper.call("ny_squares")
    yield from close(doc)
    yield 1500
    middle = lambda x: round(sorted(x)[len(x) // 2], 1)  # noqa: E731
    log(
        "done",
        seed=SEED,
        **count,
        problems=problems[:20],
        wrong=len(problems),
        dialogs=dialogs.seen,
        squares={
            "without a drawing": empty,
            "at first": started,
            "at the end": held,
            "after closing": helper.call("ny_squares"),
        },
        pause_ms={k: [middle([a for a, _ in v]), max(a for a, _ in v)] for k, v in waits.items()},
        takes_ms={k: [middle([b for _, b in v]), round(max(b for _, b in v), 1)] for k, v in waits.items()},
    )

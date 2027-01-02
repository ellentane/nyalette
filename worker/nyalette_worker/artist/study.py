# SPDX-License-Identifier: GPL-3.0-or-later
"""What she knows about a picture before she begins: its parts and where they are, the lines that she would
draw of them, the guidelines that help her to get them right, and what each of them is made of.

The assistant says it, several questions at a time, and SAM finds where exactly the parts end.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from .. import find
from ..talk import Sorry
from . import lines
from .means import BY

SIDE = 1000  # the longer side of the picture in which the parts are named
AT_ONCE = 3  # questions to the assistant

NAMES = """\
You are a painter who is about to paint a picture after this reference, with a pen tablet, in about an hour \
and a half.
Before you begin you look at what is there. Name the things and their parts the way you would speak of them \
while you paint: whatever you would draw or paint as one piece and then leave for the next. A head, an ear, \
an eye, a leg, a paw, a sleeve, a hand, a roof, the far hills, the snow in front. Between 12 and 30 in all.
Big things are divided into the parts that you would work on one after the other; small unimportant things \
stay whole or are put together. Together the parts cover the whole picture.
Coordinates are pixels of the picture that you see. A box goes around everything of the part that can be \
seen. The points lie on the part itself, well inside, and not on something that is in front of it."""
GUIDES = """\
You are an illustrator with twenty years of life drawing behind you. You are about to draw after a \
reference, freehand, with a pencil on a pen tablet. Before any shape you put down the few lines that help \
you to get it right. You give those, and nothing else.

Which ones they are depends on what is there:
- A person or an animal that is large enough: its line of action. One long C or S curve through the whole \
pose, from the head along the spine into the leg or the tail that carries it on. It runs inside the body and\
 isn't its outline. Then, if the body shows them, the tilt of the shoulders and of the hips, each a short \
straight line.
- A head that is turned to us, even partly: the middle of the face from the forehead to the chin, and the \
line on which both eyes lie. Both bend around the form of the head.
- A street, a room, anything built: eye level as one straight line across the page, then two to five \
straight lines that run to the same point on it, along which the kerbs, roofs, shelves or table edges will \
lie.
- Something long that lies at an angle, such as a telescope, a boat or a branch: its axis.
- Where the main thing ends at the top and at the bottom: a short level mark each.
What can be drawn without help gets none. 3 to 14 lines in all, in the order in which you make them: what \
the picture is about first, unless it stands in a space that has to be right before it.

Points are pixels of the picture that you see: x and y in turn, 2 points for a straight line, 3 to 6 for a \
curve. Lines may run past the thing, as they do when a hand draws them fast."""
MADE = """\
You are a painter who picks brushes for a picture. For each part you say what it looks like it is made of, \
as far as its surface goes. fur-short: on faces and legs. woods: distant trees and hills. wet: streets and \
floors that shine after rain. water: sea, waves, rivers, lakes. glow: lamps, flames, shining windows. \
general: anything smooth or that fits nothing else, such as eyes, walls, paper, glass."""

SHOWN = "The reference:"
TEXT, NUMBER = {"type": "string"}, {"type": "number"}
KINDS = (
    *("ground", "body", "head", "limb", "feature", "hair", "cloth", "object", "building", "plant"),
    *("light", "texture"),
)
PARTS = lines.listed(
    "",
    name={**TEXT, "description": "short, like 'left ear'"},
    of={
        **TEXT,
        "description": "the name of the larger part that it belongs to, which has to be in the list too, "
        "or ''",
    },
    kind={
        **TEXT,
        "enum": KINDS,
        "description": "ground: sky, hills, floor, walls, water, snow. "
        "feature: eye, nose, mouth, hand, anything small that people look at",
    },
    box={"type": "array", "items": NUMBER, "description": "left, top, right, bottom"},
    points={
        "type": "array",
        "items": {"type": "array", "items": NUMBER},
        "description": "one to four points, x and y",
    },
    matters={
        **NUMBER,
        "description": "0 to 1: how much of your time it deserves. 1 for what the picture is about",
    },
    far={**NUMBER, "description": "0 nearest, 1 farthest"},
)
ABOUT = {**TEXT, "description": "what the picture is about, in one sentence"}


@dataclass
class Study:
    """of a picture. Lines are in its pixels"""

    guide: Image.Image
    about: str
    parts: list  # name, kind, of, box, points, matters, far of each
    within: list  # for each part the numbers of those that it lies in, the smallest first
    number: np.ndarray = None  # a smaller map: which part is where
    lines: dict | None = None  # see lines.Plan
    guides: list = field(default_factory=list)  # what, helps, points
    made: dict = field(default_factory=dict)  # what each part is made of, one of means.BY

    @property
    def size(self):
        return self.guide.size


def named(guide, asking):
    """a Study with the names of what is in a picture (a PIL image). asking(what, rules, shape, pictures,
    words) gives the answer of the assistant, see ../aside.py"""
    small = smaller(guide)
    shape = lines.shape(about=ABOUT, parts=PARTS)
    words = f"{large(small)} What is there?"
    said = asking("naming its parts", NAMES, shape, [(SHOWN, small)], words)
    k = guide.width / small.width
    parts = sound(
        [{**p, "box": [x * k for x in p["box"]], "points": scaled(p["points"], k)} for p in said["parts"]]
    )
    if not parts:
        raise Sorry("The model found nothing in the picture.")
    return Study(guide, said["about"], parts, kin(parts))


def worked_out(study, eye, asking, check=lambda: None):
    """finds out all the rest. check() raises something when the person wants it to stop"""
    asked = lines.questions(study)
    several = ThreadPoolExecutor(AT_ONCE + 1)
    try:
        drawn = [several.submit(lines.ask, study, view, asking) for view in asked]
        more = [several.submit(f, study, asking) for f in (guidelines, materials)]
        small = smaller(study.guide)
        study.number = shared(study, outlined(study, small, eye, check))
        plan = lines.Plan(study, asked, [x.result() for x in drawn])
        view = lines.again(study, asked)
        _, strokes = lines.ask(study, view, asking, lines.sheet(study.size, plan.built()))
        plan.better(view, strokes)
        study.lines = plan.whole()
        for x in more:
            x.result()
    finally:  # if something went wrong, nobody waits for the others
        several.shutdown(wait=False, cancel_futures=True)


def guidelines(study, asking):
    names, small = [p["name"] for p in study.parts], smaller(study.guide)
    line = lines.listed(
        "",
        what={**TEXT, "description": "two to five words, such as 'the flow of the body'"},
        helps={
            "type": "array",
            "items": {**TEXT, "enum": names},
            "description": "the parts that will come out better because of this line",
        },
        p={"type": "array", "items": {"type": "integer"}, "description": "x, y, x, y, ..."},
    )
    each = ", ".join(f"{p['name']} {p['matters']}" for p in study.parts)
    words = f"{large(small)} {study.about} The parts, each with how much it matters: {each}"
    said = asking("finding guidelines", GUIDES, lines.shape(lines=line), [(SHOWN, small)], words)
    k = study.guide.width / small.width
    study.guides = [
        {**x, "points": np.reshape(x["p"][: len(x["p"]) // 2 * 2], (-1, 2)) * k}
        for x in said["lines"]
        if len(x["p"]) > 3
    ]


def materials(study, asking):
    names = [p["name"] for p in study.parts]
    one = lines.listed("", part={**TEXT, "enum": names}, of={**TEXT, "enum": list(BY)})
    words = f"What is each of its parts made of? They are: {', '.join(names)}"
    shown = [(SHOWN, smaller(study.guide))]
    said = asking("finding what they are made of", MADE, lines.shape(parts=one), shown, words)
    study.made = {x["part"]: x["of"] for x in said["parts"]}


def smaller(im):
    im = im.copy()
    im.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    return im


def large(im):
    return f"It is {im.width} pixels wide and {im.height} high."


def scaled(points, k):
    return [[x * k for x in q[:2]] for q in points if len(q) > 1]


def sound(parts):
    """every name once, and every part with a box and a point in it"""
    out, names = [], set()
    for p in parts:
        if p["name"] in names or len(p["box"]) != 4:
            continue
        names.add(p["name"])
        x0, y0, x1, y1 = p["box"]
        points = p["points"] or [[(x0 + x1) / 2, (y0 + y1) / 2]]
        matters, far = (min(1.0, max(0.0, float(p[x]))) for x in ("matters", "far"))
        out.append({**p, "points": points, "matters": matters, "far": far})
    return out


def kin(parts):
    """for each part the numbers of all that it lies in"""
    at, out = {p["name"]: i for i, p in enumerate(parts)}, []
    for i, p in enumerate(parts):
        up, j = [], at.get(p["of"])
        while j is not None and j != i and j not in up:
            up.append(j)
            j = at.get(parts[j]["of"])
        out.append(up)
    return out


def outlined(study, im, eye, check):
    """where each part is in a smaller picture, as masks. SAM gets its box and the points on it, and as what
    it is not the points of everything that isn't a part of it or around it"""
    rgb, k = np.asarray(im), im.width / study.size[0]
    parts = [{**p, "box": np.float32(p["box"]) * k, "points": scaled(p["points"], k)} for p in study.parts]
    inside = {f"image_embeddings.{i}": e for i, e in enumerate(eye.look(rgb))}
    (h, w), up = rgb.shape[:2], study.within
    wide = np.array([find.SIDE / w, find.SIDE / h], np.float32)

    def suggested(box, points, labels):
        """box: None to leave it open"""
        boxes = np.zeros((1, 0, 4)) if box is None else (box * wide).reshape(1, 1, 4)
        good, masks, _ = eye.decoder.run(
            None,
            {
                "input_points": (np.float32(points) * wide).reshape(1, 1, -1, 2),
                "input_labels": np.int64(labels).reshape(1, 1, -1),
                "input_boxes": boxes.astype(np.float32),
                **inside,
            },
        )
        return zip(good[0, 0], masks[0, 0], strict=True)

    def one(i):
        p, best = parts[i], (-1e9, None)
        box = np.sort(np.float32(p["box"]).reshape(2, 2).clip(0, (w - 1, h - 1)), 0)
        around = np.zeros((h, w), bool)
        around[int(box[0, 1]) : int(box[1, 1]) + 1, int(box[0, 0]) : int(box[1, 0]) + 1] = True
        on = p["points"][:4]
        off = [
            q
            for j, other in enumerate(parts)
            if j != i and i not in up[j] and j not in up[i]
            for q in other["points"][:2]
            if (box[0] <= q).all() and (q <= box[1]).all()
        ][:6]

        def hit(m, points):
            at = [(min(h - 1, max(0, int(y))), min(w - 1, max(0, int(x)))) for x, y in points]
            return float(np.mean([m[q] for q in at])) if at else 0.0

        for more in ([], off):
            points, labels = on + more, [1] * len(on) + [0] * len(more)
            for its in (box, None):
                for good, m in suggested(its, points, labels):
                    m = np.asarray(Image.fromarray(m).resize((w, h), Image.Resampling.BILINEAR)) > 0
                    if m.sum() < 12:
                        continue
                    score = 1.2 * (m & around).sum() / m.sum() + 1.2 * filled(m & around, box)
                    score += hit(m, on) - hit(m, off) + 0.4 * float(good)
                    if score > best[0]:
                        best = score, m & ndi.binary_dilation(around, iterations=5)
        m = around if best[1] is None else best[1]
        return m if p["kind"] == "ground" else ndi.binary_fill_holes(m)

    found = []
    with ThreadPoolExecutor(3) as several:
        try:
            for m in several.map(one, range(len(parts))):
                check()
                found.append(m)
        except BaseException:
            several.shutdown(cancel_futures=True)
            raise
    return found


def filled(m, box):
    """how much of the box's width and height a mask takes up"""
    if not m.any():
        return 0.0
    ys, xs = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
    wide, high = (max(1, x) for x in box[1] - box[0])
    return min(1, (xs[-1] - xs[0] + 1) / wide) * min(1, (ys[-1] - ys[0] + 1) / high)


def shared(study, masks):
    """gives every place to one part: to what lies within something rather than to what it lies in, then to
    what is nearer, then to the smaller one. What nobody wants goes to the nearest ground"""
    parts, up, number = study.parts, study.within, np.full(masks[0].shape, -1)

    def order(i):
        outer = parts[up[i][-1] if up[i] else i]  # the light on a road lies below whoever walks there
        return outer["kind"] != "ground", len(up[i]) > 0, len(up[i]), -parts[i]["far"], -masks[i].sum()

    for i in sorted(range(len(parts)), key=order):
        number[masks[i]] = i
    ground = np.isin(number, [i for i, p in enumerate(parts) if p["kind"] == "ground"])
    number = np.where(number < 0, nearest(number, ground if ground.any() else number >= 0), number)
    for i in range(len(parts)):  # crumbs belong to what is around them
        bits, n = ndi.label(number == i)
        if n > 1:
            size = ndi.sum_labels(np.ones(number.shape), bits, range(1, n + 1))
            number[np.isin(bits, 1 + np.flatnonzero(size < 0.06 * size.max()))] = -1
    return nearest(number, number >= 0).astype(np.int16)


def nearest(number, good):
    """for every place the number at the nearest good one"""
    if not good.any():
        return np.zeros_like(number)
    return number[tuple(ndi.distance_transform_edt(~good, return_distances=False, return_indices=True))]

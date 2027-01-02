# SPDX-License-Identifier: GPL-3.0-or-later
"""What a good artist would draw of each part of a picture.

The assistant draws: it gets the picture in several views, each part in one where it is large enough, and
answers with the strokes of a pencil. What is worth a line, where a line begins and where it may be left out
is its choice. Where exactly a line runs is in the picture: every stroke slides to the edge or the dark line
that it means, and stays a curve of one sweep.
"""

import math
import zlib
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from .curves import even, length, normals, settled, soft, through
from .fur import haired, striped

SIGHT, LONGEST = 1.1e6, 1400  # pixels of a picture for the assistant, and its longer side

RULES = """You are an illustrator with twenty years of life drawing behind you. You draw after a reference, \
with a pencil brush on a pen tablet. You answer with the strokes of your pencil in the order in which you \
make them. Somebody lays them over the reference afterwards, and somebody else looks at them alone and has \
to believe that an artist drew them in ten minutes.

You draw things, not edges. Every stroke is something that you could name: the upper lid, the far side of \
the tube, the underside of the third rung, the fold from the shoulder to the elbow. Where light, shadow, \
texture or a pattern makes an edge that isn't the shape of anything, you draw nothing.

How you draw:
- Few strokes, and long ones. A cheek is one stroke, a back is one stroke, a table's edge is one stroke. A \
stroke ends where the direction breaks or where something in front covers it, and the next one begins a \
little before that corner, so that they cross or overlap.
- A contour stays open where the form turns away from you, where dark lies against dark and where fur lies \
on fur. Never close a shape only to have it closed.
- Overlaps make depth: the line of what is in front goes on, the line of what is behind stops at it.
- Man-made things are built from their own edges: a book is its boards, its spine and the block of pages, a \
rung is its upper and its lower edge, a tube is two long sides and the ellipses at its ends. Straight is \
straight and an ellipse is an ellipse.
- Fur: its contour is a long calm line, no zigzag. In a few places, where the outline bends or where one \
mass lies over another, hairs stick out. Such a tuft is one stroke with how = "tuft" and two points: the \
middle of its root on the contour, and the tip of its longest hair, the way the fur grows there. Somebody \
else draws the single hairs. Two to five tufts for a whole animal's part, of different sizes, and never at \
equal distances.
- Hair: the outer shape first, then a few long strands from the root to the tip that show how it falls.
- Eyes as you know them from anatomy: the upper lid is the heaviest line, from corner to corner; the lower \
lid is lighter; the iris is a round shape that the upper lid cuts; the pupil has its true form, drawn as \
its outline. Then the socket or brow. Nose: the underside, the wings and the nostrils, not its whole \
outline. Mouth: the line between the lips, heavier at the corners, a short shadow below.
- Hands and paws: the outer shape as one mitten, then a line between every two fingers or toes, and the thumb.
- Patterns: of stripes, plaid, wrinkles or cracks only the few that show the form, each as one stroke along \
its middle.

Weight is how hard you press: 0.2 for a line that nearly vanishes, 0.5 for an ordinary one, 0.8 where \
something lies over something else or on the shaded underside, 1 for the few darkest accents.

Points are pixels of the picture that you see: x and y in turn, 2 points for a straight line, 3 to 12 for a \
curve. A smooth curve goes through all of them, in the direction in which your hand moves. They lie exactly \
on the thing. Look closely where it is before you write a number."""
STROKE = {
    "what": {"type": "string", "description": "one to three words: what this stroke is"},
    "weight": {"type": "number"},
    "how": {
        "type": "string",
        "enum": ["curve", "corners", "tuft"],
        "description": "curve: smooth. corners: straight from point to point. tuft: from the root to the tip",
    },
    "p": {"type": "array", "items": {"type": "integer"}, "description": "x, y, x, y, ..."},
}


def listed(about, **item):
    return {
        "type": "array",
        "description": about,
        "items": {
            "type": "object",
            "additionalProperties": False,
            "required": list(item),
            "properties": item,
        },
    }


PART = {"type": "string", "description": "its name in the list"}
LINE = listed(
    "the clean drawing, part after part",
    part=PART,
    line=listed("the outer shape and the big forms", **STROKE),
    inner=listed("what lies within and makes one recognise it", **STROKE),
)
LOOSE = listed("the first, loose pass", part=PART, **STROKE)
ORDER = {
    "type": "array",
    "items": {"type": "string"},
    "description": "all names of the list, in the order in which you draw them",
}
POINTS = {
    "type": "array",
    "items": {"type": "integer"},
    "description": "x, y, x, y: two or three points on it",
}
GONE = listed(
    "what goes",
    part=PART,
    what={"type": "string", "description": "what this stroke is, and where"},
    p=POINTS,
)

CLOSE = """\
The picture is about: {about}
Draw the clean lines of these parts, and only of these:
{rows}
{spared}What else you see is drawn in other views. At most {most} strokes in all, most of them for what \
people look at."""
SPARED = """\
These are in the picture too, but have been drawn already, so not one stroke of them: {others}. """
ALL = """\
The picture is about: {about}
Its parts: {everything}.

order: in which order you draw these parts on the empty page. What the picture is about comes first, its \
head before the rest, each part next to one that is there already; what stands around it then, and the \
background last, unless something has to stand on it.

loose: your first pass over the whole page with a wide pale pencil, 25 to 35 strokes, big masses only: \
everything on the page that is larger than a head. Long C curves, S curves and straight lines that run \
through the form and let one part flow into the next: the top of the head, the back and the tail of an \
animal in one sweep, both legs in two or three, a hill in one stroke, a table as its long edges, a stack of \
books as one block. A head is an open ring of 5 to 8 short arcs with gaps between them, followed by its ears\
 or hair as one stroke each. No eyes, no details, no joints, tubes or skeletons. These strokes lie where the\
 clean lines will lie later, so they are exact too, only simpler.

strokes: the clean lines of these parts, and only of these, at most 35 strokes:
{rows}
The other parts are drawn in closer views. Distant things get fewer and paler lines than near ones."""
AGAIN = """\
The picture is about: {about}
You come back after a break and look at your drawing as if somebody else had made it, next to the reference.\
 What does it need, so that one recognises exactly this one, and believes that somebody drew it who knows \
how it is built?

remove: strokes that are wrong, are no thing, or stand in the way of a better one that you add. Few, or \
none.
add: at most 35 strokes, what is missing most. Look for: fingers and toes that are not separated yet, claws;\
 the two or three strongest stripes or folds on every limb; where one mass lies over another and nothing \
shows it; the dark accents under things; for fur, tufts (how = "tuft", only root and tip) where it really \
sticks out, long ones at a ragged end like a tail, and a few single long hairs inside that show how the fur \
falls over the form, as curves. Nothing that is there already.
Parts: {names}."""


@dataclass
class View:
    """a part of the picture in which the assistant draws some of its parts"""

    box: tuple  # left, top, right, bottom in the picture
    which: list  # the numbers of these parts
    words: str
    shape: dict


def shape(**fields):
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def boxes(study):
    """of every part, in the picture: what the assistant said, without what sticks out"""
    b = np.float32([p["box"] for p in study.parts]).reshape(-1, 2, 2)
    return np.sort(b, 1).clip(0, study.size).reshape(-1, 4)


def views(study):
    """[(box, numbers of the parts to be drawn in it)], the whole picture first"""
    (w, h), parts, box, up = study.size, study.parts, boxes(study), study.within
    long = np.maximum(box[:, 2] - box[:, 0], box[:, 3] - box[:, 1])
    left, out = set(range(len(parts))), []

    def union(which):
        b = box[list(which)]
        return np.r_[b[:, :2].min(0), b[:, 2:].max(0)]

    def side(b):
        return max(b[2] - b[0], b[3] - b[1])

    def take(which, room):
        b = union(which)
        m, s = (b[:2] + b[2:]) / 2, np.maximum((b[2:] - b[:2]) * room, 300)
        s = np.maximum(s, s.max() * 0.66)
        b = np.r_[m - s / 2, m + s / 2]
        b -= np.r_[np.minimum(b[:2], 0), np.minimum(b[:2], 0)]  # back into the picture
        b -= np.r_[np.maximum(b[2:] - (w, h), 0), np.maximum(b[2:] - (w, h), 0)]
        out.append(
            (tuple(int(v) for v in np.r_[np.maximum(b[:2], 0), np.minimum(b[2:], (w, h))]), sorted(which))
        )
        left.difference_update(which)

    whole = {
        i
        for i, p in enumerate(parts)
        if p["kind"] in ("ground", "texture")
        or any(parts[j]["kind"] == "ground" for j in up[i])
        or long[i] > 0.52 * w
    }
    left -= whole
    heads = [i for i in left if parts[i]["kind"] == "head"]
    for i in sorted(heads, key=lambda i: -parts[i]["matters"]):  # a face with all that is in and on it
        with_it = {i} | {
            j
            for j in left
            if i in up[j]
            or (
                set(up[i]) & set(up[j])
                and parts[j]["kind"] in ("hair", "feature")
                and side(union([i, j])) < 1.7 * long[i]
            )
        }
        take(with_it, 1.3)
    roots = [i for i in left if any(i in u for u in up) and parts[i]["matters"] >= 0.5]
    for i in sorted(roots, key=lambda i: (len(up[i]), -long[i])):  # somebody from head to foot
        if i in left and parts[i]["kind"] in ("body", "head", "cloth"):
            take({i} | {j for j in left if i in up[j]}, 1.12)
    while left:  # things that stand together
        seed = max(left, key=lambda i: (parts[i]["matters"], long[i]))
        group, most = {seed}, max(1.5 * long[seed], 470)
        while True:
            near = [(side(union(group | {j})), j) for j in left - group if long[j] > 50]
            if not near or min(near)[0] > most:
                break
            group.add(min(near)[1])
        if max(parts[i]["matters"] for i in group) < 0.3:
            whole |= group
            left -= group
        else:
            take(group, 1.12)
    return [((0, 0, w, h), sorted(whole)), *out]


def questions(study):
    """what the assistant is asked, a View each. The first one is of the whole picture"""
    parts, bounds, out = study.parts, boxes(study), []
    for n, (box, which) in enumerate(views(study)):
        its = [parts[i] for i in which]
        rows = "\n".join(f"- {p['name']}" + (f" (of the {p['of']})" if p["of"] else "") for p in its)
        if not n:
            everything = ", ".join(p["name"] for p in parts)
            words = ALL.format(about=study.about, everything=everything, rows=rows)
            out.append(View(box, which, words, shape(order=ORDER, loose=LOOSE, strokes=LINE)))
            continue
        others = [
            p["name"]
            for j, p in enumerate(parts)
            if j not in which and p["kind"] != "ground" and lies_in(bounds[j], box)
        ]
        spared = SPARED.format(others=", ".join(others)) if others else ""
        most = max(20, 10 + sum(2 + 6 * p["matters"] for p in its))
        words = CLOSE.format(about=study.about, rows=rows, spared=spared, most=round(most / 5) * 5)
        out.append(View(box, which, words, shape(strokes=LINE)))
    return out


def lies_in(b, box):
    """is the middle of one box in the other?"""
    return box[0] <= (b[0] + b[2]) / 2 <= box[2] and box[1] <= (b[1] + b[3]) / 2 <= box[3]


def again(study, asked):
    """the question after a break: what does the drawing of the main thing still need?"""
    parts = study.parts
    most = max(p["matters"] for p in parts)
    main = {i for i, p in enumerate(parts) if p["matters"] > 0.95 * most}
    seen_in = [v for v in asked[1:] if main & set(v.which)] or asked[:1]
    box = max((v.box for v in seen_in), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    names = [
        p["name"]
        for p, b in zip(parts, boxes(study), strict=True)
        if p["kind"] != "ground" and lies_in(b, box)
    ]
    names = names or [p["name"] for p in parts]
    words = AGAIN.format(about=study.about, names=", ".join(names))
    return View(box, [], words, shape(remove=GONE, add=LINE))


def ask(study, view, asking, drawn=None):
    """the answer for a view: what was said, and its strokes in the picture. asking: see study.py. drawn: a
    picture of what stands on the page already"""
    box, im = view.box, study.guide.crop(view.box)
    k = min(math.sqrt(SIGHT / (im.width * im.height)), LONGEST / max(im.size))
    im = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    whole = box[2] - box[0] >= study.size[0]
    pictures = [("The reference:" if whole else "A part of the reference, enlarged:", im)]
    if drawn:
        so_far = drawn.crop(box).resize(im.size, Image.Resampling.LANCZOS)
        pictures.append(("Your drawing of it so far, in the same size and place:", so_far))
    words = f"This picture is {im.width} pixels wide and {im.height} high.\n{view.words}"
    said = asking("drawing its parts", RULES, view.shape, pictures, words)

    def strokes(field):
        rows = said.get(field, [])
        if field in ("strokes", "add"):
            rows = [
                {**s, "part": r["part"], "kind": kind}
                for r in rows
                for kind in ("line", "inner")
                for s in r[kind]
            ]
        for s in rows:
            p = np.float32(s["p"][: len(s["p"]) // 2 * 2]).reshape(-1, 2) / k + box[:2]
            if len(p) > 1 and np.ptp(p, axis=0).max() > 1:
                yield {**s, "p": p, "view": box}

    return said, strokes


STRIPES = "stripe", "band", "marking"


class Known:
    """where the parts of the picture are and what belongs together"""

    def __init__(self, study):
        self.parts, self.up, self.number = study.parts, study.within, study.number
        self.at = {p["name"]: i for i, p in enumerate(self.parts)}
        self.k = self.number.shape[1] / study.size[0]
        self.box = boxes(study)
        self.far = np.float32([p["far"] for p in self.parts])

    def one(self, name, among):
        """the part that a stroke belongs to, also when its name was not repeated to the letter"""
        if name in self.at:
            return self.at[name]
        words = set(name.lower().split())
        return max(
            among or range(len(self.parts)),
            key=lambda i: len(words & set(self.parts[i]["name"].lower().split())),
        )

    def family(self, i):
        root = self.up[i][-1] if self.up[i] else i
        return root if self.parts[root]["kind"] != "ground" else i

    def coat(self, i):
        """what has the same kind of contour: a whole animal, but of a person only the hair"""
        return i if self.parts[i]["kind"] == "hair" else self.family(i)

    def drawn_as_light(self, i):
        """glow, shadow, the Milky Way: no thing, so it gets no clean line"""
        return self.parts[i]["kind"] in ("light", "texture") and any(
            self.parts[j]["kind"] == "ground" for j in self.up[i]
        )

    def tall(self, i):
        b = self.box[self.family(i)]
        return float(max(b[2] - b[0], b[3] - b[1]))

    def inside(self, p, field):
        y, x = ((p[:, j] * self.k).astype(int).clip(0, self.number.shape[1 - j] - 1) for j in (1, 0))
        return field[y, x]


def once(views_):
    """leaves out what a view draws although a closer one does"""
    out = []
    for known, which, box, strokes in views_:
        side = max(box[2] - box[0], box[3] - box[1])
        closer = [v for v in views_ if max(v[2][2] - v[2][0], v[2][3] - v[2][1]) < side]
        drawn = [s["p"] for v in closer for s in v[3] if s["how"] != "tuft"]
        tree = cKDTree(np.concatenate(drawn)) if drawn else None
        theirs = np.isin(known.number, [i for v in closer for i in v[1] if i not in which])
        keep = []
        for s in strokes:
            if tree is not None:
                taken = (tree.query(s["p"])[0] < 0.011 * side) | known.inside(s["p"], theirs)
                if taken.mean() > 0.7:
                    continue
            keep.append(s)
        out.append(keep)
    return out


def uncovered(s, i, known, hidden):
    """a line stops where something nearer lies in front of it"""
    if i not in hidden:
        nearer = [
            j
            for j, f in enumerate(known.far)
            if f < known.far[i] - 0.015
            and j not in known.up[i]
            and i not in known.up[j]
            and known.family(i) != known.family(j)
        ]
        hidden[i] = ndi.distance_transform_edt(np.isin(known.number, nearer)) / known.k
    good = known.inside(s["p"], hidden[i]) < 5
    if good.all() or good.mean() < 0.4:  # then rather the outline is wrong than the stroke
        return [s]
    runs, n = ndi.label(good)
    at = [np.flatnonzero(runs == j + 1) for j in range(n)]
    whole = length(s["p"])
    return [
        {**s, "p": q}
        for a in at
        if len(a) > 3 and length(q := s["p"][a[0] : a[-1] + 1]) > max(10, 0.1 * whole)
    ]


def along(loose, clean, reach):
    """the loose strokes where the clean ones will lie: nobody draws a line twice in two different places"""
    tree, out = cKDTree(np.concatenate(clean)), []
    for s in loose:
        p = through(s["p"], s["how"], 5.0)
        if len(p) < 4:
            continue
        n, off = normals(p), np.linspace(-reach, reach, 21)
        d = tree.query(p[:, None] + n[:, None] * off[None, :, None])[0]
        cost = np.minimum(d, 0.5 * reach) / (0.5 * reach) + 0.5 * (off / reach) ** 2
        turn = 6 * (np.subtract.outer(off, off) / 5) ** 2
        total, came = cost[0], []
        for row in cost[1:]:
            ways = total[:, None] + turn
            came.append(ways.argmin(0))
            total = ways.min(0) + row
        i = [int(total.argmin())]
        for c in reversed(came):
            i.append(int(c[i[-1]]))
        move = soft(off[i[::-1]][:, None], max(2.0, 0.08 * len(p)))
        q = p + n * move
        out.append({**s, "p": q if s["how"] == "corners" else soft(q, max(2.0, 0.035 * len(q)))})
    return out


def blocked(lines, loose, known, side, chance):
    """a loose stroke for every long line that has none: simpler than the line, one for both edges of
    something thin, and a little too long, as a quick stroke is"""
    out, there = [], [s["p"] for s in loose]
    for s in sorted(lines, key=lambda s: -length(s["p"])):
        long = length(s["p"])
        if long < side * max(0.055, 0.11 * (1.35 - known.parts[s["of"]]["matters"])):
            continue
        p = even(s["p"], 4.0)
        if there and (cKDTree(np.concatenate(there)).query(p)[0] < 0.012 * side).mean() > 0.5:
            continue
        q = p if s["how"] == "corners" else soft(p, 0.07 * len(p))
        a, b = chance.uniform(0.01, 0.07, 2) * long
        m = max(1, len(q) // 8)

        def on(u, v, far):
            return u + (u - v) / max(1e-6, float(np.linalg.norm(u - v))) * far

        q = np.concatenate([[on(q[0], q[m], a)], q, [on(q[-1], q[-1 - m], b)]])
        there.append(even(q, 4.0))
        out.append({**s, "p": q, "weight": 0.25 + 0.2 * known.parts[s["of"]]["matters"]})
    return out


class Plan:
    """puts together what the assistant has drawn. asked: the views. said: what ask() gave back for each.
    built() is {name of a part: {"loose": [stroke], "line": [stroke], "inner": [stroke]}}, with "order" """

    def __init__(self, study, asked, said):
        self.study, self.known = study, Known(study)
        self.seed = zlib.crc32(study.guide.resize((90, 60)).tobytes())
        self.asked, self.first = asked, said[0]
        self.light = np.asarray(study.guide.convert("L"), np.float32) / 255
        self.light = ndi.gaussian_filter(np.sqrt(self.light), 2)
        self.hidden, found = {}, []
        for view, (_, strokes) in zip(asked, said, strict=True):
            its = [{**s, "of": self.known.one(s["part"], view.which)} for s in strokes("strokes")]
            found.append((self.known, view.which, view.box, its))
        self.furry = {self.known.coat(s["of"]) for v in found for s in v[3] if s["how"] == "tuft"}
        found = [(k, which, box, self.settle(box, its)) for k, which, box, its in found]
        self.groups = once(found)

    def settle(self, box, strokes):
        def fur(s):
            return self.known.coat(s["of"]) in self.furry and s["kind"] == "line"

        return settled(self.study.guide, box, strokes, fur)

    def built(self):
        known, chance = self.known, np.random.default_rng(self.seed)
        out = {p["name"]: {"loose": [], "line": [], "inner": []} for p in known.parts}

        def side(s):
            b = known.box[s["of"]]
            return float(max(b[2:] - b[:2]))

        for strokes in self.groups:
            for root in dict.fromkeys(known.coat(s["of"]) for s in strokes):
                mine = [s for s in strokes if known.coat(s["of"]) == root]
                if root in self.furry:
                    mine = haired(mine, known.tall(root), chance, side)
                for s in mine:
                    self.put(out, s, chance)
        out["order"] = list(known.at)
        return out

    def put(self, out, s, chance):
        known, i = self.known, s["of"]
        pale = known.drawn_as_light(i)
        stripe = s["kind"] == "inner" and any(w in s["what"].lower() for w in STRIPES)
        for m in striped(s, self.light, chance) if stripe else [s]:
            for t in [m] if m["how"] == "fur" else uncovered(m, i, known, self.hidden):
                weight = (0.5 + 1.3 * (t["weight"] - 0.5)) * (1.1 - 0.35 * known.far[i])
                line = made({**t, "weight": 0.25 if pale else weight}, self.study.size)
                out[known.parts[i]["name"]]["loose" if pale else s["kind"]].append(line)

    def better(self, view, strokes):
        """after the break: some strokes go and some are added"""
        known, box = self.known, view.box
        more = [{**s, "of": known.one(s["part"], None)} for s in strokes("add")]
        self.furry |= {known.coat(s["of"]) for s in more if s["how"] == "tuft"}
        for s in strokes("remove"):
            spiky = any(w in s["what"].lower() for w in ("zigzag", "tuft", "spike", "scribble"))
            near = [
                (self.apart(s, o, spiky), n, i)
                for n, g in enumerate(self.groups)
                for i, o in enumerate(g)
                if (o["how"] == "tuft") == spiky
            ]
            far, n, i = min(near, default=(1e9, 0, 0))
            if far < 0.02 * max(box[2] - box[0], box[3] - box[1]):
                self.groups[n].pop(i)
        home = next(n for n, v in enumerate(self.asked) if v.box == box)
        self.groups[home] += self.settle(box, more)

    @staticmethod
    def apart(s, o, spiky):
        """how far one stroke is from another"""
        if spiky:
            return float(np.median(np.linalg.norm(s["p"] - o["p"][0], axis=1))) / 3
        return float(np.median(cKDTree(o["p"]).query(s["p"])[0]))

    def whole(self):
        """all of it, with the loose strokes, and in the order in which the parts are drawn"""
        known, out, (answer, strokes) = self.known, self.built(), self.first
        clean, side = [s["points"] for n in known.at for s in out[n]["line"]], max(self.study.size)
        if clean:
            loose = along(list(strokes("loose")), clean, 0.014 * side)
        else:
            loose = [{**s, "p": through(s["p"], s["how"], 5.0)} for s in strokes("loose")]
        long = [
            s
            for g in self.groups
            for s in g
            if s["kind"] == "line" and s["how"] != "tuft" and not known.drawn_as_light(s["of"])
        ]
        loose += blocked(long, loose, known, side, np.random.default_rng(self.seed + 1))
        for s in loose:
            name = known.parts[known.one(s["part"], None)]["name"]
            out[name]["loose"].append(made(s, self.study.size))
        order = list(dict.fromkeys(n for n in answer["order"] if n in known.at))
        rest = sorted(
            (n for n in known.at if n not in order), key=lambda n: -known.parts[known.at[n]]["matters"]
        )
        out["order"] = order + rest
        return out


def made(s, size):
    p = np.asarray(s["p"])
    p = p if s["how"] == "fur" else even(p, 2.5)  # the tips of fur stay sharp
    return {
        "points": p.clip(-3, (size[0] + 3, size[1] + 3)).astype(np.float32),
        "weight": float(min(1, max(0.1, s["weight"]))),
        "what": s["what"],
    }


def sheet(size, lines):
    """what these lines look like on paper, for the assistant. lines: as Plan.built() gives them"""
    chance, page = np.random.default_rng(4), np.zeros(size[::-1], np.float32)

    def each(kind):
        return [s for name in lines["order"] for s in lines[name][kind]]

    for s in each("loose"):
        pencil(page, s, chance, 2.1, 0.5)
    page *= 0.45
    for s in each("line") + each("inner"):
        pencil(page, s, chance)
    return Image.fromarray((246 - 205 * page.clip(0, 1)).astype(np.uint8)).convert("RGB")


def pencil(page, s, chance, wide=1.0, dark=1.0):
    """one stroke of a pencil on a page (how dark it is, 0 to 1): the pressure comes and goes, and the hand
    isn't quite steady"""
    h, w = page.shape
    p, size = even(s["points"], 2.0), max(length(s["points"]), 1)
    n = len(p)

    def slow(sigma, much):
        return soft(chance.normal(0, 1, (n + 8, 1)), sigma)[4:-4, 0] * much * math.sqrt(2 * sigma)

    t = np.linspace(0, 1, n)
    press = np.minimum(1, 0.3 + t * size / min(22, 0.2 * size))
    press *= np.minimum(1, 0.12 + (1 - t) * size / min(45, 0.4 * size))
    press *= np.clip(1 + slow(18, 0.14), 0.7, 1.3)
    if n > 5:
        p = p + normals(p) * (slow(14, 0.55).clip(-1.5, 1.5) * min(1, size / 60))[:, None]
    r = wide * min(1, max(0.5, (size / 70) ** 0.4)) * (0.9 + 2.3 * s["weight"]) * (0.45 + 0.55 * press)
    a = dark * (0.22 + 0.68 * s["weight"]) * np.clip(press, 0.1, 1.15)
    low = np.floor(p.min(0) - 8).astype(int).clip(0, (w, h))
    high = np.ceil(p.max(0) + 8).astype(int).clip(0, (w, h))
    if (high - low).min() < 2:
        return
    im = Image.new("L", tuple((high - low) * 2))
    d, q = ImageDraw.Draw(im), (p - low) * 2
    for i in range(n - 1):
        c = int(255 * min(1, a[i]))
        d.line([*q[i], *q[i + 1]], fill=c, width=max(1, round(2 * r[i])))
        d.ellipse([*(q[i + 1] - r[i]), *(q[i + 1] + r[i])], fill=c)
    mark = im.filter(ImageFilter.GaussianBlur(0.8)).resize(tuple(high - low), Image.Resampling.BOX)
    box = page[low[1] : high[1], low[0] : high[0]]
    box += (1 - box) * (np.asarray(mark, np.float32) / 255)

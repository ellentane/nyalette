# SPDX-License-Identifier: GPL-3.0-or-later
"""What the model may do to the hidden copy. It says which object and what should happen; finding the exact
pixels and changing them is done here. Coordinates are fractions of the picture."""

import functools
import itertools
import math
import re
import time
import traceback
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import artist, checks, find, pen, rims, things
from .drawing import Drawing, Layer, Rect
from .edges import Edge, exact
from .fill import fill
from .film import WIDE, Film, OverHer, packed
from .pixels import (
    LEAST,
    Placing,
    filled,
    kept_inside,
    lay,
    light,
    number,
    on_white,
    rays,
    rounded,
    straight,
    stretch,
)
from .pixels import colour as colour_of
from .recolour import NewColour
from .speedpaint import FINISH
from .styles import EVERY, STYLES, USUAL, choices
from .talk import Sorry, Steps, Stopped

WORK = 7500  # after so many strokes an artist stops at the latest

NUMBER, TEXT, YES_OR_NO = {"type": "number"}, {"type": "string"}, {"type": "boolean"}


def several(of, exactly=None):
    return {"type": "array", "items": of, **({"minItems": exactly, "maxItems": exactly} if exactly else {})}


def fields(need, **properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(need),
        "additionalProperties": False,
    }


BOX = {**several(NUMBER, 4), "description": "tight box around the object: left, top, right, bottom"}
WITHOUT = {
    **several(several(NUMBER, 4)),
    "description": "everything inside the object's outline belongs to it, like a cat's eyes. Give the box of "
    "each thing in there that doesn't: what you see through the object or in front of it, like the eyes "
    "behind glasses, a picture in its frame, or a ball if only its shadow is to go. It stays as it is",
}
SEE_THROUGH = {
    **YES_OR_NO,
    "description": "true for something you see through, like clear glasses, an empty frame, a magnifying "
    "glass, a ring, a fence or a bent wire: nothing but its own lines belongs to it",
}
SHADOW = {
    **several(several(NUMBER, 4)),
    "description": "the box of its shadow and the box of its reflection, if you see any. They aren't part of "
    "the object, but go along with it here",
}
STROKES = {
    "brush": {**TEXT, "enum": ["ink", "pencil", "soft", "marker"]},
    "size": {
        **NUMBER,
        "description": "width at full pressure, fraction of the picture's width; a pencil line is about "
        "0.004, bold ink about 0.008",
    },
    "colour": TEXT,
    "opacity": NUMBER,
    "strokes": {
        **several(TEXT),
        "description": "one text per stroke, points separated by spaces, each point x,y,p: x and y in "
        "thousandths of the picture (0 to 1000), p is pressure 0 to 9, for example "
        '"120,340,2 180,322,6 260,330,3". The curve through the points is smooth, so few points are enough; '
        "let pressure rise and fall",
    },
    "follow": {
        **YES_OR_NO,
        "description": "pull every stroke exactly onto the existing line it runs along; use it to ink, "
        "strengthen or clean up lines",
    },
}

HERSELF = (  # so that she is the same woman in every picture
    "a dignified woman in her thirties who is part manul, the wild cat: a huge, wide mane of blue-violet "
    "hair like winter fur, flat on top, with a swept, uneven fringe; two broad, rounded, dark cat ears that "
    "lie flat to both sides at its corners; large brass-yellow eyes under heavy, level lids, and a face that "
    "shows nothing; a boxy raspberry wool jacket with a starched white collar and a brass silk scarf, dark "
    "trousers, leather slippers; a thick, dark tail with pale bands, whose blunt tip has been in the paint. "
    "You have a look of your own, so say that, too: the face is flat and graphic, with very few lines and "
    "without modelling, and the fur, hair and clothes around it are painted in thick gouache with dry "
    "bristle marks. It goes with the style anime"
)

# The words here are read by the model. They are the ones that were tried on the 22 requests.
SPEC = {
    "remove": (
        "Remove an object. Its exact lines and paint are found inside the box; what other layers show behind "
        "it stays. If it interrupts a line of something else, redraw that line with mend; only the hole is "
        "painted.",
        fields(
            ["what", "box"],
            what=TEXT,
            box=BOX,
            shadow=SHADOW,
            without=WITHOUT,
            see_through=SEE_THROUGH,
            layer={**TEXT, "description": "only on this layer"},
            mend=fields(["brush", "size", "colour", "strokes"], **STROKES),
        ),
    ),
    "copy": (
        "Put exact copies of an object on a new layer.",
        fields(
            ["what", "box", "places"],
            what=TEXT,
            box=BOX,
            without=WITHOUT,
            see_through=SEE_THROUGH,
            places=several(
                fields(
                    ["by"],
                    by={**several(NUMBER, 2), "description": "how far from the original: right, down"},
                    scale=NUMBER,
                    rotate={**NUMBER, "description": "degrees clockwise"},
                    mirror=YES_OR_NO,
                )
            ),
        ),
    ),
    "move": (
        "Move, enlarge, shrink, turn or mirror an object where it is. Give a layer without a box to take "
        "everything on that layer.",
        fields(
            ["what"],
            what=TEXT,
            box=BOX,
            without=WITHOUT,
            see_through=SEE_THROUGH,
            layer=TEXT,
            by={**several(NUMBER, 2), "description": "how far to move: right, down"},
            scale=NUMBER,
            rotate=NUMBER,
            mirror=YES_OR_NO,
        ),
    ),
    "recolour": (
        "Give an object another colour and keep its light and shadow. Black lines and details of another "
        "kind keep their colour.",
        fields(
            ["what", "box", "colour"],
            what=TEXT,
            box=BOX,
            without=WITHOUT,
            see_through=SEE_THROUGH,
            colour={**TEXT, "description": "#rrggbb"},
            layer=TEXT,
        ),
    ),
    "paint": (
        "Paint one area with a flat colour, with soft or sharp edges, for shadows, light and filling. With "
        "only_on it stays exactly inside that object.",
        fields(
            ["layer", "points", "colour", "opacity"],
            layer={**TEXT, "description": "an existing layer or the name of a new one"},
            points={
                **several(several(NUMBER, 2)),
                "description": "outline of the area, at least 3 points; where it turns in small steps it "
                "becomes a smooth curve, and sharp corners stay sharp",
            },
            colour=TEXT,
            opacity={**NUMBER, "description": "0 to 1"},
            softness={
                **NUMBER,
                "description": "edge blur as a fraction of the picture's width, 0 is sharp, 0.02 is soft",
            },
            only_on={**BOX, "description": "box of the object to stay inside"},
            under={**TEXT, "description": "a new layer goes below this layer instead of on top"},
        ),
    ),
    "draw": (
        "Draw smooth strokes with a real Krita brush.",
        fields(
            ["layer", "brush", "size", "colour", "strokes"],
            layer={**TEXT, "description": "an existing layer or the name of a new one"},
            **STROKES,
            inside={
                **YES_OR_NO,
                "description": "reach only what is already painted on this layer, like alpha lock; use it "
                "for shading, so that nothing spills over the edges",
            },
        ),
    ),
    "speedpaint": (
        "Paint a picture with Krita's brushes, stroke by stroke, while they watch: a speedpaint. It takes "
        "three to eight minutes. Use it when they want a painting, a scene or an illustration, or their "
        "drawing turned into one; not for small changes, flat shading or line drawings. An image model "
        "makes a guide from your description first, and the strokes follow that guide.",
        fields(
            ["picture", "layer", "alone"],
            picture={
                **TEXT,
                "description": "all that the painting shows, for an image model that knows nothing else: the "
                "subject, what is where and how large, light, colours, mood. What they left open is yours to "
                "make worth looking at: a moment in which something happens, weather, an unusual light, "
                "something near and something far away. How it is painted is up to style. If it shows you, "
                f"you are {HERSELF}",
            },
            style={
                **TEXT,
                "enum": list(STYLES),
                "description": f"{choices()}. {USUAL} is the default; take another one if their words or "
                "their drawing call for it",
            },
            layer={**TEXT, "description": "the name of a new layer"},
            alone={
                **YES_OR_NO,
                "description": "true: only the subject is painted, and around it everything stays as it is. "
                "false: the painting has a background and covers the whole canvas",
            },
            like_drawing={
                **YES_OR_NO,
                "description": "keep what the drawing shows, with the same outlines in the same places. The "
                "image model then sees everything that is below the new layer. Layers that the painting "
                "replaces are hidden for you. If what it replaces shares a layer with other things, remove "
                "it from that layer in a later step",
            },
            finish={
                **TEXT,
                "enum": list(FINISH),
                "description": "how far it goes: rough is large shapes only, loose adds light and shadow, "
                "detailed (the default) finishes what people look at first",
            },
            under={
                **TEXT,
                "description": "the new layer goes below this layer instead of on top, and what is above it "
                "isn't painted",
            },
        ),
    ),
    "perspective": (
        "Add perspective guides that the user's pen snaps to, one per vanishing point, plus light guide "
        "lines on their own locked layer. Points may lie outside the picture.",
        fields(["points"], points=several(several(NUMBER, 2))),
    ),
    "layer": (
        "Change a layer: rename, opacity, show, hide, lock, unlock or restack it.",
        fields(
            ["layer"],
            layer=TEXT,
            rename=TEXT,
            opacity={**NUMBER, "description": "0 to 1"},
            visible=YES_OR_NO,
            locked=YES_OR_NO,
            put={**TEXT, "description": "top, bottom, above NAME or below NAME"},
        ),
    ),
}

KINDS = {"number": (int, float), "string": str, "boolean": bool, "array": list, "object": dict}


def check(value, schema, name="args"):
    """raises ValueError, in words that help the model, unless the value is what the description asks for"""
    kind = schema["type"]
    right = isinstance(value, KINDS[kind])
    if kind == "number":
        right = right and not isinstance(value, bool) and abs(value) < 1e6
    if not right:
        raise ValueError(f"{name} has to be a {kind}, not {value!r:.60}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{name} has to be one of {schema['enum']}, not {value!r:.60}")
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            raise ValueError(f"{name} needs {schema['minItems']} values, not {len(value)}")
        for i, x in enumerate(value):
            check(x, schema["items"], f"{name}[{i}]")
    if kind == "object":
        for x in schema["required"]:
            if x not in value:
                raise ValueError(f"{name} needs {x!r}")
        for x, v in value.items():
            if x not in schema["properties"]:
                raise ValueError(f"{name} has no {x!r}, only {list(schema['properties'])}")
            check(v, schema["properties"][x], x if name == "args" else f"{name}.{x}")


def between(value, low, high, name):
    if not low <= value <= high:
        raise ValueError(f"{name} has to be from {low:g} to {high:g}, not {value:g}")


def fractions(values, name):
    """the model has mixed them up with pixels or thousandths if they are larger than this"""
    if max(map(abs, values)) > 2:
        raise ValueError(f"{name} has to be in fractions of the picture, from 0 to 1, not {values}")


FIRST = re.compile(r"(only|just|the|an?|entire|complete|whole) ", re.I)
MORE = re.compile(r" (of|on|in|with|from|behind|and|at|that) ")


def short(what, most=40):
    """a name for an object from the model's description of it"""
    what = re.split(r"[,(:;]|\. ", what)[0].strip().rstrip(".")
    what = re.sub(r" (on|in|from|of) (the )?(\S+ )?layer\b.*", "", what, flags=re.I)  # you see where it is
    while start := FIRST.match(what):
        what = what[start.end() :]
    what = re.sub(r" (only|alone)$", "", what, flags=re.I)
    if re.match(r"[A-Z][a-z'’-]* [a-z]", what):  # it was the start of a sentence
        what = what[0].lower() + what[1:]
    if len(what) > most:  # better without "of the left" than with half of it
        ends = [m.start() for m in MORE.finditer(what[: most + 1])]
        what = what[: ends[-1]] if ends else what[:most].rsplit(" ", 1)[0]
    return what


# What a painting can be made after
WHOLE = (
    "It fills the whole canvas, up to every edge, and it has depth: something near, the subject, and "
    "something far behind it, paler and softer."
)
ALONE = (
    "There is nothing behind it or around it, and no shadow on the ground. All of that stays empty and has "
    "exactly the plain colour of the attached picture's paper."
)

ENOUGH = 1_000_000  # pixels, to know what colour something large has
# what the further layers of a painting are called, after its own name
PARTS = "lines", "light", "sketch", "details", "paper"
LOOKS_OUT = 0.02  # how far an old line may be from the painting that replaces it, of the picture's side

GUIDE, GUIDE_COLOUR = "Perspective guide", (70, 130, 220)
NAMING = {"remove", "copy", "move", "recolour"}  # tools whose steps name an object

DOING = {
    "remove": "Removing the {what}",
    "copy": "Copying the {what}",
    "move": "Moving the {what}",
    "recolour": "Recolouring the {what}",
    "paint": "Painting on {layer}",
    "draw": "Drawing on {layer}",
    "speedpaint": "",  # tells it by itself, stage by stage
    "perspective": "Setting up the perspective",
    "layer": "Changing the layer {layer}",
}


def doing(name, args):
    """a step in words for the person"""
    known = {k: v for k, v in args.items() if isinstance(v, str)}
    try:
        what = short(known.get("what", ""), 80)  # the panel shows as much of it as fits
        return DOING[name].format(**known | {"what": what or "object"})
    except KeyError:  # the model has forgotten something or made it up; the step will say so
        return "Trying something"


class Nothing(ValueError):
    """there is nothing in a box that could be meant"""


@dataclass
class Found:
    """the exact pixels of an object, as masks of the smaller version of the drawing"""

    outline: np.ndarray
    masks: dict[Layer, np.ndarray]
    painted: set[Layer]  # here the object is a part of a painted surface
    edges: dict[Layer, Edge] = field(default_factory=dict)  # and where exactly it ends there
    # {layer: (place, mask)} if more of the object is drawn beyond the edge of the picture. The mask holds all
    # of it, and the place may be negative
    beyond: dict[Layer, tuple[Rect, np.ndarray]] = field(default_factory=dict)
    stays: dict[Layer, np.ndarray] = field(default_factory=dict)  # where it has other things inside of it
    lines: bool = False  # you see through it, and the outline is exactly its lines

    def rect(self, layer):
        r = Rect.of(self.masks[layer])
        return r.grown(1 if layer in self.edges else 3) if layer in self.painted else r

    def spare(self, layer, mask):
        """without what isn't touched"""
        return mask & ~self.stays[layer] if layer in self.stays else mask


class Tools:
    spec = SPEC  # those that the model may use

    def __init__(self, drawing: Drawing, eye, pictures=None, steps=None, film=None, asking=None):
        """pictures, steps, film, asking: only paintings need them. Without asking they are painted quickly"""
        self.d, self.eye, self.pictures = drawing, eye, pictures
        self.steps, self.film = steps or Steps(drawing.krita), film or Film()
        self.asking = asking
        self.area = np.zeros(drawing.shape, bool)  # where the objects that the steps name are, or were
        self.holes = {}  # {layer: where something was taken away}, for repairs
        self.taken = []  # what was removed: (its name, the picture before, where it was)
        self.left = []  # the names of those that can still be seen
        self.apart = {}  # {name of an object: the names of layers that may hold a part and can't be changed}
        self.hid = []  # the ids of their layers that a painting has replaced
        self.unlocked = []  # and of those that were locked
        side = max(drawing.w, drawing.h) // 2
        self.room = drawing.all.grown(side)  # what lands beside the picture isn't lost, up to this distance
        self.seen = None, None

    def run(self, name, args):
        """one step; returns what it did, in a sentence for the model. A step that fails changes nothing"""
        if name not in self.spec:
            raise ValueError(f"there is no tool {name!r}, only {list(self.spec)}")
        check(args, self.spec[name][1])
        area, *before = self.area.copy(), dict(self.holes), list(self.taken), self.left, dict(self.apart)
        hid = list(self.hid)
        self.d.mark()
        try:
            said = getattr(self, name)(**args)
        except Exception:
            self.d.back()
            self.area, (self.holes, self.taken, self.left, self.apart), self.hid = area, before, hid
            raise
        if name not in NAMING and "only_on" not in args:
            self.area = area  # drawing somewhere doesn't make it a part of the object
        return said

    # ---- finding
    @property
    def rgb(self):
        """the finished picture on white, at the smaller size"""
        now = self.d.small()
        if self.seen[0] is not now:
            self.seen = now, on_white(now)
        return self.seen[1]

    def box(self, box):
        """from fractions to pixels of the smaller version"""
        fractions(box, "box")
        h, w = self.d.shape
        corners = np.clip(np.reshape(box, (2, 2)).astype(float), -0.5, 1.5) * [w, h]
        return np.sort(corners, 0).reshape(4)

    def outline(self, box, layer=None, others=None):
        """The shape of the thing in the box, in the finished picture or on a layer alone. If it isn't
        coloured, the model often outlines nothing but its lines, or leaves out those inside of it. others:
        where other things lie in front of it"""
        rgb, shape, outlines = self.shape(box, layer)
        if find.uncoloured(rgb, shape):
            return shape
        return find.reaching(rgb, outlines, self.within(box), others)

    def shape(self, box, layer=None):
        """what the model looks at, the shape with everything inside, and all that the model suggests"""
        rgb = on_white(self.d.shown(layer)) if layer else self.rgb
        outlines = self.eye.outlines(rgb, self.within(box))
        return rgb, find.whole(outlines, self.within(box)), outlines

    def within(self, box):
        h, w = self.d.shape
        return np.clip(self.box(box), 0, [w - 1, h - 1] * 2)

    def near(self, box):
        """the pixels in and right around a box"""
        return find.near(self.box(box), self.d.shape)

    def whole(self, box):
        """a thing with all that is inside of it, as far as its box reaches"""
        return self.near(box) & find.filled_in(self.outline(box))

    def behind(self, lines, others):
        """Things that you see through an object, as pairs of box and shape, without its lines, which lie on
        top of them. Lines along the whole edge of one are its own, and it stays whole"""
        number, count = ndi.label(lines, find.EIGHT)
        all = np.bincount(number.ravel(), minlength=count + 1)
        inside = np.bincount(number[np.any([it for _, it in others], 0)], minlength=count + 1)
        its = inside < all / 2  # it may have outlined specks of the other things as well
        its[0] = False
        return [(b, it if find.along(it, its[number]) > 0.5 else it & ~its[number]) for b, it in others]

    def find(self, box, layer=None, what="", without=None, see_through=False) -> Found:
        """what belongs to the object in the box, on every visible layer or on one. what: its name, if the
        person has to know about parts that can't be changed. without: boxes of other things inside of it.
        see_through: only its own lines belong to it"""
        guides = "guide" in what.lower()  # else they are in front of everything, but belong to nothing
        plain = [x for x in self.d.layers if x.plain and (guides or x.name != GUIDE)]
        layers = self.d.within(self.d.named(layer)) if layer else plain
        visible = [x for x in layers if x.visible]
        if layer and not visible:
            raise ValueError(f"{layer!r} is hidden; show it first")
        others = [(b, self.whole(b)) for b in without or ()]
        others = [(b, it) for b, it in others if it.any() and not find.beside(it, self.within(b))]
        anywhere = np.any([it for _, it in others], 0) if others else None
        outline = self.outline(box, others=anywhere)
        if not outline.any():
            raise Nothing("nothing was found in that box")
        found, entire = Found(outline, {}, set()), {}
        if see_through:
            rgb, shape, outlines = self.shape(box)
            own = rims.own_lines(rgb, shape)
            if own is not None:
                outline, found.outline, found.lines = shape, own, True
            if others and (own is not None or outlines[0].sum() < 0.6 * shape.sum()):
                others = self.behind(outlines[0] if own is None else own, others)
                anywhere = np.any([it for _, it in others], 0)
        if others:
            found.outline = found.outline & ~anywhere
        if not found.outline.any():
            raise Nothing("without names all of it")
        for x in visible:
            pixels = self.d.shown(x)
            if there := [self.with_strokes(pixels, b, it) for b, it in others if self.shows(x, b, it)]:
                found.stays[x] = np.any(there, 0)
            shape = found.spare(x, outline)
            painted = find.painted_into(pixels, shape)
            if painted:
                found.masks[x] = found.spare(x, own if found.lines else find.wider(shape, 1))
                found.painted.add(x)
            elif painted is False:
                here = anywhere, found.stays.get(x)
                mask, whole = find.strokes_of(pixels[..., 3], shape, self.box(box), *here)
                if mask.any():
                    found.masks[x], entire[x] = mask, whole
        self.leave_the_light(found, entire)
        if len(found.masks) > 1:
            self.leave_the_rest(found, entire, box)
        if not found.masks:
            if others := self.others(found):
                be = "is not a paint layer" if len(others) == 1 else "are not paint layers"
                names = " and ".join(map(repr, others))
                raise ValueError(f"{names} {be} with 8-bit colours and can't be changed")
            raise Nothing("nothing drawn was found in that box")
        for x in found.masks:
            if x not in found.painted and self.d.clip(x) is not None:
                alphas = self.d.small(x)[..., 3], self.d.shown(x)[..., 3]
                found.masks[x] = find.with_hidden(found.masks[x], *alphas)
        self.go_beyond(found)
        for x in () if found.lines else found.painted:
            found.masks[x] = its = self.with_covered(found, x, box)
            found.masks[x] |= found.spare(x, find.feelers(on_white(self.d.small(x)), its, self.box(box)))
            found.edges[x] = edge = exact(self.d.small(x), found.masks[x])
            found.masks[x] = np.zeros_like(found.masks[x])
            found.masks[x][edge.at] = edge.share > 0
        if what and not layer and (others := self.others(found)):
            self.apart[short(what)] = others
        self.area |= functools.reduce(np.logical_or, found.masks.values(), found.outline)
        return found

    def with_strokes(self, pixels, box, shape):
        """Something see-through is often outlined only where nothing else is behind it. Its strokes on the
        layer tell where all of it is"""
        if find.painted_into(pixels, shape) is not False:  # it takes long to look for strokes in full paint
            return shape
        return shape | find.strokes_of(pixels[..., 3], shape, self.box(box))[1]

    def with_covered(self, found, layer, box):
        """What is painted goes on under what other layers put in front of it, like a house behind a tree. The
        layer alone shows how, if it shows the same thing where nothing is in front"""
        its = found.masks[layer]
        covered = checks.apart(self.rgb, on_white(self.d.shown(layer))) > checks.ALIKE
        if not (covered & ~its & self.near(box)).any():
            return its
        whole = found.spare(layer, self.outline(box, layer))
        both, either = (x[~covered].sum() for x in (its & whole, its | whole))
        return its | whole if both > 0.7 * either else its

    def others(self, found):
        """the names of layers that lie where the object is, and can't be changed: vectors, for example"""
        there, kinds = self.d.full(Rect.of(found.outline)), ("KisShapeLayer", "KisFileLayer", "KisPaintLayer")
        fixed = [x for x in self.d.layers if x.visible and not x.plain and x.type in kinds]
        return [x.name for x in fixed if x.bounds.both(there).area > min(x.bounds.area, there.area) / 2]

    def leave_the_light(self, found, entire):
        """Leaves out layers of light or mist above the object. They lie on it, but on everything else too.
        entire: the strokes that are inside as a whole, and light has none"""
        outline = find.filled_in(found.outline)
        light = [x for x in found.masks if x not in found.painted and self.see_through(x, outline)]
        light = [x for x in light if entire[x].sum() < 0.1 * found.masks[x].sum()]
        light = [x for x in light if find.lies_over(self.d.shown(x), outline)]
        lowest = min((self.d.layers.index(x) for x in found.masks if x not in light), default=math.inf)
        for x in light:
            if self.d.layers.index(x) > lowest:
                del found.masks[x]

    def leave_the_rest(self, found, entire, box):
        """Leaves out what belongs to other things, behind the object or in front of it. Paint without holes,
        and strokes that go on beyond the outline, are the object's only where you see it on that layer alone.
        A shadow that lies on it is cut at the outline. entire: the strokes that are inside as a whole"""
        outline = find.filled_in(found.outline)
        sure, shadows = set(), set()
        for x in found.masks:
            painted = x in found.painted
            goes_on = painted or find.goes_on(self.d.shown(x)[..., 3], outline, entire[x])
            joined = painted or (found.masks[x] & ~entire[x]).any()
            if not goes_on and not joined and find.along(outline, found.masks[x]) > 0.5:
                sure.add(x)
            elif x not in found.painted and self.see_through(x, outline):
                shadows.add(x)
            elif self.shows(x, box, outline):
                sure.add(x)
            elif goes_on:
                entire[x] = np.zeros_like(outline)
        if not sure:
            return
        lowest = min(map(self.d.layers.index, sure))
        for x in found.masks.keys() - sure:
            if x in shadows and (self.d.layers.index(x) > lowest or self.shows(x, box, outline)):
                continue
            found.masks[x] = entire[x]
            if not entire[x].any():
                del found.masks[x]
                found.painted.discard(x)

    def go_beyond(self, found):
        """layers don't end at the edge of the picture, and an object that is cut off there may go on"""
        drawn = {x: x.bounds.both(self.room) for x in found.masks if x not in found.painted}
        drawn = {x: rect for x, rect in drawn.items() if rect != rect.both(self.d.all)}
        if not any(m[[0, -1]].any() or m[:, [0, -1]].any() for m in (found.masks[x] for x in drawn)):
            return
        k, picture = self.d.k, Rect(0, 0, *self.d.shape[::-1])
        around = functools.reduce(Rect.around, drawn.values())
        around = Rect(*(v // k for v in around[:2]), *(-(-v // k) for v in around[2:])).around(picture)
        inside = picture.moved(-around.x0, -around.y0).cut
        body, more = np.zeros((around.h, around.w), bool), {}
        body[inside] = found.outline
        for x in drawn:
            ink = self.d.read(x, Rect(*(v * k for v in around)), k)[..., 3] > 0
            more[x] = find.goes_beyond(ink, found.masks[x], inside)
            body |= more[x][0]
        body = ndi.binary_fill_holes(body)
        for x, (mask, pieces) in more.items():
            all = np.bincount(pieces.ravel())
            all[0] = 2 * pieces.size  # that is no piece
            mask |= (np.bincount(pieces[body], minlength=len(all)) > all / 2)[pieces]  # an eye, for example
            if mask.any():
                mask[inside] = found.masks[x]
                rect = Rect.of(mask)
                found.beyond[x] = rect.moved(around.x0, around.y0), mask[rect.cut]

    def see_through(self, layer, outline):
        """does what is drawn there only shade or tint what is below?"""
        opacity, blend = self.d.look(layer)
        alpha = self.d.shown(layer)[..., 3][outline]
        return blend != "normal" or opacity * alpha.sum() < 128 * (alpha > 0).sum()

    def shows(self, layer, box, outline):
        """can you see the object on this layer alone?"""
        edge = find.has_edge(self.d.shown(layer), outline)
        return find.alike(outline, self.outline(box, layer)) > 0.7 if edge is None else edge

    def body(self, box):
        """everything inside the outer edge of an object. That is known exactly if its lines are closed, be it
        by the edge of the picture"""
        found = self.find(box)
        outline = find.filled_in(found.outline)
        drawn = [mask for x, mask in found.masks.items() if x not in found.painted]
        if drawn:
            edge = outline.copy()
            edge[1:-1, 1:-1] = False
            exactly = ndi.binary_fill_holes(np.any([edge, *drawn], 0))
            if (exactly & outline).sum() > 0.9 * outline.sum():
                return exactly
        return outline

    # ---- taking and putting
    def where(self, found, layer):
        """where the object is on a layer, in full size"""
        if layer in found.beyond:
            return Rect(*(v * self.d.k for v in found.beyond[layer][0]))
        return self.d.full(found.rect(layer))

    def middle(self, found):
        """of what can be seen of the object"""
        return functools.reduce(Rect.around, (self.d.full(found.rect(x)) for x in found.masks)).middle

    def weight(self, found, layer, rect):
        """how much of each pixel belongs to the object, 0 to 1. rect: a part of its place"""
        if layer in found.painted:
            return self.smooth(found.masks[layer], rect)
        if layer in found.beyond:
            place, mask = found.beyond[layer]
            ys, xs = np.arange(rect.y0, rect.y1) // self.d.k, np.arange(rect.x0, rect.x1) // self.d.k
            return mask[(ys - place.y0)[:, None], (xs - place.x0)[None, :]].astype(np.float32)
        return self.d.enlarge(found.masks[layer], rect).astype(np.float32)

    def its(self, found, layer, rgba, rect):
        """rgba: the pixels of a part of its place. Returns how they look without what is behind the object,
        and how much of each belongs to it, 0 to 1"""
        if layer in found.edges:
            return found.edges[layer].look(rgba, rect, self.d.k)
        return rgba, self.weight(found, layer, rect)

    def smooth(self, mask, rect):
        """a mask of the smaller version for a part of the full size, with a soft edge"""
        k = self.d.k
        wide = rect.grown(3 * k).both(self.d.all)
        soft = ndi.gaussian_filter(self.d.enlarge(mask, wide).astype(np.float32), 0.7 * k)
        return soft[rect.moved(-wide.x0, -wide.y0).cut]

    def cut_loose(self, found):
        """takes a thing away from where it lies by itself, but not out of a painting yet"""
        for x in found.masks:
            if x not in found.painted:
                self.cut_from(x, found, gone=True)

    def cut_from(self, layer, *things, gone=False):
        """Takes things away from a layer. Out of a painting they can't just disappear: something is painted
        there, and for that a thing and its shadow are one hole, so that neither of them is gone on with"""
        if layer in things[0].painted:
            hole = np.any([self.hole(layer, x) for x in things], 0)
            for x in things:
                hole = x.spare(layer, hole)
            self.holes[layer] = self.holes.get(layer, False) | hole
            # what you see through is behind it, so that may be gone on with
            front = [find.wider(x.stays[layer], self.dot) for x in things if layer in x.stays and not x.lines]
            self.paint_over(layer, hole, np.any(front, 0) if front else None)
            return
        for x in things:
            its = x.masks[layer] | x.outline if gone else x.masks[layer]
            self.holes[layer] = self.holes.get(layer, False) | its
            for part in self.where(x, layer).parts():
                rgba = self.d.crop(layer, part)
                rgba[self.weight(x, layer, part) > 0] = 0
                self.d.put(layer, part, rgba)

    @property
    def dot(self):
        """an outline isn't more exact than so many pixels"""
        return round(max(self.d.shape) / find.DOTS)

    def hole(self, layer, found):
        """what has to be painted anew where a thing was a part of a painting"""
        its = found.masks[layer]
        if found.lines:
            return find.wider(its, max(2, round(self.dot / 2)))
        its = find.wider(its, find.fades(on_white(self.d.small(layer)), its, self.dot))
        return find.closed(its, 4 * self.dot)  # a narrow strip that is left would be gone on with, too

    def paint_over(self, layer, hole, front=None):
        new = fill(on_white(self.d.small(layer)), hole, front)
        for part in self.d.full(Rect.of(hole).grown(3)).parts():
            there = self.smooth(hole, part)[..., None]
            self.lay(layer, part, np.dstack([stretch(new, self.d.k, part) * there, there]))

    def lay_down(self, layer, placing, piece, blend="normal", hides=None):
        """puts a piece where it goes, part by part. piece: a function that gives the light of a part of it.
        hides: gets to know how much of each pixel of the picture it hides"""
        for part in placing.parts():
            its, seen = placing.light(part, piece), part.both(self.d.all)
            self.lay(layer, part, its, blend)
            if hides is not None and not seen.empty:
                more = its[seen.moved(-part.x0, -part.y0).cut][..., 3] * 255
                hides[seen.cut] = np.maximum(hides[seen.cut], more.round().astype(np.uint8))
        return placing.rect

    def lay(self, layer, rect, piece, blend="normal"):
        """puts a piece over what is on a layer"""
        there = piece[..., 3] > LEAST
        if there.any():
            self.d.put(layer, rect, lay(piece, self.d.crop(layer, rect), blend))
            self.touch(rect, there)

    def touch(self, rect, mask):
        """remembers where the object is now"""
        inside, k = rect.both(self.d.all), self.d.k
        if inside.empty:
            return
        mask = mask[inside.moved(-rect.x0, -rect.y0).cut]
        for axis, start in ((0, inside.y0), (1, inside.x0)):  # every k x k pixels become one
            first = np.r_[0, np.arange(k - start % k, mask.shape[axis], k)]
            mask = np.logical_or.reduceat(mask, first, axis)
        there = self.area[inside.y0 // k :, inside.x0 // k :]
        there[: mask.shape[0], : mask.shape[1]] |= mask

    def free(self, layers):
        """a layer that you have locked stays as it is"""
        if locked := dict.fromkeys(repr(self.d.lock(x).label) for x in layers if self.d.lock(x)):
            be = "is" if len(locked) == 1 else "are"
            raise ValueError(f"{' and '.join(locked)} {be} locked and can't be changed")

    def layer_for(self, name, under=None):
        """a layer to paint on: one that is there, or a new one on top or below another"""
        layer = self.d.known(name)
        if not layer:
            return self.d.add(name, *(("below", self.d.named(under)) if under else ()))
        if layer.type == "KisGroupLayer":
            raise ValueError(f"{layer.label!r} is a group; name a layer in it or a new one")
        self.d.within(layer)
        self.free([layer])
        if not layer.visible:
            raise ValueError(f"{layer.label!r} is hidden; show it first or name another layer")
        return layer

    def far(self, by):
        """from fractions to pixels"""
        fractions(by, "by")
        return np.array(by) * [self.d.w, self.d.h]

    def still_seen(self, places):
        if all(rect.both(self.d.all).empty for rect in places):
            raise ValueError("nothing of it would be left in the picture")

    # ---- the tools
    def remove(self, what, box, layer=None, mend=None, without=None, see_through=False, shadow=None):
        before, found = self.rgb, self.find(box, layer, what, without, see_through)
        self.free(found.masks)
        cut = {x: self.cut_lines(found, x) for x in reversed(found.masks)}
        mended = max(cut, key=cut.get) if mend and any(cut.values()) else None  # or it is on another layer
        old = self.whole_lines(found, mended, shadow, **mend) if mended else None
        self.leave_lines(found, mended, old)
        self.cut_loose(found)  # that first, so that all of its shadow can be seen
        gone = [(short(what), before, found)]
        for place in shadow or ():
            if self.went_along(place, before, found):
                continue
            its = self.shade(place, layer, without)
            gone.append((f"shadow or reflection of the {short(what)}", self.rgb, its))
            self.leave_lines(its, mended, old)
            self.cut_loose(its)
        for x in self.d.layers:
            if all := [its for _, _, its in gone if x in its.masks and x in its.painted]:
                self.cut_from(x, *all, gone=True)
        # another step may take the rest of it
        self.taken += [(name, was, x.outline) for name, was, x in gone]
        self.left = [name for name, was, there in self.taken if checks.still_there(was, self.rgb, there)]
        said = f"removed {what} from {', '.join(x.label for x in found.masks)}"
        if mended and (n := self.draw_on(mended, mending=old, **mend)):
            said += f"; drew {n} strokes on {mended.label!r}"
        return said

    def shade(self, box, layer, without):
        """The shadow or the reflection of a thing. What lies in it isn't a part of it, unlike the eyes in a
        face, so it is taken only from where you see it"""
        try:
            found = self.find(box, layer, without=without)
            if own := [x for x in found.masks if self.shows(x, box, found.outline)]:
                found.masks = {x: found.masks[x] for x in own}
            self.free(found.masks)
        except Nothing:  # the thing goes without it, and if something can be seen there, the person is told
            return Found(self.near(box), {}, set())
        except ValueError as e:
            raise ValueError(f"shadow: {e}") from None
        return found

    def went_along(self, box, before, found):
        """is a shadow gone already, because it was one stroke with the thing?"""
        beside = self.near(box) & ~find.wider(found.outline, 3)
        return not beside.any() or (checks.apart(before, self.rgb) > checks.ALIKE)[beside].mean() > 0.1

    def whole_lines(self, found, layer, shadow, strokes, size, colour, follow=False, **_):
        """where each of the lines goes on that are to be mended, once the object and its shadow are gone"""
        hole = np.any([found.masks[layer], found.outline, *map(self.near, shadow or ())], 0)
        rgb, lines = colour_of(colour), self.lines(strokes, follow)
        return [self.go_on(layer, x, rgb, size * self.d.w, hole) for x in lines]

    def leave_lines(self, found, layer, lines):
        """What is still whole of lines that are to be mended isn't taken away with an object. In a painting
        everything in the hole is painted anew, and then the lines"""
        if layer not in found.masks or layer in found.painted:
            return
        mask, now = found.masks[layer].copy(), self.d.small(layer)
        faint = now[..., 3] < 200
        for old in filter(None, lines):
            for part in pen.stretches(old.there):
                # its soft edge stays as well, but not that of what touches it there
                near = self.along(old, part, 2) > 0.5
                edge = near & faint & ~find.wider(mask & ~near, 1)
                own = self.along(old, part) > 0.5
                rim = (self.along(old, part, old.alone[part]) > 0.5) & ~own
                if own.any():  # and nothing of another colour that lies beside it
                    its = np.median(now[own][:, :3], 0)
                    rim[rim] = (np.abs(now[rim][:, :3] - its).max(-1) < 60) | faint[rim]
                mask &= ~(own | rim | edge)
        found.masks[layer] = mask

    def along(self, old, part, more=0):
        """how much of every pixel of the smaller version a part of a line covers if it is so much wider"""
        band = pen.band(old.line[part] + [0.5, 0.5, 0], old.wide[part] + more)
        covered, (h, w) = np.zeros(self.d.shape, np.float32), self.d.shape
        place = Rect.around_points(band).both(Rect(0, 0, w, h))
        covered[place.cut] = filled(band - [place.x0, place.y0], place.w, place.h)
        return covered

    def go_on(self, layer, line, rgb, size, hole):
        """a line that mends another one on a layer, moved onto it, in pixels of the smaller version"""
        now, k = self.d.small(layer), self.d.k

        def ink(places):
            at = [places[..., 1], places[..., 0]]
            like = [np.abs(ndi.map_coordinates(now[..., i], at, order=0) - rgb[i]) < 60 for i in range(3)]
            return ndi.map_coordinates(now[..., 3], at, np.float32, order=1) / 255 * np.all(like, 0)

        reach = max(4, size / k, 0.005 * self.d.shape[1])
        return pen.go_on(np.column_stack([line[:, :2] / k - 0.5, line[:, 2]]), ink, hole, reach)

    def mends(self, layer, where, rgb, reach):
        """Is a mark meant to mend what a removal has left on this layer? Then it goes on with something that
        ends at the hole, so that beyond the hole it lies on the same colour. where: the mark, as a mask of
        the smaller version. rgb: its colour. reach: how far beside the old line it may run"""
        beyond = where & ~self.holes[layer]
        if beyond.sum() <= 0.1 * where.sum():
            return True
        now = self.d.small(layer)
        same = (now[..., 3] > 60) & (np.abs(now[..., :3] - rgb).max(-1) < 60)
        return bool(find.wider(same, reach)[beyond].mean() > 0.5)

    def cut_lines(self, found, layer):
        """how many pixels of other lines end at what was taken away from this layer"""
        if layer in found.painted:
            return -1  # there it is all paint
        hole = found.masks[layer]
        return (find.wider(hole, 1) & ~hole & (self.d.small(layer)[..., 3] > 0)).sum()

    def copy(self, what, box, places, without=None, see_through=False):
        found = self.find(box, what=what, without=without, see_through=see_through)
        middle, there = self.middle(found), []
        for p in places:
            to, how = middle + self.far(p["by"]), {k: v for k, v in p.items() if k != "by"}
            one = [(x, Placing(self.where(found, x), middle, to, self.room, **how)) for x in found.masks]
            self.still_seen([placing.rect for _, placing in one])
            there += one
        seen = [placing.rect.both(self.d.all) for _, placing in there]
        light = self.light(found, [rect for rect in seen if not rect.empty])
        new = self.d.add(f"Copy of {short(what)}", *(("below", light) if light else ()))
        for x, placing in there:
            self.lay_down(new, placing, self.seen_piece(found, x), self.d.look(x)[1])
        return f"{len(places)} copies of {what} on layer {new.label!r}"

    def light(self, found, places):
        """The lowest of the topmost layers that lie over the whole picture, like mist, or None. The object is
        seen through them, and so should its copies be. places: where those go"""
        outline, lowest = find.filled_in(found.outline), None

        def through(x, rect):
            (opacity, blend), k = self.d.look(x), self.d.k
            there = self.d.shown(x)[rect.y0 // k : rect.y1 // k + 1, rect.x0 // k : rect.x1 // k + 1, 3]
            return blend != "normal" or opacity * there.mean() < 200

        def over(x):
            if x.type == "KisGroupLayer":
                parts = [y for y in self.d.with_all(x) if y.depth == x.depth + 1 and y.visible]
                parts = [y for y in parts if not y.type.endswith("Mask")]
                return bool(parts) and all(map(over, parts))
            if x.name == GUIDE or not x.plain:
                return x.name == GUIDE or x.type == "KisAdjustmentLayer"
            if x in found.masks or not find.lies_over(self.d.shown(x), outline):
                return False
            return all(through(x, rect) for rect in places)

        for x in reversed([x for x in self.d.layers if x.depth == 1 and x.visible]):
            if not over(x):
                break
            lowest = x
        return lowest

    def seen_piece(self, found, layer):
        """what can be seen of the object on a layer: a function that gives the light of a part of it"""
        opacity, clip = self.d.look(layer)[0], self.d.clip(layer)

        def piece(rect):
            its, weight = self.its(found, layer, self.d.crop(layer, rect), rect)
            weight = weight * np.float32(opacity)
            return light(its, weight if clip is None else weight * self.d.enlarge(clip, rect))

        return piece

    def move(self, what, box=None, layer=None, by=None, without=None, see_through=False, **how):
        if by is None and not how:
            raise ValueError("say how it should change: by, scale, rotate or mirror")
        by, there = self.far(by or [0, 0]), []
        if box:
            found = self.find(box, layer, what, without, see_through)
            self.free(found.masks)
            middle, clips = self.middle(found), {x: self.d.clip(x) for x in self.d.layers if x.plain}
            hides = np.zeros((self.d.h, self.d.w), np.uint8)  # how much of what lies below it
            for x, clip in clips.items():  # from the bottom to the top
                rect = self.where(found, x) if x in found.masks else None
                if rect:
                    rgba = self.d.crop(x, rect)
                    self.cut_from(x, found)
                if clip is not None and x.visible:
                    self.stay_hidden(x, clip)
                if there and (rect or self.of_its_painting(x, found)):
                    self.clear_for(x, found, hides, functools.reduce(Rect.around, there))
                if rect:
                    placing = Placing(rect, middle, middle + by, self.room, **how)
                    solid = clip is None and self.d.look(x) == (1, "normal")
                    piece = self.held_piece(rgba, rect, found, x)
                    there.append(self.lay_down(x, placing, piece, hides=hides if solid else None))
        elif layer:
            there = self.move_all(layer, by, how)
        else:
            raise ValueError("give a box or a layer")
        self.still_seen(there)
        return f"moved {what}"

    def of_its_painting(self, layer, found):
        """are the lines or the lights of a painting on this layer, and is the thing on the one below them?"""
        name, _, more = layer.name.rpartition(", ")
        its = more in PARTS[:-1] and any(x.name == name for x in found.masks)
        return its and layer.visible and not self.d.lock(layer)

    def clear_for(self, layer, found, hides, where):
        """A thing with its colours on one layer and its lines on the next would lie between the colours and
        the lines of what is there already. It lies in front of both. But a stroke that has crossed it where
        it was is in front of it. hides: how much of each pixel its layers below this one hide"""
        strokes, _ = ndi.label(self.d.small(layer)[..., 3] > 0, np.ones((3, 3)))
        middle = ndi.binary_erosion(found.outline, iterations=max(2, round(max(found.outline.shape) / 250)))
        front = np.isin(strokes, np.unique(strokes[middle & (strokes > 0)]))
        for part in where.both(self.d.all).parts():
            rgba, hidden = self.d.crop(layer, part), hides[part.cut] * ~self.d.enlarge(front, part)
            if (hidden[rgba[..., 3] > 0] > 0).any():
                rgba[..., 3] = (rgba[..., 3] * (1 - hidden / np.float32(255))).round()
                rgba[rgba[..., 3] == 0] = 0
                self.d.put(layer, part, rgba)

    def stay_hidden(self, layer, clip):
        """Strokes on a clipped layer that nobody could see would come into sight on what was moved below it.
        clip: how much of the layer could be seen before"""
        now = self.d.clip(layer)
        more = (now > clip) & (self.d.small(layer)[..., 3] > 0)
        if more.any() and not self.d.lock(layer):
            rect = self.d.full(Rect.of(more))
            rgba = self.d.crop(layer, rect)
            share = np.where(more, clip / np.maximum(now, 1e-6), 1)
            rgba[..., 3] = (rgba[..., 3] * self.d.enlarge(share, rect)).round()
            self.d.put(layer, rect, rgba)

    def move_all(self, name, by, how):
        """everything on a layer or in a group, also what lies outside the picture. Returns the new places"""
        layers, there = {}, []
        for x in self.d.within(self.d.named(name)):
            drawn = Rect.of(self.d.crop(x, x.bounds)[..., 3]) if not x.bounds.empty else x.bounds
            if not drawn.empty:
                layers[x] = drawn.moved(x.bounds.x0, x.bounds.y0)
        if not layers:
            raise ValueError(f"there is nothing on {name!r}")
        self.free(layers)
        around = functools.reduce(Rect.around, layers.values())
        for x, rect in layers.items():  # one after the other, they can be large
            rgba = self.d.crop(x, rect)
            self.touch(rect, rgba[..., 3] > 0)
            self.d.put(x, rect, np.zeros_like(rgba))
            placing = Placing(rect, around.middle, around.middle + by, self.room.around(around), **how)
            if placing.exact:  # not even what lies far outside gets lost
                placing = Placing(rect, around.middle, around.middle + by, **how)
                rgba = rgba[:, ::-1] if placing.mirror else rgba
                self.d.put(x, placing.rect, rgba)
                self.touch(placing.rect, rgba[..., 3] > 0)
            else:
                self.lay_down(x, placing, self.held_piece(rgba, rect))
            there.append(placing.rect)
        return there

    def held_piece(self, rgba, rect, found=None, layer=None):
        """pixels that have left their layer, as a function that gives the light of a part of them. rect:
        where they were. found: only what belongs to it"""

        def piece(part):
            its, weight = rgba[part.moved(-rect.x0, -rect.y0).cut], 1
            if found:
                its, weight = self.its(found, layer, its, part)
            return light(its, weight)

        return piece

    def recolour(self, what, box, colour, layer=None, without=None, see_through=False):
        rgb = colour_of(colour)
        found = self.find(box, layer, what, without, see_through)
        places = {x: self.where(found, x) for x in found.masks if not self.only_shades(found, x)}
        # of something large not every pixel is measured
        step = max(1, math.ceil(math.sqrt(sum(rect.area for rect in places.values()) / ENOUGH)))
        parts, some = {}, np.s_[::step, ::step]
        for x, place in places.items():
            looks = [self.its(found, x, self.d.crop(x, r), r) for r in place.parts()]
            parts[x] = [np.vstack([v[some] for v in both]) for both in zip(*looks, strict=True)]
        new = NewColour(parts.values(), rgb)
        changed = [x for x, (rgba, weight) in parts.items() if (new.on(rgba, weight) != rgba).any()]
        self.free(changed)
        for x in changed:
            others = self.other_parts(new, found, x)
            for part in places[x].parts():
                old = self.d.crop(x, part)
                own, weight = self.its(found, x, old, part)
                pixels = new.on(old, weight, own, self.d.enlarge(others, part))
                where = (pixels != old).any(-1)
                if where.any():
                    self.d.put(x, part, pixels)
                    self.touch(part, where)
        return f"recoloured {what}"

    def other_parts(self, new, found, layer):
        """where parts of it keep their colour, for each kind of colour a map of the smaller version"""
        out = np.zeros((*self.d.shape, 3), bool)
        rect = found.rect(layer).both(Rect(0, 0, *self.d.shape[::-1]))
        rgba, weight = self.d.small(layer)[rect.cut], found.masks[layer][rect.cut]
        if layer in found.edges:
            rgba, weight = found.edges[layer].look(rgba, rect)
        out[rect.cut] = new.other_parts(rgba, weight)
        return out

    def only_shades(self, found, layer):
        """does this layer just darken or light up what the object has on others? Then the others get the new
        colour, and their light and shadow follow by themselves"""
        blend = {x: self.d.look(x)[1] for x in found.masks}
        if blend[layer] == "normal" or blend[layer].startswith(("color", "hue")):
            return False
        below = [self.d.small(x)[..., 3] > 127 for x in found.masks if blend[x] == "normal"]
        mask = found.masks[layer]
        return bool(below) and (np.any(below, 0) & mask).sum() > mask.sum() / 2

    def paint(self, layer, points, colour, opacity, softness=0, only_on=None, under=None):
        between(opacity, 0.004, 1, "opacity")
        between(softness, 0, 1, "softness")
        rgb = colour_of(colour)
        if len(points) < 3:
            raise ValueError("an area needs at least 3 points")
        points = np.array(points, float) * [self.d.w, self.d.h]
        if np.linalg.matrix_rank(points - points[0], tol=1) < 2:
            raise ValueError("the points of this area all lie on one line")
        points = rounded(points)
        blur = softness * self.d.w
        rect = Rect.around_points(points, 3 * blur).both(self.d.all)
        if rect.empty:
            raise ValueError("this area is outside the picture")
        inside = None
        if only_on:
            inside = ndi.binary_erosion(self.body(only_on), find.EIGHT, iterations=2, border_value=1)
        step = max(1, int(blur / 4))  # what is soft needs no more than this
        area = filled(points - [rect.x0, rect.y0], -(-rect.w // step), -(-rect.h // step), step)
        area = ndi.gaussian_filter(area, blur / step) if blur else area
        target = self.layer_for(layer, under)
        mends = target in self.holes and self.mends(
            target, filled(points / self.d.k, *self.d.shape[::-1]) > 0.5, rgb, 3
        )
        done = False
        for part in rect.parts():
            here = stretch(area, step, part.moved(-rect.x0, -rect.y0)) * opacity
            if inside is not None:
                here *= self.smooth(inside, part)
            if mends:
                here *= self.d.enlarge(self.holes[target], part)
            here[here < 0.004] = 0
            if here.any():
                self.lay(target, part, np.dstack([rgb * here[..., None], here]))
                done = True
        if not done:
            raise ValueError("this area does not reach what it should stay inside of")
        return f"painted on {target.label!r}"

    def draw(self, layer, **how):
        return f"drew {self.draw_on(self.layer_for(layer), **how)} strokes on {layer!r}"

    def draw_on(
        self, layer, brush, size, colour, strokes, opacity=1, follow=False, inside=False, mending=False
    ):
        """Returns how many strokes it were. Those that mend what a removal has left reach only the hole.
        mending: True, or where each of them goes on. inside: only what is painted already"""
        between(size, 0, 0.2, "size")
        between(opacity, 0.004, 1, "opacity")
        rgb = colour_of(colour)
        lines, size, before = self.lines(strokes, follow), max(1, size * self.d.w), []
        if layer in self.holes and not mending:
            along, (h, w) = np.zeros(self.d.shape, bool), self.d.shape
            x, y = np.floor(np.vstack(lines)[:, :2] / self.d.k).astype(int).T
            seen = (x >= 0) & (x < w) & (y >= 0) & (y < h)
            along[y[seen], x[seen]] = True
            mending = self.mends(layer, along, rgb, max(3, round(size / self.d.k)))
        paint, hole = number(rgb), None
        if mending:
            if mending is True:
                mending = [self.go_on(layer, x, rgb, size, self.holes[layer]) for x in lines]
            lines, size, colours, hole = self.gaps(layer, lines, mending, brush, size, rgb)
            if not lines:
                return 0
            paint = [number(x) for x in colours]
        if inside or mending:
            place = Rect.around_points(np.vstack(lines), np.max(size))
            before = [(p, self.d.crop(layer, p)) for p in place.parts()]
        if inside and not any(old[..., 3].any() for _, old in before):
            raise ValueError(f"there is nothing on {layer.label!r} to stay inside of; paint that first")
        self.d.draw(layer, brush, size, opacity, paint, lines)
        for part, old in before:
            new = self.d.crop(layer, part)
            if inside:
                new = kept_inside(new, old)
            if hole is not None:
                here, seen = np.zeros((part.h, part.w, 1), bool), part.both(self.d.all)
                if not seen.empty:
                    here[seen.moved(-part.x0, -part.y0).cut] = self.d.enlarge(hole, seen)[..., None]
                new = np.where(here, new, old)
            self.d.put(layer, part, new)
        return len(lines)

    def gaps(self, layer, lines, mended, brush, size, rgb):
        """What lines have to draw that mend others in the hole of a layer: only what is missing, at the same
        place, as wide and in the same colour. mended: where each of them goes on, if that is known. Returns
        them with a size and a colour for each, and where they may paint"""
        hole, now, k = self.holes[layer], self.d.small(layer), self.d.k
        filled_up = (now[..., 3][hole] > 200).mean() > 0.5  # it is a painting, and something is there again
        where, out = np.zeros_like(hole), []
        for line, old in zip(lines, mended, strict=True):
            if old is None:
                out.append((line, size, rgb))
                where |= hole
                continue
            (y, x), its = np.floor(old.line[old.there, 1::-1] + 0.5).astype(int).T, rgb
            solid = now[y, x][(now[y, x, 3] > 250) & ~hole[y, x]]
            if len(solid):
                its = np.median(solid[:, :3], 0)
            whole = old.line * [k, k, 1] + [k / 2, k / 2, 0]
            wide = size
            if brush == "ink":
                wide = old.wide.max() * k / pen.INK[0][-1]
                whole[:, 2] = np.interp(old.wide * k / wide, *pen.INK)
            more = math.ceil(wide / 2 / k / pen.STEP) + 1  # the ends of a stroke are round
            for part in pen.stretches(~old.there | filled_up):
                near, longer = (slice(max(0, part.start - n), part.stop + n) for n in (1, more))
                # beside the gap the old line may have been cut off at a slant
                missing = self.along(old, longer) - now[..., 3] / 255 > 0.15
                there = (self.along(old, near, 4) > 0.5) | missing
                if (there & hole).any():
                    where |= there & hole
                    out.append((whole[max(0, part.start - 2 * more) : part.stop + 2 * more], wide, its))
        return *([x[i] for x in out] for i in range(3)), where

    def lines(self, texts, follow):
        """what the model has written as smooth lines in full size"""
        lines = [pen.read(text, self.d.w, self.d.h) for text in texts]
        if not lines:
            raise ValueError("there are no strokes")
        dot = np.array([[0, 0, 0], [1, 0, 0]])  # one pixel long
        lines = [x if len(x) > 1 else x + dot for x in lines]
        k = self.d.k
        lines = [pen.smooth(x, pen.STEP * k) for x in lines]
        if follow:
            dark, reach = pen.darkness(self.rgb), max(1, round(0.011 * self.d.shape[1]))
            size, half = np.array([k, k, 1]), np.array([0.5, 0.5, 0])  # the middle of the first pixel is at 0
            lines = [(pen.follow(x / size - half, dark, reach) + half) * size for x in lines]
        return lines

    def below(self, layer):
        """the picture without this layer and everything above it, on white, at the smaller size"""
        at = self.d.layers.index(layer)
        shown = [x for x in self.d.layers if x.type != "KisGroupLayer" and not self.d.hidden(x)]
        if all(x is layer or x.bounds.empty for x in shown if self.d.layers.index(x) >= at):
            return self.rgb
        out = np.zeros((*self.d.shape, 4), np.uint8)
        for x in shown:
            if self.d.layers.index(x) < at:
                opacity, blend = self.d.look(x)
                out = lay(light(self.d.small(x), opacity), out, blend)
        return on_white(out)

    def speedpaint(
        self, picture, layer, alone, style=USUAL, like_drawing=False, finish="detailed", under=None
    ):
        if not picture.strip():
            raise ValueError("picture has to describe the painting")
        if self.d.known(layer):
            raise ValueError(f"there is a layer {layer!r} already; a painting needs a new one of its own")
        target = self.layer_for(layer, under)
        there, tell, start = self.below(target), self.d.krita.tell, time.monotonic()
        _, paper = things.paper(there, there, (90, 120))
        paper = (255, 255, 255) if paper is None else tuple(int(v) for v in paper)
        whose = self.pictures.whose
        with self.steps.on("Imagining the picture", whose):
            words = f"{picture.strip()}\n\n{STYLES[style].look} {EVERY} {ALONE if alone else WHOLE}"
            guide = self.pictures.make(words, self.d.w, self.d.h, there if like_drawing else None, paper)
        took = round(time.monotonic() - start, 1)
        tell(
            "log",
            picture=picture,
            seconds=took,
            tokens=self.pictures.used,
            **({"by": whose} if whose else {}),
        )
        self.film.title = self.film.title or layer
        self.film.look(self.d, now=True)
        patient = self.asking and STYLES[style].artist and finish == "detailed" and not alone
        study = self.studied(guide) if patient and guide.shape[2] == 3 else None
        if study:
            painter = self.with_care(target, study, there)
        else:
            painter = self.quickly(target, guide, there, alone, style, finish)
        more = ""
        if like_drawing and (old := self.replaced(*painter.layers)):
            names = ", ".join(x.name for x in old)
            with self.steps.on("Hiding what it replaces") as line:
                line["more"] = names
                for x in old:
                    self.d.set(x, visible=False)
                self.hid += [x.id for x in old]
            more = f" and hid {names}"
        on = ", ".join(repr(x.label) for x in painter.layers if x not in painter.sheet)
        on += "".join(f"; {x.label!r} is the grain of the paper" for x in painter.sheet)
        return f"painted {painter.strokes} strokes on {on}{more}"

    def quickly(self, target, guide, there, alone, style, finish):
        """all strokes of a kind at once, and none of them misses"""
        with self.steps.on("Looking at what is where"):
            scene = things.look(guide, self.eye, self.d.krita.check, there, alone)
            painter = STYLES[style].painter(self.d, target, guide, scene)
        self.watch(painter, painter.paint(finish))
        return painter

    def studied(self, guide):
        """what an artist wants to know about a picture before she begins. None if the assistant can't tell.
        Then it has to go without"""
        check = self.d.krita.check
        guide = Image.fromarray(guide).resize(artist.fitting(self.d.w, self.d.h), Image.Resampling.LANCZOS)
        try:
            with self.steps.on("Looking at what is where") as line:
                study = artist.named(guide, self.asking)
                line["more"] = f"{len(study.parts)} things"
            with self.steps.on("Thinking about how to draw it"):
                artist.worked_out(study, self.eye, self.asking, check)
            return study
        except Stopped:
            raise
        except Exception as e:  # whatever it has answered, there will be a painting
            self.asking.stop()
            check()
            self.d.krita.tell("log", without_study=repr(e))
            if not isinstance(e, Sorry):
                traceback.print_exc()
            return None

    def with_care(self, target, study, there):
        """as people paint, one thing after the other, with a hand that misses and eyes that notice"""
        seed, tell = int(time.time()), self.d.krita.tell
        talk, film = self.asking.talk(), OverHer(self.film.title)
        eyes = artist.Eyes(talk, study)

        def advice(canvas, words):
            nonlocal eyes
            try:
                return eyes and eyes.look(Image.fromarray(canvas), words)
            except Sorry as e:  # then she has to rely on her own
                tell("log", without_advice=repr(e))
                eyes = None

        def sees(what, clock, seconds, *more):
            if what == "start":
                return
            if what == "view":  # the canvas in Krita can go along
                tell("view", **painter.view.shown())
            film.happened(painter, clock, seconds)

        tell("log", seed=seed)
        painter = artist.Artist(self.d, target, study, seed, WORK, there, advice, sees)
        try:
            self.watch(painter, painter.paint(), lambda: painter.saying)
        finally:
            talk.done()
        if film.pictures:
            film.keep(packed(painter.view.picture(painter.page, WIDE)))
            self.film.over_her = film
        return painter

    def watch(self, painter, painting, doing=lambda: ""):
        """lets somebody paint and tells how far they are. painting: gives the name of the stage again and
        again. doing(): what they are at, in words"""
        before, now, shown = 0, 0, 0.0
        for stage, steps in itertools.groupby(painting):
            with self.steps.on(stage) as line:
                for _ in steps:
                    now = painter.strokes
                    line["more"] = doing() or f"{now - before} strokes"
                    if time.monotonic() - shown > 0.25:
                        shown = time.monotonic()
                        self.steps.show(line)
                    self.film.look(self.d)
                line["more"] = f"{now - before} strokes"
                before = now  # the painter has begun with the next stage already

    def replaced(self, *new):
        """a painting made after a drawing doesn't cover it to the pixel, and old lines may look out from
        under it. If they do, these are the layers below that show nothing but what has been painted again.
        new: the layers of the painting, the lowest one first"""
        painted, old = np.logical_or.reduce([self.d.small(x)[..., 3] > 127 for x in new]), []
        looks_out, paintings = False, {}
        if not painted.any():
            return []

        def beside(mask):
            return ndi.distance_transform_edt(~mask) < LOOKS_OUT * mask.size**0.5

        near = beside(painted)
        for x in self.d.layers[: self.d.layers.index(new[0])]:
            if x.type == "KisGroupLayer" or x.type.endswith("Mask") or self.d.hidden(x) or x.bounds.empty:
                continue
            name, _, more = x.name.rpartition(", ")
            if more in PARTS and name in paintings:  # it goes with its painting, like the grain of its paper
                there = self.d.small(x)[..., 3] > 0
                its = not (there & ~paintings[name]).any()
            else:
                there = self.d.small(x)[..., 3] > 25
                whole = ndi.binary_fill_holes(there)  # also of something that is only an outline
                its = (there & near).sum() > 0.98 * there.sum() and there.mean() < 0.95
                its = its and (whole & painted).sum() > 0.6 * whole.sum()
                if its:
                    paintings[x.name] = beside(there)
            if its:
                old.append(x)
                looks_out |= bool((there & ~painted).any())
        return old if looks_out else []

    def perspective(self, points):
        between(len(points), 1, 8, "the number of points")
        for x in np.ravel(points):
            between(x, -100, 100, "a vanishing point")
        points = np.array(points, float) * [self.d.w, self.d.h]
        self.d.guides(points)
        lines = [(x, y, angle) for x, y in points for angle in rays(x, y, self.d.w, self.d.h)]
        before = [x for x in self.d.layers if x.fresh and x.name == GUIDE]
        layer = before[-1] if before else self.d.add(GUIDE)
        for part in self.d.all.parts():
            there = straight(lines, max(1.5, self.d.w / 1000), part) * 0.75
            rgba = np.zeros((*there.shape, 4), np.uint8)
            rgba[..., 3] = (there * 255).round()
            rgba[rgba[..., 3] > 0, :3] = GUIDE_COLOUR
            self.d.put(layer, part, rgba)
        self.d.set(layer, locked=True)
        many = "a vanishing point" if len(points) == 1 else f"{len(points)} vanishing points"
        return f"{many} that the pen snaps to, and a layer with guide lines"

    def layer(self, layer, rename=None, put=None, **settings):
        if not settings and rename is None and put is None:
            raise ValueError("say what to change: rename, opacity, visible, locked or put")
        x = self.d.named(layer)
        where, of = self.place(x, put) if put is not None else (None, None)
        if settings.get("locked") is not False and (where or "opacity" in settings):
            self.free([x])  # not even its place or its opacity
        if rename is not None:
            if not rename.strip():
                raise ValueError("a name can't be empty")
            settings["name"] = rename.strip()
        if "opacity" in settings:
            between(settings["opacity"], 0, 1, "opacity")
            settings["opacity"] = round(settings["opacity"] * 255)
        if settings:
            if x.locked and settings.get("locked") is False and not x.fresh:
                self.unlocked.append(x.id)
            self.d.set(x, **settings)
        if where:
            self.d.move(x, where, of)
        return f"changed {x.label!r}"

    def place(self, layer, put):
        """top, bottom, above NAME or below NAME"""
        where, _, name = put.lstrip().partition(" ")
        where = where.lower()
        if layer.type.endswith("Mask"):
            raise ValueError(f"{layer.label!r} is a mask and stays with its layer")
        if where in ("top", "bottom") and not name.strip():
            return where, None
        if where not in ("above", "below") or not name.strip():
            raise ValueError(f"put has to be top, bottom, above NAME or below NAME, not {put!r:.60}")
        of = self.d.named(name)
        if of.type.endswith("Mask"):
            raise ValueError(f"{of.label!r} is a mask; name a layer or a group")
        if of == layer:
            raise ValueError(f"{layer.label!r} can't be put above or below itself")
        if of in self.d.with_all(layer):
            raise ValueError(f"{layer.label!r} can't be put into itself")
        return where, of

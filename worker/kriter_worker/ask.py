# SPDX-License-Identifier: GPL-3.0-or-later
"""One request: look at the drawing, let the model plan, carry the plan out on the hidden copy.

The model sees the picture once and answers with a message and a list of steps. If a step fails, all of them
are taken back, and the model may correct itself once.
"""

import io
import itertools
import json
import re
import threading
import time
from contextlib import contextmanager

from PIL import Image

from . import checks
from .drawing import Drawing
from .talk import Refused, Sorry
from .tools import SPEC, Tools, doing

LARGEST = 1568  # pixels on the longer side of the picture that the model gets; it sees no more than that
TRIES = 2

# These words, too, are the ones that were tried on the 22 requests.
RULES = """\
You are Kriter, an assistant inside the drawing program Krita. You carry out what the person asks on a \
hidden copy of their drawing. They then see the result and approve or reject it, so do not ask for \
permission, and if they ask for a plan, carry the plan out as well.
Coordinates are fractions of the picture: x from 0 (left) to 1 (right), y from 0 (top) to 1 (bottom). \
Sizes are fractions of the picture's width.
Give an object by a tight box around it; its exact lines and paint are found for you.
Change only what they asked for. Never erase, move or repaint what they drew unless they ask for exactly \
that. Put new marks on a new layer unless they name a layer, and match the drawing's own line width, \
colours and character.
Your message to them is one to three plain sentences: what you did, or the answer to their question. If \
something could not be done, say so.
Answer with your message and the steps to run, in order. args is a JSON object written as text. The \
steps run without you seeing the result. Leave steps empty if nothing has to change. scope is a promise \
shown to them: object means that nothing outside the objects you name in the steps changes, not by a \
single pixel, and this is enforced; anywhere is for new marks, layers and the whole picture.

Tools:
"""

PLAN = {
    "type": "object",
    "additionalProperties": False,
    "required": ["message", "scope", "steps"],
    "properties": {
        "message": {"type": "string"},
        "scope": {"type": "string", "enum": ["object", "anywhere"]},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["tool", "args"],
                "properties": {"tool": {"type": "string", "enum": list(SPEC)}, "args": {"type": "string"}},
            },
        },
    },
}

KINDS = {
    "KisGroupLayer": "grouplayer",
    "KisShapeLayer": "vectorlayer",
    "KisAdjustmentLayer": "filterlayer",
    "KisGeneratorLayer": "filllayer",
    "KisCloneLayer": "clonelayer",
    "KisFileLayer": "filelayer",
    "KisTransparencyMask": "transparencymask",
    "KisFilterMask": "filtermask",
    "KisTransformMask": "transformmask",
    "KisSelectionMask": "selectionmask",
    "KisColorizeMask": "colorizemask",
}


PROMISE = (
    "You promised scope object, but this would also change: {other}. If they want that, send scope anywhere. "
    "If not, leave it out."
)


class Wrong(Exception):
    """the plan doesn't work. The text is for the model, `why` for the person"""

    def __init__(self, text, why):
        super().__init__(text)
        self.why = why


def instructions():
    return RULES + "\n".join(
        f"- {name}: {about} args: {json.dumps(args['properties'])} required: {args['required']}"
        for name, (about, args) in SPEC.items()
    )


def about(drawing):
    """the drawing in words, for the model"""
    rows, w, h = [], drawing.w, drawing.h
    for x in reversed(drawing.layers):
        b = x.bounds
        row = f"- {x.name!r}"
        row += " (active)" if x.id == drawing.active else ""
        row += " locked" if x.locked else ""
        row += "" if x.visible else " hidden"
        row += f" opacity {round(x.opacity / 255 * 100)}%" if x.opacity != 255 else ""
        row += "" if x.type == "KisPaintLayer" else f" {KINDS.get(x.type, x.type)}"
        row += "" if x.blend == "normal" else f" blend mode {x.blend}"
        inside = drawing.group(x)
        row += f" in {inside.name!r}" if inside else ""
        area = [round(v, 3) for v in (b.x0 / w, b.y0 / h, b.x1 / w, b.y1 / h)]
        rows.append(row + (" empty" if b.empty else f" drawn area {area}"))
    return f"Picture {w} x {h} pixels. Layers from top to bottom:\n" + "\n".join(rows)


def question(drawing, message):
    """what the model is asked. message: words, and of a longer conversation what was said before"""
    said = [about(drawing)]
    if before := message.get("before"):
        said.append(
            "Earlier in this conversation:\n"
            + "\n".join(
                f"They asked: {x['you']}\nYou answered: {x['kriter']} ({x['became']})" for x in before
            )
        )
    if message.get("change"):
        said.append(
            "The picture and the layers already contain your last edit. They have not accepted it yet and "
            "want it to be different. Send only the steps that are needed on top of it."
        )
    return "\n\n".join([*said, f"They ask: {message['words']}"])


def png(rgb):
    im = Image.fromarray(rgb)
    im.thumbnail((LARGEST, LARGEST), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def message_so_far(text):
    """the message in an answer that is still being written"""
    start = re.search(r'"message"\s*:\s*"', text)
    if not start:
        return ""
    written = re.match(r'(?:[^"\\]|\\u[0-9a-fA-F]{4}|\\[^u])*', text[start.end() :])[0]
    if re.search(r"\\u[dD][89abAB]..$", written):  # the first half of a character
        written = written[:-6]
    return json.loads(f'"{written}"', strict=False)


def read(reply):
    """the model's answer as a plan"""
    plan = json.loads(reply)
    steps = []
    for s in plan["steps"]:
        args = json.loads(s["args"])
        if not isinstance(args, dict):
            raise ValueError(f"args of {s['tool']} has to be a JSON object")
        steps.append((s["tool"], {k: v for k, v in args.items() if v is not None}))
    return plan["message"], plan["scope"], steps


class Steps:
    """tells the person what is going on, line by line"""

    def __init__(self, krita):
        self.krita, self.n = krita, 0

    @contextmanager
    def on(self, text, more=""):
        """a line that gets its tick when the block is over. A block that fails takes its line away"""
        n, self.n = self.n, self.n + 1
        line = {"n": n, "text": text, "more": more}
        self.show(line)
        try:
            yield line
        except BaseException:
            self.back(n)
            raise
        self.show(line, done=True)

    def show(self, line, done=False):
        self.krita.tell("step", **line, done=done)

    def back(self, n):
        self.n = n
        self.krita.tell("steps", n=n)


class Partner:
    """answers requests. brain: ask(text, picture, schema, words) -> the model's answer as text. It goes on
    with the same conversation until begin(rules, model, effort) starts a new one"""

    def __init__(self, brain, eye):
        self.brain, self.eye = brain, eye

    def ask(self, krita, message):
        steps = Steps(krita)
        with steps.on("Looking at the drawing") as line:
            drawing = Drawing(krita)
            tools = Tools(drawing, self.eye)
            picture = tools.rgb
            n = len(drawing.layers)
            line["more"] = "1 layer" if n == 1 else f"{n} layers"
        # the model needs some seconds, enough for the eye to have a look as well
        threading.Thread(target=self.eye.look, args=[picture], daemon=True).start()

        self.brain.begin(instructions(), message.get("model", ""), message.get("effort", ""))
        krita.check()
        said, sent = question(drawing, message), png(picture)
        for left in reversed(range(TRIES)):
            words, scope, plan = self.think(krita, steps, said, sent)
            first = steps.n
            try:
                self.carry_out(tools, steps, plan)
                if plan and scope == "object":
                    self.keep_promise(tools, steps)
                break
            except Wrong as e:
                wrong = e
            krita.tell("words", text="")  # it said what it has done, and that isn't true
            if not left:
                raise Sorry(f"I tried it twice, and it didn't work: {wrong.why}. Try it in other words.")
            drawing.restart()
            tools = Tools(drawing, self.eye)
            steps.back(first)
            said = f"{wrong}\nNothing was changed. Send the whole corrected answer again."
            sent = None  # it has seen the picture
        krita.tell("done", message=words, edit=bool(plan), notes=self.notes(tools, plan, picture))

    def think(self, krita, steps, said, picture):
        start = time.monotonic()

        def words(so_far):
            krita.check()
            krita.tell("words", text=message_so_far(so_far))

        with steps.on("Thinking" if picture else "Thinking again") as line:
            reply = self.brain.ask(said, picture, PLAN, words)
            seconds = time.monotonic() - start
            line["more"] = f"{seconds:.0f} s"
        krita.tell("log", answer=reply, seconds=round(seconds, 1), **self.brain.used)
        try:
            plan = read(reply)
        except (ValueError, KeyError, TypeError):
            raise Sorry("The model's answer made no sense. Send it again.") from None
        krita.tell("words", text=plan[0])
        return plan

    def carry_out(self, tools, steps, plan):
        """steps that would read the same share a line, which counts them"""
        for text, same in itertools.groupby(enumerate(plan, 1), lambda x: doing(*x[1])):
            with steps.on(text) as line:
                for times, (i, (name, args)) in enumerate(same, 1):
                    if times > 1:
                        line["more"] = f"{times} times"
                        steps.show(line)
                    try:
                        tools.run(name, args)
                    except (ValueError, Refused) as e:
                        raise Wrong(f"Step {i} ({name}) failed: {e}", e) from None

    def keep_promise(self, tools, steps):
        with steps.on("Checking that nothing else changed"):
            if other := checks.outside(tools.d, tools.area):
                why = "it would have changed more than what you asked for"
                raise Wrong(PROMISE.format(other=", ".join(other)), why)

    def notes(self, tools, plan, before):
        """what the person should know about the result before they decide"""
        names = all(name == "layer" and not {"opacity", "visible", "put"} & set(args) for name, args in plan)
        if names:  # nobody expects to see any of this in the picture
            return []
        if not checks.visible(before, tools.rgb):
            return ["The picture looks the same as before."]
        return [f"Some of the {what} may still be there." for what in tools.left]

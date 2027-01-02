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
from contextlib import nullcontext

from PIL import Image

from . import checks, ontop
from .aside import Asking
from .drawing import KINDS, Drawing
from .film import Film, Shelf
from .pictures import codex_settings, source
from .talk import Refused, Sorry, Steps
from .tools import Tools, doing

LARGEST = 1568  # pixels on the longer side of the picture that the model gets; it sees no more than that
TRIES = 2

# These words, too, are the ones that were tried on the 22 requests.
RULES = """\
You are Nyalette, an assistant inside the drawing program Krita. You carry out what the person asks on a \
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

PROMISE = (
    "You promised scope object, but this would also change: {other}. If they want that, send scope anywhere. "
    "If not, leave it out."
)


class Wrong(Exception):
    """the plan doesn't work. The text is for the model, `why` for the person"""

    def __init__(self, text, why):
        super().__init__(text)
        self.why = why


def instructions(spec):
    """spec: the tools that there are"""
    return RULES + "\n".join(
        f"- {name}: {about} args: {json.dumps(args['properties'])} required: {args['required']}"
        for name, (about, args) in spec.items()
    )


def answer(spec):
    """what the model's answer has to look like"""
    step = {"tool": {"type": "string", "enum": list(spec)}, "args": {"type": "string"}}
    fields = {
        "message": {"type": "string"},
        "scope": {"type": "string", "enum": ["object", "anywhere"]},
        "steps": {"type": "array", "items": exactly(step)},
    }
    return exactly(fields)


# one layer or several
LEFT_OUT = (
    "It isn't a paint layer with 8-bit colours, so I left it out.",
    "They aren't paint layers with 8-bit colours, so I left them out.",
)


def yours(names):
    return f"your layer{'s' * (len(names) > 1)} {' and '.join(names)}"


def exactly(fields):
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def about(drawing):
    """the drawing in words, for the model"""
    rows, w, h = [], drawing.w, drawing.h
    for x in reversed(drawing.layers):
        b = x.bounds
        row = f"- {x.label!r}"
        row += " (active)" if x.id == drawing.active else ""
        row += " locked" if x.locked else ""
        row += "" if x.visible else " hidden"
        row += f" opacity {round(x.opacity / 255 * 100)}%" if x.opacity != 255 else ""
        row += "" if x.type == "KisPaintLayer" else f" {KINDS.get(x.type, x.type)}"
        row += "" if x.blend == "normal" else f" blend mode {x.blend}"
        row += " clipped to what is below it" if x.clipped else ""
        inside = drawing.group(x)
        row += f" in {inside.label!r}" if inside else ""
        area = [round(v, 3) for v in (b.x0 / w, b.y0 / h, b.x1 / w, b.y1 / h)]
        rows.append(row + (" empty" if b.empty else f" drawn area {area}"))
    same = any(x.label != x.name for x in drawing.layers)
    how = "from top to bottom" + " (those with the same name have a number)" * same
    return f"Picture {w} x {h} pixels. Layers {how}:\n" + "\n".join(rows)


def question(drawing, message):
    """what the model is asked. message: words, and of a longer conversation what was said before"""
    said = [about(drawing)]
    if before := message.get("before"):
        said.append(
            "Earlier in this conversation:\n"
            + "\n".join(
                f"They asked: {x['you']}\nYou answered: {x['nyalette']} ({x['became']})" for x in before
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


class Partner:
    """answers requests. brain: an Assistant. pictures: where a painting gets its guide from. films: where
    the film of a painting goes"""

    def __init__(self, brain, eye, pictures, films=None):
        self.brain, self.eye, self.pictures, self.films = brain, eye, pictures, films or Shelf()

    def ask(self, krita, message):
        try:
            self._ask(krita, message)
        finally:
            self.brain.done()

    def _ask(self, krita, message):
        steps = Steps(krita)
        why = message.get("on_top")  # why no more than one new layer is possible at the moment
        kind = ontop.OnTop if why else Tools
        before = self.films.get(message.get("film"))  # a change of a painting goes on with the same film

        asking = None if message.get("paints") == "quickly" else Asking(self.brain, krita.tell)

        def begin():
            film = before.copy() if before else Film()
            return kind(drawing, self.eye, self.pictures, steps, film, asking)

        with steps.on("Looking at the drawing") as line:
            drawing = Drawing(ontop.Sheet(krita) if why else krita)
            tools = begin()
            picture, was = tools.rgb, drawing.small()
            n = len(drawing.layers)
            line["more"] = "1 layer" if n == 1 else f"{n} layers"
        # the model needs some seconds, enough for the eye to have a look as well
        threading.Thread(target=self.eye.look, args=[picture], daemon=True).start()

        rules = instructions(kind.spec) + (ontop.RULES.format(why=why) if why else "")
        model, effort = message.get(self.brain.setting, ""), message.get("effort", "")
        self.brain.begin(rules, answer(kind.spec), model, effort)
        self.pictures.begin(*source(message, self.brain.settings or codex_settings()))
        krita.check()
        said, sent = question(drawing, message), png(picture)
        for left in reversed(range(TRIES)):
            words, scope, plan = self.think(krita, steps, said, sent)
            first = steps.n
            try:
                self.carry_out(tools, steps, plan)
                if plan and scope != "anywhere" and all(name != "speedpaint" for name, _ in plan):
                    self.keep_promise(tools, steps)
                break
            except Wrong as e:
                wrong = e
            krita.tell("words", text="")  # it said what it has done, and that isn't true
            if not left:
                raise Sorry(f"I tried it twice, and it didn't work: {wrong.why}. Try it in other words.")
            drawing.restart()
            tools = begin()
            steps.back(first)
            said = f"{wrong}\nNothing was changed. Send the whole corrected answer again."
            sent = None  # it has seen the picture
        if why and plan:
            tools.hand_over(png(tools.rgb))
        said = {"message": words, "edit": bool(plan), "notes": self.notes(tools, plan, was)}
        film = tools.film
        if film.pictures:
            film.look(drawing, now=True)
        if film.pictures:
            said["film"] = {"title": film.title, "key": self.films.put(film), "over_her": bool(film.over_her)}
        krita.tell("done", **said)

    def think(self, krita, steps, said, picture):
        start = time.monotonic()

        def words(so_far):
            krita.check()
            krita.tell("words", text=message_so_far(so_far))

        with steps.on("Thinking" if picture else "Thinking again") as line:
            reply = self.brain.ask(said, [("", picture)] if picture else [], words)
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
        """steps that would read the same share a line, which counts them. What has no words shows its own"""
        for text, same in itertools.groupby(enumerate(plan, 1), lambda x: doing(*x[1])):
            with steps.on(text) if text else nullcontext({}) as line:
                for times, (i, (name, args)) in enumerate(same, 1):
                    if text and times > 1:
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
        if not checks.visible(before, tools.d.small()):
            return ["The picture looks the same as before."]
        said = []
        for what in dict.fromkeys([*tools.apart, *tools.left]):
            if names := tools.apart.get(what):
                said.append(f"Some of the {what} may be on {yours(names)}. {LEFT_OUT[len(names) > 1]}")
            else:
                said.append(f"Some of the {what} may still be there.")
        if unlocked := [x.name for x in tools.d.layers if x.id in tools.unlocked]:
            them = "it" if len(unlocked) == 1 else "them"
            said.append(f"I unlocked {yours(unlocked)} to change {them}.")
        if hid := [x.name for x in tools.d.layers if x.id in tools.hid and not x.visible]:
            them, are = ("it", "It is") if len(hid) == 1 else ("them", "They are")
            said.append(f"I hid {yours(hid)}, because the painting replaces {them}. {are} still there.")
        return said

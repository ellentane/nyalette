# SPDX-License-Identifier: GPL-3.0-or-later
"""Her second eyes. Now and then she leans back, and the assistant looks at the reference and at what is on
the canvas and says what bothers it. That becomes what she wants to change."""

import time

from . import lines

RULES = """\
You are painting a picture after a reference, with a pen tablet, in about an hour. It is a painting and not \
a copy: what it is about gets your care, the rest stays loose, with visible brushwork. Now you have put the \
pen down and lean back to look at the whole.
You see the reference, and your canvas as it is now, unfinished. Say what bothers you most, as you would \
mutter it to yourself: at most three things, the worst first, and none if nothing does. Think of what makes \
the picture work from a few steps away: big lights and darks, whether the main thing stands out, drawing \
that is off, colours that jump out or are dead, something that is overworked or still missing. Early on only\
 big things count; what you simply haven't come to yet isn't wrong. Don't repeat what you have said before \
unless it is still bad. Your colours may differ from the reference if they work in the picture.
Then say what you feel like working on next, and whether you would stop here: a painting is finished when \
more work wouldn't make it better from where people look at it."""
WHAT = (
    *("darker", "lighter", "warmer", "colder", "stronger colour", "greyer", "larger", "smaller", "move it"),
    *("more detail", "simpler", "softer edge", "paint it again"),
)
SIDE = 900  # the longer side of what it sees


class Eyes:
    """talk: a conversation that hasn't begun yet, see ../aside.py. study: see study.py"""

    def __init__(self, talk, study):
        self.talk, self.guide, self.told = talk, study.guide, False
        name = {"type": "string", "enum": [p["name"] for p in study.parts]}
        bothers = lines.listed(
            "",
            part=name,
            what={"type": "string", "enum": WHAT},
            much={"type": "number", "description": "0.2 a touch, 1 clearly, 2 a lot"},
            words={"type": "string", "description": "what you mutter, at most ten words"},
        )
        self.shape = lines.shape(bothers=bothers, next=name, stop={"type": "boolean"})

    def look(self, canvas, words):
        """canvas: a PIL image. words: how far she is. What was said, and how many seconds it took"""
        start, pictures = time.monotonic(), [("Your canvas now:", smaller(canvas))]
        if not self.told:
            self.talk.begin(RULES, self.shape)
            pictures.insert(0, ("The reference:", smaller(self.guide)))
            self.told = True
        said = self.talk.ask("looking at the painting", pictures, words)
        return {**said, "seconds": time.monotonic() - start}


def smaller(im):
    im = im.copy()
    im.thumbnail((SIDE, SIDE))
    return im

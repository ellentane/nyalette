# SPDX-License-Identifier: GPL-3.0-or-later
"""The styles that a painting can have: which picture to ask the image model for, and who paints it.

The strokes follow that picture, so it has to suit the brushes. A pen can only follow outlines that are there,
and a pale wash needs a picture that leaves the paper white.
"""

from typing import NamedTuple

from .anime import Illustrator
from .ink import Inks
from .oil import Oils
from .speedpaint import Painter
from .watercolour import Watercolours


class Style(NamedTuple):
    painter: type
    look: str  # for the image model
    about: str  # for the assistant, which has to choose
    artist: bool = False  # whether an artist can paint it with care, see artist/


USUAL = "realistic"
STYLES = {
    USUAL: Style(
        Painter,
        "A realistic picture with one clear subject and one strong light, which makes clear lights and "
        "shadows. It is rich in detail and texture everywhere, and finest where people look first.",
        "light, depth and texture as in a photo",
        True,
    ),
    "anime": Style(
        Illustrator,
        "An anime illustration like the key visual of a film: clean dark outlines around everything, clear "
        "flat colours, shadows in one darker tone with hard edges, and small bright highlights in hair and "
        "eyes. What is behind the subject is worked out with the same care, and has outlines, too.",
        "clean outlines, flat colours and shadows with hard edges; lines and highlights get layers of their "
        "own, next to the one that you name",
    ),
    "oil": Style(
        Oils,
        "An oil painting by an old master of the brush. The strokes can be seen, and they follow the forms. "
        "The darks are warm, deep and thin, the lights are thick, and there is one strong light. What people "
        "look at is worked out finely, and the rest with broad strokes.",
        "thick paint with strokes that can be seen",
    ),
    "watercolour": Style(
        Watercolours,
        "A watercolour painting on white paper. Pale, transparent washes run into each other, and some have "
        "dried with a sharp edge. The lights are paper that was left white. A few darker glazes and fine "
        "lines are only where people look first. The colours stay light and clear, without any black.",
        "pale washes on white paper, with a few fine lines",
    ),
    "ink": Style(
        Inks,
        "A drawing with a brush and black ink on white paper. Its lines get wider and thinner, there are "
        "large solid black shapes and a few grey washes, and much of the paper stays white. It has no other "
        "colour, unless one is asked for.",
        "brush lines, black shapes and grey washes; another colour only if you ask for it",
    ),
}
EVERY = "No text, no signature, no border, no frame."


def choices():
    """the styles in words, for the assistant"""
    return "; ".join(f"{name}: {style.about}" for name, style in STYLES.items())

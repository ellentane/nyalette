# SPDX-License-Identifier: GPL-3.0-or-later
"""An artist who paints after a picture as people do. She looks at it first, sketches what is in it, and then
paints it, one intention after the other. Her hand misses and her eye is mistaken, and what she notices she
puts right. docs/speedpaint.md tells how people paint and where each of her habits comes from.

    study       what she knows before she begins: lines, curves and fur are about what she would draw
    painter     what she does, one thing after the other. Everything below it is a part of her:
    judge       what she sees when she looks at it, and what she wants to do next
    sketch      guidelines, loose shapes, and lines
    easel       the page, the pen and the view: view and page
    idea        what she takes the picture for, which is never quite right
    habits      how her hand moves, and when she pauses
    means       which brush for what, and how wide
    eyes        somebody who looks at it with her
"""

from .eyes import Eyes
from .page import fitting
from .painter import STAGES, Artist
from .study import named, worked_out

__all__ = ["STAGES", "Artist", "Eyes", "fitting", "named", "worked_out"]

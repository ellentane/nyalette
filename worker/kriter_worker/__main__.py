# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker as a program. Krita starts it when you begin to type, see kriter/link.py."""

import threading
import traceback

from .ask import Partner
from .codex import Codex
from .find import Eye
from .pictures import Pictures
from .talk import Krita, Sorry, Stopped


def warm_up(*open_them):
    """what takes a moment, while you are still typing. What goes wrong here the first request will tell"""
    for f in open_them:
        try:
            f()
        except (Sorry, Stopped):
            pass
        except Exception:
            traceback.print_exc()


krita = Krita()
codex, eye, pictures = Codex(krita.folder / "codex"), Eye(), Pictures()
krita.at_stop += [codex.stop, pictures.stop]
krita.at_end.append(codex.stop)
threading.Thread(target=warm_up, args=[codex.open, eye.open], daemon=True).start()
krita.serve({"ask": Partner(codex, eye, pictures).ask})

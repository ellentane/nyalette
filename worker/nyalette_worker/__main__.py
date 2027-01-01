# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker as a program. Krita starts it when you begin to type, see nyalette/link.py. Its argument is who
is going to think, so that this one can get ready."""

import sys
import threading
import traceback

from .ask import Partner
from .claude import Claude
from .codex import Codex
from .film import Shelf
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


def ask(krita, message):
    Partner(assistants[message.get("thinks_with") or "codex"], eye, pictures, films).ask(krita, message)


krita = Krita()
assistants, eye = {"codex": Codex(krita.folder / "codex"), "claude": Claude()}, Eye()
pictures, films = Pictures(krita.folder / "pictures"), Shelf()
krita.at_end += [*(x.stop for x in assistants.values()), pictures.stop]
krita.at_stop += krita.at_end
thinks = assistants[sys.argv[1] if len(sys.argv) > 1 else "codex"]
threading.Thread(target=warm_up, args=[thinks.open, eye.open], daemon=True).start()
krita.serve({"ask": ask}, beside=films.jobs)

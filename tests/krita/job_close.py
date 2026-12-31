# SPDX-License-Identifier: GPL-3.0-or-later
"""A mistake in Krita 6.0.5, without any Nyalette: closing a drawing less than 0.1 s after a change can crash
it. KisNodeModel::setDummiesFacade() forgets the drawing, but not the queue of its changed layers.

That is why inside.close() waits. By hand, once with WAIT=0 and once with WAIT=200:
uv run python tests/sandbox.py tests/krita/job_close.py /tmp/out --drawing FILE --set WAIT=0
"""

import os

from inside import OUT, log, open_drawing


def run():
    for i in range(10):
        doc, _ = open_drawing(OUT / "drawing.ora")
        yield 400
        for name in ("Bee", "Wasp") * 2:  # Krita handles the first change at once and queues the others
            doc.nodeByName(name).setName("Wasp" if name == "Bee" else "Bee")
            yield 10
        yield int(os.environ["WAIT"])
        doc.setModified(False)
        doc.close()
        yield 300
        log("closed", times=i + 1)

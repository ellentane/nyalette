# SPDX-License-Identifier: GPL-3.0-or-later
"""How long does Krita stand still, and how long does the pen have to wait, while Nyalette works on a page for
print? On an invisible desktop, drawn by the graphics chip. Let nothing else run at the same time.

usage: uv run python tests/pauses.py [copy remove move ...] [--most 250]
"""

import argparse
import sys
import tempfile
from pathlib import Path

import scene
from desktop import Desktop

JOB = Path(__file__).parent / "krita/job_pauses.py"


def measure(edits, out):
    drawing = scene.make("page")
    with Desktop(neighbours=0) as desktop:
        return desktop.krita(JOB, out, drawing=drawing, timeout=1500, env={"ONLY": " ".join(edits)})


def table(rows, most):
    """prints everything, and returns what is longer than `most` milliseconds"""
    over = []
    print(f"{'':12} {'':18} {'stands still':>12} {'pen waits':>10} {'takes':>8}")
    for r in rows:
        for phase, (still, pen, took) in r.get("phases", {}).items():
            bad = max(still, pen or 0) > most
            over += [f"{r['what']}, {phase}"] * bad
            waits = "" if pen is None else f"{pen:.0f} ms"
            print(f"{r['what']:12} {phase:18} {still:9.0f} ms {waits:>10} {took:6.2f} s{'  <--' * bad}")
    return over


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("edits", nargs="*")
    a.add_argument("--most", type=float, default=250)
    x = a.parse_args()
    with tempfile.TemporaryDirectory(prefix="pauses-", dir=Path.home() / ".cache/nyalette/tests") as out:
        r = measure(x.edits, out)
        over = table(r.rows, x.most)
        for row in r.rows:
            if "phases" not in row or row.get("wrong"):
                print(row)
        if not r.ok:
            print(r.why, r.tail(), sep="\n")
    print(f"{r.seconds} s in all. " + (f"Too long: {'; '.join(over)}" if over else "Nothing is too long."))
    sys.exit(bool(over) or not r.ok)

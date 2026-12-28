# SPDX-License-Identifier: GPL-3.0-or-later
"""Hundreds of edits in a row while somebody paints, in several throwaway Kritas side by side.

usage: uv run python tests/endurance.py [--tools] [--edits 300] [--seeds 1 2] [--drawing flower-half]

Without --tools an edit is random pixels, layers and settings, and every pixel that comes out is checked. With
it they are requests in the panel, and the worker carries them out with all of its tools.
"""

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sandbox
import scene

JOBS = Path(__file__).parent / "krita"


def endure(seed, edits, out, name="flower-half", tools=False):
    job, each = (JOBS / "job_everything.py", 15) if tools else (JOBS / "job_endurance.py", 3)
    env = {"EDITS": edits, "SEED": seed}
    return sandbox.krita(job, out / str(seed), drawing=scene.make(name), timeout=60 + each * edits, env=env)


def verdict(r):
    """nothing wrong, no error, no dialog, and every copy let go"""
    done = r.row("done")
    squares = done.get("squares", {"after closing": 0, "without a drawing": 0})  # or it is among the problems
    leak = squares["after closing"] - squares["without a drawing"]
    errors = any(row.get("error") for row in r.rows)
    return r.ok and not errors and not done["wrong"] and not done["dialogs"] and leak < 50


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--tools", action="store_true")
    a.add_argument("--edits", type=int, default=300)
    a.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    a.add_argument("--drawing", default="flower-half")
    x = a.parse_args()
    good = True
    with tempfile.TemporaryDirectory(prefix="endurance-") as out, ThreadPoolExecutor(sandbox.AT_ONCE) as pool:
        for r in pool.map(lambda s: endure(s, x.edits, Path(out), x.drawing, x.tools), x.seeds):
            if memory := [row["mb"] for row in r.rows if "mb" in row]:
                print(
                    "memory in MB, every 25 edits:", *(f"{m['krita']}+{m.get('worker', 0)}" for m in memory)
                )
            if any(row["what"] == "done" for row in r.rows):
                print("\n".join(f"{k}: {v}" for k, v in r.row("done").items()))
                good &= verdict(r)
            else:
                print(json.dumps(r.rows[-3:]), r.why, r.tail(), sep="\n")
                good = False
            print(f"{r.seconds} s, {'good' if r.ok and good else 'NOT GOOD'}\n")
    sys.exit(not good)

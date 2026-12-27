# SPDX-License-Identifier: GPL-3.0-or-later
"""Hundreds of edits in a row while somebody paints, in several throwaway Kritas side by side.

usage: uv run python tests/endurance.py [--edits 300] [--seeds 1 2] [--drawing flower-half]
"""

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sandbox
import scene

JOB = Path(__file__).parent / "krita/job_endurance.py"


def endure(seed, edits, out, name="flower-half"):
    drawing = scene.make(name)
    env = {"EDITS": edits, "SEED": seed}
    return sandbox.krita(JOB, out / str(seed), drawing=drawing, timeout=60 + 3 * edits, env=env)


def verdict(r):
    """nothing wrong, no dialog, and every copy let go"""
    done = r.row("done")
    leak = done["squares"]["after closing"] - done["squares"]["without a drawing"]
    return r.ok and not done["wrong"] and not done["dialogs"] and leak < 50


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--edits", type=int, default=300)
    a.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    a.add_argument("--drawing", default="flower-half")
    x = a.parse_args()
    good = True
    with tempfile.TemporaryDirectory(prefix="endurance-") as out, ThreadPoolExecutor(sandbox.AT_ONCE) as pool:
        for r in pool.map(lambda s: endure(s, x.edits, Path(out), x.drawing), x.seeds):
            if any(row["what"] == "done" for row in r.rows):
                print("\n".join(f"{k}: {v}" for k, v in r.row("done").items()))
                good &= verdict(r)
            else:
                print(json.dumps(r.rows[-3:]), r.why, r.tail(), sep="\n")
                good = False
            print(f"{r.seconds} s, {'good' if r.ok and good else 'NOT GOOD'}\n")
    sys.exit(not good)

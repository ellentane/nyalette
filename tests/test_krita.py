# SPDX-License-Identifier: GPL-3.0-or-later
"""What only a real Krita can answer. Every test starts one."""

from pathlib import Path

import sandbox

JOBS = Path(__file__).parent / "krita"


def run(job, tmp_path, **kw):
    r = sandbox.krita(JOBS / f"job_{job}.py", tmp_path / job, **kw)
    assert r.ok, f"{r.why}\n{r.tail()}"
    errors = [x["error"] for x in r.rows if x.get("error")]
    assert not errors, errors[0]
    return r


def test_the_panel_loads(tmp_path):
    r = run("loads", tmp_path)
    assert r.row("panel") == {"what": "panel", "there": True, "visible": True, "title": "Kriter"}

# SPDX-License-Identifier: GPL-3.0-or-later
"""What only a real Krita can answer. Every test starts one."""

import re
from pathlib import Path

import pytest

import sandbox
import scene

JOBS = Path(__file__).parent / "krita"


def cases(job):
    """the names of the cases in a job that has several"""
    return re.findall(r"^@case\ndef (\w+)", (JOBS / f"job_{job}.py").read_text(), re.M)


def run(job, tmp_path, **kw):
    r = sandbox.krita(JOBS / f"job_{job}.py", tmp_path / job, **kw)
    assert r.ok, f"{r.why}\n{r.tail()}"
    errors = [x["error"] for x in r.rows if x.get("error")]
    assert not errors, errors[0]
    return r


def test_the_panel_loads(tmp_path):
    r = run("loads", tmp_path)
    assert r.row("panel") == {"what": "panel", "there": True, "visible": True, "title": "Kriter"}


def test_the_helper_fits_or_stays_off(tmp_path):
    r = run("helper", tmp_path, env={"PART": "fits"})
    assert r.row("fits") == {"what": "fits", "on": True, "why": "", "idle": 1}
    assert not r.row("another build")["on"]
    assert "Krita was updated" in r.row("another build")["why"]
    assert not r.row("missing")["on"]


def test_a_crash_in_the_helper_switches_it_off(tmp_path):
    home = tmp_path / "home"
    first = sandbox.krita(JOBS / "job_helper.py", tmp_path / "1", keep_home=home, env={"PART": "crash"})
    assert first.row("before")["on"]
    assert not first.ok
    r = run("helper", tmp_path, keep_home=home, env={"PART": "after"})
    assert not r.row("next start")["on"]
    assert "Krita ended while Kriter was working in it" in r.row("next start")["why"]
    assert r.row("switched on") == {"what": "switched on", "on": True, "why": ""}
    r = run("helper", tmp_path, keep_home=home, env={"PART": "after"})
    assert r.row("next start")["on"], "after a normal end it has to stay on"


def test_a_flow_waits_without_blocking(tmp_path):
    r = run("helper", tmp_path, env={"PART": "flow"})
    assert r.row("flow")["seen"] == ["begin", True, False, "a wait can fail", "cleaned up"]
    assert r.row("flow")["failed"] == ["on purpose"]


@pytest.fixture(scope="module")
def keep(tmp_path_factory):
    return run("keep", tmp_path_factory.mktemp("keep"), drawing=scene.make("flower"))


@pytest.mark.xdist_group("keep")
@pytest.mark.parametrize("name", cases("keep"))
def test_keep(keep, name):
    assert keep.row(name)["problems"] == []

# SPDX-License-Identifier: GPL-3.0-or-later
"""What only a real Krita can answer. Every test starts one."""

import re
from pathlib import Path

import pytest

import endurance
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
    assert r.row("fits") == {"what": "fits", "on": True, "why": "", "called": True}
    assert r.row("after the end") == {"what": "after the end", "why": "Krita is about to end", "running": []}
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


def in_halves(job):
    """the cases of a job, half of them in one Krita and half in another that can run at the same time"""
    return [
        pytest.param(name, marks=pytest.mark.xdist_group(f"{job}-{i % 2}"))
        for i, name in enumerate(cases(job))
    ]


@pytest.fixture(scope="session")
def case(tmp_path_factory):
    """what a case logged; all of its half run together, once"""
    done = {}

    def row(job, name, drawing="flower"):
        names = cases(job)
        half = names.index(name) % 2
        if (job, half) not in done:
            folder = tmp_path_factory.mktemp(job)
            only = {"ONLY": " ".join(names[half::2])}
            done[job, half] = sandbox.krita(
                JOBS / f"job_{job}.py", folder / job, drawing=scene.make(drawing), env=only
            )
        return done[job, half].row(name)

    return row


@pytest.mark.parametrize("name", in_halves("keep"))
def test_keep(case, name):
    assert case("keep", name)["problems"] == []


@pytest.mark.parametrize("name", in_halves("host"))
def test_orders_of_the_worker(case, name):
    assert case("host", name)["problems"] == []


@pytest.mark.parametrize("name", in_halves("preview"))
def test_preview(case, name):
    assert case("preview", name)["problems"] == []


def test_the_line_to_the_worker(tmp_path):
    r = run("link", tmp_path, drawing=scene.make("flower"))
    assert r.row("noise")["said"] == [{"what": "done"}]
    paint = r.row("paint")
    assert paint["said"] == [{"what": "done", "picture": [197, 197, 197, 255]}]
    assert paint["names"][-1] == "From outside"
    assert paint["left"] == paint["failed"] == []
    assert [x["what"] for x in r.row("stop")["said"]] == ["thinking", "stopped"]
    assert "went wrong" in r.row("wrong")["said"][0]["why"]
    assert r.row("wrong")["log"]
    assert "older than the plugin" in r.row("unknown")["said"][0]["why"]
    died = r.row("died")
    assert "stopped by itself" in died["broke"][0]
    assert not died["open"] and not died["folder"] and not died["pid"]
    assert r.row("next one")["said"] == [{"what": "done"}]
    assert r.row("closed") == {"what": "closed", "pid": False, "folder": False, "broke": []}
    assert "isn't installed" in r.row("missing")["broke"][0]
    assert r.row("yours")["differences"] == []


def test_many_edits_in_a_row(tmp_path):
    """a short version of tests/endurance.py. This seed once found new layers in the wrong place"""
    r = endurance.endure(2, 25, tmp_path)
    assert r.ok, f"{r.why}\n{r.tail()}"
    assert endurance.verdict(r), r.row("done")

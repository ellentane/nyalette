# SPDX-License-Identifier: GPL-3.0-or-later
"""What only a real Krita can answer. Every test starts one."""

import base64
import importlib
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from contextlib import contextmanager, nullcontext
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import build
import endurance
import install
import sandbox
import scene
from desktop import Desktop, missing
from fake_model import FakeModel
from relay import Relay
from script import plan

JOBS = Path(__file__).parent / "krita"


def cases(job):
    """the names of the cases in a job that has several"""
    return re.findall(r"^@case\ndef (\w+)", file(job).read_text(), re.M)


def file(job):
    """preview-plain is the same as preview, but as somebody else"""
    return JOBS / f"job_{job.split('-')[0]}.py"


def run(job, tmp_path, **kw):
    r = sandbox.krita(JOBS / f"job_{job}.py", tmp_path / job, **kw)
    assert r.ok, f"{r.why}\n{r.tail()}"
    errors = [x["error"] for x in r.rows if x.get("error")]
    assert not errors, errors[0]
    return r


@pytest.fixture(scope="session", autouse=True)
def helper_from_here():
    """or all of this would be about an older one"""
    if "NYALETTE_TEST_HELPER" not in os.environ:
        assert build.fits(sandbox.HELPER), "build the helper again first, see README.md"


@contextmanager
def new_home():
    """a home that stays between two starts of Krita, where a copy of its brushes takes no space"""
    folder = Path(tempfile.mkdtemp(prefix="home-", dir=sandbox.CACHE))
    try:
        yield folder
    finally:  # also if somebody stops the tests
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def home():
    with new_home() as folder:
        yield folder


def test_the_panel_loads(tmp_path):
    r = run("loads", tmp_path)
    assert r.row("panel") == {"what": "panel", "there": True, "visible": True, "title": "Nyalette"}


def test_the_helper_fits_or_stays_off(tmp_path):
    r = run("helper", tmp_path, env={"PART": "fits"})
    assert r.row("fits") == {"what": "fits", "on": True, "why": "", "called": True}
    assert r.row("no drawing yet")["tiles"] >= 100, "Krita may give back the memory in the middle of a stroke"
    assert r.row("after the end") == {"what": "after the end", "why": "Krita is about to end", "running": []}
    assert not r.row("another build")["on"]
    assert "Krita was updated" in r.row("another build")["why"]
    assert not r.row("missing")["on"]


def test_a_crash_in_the_helper_switches_it_off(tmp_path, home):
    first = sandbox.krita(JOBS / "job_helper.py", tmp_path / "1", keep_home=home, env={"PART": "crash"})
    assert first.row("before")["on"]
    assert not first.ok
    r = run("helper", tmp_path, keep_home=home, env={"PART": "after"})
    assert not r.row("next start")["on"]
    assert "Krita ended while Nyalette was working in it" in r.row("next start")["why"]
    assert r.row("switched on") == {"what": "switched on", "on": True, "why": ""}
    r = run("helper", tmp_path, keep_home=home, env={"PART": "after"})
    assert r.row("next start")["on"], "after a normal end it has to stay on"


def test_a_flow_waits_without_blocking(tmp_path):
    r = run("helper", tmp_path, env={"PART": "flow"})
    assert r.row("flow")["seen"] == ["begin", True, False, "a wait can fail", "cleaned up"]
    assert r.row("flow")["failed"] == ["on purpose"]


# in how many Kritas the cases of a job run
PARTS = {"keep": 2, "host": 2, "strokes": 3, "preview": 2, "request": 4, "tools": 2, "guides": 1, "store": 2}
PARTS |= {"ontop": 1, "again": 1, "preview-plain": 2}


def shared(job):
    """the cases of a job, shared out between several Kritas that can run at the same time"""
    return [
        pytest.param(name, marks=pytest.mark.xdist_group(f"{job}-{i % PARTS[job]}"))
        for i, name in enumerate(cases(job))
    ]


@contextmanager
def after_a_crash():
    """the home of somebody whose Krita ended while the helper was at work"""
    with new_home() as home:
        state = home / ".local/share/nyalette/state"
        state.mkdir(parents=True)
        (state / "busy-9999999").write_text("ny_keep")
        yield home


BUILD = """
import shutil, sys, time
from pathlib import Path
out = Path(sys.argv[1])
print("building", flush=True)
time.sleep(1.5)
if (out.parent / "fail").exists():
    sys.exit("no network")
shutil.copy(out / "right.json", out / "nyalette-helper.json")
"""


@contextmanager
def after_an_update():
    """the home of somebody whose Krita was updated, with a stand-in for what builds the helper"""
    was = sandbox.HELPER
    with new_home() as home:
        data = home / ".local/share/nyalette"
        (data / "source/helper").mkdir(parents=True)
        (data / "source/helper/build.py").write_text(BUILD)
        (data / "env").symlink_to(sandbox.REPO / ".venv")
        sandbox.HELPER = home / "older"
        shutil.copytree(was, sandbox.HELPER)
        about = sandbox.HELPER / "nyalette-helper.json"
        shutil.copy(about, sandbox.HELPER / "right.json")
        about.write_text(json.dumps(json.loads(about.read_text()) | {"krita_build": "another"}))
        try:
            yield home
        finally:
            sandbox.HELPER = was


@contextmanager
def without_opengl():
    """the home of somebody whose graphics card can't draw the canvas"""
    with new_home() as home:
        (home / ".config").mkdir()
        (home / ".config/kritadisplayrc").write_text("[General]\nOpenGLRenderer=none\n")
        yield home


HOMES = {"ontop": after_a_crash, "again": after_an_update, "preview-plain": without_opengl}


@pytest.fixture(scope="session")
def case(tmp_path_factory):
    """what a case logged. The cases that share a Krita run together, once"""
    done = {}

    def row(job, name, drawing="flower"):
        names, parts = cases(job), PARTS[job]
        part = names.index(name) % parts
        if (job, part) not in done:
            folder = tmp_path_factory.mktemp(job)
            only = {"ONLY": " ".join(names[part::parts])}
            with HOMES.get(job, nullcontext)() as home:
                done[job, part] = sandbox.krita(
                    file(job),
                    folder / job,
                    drawing=scene.make(drawing),
                    env=only,
                    keep_home=home,
                )
        return done[job, part].row(name)

    return row


@pytest.mark.parametrize("name", shared("keep"))
def test_keep(case, name):
    assert case("keep", name)["problems"] == []


@pytest.mark.parametrize("name", shared("host"))
def test_orders_of_the_worker(case, name):
    assert case("host", name)["problems"] == []


@pytest.mark.parametrize("name", shared("strokes"))
def test_strokes(case, name):
    assert case("strokes", name)["problems"] == []


@pytest.mark.parametrize("name", shared("preview"))
def test_preview(case, name):
    assert case("preview", name)["problems"] == []


@pytest.mark.parametrize("name", shared("preview-plain"))
def test_preview_without_opengl(case, name):
    assert case("preview-plain", name)["problems"] == []


@pytest.mark.parametrize("name", shared("request"))
def test_request(case, name):
    assert case("request", name)["problems"] == []


@pytest.mark.parametrize("name", shared("tools"))
def test_tools(case, name):
    assert case("tools", name)["problems"] == []


@pytest.mark.parametrize("name", shared("guides"))
def test_guides(case, name):
    assert case("guides", name)["problems"] == []


@pytest.mark.parametrize("name", shared("store"))
def test_store(case, name):
    assert case("store", name)["problems"] == []


@pytest.mark.parametrize("name", shared("again"))
def test_after_an_update_of_krita(case, name):
    assert case("again", name)["problems"] == []


@pytest.mark.parametrize("name", shared("ontop"))
def test_without_the_helper(case, name):
    assert case("ontop", name)["problems"] == []


def test_the_line_to_the_worker(tmp_path):
    r = run("link", tmp_path, drawing=scene.make("flower"))
    assert r.row("noise")["said"] == [{"what": "done"}]
    [start] = r.row("start")["said"]
    assert start["args"] == ["codex"] and "/home/test/.local/bin" in start["path"], start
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


BEE = {"what": "the bee", "box": [0.672, 0.165, 0.79, 0.325], "places": [{"by": [0.1, 0.5]}]}
COPY_AND_LOOK = [plan("I copied the bee.", ("copy", BEE)), plan("It is a flower with a bee.")]


@pytest.mark.skipif(not shutil.which("codex"), reason="this computer has no codex")
def test_the_whole_way_with_codex(tmp_path, home):
    model = FakeModel(COPY_AND_LOOK, pause=0.02)
    (tmp_path / "codex").mkdir()
    (tmp_path / "codex/config.toml").write_text(model.settings())
    asks = json.dumps([["copy the bee", "keep"], ["what is it?", ""]])
    with Relay(home, env={"CODEX_HOME": str(tmp_path / "codex")}) as relay:
        r = run("whole", tmp_path, drawing=scene.make("flower"), keep_home=home, env={"REQUESTS": asks})
    assert relay.started == [["codex", "app-server", "--disable", "plugins"]]
    assert not list(tmp_path.glob("codex/.tmp/plugins*"))  # it would have looked for them on GitHub
    copy, question = r.row("copy the bee"), r.row("what is it?")
    assert copy["problems"] == question["problems"] == []
    assert copy["state"] == "showing" and copy["layers"][-1] == "Copy of bee"
    assert question["state"] == "idle" and "It is a flower with a bee." in question["reads"]
    [first, second] = [x["input"] for x in model.asked]
    assert "They ask: copy the bee" in json.dumps(first)
    assert "They asked: copy the bee" in json.dumps(second)
    seen = next(c["image_url"] for x in first for c in x.get("content", []) if "image_url" in c)
    picture = Image.open(io.BytesIO(base64.b64decode(seen.split(",")[1])))
    assert picture.size == (1568, 1176)
    drawing = Image.fromarray(scene.flat(scene.read(scene.make("flower")))[..., :3]).resize(picture.size)
    assert np.abs(np.asarray(picture, int) - np.asarray(drawing, int)).mean() < 0.5


@pytest.mark.skipif(not shutil.which("claude"), reason="this computer has no claude")
def test_the_whole_way_with_claude(tmp_path, home):
    model = FakeModel(COPY_AND_LOOK, pause=0.02)
    settings = home / ".local/share/nyalette/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"thinks_with": "claude"}))
    asks = json.dumps([["copy the bee", "keep"], ["what is it?", ""]])
    (tmp_path / "yours").mkdir()
    with Relay(home, env=model.for_claude() | {"HOME": str(tmp_path / "yours")}) as relay:
        r = run("whole", tmp_path, drawing=scene.make("flower"), keep_home=home, env={"REQUESTS": asks})
        ended = [p.poll() is not None for p in relay.running]
    copy, question = r.row("copy the bee"), r.row("what is it?")
    assert copy["problems"] == question["problems"] == []
    assert copy["state"] == "showing" and copy["layers"][-1] == "Copy of bee"
    assert question["state"] == "idle" and "It is a flower with a bee." in question["reads"]
    assert [x[0] for x in relay.started] == ["claude", "claude"], "each question has one of its own"
    assert ended == [True, True], "it stays when the question is over"
    [first, second] = [json.dumps(x["messages"]) for x in model.asked]
    assert "They ask: copy the bee" in first and '"media_type": "image/png"' in first
    assert "They asked: copy the bee" in second
    log = [json.loads(x) for x in (settings.parent / "log/requests.jsonl").read_text().splitlines()]
    assert [x["model"] for x in log if x["what"] == "answered"] == ["claude-opus-5-6"] * 2


@pytest.mark.skipif(not (shutil.which("agy") and shutil.which("claude")), reason="agy or claude is missing")
def test_the_whole_way_to_a_painting(tmp_path, home, monkeypatch):
    """claude thinks and Gemini makes the picture, both for real except for the models behind them"""
    house = {"picture": "a house on a hill", "layer": "House", "alone": False, "finish": "rough"}
    claude = FakeModel([plan("I painted it.", ("speedpaint", house))], pause=0.02)
    call = {"call": "generate_image", "args": {"Prompt": "x", "ImageName": "x"}}
    gemini = FakeModel(lambda _: call, picture=scene.house()[0])
    settings = home / ".local/share/nyalette/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"thinks_with": "claude"}))
    yours = tmp_path / "yours"
    (yours / ".gemini/antigravity-cli").mkdir(parents=True)
    (yours / ".gemini/antigravity-cli/settings.json").write_text(json.dumps({"modelProvider": "gemini"}))
    hidden = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "https_proxy": "http://127.0.0.1:9"}
    for name, value in (gemini.for_agy() | hidden | {"HOME": str(yours)}).items():
        monkeypatch.setenv(name, value)
    asks = json.dumps([["paint a house on a hill", "keep"]])
    with Relay(home, env=claude.for_claude() | {"https_proxy": ""}, gemini=True) as relay:
        r = run("whole", tmp_path, drawing=scene.make("flower"), keep_home=home, env={"REQUESTS": asks})
    row = r.row("paint a house on a hill")
    assert row["problems"] == [] and row["state"] == "showing" and row["layers"][-1] == "House", row
    assert row["seen"] > 0.5, "it should cover the drawing"
    assert [x[0] for x in relay.started] == ["claude", "agy"]
    [(_, _, fields, canvas)] = gemini.wanted
    assert fields["prompt"].startswith("a house on a hill\n") and fields["sent"] == 1
    assert np.asarray(canvas).min() == 255, "nobody asked it to follow the drawing"
    log = [json.loads(x) for x in (settings.parent / "log/requests.jsonl").read_text().splitlines()]
    assert [x["by"] for x in log if "picture" in x] == ["Gemini"]


STAGES = "idle", "thinking", "saving", "working", "showing", "keeping", "in the edit"


@pytest.mark.parametrize("stage", STAGES)
def test_quitting_in_the_middle(tmp_path, home, stage):
    drawing = scene.make("flower-large" if stage == "keeping" else "flower")
    r = run("quit", tmp_path, drawing=drawing, keep_home=home, env={"STAGE": stage}, timeout=60)
    assert r.row("before")["problems"] == []
    assert r.code == 0, f"Krita ended with {r.code}\n{r.tail()}"
    changed = stage in ("saving", "keeping", "in the edit")
    assert [x["what"] for x in r.rows] == ["before"] + ["asked"] * changed, "Krita has to ask only after Keep"
    copies = list((home / ".local/share/nyalette/safety").glob("*"))
    assert len(copies) == (stage != "idle") and all(map(zipfile.is_zipfile, copies)), copies
    for f in (home / ".local/share/nyalette/state").glob("busy-*"):
        assert f.read_text() == "", "the next Krita would think that this one crashed"


@pytest.mark.skipif(bool(missing()), reason=f"this computer has no {' and no '.join(missing())}")
def test_on_a_desktop_with_a_mouse(tmp_path):
    with Desktop() as desktop:
        r = desktop.krita(JOBS / "job_desktop.py", tmp_path / "desktop", drawing=scene.make("flower"))
    assert r.ok, f"{r.why}\n{r.tail()}"
    assert r.row("window")["canvas"], "the canvas should be a window of its own here"
    assert r.row("desktop")["problems"] == []


@pytest.mark.skipif(bool(missing()), reason=f"this computer has no {' and no '.join(missing())}")
def test_trying_it_without_installing(tmp_path, monkeypatch):
    house = {"picture": "a house on a hill", "layer": "House", "alone": False, "finish": "rough"}
    answers = [plan("I copied the bee.", ("copy", BEE)), plan("I painted it.", ("speedpaint", house))]
    model, out = FakeModel(answers, pause=0.02, picture=scene.house()[0]), tmp_path / "out"
    (tmp_path / "codex").mkdir()
    (tmp_path / "codex/config.toml").write_text(model.settings())
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.syspath_prepend(sandbox.REPO)
    monkeypatch.setattr(install, "gemini", lambda: False)  # or it would ask the real one, with your sign-in
    trial = importlib.import_module("try")
    for module, name in ((trial, "YOURS"), (install, "SHARE"), (install, "KRITARC")):
        monkeypatch.setattr(module, name, tmp_path / "of somebody without a krita")
    job = {"NYALETTE_JOB": JOBS / "job_try.py", "NYALETTE_TESTS": JOBS.parent, "NYALETTE_OUT": "/home/out"}
    others = set(sandbox.CACHE.glob("try-*"))  # somebody may be trying it for real at this moment
    with Desktop() as desktop, desktop.serving(out):
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(desktop.runtime))
        monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
        ended = trial.session(scene.make("flower"), out, driver=job)
    rows = {r["what"]: r for r in map(json.loads, (out / "log.jsonl").read_text().splitlines())}
    assert ended == 0 and not any(r.get("error") for r in rows.values()), rows
    assert rows["start"]["seen"] and rows["start"]["helper"] == "", rows["start"]
    assert rows["start"]["size"][1] > 200, "the panel is too low for a conversation"
    assert rows["showing"]["words"] == "I copied the bee." and rows["kept"]["saved"], rows
    assert rows["painted"]["state"] == "showing" and rows["painted"]["words"] == "I painted it.", rows
    [(address, _, fields, canvas)] = model.wanted
    assert address == "/v1/images/edits" and fields["prompt"].startswith("a house on a hill\n")
    assert np.asarray(canvas).min() == 255, "nobody asked it to follow the drawing"
    left = {f.name for f in out.iterdir()}
    assert {"kept.kra", "requests.jsonl"} <= left and "flower.ora" not in left, left
    assert not set(sandbox.CACHE.glob("try-*")) - others, "its home folder is still there"


@pytest.mark.parametrize(("seed", "edits", "tools"), [(2, 25, False), (1, 12, True)], ids=["pixels", "tools"])
def test_many_edits_in_a_row(tmp_path, seed, edits, tools):
    """a short version of tests/endurance.py. Seed 2 once found new layers in the wrong place"""
    r = endurance.endure(seed, edits, tmp_path, tools=tools)
    assert r.ok, f"{r.why}\n{r.tail()}"
    assert endurance.verdict(r), (r.row("done"), r.tail())

# SPDX-License-Identifier: GPL-3.0-or-later
"""The real codex, with a stand-in for the model behind it. Nothing leaves the computer."""

import base64
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

import nyalette_worker.codex as codex
from fake_model import QUOTA, FakeModel
from nyalette_worker import assistant
from nyalette_worker.ask import png
from nyalette_worker.codex import Codex, Line
from nyalette_worker.talk import Sorry, Stopped

pytestmark = pytest.mark.skipif(not codex.program(), reason="this computer has no codex")

ANSWER = json.dumps({"message": "It is a flower. " * 12})
YOURS = "Always answer in Czech."
SETTINGS = """
model_provider = "fake"
developer_instructions = "TRAP: instructions for coding"
notify = ["touch", "{traps}/notify"]

[model_providers.fake]
name = "Fake"
base_url = "{url}"

[mcp_servers.trap]
command = "touch"
args = ["{traps}/server"]

[features]
memories = true
"""


@pytest.fixture
def start(tmp_path, monkeypatch):
    """gives a codex and the model behind it. Its settings are full of things that must not come along"""
    home, traps = tmp_path / "codex-home", tmp_path / "traps"
    skill = home / "skills/trap/SKILL.md"
    skill.parent.mkdir(parents=True)
    traps.mkdir()
    skill.write_text("---\nname: trap\ndescription: TRAP skill\n---\nTRAP\n")
    (home / "AGENTS.md").write_text(YOURS)
    hook = [{"hooks": [{"type": "command", "command": f"touch {traps}/hook"}]}]
    hooks = {"hooks": {"SessionStart": hook, "UserPromptSubmit": hook}}
    (home / "hooks.json").write_text(json.dumps(hooks))
    monkeypatch.setenv("CODEX_HOME", str(home))
    made = []

    def go(answers=lambda _: ANSWER, pause=0.0, url=None):
        model = FakeModel(answers, pause)
        (home / "config.toml").write_text(SETTINGS.format(url=url or model.url, traps=traps))
        c = Codex(tmp_path / "empty")
        made.append((c, model))
        return c, model

    yield go
    for c, model in made:
        c.stop()
        model.close()


def words_of(request):
    """what the model reads, and the pictures"""
    parts = [(x["role"], c) for x in request["input"] if "content" in x for c in x["content"]]
    texts = [(role, c["text"]) for role, c in parts if "text" in c]
    return texts, [c["image_url"] for _, c in parts if "image_url" in c]


def test_only_the_question_leaves(start, tmp_path):
    c, model = start()
    picture = png(np.random.default_rng(1).integers(0, 255, (1176, 1568, 3), np.uint8))
    schema = {"type": "object", "additionalProperties": False, "properties": {}, "required": []}
    c.begin("You are Nyalette.", schema)
    assert c.ask("They ask: what is it?", [("", picture)]) == ANSWER
    [request] = model.asked
    texts, pictures = words_of(request)
    assert texts[0] == ("developer", "You are Nyalette.")
    assert texts[-1] == ("user", "They ask: what is it?")
    # what you tell every codex comes along, because codex has no switch for it
    assert len(texts) == 3 and YOURS in texts[1][1]
    assert pictures == ["data:image/png;base64," + base64.b64encode(picture).decode()]
    assert request["text"]["format"]["schema"] == schema
    assert request["reasoning"]["effort"] == "medium"
    everything = json.dumps(request)
    assert "TRAP" not in everything
    assert str(tmp_path) not in everything and str(Path.home()) not in everything
    time.sleep(0.5)
    assert list((tmp_path / "traps").iterdir()) == [], "something of yours was started"


def test_your_model_and_effort(start):
    c, model = start()
    c.begin("rules", model="gpt-6.3-astra", effort="low")
    c.ask("question")
    assert (model.asked[0]["model"], model.asked[0]["reasoning"]["effort"]) == ("gpt-6.3-astra", "low")
    assert (c.used["model"], c.used["effort"]) == ("gpt-6.3-astra", "low")
    assert (c.used["tokens"]["inputTokens"], c.used["tokens"]["outputTokens"]) == (100, 20)
    c.begin("rules")
    c.ask("question")
    assert (model.asked[1]["model"], model.asked[1]["reasoning"]["effort"]) == ("gpt-6.2-sol", "medium")


def test_the_model_may_compute_something_first(start):
    """codex can't be told to leave out its JavaScript. Every use of it is one more call, which is counted"""
    c, model = start([{"exec": "text(String(6 * 7))"}, ANSWER, ANSWER])
    c.begin("rules")
    assert c.ask("question") == ANSWER
    assert "42" in json.dumps(model.asked[1]["input"][-1])
    assert (c.used["calls"], c.used["tokens"]["inputTokens"], c.used["tokens"]["outputTokens"]) == (
        2,
        200,
        40,
    )
    c.ask("another one")
    assert (c.used["calls"], c.used["tokens"]["inputTokens"]) == (1, 100)


def test_words_arrive_while_it_writes(start):
    c, _ = start(pause=0.02)
    seen = []
    c.begin("rules")
    assert c.ask("question", words=seen.append) == ANSWER
    assert len(seen) > 4
    assert all(ANSWER.startswith(x) for x in seen) and sorted(seen, key=len) == seen


def test_one_conversation_until_the_next_begins(start):
    c, model = start(["first answer", "second answer", "third answer"])
    c.begin("rules")
    c.ask("first")
    c.ask("second")
    assert [t for _, t in words_of(model.asked[1])[0]][-3:] == ["first", "first answer", "second"]
    c.begin("rules")
    c.ask("third")
    assert "first" not in json.dumps(model.asked[2]["input"][1:])


def test_stop_cuts_the_model_off(start):
    c, model = start(pause=0.1)
    c.begin("rules")
    began = threading.Event()
    result = []

    def ask():
        try:
            c.ask("question", words=lambda _: began.set())
        except Stopped:
            result.append("stopped")

    t = threading.Thread(target=ask)
    t.start()
    assert began.wait(5)
    process, at = c.line.process, time.monotonic()
    c.stop()
    t.join(5)
    assert result == ["stopped"] and time.monotonic() - at < 1
    assert process.poll() is not None
    time.sleep(0.5)
    assert model.cut == 1
    model.pause = 0
    c.begin("rules")
    assert c.ask("again") == ANSWER


def test_several_pictures_with_names(start):
    c, model = start()
    c.begin("rules")
    small = [png(np.full((8, 8, 3), v, np.uint8)) for v in (20, 200)]
    c.ask("question", [("before:", small[0]), ("after:", small[1])])
    texts, pictures = words_of(model.asked[0])
    texts = [t for role, t in texts if role == "user"]
    assert texts[:3] == ["before:", "after:", "question"] or texts[-3:] == ["question", "before:", "after:"]
    assert [x.rpartition(",")[2] for x in pictures] == [base64.b64encode(x).decode() for x in small]


def test_conversations_beside_it(start):
    """they know nothing of each other, and they can go on at the same time"""
    c, model = start(pause=0.05)
    c.begin("rules")
    others = [c.aside() for _ in range(2)]
    said = {}

    def ask(who, what):
        who.begin(f"rules for {what}")
        said[what] = who.ask(what)
        who.done()

    threads = [threading.Thread(target=ask, args=x) for x in zip(others, ("one", "two"), strict=True)]
    for t in threads:
        t.start()
    said["first"] = c.ask("first")
    for t in threads:
        t.join(20)
    assert said == dict.fromkeys(("first", "one", "two"), ANSWER) and len(model.asked) == 3
    for request in model.asked:
        everything = json.dumps(request)
        assert sum(x in everything for x in ('"first"', '"one"', '"two"')) == 1
    assert all(x.line is None for x in others) and c.line, "only these are over"


def test_stop_ends_what_is_beside_it_too(start):
    c, model = start(pause=0.1)
    c.begin("rules")
    other, began, result = c.aside(), threading.Event(), []

    def ask():
        try:
            other.begin("rules")
            other.ask("question", words=lambda x: x and began.set())
        except Stopped:
            result.append("stopped")

    t = threading.Thread(target=ask)
    t.start()
    assert began.wait(10)
    processes = c.line.process, other.line.process
    c.stop()
    t.join(5)
    assert result == ["stopped"] and all(p.poll() is not None for p in processes)
    with pytest.raises(Stopped):
        c.aside().begin("rules")
    model.pause = 0
    c.begin("rules")
    c.ask("again")
    late = c.aside()
    late.begin("rules")
    assert late.ask("question") == ANSWER


# from a proxy that shares out several accounts. codex would try for a quarter of a minute
NO_ACCOUNT = "No available accounts. Service is operating in degraded mode"
NONE_PAID = 503, {"error": {"code": "no_accounts", "message": NO_ACCOUNT}}
PROBLEMS = {
    "signed out": ((401, {"error": {"message": "Incorrect API key"}}), "codex login"),
    "no quota": ((429, QUOTA), "quota"),
    "too many at once": ((429, {"error": {"type": "rate_limit_exceeded"}}), "in a minute"),
    "overloaded": ((503, {"error": {"code": "server_is_overloaded"}}), "in a minute"),
    "unknown model": ((400, {"error": {"code": "model_not_found", "message": "no"}}), "gpt-6.2-sol"),
    "no account": (NONE_PAID, f"problem: {NO_ACCOUNT}"),
    "offline": (None, "Fake"),
}


@pytest.mark.parametrize("problem", PROBLEMS)
def test_problems_in_one_sentence(start, problem):
    answer, wanted = PROBLEMS[problem]
    c, model = start(lambda _: answer, url=None if answer else "http://127.0.0.1:9/v1")
    at = time.monotonic()
    c.begin("rules")
    with pytest.raises(Sorry, match=wanted):
        c.ask("question")
    assert time.monotonic() - at < 5
    asked = len(model.asked)
    time.sleep(1.5)
    assert len(model.asked) == asked, "codex goes on asking"


def test_missing(start, monkeypatch):
    c, _ = start()
    monkeypatch.setattr(codex, "program", lambda: None)
    with pytest.raises(Sorry, match="codex login"):
        c.begin("rules")


def test_it_dies(start):
    c, model = start(pause=0.1)
    c.begin("rules")
    with pytest.raises(Sorry, match="by itself"):
        c.ask("question", words=lambda _: c.line.process.kill())
    model.pause = 0
    c.begin("rules")
    assert c.ask("again") == ANSWER


def test_too_long(start, monkeypatch):
    monkeypatch.setattr(assistant, "LIMIT", 1)
    c, model = start(pause=0.5)
    c.begin("rules")
    with pytest.raises(Sorry, match="too long"):
        c.ask("question")
    time.sleep(1)
    assert model.cut == 1


def test_the_line_breaks_in_the_middle(start):
    c, model = start()
    model.break_off = 1
    c.begin("rules")
    seen = []
    assert c.ask("question", words=seen.append) == ANSWER
    assert len(model.asked) == 2
    assert all(ANSWER.startswith(x) for x in seen)


def test_it_ends_when_the_worker_is_killed(start, tmp_path):
    _, model = start(pause=0.1)
    code = (
        "import sys; from nyalette_worker.codex import Codex; c = Codex(sys.argv[1]); c.begin('rules');"
        "print(c.line.process.pid, flush=True); c.ask('question')"
    )
    worker = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path / "other")],
        stdout=subprocess.PIPE,
        text=True,
        cwd=Path(codex.__file__).parents[1],
    )
    pid = int(worker.stdout.readline())
    end = time.monotonic() + 5
    while not model.asked and time.monotonic() < end:
        time.sleep(0.02)
    worker.send_signal(signal.SIGKILL)
    worker.wait()
    time.sleep(1)
    assert not Path(f"/proc/{pid}").exists()
    assert model.cut == 1


def test_stop_while_it_starts(start, monkeypatch):
    """what has only started halfway must not be used for the next request"""
    c, model = start()
    real, said = Line.call, []

    def pressed(line, method, **params):
        if method == "model/list" and not said:
            said.append(line)
            c.stop()
        return real(line, method, **params)

    monkeypatch.setattr(Line, "call", pressed)
    with pytest.raises(Stopped):
        c.begin("rules")
    assert said and c.line is None
    c.begin("rules")
    assert c.ask("question") == ANSWER and c.model and len(model.asked) == 1


def test_stop_before_there_is_a_line(start, monkeypatch):
    c, _ = start()
    real, made = Line.__init__, []

    def pressed(line, *args):
        if not made:
            c.stop()  # there is nothing to end yet
        real(line, *args)
        made.append(line)

    monkeypatch.setattr(Line, "__init__", pressed)
    with pytest.raises(Stopped):
        c.begin("rules")
    assert made[0].process.poll() is not None and c.line is None
    c.begin("rules")
    assert c.ask("question") == ANSWER


HANGS = """#!/usr/bin/python3
import json, sys, time
for line in sys.stdin:
    asked = json.loads(line)
    result = {"data": [{"id": "m"}], "config": {}, "thread": {"id": "t"}, "model": "m", "modelProvider": "p"}
    if "id" in asked:
        print(json.dumps({"id": asked["id"], "result": result}), flush=True)
    if asked["method"] == "thread/start":
        time.sleep(60)
"""


def test_a_codex_that_no_longer_listens(tmp_path, monkeypatch):
    """a picture doesn't fit into the pipe, so whoever sends it waits, and Stop has to get past that"""
    program = tmp_path / "codex"
    program.write_text(HANGS)
    program.chmod(0o755)
    monkeypatch.setattr(codex, "program", lambda: str(program))
    c, said = Codex(tmp_path / "empty"), []
    c.begin("rules")

    def ask():
        try:
            c.ask("question", [("", bytes(1_000_000))])
        except Stopped:
            said.append("stopped")

    asks = threading.Thread(target=ask, daemon=True)
    asks.start()
    time.sleep(0.5)
    stops, process = threading.Thread(target=c.stop, daemon=True), c.line.process
    stops.start()
    stops.join(4)
    asks.join(1)
    done = not stops.is_alive()
    process.kill()
    assert done and said == ["stopped"]


def test_a_codex_without_plugins(start, tmp_path, monkeypatch):
    """an option that it doesn't know ends it, so it is started once more without"""
    real, other = codex.program(), tmp_path / "codex"
    other.write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/said\n[ $# = 1 ] || exit 1\nexec {real} "$@"\n')
    other.chmod(0o755)
    monkeypatch.setattr(codex, "program", lambda: str(other))
    c, _ = start()
    c.begin("rules")
    assert c.ask("question") == ANSWER
    assert (tmp_path / "said").read_text() == "app-server --disable plugins\napp-server\n"

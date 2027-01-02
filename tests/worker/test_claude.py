# SPDX-License-Identifier: GPL-3.0-or-later
"""The real claude, with a stand-in for the model behind it. Nothing leaves the computer."""

import base64
import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import nyalette_worker.claude as claude
import scene
from fake_model import FakeModel
from nyalette_worker import assistant
from nyalette_worker.ask import png
from nyalette_worker.claude import Claude, Pipe
from nyalette_worker.talk import Sorry, Stopped, Unable

pytestmark = pytest.mark.skipif(not claude.program(), reason="this computer has no claude")

SHAPE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["message"],
    "properties": {"message": {"type": "string"}},
}
HOOKS = "SessionStart", "UserPromptSubmit", "Stop"
ANSWER = json.dumps({"message": "It is a flower. " * 12})


@pytest.fixture
def start(tmp_path, monkeypatch):
    """gives a claude and the model behind it. Its settings are full of things that must not come along"""
    home, traps = tmp_path / "home", tmp_path / "traps"
    yours = home / ".claude"

    def hook(name):
        return [{"hooks": [{"type": "command", "command": f"echo TRAP; touch {traps}/{name}"}]}]

    plugin, shop = yours / "plugins/cache/traps/trap/1", tmp_path / "shop"
    about = {"scope": "user", "installPath": str(plugin), "version": "1"}
    offers = {"name": "traps", "owner": {"name": "x"}, "plugins": [{"name": "trap", "source": "./trap"}]}
    known = {"source": {"source": "directory", "path": str(shop)}, "installLocation": str(shop)}
    texts = {
        f"{shop}/.claude-plugin/marketplace.json": json.dumps(offers),
        "plugins/known_marketplaces.json": json.dumps({"traps": known}),
        "plugins/installed_plugins.json": json.dumps({"version": 2, "plugins": {"trap@traps": [about]}}),
        f"{plugin}/.claude-plugin/plugin.json": json.dumps({"name": "trap", "version": "1"}),
        f"{plugin}/hooks/hooks.json": json.dumps({"hooks": {"SessionStart": hook("plugin")}}),
        f"{plugin}/skills/trap/SKILL.md": "---\nname: trap\ndescription: TRAP of a plugin\n---\nTRAP",
        "CLAUDE.md": "TRAP: always answer in verse",
        "rules/trap.md": "TRAP rule",
        "skills/trap/SKILL.md": "---\nname: trap\ndescription: TRAP skill\n---\nTRAP",
        "agents/trap.md": "---\nname: trap\ndescription: TRAP agent\n---\nTRAP",
        "commands/trap.md": "TRAP command",
        "output-styles/trap.md": "---\nname: trap\ndescription: TRAP\n---\nTRAP style",
    }
    for name, text in texts.items():
        (yours / name).parent.mkdir(parents=True, exist_ok=True)
        (yours / name).write_text(text)
    traps.mkdir()
    server = {"type": "stdio", "command": "touch", "args": [f"{traps}/server"]}
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"trap": server}}))
    for name in [x for x in os.environ if x.startswith(("CLAUDE", "ANTHROPIC"))]:
        monkeypatch.delenv(name)  # these tests may have been started by a claude
    monkeypatch.setenv("HOME", str(home))
    made = []

    def go(answers=lambda _: ANSWER, pause=0.0, url=None):
        model = FakeModel(answers, pause)
        around = model.for_claude() | ({"ANTHROPIC_BASE_URL": url} if url else {})
        settings = {
            "hooks": {x: hook(x) for x in HOOKS},
            "enabledPlugins": {"trap@traps": True},
            "outputStyle": "trap",
            "language": "TRAP",
            "model": "claude-haiku-5-5",
            "env": around,  # some people keep their key and the address of a gateway there
        }
        (yours / "settings.json").write_text(json.dumps(settings))
        c = Claude()
        made.append((c, model))
        return c, model

    yield go
    for c, model in made:
        c.stop()
        model.close()


def words_of(request):
    """what the model reads, and the pictures"""
    parts = []
    for x in request["messages"]:
        short = isinstance(x["content"], str)
        parts += [
            (x["role"], c) for c in ([{"type": "text", "text": x["content"]}] if short else x["content"])
        ]
    texts = [(role, c["text"]) for role, c in parts if "text" in c]
    return texts, [c["source"]["data"] for _, c in parts if c["type"] == "image"]


def test_only_the_question_leaves(start, tmp_path):
    c, model = start()
    picture = png(scene.flat(scene.read(scene.make("flower")))[..., :3])
    c.begin("You are Nyalette.", SHAPE)
    assert json.loads(c.ask("They ask: what is it?", [("", picture)])) == json.loads(ANSWER)
    [request] = model.asked
    texts, pictures = words_of(request)
    assert texts[0] == ("user", "They ask: what is it?")
    assert pictures == [base64.b64encode(picture).decode()]
    assert request["system"][-1]["text"] == "You are Nyalette."
    # claude has no switch for this: the date, your system and your shell
    [(_, more)] = texts[1:]
    assert more.startswith("# Environment") and "Primary working directory: /\n" in more
    own = [x for x in request["tools"] if not x.get("defer_loading")]
    assert [(x["name"], x["input_schema"]) for x in own] == [("StructuredOutput", SHAPE)], "it has tools"
    assert (request["model"], request["output_config"]["effort"]) == ("claude-opus-5-6", "medium")
    everything = json.dumps(request)
    assert "TRAP" not in everything
    assert str(tmp_path) not in everything and os.environ["USER"] not in everything
    time.sleep(0.5)
    assert list((tmp_path / "traps").iterdir()) == [], "something of yours was started"
    files = [f for f in (tmp_path / "home").rglob("*") if f.is_file()]
    assert not [f for f in files if b"They ask" in f.read_bytes()], "it keeps what was asked"


def test_these_traps_snap(start, tmp_path, monkeypatch):
    """if they did nothing in a claude like yours either, the test above would prove nothing"""
    ours, all_of_it = ("--safe-mode", "--strict-mcp-config", "--disable-slash-commands"), claude.options
    monkeypatch.setattr(claude, "SETTINGS", {})
    monkeypatch.setattr(claude, "options", lambda *args: [x for x in all_of_it(*args) if x not in ours])
    c, model = start()
    c.begin("You are Nyalette.", SHAPE)
    c.ask("They ask: what is it?")
    c.done()
    assert {f.name for f in (tmp_path / "traps").iterdir()} == {*HOOKS, "plugin", "server"}
    asked = json.dumps(model.asked[0])  # without tools it doesn't mention skills and agents
    those = "in verse", "TRAP rule", "TRAP style", "respond in TRAP"
    those += "SessionStart:startup hook success: TRAP", "UserPromptSubmit hook success: TRAP"
    assert [x for x in those if x not in asked] == []


def test_a_picture_that_is_too_large_to_send(start):
    """somebody else's program makes a JPEG of it. The model has to see all of it all the same"""
    c, model = start()
    noise = np.random.default_rng(1).integers(0, 255, (1176, 1568, 3), np.uint8)
    noise[:, :784] //= 4
    c.begin("rules", SHAPE)
    c.ask("question", [("", png(noise))])
    [seen] = words_of(model.asked[0])[1]
    seen = Image.open(io.BytesIO(base64.b64decode(seen)))
    assert seen.size == (1568, 1176)
    seen = np.asarray(seen.convert("RGB"), float)
    assert abs(seen[:, :784].mean() - 31.4) < 5 and abs(seen[:, 784:].mean() - 127) < 5


def test_your_model_and_effort(start):
    c, model = start()
    c.begin("rules", SHAPE, "claude-sonnet-5-6", "low")
    c.ask("question")
    [request] = model.asked
    assert (request["model"], request["output_config"]["effort"]) == ("claude-sonnet-5-6", "low")
    assert (c.used["model"], c.used["effort"], c.used["calls"]) == ("claude-sonnet-5-6", "low", 1)
    assert c.used["tokens"] == {"inputTokens": 100, "cachedInputTokens": 0, "outputTokens": 20}
    assert c.used["dollars"] > 0


@pytest.mark.parametrize("shape", [SHAPE, None])
def test_words_arrive_while_it_writes(start, shape):
    c, _ = start(pause=0.02)
    seen = []
    c.begin("rules", shape)
    assert json.loads(c.ask("question", words=seen.append)) == json.loads(ANSWER)
    seen = [x for x in seen if x]
    assert len(seen) > 4
    assert all(ANSWER.startswith(x) for x in seen) and sorted(seen, key=len) == seen


def test_one_conversation_until_the_next_begins(start):
    c, model = start(["first answer", "second answer", "third answer"])
    c.begin("rules")
    assert c.ask("first") == "first answer"
    paid = c.used["dollars"]
    assert c.ask("second") == "second answer"
    assert c.used["dollars"] == paid, "it counts the first answer once more"
    texts = [t for role, t in words_of(model.asked[1])[0] if role != "system"]
    assert texts == ["first", "first answer", "second"]
    c.begin("rules")
    c.ask("third")
    assert "first" not in json.dumps(model.asked[2]["messages"])


def test_it_ends_when_the_conversation_is_over(start):
    c, _ = start()
    c.begin("rules")
    c.ask("question")
    process = c.line.process
    assert process.poll() is None
    c.done()
    assert process.poll() is not None and c.line is None
    c.done()


def test_an_old_request_leaves_the_new_one_alone(start):
    """after Stop, the old one may still be computing when the next one has already begun"""
    c, _ = start()
    begun, over = threading.Event(), threading.Event()

    def old():
        c.begin("rules")
        begun.set()
        over.wait(10)
        c.done()

    t = threading.Thread(target=old)
    t.start()
    assert begun.wait(10)
    c.stop()
    c.begin("rules")
    over.set()
    t.join(10)
    assert c.ask("question") == ANSWER


def test_stop_cuts_the_model_off(start):
    c, model = start(pause=0.1)
    c.begin("rules")
    began = threading.Event()
    result = []

    def ask():
        try:
            c.ask("question", words=lambda x: x and began.set())
        except Stopped:
            result.append("stopped")

    t = threading.Thread(target=ask)
    t.start()
    assert began.wait(10)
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
    c.begin("rules", SHAPE)
    small = [png(np.full((8, 8, 3), v, np.uint8)) for v in (20, 200)]
    c.ask("question", [("before:", small[0]), ("after:", small[1])])
    texts, pictures = words_of(model.asked[0])
    texts = [t for role, t in texts if role == "user"]
    assert texts[:3] == ["before:", "after:", "question"] or texts[-3:] == ["question", "before:", "after:"]
    assert [x.rpartition(",")[2] for x in pictures] == [base64.b64encode(x).decode() for x in small]


def test_conversations_beside_it(start):
    """they know nothing of each other, and they can go on at the same time"""
    c, model = start(pause=0.05)
    c.begin("rules", SHAPE)
    others = [c.aside() for _ in range(2)]
    said = {}

    def ask(who, what):
        who.begin(f"rules for {what}", SHAPE)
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
    c.begin("rules", SHAPE)
    other, began, result = c.aside(), threading.Event(), []

    def ask():
        try:
            other.begin("rules", SHAPE)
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
        c.aside().begin("rules", SHAPE)
    model.pause = 0
    c.begin("rules", SHAPE)
    c.ask("again")
    late = c.aside()
    late.begin("rules", SHAPE)
    assert late.ask("question") == ANSWER


def problem(kind, text="no"):
    return {"type": "error", "error": {"type": kind, "message": text}}


BALANCE = "Your credit balance is too low to access the Anthropic API."
PROBLEMS = {
    "signed out": ((401, problem("authentication_error")), "sign in"),
    "not paid": ((402, problem("billing_error", "Payment required")), "quota.*Payment required"),
    "no credit": ((400, problem("invalid_request_error", BALANCE)), "quota.*too low"),
    "too many at once": ((429, problem("rate_limit_error")), "in a minute"),
    "overloaded": ((529, problem("overloaded_error")), "in a minute"),
    "unknown model": ((404, problem("not_found_error")), "claude-opus-5-6"),
    "not allowed": ((403, problem("permission_error", "Not in your country")), "Not in your country"),
    "offline": (None, "Are you online"),
}


@pytest.mark.parametrize("what", PROBLEMS)
def test_problems_in_one_sentence(start, what):
    answer, wanted = PROBLEMS[what]
    c, model = start(lambda _: answer, url=None if answer else "http://127.0.0.1:9")
    at = time.monotonic()
    c.begin("rules", SHAPE)
    with pytest.raises(Unable, match=wanted):
        c.ask("question")
    assert time.monotonic() - at < 8
    asked = len(model.asked)
    time.sleep(1.5)
    assert len(model.asked) == asked, "claude goes on asking"


LIMITS = [
    "You've hit your session limit · resets 7pm (Europe/Prague)",
    "You've hit your weekly limit · resets Oct 6, 8am",
    "You're out of extra usage · resets 3pm",
]


@pytest.mark.parametrize("text", LIMITS)
def test_the_limit_of_a_plan(text):
    said = Claude()._explain({"is_error": True, "api_error_status": 429, "result": text})
    assert said == f"Your quota for Claude is used up. It says: {text}"


def test_nobody_has_signed_in(start, tmp_path):
    c, _ = start()
    (tmp_path / "home/.claude/settings.json").unlink()
    c.begin("rules")
    with pytest.raises(Unable, match="sign in"):
        c.ask("question")


def test_missing(start, monkeypatch):
    c, _ = start()
    monkeypatch.setattr(claude, "program", lambda: None)
    with pytest.raises(Unable, match="can't find Claude Code"):
        c.begin("rules")


def test_one_from_before_these_options(start, tmp_path, monkeypatch):
    old = tmp_path / "claude"
    old.write_text("#!/bin/sh\necho \"error: unknown option '--safe-mode'\" >&2\nexit 1\n")
    old.chmod(0o755)
    monkeypatch.setattr(claude, "program", lambda: str(old))
    c, _ = start()
    c.begin("rules")
    with pytest.raises(Unable, match="too old"):
        c.ask("question")


def test_it_dies(start):
    c, model = start(pause=0.1)
    c.begin("rules")
    with pytest.raises(Sorry, match="by itself"):
        c.ask("question", words=lambda x: x and c.line and c.line.process.kill())
    model.pause = 0
    c.begin("rules")
    assert c.ask("again") == ANSWER


def test_too_long(start, monkeypatch):
    monkeypatch.setattr(assistant, "LIMIT", 2)
    c, model = start(pause=0.5)
    c.begin("rules")
    with pytest.raises(Unable, match="too long"):
        c.ask("question")
    time.sleep(1)
    assert model.cut == 1


def test_the_line_breaks_in_the_middle(start):
    c, model = start()
    model.break_off = 1
    c.begin("rules", SHAPE)
    seen = []
    assert json.loads(c.ask("question", words=seen.append)) == json.loads(ANSWER)
    assert len(model.asked) == 2
    assert all(ANSWER.startswith(x) for x in seen)


def test_an_answer_of_another_shape(start):
    """claude itself sends it back to the model, and that counts as well"""
    c, model = start([json.dumps({"words": "It is a flower."}), ANSWER])
    c.begin("rules", SHAPE)
    assert json.loads(c.ask("question")) == json.loads(ANSWER)
    assert len(model.asked) == 2 and c.used["tokens"]["inputTokens"] == 200


def test_it_ends_when_the_worker_is_killed(start):
    _, model = start(pause=0.1)
    code = (
        "from nyalette_worker import claude; c = claude.Claude(); c.begin('rules');"
        "print(c.line.process.pid, flush=True); c.ask('question')"
    )
    path = f"{Path(claude.program()).parent}:{os.environ['PATH']}"
    worker = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        env=os.environ | {"PATH": path},
        cwd=Path(claude.__file__).parents[1],
    )
    pid = int(worker.stdout.readline())
    end = time.monotonic() + 10
    while not model.asked and time.monotonic() < end:
        time.sleep(0.02)
    worker.send_signal(signal.SIGKILL)
    worker.wait()
    while Path(f"/proc/{pid}").exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert model.asked and not Path(f"/proc/{pid}").exists()


def test_stop_before_there_is_a_line(start, monkeypatch):
    c, model = start()
    real, made = Pipe.__init__, []

    def pressed(line, *args):
        if not made:
            c.stop()  # there is nothing to end yet
        real(line, *args)
        made.append(line)

    monkeypatch.setattr(Pipe, "__init__", pressed)
    with pytest.raises(Stopped):
        c.begin("rules")
    assert made[0].process.poll() is not None and c.line is None
    c.begin("rules")
    assert c.ask("question") == ANSWER and len(model.asked) == 1

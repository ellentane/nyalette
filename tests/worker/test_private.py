# SPDX-License-Identifier: GPL-3.0-or-later
"""What the programs that Nyalette is made of would tell others about you."""

import json
import os
import subprocess
import sys

import pytest

from nobody import reached
from nyalette_worker import claude, codex, gemini, models

LOAD = "from nyalette_worker import models; models.start('depth-anything-v2-small', 'model_fp16.onnx')"
ASK_CODEX = """
import os, sys, time
from pathlib import Path
from fake_model import FakeModel
from nyalette_worker.codex import Codex
model = FakeModel(["It is a flower."])
Path(os.environ["CODEX_HOME"], "config.toml").write_text(model.settings())
c = Codex(sys.argv[1])
c.begin("rules")
assert c.ask("what is it?") == "It is a flower."
time.sleep(2)
c.stop()
"""
ASK_CLAUDE = """
import os, time
from fake_model import FakeModel
from nyalette_worker.claude import Claude
model = FakeModel(["It is a flower."])
os.environ |= model.for_claude()
c = Claude()
c.begin("rules")
assert c.ask("what is it?") == "It is a flower."
time.sleep(2)
c.stop()
"""

ASK_GEMINI = """
import os, sys, threading, time
from fake_model import FakeModel
from nyalette_worker.gemini import Gemini
from nyalette_worker.pictures import png
from PIL import Image
model = FakeModel(lambda _: {"call": "generate_image", "args": {"Prompt": "x", "ImageName": "x"}})
os.environ |= model.for_agy()
g = Gemini(sys.argv[1])
assert g.make("a red boat", (3, 2), png(Image.new("RGB", (300, 200))), threading.Event())
g.tidying.wait()
"""
# where agy looks for a newer one, and where it says how it is used
OWN = {"antigravity-cli-auto-updater-974169037036.us-central1.run.app", "play.googleapis.com"}


def alone(home, **more):
    """the environment of somebody who hasn't switched anything off"""
    own = "ORT_", "XDG_", "CODEX_", "CLAUDE", "ANTHROPIC_", "GEMINI_", "GOOGLE_", "DBUS_"
    env = {k: v for k, v in os.environ.items() if not k.startswith(own)}
    return env | {"HOME": str(home), "PYTHONPATH": os.pathsep.join(sys.path)} | more


def test_onnxruntime_reports_nothing(tmp_path):
    """as it comes, it tells Microsoft where its Python lies, so your name, and what computer you have. The
    number that it gives your computer for that lands in the home folder, before anything is sent"""
    env = alone(tmp_path, NYALETTE_MODELS=str(models.folder()))
    subprocess.run([sys.executable, "-c", LOAD], env=env, check=True)
    assert [str(f) for f in tmp_path.rglob("*")] == []


def test_whoever_is_asked_for_is_written_down(tmp_path):
    ask = "import socket; print(socket.getaddrinfo('example.org', 443))"
    assert reached([sys.executable, "-c", ask], alone(tmp_path), wait=0) == {"example.org"}


@pytest.mark.skipif(not codex.program(), reason="this computer has no codex")
def test_codex_reaches_only_the_model(tmp_path):
    home = tmp_path / "codex"
    home.mkdir()
    env = alone(tmp_path, CODEX_HOME=str(home))
    assert reached([sys.executable, "-c", ASK_CODEX, str(tmp_path / "in")], env, wait=0) == set()


@pytest.mark.skipif(not claude.program(), reason="this computer has no claude")
def test_claude_reaches_only_the_model(tmp_path):
    assert reached([sys.executable, "-c", ASK_CLAUDE], alone(tmp_path), wait=0) == set()


@pytest.mark.skipif(not gemini.program(), reason="this computer has no agy")
def test_agy_reaches_only_google(tmp_path):
    """it does these two whenever you use it, and Nyalette can't switch them off. docs/safety.md says so"""
    settings = tmp_path / ".gemini/antigravity-cli/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"modelProvider": "gemini"}))
    assert reached([sys.executable, "-c", ASK_GEMINI, str(tmp_path / "in")], alone(tmp_path), wait=2) <= OWN
    left = [f for f in tmp_path.rglob("*") if f.is_file() and b"red boat" in f.read_bytes()]
    assert left == []

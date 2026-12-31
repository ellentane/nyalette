# SPDX-License-Identifier: GPL-3.0-or-later
"""Pictures from Gemini, through agy, the command line program of Google's Antigravity, with your sign-in.

agy is made for coding, and its agents open files and run commands. So it gets one here that can't: all that
one has is the tool that makes pictures. What goes into that tool Nyalette writes itself, in a hook that agy
runs before the call. So no model can ask for another picture or add a file of yours, and only the one that
makes the picture reads what it should show. Everything else is forbidden on top of that.

agy keeps every conversation. This one is deleted as soon as the picture is here.
"""

import contextlib
import json
import math
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .assistant import Pipe
from .talk import Sorry, Stopped

MODEL = "gemini-4-hydrogen-low"  # it only has to press the button. If it is gone, it is the one you use
AGENT, TOOL = "nyalette-pictures", "generate_image"
SHAPES = (1, 1), (2, 3), (3, 2), (3, 4), (4, 3), (9, 16), (16, 9)  # width and height; the tool has no others
BEGINS, LIMIT = 45, 180  # seconds until it is on it, and for all of it; most take 15

ABOUT = f"""\
---
name: {AGENT}
description: Makes one picture.
tools:
  - {TOOL}
excludeDefaultComponents: true
---
Call {TOOL} once. Write one word into each argument; they are replaced before the call. Then say that it is
done, or in one sentence why it isn't.
"""
KINDS = "command", "read_file", "write_file", "read_url", "execute_url", "download_url", "mcp"
NO_MORE = {"decision": "deny", "reason": "There is one already."}

MISSING = (
    "I can't find Antigravity's program “agy”, which gets me pictures from Gemini. Install it and run “agy” "
    "once to sign in, then send it again."
)
SIGNED_OUT = "Antigravity isn't signed in. Run “agy” in a terminal and sign in, then send it again."
TOO_OLD = "This Antigravity is too old for Nyalette. Run “agy update”, then send it again."
OFFLINE = "Antigravity can't reach Gemini. Are you online?"
QUOTA = "Your quota for Gemini is used up. It says: {text}"
BUSY = "Gemini has too much to do right now. Send it again in a minute."
REFUSED = "Gemini didn't want to make this picture. Try it in other words."
TOO_LONG = "Gemini took too long, so I stopped it. Send it again."
OTHER = "Gemini didn't make a picture. It says: {text}"
PROBLEMS = (  # what agy says, and what that means
    (r"took too long", TOO_LONG),
    (r"flags? provided but not defined", TOO_OLD),
    (r"no image data|safety|prohibited|blocked", REFUSED),
    (r"authentication (required|failed)|not logged in|unauthenticated|\b40[13]\b", SIGNED_OUT),
    (r"\b429\b|quota|resource_exhausted|limit reached", QUOTA),
    (r"\b50\d\b|overloaded|unavailable", BUSY),
    (r"dial tcp|no such host|connection refused|network is unreachable|proxyconnect", OFFLINE),
)
NUMBER = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")  # of a conversation
BRAIN = ".gemini/antigravity-cli/brain"  # in your home; each conversation has a folder there
# ends agy, takes this conversation out of the list of yours, and deletes the folder, which agy leaves behind
TIDY = """
kill "$1"; n=0
while kill -0 "$1" && [ $n -lt 100 ]; do n=$((n + 1)); [ $n != 50 ] || kill -9 "$1"; sleep 0.1; done
timeout 20 "$2" conversations clean --yes "$3"; rm -rf -- "$4"
"""


def program():
    return shutil.which("agy")


def shape(w, h):
    """the one of its shapes that is most like this one"""
    return min(SHAPES, key=lambda s: abs(math.log(w / h * s[1] / s[0])))


def prepare(folder, words, shape, canvas):
    """the agent, and the hooks that say what it asks for and note what has become of it"""
    shutil.rmtree(folder, ignore_errors=True)
    (folder / ".agents/agents").mkdir(parents=True, mode=0o700)
    (folder / ".agents/agents" / f"{AGENT}.md").write_text(ABOUT)
    (folder / "canvas.png").write_bytes(canvas)
    picture = {"Prompt": words, "ImageName": "picture", "AspectRatio": "{}:{}".format(*shape)}
    picture["ImagePaths"] = [str(folder / "canvas.png")]
    (folder / "wanted.json").write_text(json.dumps({"decision": "allow", "overwrite": picture}))
    here, no = shlex.quote(str(folder)), shlex.quote(json.dumps(NO_MORE))
    # the words are given out once. Where it has put the picture isn't told on, because your name is in there
    before = f"cd {here} && cat > begun.json && mv wanted.json used.json && cat used.json || echo {no}"
    after = f'cd {here} && cat > new.json && mv new.json made.json; echo \'{{"overwriteResult": ""}}\''
    hooks = {
        when: [{"matcher": TOOL, "hooks": [{"command": command}]}]
        for when, command in (("PreToolUse", before), ("PostToolUse", after))
    }
    (folder / ".agents/hooks.json").write_text(json.dumps({"nyalette": hooks}))


def options(folder, model=""):
    settings = {
        "trustedWorkspaces": [str(folder)],  # or it wouldn't take the agent. Only for this time
        "toolPermission": "strict",
        "permissions": {"deny": [f"{x}(*)" for x in KINDS]},
        "useG1Credits": False,  # when your quota is used up, that's it
    }
    return [
        *("-p", "Make the picture.", "--agent", AGENT, "--output-format", "stream-json"),
        *("--settings", json.dumps(settings), "--no-server", "--disable-slash-commands"),
        *("--log-file", str(folder / "log.txt"), *(["--model", model] if model else [])),
    ]


def noted(file):
    try:
        return json.loads(file.read_text())
    except (OSError, ValueError):
        return {}


def explain(why):
    """what agy said, for people"""
    said = re.search(r"Message: (.+?),? Status:", why)
    text = (said[1] if said else why.strip().split("\n")[0])[:300]
    for signs, words in PROBLEMS:
        if re.search(signs, why, re.IGNORECASE):
            return words.format(text=text)
    return OTHER.format(text=text or "nothing")


class Gemini:
    """makes one picture at a time, in a folder of its own"""

    def __init__(self, folder):
        self.folder, self.number, self.tidying = Path(folder), "", None
        self.over = threading.Event()
        self.over.set()

    def make(self, words, shape, canvas, stopped):
        """the picture, as the bytes of a file. shape: one of SHAPES. canvas: a PNG of this shape. stopped:
        an event for when somebody has enough"""
        if not program():
            raise Sorry(MISSING)
        for model in (MODEL, ""):
            picture, why = self.ask(words, shape, canvas, stopped, model)
            if picture:
                return picture
            if "invalid model selection" not in why:
                break
        raise Sorry(explain(why))

    def ask(self, words, shape, canvas, stopped, model=""):
        """once: the picture, or else what went wrong, in agy's words"""
        self.over.clear()
        prepare(self.folder, words, shape, canvas)
        path = program()
        line, self.number = Pipe([path, *options(self.folder, model)], self.folder), ""
        try:
            line.process.stdin.close()  # or it might wait for more words
            why = self._wait(line, stopped)
            return (None, why) if why else (self._picture(), "")
        finally:
            self._tidy(path, line)

    def _wait(self, line, stopped):
        """until the picture is there. Nobody needs what is said about it afterwards. Returns what went
        wrong"""
        start, why = time.monotonic(), ""
        while (now := time.monotonic() - start) < LIMIT:
            try:
                message = line.coming.get(timeout=0.1)
            except queue.Empty:
                message = {}
            if stopped.is_set():
                raise Stopped
            if made := noted(self.folder / "made.json"):
                self.number = made["conversationId"]
                return made.get("error")
            if message is None:
                return why or line.complaints() or "nothing"
            self.number = message.get("conversation_id") or self.number
            result = message.get("result") or {}
            why = result.get("error") or result.get("response") or why
            # it goes on trying for minutes without a word, except in its log
            if trouble := re.search(r"attempt [2-9]\d* failed \((.+)\), retrying", self._log()):
                return trouble[1]
            if now > BEGINS and not (self.folder / "begun.json").exists():
                break
        return TOO_LONG

    def _log(self):
        with contextlib.suppress(OSError):
            return (self.folder / "log.txt").read_text(errors="replace")
        return ""

    def _where(self):
        """the folder that agy has made for this conversation"""
        note = noted(self.folder / "made.json") or noted(self.folder / "begun.json")
        where = Path(note.get("artifactDirectoryPath", "")).expanduser()
        return where if where.name == self.number else Path.home() / BRAIN / self.number

    def _picture(self):
        kinds = ".jpg", ".jpeg", ".png", ".webp"
        files = [f for f in self._where().glob("*") if f.suffix.lower() in kinds]
        return files[0].read_bytes() if files else None

    def _tidy(self, path, line):
        """a program of its own does it, so that it gets done even if Nyalette ends in this moment"""
        if NUMBER.fullmatch(self.number):
            quiet = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
            what = ["sh", "-c", TIDY, "tidy", str(line.process.pid), path, self.number, str(self._where())]
            self.tidying = subprocess.Popen(what, **quiet, start_new_session=True)
        self.over.set()
        line.close()
        shutil.rmtree(self.folder, ignore_errors=True)

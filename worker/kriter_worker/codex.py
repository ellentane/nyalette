# SPDX-License-Identifier: GPL-3.0-or-later
"""The model, reached through codex. One codex stays open and answers whatever this Krita asks.

It uses your sign-in, your provider and your speed. What else you have set up for coding stays out: shell,
web, MCP servers, hooks, plugins, apps, skills. Only ~/.codex/AGENTS.md comes along, because codex has no
switch for it. A picture travels inside the message, so that no name of a file leaves the computer.
"""

import base64
import contextlib
import itertools
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .talk import Sorry, Stopped

TESTED = "gpt-6.2-sol"  # the model that was tried on the 22 requests. Without it, codex takes its own default
EFFORT = "medium"
LIMIT = 240  # seconds for one answer; the longest one that was any good took 57

# Krita may know fewer folders than your terminal
PLACES = ("~/.local/bin", "~/.codex/packages/standalone/current/bin", "~/.npm-global/bin", "~/.bun/bin")

NOT_NEEDED = {
    "web_search": "disabled",
    "notify": [],
    "project_doc_max_bytes": 0,
    "include_environment_context": False,
    "include_permissions_instructions": False,
    "include_apps_instructions": False,
    "include_collaboration_mode_instructions": False,
    "skills": {"include_instructions": False},
    "agents": {"enabled": False},
    # codex skips names that it doesn't know
    "features": dict.fromkeys(
        (
            "apps",
            "browser_use",
            "computer_use",
            "deferred_tool_world_state",
            "goals",
            "hooks",
            "image_generation",
            "memories",
            "multi_agent",
            "plugins",
            "shell_snapshot",
            "shell_tool",
            "skill_mcp_dependency_install",
            "sleep_tool",
            "tool_suggest",
            "unified_exec",
            "view_image",
        ),
        False,
    ),
}

MISSING = "Kriter thinks with Codex, and I can't find it. Install it, run “codex login”, then send it again."
SIGNED_OUT = "Codex isn't signed in. Run “codex login” in a terminal, then send it again."
QUOTA = "Your quota for Codex is used up. It says: {text}"
BUSY = "The model has too much to do right now. Send it again in a minute."
OFFLINE = "Codex can't reach {provider}, where its model is. Are you online?"
NO_MODEL = "Codex can't use the model {model} with your account."
TOO_LONG = "The model took too long, so I stopped it. Try a smaller step."
DIED = "Codex ended by itself. Send it again to start over."
SILENT = "Codex doesn't answer. Send it again to start over."
OTHER = "Codex had a problem: {text}"


def program():
    more = os.pathsep.join(map(os.path.expanduser, PLACES))
    return shutil.which("codex") or shutil.which("codex", path=more)


class Line:
    """the pipe to one running codex, with one JSON message per line in both directions"""

    def __init__(self, path, folder, options=()):
        Path(folder).mkdir(parents=True, exist_ok=True)
        ours = ("PYTHONPATH", "KRITER_FOLDER")
        self.process = subprocess.Popen(
            [path, "app-server", *options],
            cwd=folder,
            env={k: v for k, v in os.environ.items() if k not in ours},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        self.coming = queue.Queue()
        self.numbers = itertools.count(1)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            with contextlib.suppress(ValueError):
                self.coming.put(json.loads(line))
        self.coming.put(None)

    def send(self, **message):
        # if codex is gone, the end of what it says tells
        with contextlib.suppress(OSError, ValueError):
            self.process.stdin.write(json.dumps(message).encode() + b"\n")
            self.process.stdin.flush()

    def call(self, method, **params):
        number = next(self.numbers)
        self.send(id=number, method=method, params=params)
        return number

    def close(self):
        """codex ends when nobody can say anything to it any more, also in the middle of an answer"""
        end = threading.Timer(1, self.process.kill)  # if it hangs, even closing the pipe can take forever
        end.start()
        with contextlib.suppress(OSError):
            self.process.stdin.close()
        self.process.wait()
        end.cancel()


class Codex:
    def __init__(self, folder):
        """folder: an empty one for codex to be in"""
        self.folder, self.offered = folder, []
        self.line = self.thread = None
        self.model = self.effort = self.provider = ""
        self.settings = {}  # what stands in codex's config.toml
        self.calls, self.tokens = 0, {}  # for the last answer
        self.opening = threading.Lock()
        self.stopped = threading.Event()

    def open(self):
        """starts codex if none is running. That takes a third of a second"""
        with self.opening:
            if self.line:
                return self.line
            path = program()
            if not path:
                raise Sorry(MISSING)
            try:
                try:
                    line = self._start(path, "--disable", "plugins")  # it would look for new ones on GitHub
                except Sorry:  # a codex that has no plugins doesn't start with this option
                    line = self._start(path)
                self.offered = [x["id"] for x in self._call(line, "model/list", includeHidden=True)["data"]]
                self.settings = self._call(line, "config/read", includeLayers=False)["config"]
            except BaseException:
                self._end(self.line)  # the next request must not go on with half a start
                raise
            return line

    def _start(self, path, *options):
        line = self.line = Line(path, self.folder, options)
        about = {"name": "kriter", "title": "Kriter", "version": "0"}
        self._call(line, "initialize", clientInfo=about, capabilities={"experimentalApi": True})
        line.send(method="initialized")
        return line

    def begin(self, rules, model="", effort=""):
        """a new conversation, in which nothing of an earlier one is known"""
        self.stopped.clear()
        line = self.open()
        self.model = model or (TESTED if TESTED in self.offered else "")
        self.effort = effort or EFFORT
        servers = {name: {"enabled": False} for name in self.settings.get("mcp_servers") or {}}
        conversation = self._call(
            line,
            "thread/start",
            ephemeral=True,  # codex keeps nothing of it on the disk
            model=self.model or None,
            baseInstructions=rules,
            developerInstructions="",
            sandbox="read-only",
            approvalPolicy="never",
            config={**NOT_NEEDED, "mcp_servers": servers},
        )
        self.thread = conversation["thread"]["id"]
        self.model = conversation["model"]
        name = conversation["modelProvider"]
        self.provider = ((self.settings.get("model_providers") or {}).get(name) or {}).get("name") or name

    def ask(self, text, picture=None, schema=None, words=None):
        """the answer as text. picture: a PNG. words(so far) is called while the model writes"""
        line = self.line
        said = [{"type": "text", "text": text}]
        if picture:
            data = base64.b64encode(picture).decode()
            said.append({"type": "image", "url": f"data:image/png;base64,{data}"})
        try:
            if not line:
                raise Stopped
            self.calls, self.tokens = 0, {}
            question = line.call(
                "turn/start", threadId=self.thread, input=said, effort=self.effort, outputSchema=schema
            )
            return self._listen(line, question, words or (lambda _: None))
        except BaseException:
            self._end(line)  # or it goes on trying, and spending, where nobody sees it
            raise

    @property
    def used(self):
        """for the log"""
        return {"model": self.model, "effort": self.effort, "calls": self.calls, "tokens": self.tokens}

    def stop(self):
        """ends whatever is going on, from any thread. The next conversation starts a new codex"""
        self.stopped.set()
        self._end(self.line)

    def _end(self, line):
        if line:
            if self.line is line:
                self.line = None
            line.close()

    def _hear(self, line):
        """the next message, or {} if there is none for a moment"""
        try:
            message = line.coming.get(timeout=0.25)
        except queue.Empty:
            message = {}
        if self.stopped.is_set():
            raise Stopped
        if message is None:
            self._end(line)
            raise Sorry(DIED)
        if "method" in message and "id" in message:  # it asks us for something, like a permission
            line.send(id=message["id"], error={"code": -32601, "message": "not available"})
        return message

    def _call(self, line, method, **params):
        number, end = line.call(method, **params), time.monotonic() + 20
        while time.monotonic() < end:
            message = self._hear(line)
            if message.get("id") == number and "method" not in message:
                if "error" in message:
                    self._end(line)
                    raise Sorry(OTHER.format(text=message["error"].get("message", method)))
                return message["result"]
        self._end(line)
        raise Sorry(SILENT)

    def _listen(self, line, question, words):
        end, answer, item = time.monotonic() + LIMIT, "", ""
        while time.monotonic() < end:
            message = self._hear(line)
            what, details = message.get("method"), message.get("params", {})
            if what == "item/agentMessage/delta":
                if details["itemId"] != item:  # it starts over, after a remark or a broken connection
                    item, answer = details["itemId"], ""
                answer += details["delta"]
                words(answer)
            elif what == "item/completed" and details["item"]["type"] == "agentMessage":
                answer = details["item"]["text"]
            elif what == "thread/tokenUsage/updated":
                self.calls += 1  # there are more if the model has something computed before it answers
                for kind, n in details["tokenUsage"]["last"].items():
                    self.tokens[kind] = self.tokens.get(kind, 0) + n
            elif what == "error" and details["willRetry"]:
                if why := self._hopeless(details["error"]):
                    raise Sorry(why)
            elif what == "turn/completed":
                if error := details["turn"].get("error"):
                    raise Sorry(self._explain(error))
                return answer
            elif message.get("id") == question and "error" in message:
                raise Sorry(OTHER.format(text=message["error"].get("message", "")))
        raise Sorry(TOO_LONG)

    def _hopeless(self, error):
        """codex would try again, for ten seconds or forever. Is there any point?"""
        _, status = kind(error)
        if status in (401, 403):
            return SIGNED_OUT
        if "network" in error.get("message", ""):  # by now it has tried for three seconds
            return OFFLINE.format(provider=self.provider)
        return ""

    def _explain(self, error):
        name, status = kind(error)
        text = error.get("message", "")[:300]
        if name == "unauthorized" or status in (401, 403):
            return SIGNED_OUT
        if name in ("serverOverloaded", "internalServerError", "rateLimitExceeded") or status == 429:
            return BUSY
        if name.endswith("LimitExceeded"):
            return QUOTA.format(text=text)
        if name == "modelNotFound":
            return NO_MODEL.format(model=self.model)
        if name in ("httpConnectionFailed", "responseStreamConnectionFailed", "responseStreamDisconnected"):
            return OFFLINE.format(provider=self.provider)
        return OTHER.format(text=text)


def kind(error):
    """what kind of problem codex has, and the number that the server gave it, if any"""
    about = error.get("codexErrorInfo") or ""
    if isinstance(about, str):
        return about, None
    name = next(iter(about), "")
    return name, (about.get(name) or {}).get("httpStatusCode")

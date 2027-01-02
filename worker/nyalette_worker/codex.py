# SPDX-License-Identifier: GPL-3.0-or-later
"""The model, reached through codex. One codex stays open and answers whatever this Krita asks.

It uses your sign-in, your provider and your speed. What else you have set up for coding stays out: shell,
web, MCP servers, hooks, plugins, apps, skills. Only ~/.codex/AGENTS.md comes along, because codex has no
switch for it. A picture travels inside the message, so that no name of a file leaves the computer.
"""

import base64
import itertools
import shutil
import threading
import time
from pathlib import Path

from . import assistant
from .assistant import BUSY, EFFORT, NO_MODEL, OTHER, QUOTA, TOO_LONG, Assistant
from .talk import Stopped, Unable

TESTED = "gpt-6.2-sol"  # the model that was tried on the 22 requests. Without it, codex takes its own default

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

MISSING = (
    "I can't find Codex. Install it and run “codex login”, or install Claude Code and run “claude” once. "
    "Then send it again."
)
SIGNED_OUT = "Codex isn't signed in. Run “codex login” in a terminal, then send it again."
OFFLINE = "Codex can't reach {provider}, where its model is. Are you online?"
SILENT = "Codex doesn't answer. Send it again to start over."


def program():
    return shutil.which("codex")


class Line(assistant.Line):
    """codex ends when nobody can say anything to it any more, also in the middle of an answer"""

    def __init__(self, path, folder, options=()):
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.numbers = itertools.count(1)
        super().__init__([path, "app-server", *options], folder)

    def call(self, method, **params):
        number = next(self.numbers)
        self.send(id=number, method=method, params=params)
        return number


class Codex(Assistant):
    name, setting = "Codex", "model"

    def __init__(self, folder):
        """folder: an empty one for codex to be in"""
        super().__init__()
        self.folder, self.offered = folder, []
        self.thread = self.shape = None
        self.provider = ""
        self.opening = threading.Lock()

    def open(self):
        """starts codex if none is running. That takes a third of a second"""
        with self.opening:
            if self.line:
                return self.line
            path = program()
            if not path:
                raise Unable(MISSING)
            try:
                try:
                    line = self._start(path, "--disable", "plugins")  # it would look for new ones on GitHub
                except Unable:  # a codex that has no plugins doesn't start with this option
                    line = self._start(path)
                self.offered = [x["id"] for x in self._call(line, "model/list", includeHidden=True)["data"]]
                self.settings = self._call(line, "config/read", includeLayers=False)["config"]
            except BaseException:
                self._end(self.line)  # the next request must not go on with half a start
                raise
            return line

    def _start(self, path, *options):
        line = self.line = Line(path, self.folder, options)
        about = {"name": "nyalette", "title": "Nyalette", "version": "0"}
        self._call(line, "initialize", clientInfo=about, capabilities={"experimentalApi": True})
        line.send(method="initialized")
        return line

    def begin(self, rules, shape=None, model="", effort=""):
        self._anew()
        line = self.open()
        self.model = model or (TESTED if TESTED in self.offered else "")
        self.effort, self.shape = effort or EFFORT, shape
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

    def _another(self):
        return Codex(self.folder)

    def ask(self, text, pictures=(), words=None):
        """the answer as text"""
        line, said = self.line, [{"type": "text", "text": text}]
        for shows, png in pictures:
            data = base64.b64encode(png).decode()
            said += [{"type": "text", "text": shows}] if shows else []
            said.append({"type": "image", "url": f"data:image/png;base64,{data}"})
        try:
            if not line:
                raise Stopped
            self.calls, self.tokens = 0, {}
            question = line.call(
                "turn/start", threadId=self.thread, input=said, effort=self.effort, outputSchema=self.shape
            )
            return self._listen(line, question, words or (lambda _: None))
        except BaseException:
            self._end(line)  # or it goes on trying, and spending, where nobody sees it
            raise

    def _hear(self, line):
        message = super()._hear(line)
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
                    raise Unable(OTHER.format(name=self.name, text=message["error"].get("message", method)))
                return message["result"]
        self._end(line)
        raise Unable(SILENT)

    def _listen(self, line, question, words):
        end, answer, item = time.monotonic() + assistant.LIMIT, "", ""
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
                    raise Unable(why)
            elif what == "turn/completed":
                if error := details["turn"].get("error"):
                    raise Unable(self._explain(error))
                return answer
            elif message.get("id") == question and "error" in message:
                raise Unable(OTHER.format(name=self.name, text=message["error"].get("message", "")))
        raise Unable(TOO_LONG)

    def _hopeless(self, error):
        """codex would try again, for ten seconds or forever. Is there any point?"""
        _, status = kind(error)
        if status in (401, 403):
            return SIGNED_OUT
        if "network" in error.get("message", ""):  # by now it has tried for three seconds
            return OFFLINE.format(provider=self.provider)
        said = error.get("additionalDetails") or ""
        if (at := said.find("No available accounts")) >= 0:  # a proxy that has several, and none is paid
            return OTHER.format(name=self.name, text=said[at:][:300])
        return ""

    def _explain(self, error):
        name, status = kind(error)
        text = error.get("message", "")[:300]
        if name == "unauthorized" or status in (401, 403):
            return SIGNED_OUT
        if name in ("serverOverloaded", "internalServerError", "rateLimitExceeded") or status == 429:
            return BUSY
        if name.endswith("LimitExceeded"):
            return QUOTA.format(name=self.name, text=text)
        if name == "modelNotFound":
            return NO_MODEL.format(name=self.name, model=self.model)
        if name in ("httpConnectionFailed", "responseStreamConnectionFailed", "responseStreamDisconnected"):
            return OFFLINE.format(provider=self.provider)
        return OTHER.format(name=self.name, text=text)


def kind(error):
    """what kind of problem codex has, and the number that the server gave it, if any"""
    about = error.get("codexErrorInfo") or ""
    if isinstance(about, str):
        return about, None
    name = next(iter(about), "")
    return name, (about.get(name) or {}).get("httpStatusCode")

# SPDX-License-Identifier: GPL-3.0-or-later
"""The model, reached through Claude Code. Every conversation has a claude of its own, because it only takes
the rules and the shape of the answer when it starts. That takes half a second.

It uses your sign-in. What else you have set up for coding stays out: hooks, plugins, skills, agents, MCP
servers, CLAUDE.md. It has no tools either, so it can't open a file or run anything. A picture travels inside
the message, so that no name of a file leaves the computer. Only the date, the name of your system and of
your shell come along, because claude has no switch for that.
"""

import base64
import json
import re
import shutil
import sys
import tempfile
import threading
import time

from . import assistant
from .assistant import BUSY, EFFORT, NO_MODEL, OTHER, QUOTA, TOO_LONG, Assistant, Line
from .talk import Stopped, Unable

TESTED = "claude-opus-5-6"  # the model that was tried on the 22 requests
FOLDER = "/"  # it says where it is, and any other folder could have your name in it

SETTINGS = {"language": "", "outputStyle": "default"}  # the only ones of yours that would still have a say
QUIET = {  # it asks nobody but the model, and doesn't try for minutes when that has no use
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_MAX_RETRIES": "2",
}

MISSING = "I can't find Claude Code. Install it and run “claude” once to sign in, then send it again."
SIGNED_OUT = "Claude Code isn't signed in. Run “claude” in a terminal and sign in, then send it again."
OFFLINE = "Claude Code can't reach its model. Are you online?"
TOO_OLD = "This Claude Code is too old for Kriter. Run “claude update”, then send it again."


def program():
    return shutil.which("claude")


def options(rules, shape, model, effort):
    """everything of yours stays out, and it says each word as soon as it has it"""
    return [
        *("-p", "--input-format", "stream-json", "--output-format", "stream-json"),
        *("--verbose", "--include-partial-messages", "--no-session-persistence"),
        *("--safe-mode", "--strict-mcp-config", "--disable-slash-commands", "--tools", ""),
        *("--settings", json.dumps(SETTINGS), "--model", model, "--effort", effort),
        *("--system-prompt", rules),
        *(["--json-schema", json.dumps(shape)] if shape else []),
    ]


class Pipe(Line):
    def __init__(self, command, folder, env):
        self.errors = tempfile.TemporaryFile()  # noqa: SIM115
        super().__init__(command, folder, env, self.errors)

    def complaints(self):
        """what it has said beside the messages"""
        self.errors.seek(0)
        return self.errors.read(2000).decode(errors="replace").strip()

    def hang_up(self):
        """if nobody listens any more, claude still thinks its answer through to the end"""
        self.process.terminate()
        super().hang_up()


class Claude(Assistant):
    name, setting = "Claude", "claude_model"

    def __init__(self):
        super().__init__()
        self.dollars = self.paid = 0.0
        self.whose = None  # the thread that this conversation belongs to

    def begin(self, rules, shape=None, model="", effort=""):
        self.stopped.clear()
        self._end(self.line)
        path = program()
        if not path:
            raise Unable(MISSING)
        self.model, self.effort, self.paid = model or TESTED, effort or EFFORT, 0.0
        self.whose = threading.current_thread()
        self.line = Pipe([path, *options(rules, shape, self.model, self.effort)], FOLDER, QUIET)
        if self.stopped.is_set():  # somebody pressed it before there was anything to end
            self._end(self.line)
            raise Stopped

    def ask(self, text, picture=None, words=None):
        """the answer as text. picture: a PNG. words(so far) is called while the model writes"""
        line = self.line
        said = [{"type": "text", "text": text}]
        if picture:
            data = {"type": "base64", "media_type": "image/png", "data": base64.b64encode(picture).decode()}
            said.insert(0, {"type": "image", "source": data})
        try:
            if not line:
                raise Stopped
            self.calls, self.tokens, self.dollars = 0, {}, 0.0
            line.send(type="user", message={"role": "user", "content": said})
            return self._listen(line, words or (lambda _: None))
        except BaseException:
            self._end(line)
            raise

    def done(self):
        if self.whose is threading.current_thread():  # or the next one has begun in the meantime
            self._end(self.line)

    @property
    def used(self):
        """dollars: what it would cost with a key. It comes out of your plan if you have one"""
        return {**super().used, "dollars": round(self.dollars, 5)}

    def _listen(self, line, words):
        end, so_far = time.monotonic() + assistant.LIMIT, ""
        while time.monotonic() < end:
            message = self._hear(line)
            if message.get("type") == "stream_event":
                event = message["event"]
                if event["type"] == "message_start":
                    self.calls += 1
                elif event["type"] == "content_block_start":
                    so_far = ""
                elif event["type"] == "content_block_delta":
                    so_far += event["delta"].get("partial_json") or event["delta"].get("text") or ""
                    words(so_far)
            elif message.get("type") == "result":
                self._count(message)
                if message["is_error"]:
                    raise Unable(self._explain(message))
                shaped = message.get("structured_output")
                return message.get("result") or "" if shaped is None else json.dumps(shaped)
        raise Unable(TOO_LONG)

    def _count(self, message):
        used = message.get("usage") or {}
        cached = used.get("cache_read_input_tokens") or 0
        new = (used.get(x) or 0 for x in ("input_tokens", "cache_creation_input_tokens"))
        self.tokens = {
            "inputTokens": cached + sum(new),
            "cachedInputTokens": cached,
            "outputTokens": used.get("output_tokens") or 0,
        }
        paid = message.get("total_cost_usd") or 0.0  # for the conversation so far
        self.dollars, self.paid = paid - self.paid, paid

    def _died(self, line):
        said = line.complaints()
        print(said, file=sys.stderr)
        return TOO_OLD if "unknown option" in said else super()._died(line)

    def _explain(self, message):
        """what went wrong, for people"""
        status, text = message.get("api_error_status"), (message.get("result") or "")[:300]
        if status == 401 or "/login" in text:
            return SIGNED_OUT
        if status == 402 or re.search(r"hit your|out of|balance|credit", text):
            return QUOTA.format(name=self.name, text=text)
        if status == 429 or (status or 0) >= 500:
            return BUSY
        if status == 404:
            return NO_MODEL.format(name=self.name, model=self.model)
        if status is None and re.search(r"[Cc]onnect|ECONN|ENOTFOUND|network|fetch|timed out", text):
            return OFFLINE
        return OTHER.format(name=self.name, text=text or message.get("subtype", ""))

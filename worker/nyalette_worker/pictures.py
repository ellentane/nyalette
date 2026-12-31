# SPDX-License-Identifier: GPL-3.0-or-later
"""Pictures from an image model, for a painting to follow.

It is Gemini, see gemini.py, or any address that speaks OpenAI's way of changing pictures. What it gets is a
description and a picture: the drawing, if the painting has to fit it, or else an empty canvas, which shows
the shape and the colour of the paper. No name of a file goes along.
"""

import base64
import contextlib
import http.client
import io
import json
import os
import socket
import threading
import tomllib
import urllib.parse
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

from . import gemini
from .pixels import on_white
from .talk import Sorry, Stopped

GEMINI = "gemini"  # instead of an address
MODEL, QUALITY = "gpt-image-2", "medium"
PIXELS = 1.5e6  # it makes them no larger than this
HOLES = 0.01  # of the picture; less than that is no empty paper but a rounded corner
LIMIT = 180  # seconds; most take 20 to 40

EMPTY = "The attached picture is an empty canvas. It only shows the shape and the colour of the paper."
LIKE = "Keep what the attached drawing shows: the same things in the same places, with the same outlines."

NOWHERE = (
    "For a painting I need a picture to follow, and I don't know who could make one. Install Google's "
    "Antigravity and run “agy” once to sign in, then Gemini does. Or put the address of another image model "
    "into Nyalette's settings.json, as “pictures”."
)
OFFLINE = "I can't reach the image model at {url}."
NO_KEY = "The image model at {url} doesn't let me in. It wants a key."
NO_MODEL = "There is no image model at {url}."
BUSY = "The image model has too much to do right now, or your quota for it is used up. Try it again later."
NO_PICTURE = "The image model didn't make a picture. It says: {text}"
PROBLEMS = {401: NO_KEY, 403: NO_KEY, 404: NO_MODEL, 405: NO_MODEL, 429: BUSY}


def source(mine, config):
    """where pictures come from: Gemini, or an address without /images and a key. The address is in Nyalette's
    own settings, or else it is the provider that codex uses, if that has them as well"""
    if mine.get("pictures_from") == GEMINI:
        return GEMINI, ""
    if mine.get("pictures"):
        return mine["pictures"], mine.get("pictures_key", "")
    provider = (config.get("model_providers") or {}).get(config.get("model_provider") or "") or {}
    url = (provider.get("base_url") or "").rstrip("/")
    there = urllib.parse.urlsplit(url)
    if not url or (there.hostname or "").endswith("chatgpt.com"):  # a sign-in with ChatGPT has no pictures
        return "", ""
    if there.path == "/backend-api/codex":  # a proxy that looks like ChatGPT to codex
        url = f"{there.scheme}://{there.netloc}/v1"
    return url, provider.get("experimental_bearer_token") or ""


def codex_settings(env=os.environ):
    """what stands in codex's config.toml. Its provider can make pictures while another assistant thinks"""
    file = Path(env.get("CODEX_HOME") or "~/.codex", "config.toml").expanduser()
    try:
        return tomllib.loads(file.read_text())
    except (OSError, ValueError):
        return {}


def fitting(w, h):
    """a size of the same shape, in steps of 16, that is as large as the model can use"""
    f = (PIXELS / (w * h)) ** 0.5
    return tuple(max(1, round(v * f / 16)) * 16 for v in (w, h))


class Pictures:
    """one at a time. begin() before every request, and stop() from any thread"""

    def __init__(self, folder=None):
        """folder: where Gemini gets a place of its own"""
        self.gemini = gemini.Gemini(folder) if folder else None
        self.url = self.key = ""
        self.socket, self.used = None, {}
        self.made = {}  # for the same request, in case a later step fails and all are taken back
        self.stopped = threading.Event()

    def begin(self, url, key=""):
        self.stopped = threading.Event()  # an old request that still has to notice Stop keeps its own
        self.url, self.key, self.used, self.made = url.rstrip("/"), key, {}, {}

    @property
    def whose(self):
        """for people, who know their own address"""
        return "Gemini" if self.url == GEMINI else ""

    def make(self, words, w, h, like=None, paper=(255, 255, 255)):
        """a picture with the shape of w x h, red green blue, as it looks on paper of this colour. If some of
        the paper stays empty, there is a fourth number, 0 to 255: how much there is. like: the drawing that
        it has to fit, instead of an empty canvas"""
        what = words, w, h, None if like is None else like.tobytes(), paper
        if what not in self.made:
            self.made[what] = self._make(words, w, h, like, paper)
        return self.made[what]

    def _make(self, words, w, h, like, paper):
        if not self.url:
            raise Sorry(NOWHERE)
        size = fitting(w, h)
        canvas = Image.new("RGB", size, paper) if like is None else Image.fromarray(like).resize(size)
        words = f"{words}\n\n{EMPTY if like is None else LIKE}"
        make = self._from_gemini if self.url == GEMINI else self._from_address
        made = cut(Image.open(io.BytesIO(make(words, canvas, paper))).convert("RGBA"), w, h)
        picture = on_white(made, paper)
        holes = (made[..., 3] < 128).mean() > HOLES
        return np.dstack([picture, made[..., 3]]) if holes else picture

    def _from_gemini(self, words, canvas, paper):
        shape = gemini.shape(*canvas.size)
        return self.gemini.make(words, shape, png(sheet(canvas, *shape, paper)), self.stopped)

    def _from_address(self, words, canvas, _):
        url, key, stopped = self.url, self.key, self.stopped
        want = {"model": MODEL, "quality": QUALITY, "size": f"{canvas.width}x{canvas.height}"}
        want["prompt"] = words
        try:
            status, said = self._ask(url + "/images/edits", key, *form(want, png(canvas)), stopped)
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            if stopped.is_set():
                raise Stopped from None
            raise Sorry(OFFLINE.format(url=url)) from None
        if stopped.is_set():
            raise Stopped
        self.used = said.get("usage") or {}
        text = ((said.get("data") or [{}])[0] or {}).get("b64_json")
        if not text:
            error = said.get("error") or {}
            text = error.get("message", "") if isinstance(error, dict) else str(error)
            raise Sorry(PROBLEMS.get(status, NO_PICTURE).format(url=url, text=text[:300] or status))
        return base64.b64decode(text)

    def _ask(self, url, key, body, kind, stopped):
        there = urllib.parse.urlsplit(url)
        make = http.client.HTTPSConnection if there.scheme == "https" else http.client.HTTPConnection
        headers = {"Content-Type": kind, "User-Agent": "nyalette"}
        headers |= {"Authorization": f"Bearer {key}"} if key else {}
        with contextlib.closing(make(there.netloc, timeout=LIMIT)) as line:
            line.connect()
            self.socket = line.sock
            if stopped.is_set():  # and if somebody presses it from here on, the line is cut
                raise Stopped
            line.request("POST", there.path, body, headers)
            answer = line.getresponse()
            said = answer.read()
        try:
            said = json.loads(said)
        except ValueError:
            said = {}  # a page for people; the number says enough
        return answer.status, said if isinstance(said, dict) else {}

    def stop(self):
        self.stopped.set()
        if self.socket:
            with contextlib.suppress(OSError):  # it is closed already
                self.socket.shutdown(socket.SHUT_RDWR)  # wakes up whoever is waiting for an answer
        if self.gemini:
            self.gemini.over.wait(1)  # if Nyalette ends now, agy has to end as well


def png(picture):
    file = io.BytesIO()
    picture.save(file, "PNG")
    return file.getvalue()


def sheet(canvas, a, b, paper):
    """the canvas in the middle of a sheet with the shape a : b that is just large enough. cut() takes it out
    again"""
    w, h = max(canvas.width, round(canvas.height * a / b)), max(canvas.height, round(canvas.width * b / a))
    out = Image.new("RGB", (w, h), paper)
    out.paste(canvas, ((w - canvas.width) // 2, (h - canvas.height) // 2))
    return out


def cut(picture, w, h):
    """the middle of a picture, in the shape of w x h"""
    f = max(w / picture.width, h / picture.height)
    a, b = min(picture.width, round(w / f)), min(picture.height, round(h / f))
    x, y = (picture.width - a) // 2, (picture.height - b) // 2
    return np.asarray(picture.crop((x, y, x + a, y + b)))


def form(fields, picture):
    """as a web page would send it: the body and what kind it is"""
    mark = uuid.uuid4().hex
    parts = [
        f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in fields.items()
    ]
    head = 'Content-Disposition: form-data; name="image"; filename="canvas.png"\r\nContent-Type: image/png'
    parts += [f"--{mark}\r\n{head}\r\n\r\n".encode(), picture, f"\r\n--{mark}--\r\n".encode()]
    return b"".join(parts), f"multipart/form-data; boundary={mark}"

# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for the models: a server on this computer that answers from a script. codex, claude and agy talk
to it, each in its own way, and so does whoever wants a picture.

It keeps every request, so that a test can look at what would have left the computer. It costs nothing.
"""

import base64
import email
import email.policy
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image

USAGE = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
QUOTA = {"error": {"type": "usage_limit_reached", "message": "The usage limit has been reached"}}


class FakeModel:
    """answers: one after the other, or a function of the request. An answer is a text, {"exec": code} for
    something that codex has to compute first, {"call": tool, "args": {}} for one that agy has to use, or
    (status, body) for an error. pause: seconds between two pieces of a text"""

    def __init__(self, answers, pause=0.0, picture=None):
        """picture: what a request for one gets, red green blue, or (status, body); without it Gemini sends
        back what came along. It takes `pause` s"""
        self.answers = answers if callable(answers) else list(answers)  # it takes them out one by one
        self.pause, self.picture = pause, picture
        self.asked = []  # what was sent
        self.wanted = []  # the requests for pictures: (address, headers, fields, the picture that came along)
        self.cut = 0  # how often the other side hung up in the middle of an answer
        self.break_off = 0  # how many of the next answers end in the middle, like a bad connection
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                ways = {"/images/edits": fake.make, "enerateContent": fake.gemini}
                next((f for end, f in ways.items() if self.path.split("?")[0].endswith(end)), fake.answer)(
                    self
                )

            def do_GET(self):
                self.send_error(404)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def settings(self):
        """for codex, so that it asks here"""
        return f"""
model_provider = "fake"

[model_providers.fake]
name = "Fake"
base_url = "{self.url}"
"""

    def for_claude(self):
        """what has to be in its environment, so that it asks here"""
        return {"ANTHROPIC_BASE_URL": self.url.removesuffix("/v1"), "ANTHROPIC_API_KEY": "sk-ant-nothing"}

    def for_agy(self):
        """the same for agy, if "modelProvider": "gemini" stands in its settings"""
        return {"GEMINI_API_KEY": "nothing", "GOOGLE_GEMINI_BASE_URL": self.url.removesuffix("/v1")}

    def answer(self, h):
        body = json.loads(h.rfile.read(int(h.headers["Content-Length"])))
        self.asked.append(body)
        answer = self.answers(body) if callable(self.answers) else self.answers.pop(0)
        if isinstance(answer, tuple):
            self.reply(h, *answer)
            return
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.end_headers()
        broken, self.break_off = self.break_off > 0, max(0, self.break_off - 1)
        try:
            if "/messages" in h.path:
                events = self.messages(answer, body)
            else:
                events = self.computes(answer["exec"]) if isinstance(answer, dict) else self.events(answer)
            for i, event in enumerate(events):
                if broken and i == 5:
                    break
                h.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
                h.wfile.flush()
        except OSError:
            self.cut += 1
        h.close_connection = True

    def reply(self, h, status, said):
        data = json.dumps(said).encode()
        h.send_response(status)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def make(self, h):
        """a picture, in the size of the one that came along"""
        kind = f"Content-Type: {h.headers['Content-Type']}\r\n\r\n".encode()
        body = kind + h.rfile.read(int(h.headers["Content-Length"]))
        fields, canvas = {}, None
        for part in email.message_from_bytes(body, policy=email.policy.HTTP).iter_parts():
            name, data = part.get_param("name", header="Content-Disposition"), part.get_payload(decode=True)
            if part.get_filename():
                canvas = Image.open(io.BytesIO(data)).convert("RGB")
                fields[name] = part.get_filename()
            else:
                fields[name] = data.decode()
        self.wanted.append((h.path, dict(h.headers), fields, canvas))
        time.sleep(self.pause)
        if isinstance(self.picture, tuple):
            self.reply(h, *self.picture)
            return
        file = io.BytesIO()
        Image.fromarray(self.picture).resize(canvas.size).save(file, "PNG")
        used = {"input_tokens": 40, "output_tokens": 1000, "total_tokens": 1040}
        try:
            self.reply(
                h, 200, {"data": [{"b64_json": base64.b64encode(file.getvalue()).decode()}], "usage": used}
            )
        except OSError:
            self.cut += 1

    def gemini(self, h):
        """the way agy hears it: the model that calls the tools, or the one that makes pictures"""
        body, picture = json.loads(h.rfile.read(int(h.headers["Content-Length"]))), "-image:" in h.path
        if picture:
            parts, words = body["contents"][-1]["parts"], []
            sent = [base64.b64decode(p["inlineData"]["data"]) for p in parts if "inlineData" in p]
            words = [p["text"] for p in parts if "text" in p]
            fields = {"prompt": "".join(words), "sent": len(sent), **body.get("generationConfig", {})}
            canvas = Image.open(io.BytesIO(sent[0])).convert("RGB") if sent else None
            self.wanted.append((h.path, dict(h.headers), fields, canvas))
            time.sleep(self.pause)
            answer, file = self.picture, io.BytesIO()
            if not isinstance(answer, tuple):
                made = canvas if answer is None else Image.fromarray(answer).resize(canvas.size)
                made.save(file, "PNG")
                data = {"mimeType": "image/png", "data": base64.b64encode(file.getvalue()).decode()}
                answer = [{"inlineData": data}]
        else:
            self.asked.append(body)
            answer = self.answers(body) if callable(self.answers) else self.answers.pop(0)
            if isinstance(answer, dict):
                answer = [{"functionCall": {"name": answer["call"], "args": answer["args"]}}]
            elif isinstance(answer, str):
                answer = [{"text": answer}]
        try:
            if isinstance(answer, tuple):
                self.reply(h, *answer)
                return
            said = {"content": {"role": "model", "parts": answer}, "finishReason": "STOP", "index": 0}
            used = {"promptTokenCount": 100, "candidatesTokenCount": 20, "totalTokenCount": 120}
            said = {"candidates": [said], "usageMetadata": used}
            if "stream" not in h.path:
                self.reply(h, 200, said)
                return
            h.send_response(200)
            h.send_header("Content-Type", "text/event-stream")
            h.end_headers()
            h.wfile.write(f"data: {json.dumps(said)}\n\n".encode())
        except OSError:
            self.cut += 1
        h.close_connection = True

    def events(self, text):
        me = f"answer-{len(self.asked)}"
        item = {"type": "message", "id": f"{me}-1", "role": "assistant", "content": []}
        yield {"type": "response.created", "response": {"id": me}}
        yield {"type": "response.output_item.added", "output_index": 0, "item": item}
        for i in range(0, len(text), 24):
            piece = {"type": "response.output_text.delta", "item_id": item["id"], "delta": text[i : i + 24]}
            yield {**piece, "output_index": 0, "content_index": 0}
            time.sleep(self.pause)
        full = {**item, "content": [{"type": "output_text", "text": text, "annotations": []}]}
        yield {"type": "response.output_item.done", "output_index": 0, "item": full}
        yield {"type": "response.completed", "response": {"id": me, "usage": USAGE}}

    def messages(self, text, body):
        """the way claude hears it. An answer that has to fit a schema comes as if it was meant for a tool"""
        shaped = any(x["name"] == "StructuredOutput" for x in body.get("tools", []))
        tool = {"type": "tool_use", "id": f"toolu_{len(self.asked)}", "name": "StructuredOutput", "input": {}}
        whole = {"type": "message", "role": "assistant", "model": body["model"], "content": []}
        whole |= {"id": f"msg_{len(self.asked)}", "stop_reason": None, "stop_sequence": None}
        yield {
            "type": "message_start",
            "message": {**whole, "usage": {"input_tokens": 100, "output_tokens": 1}},
        }
        yield {
            "type": "content_block_start",
            "index": 0,
            "content_block": tool if shaped else {"type": "text", "text": ""},
        }
        kind, name = ("input_json_delta", "partial_json") if shaped else ("text_delta", "text")
        for i in range(0, len(text), 24):
            piece = {"type": kind, name: text[i : i + 24]}
            yield {"type": "content_block_delta", "index": 0, "delta": piece}
            time.sleep(self.pause)
        yield {"type": "content_block_stop", "index": 0}
        end = {"stop_reason": "tool_use" if shaped else "end_turn", "stop_sequence": None}
        yield {"type": "message_delta", "delta": end, "usage": {"output_tokens": 20}}
        yield {"type": "message_stop"}

    def computes(self, code):
        """codex runs this and then asks again, with what came out"""
        me = f"answer-{len(self.asked)}"
        item = {"type": "custom_tool_call", "id": f"{me}-1", "call_id": me, "namespace": "functions"}
        item |= {"name": "exec", "input": code, "status": "completed"}
        yield {"type": "response.created", "response": {"id": me}}
        yield {"type": "response.output_item.done", "output_index": 0, "item": item}
        yield {"type": "response.completed", "response": {"id": me, "usage": USAGE}}

    def close(self):
        self.server.shutdown()
        self.server.server_close()

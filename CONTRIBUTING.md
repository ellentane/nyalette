# Contributing

## Without risking your own Krita

You never need to install Nyalette to work on it. `python3 try.py` opens a Krita of its own with your changes, and the tests do the same on a screen that nobody sees. Neither can reach your drawings, your settings or a Krita that is open.

```sh
sudo pacman -S --needed cmake gcc git uv bubblewrap xorg-server-xvfb
uv sync
python3 helper/build.py ~/.cache/nyalette/tests/helper    # again after every change in helper/
uv run pytest -n 3
uv run ruff check . && uv run ruff format --check .
```

[Architecture](docs/architecture.md) shows which part does what, and [Testing](docs/testing.md) what the tests can do for you.

## What helps most

- **Requests that go wrong.** Send the drawing, or a small part of it that shows the same, and the words that you typed. A failure that can be repeated is worth more than a fix.
- **Other systems.** Nyalette needs the headers of exactly the Krita that is installed. Where a distribution packages Krita with its headers, `helper/build.py` is the only file that has to learn something new.
- **Other assistants.** Everything about Codex is in `worker/nyalette_worker/codex.py` and everything about Claude in `claude.py`. What the rest of the worker needs from them is in `assistant.py`: `begin`, `ask`, `stop` and `done`. Where reference pictures come from is in `pictures.py` and `gemini.py`.

## A few rules

- **A test for every repair,** and it has to fail without the repair. Try that before you believe it.
- **Nothing may make Krita wait.** What takes longer than a frame belongs into the helper's background jobs or into the worker.
- **Whatever Nyalette says is written for people who draw.** No name of a function, no error code, and always what they can do next.
- The plugin uses only Python's standard library and PyQt6, because it runs in Krita's own Python.

Commit messages look like `fix(worker): keep a line that only passes by`: what kind of change, where, and what it does, in lower case.

By contributing you agree that your work is under the [GPL, version 3 or later](LICENSE).

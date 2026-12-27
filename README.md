# Kriter

A drawing partner inside [Krita](https://krita.org). You say what you want and go on drawing. Kriter tries it on a hidden copy, shows you the exact result over your canvas, and you keep it, correct it or throw it away. One Ctrl+Z takes it back.

**It isn't ready yet.** This is the first milestone in the making: ask, see, keep, undo.

## Tests

They need Krita 6.0.5, `bwrap`, `xvfb-run` and [uv](https://docs.astral.sh/uv/). Every Krita they start is a throwaway one with its own home folder and no network.

```
uv sync
python3 helper/build.py ~/.cache/kriter/tests/helper    # again after every change in helper/
uv run pytest -n 3
```

## Licence

GPL-3.0-or-later, like Krita itself.

# Kriter

A drawing partner inside [Krita](https://krita.org). You say what you want and go on drawing. Kriter tries it on a hidden copy, shows you the exact result over your canvas, and you keep it, correct it or throw it away. One Ctrl+Z takes it back.

**It isn't ready yet.** This is the first milestone in the making: ask, see, keep, undo.

## Install it

```
python3 install.py            # the first time, and after every update of Kriter
python3 install.py --remove   # takes all of it out again, except the safety copies of your drawings
```

It needs Krita 6.0.5 from the packages of Arch Linux or CachyOS, and `sudo pacman -S --needed cmake gcc git uv`. The AppImage and the Flatpak don't work yet, and other distributions haven't been tried. Everything goes into your home folder: the plugin to Krita's other plugins, the rest to `~/.local/share/kriter`, about 700 MB. That is a small library that is built for exactly your Krita, a Python of its own, and three models that find and fill things without leaving your computer. It takes about a minute, and only at the end Krita has to be closed.

When Krita gets an update, the library no longer fits. Until it has been built again, Kriter can only add new layers. Its panel says so and has a button for it.

## Try it without installing it

```
uv sync
python3 helper/build.py ~/.cache/kriter/tests/helper
python3 try.py                      # with a small drawing that is made for this
python3 try.py ~/Pictures/cat.kra   # with a copy of yours
```

This opens a Krita of its own, with copies of your brushes and settings. It has no network and sees neither your files nor a Krita that is already open. At the end it names the folder in which everything is that you saved.

## How it works

Kriter thinks with [Codex](https://github.com/openai/codex), so you need that and have to be signed in. It gets what you ask for, the names of the layers and a picture of the drawing, and only when you ask. It counts towards your quota. Nothing else leaves your computer. (The library that runs the three models would tell Microsoft about it, and Kriter switches that off.)

When you ask for a painting, Kriter paints it with Krita's own brushes, stroke by stroke, and you can watch. It paints after a guide from an image model. That model gets a description of the painting, and the drawing as well if the painting is to follow it. Kriter uses the one that belongs to your Codex provider. If yours has none, as with a plain ChatGPT sign-in, give it the address of another one (see below).

- Type into the Kriter panel at the lower right and press Enter. You can go on drawing.
- The result lies over your canvas. **Keep** puts it into the drawing, **Discard** throws it away, and while you hold **Before** you see the drawing without it. If you type something while it is there, Kriter changes the result.
- Ctrl+Z takes back a whole edit at once.
- The three dots beside the field have safety copies, the log, and a switch that keeps a drawing private.
- If Krita ends while Kriter is changing something in it, a part of Kriter stays off until you switch it on again. Until then it can only add a new layer on top, with copies of what you have drawn or with colour.

Another model or effort goes into `~/.local/share/kriter/settings.json`: `{"model": "…", "effort": "high"}`. The same file takes the address of an image model that understands OpenAI's `/images/edits`: `{"pictures": "https://…/v1", "pictures_key": "…"}`.

## Tests

They need Krita 6.0.5, `bwrap`, `xvfb-run`, and what the installation needs. Every Krita they start is a throwaway one with its own home folder and no network.

```
uv sync
python3 helper/build.py ~/.cache/kriter/tests/helper    # again after every change in helper/
uv run pytest -n 3
```

Three longer ones are started by hand. The first makes hundreds of random changes while somebody paints. The second does the same through the panel, with all tools. The third measures how long Krita and the pen have to wait on a page for print, and nothing else may run at the same time.

```
uv run python tests/endurance.py
uv run python tests/endurance.py --tools
uv run python tests/pauses.py
```

## Licence

GPL-3.0-or-later, like Krita itself.

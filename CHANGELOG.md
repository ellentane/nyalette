# Changelog

## 2.0.0 (not out yet)

- **A new name.** Kriter is called Nyalette now, from *nya* and *palette*. If you have Kriter installed, `git pull` and `python3 install.py` are all it takes: Nyalette takes its place and brings your settings, private drawings, safety copies, log and models along. What you have kept from trials with `try.py` stays in `~/.cache/kriter/try`.

## 1.1.0 (2026-12-31)

- **Paintings with Gemini.** Kriter paints after a reference picture, and until now that took the address of an image model. Now it asks Gemini, if Google's Antigravity CLI is installed. It gets the description and, if the painting is to follow your drawing, a picture of that. **Reference pictures from** in the menu switches back.
- The panel shows Gemini's name while it works on a picture.
- **Paintings are detailed in the right place.** A small lighthouse used to stay rough while the rock below it got all the care. One more model, 176 MB, now tells Kriter what a picture is about.
- **Single things look cleaner.** On empty paper their outline used to fray, above all with fur. Now it is calm, and legs, whiskers and strings are drawn as lines.
- **Repaired:** in a drawing with only one layer, like a photo, everything around a new layer turned see-through, in the preview and after Keep.
- **Repaired:** layers that you had deleted could show up again when the last one that was left was faded or hidden.

## 1.0.0 (2026-12-30)

The first version. You ask in your own words, see the exact result over your canvas, and keep it as one step or throw it away.

- **Nine tools:** remove, copy, move, recolour, paint, draw, speedpaint, perspective and layer.
- **Things go as a whole,** with thin parts, shadows and reflections. Interrupted lines are drawn on, and what lies behind is filled in.
- **Speedpaints** with Krita's own brushes, stroke by stroke, while you watch.
- **Safe by design:** hidden copies, one Ctrl+Z, safety copies, private drawings, and a helper that stays off after a crash.
- **Works with** Krita 6.0.5 from the packages of Arch Linux and CachyOS, and thinks with Codex or Claude Code.
- `install.py` puts it into your Krita and takes it out again. `try.py` shows it to you without installing anything.

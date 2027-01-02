# Changelog

## 3.0.0 (2027-01-02)

- **She paints like a person.** In realistic paintings Nyalette used to know from the first stroke where everything belongs. Now she has an idea of the picture that is a bit wrong, and a hand that isn't exact. So she starts with guidelines, goes near for small things, turns the canvas for a long line, looks at what came out, and takes back what made it worse. About seven times she leans back, and Codex or Claude says what is still wrong. [How a painting comes about](docs/speedpaint.md) tells how, and how often she was taken for a person.
- **Your canvas goes along.** You see what she looks at while she paints. As soon as your pen comes near, it is yours again and lies as you had left it. A switch in the menu turns that off.
- **A film over her shoulder.** **Save the film** now also offers what she saw, with every zoom and every undo.
- **What that costs.** A realistic painting takes about eight minutes instead of two to three, and about as much of your quota as twelve other requests. **Paint → Quickly** in the menu brings back the way of 2.0. Anime, oil, watercolour and ink are still painted that way.
- **20 more of Krita's brushes,** for fur, snow, rock, foliage and water.
- **The website** lets you watch her at work, on her own screen.
- **Repaired:** after many requests Nyalette could hold on to more than 3 GB of memory that she no longer needed. Now she gives it back after each one.

## 2.0.0 (2027-01-01)

- **A new name.** Kriter is called Nyalette now, from *nya* and *palette*. If you have Kriter installed, `git pull` and `python3 install.py` are all it takes: Nyalette takes its place and brings your settings, private drawings, safety copies, log and models along. What you have kept from trials with `try.py` stays in `~/.cache/kriter/try`.
- **She has a face.** Nyalette looks over the edge of the field where you type, sure that nobody can see her. Her ears and eyes tell what is going on. Ask her for a self-portrait if you want to see more of her, or send her away in the menu.
- **Paintings are worked out everywhere.** Around the subject, 1.1 lost almost half of the fine edges of its reference picture, and a tenth of all the edges in a painting had never been in that picture. Now 94% are kept around the subject and 99% on it, and hardly anything is made up. A painting has 8,000 to 27,000 strokes instead of 2,100 to 5,400, and takes one and a quarter to two and a half minutes.
- **Five styles:** realistic, anime, oil, watercolour and ink. Say *paint a knight, anime style* or *a harbour in watercolour*. Each has its own order of work and its own brushes, and anime and ink keep their lines on a layer of their own. [Five ways to paint](docs/styles.md) shows them.
- **Save the film.** When you have kept a painting, a button saves how it was painted, as a moving picture or a video.
- **Repaired:** Krita could crash when you took back an edit with several new layers and went on drawing at once.
- **Repaired:** under a blur or another filter layer, the rim of a new layer could stay in the picture after Ctrl+Z.
- **Repaired:** a thing that was moved onto another one lay in front of its colours, but behind its lines. Now it lies in front of both.
- **Repaired:** taking out something large could tear a hole into a layer with the grain of paper that lies over the whole picture.
- **Repaired:** pale things within an outline, like a white page or a collar, could stay unpainted.
- **Repaired:** in the first layer of a painting the brush went over the same place again and again if that had many colours.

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

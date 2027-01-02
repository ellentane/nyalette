# Architecture

Nyalette has four parts, and each has one job.

| Part | Where it runs | Its job |
|---|---|---|
| **panel** (`nyalette/`, Python) | in Krita | talks with you, and knows what state every drawing is in |
| **helper** (`helper/`, C++) | in Krita | what Krita's Python can't do: hidden copies, one undo step, strokes with pressure, the preview |
| **worker** (`worker/`, Python) | a program of its own | finds things, fills holes, mixes colours, paints |
| **Codex** or **Claude Code** | a program of its own | the way to the model |
| **Antigravity** | a program of its own | the way to Gemini, which makes the reference pictures for paintings |

The line between them is drawn by what happens when something breaks. All that is large, slow or likely to fail is outside of Krita. If the worker crashes, the panel says so, your drawing is as it was, and the next message starts a new worker.

## The way of a request

*Can u take out the boat with the stripy sail?*

1. **You press Enter.** The helper makes two hidden copies of the drawing, `start` and `work`. Krita keeps pixels in squares of 64 × 64, and copies share every square that nobody has changed, so this takes a few milliseconds even on a large page. A safety copy is saved in the background.
2. **The worker looks.** It gets a flat picture of the copy and the list of layers. While the model thinks, SAM 2.1 already looks at the picture as well, which takes a few seconds on a processor.
3. **The model plans, once.** It answers with a message, a promise and a list of steps. The promise says whether only one object may change. A step names a tool and what it should do: *remove, the big boat, in this box, its reflection is in that one*.
4. **The worker finds the pixels.** The box is only a hint. SAM outlines what is in it, exact to about five pixels. Then the drawing itself decides: a stroke that is mostly inside belongs to the boat, one that only passes by doesn't. In painted pictures the colours spread from what is surely inside and surely outside until they meet, and that is the edge.
5. **It changes the copy.** The worker can't reach Krita. It sends orders like *put these pixels there* or *draw this line with that brush*, and the panel carries them out on `work`. The helper shows the difference over your canvas while it grows.
6. **It checks the promise.** Every pixel outside of the boat has to be the number that it was. If not, `work` is reset, the model hears what was wrong, and gets one more try.
7. **You decide.** On Keep, the helper compares `start` with `work` and hands over what differs, square by square and then pixel by pixel, as one undo step. Your own strokes from the meantime stay. On Discard, the copies are deleted.

If you type something while a result is there, it begins again at step 3, with the changed copy.

## Finding a thing

This is where most of the work went, because nobody notices when it works and everybody when it doesn't. In `find.py`, `edges.py`, `pen.py` and `rims.py`:

- **Lines are taken whole.** The ink of a sketch is split into strokes where lines cross, and each stroke is asked how much of it is inside.
- **A line that was interrupted goes on** in its own width and colour, exactly from where it ends on both sides.
- **What a layer above hides** of a painted thing goes along, too.
- **Masts, antennas and stems** are thinner than what SAM sees. A thin piece belongs to the thing if it touches it, ends within the box and sticks out of it.
- **Shadows and reflections** end softly. How far they go is measured from how fast they fade.
- **What you see through a thing**, like the eyes behind glasses, stays.
- **Light, mist and the grain of paper** that lie over the whole picture stay whole, and a copy goes below them. They have no edge where the thing has one.

Holes in a painted layer are filled by LaMa, on that layer only. If the thing had a layer of its own, there is no hole.

## The preview

It isn't a window over Krita. The helper adds a decoration to the canvas, the same way Krita shows its grid and its guides. So it turns and zooms with the canvas, lies under the outline of your brush, and has the colours that your screen profile and soft proofing give everything else. Where you paint, it gives way at once.

## The helper and its rules

Krita has no stable interface for C++. The helper is compiled on your computer, against the headers of exactly your version, and remembers the build number of the library that it was made for. If that number is another one, it isn't loaded.

Its functions are plain C (`ny_…`), Python calls them with `ctypes`, and each returns at once. What takes longer runs in the background, and the panel asks now and then whether it is done. That way Krita never waits.

While the helper changes something, a small file says so. If Krita ends before the file is gone, the helper stays off at the next start. Without it Nyalette can still add one new layer on top, with Krita's own Python functions only (`ontop.py`).

## The models on your computer

| Model | Size | For |
|---|---|---|
| [SAM 2.1 small](https://huggingface.co/onnx-community/sam2.1-hiera-small-ONNX) | 184 MB | outlining what is in a box |
| [LaMa](https://huggingface.co/opencv/inpainting_lama) | 93 MB | going on with what surrounds a hole |
| [Depth Anything V2 small](https://huggingface.co/onnx-community/depth-anything-v2-small) | 50 MB | telling near from far, for paintings |
| [U²-Net](https://github.com/xuebinqin/U-2-Net) | 176 MB | telling what a picture is about, for paintings |

All four run on the processor with onnxruntime. Their versions and checksums are fixed in `worker/nyalette_worker/models.json`.

## Codex and Claude Code

Nyalette has no sign-in of her own and never sees yours. She starts the program that you have installed, as it is, and talks with it in lines of JSON. The model can only look at the picture and answer. The answer has to fit a schema, and Nyalette checks it again anyway.

| | How it runs | What stays out |
|---|---|---|
| **Codex** (`codex.py`) | `codex app-server` starts when you begin to type and stays open, which saves five to eight seconds with every question after the first | shell, web search, MCP servers, hooks, plugins, apps, skills |
| **Claude Code** (`claude.py`) | `claude -p` starts with every question, because it takes the rules and the schema only then. That needs half a second. | all of its tools, MCP servers, hooks, plugins, skills, agents, `CLAUDE.md`, output styles |

Both have the same few functions (`assistant.py`), so a third one would be one more file. If one can't answer because of its account, its quota or the network, the panel offers the other. It never switches by itself, because then another company would get your drawing.

## Reference pictures

`pictures.py` has two ways to get one. For the address of an image model it sends a form, the way OpenAI's `/images/edits` wants it. For Gemini it starts `agy -p` (`gemini.py`), in a folder that exists only for this one picture and lies in memory. In there are an agent whose only tool makes pictures, a hook that writes the arguments of the call, and a second one that notes where the picture is. As soon as that note is there, Nyalette takes the picture and ends the program, because nobody needs what the model would say about it.

The tool knows seven shapes. If your canvas has another one, it is sent in the middle of a larger sheet, and Nyalette cuts it out again afterwards.

Antigravity retries for minutes when it can't reach its model, and says so only in its log. So Nyalette reads that log, and tells you after a few seconds.

### The artist

`worker/nyalette_worker/artist/` paints realistic pictures as a person does. `speedpaint.py` paints everything else, and also steps in when the artist can't begin. What [a painting like that](speedpaint.md) is made of:

| | |
|---|---|
| `study.py`, `lines.py` | what she knows before the first stroke: the parts of the picture and the lines that she would draw of them. The assistant says it, several questions at a time, and SAM finds where exactly things end |
| `idea.py` | what she takes the picture for: every part with a place, a size, a tilt and a colour, each a little wrong |
| `painter.py`, `sketch.py` | what she does next, one intention after the other |
| `judge.py`, `eyes.py` | what she notices, and the assistant who looks along |
| `habits.py`, `means.py` | how her hand moves, and which brush is for what |
| `view.py`, `page.py`, `easel.py` | her screen, her layers, and every stroke with its way back |

She has a clock of her own. A stroke takes as long there as a hand would need, and a painting takes her about two hours in it. Real time has nothing to do with that, because Krita draws a stroke in a few milliseconds. Her layers are also kept in the worker's memory, so she can look at the whole picture and take a stroke back without asking Krita for it.

When she looks somewhere else, the worker says so, and the panel moves the canvas (`follow.py`) with the same functions that Krita's own shortcuts use.

### The film

While it paints, the worker looks at the whole drawing four times a second and keeps small pictures of it in its memory (`film.py`), at most 260. If there are more, every second one goes, so a long painting runs faster and not longer. Apart from the first second, looking may take a twentieth of the time. If it goes wrong, there is no film, but the painting goes on.

The one over her shoulder goes by the artist's clock. It is drawn from her own layers as she has them on her screen, 960 pixels wide, every 0.45 seconds of her time while she sketches and every 6 while she paints. Of the sketch it keeps every picture.

The worker only has the film of the last painting, and that can be in another drawing than the one in front. So every film has a key. The request that it belongs to remembers the key together with the undo step of the painting, and offers the film only as long as that step is in the drawing.

## Where things are

```
nyalette/        the plugin: panel, requests, preview, safety copies
helper/          the C++ library and the script that builds it
worker/          nyalette_worker: ask, find, fill, recolour, draw, paint
tests/           throwaway Kritas, a stand-in for the model, a simulated person
docs/examples/   the drawings from the front page
install.py       puts it into your Krita, and takes it out again
try.py           a Krita of its own to try it in
```

At the top of every file there are a few sentences about what it is for.

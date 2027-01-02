# Using Nyalette

- [The panel](#the-panel)
- [What you can ask for](#what-you-can-ask-for)
- [Paintings](#paintings)
- [While you wait](#while-you-wait)
- [The menu](#the-menu)
- [Codex or Claude](#codex-or-claude)
- [Settings](#settings)
- [Updates](#updates)
- [When something goes wrong](#when-something-goes-wrong)
- [Taking it out again](#taking-it-out-again)

## The panel

It comes by itself when you open the first drawing after the installation. After that it stays where you put it. If you have closed it, **Settings > Dockers > Nyalette** brings it back.

Type what you want and press Enter. Shift and Enter begin a new line, and Escape goes back to the drawing. You can write the way you talk, in any language that the model knows.

| | |
|---|---|
| **Keep** | puts the result into your drawing, as one step in the history |
| **Discard** | throws it away. Your drawing has never been touched. |
| **Before** | hold it down to see your drawing without the change |
| **■** | stops Nyalette while she works |
| **Take it back** | the same as Ctrl+Z, as long as the edit is the last thing that happened |

There is no button for corrections. While a result lies over your canvas, just type what should be different ("a bit darker", "the other one") and Nyalette changes it.

If you only want to know something, ask. Then the answer is a sentence, and nothing in your drawing changes.

### Nyalette herself

She looks over the edge of the field where you type and is sure that you can't see her. She says nothing, but her ears and eyes do:

| | |
|---|---|
| ears flat, eyes half closed | nothing is going on, or it is your turn to decide |
| ears up, eyes wide | you are typing |
| ears up, frowning at her work | she is working |
| ears flat, eyes closed | you have kept it. With a private drawing she doesn't look at all. |
| ears back, looking past you | you have discarded it or taken it back |
| ears back, eyes wide with tiny pupils | something went wrong |

After eight seconds she has forgotten about it, unless something went wrong. If she would be in the way of the conversation or of a longer message, she makes room. **Show Nyalette** in the menu sends her away and brings her back.

## What you can ask for

Nyalette has nine tools. The model picks from them and can combine several in one request.

| Tool | What it does | For example |
|---|---|---|
| remove | takes a thing out with its exact ink and paint, its shadow or reflection, and draws interrupted lines on | *take out the boat, but leave the little one* |
| copy | puts exact copies on a new layer, moved, scaled, turned or mirrored | *hes turning 5!! copy my candle so theres 5 on the cake* |
| move | moves, scales, turns or mirrors a thing where it is | *put the moon a bit higher and make it bigger* |
| recolour | gives a thing another colour and keeps its light and shadow | *swap the colors of their hats* |
| paint | fills an area with soft or sharp edges, for shadows and light | *add a shadow to the ball, the light comes from the sun* |
| draw | draws strokes with pressure, with Krita's own brushes | *ink my sketch, follow my pencil lines* |
| speedpaint | paints a picture stroke by stroke: realistic, or as anime, in oil, in watercolour or in ink | *paint a fox in the snow*, *paint my cat in watercolour* |
| perspective | sets up vanishing points that your brush snaps to | *all the lines should go to the yellow dot* |
| layer | renames, hides, shows, locks, unlocks or restacks a layer, and changes its opacity | *call this one House and put it on top* |

What helps:

- **Say which one you mean** if there are several, like *the left vase*.
- **Say what should stay**, like *but keep the shading*. Nyalette notices when something else has changed and tries again.
- **One thing after the other** works better than five wishes in one sentence. The last five questions are remembered, so *now the other one, too* is enough.

## Paintings

You can watch a painting come about. A realistic one takes about eight minutes, because Nyalette [paints it like a person](speedpaint.md): guidelines first, near for small things, and what goes wrong is taken back. The other styles take two to three minutes. If you don't want to wait for a realistic one either, choose **Paint → Quickly** in [the menu](#the-menu).

A painting gets a layer of its own. Anime and ink put their lines on a second one. Their last touches get one too, in anime together with the small highlights, so that you can change them by themselves. A watercolour has one with the grain of its paper. If it is to replace something that you have drawn, that layer is hidden and not deleted.

Say how it should look, like *as an anime picture* or *in thick oil paint*. If you don't, it gets realistic. [Five ways to paint](styles.md) shows them all. And if you want to see Nyalette herself, ask her for a self-portrait.

You can ask for a whole picture, for a single thing in front of what is there, or for your own drawing to look real. In the last case the painting follows your outlines.

Nyalette paints after a reference picture, and somebody has to make that first. There are two ways, and **Reference pictures from** in the menu switches between them:

- **Gemini**, if Google's [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli) is installed. Run `agy` once in a terminal to sign in, and that's all. Nyalette takes it by itself, whether Codex or Claude does the thinking. A picture takes about 15 seconds and counts towards your quota there. When that is used up, Nyalette tells you and never spends your AI credits.
- **Another image model** that understands OpenAI's `/images/edits`. Put its address into the [settings](#settings). Without one, Nyalette tries the provider of your Codex. A plain ChatGPT sign-in doesn't make any pictures for other programs.

[What leaves your computer](safety.md#what-leaves-your-computer) tells what they get.

### The canvas goes along

While she paints like a person, your canvas shows what she looks at: near for an eye, back for the whole, turned for a long line, mirrored to find what is crooked.

It is only lent to her. As soon as your pen comes near the tablet or you press something, it is yours again and lies as you had left it. If you scroll or zoom, it stays where that takes you. She doesn't get it back for this painting. **Canvas follows Nyalette** in the menu switches this off.

### Save the film

When you have kept a painting, **Save the film** makes a file that shows how it was painted. If she has painted it like a person, you can choose between two of them:

- **All of the painting** shows the whole picture, in 24 seconds at most.
- **Over her shoulder** shows what she saw, with every zoom, every turn and what she took back, in about a minute.

It is a moving picture (`.webp`), which browsers and most chats play by themselves. If [ffmpeg](https://ffmpeg.org/) is installed, you can also have a video (`.mp4`).

Until you ask for the file, the film only exists in memory, and only that of your last painting. What you have changed about the painting before you kept it is in the film, too. It is gone after the next painting, or when you close the drawing.

## While you wait

Go on drawing. Nyalette works on a copy, so she is never in your way, and where you have painted in the meantime, your strokes win.

She waits for you at two points: until a move, a crop, a transformation or a filter that you have open is finished, and until you are back in the frame of an animation that you were in when you asked. The panel says so.

## The menu

It is behind the three dots beside the field.

- **Keep this drawing private.** Nothing of it is sent anywhere while this is on, so Nyalette can't help with it either. The mark is saved inside `.kra` files and stays when you rename or move them. For a PNG or another file Nyalette remembers the place instead, so that one only stays private as long as it stays where it is.
- **Open a safety copy.** Nyalette makes one before she changes anything, unless the last one is less than five minutes old. The newest ten are kept, or fewer if they need more than 2 GB.
- **Delete the log.** It has your questions and Nyalette's answers as text, never a picture. It stays on your computer.
- **Think with.** Codex or Claude, see below.
- **Reference pictures from.** Gemini or another image model, see [Paintings](#paintings).
- **Paint.** Like a person or quickly, see [Paintings](#paintings). Only realistic ones know the difference.
- **Canvas follows Nyalette.** See [The canvas goes along](#the-canvas-goes-along).
- **Show Nyalette.** See [Nyalette herself](#nyalette-herself).

## Codex or Claude

Nyalette thinks with a program that you have installed and signed in to, [Codex](https://github.com/openai/codex) or [Claude Code](https://code.claude.com/docs/en/quickstart). She takes the first that she finds, in this order. **Think with** in the menu changes that at any time.

If the one that you have chosen can't answer, because its quota is used up for example, the panel says so and has a button for the other: **Ask Claude instead**. It puts the same question again, and the next ones as well.

What you ask counts towards your plan there, or is charged to your key. A painting [like a person's](speedpaint.md) takes about as much of it as ten other requests, because the model also says what is in the picture, which lines it would draw, and now and then what is still wrong. Claude Code also works with an API key, in the variable `ANTHROPIC_API_KEY`. You sign in there and never in Nyalette, and the terms of OpenAI or Anthropic apply as with everything else that you do in these programs. The same goes for Gemini and the terms of Google.

## Settings

They are in `~/.local/share/nyalette/settings.json`. You can make that file yourself if it isn't there, and it only needs the lines that you want to change:

```json
{
  "thinks_with": "claude",
  "claude_model": "claude-sonnet-5-6",
  "effort": "high",
  "pictures_from": "address",
  "pictures": "https://example.com/v1",
  "pictures_key": "…"
}
```

| | |
|---|---|
| `thinks_with` | `codex` or `claude`. The menu writes it here. |
| `model` | another model for Codex. Nyalette was tested with `gpt-6.2-sol`. |
| `claude_model` | another model for Claude. Nyalette was tested with `claude-opus-5-6`. |
| `effort` | how long the model thinks: `low`, `medium` or `high`. It was tested with `medium`. |
| `pictures_from` | who makes the reference pictures for paintings: `gemini` or `address`. The menu writes it here. |
| `pictures`, `pictures_key` | the address and the key of another image model |
| `paints` | `carefully`, which is like a person, or `quickly`. The menu writes it here. |
| `follows` | `yes` or `no`: the canvas goes along while she paints like a person. The menu writes it here. |
| `her` | `shown` or `hidden`: Nyalette in the panel. The menu writes it here. |

## Updates

**A new Nyalette:** `git pull`, then `python3 install.py` again. It takes a few seconds, because it only builds and fetches what has changed. What you have now stays in place until the new one is ready.

**From Kriter,** as it was called until version 1.1: the same. Nyalette takes its place in Krita and brings along your settings, private drawings, safety copies, the log and the models.

**A new Krita:** the helper is built for exactly one Krita and is never loaded into another. After an update the panel says that it has to be built again and has a button for it. That takes about a minute, and you can go on drawing. Until then Nyalette can only add new layers on top, with copies of what you have drawn or with colour.

## When something goes wrong

| It says | What to do |
|---|---|
| I can't find Codex, or Claude Code. | Install [Codex](https://github.com/openai/codex) and run `codex login`, or install [Claude Code](https://code.claude.com/docs/en/quickstart) and run `claude`. |
| Your quota for … is used up. | Wait, or ask the other one with the button below. What Nyalette asks counts like any other question. |
| For a painting I need a picture to follow | Install the [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli) and run `agy` once to sign in, or see [Paintings](#paintings) for the other way. |
| Antigravity isn't signed in. | Run `agy` in a terminal. It opens the sign-in by itself. |
| Gemini didn't want to make this picture. | Google's filter has stopped it. Try it in other words. |
| Nyalette can only work with RGB colours in 8 bits so far | **Image > Convert Image Color Space**, or a copy of the drawing |
| Last time, Krita ended while Nyalette was working in it. | Look at your drawing first; the menu has a safety copy. Then press **Switch it on again**. If it happens twice with the same drawing, please [report it](https://github.com/ellentane/nyalette/issues/new/choose). |
| Some of the … may still be there. | Nyalette has seen that something is left of what she should have removed. Type what is still there. |
| I tried it twice, and it didn't work | Nothing has changed. Say it in other words, or ask for a smaller step. |

What went wrong is in `~/.local/share/nyalette/log`. The files there have what you typed in them, so read them before you give them to somebody.

## Taking it out again

```sh
python3 install.py --remove
```

This removes the plugin, the helper, the models, the settings and the log. Safety copies of your drawings stay, and it tells you where they are. If you have deleted the folder with Nyalette's source in the meantime, there is another copy: `python3 ~/.local/share/nyalette/source/install.py --remove`.

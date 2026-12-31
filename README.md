<h1 align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/kriter-still.webp">
    <img src="docs/assets/kriter.webp" alt="Kriter" width="640">
  </picture>
</h1>

<p align="center">
  <b>Tell Krita what you want. See it on your canvas. Then decide.</b>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-GPL--3.0--or--later-e270d6" alt="Licence: GPL-3.0-or-later"></a>
  <a href="https://krita.org"><img src="https://img.shields.io/badge/Krita-6.0.5-9a7ae0" alt="Krita 6.0.5"></a>
  <img src="https://img.shields.io/badge/platform-Arch%20%7C%20CachyOS-5c5068" alt="Platform: Arch Linux and CachyOS">
  <a href="https://github.com/ellentane/kriter/actions/workflows/ci.yml"><img src="https://github.com/ellentane/kriter/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/hats-still.webp">
    <img src="docs/assets/hats.webp" alt="A Krita window with a drawing of two gnomes in the snow, one with a yellow hat and one with a purple hat. Somebody types “swap the colors of their hats” into the Kriter panel. First the left hat turns purple on the canvas, then the right one turns yellow. They hold Before to compare and press Keep. Ctrl+Z brings the old hats back, and Ctrl+Shift+Z the new ones." width="100%">
  </picture>
</p>
<p align="center"><sub>One take in a real Krita. The model gave its answer on another day, and it comes after as long as it took then. Only the wait is faster than it was.</sub></p>

Kriter is a drawing partner that lives in [Krita](https://krita.org). You type what you would like to have changed or painted, in your own words, and go on drawing. Kriter tries it on a hidden copy, with your layers and Krita's own brushes, and lays the exact result over your canvas. You keep it, say what should be different, or throw it away. Whatever you keep is one step in Krita's history, so one Ctrl+Z takes all of it back.

Your drawing is never made again by an image model. If you ask for a blue balloon, the paint of that balloon turns blue, on the layer that it is on, with its light and shadow. Everything around it stays the same to the pixel, and Kriter checks that before it shows you anything.

## What people typed, and what they got

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/cake.webp" alt="A birthday cake with one striped candle, and the same cake with five candles, evenly spaced, each with its flame." width="100%"><br>
      <sub><b>“hes turning 5!! copy my candle so theres 5 on the cake”</b></sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/house.webp" alt="A child-like house on a green hill under a white sky. Afterwards there are a sky, clouds, windows with bars, a path, flowers and a shadow below the tree." width="100%"><br>
      <sub><b>“make it better”</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/vases.webp" alt="Three vases, of which only the left one is shaded. Afterwards all three are shaded on the same side, in darker shades of their own colours." width="100%"><br>
      <sub><b>“i shaded the left vase already, can you do the other two the same way”</b></sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/sketch.webp" alt="A cat in loose grey pencil lines, and the same cat in clean black ink that follows them." width="100%"><br>
      <sub><b>“ink my sketch. clean black lines on the Ink layer, follow my pencil lines”</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/flowers.webp" alt="One pink flower on the left of a page, and three of them side by side." width="100%"><br>
      <sub><b>“make two more copies of this flower to the right, evenly spaced”</b></sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/balloons.webp" alt="A red balloon between a green and a yellow one. Afterwards it is blue, with the same highlight and the same shadow." width="100%"><br>
      <sub><b>“make the red balloon blue but keep the shading”</b></sub>
    </td>
  </tr>
</table>

These are the words as they were typed, and the pictures as they came out. All of the drawings are in [docs/examples](docs/examples), so you can try the same yourself.

## Some numbers

| | |
|---:|:---|
| **21&nbsp;of&nbsp;22** | requests were right at the first go, asked live in a real Krita with Claude. In the last one the mast of a boat stayed, which is [repaired](docs/story.md#the-boat). A script decides that from the layers of each drawing, not a person and not a model |
| **0.1&nbsp;s** | until you see that it has begun, and **20 s** until half of the results are there. You go on drawing meanwhile |
| **1&nbsp;×&nbsp;Ctrl+Z** | takes back all of an edit, even a painting with 4,210 strokes |
| **600** | random edits in a row, with somebody painting in between, left no wrong pixel |
| **0.15&nbsp;s** | is the longest that the pen had to wait, on an A4 page with 600 dpi. With the processor held at 2.3 GHz it was 0.36 s |
| **6&nbsp;cents** | is what a request costs on average with Claude Opus 5.6, at API prices. With Codex it is about 1 cent. If you have a plan there, it counts towards your quota instead, and so do the reference pictures from Gemini |
| **1,229** | tests, and 162 of them run in a real Krita |

[Testing](docs/testing.md) tells how each of these was measured, and what they don't prove.

## Quick start

You need:

- Arch Linux or CachyOS, with Krita 6.0.5 from their packages
- `sudo pacman -S --needed cmake gcc git uv`
- [Codex](https://github.com/openai/codex) or [Claude Code](https://code.claude.com/docs/en/quickstart), installed and signed in. Kriter thinks with it, and what you ask counts towards your quota there. If you have both, you can switch between them at any time.
- for paintings also Google's [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli), signed in. Gemini makes the reference pictures through it. Everything else works without.
- about 900 MB of disk. No graphics card is needed.

Then:

```sh
git clone https://github.com/ellentane/kriter
cd kriter
python3 install.py
```

That takes about a minute, and you can go on drawing until it asks you to close Krita. Open a drawing afterwards, and the panel is at the lower right.

**Would you rather look at it first?** This opens a Krita of its own, with copies of your brushes and settings. It can't see your files, and nothing gets installed:

```sh
sudo pacman -S --needed bubblewrap
python3 try.py docs/examples/lighthouse.ora
```

`python3 install.py --remove` takes all of it out again. [Using Kriter](docs/using.md) has the rest: updates, settings, and what to do when Krita gets a new version.

## A tour

### It paints, and you can watch

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/paint-still.webp">
    <img src="docs/assets/paint.webp" alt="A speedpaint in Krita. The canvas is toned, a loose sketch appears, large shapes are blocked in from back to front, then light, fur and whiskers follow, stroke by stroke." width="100%">
  </picture>
</p>
<p align="center"><sub>“paint a cat at a window on a rainy evening.” One take in a real Krita, with Claude and Gemini. The painting runs 12 times faster than it was, the wait before it 40 times. Without a camera, Kriter paints one like this in a bit more than a minute, and Claude and Gemini need half a minute before that.</sub></p>

Ask for a painting and Kriter paints one, with Krita's brushes, on a layer in your drawing. It works the way people do when they paint fast: tone the canvas, sketch what goes where, block in what is far away and then what is near, find the light, and spend most of the time where people will look first. The brush stays in one place until that place is good enough, and only then goes on to the next.

Gemini or another image model makes a picture first, and Kriter uses it the way a painter uses a reference. It looks at it, but nothing of it is ever pasted in. [How a painting comes about](docs/speedpaint.md) shows the steps.

<p align="center">
  <img src="docs/assets/painting-cat.webp" alt="A ginger cat on a windowsill between a warm lamp and a blue evening street" width="32.5%">
  <img src="docs/assets/painting-lighthouse.webp" alt="A white lighthouse on a dark cliff in the evening. Its lamp throws a beam over a rough sea." width="32.5%">
  <img src="docs/assets/painting-girl.webp" alt="A girl with a pearl earring and a blue headscarf, looking over her shoulder" width="32.5%">
</p>
<p align="center"><sub>Three more. Every stroke in them was made with one of Krita's brushes. Click one to see it large, or watch how they come about in the <a href="https://github.com/ellentane/kriter/releases/latest">videos of the release</a>.</sub></p>

### Things go as a whole

<p align="center">
  <img src="docs/assets/boat.webp" alt="A harbour with a lighthouse, a small white boat and a large boat with striped sails. Afterwards the large boat is gone with its mast, its pennant and its reflection, and the hills and the horizon go on where it was." width="100%">
</p>

Drawings aren't photos. A mast is a few pixels wide, the boat has a reflection, and a line runs on behind the thing that you want gone. Kriter finds the ink and paint of what you mean, down to the pennant, and takes the shadow or reflection along. What was behind it is filled in on the layer where it belongs, and a line that it had interrupted is drawn on in its own width and colour.

### New colours keep the light

<p align="center">
  <img src="docs/assets/colours.webp" alt="The yellow hat of a gnome, and the same hat in red, green, blue, purple, pink, black and white. The folds, the outlines, the snowflakes in front of it and the white trim are the same in all of them." width="100%">
</p>

A new colour isn't poured over the old one. Highlights stay highlights, folds stay folds and black lines stay black. Only the paint of the thing that you mean changes, even if its neighbour has the same colour.

### It helps you draw, too

<table>
  <tr>
    <td width="66%" valign="top">
      <img src="docs/assets/dinosaur.webp" alt="A dinosaur in blue outlines with eight small gaps, which are ringed in pink. Afterwards all eight are closed." width="100%"><br>
      <sub><b>“my lines have little gaps and the paint bucket spills everywhere, can u close them pls”</b> The rings are only here, to show the gaps.</sub>
    </td>
    <td width="34%" valign="top">
      <img src="docs/assets/locked.webp" alt="The Kriter panel. The question is “why cant i draw on this??”, and the answer: The selected ‘Lines’ layer is locked. Click the padlock next to it in the Layers panel to unlock it and draw." width="100%"><br>
      <sub>Sometimes the answer is only a sentence.</sub>
    </td>
  </tr>
</table>

It can ink your pencil sketch along your own lines, close the gaps that let the paint bucket leak, set up vanishing points that your brush snaps to, sort your layers, or explain what is going on.

### It is careful with your drawing

- **You see it first.** What lies over the canvas is what you get, pixel for pixel.
- **You never wait for it.** Go on drawing while it works. Where you have painted in the meantime, your strokes stay.
- **One Ctrl+Z.** A painting with four thousand strokes is one step.
- **A safety copy** of the drawing is made before anything changes.
- **Private drawings.** Switch that on, and nothing of the drawing leaves your computer.

[How your drawing stays safe](docs/safety.md) goes through what happens when Krita crashes, what is sent where, and what isn't.

## How it works

```mermaid
flowchart LR
    you(["you"]) -->|"your words"| panel
    subgraph krita ["Krita"]
        panel["panel<br/>(Python)"] <--> helper["helper<br/>(C++)"]
        helper <-->|"what differs,<br/>as one step"| drawing[("your<br/>drawing")]
        helper <--> copy[("hidden<br/>copy")]
        helper -->|"preview"| canvas["your canvas"]
    end
    panel <-->|"orders"| worker["worker<br/>finds, fills, paints"]
    worker <--> models["four small models<br/>on your processor"]
    worker <-->|"your words, a list of layers,<br/>one picture"| thinks["Codex or<br/>Claude Code"]
    worker <-->|"for a painting:<br/>what it should show"| gemini["Gemini, through<br/>Antigravity"]
```

The model behind Codex or Claude Code sees your words, a list of your layers and one picture. It answers with a short plan, like *remove the boat in this box, with the reflection below it*. It never touches a pixel. The worker, a program of its own outside Krita, works out which pixels are meant and changes them on the hidden copy. The helper is a small C++ library in Krita. It draws the preview into the canvas and hands the finished edit over in one step.

[Architecture](docs/architecture.md) follows a request through all of this.

## Limits

- **Arch Linux and CachyOS only.** The helper is built for exactly your Krita. The AppImage and the Flatpak don't work yet, and other systems haven't been tried.
- **8-bit RGB and paint layers only.** Kriter says so when a drawing has other colours. It leaves vector and file layers alone.
- **It plans without a second look.** The model sees your drawing once, before the change. Kriter measures the result, but nobody judges whether it is pretty. That is up to you.
- **Large holes are filled softly.** What was behind a big thing in a painting comes back without brushwork.
- **Shadows stay behind when a thing is moved.** They only go along when it is removed. If a shadow or a beam of light from somewhere else falls on a part of the thing, it gets a gap there.
- **Fur, single hairs and busy patterns** like brick walls can leave a few pixels behind.
- **Paintings need somebody who makes a reference picture.** Claude can look at pictures but not make any, so this takes [Gemini or another image model](docs/using.md#paintings).

## Documentation

| | |
|---|---|
| [Using Kriter](docs/using.md) | what you can ask for, every button, settings, updates, and what the messages mean |
| [How a painting comes about](docs/speedpaint.md) | the stages of a speedpaint, and what was learned from people who paint them |
| [How your drawing stays safe](docs/safety.md) | copies, undo, crashes, and exactly what leaves your computer |
| [Architecture](docs/architecture.md) | panel, helper, worker and models, and the way of a request through them |
| [Testing](docs/testing.md) | throwaway Kritas, a thousand tests, and 600 edits while somebody paints |
| [How it got here](docs/story.md) | what was tried, what was measured, and what went wrong |

[CONTRIBUTING.md](CONTRIBUTING.md) tells how to work on Kriter without risking your own Krita, and [CHANGELOG.md](CHANGELOG.md) what is in each version.

## Credits and licence

Kriter is made for [Krita](https://krita.org) and paints with its brushes. It thinks with [Codex](https://github.com/openai/codex) or [Claude Code](https://code.claude.com/docs), and its reference pictures come from Gemini, through [Antigravity](https://antigravity.google/). On your computer it finds things with [SAM 2.1](https://github.com/facebookresearch/sam2), fills holes with [LaMa](https://github.com/advimman/lama), judges distances with [Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2), and sees what a picture is about with [U²-Net](https://github.com/xuebinqin/U-2-Net). The cat is a cousin of the one in [Meowcode](https://github.com/ellentane/meowcode) and descends from [oneko](https://en.wikipedia.org/wiki/Neko_(software)).

It is an independent project. The Krita Foundation, OpenAI, Anthropic and Google have nothing to do with it.

Licensed under the [GPL, version 3 or later](LICENSE), like Krita itself.

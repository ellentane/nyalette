<h1 align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/name-still.webp">
    <img src="docs/assets/name.webp" alt="Nyalette" width="86%">
  </picture>
</h1>

<p align="center">
  <b>She paints in your Krita, and she changes only what you ask for.</b><br>
  <a href="https://ellentane.github.io/nyalette/">Drag through her paintings, stroke by stroke</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-GPL--3.0--or--later-DB3F78" alt="Licence: GPL-3.0-or-later"></a>
  <a href="https://krita.org"><img src="https://img.shields.io/badge/Krita-6.0.5-E5B62C" alt="Krita 6.0.5"></a>
  <img src="https://img.shields.io/badge/platform-Arch%20%7C%20CachyOS-2B2145" alt="Platform: Arch Linux and CachyOS">
  <a href="https://github.com/ellentane/nyalette/actions/workflows/ci.yml"><img src="https://github.com/ellentane/nyalette/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/herself-still.webp">
    <img src="docs/assets/herself.webp" alt="Somebody types “paint a self-portrait” into a panel in Krita. Nyalette sketches herself in blue, draws the lines in ink, and lays colours, shadows and light below them, until she looks over the edge of the picture with flat ears. Then somebody presses Keep." width="100%">
  </picture>
</p>
<p align="center"><sub>“paint a self-portrait”. Krita, the panel and every stroke are real. What she says is shortened from an answer that Claude gave earlier, and Gemini had made the reference picture beforehand.</sub></p>

Nyalette is a drawing partner that lives in [Krita](https://krita.org). Type what you would like to have painted or changed, in your own words, and go on drawing. She works on a hidden copy, with your layers and Krita's own brushes, and lays the exact result over your canvas. You keep it, say what should be different, or throw it away.

## Five ways to paint

<p align="center">
  <img src="docs/assets/styles.webp" alt="The same grumpy wild cat five times, side by side: realistic, as an anime drawing with angry brows, in thick oil paint, in watercolour, and in black ink with yellow eyes." width="100%">
</p>
<p align="center"><sub>One manul, five ways. He didn't like any of them.</sub></p>

Each style has its own order of work and its own brushes: washes from light to dark, thick paint on top of thin, lines before colour. [Five ways to paint](docs/styles.md) shows how they come about, and how they did against each other.

<p align="center">
  <a href="https://ellentane.github.io/nyalette/"><img src="docs/assets/wall.webp" alt="Ten paintings on a wall: a red dragon above a snowy valley, a sunken galleon with a diver and a turtle, a yellow train at a seaside station, three horses in the surf, a snowy volcano behind cherry blossoms, an old fisherman with a pipe, a noodle stall in the rain, a lobster with a glass of wine, an ink dragon in storm clouds, and a whale below northern lights." width="100%"></a>
</p>
<p align="center"><sub>Ten of the more than 50 paintings on <a href="https://ellentane.github.io/nyalette/">the website</a>, where you can play each of them back from the blank canvas and hold a magnifying glass over the brushwork. The picture to paint after came from Gemini for the red dragon, from Anima for the train and the noodle stall, and from Z-Image Turbo for the others.</sub></p>

Gemini or another image model makes a picture first, and Nyalette paints after it, the way a painter works from a reference. Nothing of it is ever pasted in. [How a painting comes about](docs/speedpaint.md) tells what she learned from watching people.

## She paints your doodles

<p align="center">
  <img src="docs/assets/doodle-dragon.webp" alt="A line doodle of a dragon with one wing on a mountain below a round sun, and the same dragon painted: green with a glowing orange wing, on a snowy peak in front of the setting sun." width="100%"><br>
  <sub><b>“an epic painting of my dragon”</b></sub>
</p>
<p align="center">
  <img src="docs/assets/doodle-moon-cat.webp" alt="A line doodle of a cat with closed eyes on a crescent moon, and the same cat as an anime painting: white, on a glowing moon above clouds and a small town." width="100%"><br>
  <sub><b>“make my doodle into a beautiful anime illustration”</b></sub>
</p>

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/doodle-hill-house.webp" alt="A line doodle of a round house on a hill with a path, a tree, a cloud and the sun, and the same scene in watercolour with a thatched cottage and a pink evening sky." width="100%"><br>
      <sub><b>“paint this in watercolor please”</b></sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/doodle-mushroom.webp" alt="A line doodle of a mushroom with a door, a window and a chimney, and the same mushroom as a real little house in a forest." width="100%"><br>
      <sub><b>“make this look real!”</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/doodle-whale.webp" alt="A line doodle of a spouting whale above waves with a little sailing boat, and the same whale in oil in a stormy sea at sunset." width="100%"><br>
      <sub><b>“turn this into a dramatic oil painting”</b></sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/doodle-koi.webp" alt="A line doodle of two simple fish between two round shapes, and the same fish as carp in ink between two lily pads." width="100%"><br>
      <sub><b>“ink painting of these fish, japanese style”</b></sub>
    </td>
  </tr>
</table>

The painting follows your lines and gets layers of its own. Your doodle isn't erased, only hidden below. All six came out like this at the first try. The doodles are from a test, where a script draws them.

## She changes your own drawings, too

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
      <img src="docs/assets/balloons.webp" alt="A red balloon between a green and a yellow one. Afterwards it is blue, with the same highlight and the same shadow." width="100%"><br>
      <sub><b>“make the red balloon blue but keep the shading”</b></sub>
    </td>
  </tr>
</table>

No image model makes your drawing again. If you ask for a blue balloon, the paint of that balloon turns blue, on the layer that it is on. She can also take a boat out together with its mast and its reflection, ink your pencil sketch along your own lines, close the gaps that let the paint bucket leak, set up vanishing points that your brush snaps to, or just tell you why you can't draw on this layer. [Using Nyalette](docs/using.md) has the whole list, and all of these drawings are in [docs/examples](docs/examples).

## Your drawing is safe with her

| | |
|---:|:---|
| **0** | pixels change outside of what you asked for. She checks that before she shows you anything |
| **1&nbsp;×&nbsp;Ctrl+Z** | takes back all of an edit, even a painting with 47,469 strokes |
| **600** | random edits in a row, with somebody painting in between, left no wrong pixel |

You see every change over your canvas before it is in your drawing, and a safety copy is made first. Where you have gone on painting in the meantime, your strokes stay. If you mark a drawing as private, nothing of it leaves your computer. [How your drawing stays safe](docs/safety.md) goes through crashes, undo and what is sent where, and [Testing](docs/testing.md) tells how each number was measured.

## Quick start

You need:

- Arch Linux or CachyOS, with Krita 6.0.5 from their packages
- `sudo pacman -S --needed cmake gcc git uv`
- [Codex](https://github.com/openai/codex) or [Claude Code](https://code.claude.com/docs/en/quickstart), installed and signed in. Nyalette thinks with it. With Claude Opus 5.6 a request costs about 6 to 8 cents at API prices; if you have a plan, it counts towards your quota there.
- for paintings also Google's [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli), signed in. Gemini makes the reference pictures through it.
- about 1 GB of disk. No graphics card is needed.

```sh
git clone https://github.com/ellentane/nyalette
cd nyalette
python3 install.py
```

That takes about a minute, and you can go on drawing until it asks you to close Krita. Open a drawing afterwards, and she is at the lower right. `python3 install.py --remove` takes all of it out again.

**Would you rather look first?** This opens a Krita of its own, with copies of your brushes and settings. It can't see your files, and nothing gets installed:

```sh
sudo pacman -S --needed bubblewrap
python3 try.py docs/examples/lighthouse.ora
```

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
- **8-bit RGB and paint layers only.** Nyalette says so when a drawing has other colours. It leaves vector and file layers alone.
- **She plans without a second look.** The model sees your drawing once, before the change. Nyalette measures the result, but nobody judges whether it is pretty. That is up to you.
- **Large holes are filled softly.** What was behind a big thing in a painting comes back without brushwork.
- **Shadows stay behind when a thing is moved.** They only go along when it is removed. If a shadow or a beam of light from somewhere else falls on a part of the thing, it gets a gap there.
- **Fur, single hairs and busy patterns** like brick walls can leave a few pixels behind.
- **Paintings need somebody who makes a reference picture.** Claude can look at pictures but not make any, so this takes [Gemini or another image model](docs/using.md#paintings).

## Documentation

| | |
|---|---|
| [Using Nyalette](docs/using.md) | what you can ask for, every button, settings, updates, and what the messages mean |
| [How a painting comes about](docs/speedpaint.md) | the stages of a speedpaint, and what was learned from people who paint them |
| [Five ways to paint](docs/styles.md) | realistic, anime, oil, watercolour and ink: how each is painted, and how good it is |
| [How your drawing stays safe](docs/safety.md) | copies, undo, crashes, and exactly what leaves your computer |
| [Architecture](docs/architecture.md) | panel, helper, worker and models, and the way of a request through them |
| [Testing](docs/testing.md) | throwaway Kritas, a thousand tests, and 600 edits while somebody paints |
| [How it got here](docs/story.md) | what was tried, what was measured, and what went wrong |

[CONTRIBUTING.md](CONTRIBUTING.md) tells how to work on Nyalette without risking your own Krita, and [CHANGELOG.md](CHANGELOG.md) what is in each version.

## Credits and licence

Nyalette is made for [Krita](https://krita.org) and paints with its brushes. It thinks with [Codex](https://github.com/openai/codex) or [Claude Code](https://code.claude.com/docs), and its reference pictures come from Gemini, through [Antigravity](https://antigravity.google/). On your computer it finds things with [SAM 2.1](https://github.com/facebookresearch/sam2), fills holes with [LaMa](https://github.com/advimman/lama), judges distances with [Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2), and sees what a picture is about with [U²-Net](https://github.com/xuebinqin/U-2-Net). The name on top is set in [Dela Gothic One](https://github.com/syakuzen/DelaGothic) and painted over by Nyalette.

It is an independent project. The Krita Foundation, OpenAI, Anthropic and Google have nothing to do with it.

Licensed under the [GPL, version 3 or later](LICENSE), like Krita itself.

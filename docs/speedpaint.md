# How a painting comes about

<p align="center">
  <img src="assets/stages.webp" alt="Eight moments of one painting: the toned canvas, a loose sketch of a cat at a window, large flat shapes for the wall, the street and the cat, then more and more light, fur and lamps, and at last the finished picture." width="100%">
</p>
<p align="center"><sub>One painting at eight moments, from the toned canvas to the last accents.</sub></p>

The first version of this went over the whole picture again and again, with a smaller brush each time. The result was fine, but the video looked like a photo that loads. Nobody paints like that.

So before the second version, there was a lot of watching: about a hundred pages and videos in which painters explain how they work, some thirty studies, and eight recordings that were measured step by step.

## What people do, and Nyalette does now

1. **Get rid of the white.** [James Gurney](https://www.internationalartist.com/issues/166/The-Blast-Rule), [Amir Zand](https://web.archive.org/web/20191209053827/https://3dtotal.com/tutorials/t/speed-painting-a-cyberpunk-city-amir-zand-photoshop-2d) and many others begin with a stain or a fill. Nyalette tones the canvas with about twenty very large strokes.
2. **Sketch loosely**, only to see what goes where. The sketch disappears later.
3. **Block in big shapes, from far to near.** The sky goes right through behind the tree, and the tree is painted over it. In [294 recorded acrylic paintings](https://arxiv.org/abs/2409.20556) that is the usual order.
4. **Stay in one place.** People work on one or two areas at a time, and the next stroke begins close to the last one and runs in the same direction.
5. **Hold the contrast back.** The strongest lights and darks come last. Until then all colours are at about 70% of their strength.
6. **Detail where people look**, and nowhere else. [David Revoy](https://www.davidrevoy.com/article829/krita-speedpainting-timelapse-the-run) about one of these paintings: "only a small part of the artwork was detailed: the characters". Nyalette never works out more than a third of the picture.
7. **Use brushes that feel too big**, and only a few of them. Nyalette has six.
8. **Accents at the end:** the brightest and the darkest spots, whiskers, a glint in the eye.

## The guide

Nyalette doesn't compose. Gemini or [another image model](using.md#paintings) makes a picture from your description first, and Nyalette paints after it, the way a painter works from a reference. Three small models look at that picture and tell what is in it, how far away everything is, and what it is about. That is how Nyalette knows what lies behind what, and where the detail belongs.

**Nothing of the guide gets into your drawing.** All that arrives there are strokes of Krita's own brushes, 1,600 to 5,000 of them. If the guide is dull, the painting is dull.

That goes wrong now and then. In 33 of 39 test pictures the detail went to the subject. In the other six the subject was small, and something beside it got the care.

If you ask for your own drawing to look real, the image model gets a picture of it, and the painting follows your outlines. Paper that you left empty stays empty.

A single thing with nothing around it gets a clean outline. Whatever is thin on it, like legs, whiskers and strings, is drawn with a pen, each line in one go.

## Does it look human?

Three measures tell people from machines: how often a stroke leads away from the finished picture, how often a place is painted over, and how differently in time the places are finished.

| | People | First version, a cat | Now, the same cat | A fox in the snow | A lighthouse |
|---|---|---|---|---|---|
| steps that lead away from the finished picture | 2.9–8.8% | 0% | 1.7% | 5.0% | 1.3% |
| times that a place is changed | 3–7 | 4 | 3 | 2 | 3 |
| half of the places are finished after | 28–99% of the time | 19% | 29% | 42% | 21% |

So it is on the way and not there yet: five of the nine new numbers are within the range of the people. The lighthouse stands in a dark evening, and there a toned canvas is already close to the finished picture. **A face that fills everything is the hardest.** It is right too early, because there is no far and near to work through.

One thing is left out on purpose. People make mistakes in view of the camera, move an arm and paint it again. Nyalette could pretend to do that, but it doesn't.

## Four of them

<p align="center">
  <img src="assets/painting-cat.webp" alt="A ginger cat on a windowsill between a warm lamp and a blue evening street" width="49%">
  <img src="assets/painting-lighthouse.webp" alt="A white lighthouse on a dark cliff in the evening. Its lamp throws a beam over a rough sea." width="49%">
  <img src="assets/painting-fox.webp" alt="A wide snowy slope under a dark grey sky, with a small fox walking along its edge" width="49%">
  <img src="assets/painting-girl.webp" alt="A girl with a pearl earring and a blue headscarf, looking over her shoulder" width="49%">
</p>

The fox was painted after [a photo from Yellowstone National Park](https://commons.wikimedia.org/wiki/File:A_red_fox_runs_the_ridgeline_near_Buffalo_Plateau_Trail_\(47953941182\).jpg) and the girl after [Vermeer](https://commons.wikimedia.org/wiki/File:1665_Girl_with_a_Pearl_Earring.jpg), both in the public domain. The guides of the cat and the lighthouse came from image models, as they do when you ask. The one of the lighthouse is by Gemini.

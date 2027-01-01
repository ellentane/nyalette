# How a painting comes about

<p align="center">
  <img src="assets/stages.webp" alt="Eight moments of one painting: the toned canvas, a loose sketch of a boat in front of a wave, large flat shapes for sky, wave and boat, then more and more light, spray and ropes, and at last the finished picture." width="100%">
</p>
<p align="center"><sub>One painting at eight moments, from the toned canvas to the last accents.</sub></p>

The first version of this went over the whole picture again and again, with a smaller brush each time. The result was fine, but the video looked like a photo that loads. Nobody paints like that.

So before the second version, there was a lot of watching: about a hundred pages and videos in which painters explain how they work, some thirty studies, and eight recordings that were measured step by step.

## What people do, and Nyalette does now

1. **Get rid of the white.** [James Gurney](https://www.internationalartist.com/issues/166/The-Blast-Rule), [Amir Zand](https://web.archive.org/web/20191209053827/https://3dtotal.com/tutorials/t/speed-painting-a-cyberpunk-city-amir-zand-photoshop-2d) and many others begin with a stain or a fill. Nyalette tones the canvas with about twenty very large strokes, in the picture's own colours and a warm grey. She never begins darker than a middle tone: in all eight recordings the first layer was about as light as the finished picture or lighter.
2. **Sketch loosely**, only to see what goes where. The sketch disappears later.
3. **Block in big shapes, from far to near.** The sky goes right through behind the tree, and the tree is painted over it. In [294 recorded acrylic paintings](https://arxiv.org/abs/2409.20556) that is the usual order.
4. **Stay in one place.** People work on one or two areas at a time, and the next stroke begins close to the last one and runs in the same direction.
5. **Hold the contrast back.** The strongest lights and darks come last. Until then all colours are at about 60% of their strength.
6. **Most detail where people look.** [David Revoy](https://www.davidrevoy.com/article829/krita-speedpainting-timelapse-the-run) about one of these paintings: "only a small part of the artwork was detailed: the characters". Nyalette works out the whole picture, because a sky or a street that stays a blob looks unfinished. But only the subject gets the finer brushes, and only eyes and the like the finest.
7. **Use brushes that feel too big**, and only a few of them. Nyalette has eight. One of them carries no paint and only blends, for skies, water and skin.
8. **Accents at the end:** the brightest and the darkest spots, whiskers, a glint in the eye.

## The guide

Nyalette doesn't compose. Gemini or [another image model](using.md#paintings) makes a picture from your description first, and Nyalette paints after it, the way a painter works from a reference. Three small models look at that picture and tell what is in it, how far away everything is, and what it is about. That is how Nyalette knows what lies behind what, and where the detail belongs.

**Nothing of the guide gets into your drawing.** All that arrives there are strokes of Krita's own brushes, 8,000 to 27,000 of them in twelve test pictures, and each took one and a quarter to just over two and a half minutes. If the guide is dull, the painting is dull.

That goes wrong now and then. In 33 of 39 test pictures the detail went to the subject. In the other six the subject was small, and something beside it got the care.

If you ask for your own drawing to look real, the image model gets a picture of it, and the painting follows your outlines. Paper that you left empty stays empty.

A single thing with nothing around it gets a clean outline. Whatever is thin on it, like legs, whiskers and strings, is drawn with a pen, each line in one go.

## Does it look human?

Three measures tell people from machines: how often a stroke leads away from the finished picture, how often a place is painted over, and how differently in time the places are finished. Twelve test pictures, painted by version 1.1 and by this one, next to eight recordings of people:

| | People | Version 1.1 | Now |
|---|---|---|---|
| steps that lead away from the finished picture | 2.9–8.8% | 0.8–3.8% | 0–3.8% |
| pictures within the range of people | | 3 of 12 | **1 of 12** |
| times that a place is changed | 3–7 | 2–4 | 2–4 |
| pictures within the range of people | | 11 of 12 | 10 of 12 |
| half of the places are finished after | 28–99% of the time | 8–50% | 23–50% |
| pictures within the range of people | | 8 of 12 | 10 of 12 |

In how she moves over the canvas and in when things get finished, Nyalette is within the range of people almost every time. What gives her away is the first line. People find their picture on the way, try something and cover it again. Nyalette knows from the first stroke where she is going, and since she paints more detail, she takes even fewer detours than before.

One thing is left out on purpose. People make mistakes in view of the camera, move an arm and paint it again. Nyalette could pretend to do that, but she doesn't.

## Four of them

<p align="center">
  <img src="assets/painting-cat.webp" alt="A ginger cat on a windowsill between a warm lamp and a blue evening street" width="49%">
  <img src="assets/painting-lighthouse.webp" alt="A white lighthouse on a dark cliff in the evening. Its lamp throws a beam over a rough sea." width="49%">
  <img src="assets/painting-forest.webp" alt="A tiny house with a lit window between the roots of a huge mossy oak, and a deer that drinks from a brook in front of it" width="49%">
  <img src="assets/painting-girl.webp" alt="A girl with a pearl earring and a blue headscarf, looking over her shoulder" width="49%">
</p>

The girl was painted after [Vermeer](https://commons.wikimedia.org/wiki/File:1665_Girl_with_a_Pearl_Earring.jpg), whose picture is in the public domain. The guides of the other three came from image models, as they do when you ask, those of the lighthouse and the forest from Gemini.

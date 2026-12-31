# How it got here

The short version, with the parts that went wrong left in. Until version 1.1 it was called Kriter. Here it has its new name from the start.

## A plugin that drove Krita by its menus

Before Nyalette there was an experiment: a plugin in which a model saw the drawing and answered with a list of menu commands, brush strokes and layer changes. Then it got 22 ordinary requests, worded the way people type, and a script measured what came out.

| | The experiment | Version 1.0 |
|---|---|---|
| requests that were right | 16 of 22 | 21 of 22 ([the last one](#the-boat)) |
| waiting, on average | 75 s | 23 s |
| cost of a request, at API prices | $0.10 | $0.06 with Claude, about $0.01 with Codex |
| edits that one Ctrl+Z took back | 1 of 17 | 21 of 21 |

Of the 538 menu commands that it offered the model, 172 did nothing at all, and some opened a dialog that blocked everything after it. "Remove the apple" was refused, because "a copy or reframe must come first". And every edit had to be approved without having seen it. The most telling number was the one about undo. A tool that you can't take back is a tool that you don't dare to use.

Nothing of that plugin is left in Nyalette. What stayed are the 22 requests.

## Questions that an experiment can answer

Instead of arguing about the design, there was a small throwaway program for each option, and all of them got the same requests.

- **Should the model repeat its plan once you agree?** The experiment did that. It cost a second wait, and because brushes have chance built in, even the same plan gives another picture. Now Nyalette draws once, on a hidden copy, and hands over *those pixels*.
- **Should the model look at the result and correct itself?** When its plan was good, that took 5 to 41 seconds more and improved nothing. When the plan was wrong, it helped. So it is one plan for now, checks that measure instead of looking, and one more try if they fail. A second look is an idea for later.
- **How do you find "the eye" in a drawing?** Following connected lines fails where the eye touches something. A model that outlines things is right to about five pixels, which is too coarse for ink. Of 20 things with known outlines, the first way got 47% right, the second 74%, and both together 90%.
- **Python, C++ or a fork of Krita?** Python can't put an edit into one undo step, and it can't draw with pressure. A fork can do everything, but then you would have to keep up with Krita forever. So it became Python with one small C++ library.

## The helper that crashed after 71 edits

The first helper passed every test. So did the second. Then came a test that makes one edit after the other in the same Krita, takes them back and compares. The first helper took Krita down after about 71 edits, the second after about 83. It had put changes into Krita's history while Krita was still putting the picture together in the background. The third one goes through Krita's own way for such changes, which also turned out to be three times faster.

Since then no version is finished before it has made hundreds of random edits while somebody paints.

It also taught Nyalette some caution. The helper is loaded only into the Krita that it was built for, and if Krita ever ends while it is at work, it stays off until you say otherwise.

## A photo that loads

The first speedpaints were good pictures and bad videos. They went over the whole canvas again and again, finer each time, and looked like a photo that loads. So there was a lot of reading about how people really paint, eight recordings that were measured step by step, and a new painter that works from far to near, stays in one place, and leaves the light for the end. [That story](speedpaint.md) has a page of its own.

## Programs that phoned home

A test that writes down every name a program looks up was meant as a formality. It found two at once, and a third when Claude came along. The library that runs the small models reports to Microsoft, on Linux too. Codex looks for plugins on the net each time it starts, and Claude Code fetches settings and reports how it is used. All of that is switched off now, and the test stays.

## The boat

One of the 22 requests held out until the end: *can u take out the boat with the stripy sail? i only want the little one there*. Nyalette had long been able to take the boat out cleanly, but its reflection stayed on the water. A reflection isn't part of the boat for a model that outlines things, and it has no edge at which it ends. Now the model says where it is, and Nyalette measures how it fades to find out where to stop.

Then came the last test before 1.0: all 22 again, live, this time with Claude. The reflection went, and the mast stayed. Claude had been careful and named the two narrow strips of sky beside the mast as something to keep. Nyalette looked for a thing in there, found the mast, and left it standing in the water. Now what it finds has to be where it was told to look. With the same answer from Claude, the boat goes as a whole.

The script still doesn't call it right. In a patch of water beside the reflection, the blue is up to 5 of 255 steps different from before. Nobody can see that, but the rule says not one pixel.

## A tool that takes any picture

In 1.0 only those could have a painting who knew the address of an image model, and that is hardly anybody. Gemini makes pictures, and Google's Antigravity has a tool for it. So Antigravity got an agent that has this tool and no other, which looked safe.

It wasn't. The tool also takes the path of a picture to start from. In a test a private one from another folder went along, although reading files was forbidden: that rule is only for the tools that read files. Now a hook writes the call itself, and whatever the model wanted to put in there is gone. The test stays, too.

## The rock and the lighthouse

One of the first pictures from Gemini was a lighthouse on a cliff, and Nyalette painted a beautiful cliff. The lighthouse stayed a few rough strokes. It was small, smooth and far away, and Nyalette took that for unimportant.

A better rule was quickly written. In the 22 pictures that it was made with, it found the subject 17 times instead of 14. Then it got 17 pictures that it had never seen, and there it was 8 times instead of 7. So it had learnt those 22 pictures and little else. The rule went, and a small model came that has learnt from people what they call the subject of a picture. Now it is 33 of all 39 instead of 21.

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

Then came the last test before 1.0: all 22 again, live, this time with Claude. The reflection went, and the mast stayed. Claude had been careful and named the two narrow strips of sky beside the mast as something to keep. Nyalette looked for a thing in there, found the mast, and left it standing in the water. Now what she finds has to be where she was told to look. With the same answer from Claude, the boat goes as a whole.

The script still doesn't call it right. In a patch of water beside the reflection, the blue is up to 5 of 255 steps different from before. Nobody can see that, but the rule says not one pixel.

## A tool that takes any picture

In 1.0 only those could have a painting who knew the address of an image model, and that is hardly anybody. Gemini makes pictures, and Google's Antigravity has a tool for it. So Antigravity got an agent that has this tool and no other, which looked safe.

It wasn't. The tool also takes the path of a picture to start from. In a test a private one from another folder went along, although reading files was forbidden: that rule is only for the tools that read files. Now a hook writes the call itself, and whatever the model wanted to put in there is gone. The test stays, too.

## The rock and the lighthouse

One of the first pictures from Gemini was a lighthouse on a cliff, and Nyalette painted a beautiful cliff. The lighthouse stayed a few rough strokes. It was small, smooth and far away, and Nyalette took that for unimportant.

A better rule was quickly written. In the 22 pictures that it was made with, it found the subject 17 times instead of 14. Then it got 17 pictures that it had never seen, and there it was 8 times instead of 7. So it had learnt those 22 pictures and little else. The rule went, and a small model came that has learnt from people what they call the subject of a picture. Now it is 33 of all 39 instead of 21.

## The sky with the blobs

In 1.1 the lighthouse was finally as good as its cliff, and now the sky behind it stood out. It had blobs. So twelve paintings were laid over the pictures that they follow, edge by edge. A third of the fine edges had got lost, and a tenth of those in the painting had never been in the picture.

All three reasons had been put in on purpose. Nyalette asked for pictures that are soft and simple away from the subject. Small brushes only went where people look first, and only for a fixed number of strokes. And none of its eight brushes could blend. Now the number of small strokes follows from how much there is to paint, everywhere. A painting has four times as many of them, takes up to two and a half minutes, and keeps 97% of the fine edges.

On the way, something showed that no number had told. The brush stays in one place until that place is good enough, and in a sky with many colours it was never good enough. In the first layer 171 strokes went over the same 15% of the sky, while the rest waited. Now a first layer covers every place once.

Fresh Claude sessions that knew nothing of this compared old and new, sixteen pairs, each in both orders. The new one won all sixteen. They also said what they missed: brushwork. It looked like a photo to some of them. Whoever wants to see the paint can now ask for [oil, watercolour or ink](styles.md).

## Forty cat girls and a manul

Nyalette was to have a face. Gemini drew forty suggestions, and all of them were the same pretty girl with cat ears in other clothes. Nobody would have known her again.

More clothes didn't help. What helped was to decide first who she is. A manul is a wild cat from the steppe with a flat head, low ears and a look as if you had just walked in without knocking. So Nyalette is a woman in her thirties who thinks of herself as a great and dignified painter, while the rest of her is a cat. She looks over the edge of a table and is sure that nobody can see her. Her floor is cold, so she stands on her own tail. The tail has been in the paint again, and she says that this was intended. Her face never shows any of it. Her ears do, and that is how you can tell in the panel what is going on.

## Theatre

Version 2.0 painted well, and nobody would have taken it for a person. It never drew a guideline, never turned the canvas, never went near and never took anything back. So these things were added. A program now mirrored the picture four times, circled six things with the lasso and undid 40% of its sketch, because recordings of designers had shown that.

The first person who saw the films turned them down: robotic, and theatrical. Each of these gestures was then switched off in turn, and the painting came out the same to the last pixel. They had no reason, and it showed. All of it was thrown away.

What was missing was not the gestures but what causes them. Nyalette had the finished picture in her head, exactly. Somebody who knows where everything is needs no guideline. So now she gets an idea of the picture that is a little wrong, and a hand that misses. She has no list of things to do. She looks at what is there, something bothers her, and she goes and changes that.

After that, the faults told where to look. She painted details from so far away that her strokes were 3 mm long on a tablet, so she learned to go near. She drew parts of the sketch that were off her own screen, because nothing had told her that she can't see them. And Codex or Claude, who now and then looks along, had said five times that a blue patch wrecks the picture, while she kept filling small holes: she heard it, but it had no consequences. Now what bothers her most comes first.

In the blind tests that came with every change, she was first taken for a person in 1 of 6 clips of painting, and at the end in 5 of 15. For her drawings it is 11 of 15. The judges were still surer about the real painters. So her drawing often passes, and painting like a person is still ahead of her.

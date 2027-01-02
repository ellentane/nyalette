# The website

One page in plain HTML, CSS and JavaScript. It loads nothing from other addresses and has nothing to build. To see it on your computer:

```bash
python3 website/show.py
```

| File | What it does |
|---|---|
| `index.html`, `style.css` | the page |
| `page.js` | the rooms, the close-up view, the sliders |
| `easel.js` | one painting: her screen, the time line that she sits on, what she mutters, the magnifying glass |
| `watch.js` | plays what happened on her screen, for paintings that she has made like a person |
| `player.js` | plays all others |
| `watch.py`, `pack.py` | turn a recording into the files that the page needs, the first for `watch.js` and the second for `player.js` |
| `paintings/list.json` | what hangs in which room, what it is called, who drew what it follows, and what she says about it |
| `paintings/NAME.json`, `NAME.bin` | the strokes, and pictures of the canvas in between |
| `paintings/NAME.webp`, `NAME-film.webp`, `NAME-large.webp`, `NAME-guide.webp` | the painting on the wall, ten stages of it for when the mouse is on it, all its pixels for the magnifying glass, and the picture that it follows |
| `pictures/` | she in six moods and from behind, before and after for the sliders, the film of her in Krita |
| `fonts/` | Dela Gothic One and Zen Kaku Gothic New, both under the Open Font License, with only the letters of western European languages |

## Over her shoulder

While she paints like a person, a recording has everything that happens on her screen: each stroke with the pixels before and after it, each undo, where she looks, and what she says. `watch.py` keeps all strokes, also those that she takes back, every change of the view, and about seventy pictures of the canvas. None of them is from a moment when something is there that will be taken back.

The page puts her screen together from that. It draws the canvas as she had it in front of her, near or far, turned or mirrored. A stroke uncovers the next real picture while it grows. Where another one comes on top before that, or if she is going to take it back, it is drawn in its own colour instead, so at these moments the page is close to what was there, and not exact.

Two hours of hers play in a hundred seconds. Her pauses are cut to half a second, and the sketch gets a fifth of the time, although it is only a fiftieth of her work.

## How the other paintings play

A recording has every stroke that Krita has drawn, and real pictures of the canvas in between. `pack.py` keeps about forty of those, each only where something has changed.

When you drag the time line, the page puts the last real picture before that moment on the canvas and then draws the strokes that came after it. Each stroke uncovers the next real picture. So thick paint and watercolour look the way Krita painted them, although the page knows nothing about brushes.

`tests/worker/test_website.py` and `test_watch.py` check that the files are what was recorded, that every file the page asks for is there, and that the page needs no other address.

## Putting it online

`.github/workflows/website.yml` does that with every change on `main`, but only while the repository is public, because GitHub's free plan has websites for nothing else. The first time somebody has to switch it on: Settings, Pages, Source: GitHub Actions.

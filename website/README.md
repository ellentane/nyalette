# The website

One page in plain HTML, CSS and JavaScript. It loads nothing from other addresses and has nothing to build. To see it on your computer:

```bash
python3 website/show.py
```

| File | What it does |
|---|---|
| `index.html`, `style.css` | the page |
| `page.js` | the rooms, the close-up view, the sliders |
| `easel.js` | one painting on its easel: her tail in the time line, her head over the edge, the magnifying glass |
| `player.js` | plays a painting |
| `pack.py` | turns a recording into the files that the page needs |
| `paintings/list.json` | what hangs in which room, what it is called, who drew what it follows, and what she says about it |
| `paintings/NAME.json`, `NAME.bin` | the strokes, and pictures of the canvas in between |
| `paintings/NAME.webp`, `NAME-film.webp`, `NAME-large.webp`, `NAME-guide.webp` | the painting on the wall, ten stages of it for when the mouse is on it, all its pixels for the magnifying glass, and the picture that it follows |
| `pictures/` | she in six moods, before and after for the sliders, the film of her in Krita |
| `fonts/` | Dela Gothic One and Zen Kaku Gothic New, both under the Open Font License, with only the letters of western European languages |

## How a painting plays

A recording has every stroke that Krita has drawn, and real pictures of the canvas in between. `pack.py` keeps about forty of those, each only where something has changed.

When you drag the time line, the page puts the last real picture before that moment on the canvas and then draws the strokes that came after it. Each stroke uncovers the next real picture. So thick paint and watercolour look the way Krita painted them, although the page knows nothing about brushes.

`tests/worker/test_website.py` checks that the files are what was recorded, that every file the page asks for is there, and that the page needs no other address.

## Putting it online

`.github/workflows/website.yml` does that with every change on `main`, but only while the repository is public, because GitHub's free plan has websites for nothing else. The first time somebody has to switch it on: Settings, Pages, Source: GitHub Actions.

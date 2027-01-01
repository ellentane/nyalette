# The website

One page in plain HTML, CSS and JavaScript. It loads nothing from other addresses and has nothing to build. To see it on your computer:

```bash
python3 website/show.py
```

| File | What it does |
|---|---|
| `index.html`, `style.css` | the page |
| `page.js` | the controls: the time line, the choice of paintings, the sliders |
| `player.js` | plays a painting |
| `pack.py` | turns a recording into the two small files that `player.js` plays |
| `paintings/` | the packed paintings, and `list.json`, which says where on the page they belong |
| `fonts/` | Dela Gothic One and Zen Kaku Gothic New, both under the Open Font License, with only the letters that the page needs |

## How a painting plays

A recording has every stroke that Krita has drawn, and real pictures of the canvas in between. `pack.py` keeps about sixty of those, each only where something has changed.

When you drag the time line, the page puts the last real picture before that moment on the canvas and then draws the strokes that came after it. Each stroke uncovers the next real picture. So thick paint and watercolour look the way Krita painted them, although the page knows nothing about brushes.

`tests/worker/test_website.py` checks that the files are what was recorded, that every file the page asks for is there, and that the page needs no other address.

## Putting it online

`.github/workflows/website.yml` does that with every change on `main`, but only while the repository is public, because GitHub's free plan has websites for nothing else. The first time somebody has to switch it on: Settings, Pages, Source: GitHub Actions.

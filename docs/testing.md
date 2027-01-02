# Testing

Something that changes drawings has to be tested in the program that holds them. So Nyalette's tests start real Kritas: throwaway ones, on a screen that nobody sees, each with its own home folder and no network. A simulated person types into the panel, draws with a simulated pen, and looks at the canvas, pixel by pixel.

```sh
uv sync
python3 helper/build.py ~/.cache/nyalette/tests/helper    # again after every change in helper/
uv run pytest -n 3                                       # everything
uv run pytest -n 7 tests/worker                          # only what runs outside of Krita, a few minutes
```

They need what the installation needs, and `bubblewrap` and `xorg-server-xvfb`. Nothing of it costs money: codex, claude and agy are the real programs, but they talk to a stand-in for the model (`tests/fake_model.py`) that answers from a script. What isn't installed is left out. Your own Krita, its settings and your drawings are out of reach for all of this.

## What is in there

| | Tests | What they are about |
|---|---|---|
| `tests/test_krita.py` | 179 | **In a real Krita.** Asking, stopping, keeping, undoing, painting in between, the preview at every zoom and angle, strokes with pressure, safety copies, private drawings, quitting in the middle of everything, updates of Krita, a crash on purpose, and the canvas that goes along with her until the pen comes near |
| `tests/test_install.py`, `test_build.py`, `test_try.py` | 49 | Installing, updating, removing and trying it, in an empty home folder |
| `tests/worker` | 1,261 | **The tools.** Every drawing is made by a script with layers, so it is known which pixel belongs to what, also after everything has been merged into one picture |

## The long ones

They are started by hand, and before every version.

```sh
uv run python tests/endurance.py            # 300 random edits while somebody paints, twice
uv run python tests/endurance.py --tools    # the same through the panel, with all tools
uv run python tests/pauses.py               # how long Krita and the pen have to wait. Run nothing else meanwhile
```

**Endurance.** Three hundred random edits in one Krita, with somebody who paints, undoes, zooms and changes layers in between. After each one, the drawing has to be exactly what it should be. The first two versions of the helper passed every short test, and then took Krita down after 71 and after 83 edits. That is why this test exists.

**Pauses.** On an A4 page with 600 dots per inch (4,961 × 7,016 pixels), the pen should never wait longer than a quarter of a second. Krita alone needs up to 0.18 s there when you hide a layer as large as the page or show it again. Small edits keep the pen waiting for 0.21 s at most. Watercolour is the hardest case, because it brings two layers as large as the page: 0.25 s right after Keep, and in one of four runs 0.29 s while Nyalette was still painting. On a day when the same computer held its processor at 2.3 GHz instead of up to 5.4, version 1.0 took up to 0.36 s right after Keep, so on a slow computer the pen can stick there for a moment.

While the canvas goes along with her, it stands still for at most 0.11 s at a time. When the pen comes near, it takes as long until everything is back where you had left it.

Before 3.0 the computer was never quiet enough for the whole test, so 2.0 and 3.0 took turns beside eight other busy programs. Right after Keep, the pen then had to wait for up to 0.62 s in 2.0, and in 3.0, which had many more tries, for up to 0.67 s. In 48 tries with 3.0, Ctrl+Z after an anime painting held Krita up for 0.18 s at most.

## Does it do what was asked?

Tests with known answers can't tell. For this there are 22 requests on 18 drawings, worded the way people type, like *hes turning 5!! copy my candle so theres 5 on the cake*. Six of them are about private drawings, and the other sixteen are in [docs/examples](examples). For each, a script knows from the layers of the drawing what has to change and what must not: the right shape in the right place, every other pixel as it was, and the identical drawing after one Ctrl+Z. No model has a say in the verdict.

Before 2.0 all 22 were asked live in a real Krita, with `claude-opus-5-6`. The script counts 20 of them as right. In the other two nothing is wrong that you could see, but the rules stay as they are:

- **The boat that had to go is gone.** Beside its reflection, 5,301 pixels of water have changed, by at most 5 of 255 steps. The rule allows none. That was already so before 1.0, when 21 were right.
- **The pencil butterfly that had to become bigger is twice as big.** The script compares it at a width of 70 pixels, where its lines are thinner than a pixel. Even an exact enlargement only gets 0.83 to 0.93 there, and hers got 0.75, where 0.80 is asked for. Compared at a quarter of the full size it gets 0.88. The one that was right before 1.0 gets 0.90.

All of the edits had the pixels of the preview and were gone after one Ctrl+Z.

Half of the results were there within 16 seconds, and the longest took 49. That is for the whole way, from Enter to the preview, and depends mostly on how much the model has to write. A request cost 7 cents on average at API prices.

These requests were used while Nyalette was built, so they show that she holds what she has reached. They are no proof for requests that she has never seen.

## Nobody is told

`tests/nobody.py` stands in for the network and writes down every name that a program looks up. That is how the programs were found that report home, see [safety](safety.md#what-nyalette-switches-off). Now a whole session with Nyalette asks for nothing but the model, whether Codex or Claude does the thinking. Only for a painting Antigravity also looks up two addresses of Google, [which Nyalette can't switch off](safety.md#what-leaves-your-computer).

## The films on the front page

`tests/film.py` makes them: a throwaway Krita, a pointer that moves like a hand, and ffmpeg. After a change of the panel they can be filmed again with two commands, which are at the top of that file.

# How your drawing stays safe

## Kriter never works on your drawing

When you ask for something, Krita makes a hidden copy of the drawing. That costs almost nothing, because both share every part that nobody changes. All that Kriter does happens on the copy, and what you see over your canvas is the difference between the two, drawn by Krita itself.

When you press Keep, only the pixels, layers and guides that differ are carried over. If you have painted in the meantime, your strokes stay, and Kriter tells you what it left out.

All of this is **one step** in Krita's history. It doesn't matter whether it was one stroke or four thousand.

## Before anything changes

A **safety copy** of the drawing is saved when you ask, unless the last one is less than five minutes old. The newest ten stay in `~/.local/share/kriter/safety`, or fewer if they need more than 2 GB. They are ordinary `.kra` files, and the panel's menu opens them.

Kriter also **looks at the result** before you see it. It compares every pixel with the drawing as it was. If the model meant to change only the bee, and something else has changed as well, that is taken back and the model gets one more try.

## When Krita crashes

A part of Kriter runs inside Krita, and a mistake there could take Krita down. So there are some rules for it:

- The helper is built for exactly the Krita on your computer, and it is never loaded into another one. After an update of Krita it stays off until it has been built again.
- While it works, there is a note on the disk that says so. If Krita ends before the note is gone, the helper stays off at the next start, until you switch it on again.
- All that finds, fills and paints runs in a program of its own. If that one crashes, Krita doesn't even notice, and your drawing is as it was.

How this was tested, with hundreds of edits while somebody paints, is in [Testing](testing.md).

## What leaves your computer

Only when you press Enter, and only this:

| Who gets it | What |
|---|---|
| the model behind your Codex or Claude Code, whichever you have chosen | what you typed, your last five questions with the answers, one picture of the drawing, at most 1,568 pixels on its longer side, the size of the drawing, and a list of its layers: name, kind, group and settings like opacity, locked or hidden, and where on the canvas they have something |
| the image model, only for paintings | a description of the painting, written by the first model. If the painting is to follow your drawing, also a picture of it. |

No file, no name of a file and nothing of your other drawings goes along. Each of the two adds something that it has no switch for:

- **Codex** adds your own `~/.codex/AGENTS.md`, if you have one.
- **Claude Code** adds the date, the version of your system, the name of your shell, and the numbers by which Anthropic knows your account and your computer.

If the one that you have chosen can't answer, Kriter asks you before the other one gets anything.

**Private drawings** send nothing at all, see [the menu](using.md#the-menu).

Finding, filling and judging distances happens on your computer. Those three models are fetched once, when you install Kriter, from fixed addresses and with fixed checksums.

## What Kriter switches off

The programs that it uses like to phone home. Kriter turns that off, and its tests write down every name that is looked up to make sure of it:

- **onnxruntime**, which runs the three models, reports to Microsoft on Linux: about your processor, your system, and the path of the program, which usually has your login name in it.
- **Codex** looks for plugins on GitHub and at ChatGPT each time it starts.
- **Claude Code** fetches switches for new features from Anthropic, and [reports how it is used](https://code.claude.com/docs/en/data-usage).

What you have set up for coding stays out as well: shell, web search, MCP servers, hooks, plugins, skills, and the `CLAUDE.md` in your home folder. The model can only see and plan. It has no way to a file of yours.

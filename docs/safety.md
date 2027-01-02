# How your drawing stays safe

## Nyalette never works on your drawing

When you ask for something, Krita makes a hidden copy of the drawing. That costs almost nothing, because both share every part that nobody changes. All that Nyalette does happens on the copy, and what you see over your canvas is the difference between the two, drawn by Krita itself.

When you press Keep, only the pixels, layers and guides that differ are carried over. If you have painted in the meantime, your strokes stay, and Nyalette tells you what she left out.

All of this is **one step** in Krita's history. It doesn't matter whether it was one stroke or four thousand.

## Before anything changes

A **safety copy** of the drawing is saved when you ask, unless the last one is less than five minutes old. The newest ten stay in `~/.local/share/nyalette/safety`, or fewer if they need more than 2 GB. They are ordinary `.kra` files, and the panel's menu opens them.

Nyalette also **looks at the result** before you see it. She compares every pixel with the drawing as it was. If the model meant to change only the bee, and something else has changed as well, that is taken back and the model gets one more try.

## When Krita crashes

A part of Nyalette runs inside Krita, and a mistake there could take Krita down. So there are some rules for it:

- The helper is built for exactly the Krita on your computer, and it is never loaded into another one. After an update of Krita it stays off until it has been built again.
- While it works, there is a note on the disk that says so. If Krita ends before the note is gone, the helper stays off at the next start, until you switch it on again.
- All that finds, fills and paints runs in a program of its own. If that one crashes, Krita doesn't even notice, and your drawing is as it was.

How this was tested, with hundreds of edits while somebody paints, is in [Testing](testing.md).

## What leaves your computer

Only when you press Enter, and only this:

| Who gets it | What |
|---|---|
| the model behind your Codex or Claude Code, whichever you have chosen | what you typed, your last five questions with the answers, one picture of the drawing, at most 1,568 pixels on its longer side, the size of the drawing, and a list of its layers: name, kind, group and settings like opacity, locked or hidden, and where on the canvas they have something |
| the same model, while Nyalette [paints like a person](speedpaint.md) | the reference picture and parts of it enlarged, what the painting is to show, and about seven times what she has painted so far, with her latest remarks. If the painting follows your drawing, the reference shows what that shows. |
| Gemini, through your Antigravity, or the image model whose address you have set. Only for paintings | a description of the painting, written by the first model. If the painting is to follow your drawing, also a picture of it. |

While Gemini works on a picture, its name stands in the panel. No file, no name of a file and nothing of your other drawings goes along. Each of these programs adds something that it has no switch for:

- **Codex** adds your own `~/.codex/AGENTS.md`, if you have one.
- **Claude Code** adds the date, the version of your system, the name of your shell, and the numbers by which Anthropic knows your account and your computer.
- **Antigravity** looks for a newer version of itself and tells Google how it is used, as it does whenever you use it. The setting for the second is *Enable Telemetry* in its `/config`, and [Google keeps it with your account](https://antigravity.google/docs/settings/?tab=cli). It also starts the MCP servers that you have set up for it, although nobody can use them here.

If the one that you have chosen can't answer, Nyalette asks you before the other one gets anything.

**Private drawings** send nothing at all, see [the menu](using.md#the-menu).

Finding things, filling holes and seeing what a picture is about all happen on your computer. The four models for that are fetched once, when you install Nyalette, from fixed addresses and with fixed checksums.

## What Nyalette switches off

The programs that she uses like to phone home. Nyalette turns that off, and the tests write down every name that is looked up to make sure of it:

- **onnxruntime**, which runs these models, reports to Microsoft on Linux: about your processor, your system, and the path of the program, which usually has your login name in it.
- **Codex** looks for plugins on GitHub and at ChatGPT each time it starts.
- **Claude Code** fetches switches for new features from Anthropic, and [reports how it is used](https://code.claude.com/docs/en/data-usage).

What you have set up for coding stays out as well: shell, web search, MCP servers, hooks, plugins, skills, and the `CLAUDE.md` in your home folder. The model can only see and plan. It has no way to a file of yours.

## A program that makes pictures, and nothing else

Antigravity is made for coding, so its agents open files and run commands. For Nyalette it gets one that can't. All that this one has is the tool that makes pictures.

That tool alone would be enough to give something away: it takes the path of any picture on your disk and sends it along. So Nyalette doesn't let the model fill it in. A [hook](https://antigravity.google/docs/hooks), which Antigravity runs before the call, puts in the description and the one picture that Nyalette wants to send, whatever the model has asked for. A second call is refused. In the tests a stand-in for the model tries to run a command, read a file, write one and send a private picture, and gets nowhere.

Antigravity keeps every conversation. Nyalette deletes its own as soon as the picture is there, and never touches one of yours.

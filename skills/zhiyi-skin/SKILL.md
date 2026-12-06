---
name: zhiyi-skin
description: Make, change, check or apply a skin for the Zhiyi IME (知意输入法) candidate window on Windows. Use when the user wants a new look for the input method's candidate box (colors, spacing, background picture, pictures around the box, 皮肤), or asks why a skin does not show or looks wrong.
---

# Zhiyi IME skins

A skin is a folder with `skin.json` and pictures. It styles the candidate window only and holds
data only; nothing in it runs. The folder name is the skin's id (`a-z 0-9 . _ -`, starting with a
letter or digit). Answer the user in their language.

References (read what you need):

- `references/skin-format.md`: every key, limit, decoration rule and the behavior to expect.
- `references/skin.v1.json-schema.json`: the machine-readable format.
- `../../skins/templates/`: the two starting points, `basic` and `figure`, when this skill is used
  inside the SDK repository. `zhiyi-skin new` makes the same ones from the installed copy.

## The tool

`zhiyi-skin.exe` is installed next to `zhiyi-server.exe`; the folder changes with each version of
the input method (PowerShell):

```powershell
$zhiyi = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ZhiyiIME').InstallLocation
$skin = Join-Path $zhiyi 'zhiyi-skin.exe'
& $skin help
```

If the file is not there, the installed Zhiyi IME has no skin support yet: ask the user to update
it, and do not download a tool from elsewhere.

| Command | What it does | Changes the user's data |
| --- | --- | --- |
| `new <path or id> [--template basic\|figure]` | New skin from a template (a bare id: the skins folder; `.\id`: here) | only the new folder |
| `validate <dir> [--json] [--strict]` | Check the files; exit 0 usable, 1 warnings with `--strict`, 2 errors | no |
| `preview <dir> [--out D] [--dpi 100,150,200]` | Draw the window offscreen, default into `<dir>\.preview` | no |
| `list`, `where` | Installed skins; the skins folder | no |
| `apply <dir\|id>` | Copy into the skins folder and switch the input method to it | yes |
| `reset` | Back to the built-in theme | yes |

## Steps

1. Ask what look the user wants and whether they have pictures they may use. Then
   `& $skin new .\<id>` (add `--template figure` for a picture beside the box).
2. Edit `skin.json` and the pictures. Give `variants.dark` all of its colors.
3. `& $skin validate . --json`. Fix every error; read the warnings.
4. `& $skin preview .`, then **look at** `.preview\sheet.png`, and single
   `.preview\<state>@<percent>.png` files for details. `.preview\layout.json` says where each
   decoration is and why one is hidden. Do not report success without having looked.
5. Repeat 2 to 4 until it is right. Show the user the preview.
6. `& $skin apply .` only when the user asked for the skin to be used or agreed to it. Tell them
   how to undo it (`reset`, or Settings > General > Skin > None).

## What to check in the preview

- Text, numbers and comments readable on every background: normal, selected, hovered, recommended,
  light and dark.
- Nothing covers text, the page arrows or the line being typed (the yellow band in `document.png`).
- Long candidates, the long preedit and the vertical layout still look right.
- Each decoration is visible in at least one state.

## Common mistakes

- The candidate window is usually below the line being typed: a picture on top of the box (the
  default anchor) is then hidden. Put it beside or below, with a second entry for `above_caret`.
- A background picture needs an opaque `colors.background` close to it, for the places that draw
  colors only.
- `scale` is image pixels per DIP and `slice` is in image pixels; DIP elsewhere.
- The font size is the user's setting; a skin cannot change it, the settings window, the taskbar
  menu or the voice overlay, and there is no animation or scripting.
- Use only pictures the user has the right to use, and record where they come from in `author` and
  `license`. Do not download pictures without the user's consent.

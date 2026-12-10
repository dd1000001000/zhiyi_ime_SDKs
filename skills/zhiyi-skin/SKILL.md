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

Skins need Zhiyi IME 1.8.0 or later. If the file is not there on Windows, the installed Zhiyi IME
has no skin support yet: ask the user to update it, and do not download a tool from elsewhere.

On a Mac: the macOS version of Zhiyi IME is not released and there is no macOS `zhiyi-skin`. You
can copy a template folder and edit `skin.json` and the pictures; a JSON Schema check does not
read the pictures or check every limit; `validate`, `preview` and `apply` need Windows. Say so,
and do not report the skin as checked. Platform notes: `docs/macos.md` at
https://github.com/dd1000001000/zhiyi_ime_SDKs.

| Command | What it does | Changes the user's data |
| --- | --- | --- |
| `new <path or id> [--template basic\|figure]` | New skin from a template (a bare id: the skins folder; `.\id`: here) | only the new folder |
| `validate <dir> [--json] [--strict]` | Check the files; exit 0 usable, 1 warnings with `--strict`, 2 errors | no |
| `preview <dir> [--out D] [--dpi 100,150,200]` | Draw the window offscreen, default into `<dir>\.preview` | no |
| `list [--json]`, `where` | Installed skins (and the two built-in looks); the skins folder | no |
| `apply <dir\|id\|@light\|@dark>` | Copy into the skins folder and switch the input method to it (`@light` / `@dark`: the built-in looks) | yes |
| `import <zip or dir> [--id X] [--replace\|--rename]` | Check and install a zip or folder into the skins folder (a taken id fails unless `--replace` / `--rename`) | yes |
| `remove <id> [--reset]`, `rename <id> <name>` | Recycle Bin (only a real skin: a folder of exactly that id with a `skin.json`, not a link) / change the name shown in Settings | yes |
| `reset [--light\|--dark]` | Back to a built-in look | yes |

## Steps

1. Ask what look the user wants and whether they have pictures they may use. Then
   `& $skin new .\<id>` (add `--template figure` for a figure standing beside the box).
2. Edit `skin.json` and the pictures. A skin is one look (no light / dark variants): for a dark
   skin set `"base": "moon_dark"` and give every color; for both looks make two skins. A top-level
   `"glass": true` puts the box on the system's blur, tinted by `colors.background` as strongly as
   its alpha says (`preview` draws it without the blur).
3. `& $skin validate . --json`. Fix every error; read the warnings.
4. `& $skin preview .`, then **look at** `.preview\sheet.png`, and single
   `.preview\<state>@<percent>.png` files for details. `.preview\layout.json` says where each
   decoration is and why one is hidden. Do not report success without having looked.
5. Repeat 2 to 4 until it is right. Show the user the preview.
6. `& $skin apply .` only when the user asked for the skin to be used or agreed to it. Tell them
   how to undo it (`reset`, or Settings > Skin > Zhiyi Light / Zhiyi Dark > Use). The user can also
   import the folder or a .zip of it on that page.

## What to check in the preview

- Text, numbers and comments readable on every background: normal, selected, hovered, recommended.
- Nothing covers text, the page arrows or the line being typed (the yellow band in `document.png`).
- Long candidates, the long preedit and the vertical layout still look right.
- Each decoration is visible in at least one state.

## Common mistakes

- By default a decoration never covers the line being typed (`caret_overlap` `hide`): one that
  would is hidden, whatever its left-right position. The candidate window is usually below that
  line, so a picture on top of the box (the default anchor) is then hidden. Put it beside or below
  (the `figure` template stands its figure beside the box). Set `caret_overlap` to `keep` only when
  the user wants a picture over the typed line, such as a figure standing on the box's top edge.
- Colors are `#RRGGBBAA` with the alpha LAST (not Android's `#AARRGGBB`). A font family name must be
  shorter than 32 characters.
- Windows font names are not macOS fonts. For a skin that should also suit the macOS version
  (not released), add `PingFang SC`, `Songti SC`, `Kaiti SC` or `Menlo` to `font.fallback` after the
  Windows names.
- A background picture without `slice` is stretched whole, corners too. `corner_radius` cuts the
  picture and `border_width` is drawn over it: set both to 0 to show a frame whole. Give each side of
  `padding` at least the frame width (`slice` / `scale`) plus `highlight_padding`.
- The decorations of one layout may take at most one million DIP² together (the sum of their
  areas). `candidate.layouts.<layout>.decorations` replaces the whole list (full entries).
- The shadow follows the background picture's outline; EXIF orientation is honoured (the size is the
  turned one); a JPEG or opaque PNG decoration is drawn as a rectangle.
- `recommend_start` / `recommend_end` should come from the skin's accent color, not the default
  blue and purple. Without `highlight_image` their gradient also fills a selected candidate that
  is recommended, so `highlight_text` must read on it too.
- A background picture needs an opaque `colors.background` close to it, for the places that draw
  colors only.
- `scale` is image pixels per DIP and `slice` is in image pixels; DIP elsewhere.
- The font size is the user's setting; a skin cannot change it, the settings window, the taskbar
  menu or the voice overlay, and there is no animation or scripting.
- Use only pictures the user has the right to use, and record where they come from in `author` and
  `license`. Do not download pictures without the user's consent.

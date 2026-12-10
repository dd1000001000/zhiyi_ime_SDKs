# Zhiyi IME skin format (schema_version 1)

The reference of the skill zhiyi-skin; the same text as docs/skins.en.md of
https://github.com/dd1000001000/zhiyi_ime (the format and behavior sections), with a few added
notes, some of them for authors on a Mac (the macOS version of Zhiyi IME is not released). The folders
here are the Windows ones; platform notes: `docs/windows.md` and `docs/macos.md` at
https://github.com/dd1000001000/zhiyi_ime_SDKs.

## skin.json

UTF-8, at most 64 KB. The machine-readable format:
[skin.v1.json-schema.json](skin.v1.json-schema.json).
Unknown keys give a warning and are ignored. Lengths are in DIP (pixels at 100 % scale).

```json
{
  "schema_version": 1,
  "name": "Paper and ink",
  "base": "moon_light",
  "candidate": {
    "colors": { "background": "#FDF8EE", "text": "#3A3027", "highlight_background": "#B8651B",
                "highlight_text": "#FFFFFF" },
    "geometry": { "corner_radius": 10, "padding": { "x": 12, "y": 10 } },
    "shadow": { "color": "#00000030", "blur": 12, "offset": [0, 3] },
    "layouts": { "vertical": { "geometry": { "min_width": 200 } } }
  }
}
```

### Top level

| Key | Meaning |
| --- | --- |
| `schema_version` | Required, `1` |
| `name` | Required, at most 40 characters |
| `name_en`, `version`, `author`, `description`, `license`, `$schema` | Optional |
| `base` | The built-in theme that supplies colors you do not give: `moon_light` (default) or `moon_dark`. Choosing the skin also sets the candidate window's light / dark mode to it. The colors are those of the two themes before 1.8.0 (the built-in look became glass then; skins are not affected and draw as before) |
| `glass` | Optional. `true` puts the candidate window on the system's blur of what is behind it (the plain blur from Windows 10 1803, as the built-in look; the window is cut to the skin's `corner_radius`); the opacity of `colors.background` is how strong the tint over it is (an opaque color gives 70% in light mode, 75% in dark mode). With transparency effects off, high contrast, remote desktop or battery saver there is no backdrop and the skin draws as usual. `preview` draws the skin without the blur. Default `false` |
| `candidate` | The look of the candidate window (below) |

Merge order: `candidate` → `candidate.layouts.horizontal` / `vertical` (by candidate layout).
Objects merge key by key, other values and arrays replace, `null` removes (back to the default).

A skin is one look, with no light / dark variants: the old `variants` key now only gives a warning
("variants is no longer supported and is ignored"). For both a light and a dark look make two
skins; the dark one has `"base": "moon_dark"` and gives every color it uses.

### candidate

- `font`: `{ "family": "name", "fallback": ["other", …] }`, the first installed one; the size stays.
  A family name must be shorter than 32 characters (a Windows GDI limit): a longer one is always
  treated as "not installed" and only gives the "none of these fonts is installed" warning. For
  example "Bahnschrift SemiBold SemiCondensed" (34 characters) does not work; write the 31-character
  name GDI cuts it to, "Bahnschrift SemiBold SemiConden" (the name the font list shows).
  Windows names such as `Microsoft YaHei`, `KaiTi` or `Consolas` are not macOS fonts. So that a
  skin can also suit the coming macOS version (not released), add Mac families to `fallback` after
  the Windows ones (`PingFang SC`, `Songti SC`, `Kaiti SC`, `Menlo`); on Windows a name that is
  not installed is skipped.
- `colors`: `#RGB`, `#RRGGBB`, `#RRGGBBAA` or `transparent`. **The alpha comes last** (`#RRGGBBAA`),
  not Android's `#AARRGGBB`: `#80FF0000` here is fully transparent (alpha `00`) and shows nothing.
  `validate` warns when a color that paints text or a background (`background`, `text`, `label`,
  `comment`, `preedit_text`, `highlight_*`, `hover_background` and so on) has alpha `00`; write
  `transparent` if that is what you want. `validate` does not check contrast: look at every color
  combination in the `preview` pictures (the text must read on light and dark parts alike).
  - Box: `background`, `border`
  - Candidates: `text`, `label` (numbers), `comment` (comments and translations)
  - Selected: `highlight_background`, `highlight_text`, `highlight_label`, `highlight_comment`
  - Preedit line: `preedit_text`, `preedit_separator`, `preedit_caret`,
    `preedit_active_background`, `preedit_active_border`
  - Other: `hover_background`, `divider`, `page_arrow`, `placeholder_text`, `recommend_start`,
    `recommend_end` (the sparkle, wash and gradient of the recommended candidate; take them from
    the skin's accent color, not the default blue and purple)
  - Without `highlight_image`, a selected candidate that is also recommended is filled with the
    `recommend_start` to `recommend_end` gradient instead of `highlight_background`:
    `highlight_text` must read on it too.
  - A hovered candidate's comment is drawn in `text`; a page arrow that cannot be used is drawn in
    `preedit_text`.
- `geometry` (what you leave out follows the user's layout): `corner_radius` 0–32, `border_width`
  0–4, `padding` {x, y} 0–300, `preedit_gap` 0–40, `candidate_gap` / `row_gap` / `label_gap` 0–60,
  `highlight_padding` {x, y} 0–24, `highlight_corner_radius` 0–16, `min_width` 0–2000, `max_width`
  0–4000 (0: automatic).
- `background_image`: `{ src, scale, slice, opacity }`. `slice` is the nine-slice
  `[top, right, bottom, left]` in image pixels; opposite sides may not add up to more than the
  image (for a picture 192 pixels wide, 96 on the left and right is the largest valid value; 100
  gives "the slices are larger than the image"). **Without `slice` the whole picture is stretched
  over the box**, corners and all (`validate` warns). `scale` is image pixels per DIP (1–4; 2 for
  art drawn at twice the size); a missing or wrong `scale` is not reported, the picture is just
  drawn at its pixel size and its frame is several times thicker than designed. Also give an opaque
  `colors.background` close to the picture: some places draw colors only. How the picture is drawn
  (worth knowing when you draw and tune it) is under "Details of pictures" below.
- `highlight_image`: `{ src, scale, slice }`, for the selected candidate, also when it is the
  recommended one (the recommendation then shows as a light wash and a star on the picture).
- `preedit_icon`: `{ src, scale, width, height, gap }`, left of the preedit line (at most 64 DIP).
- `shadow`: `{ color, blur 0–32, offset [x, y] (±16) }`.
- `decorations`: pictures around the box, at most 8 (below).

### Decorations

| Key | Meaning |
| --- | --- |
| `id`, `src` | Required |
| `scale`, `width`, `height` | One of width and height keeps the ratio; both: contained in that size |
| `anchor` | A point of the box: `top-left` `top` `top-right` (default) `left` `center` `right` `bottom-left` `bottom` `bottom-right` |
| `pivot` | The point of the picture put on the anchor; default the outer opposite (`top-right` gives `bottom-right`: the picture sits above the box) |
| `offset` | `[x, y]`, ±1000; a decoration may reach at most 800 beyond the box. The **areas** of all the decorations of one layout (width × height of each, in DIP²) add up to at most 1000×1000 = one million: three of 600×600 fail at the third, two do not. A given `width` / `height` is the size the picture is contained in, the ratio is kept: a square picture given as 700×500 is 500×500 |
| `layer` | `top` (default, over the box) or `back` (behind it) |
| `opacity` | 0–1 |
| `layouts` | A subset of `["horizontal", "vertical"]` |
| `placements` | A subset of `["below_caret", "above_caret"]`: shown when the window is below / above the caret |
| `caret_overlap` | `hide` (default): not drawn when it would cover the line being typed; `keep`: drawn anyway |

**By default a decoration never covers the line being typed.** Without `caret_overlap` (or with
`hide`) a decoration that would cover it is not drawn. The candidate window is usually **below** that
line, so a decoration above the box (the default anchor) is then hidden. "Covers that line" compares
heights only: a decoration whose top-to-bottom range touches the typed line (plus 2 pixels each way)
is hidden, **whatever its left-right position**, even far from the caret; the band is as wide as the
screen (a decoration beside the box whose height range touches the typed line is hidden as well).
Put a picture beside or below the box: the `figure` template stands its figure beside the box,
bottom-aligned with it (`anchor` `bottom-right`, `pivot` `bottom-left`, `offset` `[4, 0]`, 56 DIP high,
lower than the box), so it shows whether the window is below or above the caret and never covers
the typed line. Covering the line is an explicit choice: `caret_overlap: keep` draws the decoration
anyway, for example a figure standing on the box's top edge (`anchor` `top-right`, `pivot`
`bottom-right`, `offset` `[-12, 6]`), whose feet then cover the right end of the typed line.
`placements` can give another position for "window above the caret". When there is no reliable
caret position, decorations are hidden. They never take clicks and never move the window, and they
are never flipped or shifted to avoid a screen edge: a decoration that reaches the edge is **cut**
there, and is hidden only when it lies wholly off the screen (reason `off_screen` in `layout.json`).

### Details of pictures

- **The corner radius and the border are drawn over the picture.** The background picture is first
  cut to `corner_radius`, then the `border_width` line is drawn on top. A skin made from a template
  carries `corner_radius` 10, `border_width` 1 and a shadow with blur 12 until you change them; what
  `geometry` leaves out follows the user's layout settings, which may also have a radius and a
  border. The result: the picture's corners are cut and a pale line runs along its edge. To show the
  picture whole (a frame with notches, say), set `corner_radius` and `border_width` to 0.
- **With opacity below 1 the transparent parts of the picture are filled with `colors.background`**
  (the `base` theme's color when there is none), so the whole box turns opaque and looks more solid,
  not more see-through. With opacity 1 nothing is painted under the picture and its transparent
  parts show the desktop.
- **The shadow follows the outline of the background picture**: its alpha as the box shows it
  (nine-sliced, faded onto `colors.background` when `opacity` is below 1, corners cut to
  `corner_radius`), moved by `offset` and blurred. A part at least half opaque counts as the box: it
  casts a full shadow and none shows through it, as with a translucent box color; clearer parts cast
  less, down to nothing. A notch or hole in the picture has no rectangle behind it: the desktop, and
  the shadow of the picture's own edge, show through. Without a background picture the shadow is the
  box's rounded rectangle.
- **The page arrows are part of the content**: in a vertical window the `< >` arrows are a row below
  the candidates, and the whole `padding.y` stays free below them (in a horizontal window they sit at
  the end of the candidate row). `padding` and the picture's frame width (`slice` divided by `scale`)
  are independent: give each side of `padding` at least the frame width, plus `highlight_padding`
  (the selected pill reaches that far beyond the text), or the selected pill and the text overlap the
  frame. The templates' default padding (12 / 10) is smaller than a thick frame; raise it yourself.
- **One text color has to suit the whole picture**: where the picture is much lighter or darker, some
  text is always hard to read. Check each color combination in `preview` on light and dark sample
  documents, including the selected row, the preedit line and the page arrows.
- **PNG alpha is straight** (not premultiplied). The RGB under transparent pixels should match the
  nearby edge colors: black RGB shows as a dark fringe on semi-transparent edges. `validate` checks
  none of this, and does not warn that a decoration is an opaque PNG or a JPEG (a JPEG has no
  alpha: it is drawn as a rectangle).
- **EXIF orientation is honoured** (values 1–8, in a JPEG's EXIF segment or a PNG's `eXIf` chunk):
  the picture is drawn upright, the way photo viewers show it, and its width and height are those of
  the turned picture everywhere (`slice`, the decoration's own size, `validate`, `preview`, the size
  limits). ICC profiles and gAMA are ignored, so export pictures in sRGB (Display P3 exports and
  macOS screenshots look different, usually duller). A DPI tag (144 dpi) does nothing: write
  `scale` 2. An APNG shows its first frame only.
- When `width` and / or `height` is given, a decoration or `preedit_icon` does not use `scale` (the
  size comes from the given sides and the picture's ratio alone).
- `candidate.layouts.<layout>` goes inside `candidate` (at the top level it is an unknown key); its
  `decorations` **replace the whole list**, so each entry needs its full `id` and `src`: an entry with
  only an `offset` gives "an image path src is required".

### Pictures and limits

PNG or RGB JPEG (no CMYK or grayscale JPEG), each at most 4 MB and 2048×2048, at most 16 picture
files and 32 MB decoded per skin. `validate`, `preview`, `apply`, `import` (the Settings import
too) and the input method read every picture used completely: for a PNG every chunk checksum is
checked and the pixel data is inflated in full and checked against the size; for a JPEG the
segments and scan data must be whole and end with the end-of-image marker (the scan data itself is
not decoded). A cut-off or damaged picture is an error naming the picture. A file over 4 MB makes
the import fail even when `skin.json` does not use it; the error names the file. A `.webp` or
`.gif` path gets the path-format error ("an image path must be relative ... .png/.jpg/.jpeg"), not
an image-type error; the totals (too many pictures, too many bytes decoded) have no JSON pointer.
Paths are relative inside the skin folder (letters, digits,
`._@-`, `/` separators); no `..`, drive letters or links. Write `src` with the file's exact letter
case and name the file `skin.json` in lower case: Windows does not mind, a case-sensitive file
system does.

## Behavior

- With a background picture or a translucent background color the window is drawn with per-pixel
  alpha and its text is grayscale antialiased (not ClearType).
- High contrast mode uses no skin colors, pictures, shadow or decorations (the system colors are
  used); the skin's sizes and font still apply. Without hardware drawing (GDI) only colors and sizes are used,
  and so is the case for a candidate window an application's own process shows.
- After you change the skin in use, any saving of the settings (or `zhiyi-skin apply`) reads it
  again. While its files have errors, the version read before stays in use until restart; then the
  built-in theme is used.
- The result of loading is written to `%LOCALAPPDATA%\zhiyi\skin_status.json`
  (`<data location>\zhiyi\local\` with a chosen data location); the Skin page of Settings shows
  problems.
- If the input method's process ended while the skin's pictures were being decoded or first drawn,
  only its colors and sizes are used after the next start (in an opaque box; colors that were meant
  to lie on a picture give way to the theme's); changing the pictures or choosing the skin again
  tries once more.

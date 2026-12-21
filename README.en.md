# Pixelkorn

**Pixelkorn - turns images into true pixel art: one pixel per pixel, a limited palette.**<br>
**Pixelkorn - verwandelt Bildvorlagen in echte Pixel-Art: jedes Pixel ein Pixel, eine begrenzte Palette.**

*[Deutsche Fassung: README.md](README.md)*

> **Version 0.0.1, in development.** The core, the command line and the basic window are
> usable. Controls, settings and file names may still change before the first release, 0.1.

---

## What it does

- **Choose the grid**: target width or height, a fixed block size, or a grid detected
  automatically in images that only look like pixel art (for example from an image generator).
- **Prepare**: adjust brightness, contrast, saturation and sharpness before downscaling.
- **Limit colours**: 2 to 256 colours via k-means in the OKLab colour space, or a fixed palette
  from a `.gpl`, `.hex`, `.pal` or `.ase` file (up to 256 colours).
- **Dithering**: mix in-between shades from patterns of the palette colours – ordered after
  Bayer (2 × 2, 4 × 4, 8 × 8) or scattered after Floyd-Steinberg or Atkinson, adjustable strength.
- **System profiles**: resolution, pixel shape and colours of 28 systems from the 1980s and
  1990s, such as CGA, EGA, VGA, Atari ST, Amiga, C64, MSX, Apple II, Atari 2600, NES, Mega Drive, PC Engine and SNES – optionally
  saved in the system pixel shape with non-square pixels; custom profiles as a JSON file (see
  [docs/profile.en.md](docs/profile.en.md)).
- **Clean up**: remove stray single pixels, draw a 1 px outline, make semi-transparent edges hard.
- **Sprite**: make a plain background transparent – a chosen colour or the most frequent corner
  colour, optionally only from the edge – and crop to the content.
- **Save**: PNG in the true grid, optionally indexed or scaled up by a whole factor; the palette
  in use can be saved as a palette file.
- **System formats**: the result in the system's file format, such as IFF/ILBM with HAM for
  the Amiga, PCX for CGA to VGA, Degas for the Atari ST, MacPaint, Koala and Art Studio for
  the C64, SC2/SC3 for MSX, Apple II hi-res, OCP Art Studio for the CPC and BBC Micro screen
  dumps; as a file type in the save dialog or with `--format` (see [docs/formate.en.md](docs/formate.en.md)).
- **CRT preview**: the result as on a tube screen with scanlines, phosphor mask and glow,
  optionally also saved as an image to show off.
- **Presets and batches**: all slider values as a JSON file, many images at once, optionally
  with a shared palette and as a sprite sheet with coordinates (see
  [docs/stapel.en.md](docs/stapel.en.md)).
- **Window and command line**: a window with a preview of source and result, plus a command
  line for single images and batches.

Pixelkorn keeps colour limits per cell (C64 hi-res and multicolour, TMS9918A) and subpalettes
per tile (NES, Master System, Game Gear, Mega Drive, PC Engine, SNES, Game Boy Color and
Advance), as well as hold-and-modify (HAM6, HAM8) on the Amiga, the Apple II hi-res colour
rule and two colours per line on the Atari 2600. Planned are system formats for the consoles
(see [docs/konzept.md](docs/konzept.md), in German).

## System requirements

| | Minimum |
|---|---|
| Operating system | Windows 10 or 11, 64-bit |
| Python | 3.10 or newer (developed and tested with 3.14) |
| Packages | NumPy 1.22, Pillow 9.1 |

The core and the command line also run on other systems; drag and drop into the window is
Windows-only.

## Tech stack

| Area | Technology | Description |
|---|---|---|
| Interface | tkinter | Window, controls and preview |
| Processing | NumPy, Pillow | Image arrays, colour quantisation, loading and saving |
| Tests | pytest, ruff | Testing and style checks |

## Getting started

### 1. Run from source

In the project folder:

```powershell
py -3 -m pip install -r requirements.txt
py -3 pixelkorn.pyw
```

### 2. Command line

```powershell
py -3 pixelkern.py foto.jpg --breite 64 --farben 16
py -3 pixelkern.py sprite.png --auto --skalieren 8 --indiziert
py -3 pixelkern.py bild1.png bild2.png --block 4 --palette meine.gpl -o ausgabe
py -3 pixelkern.py foto.jpg --breite 96 --farben 8 --dithering bayer4 --dither-staerke 70
py -3 pixelkern.py foto.jpg --profil ega:3 --dithering floyd-steinberg --bildschirm
py -3 pixelkern.py foto.jpg --voreinstellung voreinstellungen/gameboy.json --farben 8
py -3 pixelkern.py a.png b.png c.png --block 4 --gemeinsame-palette --sheet set.png --nur-sheet
py -3 pixelkern.py figur.png --breite 32 --transparent auto --auf-inhalt 1
py -3 pixelkern.py foto.jpg --profil cga:4 --bildschirm --crt --crt-maske lochmaske
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
```

`--profil SYSTEM:MODE` fits the image into a system mode (`--bildschirm`: save in the system pixel shape);
`--profile` lists all modes. `--kontrast-pruefen` reports palette colour pairs with less than
3 : 1 contrast (WCAG). `--zuschnitt X,Y,B,H` crops the source before all other steps (source
pixels). `--transparent RRGGBB` makes the closest result colour transparent, `--transparent auto`
the most frequent corner colour – as in the window, only areas touching the image edge;
`--ueberall` (everywhere) also removes the colour inside the motif, `--nur-rand` (edge only)
restores the default against a preset. `--auf-inhalt RAND` (crop to content) cuts away the
transparent border and keeps 0 to 16 pixels, `--auf-inhalt aus` turns off a preset's crop. If
the background has no effect, a note appears on the error output. `--crt` saves the single
images in the tube look instead of as pixel art, scaled at least 3×; `--crt-scanlines` and
`--crt-leuchten` (glow; 0–100, default 50 and 30) and `--crt-maske keine|streifen|lochmaske`
(none, stripes, shadow mask) adjust it. It does not work with `--indiziert` or `--nur-sheet`;
a sprite sheet stays pixel art at the normal scale. [docs/stapel.en.md](docs/stapel.en.md) describes `--voreinstellung`
(preset), `--gemeinsame-palette` (shared palette) and `--sheet`.
`--format iff|pcx|degas|macpaint|koala|…` saves in the system's file format (needs `--profil`);
without it a known extension of `-o` chooses the format ([docs/formate.en.md](docs/formate.en.md)).

The options are in German (`--breite` width, `--farben` colours, `--skalieren` scale,
`--indiziert` indexed, `--dither-staerke` dithering strength). Without `-o` the result is saved next to the source as
`<name>_pixelkorn.png`; existing files are not overwritten but get `_2`, `_3` and so on.
`py -3 pixelkern.py --help` lists all options.

### 3. Run the tests

```powershell
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest -q
py -3 -m ruff check .
```

The window tests need a display and are skipped without one. Setting the environment variable
`PIXELKORN_UI_PFLICHT=1` turns that into a failure, for example in CI.

## Usage

- **Load an image**: drop it onto the window, open it with Ctrl+O or paste it from the clipboard
  with Ctrl+V.
- **Preset**: the top card sets all controls to a saved preset; "Save …" stores the current
  values under a name, "Delete …" removes the selected one after a confirmation. Applying can be
  undone, the crop stays. The files live in the `voreinstellungen` folder next to
  `pixelkorn.json` (`docs/stapel.en.md`).
- **Batch**: "Batch …" in the "Source" card converts many images with the current controls –
  choose images or drop them onto the batch window, choose a target folder, start. Optionally
  with a shared palette and a sprite sheet; the window shows progress, a cancel button and a
  list of the files that failed.
- **Adjust**: the cards on the left follow the processing chain. After every change Pixelkorn
  recalculates in the background; the window stays responsive.
- **System profile**: the card below "Source" picks a system and its mode. Pixelkorn then fits
  the image into its resolution ("Fit to system profile" under Grid; width, height or block size
  compute smaller) and takes the system's colours – the "Colours" card is locked meanwhile. When
  saving, "System pixel shape" makes non-square pixels as wide and tall as the system showed
  them; for square pixels the option is disabled. The list shows custom profiles first, then the
  built-in ones, both in alphabetical order. "New profile …" creates a custom profile, with the
  selected one as the template; "Edit …" changes or deletes a custom one (`docs/profile.en.md`). Custom
  profiles are JSON files in the `profile` folder next to `pixelkorn.json`; Pixelkorn names
  faulty ones at start-up.
- **Crop**: the "Crop" button below the source or the C key switches it on, Esc ends it. When on,
  drag a rectangle over the image: only that part of the source is converted. Another rectangle
  crops the selection further, "Full image" removes the crop. It applies to the current image
  only and is not saved.
- **Undo**: Ctrl+Z or ↶ takes back the last change to the settings or the crop, Ctrl+Y or ↷
  restores it, up to 200 steps. A dragged slider counts as one step. "Reset all" sets every
  setting back to its default and can be undone as well. A new image starts a new history.
- **Preview**: source and result are shown side by side and stay on the same spot when you drag.
  Under "View" you can switch to "Split": one area with the source on the left and the result on
  the right, divided by a line with a round handle that you drag with the mouse; double-clicking it
  puts it back in the middle. Zoom in whole steps with the selection above the preview, with
  Ctrl+Plus and Ctrl+Minus or with the mouse wheel around the spot under the pointer; Ctrl+0 fits
  the image, a double-click in the image switches between fit and close-up. For very large results
  the zoom list offers only the levels the preview can still show; the highest is the one actually
  possible. A new image starts fitted again; the slider values
  stay.
- **Grid lines**: show the pixel borders on the result and the grid used on the source – so you can
  see whether the cells hit the blocks of the source. They appear from 4× zoom. If the system
  profile limits the colours per cell (C64, TMS9918A) or per tile (NES, Sega, SNES, Game Boy,
  PC Engine), the result also shows the cell or tile borders in black and white, from 4 screen
  pixels per cell.
- **Colour picker**: the "Colour picker" button above the preview or the I key switches it on, Esc
  ends it. While it is on, the pointer shows an eyedropper and above the image you see position,
  colour and share of the result for the pixel under it. A click pins the colour and highlights it
  in the colour list. Dragging always moves the preview; without the picker a click in the image
  does nothing.
- **Colour list**: next to the preview, every colour of the result by frequency; clicking a row
  highlights the colour and shows the contrast of every other colour to it (WCAG); ▲ marks pairs
  below 3 : 1. The list can be hidden above the preview.
- **Sprite**: “Transparent background” makes one colour of the result transparent. “This colour”
  takes the result colour closest to the chosen one; “Colour …” chooses it, “Held colour” takes
  the colour held with the pipette or the colour list. “Corner colour” takes the most frequent
  colour of the four corners. “Only from the edge” keeps the same colour inside the motif, such
  as eyes. If the setting has no effect – all corners already transparent or the colour not
  connected to the edge – the status line says so. Without colour limits per cell or tile and
  without HAM the colour leaves the palette once it appears nowhere. This happens before the
  outline, so the outline surrounds the sprite. “Crop to
  content” then removes the transparent border except for the set pixels; with colour limits per
  cell or tile the crop stays on their grid, with HAM it only cuts top and bottom.
- **CRT**: The “CRT” box above the preview shows the result as on a tube screen, from 3× zoom.
  The “CRT” card sets the scanlines (dark gaps between the picture lines; bright pixels fill
  them more, like the wider beam of a real tube), the mask (stripes as on Trinitron, shadow mask
  or none) and the glow around bright areas. Transparent areas appear black. “Save CRT image …”
  stores the look as PNG, scaled as under “Scale”, at least 3×, and with “Pixel shape of the
  system” also in that shape. “Save image” stays pixel art, and the CRT image does not count as
  a saved result.
- **Save**: Ctrl+S saves the image, Ctrl+Shift+S the palette. The dialog suggests a free file
  name, in the folder of the template or in the one last saved to; that folder applies until the
  next template, also after switching systems. If the result has changed since it was last saved, Pixelkorn asks before a new image,
  before "Clear" and before closing: Save, Discard or Cancel.
- **Clear**: removes source and result from the window; the settings stay. This cannot be undone,
  so Pixelkorn asks first.
- **Language and theme**: German or English, light or dark, switchable at the top right.
- **Help**: every control explains itself in a tooltip when the pointer rests on it or you reach
  it with the Tab key. A click anywhere in the window closes it; otherwise it goes away after ten
  seconds.

Settings and window size are kept in `pixelkorn.json` next to the program, or in your user
folder if the program folder is read-only. Older versions of Pixelkorn skip settings of newer
versions that they do not know. `pixelkorn_fehler.log` is only created there when
the first unexpected error occurs.

## Privacy

Pixelkorn works entirely locally and makes no network connections. Images are only read when you
load them and only written where you save them. The settings file holds the control values,
language, theme, window position, the preview settings (view, grid lines, colour list, CRT with
its controls) and the path
of the palette chosen last.

## Contributing

Bug reports and ideas are welcome. In short:

1. Create your own branch, one change per pull request.
2. Tests and `ruff` must pass; every new test is made to fail on purpose once.
3. Commit titles in German and descriptive, without Conventional Commit prefixes.

## Licence

This project is licensed under the [MIT Licence](LICENSE).
Third-party parts and their licences: [DRITTANBIETER-LIZENZEN.md](DRITTANBIETER-LIZENZEN.md).

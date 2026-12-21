# Pixelkorn

**Pixelkorn - turns images into true pixel art: one pixel per pixel, a limited palette.**<br>
**Pixelkorn - verwandelt Bildvorlagen in echte Pixel-Art: jedes Pixel ein Pixel, eine begrenzte Palette.**

[![CI](https://github.com/DerAlexmann/Pixelkorn/actions/workflows/ci.yml/badge.svg)](https://github.com/DerAlexmann/Pixelkorn/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/DerAlexmann/Pixelkorn?sort=semver&display_name=tag&label=Version)](https://github.com/DerAlexmann/Pixelkorn/releases/latest)

*[Deutsche Fassung: README.md](README.md)*

![Pixelkorn with a landscape: the cards with the controls on the left, the dividing line between source and pixel art in the middle, the colour list on the right](docs/bilder/en/hauptfenster.png)

The same source within the limits of four systems – CGA and C64 multicolour above, NES and Amiga HAM6 below:

![A landscape as pixel art four times: in four CGA colours, with the colour cells of the C64, the subpalettes of the NES and the fine gradients of Amiga HAM6](docs/bilder/systeme.png)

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
  the C64, SC2/SC3 for MSX, Apple II hi-res, OCP Art Studio for the CPC, BBC Micro screen
  dumps and for the consoles tiles, palette and tile map in the hardware's format; as a file
  type in the save dialog or with `--format` (see [docs/formate.en.md](docs/formate.en.md)).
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
rule and two colours per line on the Atari 2600.

## System requirements

| | Minimum |
|---|---|
| Operating system | Windows 10 or 11, 64-bit |
| Python (only to run it as a script) | 3.10 or newer (developed and tested with 3.14) |
| Packages (only to run it as a script) | NumPy 1.22, Pillow 9.1 |

To run it as a script, Pillow 13 or newer is recommended, which needs Python 3.11: older
versions have known security holes when opening crafted image files.

The core and the command line also run on other systems; drag and drop into the window is
Windows-only.

## Tech stack

| Area | Technology | Description |
|---|---|---|
| Interface | tkinter | Window, controls and preview |
| Processing | NumPy, Pillow | Image arrays, colour quantisation, loading and saving |
| Tests | pytest, ruff | Testing and style checks |

## Getting started

### 1. As a program (Windows)

Unpack the ZIP from the [release](https://github.com/DerAlexmann/Pixelkorn/releases/latest) and
start `Pixelkorn.exe` – no installation, no admin rights and no Python needed. `pixelkern.exe`
next to it is the command line.

The executable is not digitally signed, so Windows SmartScreen warns on the first start;
**More info → Run anyway** starts the program. Antivirus software may react as well. To be sure,
compare the SHA-256 checksum of the ZIP with the one in the release notes first, or build the
executable yourself with `build.cmd`:

```powershell
Get-FileHash Pixelkorn-1.0.1-win64.zip -Algorithm SHA256
```

### 2. Run from source

```powershell
git clone https://github.com/DerAlexmann/Pixelkorn.git
cd Pixelkorn
py -3 -m pip install -r requirements.txt
py -3 pixelkorn.pyw
```

### 3. Command line

```powershell
py -3 pixelkern.py foto.jpg --breite 64 --farben 16
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
```

In the folder of the ready-made version the call is `.\pixelkern.exe foto.jpg …`. More examples
and all details: [docs/kommandozeile.en.md](docs/kommandozeile.en.md).

### 4. Run the tests

```powershell
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest -q
py -3 -m ruff check .
```

The window tests need a display and are skipped without one. Setting the environment variable
`PIXELKORN_UI_PFLICHT=1` turns that into a failure, for example in CI.

## Usage

Drop an image onto the window, choose a grid, colours or a system profile on the left, save.
After every change Pixelkorn recalculates in the background; Ctrl+Z takes it back. Every control
explains itself in a tooltip, with the mouse and with the Tab key. The interface comes in German
and English, light and dark.

![Batch window with a list of images, the target folder and the settings for the sprite sheet](docs/bilder/en/stapel.png)

All cards, tools and keyboard shortcuts: [docs/bedienung.en.md](docs/bedienung.en.md).

## Privacy

Pixelkorn works entirely locally and makes no network connections. Images are only read when you
load them and only written where you save them. The settings file holds the control values,
language, theme, window position, the preview settings (view, grid lines, colour list, CRT with
its controls) and the paths of the folders used last and of the palette chosen last. It contains
no images.

`pixelkorn_fehler.log` is only created when the first error occurs. The file can
contain paths and therefore user and folder names; have a look at it before attaching it to a
bug report.

## Contributing

Bug reports, ideas and translations are welcome. The rules are in
[CONTRIBUTING.md](CONTRIBUTING.md) (German); please report security issues as described in
[SECURITY.md](SECURITY.md). In short:

1. Create your own branch, one change per pull request.
2. Tests and `ruff` must pass; every new test is made to fail on purpose once.
3. Commit titles in German and descriptive, without Conventional Commit prefixes.
4. Enter visible changes in [CHANGELOG.md](CHANGELOG.md) under “Unveröffentlicht”.

## Licence

This project is licensed under the [MIT Licence](LICENSE). Pixelkorn was created with assistance
of Claude AI.

Third-party parts and their licences: [DRITTANBIETER-LIZENZEN.md](DRITTANBIETER-LIZENZEN.md)
(German and English), trademarks and a short overview: [NOTICE](NOTICE). System names such as
Amiga or SNES are trademarks of their owners and only describe which limits and file formats
Pixelkorn reproduces.

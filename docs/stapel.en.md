# Presets and batches

[Deutsch](stapel.md)

## Presets

A preset stores all slider values: grid, preparation, colours including system profile or
fixed palette, dithering, clean-up and the save options. The crop belongs to a single image and
is not included.

Every preset is its own JSON file in the folder `voreinstellungen` next to Pixelkorn. You can
share, back up or delete it like any other file.

```json
{
  "format": 1,
  "name": "Game Boy grob",
  "werte": {
    "raster_modus": "breite",
    "breite": "80",
    "farben_modus": "anzahl",
    "farben": "4",
    "dithering": "bayer4"
  }
}
```

- `format`: always `1`.
- `name`: up to 100 characters, no control characters.
- `werte`: the same keys Pixelkorn stores in `pixelkorn.json`. Missing values take the default.
  Unknown ones are ignored and named in a notice – so a file from a newer version stays
  readable, and a typo still stands out. One unusable value makes the whole file invalid, so
  nothing is computed differently without notice.
- `palette_pfad`: a relative path counts from the preset's folder. If the file is missing,
  Pixelkorn reports it when the preset is applied. Network paths (`\\computer\…`) are not
  allowed: opening one would make Windows sign in there with your credentials, even for a
  preset from someone else.
- `profil`: the id of a built-in profile or of an own one from the folder `profile`.

In the interface the top card picks a preset and sets all controls to its values; Undo reverts
that. "Save …" asks for a name and stores the current values – if the name exists, Pixelkorn asks
before replacing it. The file name is derived from the name. "Delete …" removes the file of the
selected preset after a confirmation. If the palette is missing while a system profile sets the colours, Pixelkorn says so after
applying and leaves it out. Faulty files are reported at startup.

On the command line `--voreinstellung FILE` reads the values. Further options take precedence:

```powershell
py -3 pixelkern.py foto.jpg --voreinstellung voreinstellungen/gameboy.json --farben 8
```

A grid option (`--breite`, `--hoehe`, `--block`, `--auto`) replaces the preset's whole grid, a
colour option (`--farben`, `--palette`, `--profil`) its whole colour choice.

## Batches

Pixelkorn processes several inputs one after the other with the same values. Existing files
stay, taken names get `_2`, `_3` and so on. A file that fails does not stop the batch; the exit
code is then 1. At most 1000 files per batch.

In the interface, "Batch …" in the "Source" card opens a window of its own. Images get into the
list via "Add …" or by dropping them onto the window; duplicates and non-images stay out. The
controls set at the start apply, without the crop; the main window stays usable. The results
are named as on the command line, `NAME_pixelkorn.png`, the sprite sheet `sprite-sheet.png` with
`sprite-sheet.json` in the target folder. "Cancel" (or Esc) ends the batch after the current
image; what is saved stays, no sprite sheet is made then. Closing Pixelkorn during a batch
asks first; the batch then likewise ends after the current image. At the end the window lists
every failed file with its reason. If only the coordinates file fails, the sprite sheet stays
and the message names it.

### Shared palette

By default every image gets its own palette. `--gemeinsame-palette` computes one palette over
the pixels of all images and then colours each image with exactly these colours – so the
sprites of a set match. This only works with a free colour count; with a system profile or a
fixed palette the colours are the same for all anyway.

```powershell
py -3 pixelkern.py held1.png held2.png held3.png --block 4 --farben 12 --gemeinsame-palette -o sprites --palette-speichern sprites/held.gpl
```

### Sprite sheet

`--sheet FILE.png` puts all results into one image: row by row, `--sheet-spalten` columns
(default 8), `--sheet-abstand` pixels of spacing (default 0). Every cell is as large as the
largest result, smaller images sit top left, the rest stays transparent. `--skalieren` and
`--bildschirm` also apply to the sheet. `--nur-sheet` skips the single images.

Next to it a JSON file of the same name holds the coordinates for game engines. If one of the
two names is taken, both get the same number (`held_2.png`, `held_2.json`). Sources of the same
name from different folders are called `x`, `x_2` and so on in the sheet:

```json
{
  "bild": "held.png",
  "breite": 136,
  "hoehe": 64,
  "bilder": [
    {"name": "held_laufen1", "x": 0, "y": 0, "breite": 32, "hoehe": 32},
    {"name": "held_laufen2", "x": 34, "y": 0, "breite": 32, "hoehe": 32}
  ]
}
```

A sheet is at most 8192 pixels wide and high; if it would be larger, Pixelkorn says so and
suggests another column count, less scaling or fewer images.

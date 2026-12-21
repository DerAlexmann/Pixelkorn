# Command line

*Back to the [README](../README.en.md) · Deutsch: [kommandozeile.md](kommandozeile.md)*

The examples run the source code. In the ready-made version `.\pixelkern.exe` in the program
folder takes the same options: `.\pixelkern.exe foto.jpg --breite 64`.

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
a sprite sheet stays pixel art at the normal scale. [stapel.en.md](stapel.en.md) describes `--voreinstellung`
(preset), `--gemeinsame-palette` (shared palette) and `--sheet`.
`--format iff|pcx|degas|macpaint|koala|snes|…` saves in the system's file format (needs `--profil`);
without it a known extension of `-o` chooses the format ([formate.en.md](formate.en.md)).

The options are in German (`--breite` width, `--farben` colours, `--skalieren` scale,
`--indiziert` indexed, `--dither-staerke` dithering strength). Without `-o` the result is saved next to the source as
`<name>_pixelkorn.png`; existing files are not overwritten but get `_2`, `_3` and so on.
`py -3 pixelkern.py --help` lists all options.

# System formats

Pixelkorn can save a result not only as PNG but also in the file format of the system whose
profile is selected. The file then holds the values the system itself stores: colour numbers,
bitplanes, HAM control bits and palette words. Paint programs and emulators of the time can
load it.

The result is always saved unscaled. Scaling, the system's pixel shape, indexed PNG and the
CRT look do not apply. None of the formats knows transparency: transparent pixels get colour
number 0, and Pixelkorn points this out. With HAM they show the held colour, as on the
hardware.

## Formats per profile

| Profile | Format | Extension |
|---|---|---|
| Amiga OCS/ECS, Amiga AGA | IFF/ILBM | `.iff` |
| CGA, Tandy/PCjr, EGA, VGA, Hercules | PCX | `.pcx` |
| Atari ST, ST monochrome, STE | Degas | `.pi1`, `.pi2`, `.pi3` |
| Macintosh | MacPaint | `.mac` |

Without a profile and with your own profiles there is only PNG.

## Interface

“Save image …” offers, next to PNG, the format that matches the profile and mode of the
result. The file name's extension counts; without one, Pixelkorn appends that of the chosen
file type and asks if that file already exists. Notes, e.g. on transparent pixels or on
“Scale”, appear in the status line afterwards.

## Command line

```powershell
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
py -3 pixelkern.py foto.jpg --profil atari-st -o bild.pi1
```

`--format png|iff|pcx|degas|macpaint` chooses the format; without it a known extension of
`-o` decides. This does not work with `--crt`, `--indiziert`, `--bildschirm`, `--nur-sheet`
or `--skalieren` above 1. A sprite sheet stays PNG.

## Layout of the formats

### IFF/ILBM (Amiga)

- `FORM ILBM` with `BMHD`, `CMAP`, `CAMG` and `BODY`; the `BODY` is always packed with
  ByteRun1, each row on its own, bitplane 0 first.
- `CMAP` holds the palette; 4-bit OCS values become 8 bits by doubling the nibble (`0xA`
  becomes `0xAA`).
- `CAMG` sets HIRES (`0x8000`) from 640 pixels wide, SUPERHIRES (`0x0020`) together with
  HIRES from 1280, HAM (`0x0800`) and EXTRA_HALFBRITE (`0x0080`).
- `xAspect` and `yAspect` are the mode's pixel shape, the page size is the screen size.
- **Extra half-brite**: 6 bitplanes and 32 palette colours. Pixelkorn looks for the smallest
  number of base colours from which all colours of the result follow (as such or halved).
- **HAM6**: 6 bitplanes, control bits in planes 4 and 5 (00 palette, 01 blue, 10 red,
  11 green), 16 base colours.
- **HAM8**: 8 bitplanes, control bits in planes 6 and 7, the colour in planes 0 to 5,
  64 base colours.

### PCX (PC)

- Version 5 with a 128-byte header and run-length encoding per row and bitplane.
- 2 colours with 1 bit, 4 colours with 2 bits in one plane, 16 colours in 4 bitplanes,
  256 colours with 8 bits and the palette at the end of the file.
- Fixed palettes (CGA, Tandy, EGA, Hercules) keep the system's order, so the colour numbers
  match the hardware values.
- The header palette always holds true 8-bit colour values, CGA included. Pixelkorn does not
  use ZSoft's old encoding for CGA palettes.

### Degas (Atari ST)

- 32,034 bytes: one word for the resolution (0 low, 1 medium, 2 high), 16 palette words and
  32,000 bytes of screen memory (one word per bitplane for every 16 pixels).
- ST palette word: `0RRR0GGG0BBB`. STE: the fourth bit of each channel sits above the three
  old bits, so the nibble is laid out as `0321`.
- Monochrome: colour 0 is white (`0x777`), a set pixel is black.
- Fixed image size (see below).

### MacPaint (Macintosh)

- A 512-byte header (zeros, meaning default patterns), then 720 rows of 576 pixels, each row
  packed with PackBits on its own; a set pixel is black.
- The file type `PNTG` belongs to the Mac file system and is not stored in the file.
- Fixed image size (see below).

## Fixed image size

Degas and MacPaint always store a whole screen. If the result is smaller, for example after
cropping, it sits top left and the rest has colour number 0 (white for MacPaint); Pixelkorn
points this out. A larger result is an error.

## Sources

- IFF/ILBM: EA IFF 85, Standard for Interchange Format Files; ILBM IFF Interleaved Bitmap
  (both in the AmigaOS wiki); Display Database in the AmigaOS wiki for the CAMG values; Amiga
  Hardware Reference Manual for HAM6 and extra half-brite. There is no manufacturer source for
  where the HAM8 control bits sit; the layout in the top planes, as with HAM6, is
  cross-checked with the independent reader RECOIL.

Cross-check: RECOIL 7.0.1 reads the generated IFF files (indexed, extra half-brite, HAM6,
HAM8), all Degas variants including STE, and MacPaint as expected. RECOIL does not read PCX;
there Pillow and a separate reader written from the ZSoft description serve as the check.
- PCX: ZSoft PCX Technical Reference Manual, Revision 5.
- Degas: descriptions by David Baggett and in the MultimediaWiki, which agree; Atari,
  “Introduction to the STE” for the STE palette.
- MacPaint: Apple Technical Note PT24 (MacPaint Document Format); Apple Technical Note TN1023
  (PackBits).

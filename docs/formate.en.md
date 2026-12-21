# System formats

Pixelkorn can save a result not only as PNG but also in the file format of the system whose
profile is selected. The file then holds the values the system itself stores: colour numbers,
bitplanes, HAM control bits, palette words or the screen memory. Paint programs and emulators
of the time can load it.

The result is always saved unscaled. Scaling, the system's pixel shape, indexed PNG and the
CRT look do not apply. None of the formats knows transparency. Transparent pixels mostly get
colour number 0, and Pixelkorn points this out. Exceptions:

- **HAM**: Transparent pixels show the held colour, as on the hardware.
- **C64**: Transparent pixels get the background colour of their cell.
- **MSX**: Transparent pixels get colour 0 of the TMS9918A, which shows the backdrop colour.
- **Apple II**: Under transparent pixels Pixelkorn chooses the dots that suit the neighbours.

## Formats per profile

| Profile | Format | Extension |
|---|---|---|
| Amiga OCS/ECS, Amiga AGA | IFF/ILBM | `.iff` |
| CGA, Tandy/PCjr, EGA, VGA, Hercules | PCX | `.pcx` |
| Atari ST, ST monochrome, STE | Degas | `.pi1`, `.pi2`, `.pi3` |
| Macintosh | MacPaint | `.mac` |
| C64, multicolor | Koala Painter | `.koa` |
| C64, hi-res | Art Studio | `.art` |
| TMS9918A, Graphics II (MSX screen 2) | SC2 | `.sc2` |
| TMS9918A, multicolor (MSX screen 3) | SC3 | `.sc3` |
| Apple II | hi-res raw, hi-res with DOS 3.3 header | `.hgr`, `.bin` |
| Amstrad CPC | OCP Art Studio with palette | `.scr` and `.pal` |
| BBC Micro | screen dump | `.bb0`, `.bb1`, `.bb2` |

Without a profile, with your own profiles and for the TMS9918A in text mode there is only PNG.

For the **BBC Micro** the dump stores no palette; it applies with the mode's default palette.
In Mode 2 that is all 8 colours, which always fits. Mode 0 shows black and white, Mode 1
black, red, yellow and white. For these the profile has the modes “mode 0, default colours”
and “mode 1, default colours”, whose result always fits the dump. In the modes with freely
chosen colours the error message names the position of a foreign colour and the matching
fixed mode.

## Interface

“Save image …” offers, next to PNG, the formats that match the profile and mode of the
result; for the Apple II there are two. Each file type names the format, the system and the
extensions that are written, e.g. “OCP Art Studio (Amstrad CPC) – \*.scr + \*.pal”. The file
name's extension counts; without one, Pixelkorn appends that of the chosen file type.

For the CPC the palette `.pal` with the same name is written next to the `.scr`. If one of the
files already exists, Pixelkorn asks once and names all files that would be replaced; this
applies to every format, PNG included. Notes, e.g. on the companion file, on transparent pixels or on “Scale”, appear in the
status line afterwards. Pixelkorn first writes both files as temporary files and then
replaces the old ones. If writing fails, existing files stay unchanged. If only replacing the
`.pal` fails, the message names the files that are already new.

## Command line

```powershell
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
py -3 pixelkern.py foto.jpg --profil atari-st -o bild.pi1
py -3 pixelkern.py foto.jpg --profil cpc:1 -o bild.scr
```

`--format` chooses the format: `png`, `iff`, `pcx`, `degas`, `macpaint`, `koala`,
`artstudio`, `sc2`, `sc3`, `hgr`, `dos33`, `cpc` or `bbc`. Without it a known extension of
`-o` decides. This does not work with `--crt`, `--indiziert`, `--bildschirm`, `--nur-sheet`
or `--skalieren` above 1. A sprite sheet stays PNG. When Pixelkorn looks for a free name, the
CPC's `.pal` gets the same number as the `.scr`.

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

### Koala Painter (C64 multicolor)

- 10,003 bytes: load address `$6000`, 8000 bytes of bitmap, 1000 bytes of screen memory,
  1000 bytes of colour RAM and 1 byte of background colour.
- Per cell of 4 × 8 pixels: `00` background, `01` upper and `10` lower nibble of the screen
  memory, `11` colour RAM.
- Candidates for the background are the colours next to which every cell manages with at
  most three others. Of these Pixelkorn takes the one with the most pixels, on a tie the
  smaller number.

### Art Studio (C64 hi-res)

- 9002 bytes: load address `$2000`, 8000 bytes of bitmap and 1000 bytes of screen memory.
- Two colours per cell of 8 × 8 pixels: a set bit takes the upper, a cleared bit the lower
  nibble of the screen memory.

### SC2 and SC3 (MSX)

- BSAVE dump of the video memory: ID byte `&HFE`, start, end (inclusive) and execution
  address, then 16,384 bytes from `&H0000` to `&H3FFF`. The sprite list is empty.
- **Screen 2**: pattern table at `&H0000`, names at `&H1800` (0 to 255 in order in each
  third), colours at `&H2000`. Two colours per 8 × 1 pixels, a set bit takes the upper
  nibble.
- **Screen 3**: patterns at `&H0000`, names at `&H0800`. One colour applies to 4 × 4 pixels;
  a pattern byte holds two blocks, the left one in the upper nibble. The names follow the
  layout of MSX BASIC.

### Apple II hi-res

- `.hgr`: the raw 8192 bytes of the graphics page from `$2000`, in the Apple II's row order.
- `.bin`: the same data as a DOS 3.3 B file, preceded by 4 bytes with load address and length.

### OCP Art Studio (Amstrad CPC)

- `.scr`: 16,384 bytes of screen memory from `&C000`; row y sits at
  (y mod 8) · `&800` + (y ÷ 8) · 80. The pixel bits follow the mode (Mode 0 to 2).
- `.pal`: 239 bytes with the mode, 16 pens of 12 hardware colours each (animation, always
  the same here) and the border colour. Pen n is colour n of the result; unused pens get the
  colour of pen 0.
- Both files have a 128-byte AMSDOS header: name, type 2 (binary), length, load address and
  the sum of bytes 0 to 66 in bytes 67 and 68.
- The colours of the result must match the CPC's 27 colours.

### Screen dump (BBC Micro)

- 20,480 bytes of screen memory from `&3000` in Mode 0, 1 or 2: 8 bytes for 8 rows per
  character cell, 640 bytes per character row.
- The extension names the mode (`.bb0`, `.bb1`, `.bb2`). No palette is stored in the file.

## Fixed image size

Apart from IFF and PCX, all formats store a whole screen. If the result is smaller, for
example after cropping, it sits top left and Pixelkorn points this out. The rest has colour
number 0; it is white for MacPaint and has the background colour for Koala. A larger result
is an error.

## Sources

- IFF/ILBM: EA IFF 85, Standard for Interchange Format Files; ILBM IFF Interleaved Bitmap
  (both in the AmigaOS wiki); Display Database in the AmigaOS wiki for the CAMG values; Amiga
  Hardware Reference Manual for HAM6 and extra half-brite. There is no manufacturer source for
  where the HAM8 control bits sit; the layout in the top planes, as with HAM6, is
  cross-checked with the independent reader RECOIL.
- PCX: ZSoft PCX Technical Reference Manual, Revision 5.
- Degas: descriptions by David Baggett and in the MultimediaWiki, which agree; Atari,
  “Introduction to the STE” for the STE palette.
- MacPaint: Apple Technical Note PT24 (MacPaint Document Format); Apple Technical Note TN1023
  (PackBits).
- C64: Commodore 64 Programmer's Reference Guide for bitmap, screen memory and colour RAM; the
  file layout of Koala Painter and Art Studio after several matching descriptions.
- MSX: TMS9918A Data Manual (Texas Instruments) for Graphics II and multicolor; the BSAVE
  header after several matching descriptions.
- Apple II: Apple II Reference Manual (1979) for the graphics page; the DOS 3.3 B-file header
  after matching descriptions.
- CPC: memory layout, pixel bits and AMSDOS header after cpcwiki and the source of the Pasmo
  assembler, which agree; the OCP Art Studio palette file after cpcwiki.
- BBC Micro: bit layout and memory layout after two matching descriptions; RECOIL confirms
  the default colours of Mode 1.

Cross-check with RECOIL 7.0.1:

- **Read as expected:** IFF (indexed, extra half-brite, HAM6, HAM8), all Degas variants
  including STE, MacPaint, Koala, Art Studio, SC2, SC3, the CPC files in all three modes and
  the BBC dumps.
- **Apple II `.hgr`:** RECOIL shows it in one colour. The bits match the result.
- **Not read:** the `.bin` with the DOS 3.3 header, and PCX. For PCX, Pillow and a separate
  reader written from the ZSoft description serve as the check.

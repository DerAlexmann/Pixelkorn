# System profiles

A system profile describes what the screen of an old computer can show: resolution, pixel shape
and colours. With a profile, Pixelkorn fits the result into these limits – the image then looks as
if it had been made on that system.

## Built-in profiles

| Key | System | Modes |
|---|---|---|
| `cga` | IBM CGA | 320 × 200 with 4 colours (palettes 0 and 1, mode 5, each dark and bright), 640 × 200 black/white |
| `tandy` | IBM PCjr / Tandy 1000 | 160 × 200 and 320 × 200 with 16 colours, 640 × 200 with 4 of 16 |
| `ega` | IBM EGA | 320 × 200 and 640 × 200 with 16 colours, 640 × 350 with 16 of 64 |
| `vga` | IBM VGA | 320 × 200 with 256 colours, 640 × 480 with 16, each of 262,144 |
| `atari-st` | Atari ST | 320 × 200 with 16, 640 × 200 with 4 of 512 colours |
| `atari-st-mono` | Atari ST (SM124) | 640 × 400 black/white |
| `atari-ste` | Atari STE | 320 × 200 with 16, 640 × 200 with 4 of 4096 colours |
| `amiga-ocs` | Amiga OCS/ECS | 320 × 256 (PAL) and 320 × 200 (NTSC) with 32, 640 × 256 and 640 × 200 with 16 of 4096; lowres also as EHB with 32 + 32 half-bright and as HAM6 with 16 base colours |
| `amiga-aga` | Amiga AGA | the same resolutions and SuperHires 1280 × 256 and 1280 × 200, each with 256 of 16.7 million colours; all also as HAM8 with 64 base colours |
| `cpc` | Amstrad CPC | mode 0 160 × 200 with 16, mode 1 320 × 200 with 4, mode 2 640 × 200 with 2 of 27 colours |
| `bbc` | BBC Micro | mode 0 640 × 256 with 2, mode 1 320 × 256 with 4, mode 2 160 × 256 with 8 colours; mode 0 and 1 also with the default colours (black/white; black, red, yellow, white) |
| `pc-98` | NEC PC-98 | 640 × 400 with 16 of 4096 colours |
| `lynx` | Atari Lynx | 160 × 102 with 16 of 4096 colours |
| `hercules` | Hercules | 720 × 348 black/white |
| `mac` | Apple Macintosh (1 bit) | 512 × 342 black/white |
| `c64` | Commodore 64 | hi-res 320 × 200 with 2 colours per 8 × 8, multicolour 160 × 200 with 3 per 4 × 8 and one shared, of 16 colours; each from Colodore and from Pepto's palette of 2001 |
| `tms9918a` | TMS9918A (MSX1, TI-99/4A, ColecoVision) | graphics II 256 × 192 with 2 of 15 colours per 8 pixels of a line, text 240 × 192 with 2 of 15, multicolour 64 × 48 with 15 |
| `nes` | Nintendo NES | 256 × 240 and 256 × 224 with 13 of 54 colours, 4 subpalettes per 16 × 16 |
| `master-system` | Sega Master System | 256 × 192 with 32 of 64 colours, 2 palettes per 8 × 8 |
| `game-gear` | Sega Game Gear | 160 × 144 with 32 of 4096 colours, 2 palettes per 8 × 8 |
| `mega-drive` | Sega Mega Drive | 320 × 224 (NTSC), 320 × 240 (PAL) and 256 × 224 with 61 of 512 colours, 4 palettes per 8 × 8, each also with shadow/highlight |
| `apple-ii` | Apple II | Hi-res 280 × 192 with 6 colours; per byte 7 dots and one bit for the colour group (violet/green or blue/orange), two neighbouring dots show white |
| `atari-2600` | Atari 2600 (NTSC) | Playfield 40 × 192 with 2 of 128 colours per line (approximation) |
| `pc-engine` | NEC PC Engine / TurboGrafx-16 | 256 × 224 and 512 × 240 with 241 of 512 colours, 16 palettes per 8 × 8 |
| `snes` | Super Nintendo | 256 × 224 (NTSC) and 256 × 239 (PAL) with 256 of 32,768 colours; mode 1 with 121 colours, 8 palettes per 8 × 8 |
| `game-boy-color` | Game Boy Color | 160 × 144 with 32 of 32,768 colours, 8 palettes per 8 × 8 |
| `game-boy-advance` | Game Boy Advance | 240 × 160 with 256 of 32,768 colours; 4-bit tiles: 241 colours, 16 palettes per 8 × 8 |
| `neo-geo` | SNK Neo Geo | 320 × 224 with 256 of 32,768 colours |

`py -3 pixelkern.py --profile` lists all modes with their number.

## Where the values come from

The colours are computed from hardware formulas or published measurements, not copied from emulator tables:

- **RGBI** (CGA, PCjr/Tandy, EGA in 200-line mode): each base bit gives 2/3 of full brightness,
  the intensity bit adds 1/3; colour 6 becomes brown with half green. This is the mapping IBM
  defined in the default EGA and VGA palette registers. Single monitors deviate from it – the
  IBM 5153, for example, shows a lighter brown.
- **EGA 64 colours**: two bits per channel (rgbRGB), primary bit 2/3, secondary bit 1/3.
- **Bits per channel** (VGA 6 bits, Atari ST 3 bits, Master System 2 bits, STE, Amiga OCS,
  PC-98, Lynx and Game Gear 4 bits, SNES, Game Boy Color, Game Boy Advance and Neo Geo
  5 bits, Amiga AGA 8 bits, BBC 1 bit): even steps from 0 to 255.
- **Amstrad CPC**: three steps per channel (0, half, full), 27 colours in all.
- **Commodore 64**: Pepto's Colodore model (2017) with its defaults – luma levels and hue
  angles of the VIC-II, YUV with the adjustment of the Commodore 1084S, gamma PAL 2.8 to
  sRGB 2.2. In addition Pepto's older palette of 2001, as he published it.
- **TMS9918A**: table 2-3 of the TI data manual (1982) gives Y, R-Y and B-Y; R and B follow
  from the colour differences around 0.47, G from Y = 0.299 R + 0.587 G + 0.114 B. Light red
  lies above white and is clipped.
- **NES**: voltages of the 2C02, measured by lidnariq (NESdev, “NTSC video”). Hues are
  square waves between the low and high level; their fundamental gives the saturation, hue 8
  lies on the colour burst. Normalised between blanking level (black) and $20 (white), YUV
  per SMPTE 170M; channels outside the range are clipped, $0D below blanking level becomes
  black. Of 64 entries, 54 colours are distinct.
- **Mega Drive**: eight steps per channel, measured by TmEE (Spritesmind, 2015):
  0, 52, 87, 116, 144, 172, 206, 255.

### Derived colours

Some systems form further colours from the chosen ones. Pixelkorn then chooses only the
base colours to suit the image; the derived ones are added automatically and are available
for dithering.

- **Amiga Extra Half-Brite** (Amiga Hardware Reference Manual): the sixth bitplane halves
  the colour; each 4-bit channel is rounded down (15 becomes 7). 32 free colours and their
  half-bright versions, lowres only.
- **Mega Drive shadow/highlight**: every colour also exists darkened and brightened, with
  TmEE's steps: shadow 0, 29, 52, 70, 87, 101, 116, 130; highlight 130, 144, 158, 172, 187,
  206, 228, 255.

Simplifications: the flashing colours of the BBC Micro are not modelled; on the Lynx, 16 colours
apply to the whole image, although the hardware allows 16 per line. On CGA the background is
always black. The consoles model only the background; sprites with their own palettes and the
transparency of the TMS9918A are not modelled. The NES colour emphasis and the Neo Geo dark
bit are not modelled; the Neo Geo shows up to 3840 colours, Pixelkorn at most 256, without
subpalettes. The PC Engine steps are not measured but evenly spread. On the Mega Drive,
shadow/highlight depends on layer priority and special sprite colours; Pixelkorn allows shadow
and highlight in every pixel, but only for the colours of the palette the tile has chosen.

## Pixel shape

Many old screens had no square pixels: 320 × 200 pixels filled a 4:3 picture tube, so every pixel
was a little taller than wide (5 : 6). The built-in profiles compute the pixel shape from the 4:3
area. Square pixels are used by the handhelds (Lynx, Game Gear, Game Boy Color and
Advance), the Macintosh and the TMS9918A text mode, which runs at the same pixel clock as
256 × 192 and only has wider borders.

Pixelkorn takes the pixel shape into account in two places:

- **Grid**: on the system's screen the result keeps the aspect ratio of the source. A 4:3 photo
  thus becomes a full 320 × 200 pixels on CGA.
- **Saving in the “System pixel shape”** (command line `--bildschirm`): the image is enlarged in the pixel
  shape, e.g. every pixel 5 wide and 6 high. Every pixel becomes at least as wide and high as the
  chosen scale. For square pixels the option is disabled in the interface.

## Grid with a profile

Without a grid setting of its own, Pixelkorn fits the image as large as possible into the mode's
resolution, but never with more pixels than the source has. Width, height, block size or grid
detection can still be used to compute smaller; the missing side then follows the pixel shape. If
the result were larger than the mode, Pixelkorn reports it.

## Colours with a profile

- If a mode has a fixed palette (such as CGA), exactly these colours apply.
- If the mode can only show part of its colours at once (such as 16 of 512), Pixelkorn picks them
  by k-means to suit the image and snaps each to the nearest colour it can show.
- An outline also takes a colour the mode can show and uses one of the places.
- If the image is to grow for the outline, Pixelkorn fits it 2 pixels smaller so that it stays
  within the mode's resolution, outline included.
- A profile replaces the colour count and the fixed palette; both together are not possible.
- Small palettes such as NES or C64 often lack pale in-between shades. Pale colours of
  the source, such as skin tones, then end up grey, because that is the smallest distance. More
  saturation under “Prepare” (about 150 to 200 %) steers them to the colourful shades.

## Colour limits per cell

Some systems do not show every colour everywhere, only a few per cell:

| Mode | Cell | Colours per cell |
|---|---|---|
| C64 hi-res 320 × 200 | 8 × 8 | 2 of 16 |
| C64 multicolour 160 × 200 | 4 × 8 | 3 of 16 and one background colour shared by the whole image |
| TMS9918A graphics II 256 × 192 | 8 × 1 | 2 of 15 |

Pixelkorn picks for each cell the colours that bring the cell closest to the source: it tries
every allowed combination and measures the distance of each pixel to the nearest chosen colour
in OKLab. Shared colours such as the C64 background apply to all cells; Pixelkorn tries every
possible choice and takes the one with the smallest total error. Cells count from the top left,
cut cells at the edge as well. Transparent pixels do not count.

Dithering then mixes only the colours of each cell – so no colours appear that the cell cannot
show. Removing single pixels and the outline run after the colour choice; if they break a cell
limit, Pixelkorn computes the affected cells once more. The result therefore always keeps the
limit; in cells that cannot show its colour, an outline may take one of the cell colours.

Pixelkorn does not build in a ZX Spectrum (8 × 8, 2 colours, both normal or both bright): the
48K's ULA outputs brightness and colour differences whose levels per colour are published
nowhere. It can be set up as a custom profile (see `zellen` below); the profile card names the
cell rule of the selected mode, and the grid lines show the cell borders.

## Subpalettes per tile

The consoles show many colours at once, but each tile only those of one subpalette:

| Mode | Tile | Subpalettes | Colours |
|---|---|---|---|
| NES | 16 × 16 | 4 of 3 colours each plus a shared backdrop colour | 13 |
| Master System, Game Gear | 8 × 8 | 2 of 16 colours each | 32 |
| Mega Drive | 8 × 8 | 4 of 15 colours each plus a shared one | 61 |
| PC Engine | 8 × 8 | 16 of 15 colours each plus a shared one | 241 |
| SNES mode 1 | 8 × 8 | 8 of 15 colours each plus a shared one | 121 |
| Game Boy Color | 8 × 8 | 8 of 4 colours each | 32 |
| Game Boy Advance, 4-bit tiles | 8 × 8 | 16 of 15 colours each plus a shared one | 241 |

Pixelkorn picks the subpalettes to suit the image: it groups the tiles by their colours, finds
each group's colours by k-means, snaps them to colours the mode can show and assigns each tile
the subpalette that brings it closest to the source. It repeats this a few times until nothing
changes. Shared colours are chosen across all tiles. Tiles count from the top left; transparent
pixels do not count. The profile card names the tile rule of the selected mode, and the grid lines
show the tile borders.

Dithering, removing stray pixels and the outline keep to the tile's subpalette, as with the
colour limits per cell. The outline colour becomes the shared colour; if there is none, it
takes one slot in every subpalette. Equal colours in several subpalettes count separately, so
the result can have fewer distinct colours than the mode states.

## Hold-and-modify (Amiga HAM)

In HAM mode every pixel either takes one of a few base colours or takes over the colour of
the pixel to its left and changes exactly one channel (red, green or blue). This puts many
colours on screen at once, but hard colour changes need a base colour or up to three pixels –
the typical colour fringes.

| Mode | Base colours | Change | Resolutions | Source |
|---|---|---|---|---|
| HAM6 (OCS/ECS) | 16 of 4096 | sets one 4-bit channel | lowres only | Amiga Hardware Reference Manual, table 3-19 |
| HAM8 (AGA) | 64 of 16.7 million | sets the upper 6 bits of a channel, the lower 2 stay | all | Lisa specification (Commodore 391227-01) |

Pixelkorn chooses the base colours by k-means over the whole image and then walks every line
from left to right: for each pixel it takes the nearest colour it can reach – a base colour
or the colour to the left with one channel changed, for which it tries the value nearest the
template and its two neighbours. Every line starts with base colour 0 (the darkest), as the
hardware does with COLOR00. Transparent pixels hold the colour to their left.

Floyd-Steinberg and Atkinson spread the error as usual. Bayer shifts the template by
fractions of a change step before choosing (17 brightness values for HAM6, 4 for HAM8).
After removing single pixels and after the outline, Pixelkorn applies the rule again; pixels
that already follow it stay unchanged. The outline colour takes one of the base colours.

“Save palette” and the contrast check use the base colours; the image itself can have
thousands of colours, and an indexed PNG then cannot hold them all. Pixelkorn does not model
the control bits and bitplanes: it saves the image as it appears on screen. In the interface the status line names the colours
in the image and the base colours; the colour list shows the 256 most frequent colours and,
below them, how many more there are.

## Apple II hi-res and Atari 2600

**Apple II hi-res** follows the Apple II Reference Manual (1979): each byte shows 7 dots, its
top bit selects the colour group violet/green or blue/orange. A single dot in an even column
appears violet or blue, in an odd column green or orange; two neighbouring dots show white,
also across byte borders. The colour values come from Apple's IIgs Technical Note #63.
Pixelkorn chooses all bytes of a line together so that the displayed image comes closest to
the template. It does not model colour fringes at byte borders.

Dithering only works with Bayer here: the pattern shifts the template before choosing. The
solver would undo an error diffusion at the next byte, so the interface does not offer
Floyd-Steinberg and Atkinson in this mode, and the command line reports them as an error. A
method already chosen stays; the status line reports it. Image widths that are not a multiple
of 7 are padded on the right and cropped again afterwards.

**Atari 2600** uses the playfield after the Stella Programmer's Guide: 40 dots per line, two
colours per line out of 128. Hue 1 is in phase with the colour burst, hues 2 to 15 spread
evenly around the colour wheel. The eight brightness levels are not measured; Pixelkorn
spreads them linearly, so the profile is an approximation. Sprites and PAL/SECAM are missing.

## Custom profiles

The easiest way to create a custom profile is in the interface: “New profile …” in the
“System profile” card opens a dialog for name, source and the modes – per mode resolution,
pixel shape and colours, either as a fixed list, chosen from a list or as colour depth per
channel. A fixed list can come with a colour limit per cell: cell size, colours per cell and how
many of them are shared by all. Colour groups as on the Spectrum go in the file only; the dialog
keeps them when editing and points this out. With a choice from a list or a colour depth per
channel, “Subpalettes per tile” switches on the tile rule: tile size, number of subpalettes,
colours per subpalette and how many of them are shared; the dialog then works out the colours at
once itself. Colour lists can be typed, loaded from a palette file or taken from the current
result. “Save” becomes available only once everything is valid; until then a line below the
fields says what is missing. The saved profile appears in the list at once and is selected; no
restart is needed. Cancel or Esc asks before changes are lost.

If a profile is selected when creating one, it serves as the template, built-in ones included.
No profile file can hold derived colours (Amiga EHB, Shadow/Highlight on the Mega Drive) or
hold-and-modify; the copy then uses the base colours only, and the dialog points this out. “Edit …” changes a custom
profile in its file. The dialog has one field each for name and source; names taken over
unchanged keep their second language, separate German and English versions otherwise go in the
file by hand. “Delete profile …” in the dialog deletes a custom profile together with its file
after a confirmation; “None – free choice” is selected afterwards. “Remove” below the list of
modes, by contrast, removes only a mode, and a profile always keeps at least one.

By hand, a custom profile is a JSON file in UTF-8, at most 256 KB:

```json
{
  "format": 1,
  "name": "My system",
  "herkunft": {"de": "Datenblatt XY, Seite 12", "en": "Data sheet XY, page 12"},
  "modi": [
    {
      "name": {"de": "320 × 200, 4 Farben", "en": "320 × 200, 4 colours"},
      "breite": 320,
      "hoehe": 200,
      "pixelform": [5, 6],
      "palette": ["#000000", "#55FFFF", "#FF55FF", "#FFFFFF"]
    },
    {
      "name": "160 × 200, 16 of 4096",
      "breite": 160,
      "hoehe": 200,
      "pixelform": [5, 3],
      "bits": [4, 4, 4],
      "gleichzeitig": 16
    },
    {
      "name": "320 × 200, 4 of 8",
      "breite": 320,
      "hoehe": 200,
      "farbraum": ["#000000", "#FF0000", "#00FF00", "#FFFF00",
                   "#0000FF", "#FF00FF", "#00FFFF", "#FFFFFF"],
      "gleichzeitig": 4
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `format` | Version of the layout, currently `1`. Pixelkorn rejects newer versions with a message. |
| `name` | Name of the system. |
| `herkunft` | Where the values come from (optional). Text or `{"de": …, "en": …}`. |
| `modi` | 1 to 64 modes. |
| `name` (mode) | Name of the mode, text or `{"de": …, "en": …}`; without it the mode is called “Mode N” (in German “Modus N”). |
| `breite`, `hoehe` | Resolution, each 1 to 4096. |
| `pixelform` | Width : height of a screen pixel, each 1 to 64; square if missing. |
| `palette` | Fixed colours `#RRGGBB`, up to 256, all usable at once. |
| `farbraum` | Colours the mode can show, `#RRGGBB`, up to 4096; plus `gleichzeitig`. |
| `bits` | Colour depth per channel `[r, g, b]`, each 1 to 8; plus `gleichzeitig`. |
| `gleichzeitig` | How many colours at once, 1 to 256; only with `farbraum` or `bits`. |
| `zellen` | Colour limit per cell, only with `palette` (see below). |
| `kacheln` | Subpalettes per tile, only with `farbraum` or `bits` (see below). |

Names are at most 100 characters long, the origin at most 600; neither contains control characters such as
line breaks.

Pixelkorn rejects any other key with a message, so that a typo such as `pixelfrom` does
not silently lead to square pixels. Duplicate colours in `farbraum` count once. After saving,
the command line states how many colours the result actually uses – if several chosen colours
land on the same system colour, there are fewer than `gleichzeitig`.

Every mode needs exactly one of `palette`, `farbraum` or `bits`.

A colour limit per cell is described by `zellen`, for example for a ZX Spectrum with black,
the seven normal (numbers 1–7) and the seven bright colours (8–14):

```json
"zellen": {"breite": 8, "hoehe": 8, "farben": 2,
           "gruppen": [[0, 1, 2, 3, 4, 5, 6, 7], [0, 8, 9, 10, 11, 12, 13, 14]]}
```

| Field | Meaning |
|---|---|
| `breite`, `hoehe` | Size of a cell in result pixels, each 1 to 64. |
| `farben` | How many colours a cell shows, 1 to 16 and at most as many as the palette has. |
| `gemeinsam` | How many of them apply to the whole image (optional, default 0); 1 for C64 multicolour. |
| `gruppen` | Lists of palette numbers from 0 (optional); the other colours of a cell then all come from one group. |

Pixelkorn checks every combination; rules with too many of them (such as 6 of 64 colours) are
rejected with a message.

Subpalettes per tile are described by `kacheln`, for example as on the Mega Drive:

```json
"bits": [3, 3, 3],
"kacheln": {"breite": 8, "hoehe": 8, "unterpaletten": 4, "farben": 16, "gemeinsam": 1}
```

| Field | Meaning |
|---|---|
| `breite`, `hoehe` | Size of a tile in result pixels, each 1 to 64. |
| `unterpaletten` | How many subpalettes there are, 1 to 64. |
| `farben` | Colours per subpalette, shared ones included, 1 to 256. |
| `gemeinsam` | How many of them are the same in all subpalettes (optional, default 0); on the Mega Drive the backdrop colour. |

`gleichzeitig` may then be left out: it follows as subpalettes × (colours − shared) + shared,
on the Mega Drive 4 × 15 + 1 = 61. If it is given, it must match. Rules that mean too much
work for the image are rejected with a message.

On the command line, a custom profile is given by its path, the mode after a colon:

```powershell
py -3 pixelkern.py photo.jpg --profil my_system.json:2
```

In the interface, custom profiles are listed first, marked “(custom)”, when their files are in the `profile` folder next to
`pixelkorn.json`, at most 100. The identifier is the file name without `.json`, in lower case,
at most 255 characters and without control characters; if a file is accidentally called
`….json.txt`, Pixelkorn points it out. A file whose identifier is already taken (including by a
built-in profile such as `cga`) is reported at start-up and skipped, just like a faulty one. Files from the dialog take their name from the profile name
(such as `my-computer.json`) and never overwrite an existing file.

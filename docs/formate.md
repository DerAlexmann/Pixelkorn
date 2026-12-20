# Systemformate

Pixelkorn kann ein Ergebnis nicht nur als PNG speichern, sondern auch im Dateiformat des
Systems, dessen Profil gewählt ist. Die Datei enthält dann die Werte, die das System selbst
speichert: Farbnummern, Bitebenen, HAM-Steuerbits und Palettenwörter. Damalige
Malprogramme und Emulatoren können sie laden.

Gespeichert wird immer das unvergrößerte Ergebnis. Vergrößern, die Pixelform des Systems,
indiziertes PNG und der CRT-Look gelten dabei nicht. Durchsichtigkeit kennt keines der
Formate: Durchsichtige Pixel bekommen Farbnummer 0, und Pixelkorn weist darauf hin. Bei HAM
zeigen sie wie auf der Hardware die gehaltene Farbe.

## Formate je Profil

| Profil | Format | Endung |
|---|---|---|
| Amiga OCS/ECS, Amiga AGA | IFF/ILBM | `.iff` |
| CGA, Tandy/PCjr, EGA, VGA, Hercules | PCX | `.pcx` |
| Atari ST, ST monochrom, STE | Degas | `.pi1`, `.pi2`, `.pi3` |
| Macintosh | MacPaint | `.mac` |

Ohne Profil und bei eigenen Profilen gibt es nur PNG.

## Oberfläche

„Bild speichern …“ bietet im Dialog neben PNG das Format an, das zu Profil und Modus des
Ergebnisses passt. Es zählt die Endung des Dateinamens; ohne Endung hängt Pixelkorn die des
gewählten Dateityps an und fragt, falls es diese Datei schon gibt. Hinweise, etwa zu
durchsichtigen Pixeln oder zu „Skalieren“, stehen danach in der Statuszeile.

## Kommandozeile

```powershell
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
py -3 pixelkern.py foto.jpg --profil atari-st -o bild.pi1
```

`--format png|iff|pcx|degas|macpaint` wählt das Format; ohne Angabe entscheidet eine bekannte
Endung von `-o`. Mit `--crt`, `--indiziert`, `--bildschirm`, `--nur-sheet` und `--skalieren`
über 1 geht das nicht. Ein Sprite-Sheet bleibt PNG.

## Aufbau der Formate

### IFF/ILBM (Amiga)

- `FORM ILBM` mit `BMHD`, `CMAP`, `CAMG` und `BODY`; der `BODY` ist immer mit ByteRun1
  gepackt, jede Zeile einzeln, Bitebene 0 zuerst.
- `CMAP` enthält die Palette; 4-Bit-Werte des OCS werden durch Verdoppeln des Halbbytes
  zu 8 Bit (`0xA` wird `0xAA`).
- `CAMG` setzt HIRES (`0x8000`) ab 640 Punkten Breite, SUPERHIRES (`0x0020`) zusammen mit
  HIRES ab 1280, HAM (`0x0800`) und EXTRA_HALFBRITE (`0x0080`).
- `xAspect` und `yAspect` sind die Pixelform des Modus, die Seitengröße die Bildschirmgröße.
- **Extra Half-Brite**: 6 Bitebenen und 32 Palettenfarben. Pixelkorn sucht die kleinste Zahl
  Grundfarben, aus denen sich alle Farben des Ergebnisses ergeben (selbst oder halbiert).
- **HAM6**: 6 Bitebenen, Steuerbits in Ebene 4 und 5 (00 Palette, 01 Blau, 10 Rot, 11 Grün),
  16 Grundfarben.
- **HAM8**: 8 Bitebenen, Steuerbits in Ebene 6 und 7, die Farbe in Ebene 0 bis 5,
  64 Grundfarben.

### PCX (PC)

- Version 5 mit 128 Byte Kopf und Lauflängen-Kodierung je Zeile und Bitebene.
- 2 Farben mit 1 Bit, 4 Farben mit 2 Bit in einer Ebene, 16 Farben in 4 Bitebenen,
  256 Farben mit 8 Bit und der Palette am Dateiende.
- Feste Paletten (CGA, Tandy, EGA, Hercules) behalten die Reihenfolge des Systems, die
  Farbnummern entsprechen also den Hardwarewerten.
- Die Palette im Kopf enthält immer echte 8-Bit-Farbwerte, auch bei CGA. Die alte
  ZSoft-Kodierung für CGA-Paletten nutzt Pixelkorn nicht.

### Degas (Atari ST)

- 32 034 Byte: ein Wort für die Auflösung (0 niedrig, 1 mittel, 2 hoch), 16 Palettenwörter
  und 32 000 Byte Bildschirmspeicher (je 16 Punkte ein Wort je Bitebene).
- Palettenwort ST: `0RRR0GGG0BBB`. STE: Das vierte Bit jedes Kanals liegt über den drei
  alten Bits, das Halbbyte ist also nach `0321` belegt.
- Monochrom: Farbe 0 ist weiß (`0x777`), ein gesetzter Punkt schwarz.
- Feste Bildgröße (siehe unten).

### MacPaint (Macintosh)

- 512 Byte Kopf (Nullen, das heißt Standardmuster), dann 720 Zeilen zu 576 Punkten, jede
  einzeln mit PackBits gepackt; ein gesetzter Punkt ist schwarz.
- Der Dateityp `PNTG` gehört zum Dateisystem des Mac und steht nicht in der Datei.
- Feste Bildgröße (siehe unten).

## Feste Bildgröße

Degas und MacPaint speichern immer einen ganzen Bildschirm. Ist das Ergebnis kleiner, etwa
nach dem Zuschnitt, steht es oben links, und der Rest hat Farbnummer 0 (bei MacPaint weiß);
Pixelkorn weist darauf hin. Ein größeres Ergebnis ist ein Fehler.

## Quellen

- IFF/ILBM: EA IFF 85, Standard for Interchange Format Files; ILBM IFF Interleaved Bitmap
  (beide im AmigaOS-Wiki); Display Database im AmigaOS-Wiki für die CAMG-Werte; Amiga Hardware
  Reference Manual für HAM6 und Extra Half-Brite. Für die Lage der HAM8-Steuerbits gibt es
  keine Herstellerquelle; die Belegung wie bei HAM6 in den obersten Ebenen ist mit dem
  unabhängigen Leseprogramm RECOIL gegengeprüft.

Gegenprobe: RECOIL 7.0.1 liest die erzeugten IFF-Dateien (indiziert, Extra Half-Brite, HAM6,
HAM8), alle Degas-Varianten samt STE und MacPaint wie erwartet. PCX liest RECOIL nicht; dort
dienen Pillow und ein eigener Leser nach der ZSoft-Beschreibung als Gegenprobe.
- PCX: ZSoft PCX Technical Reference Manual, Revision 5.
- Degas: Beschreibungen von David Baggett und im MultimediaWiki, übereinstimmend; Atari,
  „Introduction to the STE“ für die STE-Palette.
- MacPaint: Apple Technical Note PT24 (MacPaint Document Format); Apple Technical Note
  TN1023 (PackBits).

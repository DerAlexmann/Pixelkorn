# Systemformate

Pixelkorn kann ein Ergebnis nicht nur als PNG speichern, sondern auch im Dateiformat des
Systems, dessen Profil gewählt ist. Die Datei enthält dann die Werte, die das System selbst
speichert: Farbnummern, Bitebenen, HAM-Steuerbits, Palettenwörter oder den Bildschirmspeicher.
Damalige Malprogramme und Emulatoren können sie laden.

Gespeichert wird immer das unvergrößerte Ergebnis. Vergrößern, die Pixelform des Systems,
indiziertes PNG und der CRT-Look gelten dabei nicht. Durchsichtigkeit kennt keines der
Formate. Durchsichtige Pixel bekommen meist Farbnummer 0, und Pixelkorn weist darauf hin.
Ausnahmen:

- **HAM**: Durchsichtige Pixel zeigen wie auf der Hardware die gehaltene Farbe.
- **C64**: Durchsichtige Pixel bekommen die Hintergrundfarbe ihrer Zelle.
- **MSX**: Durchsichtige Pixel bekommen Farbe 0 des TMS9918A, dort scheint die
  Hintergrundfarbe durch.
- **Apple II**: Unter durchsichtigen Pixeln wählt Pixelkorn die Punkte, die zu den Nachbarn
  passen.
- **Konsolen**: Durchsichtige Pixel bekommen Farbe 0 ihrer Unterpalette. Bei NES, Mega Drive,
  SNES, Game Boy Advance und PC Engine scheint dort wie auf der Hardware die Hintergrundfarbe
  durch; bei Master System, Game Gear und Game Boy Color ist Farbe 0 eine gewöhnliche Farbe
  der Kachel.

## Formate je Profil

| Profil | Format | Endung |
|---|---|---|
| Amiga OCS/ECS, Amiga AGA | IFF/ILBM | `.iff` |
| CGA, Tandy/PCjr, EGA, VGA, Hercules | PCX | `.pcx` |
| Atari ST, ST monochrom, STE | Degas | `.pi1`, `.pi2`, `.pi3` |
| Macintosh | MacPaint | `.mac` |
| C64, Multicolor | Koala Painter | `.koa` |
| C64, Hi-Res | Art Studio | `.art` |
| TMS9918A, Graphics II (MSX Screen 2) | SC2 | `.sc2` |
| TMS9918A, Multicolor (MSX Screen 3) | SC3 | `.sc3` |
| Apple II | Hi-Res roh, Hi-Res mit DOS-3.3-Kopf | `.hgr`, `.bin` |
| Amstrad CPC | OCP Art Studio mit Palette | `.scr` und `.pal` |
| BBC Micro | Bildschirmabzug | `.bb0`, `.bb1`, `.bb2` |
| NES | Kacheln, Palette, Nametable | `.chr`, `.pal`, `.map` |
| Master System, Game Gear | Kacheln, Palette, Kachelkarte | `.chr`, `.pal`, `.map` |
| Mega Drive, auch Shadow/Highlight | Kacheln, Palette, Kachelkarte | `.chr`, `.pal`, `.map` |
| SNES, Modus 1 | Kacheln 4 Bit, Palette, Kachelkarte | `.chr`, `.pal`, `.map` |
| SNES, 256 Farben | Kacheln 8 Bit, Palette, Kachelkarte | `.chr`, `.pal`, `.map` |
| Game Boy Color | Kacheln, Palette, Kachelkarte, Attribute | `.chr`, `.pal`, `.map`, `.atr` |
| Game Boy Advance, Kacheln 4 Bit | Kacheln 4 Bit, Palette, Kachelkarte | `.chr`, `.pal`, `.map` |
| Game Boy Advance, 256 Farben | Kacheln 8 Bit oder Bitmap Modus 4 | `.chr`, `.pal`, `.map` oder `.bin`, `.pal` |
| PC Engine | Kacheln, Palette, Kachelkarte | `.chr`, `.pal`, `.map` |

Ohne Profil, bei eigenen Profilen, beim TMS9918A im Textmodus sowie für PC-98, Lynx, Neo Geo
und Atari 2600 gibt es nur PNG.

Beim **BBC Micro** speichert der Abzug keine Palette; er gilt mit der Standardpalette des
Modus. In Mode 2 sind das alle 8 Farben, das passt immer. Mode 0 zeigt Schwarz und Weiß,
Mode 1 Schwarz, Rot, Gelb und Weiß. Dafür hat das Profil die Modi „Mode 0, Standardfarben“
und „Mode 1, Standardfarben“, deren Ergebnis immer in den Abzug passt. Bei den Modi mit frei
gewählten Farben nennt die Fehlermeldung die Stelle einer fremden Farbe und den passenden
festen Modus.

## Oberfläche

„Bild speichern …“ bietet im Dialog neben PNG die Formate an, die zu Profil und Modus des
Ergebnisses passen; beim Apple II sind es zwei. Jeder Dateityp nennt Format, System und die
Endungen, die entstehen, etwa „OCP Art Studio (Amstrad CPC) – \*.scr + \*.pal“. Es zählt die
Endung des Dateinamens; ohne Endung hängt Pixelkorn die des gewählten Dateityps an.

Beim CPC entsteht neben der `.scr` die Palette `.pal` mit gleichem Namen. Gibt es eine der
Dateien schon, fragt Pixelkorn einmal und nennt alle, die ersetzt würden; das gilt für jedes
Format, auch PNG. Hinweise, etwa zur Begleitdatei, zu durchsichtigen Pixeln oder zu „Skalieren“, stehen
danach in der Statuszeile. Pixelkorn schreibt erst beide Dateien als Zwischendateien und
ersetzt dann die alten. Scheitert das Schreiben, bleiben vorhandene Dateien unverändert.
Scheitert erst das Ersetzen der `.pal`, nennt die Meldung die Dateien, die schon neu sind.

Bei den Konsolen entstehen so drei oder vier Dateien gleichen Namens, etwa `level.chr`,
`level.pal` und `level.map`. Für die Kachelkarte braucht Pixelkorn die Unterpaletten der
Rechnung; sie gehören zum Ergebnis, das gerade angezeigt wird.

## Kommandozeile

```powershell
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
py -3 pixelkern.py foto.jpg --profil atari-st -o bild.pi1
py -3 pixelkern.py foto.jpg --profil cpc:1 -o bild.scr
py -3 pixelkern.py level.png --profil snes:3 -o level.chr
```

`--format` wählt das Format: `png`, `iff`, `pcx`, `degas`, `macpaint`, `koala`, `artstudio`,
`sc2`, `sc3`, `hgr`, `dos33`, `cpc`, `bbc`, `nes`, `sms`, `gg`, `md`, `snes`, `snes8`, `gbc`,
`gba`, `gba8`, `gba-bitmap` oder `pce`. Ohne Angabe entscheidet eine bekannte Endung
von `-o`; `.chr` wählt das Kachelformat des Modus, `.bin` beim Game Boy Advance die Bitmap. Mit `--crt`, `--indiziert`, `--bildschirm`, `--nur-sheet` und `--skalieren` über 1
geht das nicht. Ein Sprite-Sheet bleibt PNG. Begleitdateien (`.pal`, `.map`, `.atr`)
bekommen dieselbe Nummer wie die Hauptdatei, wenn Pixelkorn einen freien Namen sucht.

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

### Koala Painter (C64 Multicolor)

- 10 003 Byte: Ladeadresse `$6000`, 8000 Byte Bitmap, 1000 Byte Bildschirmspeicher,
  1000 Byte Farb-RAM und 1 Byte Hintergrundfarbe.
- Je Zelle von 4 × 8 Punkten: `00` Hintergrund, `01` oberes und `10` unteres Halbbyte des
  Bildschirmspeichers, `11` Farb-RAM.
- Als Hintergrund kommen die Farben in Frage, neben denen jede Zelle mit höchstens drei
  weiteren auskommt. Davon nimmt Pixelkorn die mit den meisten Pixeln, bei Gleichstand die
  kleinere Nummer.

### Art Studio (C64 Hi-Res)

- 9002 Byte: Ladeadresse `$2000`, 8000 Byte Bitmap und 1000 Byte Bildschirmspeicher.
- Je Zelle von 8 × 8 Punkten zwei Farben: Ein gesetztes Bit nimmt das obere, ein gelöschtes
  das untere Halbbyte des Bildschirmspeichers.

### SC2 und SC3 (MSX)

- BSAVE-Abzug des Videospeichers: Kennbyte `&HFE`, Start-, End- (einschließlich) und
  Ausführadresse, dann 16 384 Byte von `&H0000` bis `&H3FFF`. Die Spriteliste ist leer.
- **Screen 2**: Mustertabelle bei `&H0000`, Namen bei `&H1800` (in jedem Drittel 0 bis 255
  der Reihe nach), Farben bei `&H2000`. Je 8 × 1 Punkte zwei Farben, ein gesetztes Bit
  nimmt das obere Halbbyte.
- **Screen 3**: Muster bei `&H0000`, Namen bei `&H0800`. Eine Farbe gilt für 4 × 4 Punkte;
  ein Musterbyte hält zwei Blöcke, den linken im oberen Halbbyte. Die Namen folgen der
  Belegung von MSX-BASIC.

### Apple II Hi-Res

- `.hgr`: die rohen 8192 Byte der Grafikseite ab `$2000`, mit der Zeilenfolge des Apple II.
- `.bin`: dieselben Daten als B-Datei von DOS 3.3, davor 4 Byte mit Ladeadresse und Länge.

### OCP Art Studio (Amstrad CPC)

- `.scr`: 16 384 Byte Bildschirmspeicher ab `&C000`; Zeile y liegt bei
  (y mod 8) · `&800` + (y ÷ 8) · 80. Die Bits der Punkte folgen dem Modus (Mode 0 bis 2).
- `.pal`: 239 Byte mit dem Modus, 16 Stiften zu je 12 Hardware-Farben (Animation, hier immer
  gleich) und der Randfarbe. Stift n ist Farbe n des Ergebnisses; unbenutzte Stifte bekommen
  die Farbe von Stift 0.
- Beide Dateien haben einen AMSDOS-Kopf von 128 Byte: Name, Typ 2 (binär), Länge,
  Ladeadresse und die Summe der Bytes 0 bis 66 in Byte 67 und 68.
- Die Farben des Ergebnisses müssen zu den 27 Farben des CPC passen.

### Bildschirmabzug (BBC Micro)

- 20 480 Byte Bildschirmspeicher ab `&3000` in Mode 0, 1 oder 2: je Zeichenzelle 8 Byte
  für 8 Zeilen, je Zeichenzeile 640 Byte.
- Die Endung nennt den Modus (`.bb0`, `.bb1`, `.bb2`). Eine Palette steht nicht in der Datei.

### Konsolen

Allen Konsolen gemeinsam:

- Die Kacheln sind 8 × 8 Pixel groß. Gleiche Kacheln stehen nur einmal in der `.chr`; wo die
  Hardware spiegeln kann (alle außer NES und PC Engine), auch waagerecht, senkrecht oder
  beidseitig gespiegelte. Die Karte setzt dann die Spiegelbits.
- Die Kachelkarte hat die Größe des Ergebnisses, auf ganze Kacheln aufgefüllt, und zählt die
  Kacheln ab 0, Zeile für Zeile, ohne Aufteilung in Seiten zu 32 Kacheln, wie manche Werkzeuge
  sie schreiben. Beim NES ist sie immer die ganze Nametable.
- Die `.pal` enthält alle Unterpaletten des Modus nacheinander; nicht benutzte wiederholen
  die erste. Bei 256 Farben ohne Kachelregel sind es 256 Farben.
- Jede Kachel nimmt die erste Unterpalette, die alle ihre Farben enthält.

| Konsole | Kacheln (`.chr`) | Farben (`.pal`) | Karteneintrag (`.map`) |
|---|---|---|---|
| NES | 16 Byte: Ebene 0 mit 8 Zeilen, dann Ebene 1 | 1 Byte je Farbe, NES-Farbnummer | 960 Byte Nametable + 64 Byte Attributtabelle |
| Master System | 32 Byte: je Zeile 4 Byte, Ebene 0 zuerst | 1 Byte: `00BBGGRR` | 2 Byte, Little Endian: Kachel Bit 0–8, Spiegeln Bit 9/10, Palette Bit 11 |
| Game Gear | wie Master System | 2 Byte, Little Endian: Rot Bit 0–3, Grün 4–7, Blau 8–11 | wie Master System |
| Mega Drive | 32 Byte: je Byte zwei Pixel, links im hohen Halbbyte | 2 Byte, Big Endian: `0000BBB0GGG0RRR0` | 2 Byte, Big Endian: Kachel Bit 0–10, Spiegeln 11/12, Palette 13/14, Priorität 15 |
| SNES 4 Bit | 32 Byte: Ebenen 0/1 zeilenweise verschränkt, dann 2/3 | 2 Byte BGR555, Little Endian | 2 Byte, Little Endian: Kachel Bit 0–9, Palette 10–12, Spiegeln 14/15 |
| SNES 8 Bit | 64 Byte: Ebenen paarweise wie bei 4 Bit | 256 Farben BGR555 | wie SNES 4 Bit, Palette 0 |
| Game Boy Color | 16 Byte: je Zeile 2 Byte, Ebene 0 zuerst | 2 Byte BGR555 | `.map` 1 Byte Kachel; `.atr` 1 Byte: Palette Bit 0–2, Bank Bit 3, Spiegeln 5/6 |
| Game Boy Advance 4 Bit | 32 Byte: je Byte zwei Pixel, links im niedrigen Halbbyte | 2 Byte BGR555 | 2 Byte, Little Endian: Kachel Bit 0–9, Spiegeln 10/11, Palette 12–15 |
| Game Boy Advance 8 Bit | 64 Byte: je Pixel ein Byte | 256 Farben BGR555 | wie 4 Bit, Palette 0 |
| PC Engine | 32 Byte: Ebenen paarweise wie beim SNES | 2 Byte, Little Endian: Blau Bit 0–2, Rot 3–5, Grün 6–8 | 2 Byte, Little Endian: Kachel Bit 0–11, Palette 12–15 |

Beim **NES** steht in der Attributtabelle je Byte die Unterpalette von vier Bereichen zu
16 × 16 Pixel, links oben in den niedrigsten Bits. Schwarz bekommt die Nummer `$0F`, nie `$0D`.

Beim **Mega Drive mit Shadow/Highlight** schreibt Pixelkorn die Grundfarben und setzt die
Priorität 1, damit die Kacheln nicht abgedunkelt werden. Farben aus Schatten und Licht
entstehen auf der Hardware über Prioritäten und Sprites; eine Kachel, die sie braucht,
bekommt die nächste Grundfarbe, und ein Hinweis nennt das.

Die **Bitmap Modus 4** des Game Boy Advance (`.bin`) sind 240 × 160 Byte, je Pixel eine
Farbnummer, dazu die `.pal` mit 256 Farben.

Mehr verschiedene Kacheln, als die Karte nummerieren kann, sind ein Fehler, und es entsteht
nichts: NES 256, Game Boy Color 512, SNES und Game Boy Advance 1024, Mega Drive 2048, Master
System und Game Gear 512, PC Engine 4096. Bei Master System und Game Gear fasst der
Kachelspeicher nur 448 Kacheln, bei der PC Engine 2048; darüber gibt es einen Hinweis, die
Dateien sind gültig. Dithering über ein ganzes Bild ergibt beim NES meist zu viele Kacheln.

## Feste Bildgröße

Bis auf IFF, PCX und die Kachelformate der Konsolen speichern alle Formate einen ganzen
Bildschirm; beim NES ist das die Nametable mit 256 × 240, bei der Bitmap des Game Boy Advance
240 × 160. Die übrigen Kachelformate füllen das Ergebnis nur auf ganze Kacheln auf, mit
Hinweis. Ist das Ergebnis
kleiner, etwa nach dem Zuschnitt, steht es oben links, und Pixelkorn weist darauf hin. Der
Rest hat Farbnummer 0, bei MacPaint ist er weiß, bei Koala hat er die Hintergrundfarbe. Ein
größeres Ergebnis ist ein Fehler.

## Quellen

- IFF/ILBM: EA IFF 85, Standard for Interchange Format Files; ILBM IFF Interleaved Bitmap
  (beide im AmigaOS-Wiki); Display Database im AmigaOS-Wiki für die CAMG-Werte; Amiga Hardware
  Reference Manual für HAM6 und Extra Half-Brite. Für die Lage der HAM8-Steuerbits gibt es
  keine Herstellerquelle; die Belegung wie bei HAM6 in den obersten Ebenen ist mit dem
  unabhängigen Leseprogramm RECOIL gegengeprüft.
- PCX: ZSoft PCX Technical Reference Manual, Revision 5.
- Degas: Beschreibungen von David Baggett und im MultimediaWiki, übereinstimmend; Atari,
  „Introduction to the STE“ für die STE-Palette.
- MacPaint: Apple Technical Note PT24 (MacPaint Document Format); Apple Technical Note
  TN1023 (PackBits).
- C64: Commodore 64 Programmer's Reference Guide für Bitmap, Bildschirmspeicher und Farb-RAM;
  der Aufbau der Dateien von Koala Painter und Art Studio nach mehreren übereinstimmenden
  Beschreibungen.
- MSX: TMS9918A Data Manual (Texas Instruments) für Graphics II und Multicolor; der
  BSAVE-Kopf nach mehreren übereinstimmenden Beschreibungen.
- Apple II: Apple II Reference Manual (1979) für die Grafikseite; der Kopf der B-Datei von
  DOS 3.3 nach übereinstimmenden Beschreibungen.
- CPC: Speicheraufbau, Punktbits und AMSDOS-Kopf nach cpcwiki und dem Quelltext des
  Assemblers Pasmo, übereinstimmend; die Palettendatei von OCP Art Studio nach cpcwiki.
- BBC Micro: Bitlage und Speicheraufbau nach zwei übereinstimmenden Beschreibungen; die
  Standardfarben von Mode 1 bestätigt RECOIL.

- Konsolen: Herstellerhandbücher waren nicht erreichbar; es gibt nur Beschreibungen aus der
  Szene, deshalb die Gegenproben unten. Die Bitlagen folgen nesdev (NES), SMS Power (Master
  System, Game Gear), plutiedev und dem Quelltext von SGDK (Mega Drive), fullsnes (SNES), Pan
  Docs (Game Boy Color) und GBATEK (Game Boy Advance); die PC Engine nach übereinstimmenden
  Beschreibungen. Die Farben des Game Gear folgen dem Quelltext von MAME.

Gegenprobe der Konsolenformate mit fremden Werkzeugen:

- **SuperFamiconv 0.12.0-beta4** liest die Dateien für SNES (4 und 8 Bit), Game Boy Color,
  Game Boy Advance (4 und 8 Bit), Master System und PC Engine Pixel für Pixel wie erwartet,
  ebenso die Karten mit Spiegelbits.
- **NESTiler 1.2** erzeugt für dasselbe Bild Byte für Byte dieselben NES-Dateien.
- An zwei Stellen weicht SuperFamiconv von den Quellen ab, Pixelkorn folgt den Quellen: beim
  Mega Drive steht der linke Pixel im hohen Halbbyte (SGDK), beim Game Gear liegt Rot in den
  Bits 0 bis 3 (MAME).

Gegenprobe mit RECOIL 7.0.1:

- **Wie erwartet gelesen:** IFF (indiziert, Extra Half-Brite, HAM6, HAM8), alle
  Degas-Varianten samt STE, MacPaint, Koala, Art Studio, SC2, SC3, die CPC-Dateien in allen
  drei Modi und die BBC-Abzüge.
- **Apple II `.hgr`:** RECOIL zeigt sie einfarbig. Die Bits stimmen mit dem Ergebnis überein.
- **Nicht gelesen:** die `.bin` mit DOS-3.3-Kopf und PCX. Für PCX dienen Pillow und ein
  eigener Leser nach der ZSoft-Beschreibung als Gegenprobe.

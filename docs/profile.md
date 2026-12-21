# Systemprofile

Ein Systemprofil beschreibt, was ein Bildschirm eines alten Rechners zeigen kann: Auflösung,
Form der Pixel und Farben. Mit einem Profil passt Pixelkorn das Ergebnis in diese Grenzen ein –
das Bild sieht dann aus, als wäre es auf dem System entstanden.

## Eingebaute Profile

| Kennung | System | Modi |
|---|---|---|
| `cga` | IBM CGA | 320 × 200 mit 4 Farben (Paletten 0 und 1, Modus 5, je dunkel und hell), 640 × 200 Schwarz/Weiß |
| `tandy` | IBM PCjr / Tandy 1000 | 160 × 200 und 320 × 200 mit 16 Farben, 640 × 200 mit 4 aus 16 |
| `ega` | IBM EGA | 320 × 200 und 640 × 200 mit 16 Farben, 640 × 350 mit 16 aus 64 |
| `vga` | IBM VGA | 320 × 200 mit 256 Farben, 640 × 480 mit 16, je aus 262 144 |
| `atari-st` | Atari ST | 320 × 200 mit 16, 640 × 200 mit 4 aus 512 Farben |
| `atari-st-mono` | Atari ST (SM124) | 640 × 400 Schwarz/Weiß |
| `atari-ste` | Atari STE | 320 × 200 mit 16, 640 × 200 mit 4 aus 4096 Farben |
| `amiga-ocs` | Amiga OCS/ECS | 320 × 256 (PAL) und 320 × 200 (NTSC) mit 32, 640 × 256 und 640 × 200 mit 16 aus 4096; Lowres auch als EHB mit 32 + 32 halbhellen und als HAM6 mit 16 Grundfarben |
| `amiga-aga` | Amiga AGA | dieselben Auflösungen und SuperHires 1280 × 256 und 1280 × 200, je mit 256 aus 16,7 Millionen Farben; alle auch als HAM8 mit 64 Grundfarben |
| `cpc` | Amstrad CPC | Modus 0 160 × 200 mit 16, Modus 1 320 × 200 mit 4, Modus 2 640 × 200 mit 2 aus 27 Farben |
| `bbc` | BBC Micro | Mode 0 640 × 256 mit 2, Mode 1 320 × 256 mit 4, Mode 2 160 × 256 mit 8 Farben; Mode 0 und 1 zusätzlich mit den Standardfarben (Schwarz/Weiß; Schwarz, Rot, Gelb, Weiß) |
| `pc-98` | NEC PC-98 | 640 × 400 mit 16 aus 4096 Farben |
| `lynx` | Atari Lynx | 160 × 102 mit 16 aus 4096 Farben |
| `hercules` | Hercules | 720 × 348 Schwarz/Weiß |
| `mac` | Apple Macintosh (1 Bit) | 512 × 342 Schwarz/Weiß |
| `c64` | Commodore 64 | Hi-Res 320 × 200 mit 2 Farben je 8 × 8, Multicolor 160 × 200 mit 3 je 4 × 8 und einer gemeinsamen, aus 16 Farben; je nach Colodore und nach Peptos Palette von 2001 |
| `tms9918a` | TMS9918A (MSX1, TI-99/4A, ColecoVision) | Graphics II 256 × 192 mit 2 aus 15 Farben je 8 Pixel einer Zeile, Text 240 × 192 mit 2 aus 15, Multicolor 64 × 48 mit 15 |
| `nes` | Nintendo NES | 256 × 240 und 256 × 224 mit 13 aus 54 Farben, 4 Unterpaletten je 16 × 16 |
| `master-system` | Sega Master System | 256 × 192 mit 32 aus 64 Farben, 2 Paletten je 8 × 8 |
| `game-gear` | Sega Game Gear | 160 × 144 mit 32 aus 4096 Farben, 2 Paletten je 8 × 8 |
| `mega-drive` | Sega Mega Drive | 320 × 224 (NTSC), 320 × 240 (PAL) und 256 × 224 mit 61 aus 512 Farben, 4 Paletten je 8 × 8, jeweils auch mit Shadow/Highlight |
| `apple-ii` | Apple II | Hi-Res 280 × 192 mit 6 Farben; je Byte 7 Punkte und ein Bit für die Farbgruppe (Violett/Grün oder Blau/Orange), zwei Nachbarpunkte zeigen Weiß |
| `atari-2600` | Atari 2600 (NTSC) | Playfield 40 × 192 mit 2 aus 128 Farben je Zeile (Näherung) |
| `pc-engine` | NEC PC Engine / TurboGrafx-16 | 256 × 224 und 512 × 240 mit 241 aus 512 Farben, 16 Paletten je 8 × 8 |
| `snes` | Super Nintendo | 256 × 224 (NTSC) und 256 × 239 (PAL) mit 256 aus 32 768 Farben; Modus 1 mit 121 Farben, 8 Paletten je 8 × 8 |
| `game-boy-color` | Game Boy Color | 160 × 144 mit 32 aus 32 768 Farben, 8 Paletten je 8 × 8 |
| `game-boy-advance` | Game Boy Advance | 240 × 160 mit 256 aus 32 768 Farben; Kacheln mit 4 Bit: 241 Farben, 16 Paletten je 8 × 8 |
| `neo-geo` | SNK Neo Geo | 320 × 224 mit 256 aus 32 768 Farben |

`py -3 pixelkern.py --profile` listet alle Modi mit ihrer Nummer.

## Woher die Werte kommen

Die Farben entstehen aus Formeln der Hardware oder aus veröffentlichten Messungen, nicht aus abgeschriebenen Emulator-Tabellen:

- **RGBI** (CGA, PCjr/Tandy, EGA im 200-Zeilen-Modus): Jedes Grundbit liefert 2/3 der vollen
  Helligkeit, das Intensitätsbit 1/3 dazu; Farbe 6 wird Braun mit halbem Grün. Das ist die
  Umsetzung, die IBM in den Standard-Palettenregistern von EGA und VGA festgelegt hat. Einzelne
  Monitore weichen davon ab – der IBM 5153 etwa zeigt ein helleres Braun.
- **EGA 64 Farben**: zwei Bit je Kanal (rgbRGB), Grundbit 2/3, Zusatzbit 1/3.
- **Bit je Kanal** (VGA 6 Bit, Atari ST 3 Bit, Master System 2 Bit, STE, Amiga OCS, PC-98,
  Lynx und Game Gear 4 Bit, SNES, Game Boy Color, Game Boy Advance und Neo Geo 5 Bit,
  Amiga AGA 8 Bit, BBC 1 Bit): gleichmäßige Stufen von 0 bis 255.
- **Amstrad CPC**: drei Stufen je Kanal (0, halb, voll), zusammen 27 Farben.
- **Commodore 64**: Peptos Colodore-Modell (2017) mit seinen Vorgaben – Helligkeitsstufen
  und Farbwinkel des VIC-II, YUV mit dem Abgleich des Commodore 1084S, Gamma PAL 2,8 nach
  sRGB 2,2. Dazu Peptos ältere Palette von 2001, so wie er sie veröffentlicht.
- **TMS9918A**: Tabelle 2-3 des TI-Datenblatts (1982) gibt Y, R-Y und B-Y; R und B folgen
  aus den Farbdifferenzen um 0,47, G aus Y = 0,299 R + 0,587 G + 0,114 B. Hellrot liegt über
  Weiß und wird begrenzt.
- **NES**: Spannungen des 2C02, gemessen von lidnariq (NESdev, „NTSC video“). Farbtöne sind
  Rechteckwellen zwischen tiefem und hohem Pegel; ihre Grundwelle gibt die Sättigung, Ton 8
  liegt auf dem Farbburst. Normiert zwischen Austastpegel (Schwarz) und $20 (Weiß), YUV nach
  SMPTE 170M; Kanäle außerhalb des Bereichs werden begrenzt, $0D unter dem Austastpegel wird
  Schwarz. Von 64 Plätzen sind 54 Farben verschieden.
- **Mega Drive**: acht Stufen je Kanal, gemessen von TmEE (Spritesmind, 2015):
  0, 52, 87, 116, 144, 172, 206, 255.

### Abgeleitete Farben

Manche Systeme bilden aus den gewählten Farben weitere. Pixelkorn wählt dann nur die
Grundfarben passend zum Bild; die abgeleiteten kommen von selbst dazu und stehen dem
Dithering zur Verfügung.

- **Amiga Extra Half-Brite** (Amiga Hardware Reference Manual): Die sechste Bitebene
  halbiert die Farbe; jeder 4-Bit-Kanal wird abgerundet (aus 15 wird 7). 32 freie Farben und
  ihre halbhellen Fassungen, nur in Lowres.
- **Mega Drive Shadow/Highlight**: Jede Farbe gibt es zusätzlich abgedunkelt und aufgehellt,
  mit den Stufen von TmEE: Schatten 0, 29, 52, 70, 87, 101, 116, 130; Licht 130, 144, 158,
  172, 187, 206, 228, 255.

Vereinfachungen: Blinkfarben des BBC Micro sind nicht nachgebildet; beim Lynx gelten 16 Farben für
das ganze Bild, obwohl die Hardware 16 je Zeile erlaubt. Bei CGA ist der Hintergrund immer
Schwarz. Die Konsolen bilden nur den Hintergrund nach; Sprites mit ihren eigenen Paletten
und die Transparenz des TMS9918A sind nicht nachgebildet. Die Farbbetonung des NES und das
Dunkel-Bit des Neo Geo sind nicht nachgebildet; der Neo Geo zeigt bis zu 3840 Farben,
Pixelkorn höchstens 256, ohne Unterpaletten. Die Stufen der PC Engine sind nicht gemessen,
sondern gleichmäßig verteilt. Shadow/Highlight hängt auf dem Mega Drive an Ebenen-Priorität und
besonderen Sprite-Farben; Pixelkorn erlaubt Schatten und Licht in jedem Pixel, aber nur zu den
Farben der Palette, die die Kachel gewählt hat.

## Pixelform

Viele alte Bildschirme hatten keine quadratischen Pixel: 320 × 200 Pixel füllten eine
4:3-Bildröhre, also war jedes Pixel etwas höher als breit (5 : 6). Die eingebauten Profile
berechnen die Pixelform aus der 4:3-Fläche. Quadratische Pixel haben die Handhelds (Lynx,
Game Gear, Game Boy Color und Advance), der Macintosh und der Textmodus des TMS9918A, der mit
demselben Pixeltakt wie 256 × 192 läuft und nur breitere Ränder hat.

Pixelkorn berücksichtigt die Pixelform an zwei Stellen:

- **Raster**: Das Ergebnis behält auf dem Bildschirm des Systems das Seitenverhältnis der Vorlage.
  Aus einem 4:3-Foto werden bei CGA so volle 320 × 200 Pixel.
- **Speichern in der „Pixelform des Systems“** (Kommandozeile `--bildschirm`): Das Bild wird
  in der Pixelform vergrößert, z. B. jedes Pixel 5 breit und 6 hoch. Jedes Pixel wird
  mindestens so breit und hoch wie die gewählte Vergrößerung. Bei quadratischen Pixeln ist die
  Option in der Oberfläche gesperrt.

## Raster mit Profil

Ohne eigene Rasterangabe passt Pixelkorn das Bild so groß wie möglich in die Auflösung des Modus
ein, aber nie mit mehr Pixeln, als die Vorlage hat. Breite, Höhe, Blockgröße oder die
Rastererkennung lassen sich weiter nutzen, um kleiner zu rechnen; die fehlende Seite folgt dann der
Pixelform. Wäre das Ergebnis größer als der Modus, meldet Pixelkorn das.

## Farben mit Profil

- Hat ein Modus eine feste Palette (etwa CGA), gelten genau diese Farben.
- Kann der Modus nur einen Teil seiner Farben gleichzeitig zeigen (etwa 16 aus 512), wählt
  Pixelkorn sie per k-means passend zum Bild und rastet jede auf die nächste darstellbare Farbe
  ein.
- Ein Umriss nimmt ebenfalls eine darstellbare Farbe und belegt einen der gleichzeitigen Plätze.
- Soll das Bild für den Umriss wachsen, passt Pixelkorn es 2 Pixel kleiner ein, damit es samt
  Umriss in der Auflösung des Modus bleibt.
- Ein Profil ersetzt Farbzahl und feste Palette; beides zusammen geht nicht.
- Kleine Paletten wie NES oder C64 haben oft keine blassen Zwischentöne. Blasse
  Farben der Vorlage, etwa Hauttöne, landen dann auf Grau, weil das der kleinste Abstand ist.
  Mehr Sättigung unter „Vorbereiten“ (etwa 150 bis 200 %) lenkt sie auf die bunten Farben.

## Farbgrenzen je Zelle

Manche Systeme zeigen nicht jede Farbe an jeder Stelle, sondern nur wenige je Zelle:

| Modus | Zelle | Farben je Zelle |
|---|---|---|
| C64 Hi-Res 320 × 200 | 8 × 8 | 2 aus 16 |
| C64 Multicolor 160 × 200 | 4 × 8 | 3 aus 16 und eine Hintergrundfarbe, die für das ganze Bild gilt |
| TMS9918A Graphics II 256 × 192 | 8 × 1 | 2 aus 15 |

Pixelkorn wählt je Zelle die Farben, mit denen die Zelle der Vorlage am nächsten kommt: Es
probiert alle erlaubten Kombinationen durch und misst den Abstand jedes Pixels zur nächsten
gewählten Farbe in OKLab. Gemeinsame Farben wie der Hintergrund beim C64 gelten für alle Zellen;
Pixelkorn probiert jede mögliche Wahl und nimmt die mit dem kleinsten Gesamtfehler. Zellen
zählen von links oben, angeschnittene Zellen am Rand ebenso. Durchsichtige Pixel zählen nicht
mit.

Dithering mischt danach nur die Farben der jeweiligen Zelle – so entstehen keine Farben, die
die Zelle nicht zeigen kann. Entfernen einzelner Pixel und Umriss laufen nach der Farbwahl;
verletzen sie eine Zellgrenze, rechnet Pixelkorn die betroffenen Zellen noch einmal. Das
Ergebnis hält die Grenze also immer ein; ein Umriss kann dabei in Zellen, die seine Farbe nicht
zeigen, eine der Zellfarben annehmen.

Einen ZX Spectrum (8 × 8, 2 Farben, beide normal oder beide hell) baut Pixelkorn nicht ein: Die
ULA des 48K liefert Helligkeit und Farbdifferenzen, deren Pegel je Farbe nirgends veröffentlicht
sind. Als eigenes Profil lässt er sich anlegen (siehe `zellen` unten); die Profilkarte nennt
die Zellregel des gewählten Modus, und die Rasterlinien zeigen die Zellgrenzen.

## Unterpaletten je Kachel

Die Konsolen zeigen viele Farben auf einmal, aber jede Kachel nur die einer Unterpalette:

| Modus | Kachel | Unterpaletten | Farben |
|---|---|---|---|
| NES | 16 × 16 | 4 mit je 3 Farben und einer gemeinsamen Hintergrundfarbe | 13 |
| Master System, Game Gear | 8 × 8 | 2 mit je 16 Farben | 32 |
| Mega Drive | 8 × 8 | 4 mit je 15 Farben und einer gemeinsamen | 61 |
| PC Engine | 8 × 8 | 16 mit je 15 Farben und einer gemeinsamen | 241 |
| SNES Modus 1 | 8 × 8 | 8 mit je 15 Farben und einer gemeinsamen | 121 |
| Game Boy Color | 8 × 8 | 8 mit je 4 Farben | 32 |
| Game Boy Advance, Kacheln mit 4 Bit | 8 × 8 | 16 mit je 15 Farben und einer gemeinsamen | 241 |

Pixelkorn wählt die Unterpaletten passend zum Bild: Es teilt die Kacheln nach ihren Farben in
Gruppen, sucht für jede Gruppe per k-means ihre Farben, rastet sie auf darstellbare Farben ein
und ordnet jede Kachel der Unterpalette zu, mit der sie der Vorlage am nächsten kommt. Das
wiederholt es einige Male, bis sich nichts mehr ändert. Gemeinsame Farben wählt es über alle
Kacheln. Kacheln zählen von links oben; durchsichtige Pixel zählen nicht mit. Die Profilkarte
nennt die Kachelregel des gewählten Modus, und die Rasterlinien zeigen die Kachelgrenzen.

Dithering, Entfernen einzelner Pixel und Umriss halten die Unterpalette der Kachel ein, wie bei
den Farbgrenzen je Zelle. Die Umrissfarbe wird zur gemeinsamen Farbe; gibt es keine, belegt sie
in jeder Unterpalette einen Platz. Gleiche Farben in mehreren Unterpaletten zählen einzeln:
Das Ergebnis kann daher weniger verschiedene Farben haben, als der Modus nennt.

## Hold-and-Modify (Amiga HAM)

Im HAM-Modus nimmt jeder Pixel entweder eine von wenigen Grundfarben oder übernimmt die Farbe
des Pixels links von ihm und ändert genau einen Kanal (Rot, Grün oder Blau). So stehen viele
Farben auf einmal im Bild, aber harte Farbwechsel brauchen eine Grundfarbe oder bis zu drei
Pixel – die typischen Farbsäume.

| Modus | Grundfarben | Änderung | Auflösungen | Quelle |
|---|---|---|---|---|
| HAM6 (OCS/ECS) | 16 aus 4096 | setzt einen 4-Bit-Kanal | nur Lowres | Amiga Hardware Reference Manual, Tabelle 3-19 |
| HAM8 (AGA) | 64 aus 16,7 Millionen | setzt die oberen 6 Bit eines Kanals, die unteren 2 bleiben | alle | Lisa-Spezifikation (Commodore 391227-01) |

Pixelkorn wählt die Grundfarben per k-means über das ganze Bild und geht dann jede Zeile von
links nach rechts: Je Pixel nimmt es die nächste Farbe, die es erreichen kann – eine Grundfarbe
oder die Farbe links mit einem geänderten Kanal, für den es den Wert nächst der Vorlage und
seine beiden Nachbarn probiert. Jede Zeile beginnt mit Grundfarbe 0 (der dunkelsten), wie
die Hardware mit COLOR00. Durchsichtige Pixel halten die Farbe links von ihnen.

Floyd-Steinberg und Atkinson verteilen den Fehler wie sonst auch. Bayer verschiebt die Vorlage
vor der Wahl um Bruchteile einer Änderungsstufe (bei HAM6 17, bei HAM8 4 Helligkeitswerte).
Nach dem Entfernen einzelner Pixel und nach dem Umriss wendet Pixelkorn die Regel erneut an;
Pixel, die sie schon einhalten, bleiben dabei unverändert. Die Umrissfarbe belegt eine der
Grundfarben.

„Palette speichern“ und die Kontrastprüfung nutzen die Grundfarben, das Bild selbst kann
tausende Farben haben; ein indiziertes PNG fasst dann nicht alle. Die Steuerbits und
Bitebenen bildet Pixelkorn nicht nach: Es speichert das Bild, wie es auf dem Bildschirm
erscheint. In der Oberfläche nennt die Statuszeile die Farben im Bild und die Grundfarben;
die Farbliste zeigt die 256 häufigsten Farben und darunter, wie viele weitere es gibt.

## Apple II Hi-Res und Atari 2600

**Apple II Hi-Res** folgt dem Apple II Reference Manual (1979): Jedes Byte zeigt 7 Punkte, sein
oberstes Bit wählt die Farbgruppe Violett/Grün oder Blau/Orange. Ein einzelner Punkt in einer
geraden Spalte erscheint violett oder blau, in einer ungeraden grün oder orange; zwei
Nachbarpunkte zeigen Weiß, auch über Bytegrenzen hinweg. Die Farbwerte stammen aus Apples
IIgs Technical Note #63. Pixelkorn wählt je Zeile alle Bytes gemeinsam so, dass das
angezeigte Bild der Vorlage am nächsten kommt. Farbsäume an Bytegrenzen bildet es nicht nach.

Dithering geht hier nur mit Bayer: Das Muster verschiebt die Vorlage vor der Wahl. Eine
Fehlerverteilung würde der Löser beim nächsten Byte wieder umwerfen, deshalb bietet die
Oberfläche Floyd-Steinberg und Atkinson in diesem Modus nicht an, und die Kommandozeile meldet
sie als Fehler. Ein schon gewähltes Verfahren bleibt stehen; die Statuszeile meldet es.
Bildbreiten, die kein Vielfaches von 7 sind, füllt Pixelkorn rechts auf und schneidet danach
wieder ab.

**Atari 2600** nutzt das Playfield nach dem Stella Programmer's Guide: 40 Punkte je Zeile, zwei
Farben je Zeile aus 128. Farbton 1 liegt in Phase mit dem Farbburst, die Farbtöne 2 bis 15
verteilen sich gleichmäßig über den Farbkreis. Die acht Helligkeitsstufen sind nicht gemessen,
Pixelkorn verteilt sie linear; das Profil ist deshalb eine Näherung. Sprites und PAL/SECAM
fehlen.

## Eigene Profile

Am einfachsten entsteht ein eigenes Profil in der Oberfläche: „Neues Profil …“ in der Karte
„Systemprofil“ öffnet einen Dialog für Name, Herkunft und die Modi – je Modus Auflösung,
Pixelform und Farben, entweder als feste Liste, als Auswahl aus einer Liste oder als Farbtiefe
je Kanal. Zu einer festen Liste gehört wahlweise eine Farbgrenze je Zelle: Zellgröße, Farben je
Zelle und wie viele davon für alle gemeinsam gelten. Farbgruppen wie beim Spectrum gehen nur in
der Datei; der Dialog behält sie beim Bearbeiten bei und weist darauf hin. Bei einer Auswahl
aus einer Liste oder einer Farbtiefe je Kanal schaltet „Unterpaletten je Kachel“ die Kachelregel
ein: Kachelgröße, Zahl der Unterpaletten, Farben je Unterpalette und davon gemeinsame; die Zahl
der Farben gleichzeitig rechnet der Dialog dann selbst aus. Farblisten lassen sich eintippen, aus einer Palettendatei laden oder aus dem
aktuellen Ergebnis übernehmen. „Speichern“ wird erst frei, wenn alles stimmt; bis dahin nennt
eine Zeile unter den Feldern, was fehlt. Das gespeicherte Profil steht sofort in der Liste und
ist gewählt, ein Neustart ist nicht nötig. Abbrechen oder Esc fragt nach, bevor Änderungen
verloren gehen.

Ist beim Anlegen ein Profil gewählt, dient es als Vorlage, auch ein eingebautes. Abgeleitete
Farben (Amiga EHB, Shadow/Highlight beim Mega Drive) und Hold-and-Modify fasst keine
Profildatei; die Kopie nutzt dann nur die Grundfarben, worauf der Dialog hinweist. „Bearbeiten …“ ändert ein eigenes Profil
in seiner Datei. Der Dialog hat je ein Feld für Name und Herkunft; unverändert übernommene
Namen behalten ihre zweite Sprache, getrennte Fassungen für Deutsch und Englisch gehen sonst
nur von Hand in der Datei. „Profil löschen …“ im Dialog löscht ein eigenes Profil samt Datei
nach einer Rückfrage; danach ist „Keins – freie Wahl“ gewählt. „Entfernen“ unter der Liste
der Modi entfernt dagegen nur einen Modus, und ein Profil behält immer mindestens einen.

Von Hand ist ein eigenes Profil eine JSON-Datei in UTF-8, höchstens 256 KB groß:

```json
{
  "format": 1,
  "name": "Mein System",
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
      "name": "160 × 200, 16 aus 4096",
      "breite": 160,
      "hoehe": 200,
      "pixelform": [5, 3],
      "bits": [4, 4, 4],
      "gleichzeitig": 16
    },
    {
      "name": "320 × 200, 4 aus 8",
      "breite": 320,
      "hoehe": 200,
      "farbraum": ["#000000", "#FF0000", "#00FF00", "#FFFF00",
                   "#0000FF", "#FF00FF", "#00FFFF", "#FFFFFF"],
      "gleichzeitig": 4
    }
  ]
}
```

| Feld | Bedeutung |
|---|---|
| `format` | Version des Aufbaus, derzeit `1`. Neuere Versionen lehnt Pixelkorn mit einer Meldung ab. |
| `name` | Name des Systems. |
| `herkunft` | Woher die Werte stammen (freiwillig). Text oder `{"de": …, "en": …}`. |
| `modi` | 1 bis 64 Modi. |
| `name` (Modus) | Name des Modus, Text oder `{"de": …, "en": …}`; fehlt er, heißt der Modus „Modus N“ (englisch „Mode N“). |
| `breite`, `hoehe` | Auflösung, je 1 bis 4096. |
| `pixelform` | Breite : Höhe eines Bildschirmpixels, je 1 bis 64; ohne Angabe quadratisch. |
| `palette` | Feste Farben `#RRGGBB`, bis 256, alle gleichzeitig nutzbar. |
| `farbraum` | Darstellbare Farben `#RRGGBB`, bis 4096; dazu `gleichzeitig`. |
| `bits` | Farbtiefe je Kanal `[r, g, b]`, je 1 bis 8; dazu `gleichzeitig`. |
| `gleichzeitig` | Wie viele Farben auf einmal, 1 bis 256; nur mit `farbraum` oder `bits`. |
| `zellen` | Farbgrenze je Zelle, nur mit `palette` (siehe unten). |
| `kacheln` | Unterpaletten je Kachel, nur mit `farbraum` oder `bits` (siehe unten). |

Namen sind höchstens 100 Zeichen lang, die Herkunft höchstens 600; beide ohne Steuerzeichen wie
Zeilenumbrüche.

Andere Schlüssel lehnt Pixelkorn mit einer Meldung ab, damit ein Tippfehler wie
`pixelfrom` nicht still zu quadratischen Pixeln führt. Doppelte Farben im `farbraum`
zählen einmal. Die Kommandozeile nennt nach dem Speichern, wie viele Farben das Ergebnis
tatsächlich nutzt – liegen mehrere gewählte Farben auf derselben Systemfarbe, sind es
weniger als `gleichzeitig`.

Jeder Modus braucht genau eine der Angaben `palette`, `farbraum` oder `bits`.

Eine Farbgrenze je Zelle beschreibt `zellen`, etwa für einen ZX Spectrum mit Schwarz,
den sieben normalen (Nummern 1–7) und den sieben hellen Farben (8–14):

```json
"zellen": {"breite": 8, "hoehe": 8, "farben": 2,
           "gruppen": [[0, 1, 2, 3, 4, 5, 6, 7], [0, 8, 9, 10, 11, 12, 13, 14]]}
```

| Feld | Bedeutung |
|---|---|
| `breite`, `hoehe` | Größe einer Zelle in Ergebnispixeln, je 1 bis 64. |
| `farben` | Wie viele Farben eine Zelle zeigt, 1 bis 16 und höchstens so viele, wie die Palette hat. |
| `gemeinsam` | Wie viele davon für das ganze Bild gelten (freiwillig, Vorgabe 0); beim C64 Multicolor 1. |
| `gruppen` | Listen von Palettennummern ab 0 (freiwillig); die übrigen Farben einer Zelle stammen dann alle aus einer Gruppe. |

Pixelkorn prüft alle Kombinationen; Regeln mit zu vielen davon (etwa 6 aus 64 Farben) lehnt es
mit einer Meldung ab.

Unterpaletten je Kachel beschreibt `kacheln`, etwa wie beim Mega Drive:

```json
"bits": [3, 3, 3],
"kacheln": {"breite": 8, "hoehe": 8, "unterpaletten": 4, "farben": 16, "gemeinsam": 1}
```

| Feld | Bedeutung |
|---|---|
| `breite`, `hoehe` | Größe einer Kachel in Ergebnispixeln, je 1 bis 64. |
| `unterpaletten` | Wie viele Unterpaletten es gibt, 1 bis 64. |
| `farben` | Farben je Unterpalette, gemeinsame mitgezählt, 1 bis 256. |
| `gemeinsam` | Wie viele davon in allen Unterpaletten gleich sind (freiwillig, Vorgabe 0); beim Mega Drive die Hintergrundfarbe. |

`gleichzeitig` darf dann fehlen: Es ergibt sich als Unterpaletten × (Farben − gemeinsam) +
gemeinsam, beim Mega Drive 4 × 15 + 1 = 61. Steht es da, muss es dazu passen. Regeln, die für
das Bild zu viel Rechenarbeit bedeuten, lehnt Pixelkorn mit einer Meldung ab.

Auf der Kommandozeile wird ein eigenes Profil mit seinem Pfad angegeben, der Modus nach einem
Doppelpunkt:

```powershell
py -3 pixelkern.py foto.jpg --profil mein_system.json:2
```

In der Oberfläche stehen eigene Profile mit dem Zusatz „(eigen)“ oben in der Liste, wenn ihre Dateien im Ordner `profile` neben
`pixelkorn.json` liegen, höchstens 100. Die Kennung ist der Dateiname ohne `.json`, klein
geschrieben, höchstens 255 Zeichen und ohne Steuerzeichen; heißt eine Datei versehentlich
`….json.txt`, weist Pixelkorn darauf hin. Eine Datei, deren Kennung schon vergeben ist (auch an
ein eingebautes Profil wie `cga`), wird ebenso wie eine fehlerhafte beim Start gemeldet und
übergangen. Dateien aus dem Dialog bekommen ihren Namen aus dem Profilnamen (etwa
`mein-rechner.json`) und überschreiben dabei keine vorhandene Datei.

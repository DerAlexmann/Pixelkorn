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
| `amiga-ocs` | Amiga OCS/ECS | 320 × 256 (PAL) und 320 × 200 (NTSC) mit 32, 640 × 256 und 640 × 200 mit 16 aus 4096 |
| `amiga-aga` | Amiga AGA | dieselben Auflösungen mit 256 aus 16,7 Millionen Farben |
| `cpc` | Amstrad CPC | Modus 0 160 × 200 mit 16, Modus 1 320 × 200 mit 4, Modus 2 640 × 200 mit 2 aus 27 Farben |
| `bbc` | BBC Micro | Mode 0 640 × 256 mit 2, Mode 1 320 × 256 mit 4, Mode 2 160 × 256 mit 8 Farben |
| `pc-98` | NEC PC-98 | 640 × 400 mit 16 aus 4096 Farben |
| `lynx` | Atari Lynx | 160 × 102 mit 16 aus 4096 Farben |
| `hercules` | Hercules | 720 × 348 Schwarz/Weiß |
| `mac` | Apple Macintosh (1 Bit) | 512 × 342 Schwarz/Weiß |

`py -3 pixelkern.py --profile` listet alle Modi mit ihrer Nummer.

## Woher die Werte kommen

Die Farben entstehen aus Formeln der Hardware, nicht aus abgeschriebenen Tabellen:

- **RGBI** (CGA, PCjr/Tandy, EGA im 200-Zeilen-Modus): Jedes Grundbit liefert 2/3 der vollen
  Helligkeit, das Intensitätsbit 1/3 dazu; Farbe 6 wird Braun mit halbem Grün. Das ist die
  Umsetzung, die IBM in den Standard-Palettenregistern von EGA und VGA festgelegt hat. Einzelne
  Monitore weichen davon ab – der IBM 5153 etwa zeigt ein helleres Braun.
- **EGA 64 Farben**: zwei Bit je Kanal (rgbRGB), Grundbit 2/3, Zusatzbit 1/3.
- **Bit je Kanal** (VGA 6 Bit, Atari ST 3 Bit, STE, Amiga OCS, PC-98 und Lynx 4 Bit, Amiga AGA
  8 Bit, BBC 1 Bit): gleichmäßige Stufen von 0 bis 255.
- **Amstrad CPC**: drei Stufen je Kanal (0, halb, voll), zusammen 27 Farben.

Vereinfachungen: Blinkfarben des BBC Micro sind nicht nachgebildet; beim Lynx gelten 16 Farben für
das ganze Bild, obwohl die Hardware 16 je Zeile erlaubt. Bei CGA ist der Hintergrund immer
Schwarz.

## Pixelform

Viele alte Bildschirme hatten keine quadratischen Pixel: 320 × 200 Pixel füllten eine
4:3-Bildröhre, also war jedes Pixel etwas höher als breit (5 : 6). Die eingebauten Profile
berechnen die Pixelform aus der 4:3-Fläche, nur Lynx und Macintosh haben quadratische Pixel.

Pixelkorn berücksichtigt die Pixelform an zwei Stellen:

- **Raster**: Das Ergebnis behält auf dem Bildschirm des Systems das Seitenverhältnis der Vorlage.
  Aus einem 4:3-Foto werden bei CGA so volle 320 × 200 Pixel.
- **Speichern „wie auf dem Bildschirm“** (Kommandozeile `--bildschirm`): Das Bild wird in der
  Pixelform vergrößert, z. B. jedes Pixel 5 breit und 6 hoch. Jedes Pixel wird mindestens so
  breit und hoch wie die gewählte Vergrößerung.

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
- Ein Profil ersetzt Farbzahl und feste Palette; beides zusammen geht nicht.

## Eigene Profile

Ein eigenes Profil ist eine JSON-Datei in UTF-8, höchstens 256 KB groß:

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
| `pixelform` | Breite : Höhe eines Bildschirmpixels, je 1 bis 16; ohne Angabe quadratisch. |
| `palette` | Feste Farben `#RRGGBB`, bis 256, alle gleichzeitig nutzbar. |
| `farbraum` | Darstellbare Farben `#RRGGBB`, bis 4096; dazu `gleichzeitig`. |
| `bits` | Farbtiefe je Kanal `[r, g, b]`, je 1 bis 8; dazu `gleichzeitig`. |
| `gleichzeitig` | Wie viele Farben auf einmal, 1 bis 256; nur mit `farbraum` oder `bits`. |

Namen und Herkunft sind höchstens 100 Zeichen lang und ohne Steuerzeichen wie Zeilenumbrüche.

Andere Schlüssel lehnt Pixelkorn mit einer Meldung ab, damit ein Tippfehler wie
`pixelfrom` nicht still zu quadratischen Pixeln führt. Doppelte Farben im `farbraum`
zählen einmal. Die Kommandozeile nennt nach dem Speichern, wie viele Farben das Ergebnis
tatsächlich nutzt – liegen mehrere gewählte Farben auf derselben Systemfarbe, sind es
weniger als `gleichzeitig`.

Jeder Modus braucht genau eine der Angaben `palette`, `farbraum` oder `bits`.

Auf der Kommandozeile wird ein eigenes Profil mit seinem Pfad angegeben, der Modus nach einem
Doppelpunkt:

```powershell
py -3 pixelkern.py foto.jpg --profil mein_system.json:2
```

In der Oberfläche erscheinen eigene Profile, wenn ihre Dateien im Ordner `profile` neben
`pixelkorn.json` liegen, höchstens 100. Die Kennung ist der Dateiname ohne `.json`, klein
geschrieben, höchstens 255 Zeichen und ohne Steuerzeichen; heißt eine Datei versehentlich
`….json.txt`, weist Pixelkorn darauf hin. Eine Datei, deren Kennung schon vergeben ist (auch an
ein eingebautes Profil wie `cga`), wird ebenso wie eine fehlerhafte beim Start gemeldet und
übergangen.

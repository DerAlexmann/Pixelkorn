# Voreinstellungen und Stapel

[English](stapel.en.md)

## Voreinstellungen

Eine Voreinstellung hält alle Reglerwerte fest: Raster, Vorbereitung, Farben samt
Systemprofil oder fester Palette, Dithering, Aufräumen und die Speicheroptionen. Der Zuschnitt
gehört zum einzelnen Bild und ist nicht dabei.

Jede Voreinstellung ist eine eigene JSON-Datei im Ordner `voreinstellungen` neben Pixelkorn.
Du kannst sie weitergeben, sichern oder löschen wie jede andere Datei.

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

- `format`: immer `1`.
- `name`: bis 100 Zeichen, ohne Steuerzeichen.
- `werte`: dieselben Schlüssel, die Pixelkorn in `pixelkorn.json` speichert. Fehlende Werte
  nehmen die Vorgabe. Unbekannte werden ignoriert und als Hinweis genannt – so bleibt eine
  Datei einer neueren Version lesbar, und ein Tippfehler fällt trotzdem auf. Ein unbrauchbarer
  Wert macht die ganze Datei ungültig, damit nichts unbemerkt anders rechnet.
- `palette_pfad`: ein relativer Pfad zählt ab dem Ordner der Voreinstellung. Fehlt die Datei,
  meldet Pixelkorn das beim Anwenden. Netzwerkpfade (`\\rechner\…`) sind nicht erlaubt: Beim
  Öffnen würde sich Windows dort mit deinen Anmeldedaten anmelden, auch bei einer
  Voreinstellung aus fremder Hand.
- `profil`: die Kennung eines eingebauten Profils oder eines eigenen aus dem Ordner `profile`.

In der Oberfläche wählt die oberste Karte eine Voreinstellung und setzt alle Regler auf ihre
Werte; Rückgängig nimmt das zurück. „Speichern …“ fragt nach einem Namen und legt die aktuellen
Werte ab – gibt es den Namen schon, fragt Pixelkorn vor dem Ersetzen. Der Dateiname entsteht aus
dem Namen. „Löschen …“ entfernt die Datei der gewählten Voreinstellung nach einer Rückfrage.
Fehlt die Palette, während ein Systemprofil die Farben bestimmt, nennt Pixelkorn das
nach dem Anwenden und übernimmt sie nicht. Fehlerhafte Dateien nennt Pixelkorn beim Start.

In der Kommandozeile liest `--voreinstellung DATEI` die Werte. Weitere Angaben haben Vorrang:

```powershell
py -3 pixelkern.py foto.jpg --voreinstellung voreinstellungen/gameboy.json --farben 8
```

Eine Angabe zu Raster (`--breite`, `--hoehe`, `--block`, `--auto`) ersetzt das ganze Raster der
Voreinstellung, eine zu Farben (`--farben`, `--palette`, `--profil`) die ganze Farbwahl.

## Stapel

Mehrere Eingaben rechnet Pixelkorn nacheinander mit denselben Werten. Vorhandene Dateien
bleiben stehen, belegte Namen bekommen `_2`, `_3` und so weiter. Eine Datei, die scheitert,
hält den Stapel nicht an; der Rückgabewert ist dann 1. Höchstens 1000 Dateien je Stapel.

In der Oberfläche öffnet „Stapel …“ in der Karte „Vorlage“ ein eigenes Fenster. Bilder kommen
über „Hinzufügen …“ oder per Ziehen auf das Fenster in die Liste, doppelte und Nicht-Bilder
bleiben draußen. Es gelten die Regler, die beim Start eingestellt sind, ohne Zuschnitt; das
Hauptfenster bleibt bedienbar. Die Ergebnisse heißen wie in der Kommandozeile
`NAME_pixelkorn.png`, das Sprite-Sheet `sprite-sheet.png` mit `sprite-sheet.json` im
Zielordner. „Abbrechen“ (oder Esc) beendet den Stapel nach dem laufenden Bild; schon
Gespeichertes bleibt, ein Sprite-Sheet entsteht dann nicht. Wer Pixelkorn während eines
Stapels schließt, wird vorher gefragt; der Stapel endet dann ebenso nach dem laufenden Bild. Am
Ende nennt das Fenster jede gescheiterte Datei mit Grund. Scheitert nur die Koordinatendatei,
bleibt das Sprite-Sheet stehen, und die Meldung nennt es.

### Gemeinsame Palette

Ohne weitere Angabe bekommt jedes Bild seine eigene Palette. `--gemeinsame-palette` rechnet
eine Palette über die Pixel aller Bilder und färbt dann jedes Bild mit genau diesen Farben – so
passen Sprites eines Satzes zusammen. Das geht nur bei freier Farbzahl; mit einem Systemprofil
oder einer festen Palette sind die Farben ohnehin für alle gleich.

```powershell
py -3 pixelkern.py held1.png held2.png held3.png --block 4 --farben 12 --gemeinsame-palette -o sprites --palette-speichern sprites/held.gpl
```

### Sprite-Sheet

`--sheet DATEI.png` legt alle Ergebnisse in ein Bild: zeilenweise, `--sheet-spalten` Spalten
(Vorgabe 8), `--sheet-abstand` Pixel Abstand (Vorgabe 0). Jede Zelle ist so groß wie das
größte Ergebnis, kleinere Bilder liegen oben links, der Rest bleibt durchsichtig.
`--skalieren` und `--bildschirm` gelten auch im Sheet. `--nur-sheet` spart die Einzelbilder.

Daneben entsteht eine JSON-Datei gleichen Namens mit den Koordinaten für Spiel-Engines. Ist
einer der beiden Namen belegt, bekommen beide dieselbe Nummer (`held_2.png`, `held_2.json`).
Gleich benannte Vorlagen aus verschiedenen Ordnern heißen im Sheet `x`, `x_2` und so weiter:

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

Ein Sheet ist höchstens 8192 Pixel breit und hoch; wäre es größer, meldet Pixelkorn das und
schlägt eine andere Spaltenzahl, weniger Vergrößerung oder weniger Bilder vor.

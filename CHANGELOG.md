# Änderungen

Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
die Versionsnummern der [semantischen Versionierung](https://semver.org/lang/de/).

*English: this file is in German; the release notes on GitHub are in German and English.*

## [Unveröffentlicht]

### Geändert

- Der Start als Skript setzt **Python 3.11** voraus (bisher 3.10). Python 3.10 wird nicht mehr
  gepflegt, und Pillow 13 mit den geschlossenen Sicherheitslücken gibt es dafür nicht. Die
  Windows-Version ist nicht betroffen, sie bringt ihr eigenes Python mit.

## [1.0.1] – 2026-12-22

### Sicherheit

- **Pillow 13.0.0** in der Windows-Version (bisher 12.3.0): Es schließt Lücken, durch die eine
  eigens präparierte JPEG-2000- oder TIFF-Datei beim Öffnen Speicher überschreiben oder auslesen
  konnte ([Hinweise von Pillow](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html)).
  Wer Bilder aus fremden Quellen öffnet, sollte aktualisieren.

### Geändert

- Die Windows-Version enthält NumPy 2.5.5 (bisher 2.5.2).

## [1.0.0] – 2026-12-22

Erste Veröffentlichung.

### Neu

- **Pixel-Art aus Bildvorlagen**: echtes Raster aus Zielgröße, Blockgröße oder automatischer
  Erkennung bei Bildern, die nur nach Pixel-Art aussehen; Helligkeit, Kontrast, Sättigung und
  Schärfe vor dem Verkleinern.
- **Farben**: 2 bis 256 Farben per k-means in OKLab oder eine Palette aus einer `.gpl`-, `.hex`-,
  `.pal`- oder `.ase`-Datei; Dithering nach Bayer, Floyd-Steinberg und Atkinson.
- **Systemprofile**: 28 Systeme der 80er und 90er mit Auflösung, Pixelform und Farbgrenzen, dazu
  eigene Profile als JSON-Datei mit einem Dialog zum Anlegen und Bearbeiten.
- **Echte Hardwaregrenzen**: Farben je Zelle (C64, TMS9918A), Unterpaletten je Kachel (NES, Master
  System, Game Gear, Mega Drive, PC Engine, SNES, Game Boy Color und Advance), Hold-and-Modify
  (HAM6, HAM8), Apple II Hi-Res und zwei Farben je Zeile beim Atari 2600.
- **Systemformate**: Speichern im Dateiformat des Systems, etwa IFF/ILBM, PCX, Degas, MacPaint,
  Koala, Art Studio, SC2/SC3 und Apple II Hi-Res; für Konsolen Kacheln, Palette und Kachelkarte.
- **Sprites**: Hintergrund durchsichtig machen, Umriss ziehen, Einzelpixel entfernen, auf den
  Inhalt zuschneiden.
- **CRT-Look**: Vorschau mit Scanlines, Leuchtmaske und Leuchten, auch als Bild zu speichern.
- **Voreinstellungen und Stapel**: Reglerwerte als JSON-Datei, viele Bilder auf einmal, auf Wunsch
  mit gemeinsamer Palette und Sprite-Sheet samt Koordinaten.
- **Oberfläche**: Vorschau nebeneinander oder überblendet, Pipette, Farbliste mit Kontrastprüfung,
  Rasterlinien, Zuschnitt, Rückgängig; Deutsch und Englisch, hell und dunkel.
- **Kommandozeile**: Verarbeitung ohne Fenster, für einzelne Bilder und Stapel; Helligkeit,
  Kontrast, Sättigung und Schärfe kommen dort aus einer Voreinstellung.
- **Windows-Version ohne Installation**: Programmordner als ZIP mit `Pixelkorn.exe`,
  `pixelkern.exe` und den Lizenztexten aller mitgelieferten Bestandteile.

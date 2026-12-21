# Änderungen

Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
die Versionsnummern der [semantischen Versionierung](https://semver.org/lang/de/).

*English: this file is in German; the release notes on GitHub are in German and English.*

## [Unveröffentlicht]

Erste Veröffentlichung, vorgesehen als Version 1.0.0.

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

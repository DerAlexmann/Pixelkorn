# Pixelkorn – Konzept

Stand der Planung: 13.12.2026. Pixelkorn verwandelt Bildvorlagen in echte
Pixel-Art: jedes Pixel ein Pixel, begrenzte Palette, auf Wunsch mit den
Farben und Grenzen eines Systems der 80er und 90er.

## Festgelegt

- **Eigene App**, kein Modul der Bild-Toolbox.
- Für den Eigenbedarf gedacht, **veröffentlicht wie alle Werkzeuge**: MIT,
  öffentliches Repository, Deutsch und Englisch, Info-Reiter mit Copyright und
  KI-Hinweis, README nach `F:\ClaudeWorkspace\README-Vorlage.md`, EXE mit
  Programmsymbol, Eintrag im Profil-README, Arbeitskopien nach `F:\AI Tools`.
- **Name Pixelkorn**, immer mit K. Namensprüfung vom 13.12.2026: kein
  Programm, Paket oder Firma dieses Namens; ein leeres GitHub-Konto
  `Pixelkorn` (2019). Ähnlich klingt der portugiesische Browser-Zeicheneditor
  „PixelCorn“ (itch.io) – anderer Zweck. Abgrenzung: beschreibender Untertitel
  in README und Repository, kein Mais im Symbol. Markenregister (DPMA, TMview)
  noch nicht durchsucht.
- **Technik:** Python, NumPy, Pillow; Oberfläche tkinter im Hausstil
  (THEMES light/dark, Segoe UI/Consolas, Einstellungsdatei `pixelkorn.json`
  neben Programm bzw. EXE).
- **Aufbau:** Kern `pixelkern.py` aus reinen Funktionen mit Kommandozeile
  (Stapel, Tests); Oberfläche darauf; Berechnung im Hintergrund-Thread mit
  Verzögerung nach der letzten Reglerbewegung.
- Vor dem ersten Packen, Workflow oder Release den Skill `auslieferung` laden.

## Verarbeitungskette

1. Vorbereiten: Zuschnitt, Helligkeit, Kontrast, Sättigung, Schärfe
2. Raster: Zielgröße, Blockgröße oder automatisch erkannt (KI-Pseudo-Pixel)
3. Verkleinern: Mehrheitsfarbe oder Mittelwert je Block
4. Farben: k-means in OKLab auf 4–64 Farben oder feste Palette/Systemprofil
5. Dithering: aus, Bayer 2/4/8, Floyd-Steinberg, Atkinson; Stärke regelbar
6. Aufräumen: Einzelpixel, 1-px-Umriss, harte Transparenz
7. Export: PNG im echten Raster (auch indiziert) und ganzzahlig vergrößert;
   bei Systemen mit nicht quadratischen Pixeln auch „wie auf dem Bildschirm“

Palettendateien: `.gpl`, `.hex`, `.pal`, `.ase` lesen und schreiben.
Kontrastprüfung der Palette (Farbpaare ≥ 3:1, Vorgabe aus Akte Lazarus).

## Fremdcode (Lizenzen am 13.12.2026 geprüft)

| Baustein | Quelle | Weg |
|---|---|---|
| Rastererkennung | Hugo-Dz/spritefusion-pixel-snapper (MIT, Rust) | Python-Nachbau mit MIT-Vermerk Hugo Duprez |
| | Retro-Diffusion/pixel-art-fixer (MIT) | **nicht bündeln**: Detektoren brauchen OpenCV und SciPy; nur Vergleich in der Entwicklung, Ideen nach NumPy |
| Dithering | hbldh/hitherdither (MIT, Pillow+NumPy) | übernehmen mit Vermerk, um OKLab und NumPy-Beschleunigung erweitern |
| Quantisierung, Aufräumen, Palettendateien | – | selbst schreiben |

Meiden: libimagequant (GPLv3, auch Pillow `Quantize.LIBIMAGEQUANT`), didder
(GPL), Kern von unfake.js (zieht libimagequant), proper-pixel-art als Paket
(PyAV mit GPL-FFmpeg), PixelOE (torch), pyxelate (numba, scikit-learn),
perfectPixel (keine LICENSE-Datei). Alle Fremdanteile in
`DRITTANBIETER-LIZENZEN.md`. Downloads erst nach Zustimmung.

## Systemprofile

Ein Profil ist eine JSON-Datei (eigene lassen sich dazulegen) mit:
Auflösung(en), Pixelform, Palette (fest oder Farbtiefe je Kanal plus Zahl
gleichzeitiger Farben), Regeln je Bereich (Zellgröße, Farben je Zelle,
gemeinsame Farben, Transparenz), Herkunft der Werte.

**Paletten-Lizenzlinie:** Hardware-Werte nach Formel selbst erzeugen (RGBI,
2/3/4/5 Bit je Kanal). Analoge Systeme (C64, NES, Atari, Apple II) aus
veröffentlichten Verfahren nachbilden (Colodore-Modell, NTSC-Modell aus dem
Nesdev-Wiki). Keine Tabellen aus GPL-Emulatoren oder Wikipedia (CC BY-SA)
kopieren. Jeden Wert vor dem Einbau gegen eine Primärquelle prüfen – die
Recherche lieferte viele Werte nur aus dem Gedächtnis.

| Stufe | Systeme | Technik |
|---|---|---|
| 1 Palette + Raster | VGA 13h, EGA, CGA (alle Unterpaletten/Intensitäten), Tandy/PCjr, Hercules, PC-98, X68000, Atari ST/STE, Amiga OCS 32 und AGA 256, CPC, BBC, Mac 1/4 Bit, Game Boy, Virtual Boy, Lynx | feste oder frei gewählte Palette, Pixelform |
| 2 Farben je Zelle | ZX Spectrum, C64 Hi-Res/Multicolor, VIC-20, MSX1, ColecoVision, Thomson MO5/TO7, Oric (Näherung) | allgemeiner Zellen-Löser |
| 3 Unterpaletten je Kachel | NES, Master System, Game Gear, Mega Drive, PC Engine, SNES, GBC, Neo Geo, GBA | allgemeiner Unterpaletten-Löser |
| 4 Sonderfälle | Amiga EHB/HAM6/HAM8, Apple II Hi-Res, Atari 2600, CGA Composite, CRT-/Composite-Vorschau | eigene Regeln |

## Oberfläche

Links Karten mit Reglern nach der Verarbeitungskette und Voreinstellungen,
rechts Original und Ergebnis nebeneinander oder mit Überblend-Schieber,
ganzzahliger Zoom, Rasterlinien, Pipette, Farbliste mit Häufigkeit.
Zustände: leer (Bild hineinziehen), rechnet, Fehler im Statusbereich.

## Etappen

1. Kern und Kommandozeile mit Tests (jeder Wächter einmal rot)
2. Rastererkennung, Vergleich an echten KI-Bildern aus Stability Matrix
3. Oberfläche im Hausstil
4. Profile Stufe 1 und Dithering → erste Veröffentlichung 0.1
5. Zellen-Löser (Stufe 2)
6. Unterpaletten-Löser (Stufe 3)
7. Sonderfälle, CRT-Vorschau, Voreinstellungen, Stapel, Sprite-Optionen

Testbilder: Porträt, Landschaft, Icon mit Transparenz, zwei bis drei
Pixel-Look-Bilder aus Stable Diffusion.

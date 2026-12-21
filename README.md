# Pixelkorn

**Pixelkorn - turns images into true pixel art: one pixel per pixel, a limited palette.**<br>
**Pixelkorn - verwandelt Bildvorlagen in echte Pixel-Art: jedes Pixel ein Pixel, eine begrenzte Palette.**

[![CI](https://github.com/DerAlexmann/Pixelkorn/actions/workflows/ci.yml/badge.svg)](https://github.com/DerAlexmann/Pixelkorn/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/DerAlexmann/Pixelkorn?sort=semver&display_name=tag&label=Version)](https://github.com/DerAlexmann/Pixelkorn/releases/latest)

*[English version: README.en.md](README.en.md)*

![Pixelkorn mit einer Landschaft: links die Karten mit den Reglern, in der Mitte die Trennlinie zwischen Original und Pixel-Art, rechts die Farbliste](docs/bilder/de/hauptfenster.png)

Dieselbe Vorlage in den Grenzen von vier Systemen – oben CGA und C64 Multicolor, unten NES und Amiga HAM6:

![Eine Landschaft viermal als Pixel-Art: in vier CGA-Farben, mit den Farbzellen des C64, den Unterpaletten des NES und den feinen Verläufen von Amiga HAM6](docs/bilder/systeme.png)

---

## Was es kann

- **Raster wählen**: Zielbreite oder -höhe, feste Blockgröße oder ein automatisch erkanntes
  Raster bei Bildern, die nur nach Pixel-Art aussehen (etwa aus einem Bildgenerator).
- **Vorbereiten**: Helligkeit, Kontrast, Sättigung und Schärfe vor dem Verkleinern anpassen.
- **Farben begrenzen**: 2 bis 256 Farben per k-means im OKLab-Farbraum oder eine feste
  Palette aus einer `.gpl`-, `.hex`-, `.pal`- oder `.ase`-Datei (bis 256 Farben).
- **Dithering**: Zwischentöne aus Mustern der Palettenfarben mischen – geordnet nach Bayer
  (2 × 2, 4 × 4, 8 × 8) oder gestreut nach Floyd-Steinberg oder Atkinson, Stärke regelbar.
- **Systemprofile**: Auflösung, Pixelform und Farben von 28 Systemen der 80er und 90er Jahre,
  etwa CGA, EGA, VGA, Atari ST, Amiga, C64, MSX, Apple II, Atari 2600, NES, Mega Drive, PC Engine und SNES – auf Wunsch
  gespeichert in der Pixelform des Systems mit nicht quadratischen Pixeln; eigene Profile als
  JSON-Datei (siehe [docs/profile.md](docs/profile.md)).
- **Aufräumen**: einzelne Ausreißerpixel entfernen, einen 1-px-Umriss ziehen, halbtransparente
  Kanten hart machen.
- **Sprite**: einen einfarbigen Hintergrund durchsichtig machen – gewählte Farbe oder die
  häufigste Eckfarbe, wahlweise nur vom Rand aus – und auf den Inhalt zuschneiden.
- **Speichern**: PNG im echten Raster, auf Wunsch indiziert oder ganzzahlig vergrößert; die
  genutzte Palette lässt sich als Palettendatei speichern.
- **Systemformate**: das Ergebnis im Dateiformat des Systems, etwa IFF/ILBM mit HAM für den
  Amiga, PCX für CGA bis VGA, Degas für den Atari ST, MacPaint, Koala und Art Studio für den
  C64, SC2/SC3 für MSX, Apple II Hi-Res, OCP Art Studio für den CPC, Bildschirmabzüge des
  BBC Micro und für die Konsolen Kacheln, Palette und Kachelkarte im Format der Hardware; als
  Dateityp im Speicherdialog oder mit `--format` (siehe [docs/formate.md](docs/formate.md)).
- **CRT-Vorschau**: das Ergebnis wie auf einem Röhrenbildschirm mit Scanlines, Leuchtmaske und
  Leuchten, auf Wunsch auch als Bild zum Vorzeigen gespeichert.
- **Voreinstellungen und Stapel**: alle Reglerwerte als JSON-Datei, viele Bilder auf einmal,
  auf Wunsch mit einer gemeinsamen Palette und als Sprite-Sheet mit Koordinaten (siehe
  [docs/stapel.md](docs/stapel.md)).
- **Oberfläche und Kommandozeile**: ein Fenster mit Vorschau von Original und Ergebnis, dazu
  eine Kommandozeile für einzelne Bilder und Stapel.

Farbgrenzen je Zelle (C64 Hi-Res und Multicolor, TMS9918A) und Unterpaletten je Kachel (NES,
Master System, Game Gear, Mega Drive, PC Engine, SNES, Game Boy Color und Advance) hält
Pixelkorn ein, ebenso Hold-and-Modify (HAM6, HAM8) beim Amiga, die Farbregel von Apple II
Hi-Res und zwei Farben je Zeile beim Atari 2600.

## Systemvoraussetzungen

| | Mindestens |
|---|---|
| Betriebssystem | Windows 10 oder 11, 64 Bit |
| Python (nur für den Start als Skript) | 3.10 oder neuer (entwickelt und getestet mit 3.14) |
| Pakete (nur für den Start als Skript) | NumPy 1.22, Pillow 9.1 |

Für den Start als Skript empfiehlt sich Pillow 13 oder neuer, das Python 3.11 voraussetzt:
Ältere Fassungen haben bekannte Sicherheitslücken beim Öffnen präparierter Bilddateien.

Der Kern und die Kommandozeile laufen auch auf anderen Systemen; Ziehen und Ablegen ins
Fenster gibt es nur unter Windows.

## Tech-Stack

| Bereich | Technologie | Beschreibung |
|---|---|---|
| Oberfläche | tkinter | Fenster, Regler und Vorschau |
| Verarbeitung | NumPy, Pillow | Bildfelder, Farbquantisierung, Laden und Speichern |
| Tests | pytest, ruff | Prüfung und Stilkontrolle |

## Erste Schritte

### 1. Als Programm (Windows)

Das ZIP aus dem [Release](https://github.com/DerAlexmann/Pixelkorn/releases/latest) entpacken
und `Pixelkorn.exe` starten – ohne Installation, ohne Adminrechte und ohne Python. Daneben
liegt `pixelkern.exe` für die Kommandozeile.

Die EXE ist nicht digital signiert. Windows SmartScreen warnt deshalb beim ersten Start;
über **Weitere Informationen → Trotzdem ausführen** startet das Programm. Auch ein
Virenschutz kann anschlagen. Wer sichergehen will, vergleicht vorher die SHA-256-Prüfsumme
des ZIPs mit der aus den Release-Notizen oder baut die EXE selbst mit `build.cmd`:

```powershell
Get-FileHash Pixelkorn-1.0.1-win64.zip -Algorithm SHA256
```

### 2. Aus dem Quelltext starten

```powershell
git clone https://github.com/DerAlexmann/Pixelkorn.git
cd Pixelkorn
py -3 -m pip install -r requirements.txt
py -3 pixelkorn.pyw
```

### 3. Kommandozeile

```powershell
py -3 pixelkern.py foto.jpg --breite 64 --farben 16
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
```

Im Programmordner der fertigen Version heißt der Aufruf `.\pixelkern.exe foto.jpg …`. Weitere
Beispiele und alle Besonderheiten: [docs/kommandozeile.md](docs/kommandozeile.md).

### 4. Tests ausführen

```powershell
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest -q
py -3 -m ruff check .
```

Die Fenstertests brauchen einen Bildschirm und werden ohne ihn übersprungen. Mit der
Umgebungsvariable `PIXELKORN_UI_PFLICHT=1` wird daraus ein Fehler, etwa für CI.

## Bedienung

Bild ins Fenster ziehen, links Raster, Farben oder ein Systemprofil wählen, speichern. Nach
jeder Änderung rechnet Pixelkorn im Hintergrund neu; Strg+Z nimmt sie zurück. Jedes
Bedienelement erklärt sich in einem Tooltip, mit der Maus und mit der Tab-Taste. Die Oberfläche
gibt es auf Deutsch und Englisch, hell und dunkel.

![Stapel-Fenster mit einer Liste von Bildern, Zielordner und den Einstellungen für das Sprite-Sheet](docs/bilder/de/stapel.png)

Alle Karten, Werkzeuge und Tastenkürzel: [docs/bedienung.md](docs/bedienung.md).

## Datenschutz

Pixelkorn arbeitet vollständig lokal und baut keine Netzverbindung auf. Bilder werden nur
gelesen, wenn du sie lädst, und nur dorthin geschrieben, wo du speicherst. Die Einstellungsdatei
enthält die Reglerwerte, Sprache, Farbschema, Fensterlage, die Vorschau-Einstellungen (Ansicht,
Rasterlinien, Farbliste, CRT samt seinen Reglern) und die Pfade der zuletzt benutzten Ordner und
der zuletzt gewählten Palette. Bilder stehen dort nicht.

`pixelkorn_fehler.log` entsteht erst beim ersten Fehler. Die Datei kann Pfade
enthalten, also auch Benutzer- und Ordnernamen; vor dem Anhängen an eine Fehlermeldung lohnt ein
Blick hinein.

## Mitwirken

Fehlermeldungen, Ideen und Übersetzungen sind willkommen. Die Regeln stehen in
[CONTRIBUTING.md](CONTRIBUTING.md), Sicherheitslücken bitte wie in [SECURITY.md](SECURITY.md)
beschrieben melden. Kurz gefasst:

1. Eigenen Branch anlegen, eine Änderung pro Pull Request.
2. Tests und `ruff` müssen durchlaufen; jeder neue Test wird einmal absichtlich rot gesetzt.
3. Commit-Titel deutsch und beschreibend, ohne Conventional-Commit-Präfixe.
4. Sichtbare Änderungen im [CHANGELOG.md](CHANGELOG.md) unter „Unveröffentlicht“ eintragen.

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE). Pixelkorn ist mit Unterstützung von
Claude AI entstanden.

Fremdanteile und ihre Lizenzen: [DRITTANBIETER-LIZENZEN.md](DRITTANBIETER-LIZENZEN.md), Marken
und Kurzübersicht: [NOTICE](NOTICE). Systemnamen wie Amiga oder SNES sind Marken ihrer Inhaber
und beschreiben hier nur, welche Grenzen und Dateiformate Pixelkorn nachbildet.

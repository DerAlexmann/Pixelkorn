# Pixelkorn

**Pixelkorn - turns images into true pixel art: one pixel per pixel, a limited palette.**<br>
**Pixelkorn - verwandelt Bildvorlagen in echte Pixel-Art: jedes Pixel ein Pixel, eine begrenzte Palette.**

*[English version: README.en.md](README.en.md)*

> **Version 0.0.1, in Entwicklung.** Kern, Kommandozeile und das Grundgerüst der Oberfläche
> sind nutzbar. Bedienung, Einstellungen und Dateinamen können sich bis zur ersten
> Veröffentlichung 0.1 noch ändern.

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
  C64, SC2/SC3 für MSX, Apple II Hi-Res, OCP Art Studio für den CPC und Bildschirmabzüge des
  BBC Micro; als Dateityp im Speicherdialog oder mit `--format` (siehe [docs/formate.md](docs/formate.md)).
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
Hi-Res und zwei Farben je Zeile beim Atari 2600. Geplant sind Systemformate für die
Konsolen (siehe [docs/konzept.md](docs/konzept.md)).

## Systemvoraussetzungen

| | Mindestens |
|---|---|
| Betriebssystem | Windows 10 oder 11, 64 Bit |
| Python | 3.10 oder neuer (entwickelt und getestet mit 3.14) |
| Pakete | NumPy 1.22, Pillow 9.1 |

Der Kern und die Kommandozeile laufen auch auf anderen Systemen; Ziehen und Ablegen ins
Fenster gibt es nur unter Windows.

## Tech-Stack

| Bereich | Technologie | Beschreibung |
|---|---|---|
| Oberfläche | tkinter | Fenster, Regler und Vorschau |
| Verarbeitung | NumPy, Pillow | Bildfelder, Farbquantisierung, Laden und Speichern |
| Tests | pytest, ruff | Prüfung und Stilkontrolle |

## Erste Schritte

### 1. Aus dem Quelltext starten

Im Ordner des Projekts:

```powershell
py -3 -m pip install -r requirements.txt
py -3 pixelkorn.pyw
```

### 2. Kommandozeile

```powershell
py -3 pixelkern.py foto.jpg --breite 64 --farben 16
py -3 pixelkern.py sprite.png --auto --skalieren 8 --indiziert
py -3 pixelkern.py bild1.png bild2.png --block 4 --palette meine.gpl -o ausgabe
py -3 pixelkern.py foto.jpg --breite 96 --farben 8 --dithering bayer4 --dither-staerke 70
py -3 pixelkern.py foto.jpg --profil ega:3 --dithering floyd-steinberg --bildschirm
py -3 pixelkern.py foto.jpg --voreinstellung voreinstellungen/gameboy.json --farben 8
py -3 pixelkern.py a.png b.png c.png --block 4 --gemeinsame-palette --sheet set.png --nur-sheet
py -3 pixelkern.py figur.png --breite 32 --transparent auto --auf-inhalt 1
py -3 pixelkern.py foto.jpg --profil cga:4 --bildschirm --crt --crt-maske lochmaske
py -3 pixelkern.py foto.jpg --profil amiga-ocs:7 --format iff
```

`--profil SYSTEM:MODUS` passt das Bild in einen Systemmodus ein; `--profile` listet alle Modi.
`--kontrast-pruefen` meldet die Farbpaare der Palette mit weniger als 3 : 1 Kontrast (WCAG).
`--zuschnitt X,Y,B,H` schneidet die Vorlage vor allen anderen Schritten zu (Pixel der Vorlage).
`--transparent RRGGBB` macht die nächstliegende Ergebnisfarbe durchsichtig, `--transparent auto`
die häufigste Eckfarbe – wie in der Oberfläche nur Flächen, die den Bildrand berühren;
`--ueberall` nimmt die Farbe auch im Motiv weg, `--nur-rand` stellt die Vorgabe gegen eine
Voreinstellung wieder her. `--auf-inhalt RAND` schneidet den durchsichtigen Rand weg und lässt
0 bis 16 Pixel stehen, `--auf-inhalt aus` schaltet das Zuschneiden einer Voreinstellung ab.
Bewirkt der Hintergrund nichts, steht ein Hinweis auf der Fehlerausgabe.
`--crt` speichert die Einzelbilder im Röhrenlook statt als Pixel-Art, mindestens 3-fach
vergrößert; `--crt-scanlines` und `--crt-leuchten` (0–100, Vorgabe 50 und 30) und
`--crt-maske keine|streifen|lochmaske` stellen ihn ein. Mit `--indiziert` und `--nur-sheet`
geht das nicht; ein Sprite-Sheet bleibt Pixel-Art in der normalen Vergrößerung.
`--voreinstellung`, `--gemeinsame-palette` und `--sheet` beschreibt [docs/stapel.md](docs/stapel.md).
`--format iff|pcx|degas|macpaint|koala|…` speichert im Dateiformat des Systems (braucht `--profil`);
ohne Angabe wählt eine bekannte Endung von `-o` das Format ([docs/formate.md](docs/formate.md)).

Ohne `-o` landet das Ergebnis neben der Vorlage als `<Name>_pixelkorn.png`; vorhandene Dateien
werden nicht überschrieben, sondern bekommen `_2`, `_3` und so weiter. Alle Schalter zeigt
`py -3 pixelkern.py --help`.

### 3. Tests ausführen

```powershell
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest -q
py -3 -m ruff check .
```

Die Fenstertests brauchen einen Bildschirm und werden ohne ihn übersprungen. Mit der
Umgebungsvariable `PIXELKORN_UI_PFLICHT=1` wird daraus ein Fehler, etwa für CI.

## Bedienung

- **Bild laden**: ins Fenster ziehen, mit Strg+O öffnen oder mit Strg+V aus der Zwischenablage
  einfügen.
- **Voreinstellung**: Die oberste Karte setzt alle Regler auf eine gespeicherte Voreinstellung;
  „Speichern …“ legt die aktuellen Werte unter einem Namen ab, „Löschen …“ entfernt die gewählte
  nach einer Rückfrage. Das Anwenden lässt sich rückgängig machen, der Zuschnitt bleibt. Die
  Dateien liegen im Ordner `voreinstellungen` neben `pixelkorn.json` (`docs/stapel.md`).
- **Stapel**: „Stapel …“ in der Karte „Vorlage“ wandelt viele Bilder mit den aktuellen Reglern um –
  Bilder wählen oder ins Stapel-Fenster ziehen, Zielordner wählen, starten. Wahlweise mit
  gemeinsamer Palette und Sprite-Sheet; Fortschritt, Abbrechen und eine Liste der gescheiterten
  Dateien zeigt das Fenster.
- **Einstellen**: Die Karten links folgen der Verarbeitungskette. Nach jeder Änderung rechnet
  Pixelkorn im Hintergrund neu; das Fenster bleibt dabei bedienbar.
- **Systemprofil**: Die Karte unter „Vorlage“ wählt ein System und seinen Modus. Pixelkorn
  passt das Bild dann in dessen Auflösung ein („Ins Systemprofil einpassen“ unter Raster; Breite,
  Höhe oder Blockgröße rechnen kleiner) und nimmt die Farben des Systems – die Karte „Farben“ ist
  solange gesperrt. Beim Speichern macht „Pixelform des Systems“ nicht quadratische Pixel so
  breit und hoch, wie das System sie zeigte; bei quadratischen Pixeln ist die Option gesperrt.
  Die Liste nennt erst die eigenen Profile, dann die eingebauten, beide alphabetisch. „Neues
  Profil …“ legt ein eigenes Profil an, mit dem gewählten als Vorlage; „Bearbeiten …“ ändert oder
  löscht ein eigenes (`docs/profile.md`). Eigene Profile liegen als JSON-Dateien im Ordner `profile`
  neben `pixelkorn.json`; fehlerhafte nennt Pixelkorn beim Start.
- **Zuschnitt**: Der Knopf „Zuschnitt“ unter der Vorlage oder die Taste C schaltet ihn ein, Esc
  beendet ihn. Eingeschaltet ein Rechteck über das Bild ziehen: Nur dieser Teil der Vorlage wird
  umgewandelt. Ein weiteres Rechteck schneidet den Ausschnitt weiter zu, „Ganzes Bild“ hebt den
  Zuschnitt auf. Er gilt nur für das aktuelle Bild und wird nicht gespeichert.
- **Rückgängig**: Strg+Z oder ↶ nimmt die letzte Änderung an den Einstellungen oder am Zuschnitt
  zurück, Strg+Y oder ↷ stellt sie wieder her, bis zu 200 Schritte. Ein gezogener Regler zählt
  als ein Schritt. „Alles zurücksetzen“ stellt alle Einstellungen auf die Vorgaben und lässt sich
  ebenfalls zurücknehmen. Ein neues Bild beginnt einen neuen Verlauf.
- **Vorschau**: Original und Ergebnis stehen nebeneinander und zeigen beim Verschieben dieselbe
  Stelle. Unter „Ansicht“ lässt sich auf „Überblenden“ umschalten: eine Fläche, links das Original,
  rechts das Ergebnis, getrennt durch eine Linie mit rundem Griff, die du mit der Maus ziehst; ein
  Doppelklick auf sie setzt sie in die Mitte. Gezoomt wird ganzzahlig über die Auswahl über der
  Vorschau, mit Strg+Plus und Strg+Minus oder mit dem Mausrad um die Stelle unter dem Zeiger;
  Strg+0 passt das Bild ein, ein Doppelklick ins Bild wechselt zwischen Einpassen und Nahansicht.
  Bei sehr großen Ergebnissen bietet die Zoomauswahl nur die Stufen an, die die Vorschau noch
  zeigen kann; die höchste ist die tatsächlich mögliche. Ein neues Bild beginnt
  wieder eingepasst; die Reglerwerte bleiben.
- **Rasterlinien**: zeigen auf dem Ergebnis die Pixelgrenzen und auf dem Original das verwendete
  Raster – so siehst du, ob die Zellen die Blöcke der Vorlage treffen. Sie erscheinen ab 4-fachem
  Zoom. Begrenzt das Systemprofil die Farben je Zelle (C64, TMS9918A) oder je Kachel (NES,
  Sega, SNES, Game Boy, PC Engine), zeigt das Ergebnis zusätzlich die Zell- oder Kachelgrenzen
  schwarz-weiß, schon ab 4 Bildschirmpixeln je Zelle.
- **Pipette**: Der Knopf „Pipette“ über der Vorschau oder die Taste I schaltet sie ein, Esc
  beendet sie. Eingeschaltet zeigt der Zeiger eine Pipette, und über dem Bild steht für das Pixel
  darunter Position, Farbe und ihr Anteil am Ergebnis. Ein Klick hält die Farbe fest und markiert
  sie in der Farbliste. Ziehen verschiebt die Vorschau immer; ohne Pipette bewirkt ein Klick ins
  Bild nichts.
- **Farbliste**: rechts neben der Vorschau, alle Farben des Ergebnisses nach Häufigkeit; ein Klick
  auf eine Zeile markiert die Farbe und zeigt bei allen anderen Farben den Kontrast zu ihr (WCAG);
  ▲ markiert Paare unter 3 : 1. Die Liste lässt sich über der Vorschau ausblenden.
- **Sprite**: „Hintergrund durchsichtig“ macht eine Farbe des Ergebnisses durchsichtig. „Diese
  Farbe“ nimmt die Ergebnisfarbe, die der gewählten am nächsten liegt; „Farbe …“ wählt sie,
  „Festgehaltene“ übernimmt die mit Pipette oder Farbliste festgehaltene Farbe. „Eckfarbe“ nimmt
  die häufigste Farbe der vier Ecken. „Nur vom Rand aus“ lässt gleiche Farben im Motiv stehen,
  etwa Augen. Bewirkt die Einstellung nichts – alle Ecken schon durchsichtig oder die Farbe ohne
  Verbindung zum Rand –, nennt die Statuszeile das. Ohne Farbgrenzen je Zelle oder Kachel und
  ohne HAM fällt die Farbe aus der Palette, wenn sie nirgends mehr steht. Das geschieht vor dem
  Umriss, der so das Sprite umschließt. „Auf Inhalt zuschneiden“
  entfernt danach den durchsichtigen Rand bis auf die eingestellten Pixel; mit Farbgrenzen je
  Zelle oder Kachel bleibt der Zuschnitt auf deren Raster, bei HAM schneidet er nur oben und unten.
- **CRT**: Der Haken „CRT“ über der Vorschau zeigt das Ergebnis wie auf einem Röhrenbildschirm,
  ab 3-fachem Zoom. Die Karte „CRT“ stellt die Scanlines (dunkle Lücken zwischen den Bildzeilen;
  helle Pixel füllen sie stärker, wie der breitere Strahl einer echten Röhre), die Maske
  (Streifen wie bei Trinitron, Lochmaske oder keine) und das Leuchten um helle Stellen ein.
  Durchsichtiges erscheint schwarz. „CRT-Bild speichern …“ legt den Look als PNG ab, vergrößert
  wie unter „Vergrößern“, mindestens 3-fach, mit „Pixelform des Systems“ auch in dieser Form.
  „Bild speichern“ bleibt Pixel-Art, und das CRT-Bild zählt nicht als gespeichertes Ergebnis.
- **Speichern**: Strg+S speichert das Bild, Strg+Umschalt+S die Palette. Der Dialog schlägt
  einen freien Dateinamen vor, im Ordner der Vorlage oder in dem, in dem zuletzt gespeichert
  wurde; dieser gilt bis zur nächsten Vorlage, auch nach einem Systemwechsel. Hat sich das Ergebnis seit dem letzten Speichern geändert, fragt
  Pixelkorn vor einem neuen Bild, vor „Leeren“ und vor dem Schließen: Speichern, Verwerfen oder
  Abbrechen.
- **Leeren**: entfernt Vorlage und Ergebnis aus dem Fenster, die Einstellungen bleiben. Das lässt
  sich nicht rückgängig machen; Pixelkorn fragt deshalb vorher.
- **Sprache und Farbschema**: Deutsch oder Englisch, hell oder dunkel, oben rechts umschaltbar.
- **Hilfe**: Jedes Bedienelement erklärt sich in einem Tooltip, wenn der Zeiger kurz darauf ruht
  oder man es mit der Tab-Taste ansteuert. Ein Klick irgendwo im Fenster schließt ihn, sonst geht
  er nach zehn Sekunden von selbst.

Einstellungen und Fenstergröße stehen in `pixelkorn.json` neben dem Programm; ist der Ordner
schreibgeschützt, im Benutzerordner. Ältere Fassungen von Pixelkorn übergehen die Einstellungen
neuerer Fassungen, die sie nicht kennen. Erst beim ersten unerwarteten Fehler entsteht dort auch
`pixelkorn_fehler.log`.

## Datenschutz

Pixelkorn arbeitet vollständig lokal und baut keine Netzverbindung auf. Bilder werden nur
gelesen, wenn du sie lädst, und nur dorthin geschrieben, wo du speicherst. Die Einstellungsdatei
enthält die Reglerwerte, Sprache, Farbschema, Fensterlage, die Vorschau-Einstellungen (Ansicht,
Rasterlinien, Farbliste, CRT samt seinen Reglern) und den Pfad der zuletzt gewählten Palette.

## Mitwirken

Fehlermeldungen und Ideen sind willkommen. Kurz gefasst:

1. Eigenen Branch anlegen, eine Änderung pro Pull Request.
2. Tests und `ruff` müssen durchlaufen; jeder neue Test wird einmal absichtlich rot gesetzt.
3. Commit-Titel deutsch und beschreibend, ohne Conventional-Commit-Präfixe.

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).
Fremdanteile und ihre Lizenzen: [DRITTANBIETER-LIZENZEN.md](DRITTANBIETER-LIZENZEN.md).

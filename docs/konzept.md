# Pixelkorn – Konzept

Stand der Planung: 13.12.2026. Pixelkorn verwandelt Bildvorlagen in echte
Pixel-Art: jedes Pixel ein Pixel, begrenzte Palette, auf Wunsch mit den
Farben und Grenzen eines Systems der 80er und 90er.

## Festgelegt

- **Eigene App**, kein Modul der Bild-Toolbox.
- Für den Eigenbedarf gedacht, **veröffentlicht wie alle Werkzeuge**: MIT,
  öffentliches Repository, Deutsch und Englisch, Info-Reiter mit Copyright und
  KI-Hinweis, README im Aufbau der anderen Werkzeuge, EXE mit
  Programmsymbol, Eintrag im Profil-README.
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
6. Aufräumen: Einzelpixel, 1-px-Umriss, harte Transparenz; Sprite: Farbe oder Eckfarbe
   durchsichtig (vor dem Umriss), danach auf den Inhalt zuschneiden
7. Export: PNG im echten Raster (auch indiziert) und ganzzahlig vergrößert;
   bei Systemen mit nicht quadratischen Pixeln auch in der „Pixelform des Systems“

Palettendateien: `.gpl`, `.hex`, `.pal`, `.ase` lesen und schreiben; geladen werden höchstens
256 Farben (Schutz vor präparierten Dateien, mehr fasst auch kein indiziertes PNG).
Kontrastprüfung der Palette (Farbpaare ≥ 3:1, Vorgabe aus Akte Lazarus).

## Fremdcode (Lizenzen am 13.12.2026 geprüft)

| Baustein | Quelle | Weg |
|---|---|---|
| Rastererkennung | Hugo-Dz/spritefusion-pixel-snapper (MIT, Rust) | Python-Nachbau mit MIT-Vermerk Hugo Duprez |
| | Retro-Diffusion/pixel-art-fixer (MIT) | **nicht bündeln**: Detektoren brauchen OpenCV und SciPy; nur Vergleich in der Entwicklung, Ideen nach NumPy |
| Dithering | – | selbst geschrieben (Entscheidung 14.12.2026 statt hbldh/hitherdither: Lehrbuchverfahren, gleich in OKLab und vektorisiert, kein Download) |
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
3. Oberfläche im Hausstil: 3a Grundgerüst, 3b Überblend-Schieber, Pipette,
   Farbliste mit Häufigkeit, Rasterlinien
4. Profile Stufe 1 und Dithering, Dialog für eigene Profile
5. Zellen-Löser (Stufe 2)
6. Unterpaletten-Löser (Stufe 3)
7. Sonderfälle, CRT-Vorschau, Voreinstellungen, Stapel, Sprite-Optionen
8. Systemformate: Ergebnisse im Dateiformat des jeweiligen Systems speichern
9. Erste Veröffentlichung, erst wenn alle geplanten Etappen fertig sind – keine
   Zwischenstände

## Stand der Umsetzung

Stand: 21.12.2026, Etappen 1 bis 8 abgeschlossen, von Etappe 9 der EXE-Bau und die
Dokumentation. Offen sind das öffentliche Repository und das erste Release.

- **Kern und Kommandozeile** (`pixelkern.py`): Vorbereiten (Helligkeit,
  Kontrast, Sättigung, Schärfe als Faktor 0–3; Kontrast gegen die mittlere
  Helligkeit der sichtbaren Pixel), Raster aus Zielgröße, Blockgröße oder
  automatischer Erkennung, Verkleinern nach Mehrheit oder Mittelwert,
  k-means in OKLab oder feste Palette, Aufräumen, PNG-Export (auch indiziert,
  ganzzahlig vergrößert bis höchstens 2²⁸ Pixel), Palettendateien.
  Das Raster wird aus der unveränderten Vorlage bestimmt, damit die
  Vorbereiten-Regler die Erkennung nicht verschieben.
- **Oberfläche** (`pixelkorn.pyw`, 3a): Laden per Drag & Drop (eigenes
  WM_DROPFILES über ctypes), Öffnen-Dialog, Strg+O und Zwischenablage; Karten
  Vorlage, Vorbereiten, Raster, Verkleinern, Farben, Aufräumen und Speichern;
  Original und Ergebnis nebeneinander mit ganzzahligem Zoom (Vorschau höchstens
  2²³ Pixel; die Zoomauswahl bietet nur die Stufen bis zu dieser Grenze an); Rechnen im Hintergrund nach 300 ms
  Ruhe, ältere Ergebnisse
  werden verworfen, das erkannte Raster je Vorlage zwischengespeichert. Fehler
  erscheinen in der Statuszeile, Unerwartetes zusätzlich in
  `pixelkorn_fehler.log`.
- **Vorschau** (3b): Ansicht „Nebeneinander“ (beide Flächen verschieben sich
  gemeinsam) oder „Überblenden“ mit ziehbarer Trennlinie; Rasterlinien auf dem
  Ergebnis (Pixelgrenzen) und dem Original (verwendetes Raster aus
  `raster_waehlen`) ab 4 Bildschirmpixeln je Zelle; Pipette beim Überfahren,
  Klick hält die Farbe fest; ausblendbare Farbliste nach Häufigkeit. Bei
  erweitertem Umriss liegt das Original um den Rand versetzt, damit beide
  Zelle für Zelle übereinanderliegen. Ansicht, Rasterlinien und Farbliste
  stehen in `pixelkorn.json`.
- **Bedienung** (nach 3b): Tooltips an allen Bedienelementen; schmale eigene
  Rollbalken statt ttk (schneller beim Ziehen der Fenstergröße, folgen dem
  Farbschema); Trennlinie als Bruchteil des sichtbaren Bildteils mit rundem
  Griff, Doppelklick setzt sie in die Mitte; Zoom mit dem Mausrad um den
  Zeiger, Doppelklick Einpassen ↔ Nahansicht, Strg+0; ein neues Bild setzt die
  Ansicht zurück, die Regler bleiben.
- **Pipette als Werkzeug**: eigener Schalter (Knopf, Taste I, Esc beendet),
  startet immer aus. Eingeschaltet ein selbst gezeichneter Zeiger (`.cur` in
  32/48/64 px, beim ersten Gebrauch ins Temp-Verzeichnis geschrieben; geht das
  schief, Fadenkreuz und Eintrag im Fehlerprotokoll), Infozeile und Festhalten
  per Klick. Ausgeschaltet bewirkt ein Klick nichts; Ziehen verschiebt immer.
- **Verlauf und Nachfrage** (Paket 4): Rückgängig/Wiederholen der Einstellungen
  (Strg+Z/Strg+Y, ↶ ↷, bis 200 Schritte; ein Schritt nach 400 ms Ruhe, nie bei
  gedrückter Maustaste; Palette zählt als geladenes Objekt). „Alles
  zurücksetzen“ ist ein Schritt; ein neues Bild beginnt einen neuen Verlauf.
  „Leeren“ fragt und ist nicht rückgängig. Vor neuem Bild, Leeren und Schließen
  fragt ein Dialog im Hausstil (Speichern/Verwerfen/Abbrechen), wenn ein
  Ergebnis da ist und die Einstellungen von denen des zuletzt gespeicherten
  Bildes (oder dem geladenen Stand) abweichen; maßgeblich sind die Einstellungen,
  aus denen das gezeigte Ergebnis gerechnet wurde. Speicheroptionen und das
  Speichern der Palette zählen nicht. „Speichern“ speichert dann sofort und
  macht nur bei Erfolg weiter. Solange der Dialog offen ist, ruhen die Kürzel.
- **Dithering** (Etappe 4): eigene Karte „5 Dithering“ und `--dithering`/`--dither-staerke`;
  ersetzt nach der Farbwahl die Zuordnung zur nächsten Farbe, die Palette selbst kommt weiter
  aus dem unveränderten Bild. Alles in OKLab. Bayer 2/4/8 (Matrix nach Formel) mischt je Farbe
  die nächste Palettenfarbe mit dem besten Partner aus den acht nächsten; ein Strafmaß für
  unruhige Muster verhindert, dass ein leichter Farbstich vereinzelte Pixel einer fernen
  Farbe einstreut.
  Floyd-Steinberg und Atkinson verteilen den Fehler Front für Front (x + 2y gleich), also
  vektorisiert und doch gleich dem zeilenweisen Durchgang; die aufgelaufene Farbe bleibt im
  Bereich von Palette und Ausgangsfarbe. Durchsichtige Pixel nehmen und geben keinen Fehler.
  Stärke 0 ergibt genau das Bild ohne Dithering.
  Weil die Fronten nacheinander laufen, lehnt die Fehlerverteilung Ergebnisse mit
  Breite + 2 × Höhe über 12 290 ab (4096 × 4096 geht noch) und rät zu Bayer.
- **Systemprofile Stufe 1, Formel-Paletten** (Etappe 4a): 15 eingebaute Profile in
  `pixelkern.py`, Farben aus Formeln (RGBI nach IBMs EGA/VGA-Palettenregistern, rgbRGB,
  Bit je Kanal, CPC-Stufen); eigene Profile als JSON (`docs/profile.md`, Format 1, höchstens
  256 KB, 64 Modi, 4096 Farben je Farbraum). Pixelform aus der 4:3-Fläche, kleinste
  ganzzahlige Näherung bis 16. Ohne Rasterangabe passt das Profil ein (nie mehr Zellen als
  Vorlagenpixel); Breite, Höhe und Block folgen der Pixelform, größere Ergebnisse als der
  Modus werden gemeldet. Farben: feste Palette ganz, sonst k-means mit der Zahl gleichzeitiger
  Farben und Einrasten (Bit-Räume je Kanal, Listen in OKLab); der Umriss rastet ein und belegt
  einen Platz. Export „Pixelform des Systems“: Faktoren Pixelform × k, jedes Pixel mindestens
  so groß wie die Vergrößerung. Kommandozeile `--profil`, `--profile`, `--bildschirm`.
  Oberfläche: Karte „Systemprofil“ unter „Vorlage“ (System, Modus, Pixelform und Herkunft),
  Rastermodus „Ins Systemprofil einpassen“, gesperrte Farbkarte, Schalter „Wie auf dem
  Bildschirm“ beim Speichern; eigene Profile aus dem Ordner `profile` neben `pixelkorn.json`
  (höchstens 100, Fehler und doppelte Namen beim Start gemeldet).
- **Dialog für eigene Profile** (Etappe 4): „Neues Profil …“ und „Bearbeiten …“ in der Karte
  „Systemprofil“; Name, Herkunft, Modi (Auflösung, Pixelform, feste Farben, Farbliste oder
  Farbtiefe). Geprüft wird mit derselben Funktion wie beim Laden, „Speichern“ erst bei gültigen
  Angaben; Vorlage ist das gewählte Profil, abgeleitete Farben fallen mit Hinweis weg. Freier
  Dateiname aus dem Profilnamen, kein Löschen im Programm („Ordner öffnen“).
- **Systemprofile mit gemessenen und analogen Paletten** (Etappe 4b): zehn weitere
  Profile. C64 nach Peptos Colodore-Formel und Peptos Palette 2001; TMS9918A aus Tabelle 2-3
  des TI-Datenblatts (R, B aus den Farbdifferenzen um 0,47, G aus Y); NES aus lidnariqs
  Spannungen (Rechteckwelle, Grundwelle 4/π, Ton 8 = −U, Normierung 0,312/1,100 V, SMPTE
  170M, ohne Farbbetonung und Phasenverzerrung); Mega Drive mit TmEEs Stufen als Farbraum
  (61 gleichzeitig); Master System, Game Gear, SNES, GBC, GBA und Neo Geo über Bit je
  Kanal; Handhelds mit quadratischen Pixeln, TMS-Textmodus ebenso (gleicher Pixeltakt).
  Amiga AGA mit SuperHires 1280 breit und der Lisa-Spezifikation als Quelle. Ohne Primärquelle und deshalb offen: Game Boy, Virtual Boy, Mac 4 Bit,
  Atari 8 Bit; X68000 ungeprüft. Abgeleitete Farben: Amiga EHB (OCS-Lowres, Kanäle
  halbiert und abgerundet) und Mega Drive Shadow/Highlight (TmEEs Stufen); gewählt werden nur
  die Grundfarben, Schatten und Licht frei je Pixel statt nach Priorität.
- **Kontrastprüfung:** Kontrast nach WCAG 2; in der Farbliste zeigt eine festgehaltene Farbe den
  Kontrast aller anderen zu ihr, ▲ markiert Paare unter 3 : 1 (Zeichen statt nur Farbe);
  Kommandozeile `--kontrast-pruefen` mit den zehn schwächsten Paaren.
- **Zuschnitt:** Werkzeug „Zuschnitt“ (Taste C) in der Karte der Vorlage; ein gezogenes
  Rechteck wird zur Vorlage, angeschnittene Pixel zählen mit, ein weiteres Rechteck schneidet
  weiter zu. Eigener Schritt im Verlauf, gilt nur für das aktuelle Bild und leert das erkannte
  Raster. Kommandozeile `--zuschnitt X,Y,B,H` vor allen anderen Schritten.
- **Farbgrenzen je Zelle** (Etappe 5): allgemeine Regel `Zellen` (Zellgröße, Farben je Zelle,
  davon gemeinsame für das ganze Bild, wahlweise Gruppen) für Modi mit fester Palette, auch in
  eigenen Profilen (`zellen`). Der Löser probiert je Zelle alle Kombinationen und misst in
  OKLab; gemeinsame Farben wählt er über alle Zellen. Dithering mischt nur die Farben der
  Zelle, nach Einzelpixel-Filter und Umriss wird die Regel erneut angewandt. Eingebaut: C64
  Hi-Res (8 × 8, 2) und Multicolor (4 × 8, 3 + 1 gemeinsame) nach dem Programmer's Reference
  Guide, TMS9918A Graphics II (8 × 1, 2) nach Abschnitt 2.4.2 des Datenblatts. ZX Spectrum
  offen: Die ULA des 48K liefert Y, B−Y und R−Y an den LM1889, die Pegel je Farbe sind nicht
  veröffentlicht; als eigenes Profil mit Gruppen (normal/hell) nachbildbar. Oberfläche: Die
  Profilkarte nennt die Regel, die Rasterlinien zeigen die Zellgrenzen schwarz-weiß (ab 4
  Bildschirmpixeln je Zelle), der Profil-Dialog hat Felder für Zellgröße, Farben je Zelle und
  gemeinsame Farben; Gruppen nur in der Datei.
- **Unterpaletten je Kachel** (Etappe 6): allgemeine Regel `Kacheln` (Kachelgröße, Zahl der
  Unterpaletten, Farben je Unterpalette, davon gemeinsame) für Modi mit `farbraum` oder `bits`,
  auch in eigenen Profilen (`kacheln`); `gleichzeitig` folgt aus der Regel. Der Löser gruppiert
  die Kacheln per k-means über ihre mittlere Farbe, wählt je Gruppe die Farben per k-means mit
  festgehaltenen gemeinsamen Farben, rastet sie ein und ordnet die Kacheln neu zu, höchstens
  8 Runden. Dithering, Einzelpixel-Filter und Umriss wie bei den Zellen. Eingebaut: NES
  (16 × 16, 4 × 3 + 1; NESdev), Master System und Game Gear (8 × 8, 2 × 16; SMS Power), Mega
  Drive auch mit Shadow/Highlight (8 × 8, 4 × 15 + 1), SNES Modus 1 (8 × 8, 8 × 15 + 1;
  fullsnes), GBC (8 × 8, 8 × 4; Pan Docs), GBA mit 4-Bit-Kacheln (8 × 8, 16 × 15 + 1; GBATEK)
  und neu die PC Engine (8 × 8, 16 × 15 + 1, 9-Bit-Farben, Stufen linear und unbelegt;
  ChibiAkumas, HuC6270). Neo Geo bleibt ohne Unterpaletten (3841 Farben über 256). Sprites
  sind nicht nachgebildet. Oberfläche: Profilkarte nennt die Kachelregel, die Rasterlinien
  zeigen die Kachelgrenzen wie das Zellgitter, der Profil-Dialog hat bei Farbraum und Farbtiefe
  Felder für die Kachelregel und rechnet „Farben gleichzeitig“ daraus.
- **Hold-and-Modify** (Etappe 7a): Regel `ham` (6 oder 8) für Modi mit `bits`, nur eingebaut.
  HAM6 im OCS-Profil (Lowres, 16 Grundfarben, Amiga Hardware Reference Manual Tabelle 3-19),
  HAM8 im AGA-Profil (alle Auflösungen, 64 Grundfarben, Änderung der oberen 6 Bit;
  Lisa-Spezifikation). Grundfarben per k-means, dann je Zeile von links die nächste
  erreichbare Farbe (Grundfarbe oder ein Kanal geändert, Wert nächst dem Ziel und Nachbarn),
  alle Zeilen gemeinsam; Fehlerverteilung über Fronten, Bayer als Versatz um Bruchteile einer
  Änderungsstufe, nach Filter und Umriss ein zweiter Durchgang. Zeilenanfang COLOR00 = Grundfarbe
  0, aus dem Handbuch abgeleitet, nicht ausdrücklich belegt. Eine Nachbesserung der
  Grundfarben über die gewählten Pixel brachte unter 1 % und entfiel. Oberfläche: Profilkarte
  nennt die HAM-Regel, Statuszeile „N Farben aus M Grundfarben“, Farbliste höchstens 256
  Zeilen mit „… und N weitere“, „Palette speichern“ speichert die Grundfarben, der
  Profil-Dialog meldet HAM wie abgeleitete Farben.
- **Voreinstellungen und Stapel** (Etappe 7b, Kern und Kommandozeile): Reglerwerte samt
  Prüfung und Umrechnung liegen im Kern (`werte_pruefen`, `einstellungen_aus_werte`), die
  Oberfläche nutzt sie mit. Voreinstellung = JSON-Datei (`format` 1, `name`, `werte`), ein
  unbrauchbarer Wert macht die Datei ungültig; Palettenpfad relativ zur Datei; eigene Profile
  sucht die Kommandozeile im Ordner `profile` neben Pixelkorn. `--voreinstellung`, Angaben der
  Befehlszeile haben Vorrang (Raster und Farbwahl jeweils als Ganzes). `verkleinert` trennt den
  Anfang von `verarbeiten` ab; `gemeinsame_palette` rechnet k-means über die verkleinerten
  Bilder (ein Bild = `kmeans_palette`). Sprite-Sheet: Zellen so groß wie das größte Ergebnis,
  höchstens 8192 px je Seite, Koordinaten als JSON daneben (gleiche Nummer wie das PNG,
  doppelte Bildnamen werden eindeutig). Höchstens 1000 Eingaben je Stapel. Netzwerkpfade als
  Palettenpfad lehnt die Voreinstellung ab, unbekannte Schlüssel ergeben einen Hinweis.
  Oberfläche: oberste Karte „Voreinstellung“ mit Auswahlliste, „Speichern …“ (Name, Rückfrage
  vor dem Ersetzen) und „Löschen …“ (Rückfrage); Anwenden ist ein Schritt im Verlauf, der
  Zuschnitt bleibt; höchstens 100 Voreinstellungen, Ordner `voreinstellungen` neben
  `pixelkorn.json`. Fehlt die Palette, ist das nur ein Fehler, wenn sie die Farben bestimmt.
  Stapel-Dialog: eigenes, nicht modales Fenster aus der Karte „Vorlage“ (Liste, Ziehen,
  Zielordner, Ausgabe Einzelbilder/Sheet/beides, Spalten, Abstand, gemeinsame Palette nur bei
  freier Farbanzahl ohne Profil); rechnet im Hintergrund-Thread, Abbrechen vor dem nächsten
  Bild, Fehlerliste je Datei. In der gepackten Fassung liegen `profile` und
  `voreinstellungen` neben der EXE, wie `pixelkorn.json`.
- **Sprite-Optionen** (Etappe 7c, Teil 1): `farbe_transparent` (wahlweise nur Flächen, die
  zusammenhängend den Rand berühren; ohne Schleife je Pixel: waagerechte Läufe als Knoten, Wurzeln hängen an die kleinere Nachbarwurzel und alle
  Wege werden verkürzt – auch verschlungene Flächen in wenigen Runden, 4096² unter 1 s),
  `eckfarbe` (Mehrheit der deckenden Ecken, Gleichstand oben links zuerst),
  `naechste_bildfarbe`, `auf_inhalt_zuschneiden` (Rand 0–16, Raster, nur senkrecht). In der
  Kette nach dem Einzelpixel-Filter und vor dem Umriss; eine gewählte Farbe greift die
  nächstliegende Ergebnisfarbe. Ohne Zellen, Kacheln und HAM fällt die Farbe aus der Palette,
  wenn sie nirgends mehr steht. HAM bekommt danach einen zweiten Durchgang, weil durchsichtige
  Pixel mitzählen; bei Zellen und Kacheln zählen sie nicht. Zuschneiden ganz am Ende, auf das
  Zell- oder Kachelraster gerundet, bei HAM nur oben und unten. Werte `hintergrund`
  (aus/farbe/auto), `hintergrund_farbe`, `hintergrund_nur_rand`, `auf_inhalt`,
  `auf_inhalt_rand`; Kommandozeile `--transparent`, `--nur-rand`/`--ueberall` (Vorgabe wie
  in der Oberfläche: nur vom Rand), `--auf-inhalt RAND|aus`. `verarbeiten(…, hinweise=)`
  sammelt Einstellungen ohne Wirkung (Ecken schon durchsichtig, nichts durchsichtig geworden);
  Statuszeile und Fehlerausgabe nennen sie. Oberfläche: Karte „7 Sprite“, „Speichern“ wird
  Karte 8; „Festgehaltene“ ist ohne festgehaltene Farbe gesperrt.
- **CRT-Look** (Etappe 7c, Teil 2): eigene NumPy-Umsetzung, keine fremden Shader (viele sind
  GPL). `crt_bild(bild, fx, fy, scanlines, maske, leuchten)` rechnet in linearem Licht;
  Durchsichtiges wird schwarz. Scanlines: Gauß-Profil je Bildzeile, der Strahl wird mit der
  Wurzel der Helligkeit breiter. Maske: Streifen (RGB-Spalten im 3-px-Takt) oder Lochmaske
  (dazu je Tripel eine dunkle Zeile, Nachbartripel um zwei Zeilen versetzt); Hell-/Dunkelwerte
  so, dass die Maske im Mittel kaum abdunkelt. Leuchten: Kastenfilter (Radius 1 Quellpixel)
  linear hochgerechnet und addiert. Mindestens 3-fach (`CRT_MIN_FAKTOR`), höchstens 2^24 Pixel
  (`CRT_MAX_PIXEL`); gerechnet in Streifen von rund 1 Mio. Pixeln, 4096² in etwa 1,5 s.
  `crt_faktoren(pixelform, skalieren)` hebt die Vergrößerung auf mindestens 3 und hält die
  Pixelform. Kommandozeile `--crt`, `--crt-scanlines`, `--crt-maske`, `--crt-leuchten` (nur
  Einzelbilder, nicht mit `--indiziert`, `--nur-sheet`; das Sheet behält die normale
  Vergrößerung; unter 3-fach ein Hinweis). Zu große Bilder meldet `crt_groesse_pruefen` vor
  dem Rechnen, in der Oberfläche schon vor dem Dateidialog. Scheitert der Look in der
  Vorschau, zeigt sie die Pixel-Art und nennt den Grund. Oberfläche: Haken „CRT“ über der
  Vorschau (gleiche Größe wie die Pixelvorschau, damit Pipette, Zuschnitt und Raster passen;
  unter Zoom 3 ein Hinweis), Karte „9 CRT“ mit drei Reglern und „CRT-Bild speichern …“. Die
  Werte stehen in `pixelkorn.json` (`crt`, `crt_werte`), nicht in Voreinstellungen und nicht
  im Verlauf.
- **Apple II Hi-Res** (Etappe 7d): Regel `apple_hires`, nur eingebaut, nur mit fester Palette
  aus 6 Farben (Reihenfolge Schwarz, Violett, Grün, Blau, Orange, Weiß; Farben aus Apple IIgs
  Technical Note #63), Breite durch 7 teilbar. Anzeige nach dem Apple II Reference Manual
  (1979): Bit 0 links, Bit 7 wählt die Gruppe; ein einzelner Punkt in gerader Spalte violett
  bzw. blau, in ungerader grün bzw. orange, zwei Nachbarpunkte weiß, auch über Bytegrenzen;
  Farbsäume an Bytegrenzen sind nicht nachgebildet. Löser: je Zeile dynamische Programmierung
  über die 40 Bytes, Zustand = letzter Punkt davor und erster Punkt danach, bei Gleichstand der
  kleinere Bytewert; durchsichtige Pixel kosten nichts, bleiben aber Teil der Anzeige. Nur
  Bayer (Versatz um bis zu 64 Stufen), Fehlerverteilung wird abgelehnt. Andere Breiten rechts
  mit freien Punkten aufgefüllt. Nach Filter, Hintergrund und Umriss ein zweiter Durchgang;
  Zuschnitt auf Bytepaare (14 Pixel), damit die Spaltenlage bleibt. Pixelform 6 : 7 aus dem
  Punkttakt 7,16 MHz gegen 6,136 MHz für quadratische Pixel.
- **Atari 2600 (NTSC)** (Etappe 7d): Playfield 40 × 192 mit `zellen` 40 × 1, 2 Farben je
  Zeile aus 128; Sprites nicht nachgebildet. Farben als Näherung: Farbton 0 grau, Farbton 1
  in Phase mit dem Burst, 2–15 in Schritten von 24° (Stella Programmer's Guide), Helligkeit in
  8 gleichen Stufen und Sättigung 0,15 geschätzt, YUV nach BT.601. Pixelform 48 : 7 (4
  Farbtakte zu 3,58 MHz); dafür steigt `MAX_PIXELFORM` auf 64, die 4:3-Näherung bleibt bei
  Zahlen bis 16. PAL und SECAM nicht belegt.
- **CGA Composite** offen: Schaltplan der IBM-Karte (6361509) belegt Phasen und Gewichte am
  Ausgang, die Lage der Pixel gegen den Burst ließ sich aus dem Zeitgeber nicht eindeutig
  herleiten; ohne sie kein Profil.
- **Systemformate** (Etappe 8): je Modus ein oder mehrere Dateiformate, nur eingebaute Profile, immer
  das unvergrößerte Ergebnis (`systemformate`, `systemformat_daten`, `--format`). 8a:
  IFF/ILBM (Amiga, auch EHB, HAM6, HAM8), PCX (CGA, Tandy, EGA, VGA, Hercules), Degas (ST,
  ST mono, STE), MacPaint. Feste Paletten behalten die Reihenfolge des Systems; feste
  Bildgrößen oben links, Rest Farbe 0 (Koala: Hintergrund). 8b: C64 (Koala, Art Studio), MSX
  (SC2, SC3), Apple II (roh und DOS 3.3), CPC (OCP Art Studio, `.scr` mit Begleitdatei `.pal`),
  BBC (Abzug, dazu feste Modi „Mode 0/1, Standardfarben“); 8c: Konsolen als Kacheln (`.chr`),
  Palette (`.pal`) und Kachelkarte (`.map`, GBC dazu `.atr`) für NES, Master System, Game Gear,
  Mega Drive (Shadow/Highlight mit Grundfarben, Priorität 1), SNES 4 und 8 Bit, GBC, GBA 4 und
  8 Bit samt Bitmap Modus 4, PC Engine. `verarbeiten` reicht die Unterpaletten heraus
  (`unterpaletten_aus`), die Oberfläche hält sie im Ergebnis. Gleiche und, wo die Hardware es
  kann, gespiegelte Kacheln einmal; Karte zeilenweise in Bildbreite. Über dem Kachelspeicher
  Hinweis, über dem Kartenfeld Fehler. Gegenprobe SuperFamiconv und NESTiler. Kein Format
  für PC-98, Lynx, Neo Geo, Atari 2600 und die Textmodi des TMS9918A. Einzelheiten und
  Quellen in `docs/formate.md`.

Testbilder: Porträt, Landschaft, Icon mit Transparenz, zwei bis drei
Pixel-Look-Bilder aus Stable Diffusion.

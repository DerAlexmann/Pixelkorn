# Kommandozeile

*Zurück zur [README](../README.md) · English: [kommandozeile.en.md](kommandozeile.en.md)*

Die Beispiele starten den Quelltext. In der fertigen Version nimmt `.\pixelkern.exe` im
Programmordner dieselben Schalter: `.\pixelkern.exe foto.jpg --breite 64`.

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

`--profil SYSTEM:MODUS` passt das Bild in einen Systemmodus ein, `--bildschirm` speichert
es in der Pixelform des Systems; `--profile` listet alle Modi.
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
`--voreinstellung`, `--gemeinsame-palette` und `--sheet` beschreibt [stapel.md](stapel.md).
`--format iff|pcx|degas|macpaint|koala|snes|…` speichert im Dateiformat des Systems (braucht `--profil`);
ohne Angabe wählt eine bekannte Endung von `-o` das Format ([formate.md](formate.md)).

Ohne `-o` landet das Ergebnis neben der Vorlage als `<Name>_pixelkorn.png`; vorhandene Dateien
werden nicht überschrieben, sondern bekommen `_2`, `_3` und so weiter. Alle Schalter zeigt
`py -3 pixelkern.py --help`.

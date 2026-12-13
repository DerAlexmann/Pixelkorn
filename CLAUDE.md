# Pixelkorn – Projektregeln

Pixelkorn verwandelt Bildvorlagen in echte Pixel-Art. Planung, Verarbeitungskette,
Systemprofile und Etappen stehen in `docs/konzept.md` – vor größeren Änderungen
lesen und als gesetzt behandeln. Der Name schreibt sich immer mit K.

## Aufbau

- `pixelkern.py`: Kern aus **reinen Funktionen** – keine Ein-/Ausgabe außer in den
  ausdrücklichen Lade-/Speicherfunktionen, keine globalen Zustände, Eingaben werden
  nie verändert. Bilder sind NumPy-Felder `H × W × 4`, `uint8`, RGBA.
- Kommandozeile im Kern (`python pixelkern.py …`); die Oberfläche (tkinter im
  Hausstil) baut später darauf auf und rechnet im Hintergrund-Thread.
- Abhängigkeiten nur NumPy und Pillow. Kein OpenCV, SciPy, scikit-learn, numba, torch.

## Lizenzlinie

- MIT. Fremdcode nur mit verträglicher Lizenz und Eintrag in
  `DRITTANBIETER-LIZENZEN.md`; Liste der gemiedenen Bausteine im Konzept.
- Nie Pillow `Quantize.LIBIMAGEQUANT` (GPLv3).
- Paletten: Hardware-Werte nach Formel erzeugen, analoge Systeme aus veröffentlichten
  Verfahren nachbilden; keine Tabellen aus GPL-Emulatoren oder Wikipedia kopieren.
  Jeden Wert vor dem Einbau gegen eine Primärquelle prüfen.

## Prüfen

```powershell
py -3.14 -m pytest -q
py -3.14 -m ruff check .
py -3.14 -m ruff format --check .
```

Ein Projekt-Hook (`.claude/settings.json`) lässt `ruff format` und `ruff check --fix`
nach jeder Änderung an einer Python-Datei laufen.

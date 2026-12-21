# Mitmachen

Fehlermeldungen, Verbesserungsvorschläge und Übersetzungen sind willkommen.

*English: this file is in German, but issues and pull requests in English are
just as welcome.*

## Einen Fehler melden

Ein [Issue](../../issues) mit der Version (`pixelkern.exe --version` oder Dateieigenschaften der
EXE), dem Betriebssystem, den Einstellungen und dem, was du erwartet hast. Eine Vorlage zum
Nachstellen hilft sehr, aber nur ein Bild, das du veröffentlichen darfst. Sicherheitslücken
gehören nicht ins Issue, sondern in eine private Meldung – siehe [SECURITY.md](SECURITY.md).

## Das Projekt im Überblick

| Datei | Inhalt |
|---|---|
| `pixelkern.py` | Kern aus reinen Funktionen und die Kommandozeile |
| `pixelkorn.pyw` | Oberfläche mit tkinter, baut auf dem Kern auf |
| `docs/konzept.md` | Planung, Verarbeitungskette und Entscheidungen mit ihren Gründen |
| `docs/formate.md`, `docs/profile.md` | Aufbau der Systemformate und Profile samt Quellen |
| `tests/` | Tests für Kern, Kommandozeile, Oberfläche und Bau |
| `icon_erzeugen.py` | Programmsymbol erzeugen |
| `werkzeuge/bildschirmfotos.py` | Bilder der READMEs erzeugen |
| `build.cmd`, `pixelkorn.spec`, `werkzeuge/exe_bauen.py` | EXE bauen (PyInstaller), Lizenzen beilegen, ZIP packen |
| `.github/workflows/`, `werkzeuge/release_text.py` | Prüfungen auf GitHub, Release-Entwurf bei einem Versions-Tag |

## Entwickeln

```powershell
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest -q
py -3 -m ruff check .
py -3 -m ruff format --check .
```

Die ganze Testsuite dauert einige Minuten; während der Arbeit reicht die betroffene Datei, etwa
`py -3 -m pytest -q tests/test_zellen.py`. Die Fenstertests öffnen fast durchsichtige Fenster und
nehmen dabei kurz den Fokus. Mit `PIXELKORN_FENSTER_ZEIGEN=1` bleiben sie sichtbar, mit
`PIXELKORN_UI_PFLICHT=1` wird aus einem übersprungenen Fenstertest ein Fehler.

## Stil

- **Deutsch** in Kommentaren, Docstrings und Bezeichnern; englische Begriffe nur, wo sie die
  eingeführten sind.
- **Zeilenlänge 100**, formatiert mit `ruff format`.
- **Kommentare erklären das Warum**, nicht das Was.
- **Reine Funktionen im Kern**: keine Ein- und Ausgabe außer in den Lade- und
  Speicherfunktionen, keine globalen Zustände, Eingaben werden nie verändert. Bilder sind
  NumPy-Felder `H × W × 4`, `uint8`, RGBA.
- **Abhängigkeiten** sind nur NumPy und Pillow.
- **Neue Texte** stehen auf Deutsch und Englisch in `TEXTE`; Farben kommen aus `THEMES`.
- **Jeder neue Test wird einmal rot gesetzt**: Verschlechterung einbauen, rot sehen,
  Stand wiederherstellen.

## Paletten, Profile und Formate

Werte zu Systemen brauchen eine Quelle, möglichst eine Primärquelle wie ein Handbuch oder
Datenblatt; sie steht im Profil oder in `docs/formate.md`. Tabellen aus GPL-Emulatoren oder von
Wikipedia werden nicht übernommen. Hardware-Farben entstehen nach Formel.

Fremder Code nur mit einer Lizenz, die zur MIT-Lizenz passt, und mit Eintrag in
[DRITTANBIETER-LIZENZEN.md](DRITTANBIETER-LIZENZEN.md).

## Pull Requests

- Eine Änderung pro Pull Request, mit kurzer Begründung.
- Tests und `ruff` müssen durchlaufen.
- Commit-Titel deutsch und beschreibend, ohne Präfixe wie `feat:`.
- Für sichtbare Änderungen einen Eintrag in `CHANGELOG.md` unter „Unveröffentlicht“ ergänzen und
  README oder `docs/` in beiden Sprachen anpassen.
- Bildschirmfotos zeigen ausschließlich das Programmfenster – kein Desktop, keine anderen
  Fenster, keine persönlichen Pfade. Die Bilder der READMEs erneuert
  `py -3 werkzeuge/bildschirmfotos.py` mit gerechneter Vorlage und ohne die eigenen
  Einstellungen.

## Lizenz

Mit deinem Beitrag stimmst du zu, dass er unter der [MIT-Lizenz](LICENSE) steht.

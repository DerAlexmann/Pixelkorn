# Sicherheit

*English: please report security issues privately as described below; reports in English
are welcome.*

## Eine Lücke melden

Bitte **kein öffentliches Issue** für Sicherheitslücken. Melde sie über
GitHub: Reiter **Security** → **Report a vulnerability**
([private Sicherheitsmeldung](https://github.com/DerAlexmann/Pixelkorn/security/advisories/new)).
Die Meldung ist nur für die Projektbetreuung sichtbar.

Hilfreich sind: eine Beschreibung des Problems, die Version des Programms (in den
Dateieigenschaften der EXE unter „Details“ oder mit `pixelkern.exe --version`), das
Betriebssystem und, wenn möglich, eine Anleitung zum Nachstellen, gern mit einer
Beispieldatei.

Eine Antwort kommt in der Regel innerhalb einer Woche.

## Unterstützte Versionen

| Version | Unterstützt |
|---|---|
| 1.0.x | ja |

Gepflegt wird jeweils die neueste veröffentlichte Version.

## Wie das Programm mit Daten umgeht

- **Netzwerk**: Pixelkorn baut keine Verbindungen auf. Es sucht nicht nach Aktualisierungen und
  sendet keine Nutzungsdaten.
- **Bilder** bleiben auf dem Rechner. Sie werden nur gelesen, wenn du sie lädst, und nur dorthin
  geschrieben, wo du speicherst.
- **Fremde Dateien**: Bilder liest Pillow. Paletten, Profile, Voreinstellungen und die
  Einstellungsdatei liest Pixelkorn selbst; Größe und Umfang sind begrenzt, unbrauchbare Werte
  werden abgelehnt. Aus keiner dieser Dateien wird Code ausgeführt.
- **Gespeichert** werden in `pixelkorn.json` neben dem Programm (bei schreibgeschütztem Ordner im
  Benutzerordner) Reglerwerte, Ansicht, Sprache, Farbschema, Fensterlage und die Pfade der zuletzt
  benutzten Ordner und der zuletzt gewählten Palette. Bilder stehen dort nicht.
- **Fehlerprotokoll**: Bei einem Fehler, etwa einem unlesbaren Profil, hält Pixelkorn die Einzelheiten in
  `pixelkorn_fehler.log` am selben Ort fest. Die Datei kann Pfade enthalten, also auch Benutzer-
  und Ordnernamen. Sie verlässt den Rechner nicht von selbst; vor dem Anhängen an eine
  Fehlermeldung lohnt ein Blick hinein.

## Die Windows-Version

Die EXE ist nicht digital signiert. Neben jedem ZIP liegt am Release eine `.sha256`-Datei, mit der
sich der Download prüfen lässt. Wer lieber selbst baut, nimmt `build.cmd`; die Fassungen der
Bauwerkzeuge stehen fest in `requirements-build.txt`. Es sind keine Hash-Pins, und der Bau ist
nicht bit-für-bit reproduzierbar.

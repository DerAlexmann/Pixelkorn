# Bedienung

*Zurück zur [README](../README.md) · English: [bedienung.en.md](bedienung.en.md)*

![Pixelkorn mit dem Systemprofil des NES: links die Karten, in der Mitte Original und Ergebnis mit eingeschaltetem CRT-Look, rechts die acht Farben des Ergebnisses](bilder/de/systemprofil-crt.png)

- **Bild laden**: ins Fenster ziehen, mit Strg+O öffnen oder mit Strg+V aus der Zwischenablage
  einfügen.
- **Voreinstellung**: Die oberste Karte setzt alle Regler auf eine gespeicherte Voreinstellung;
  „Speichern …“ legt die aktuellen Werte unter einem Namen ab, „Löschen …“ entfernt die gewählte
  nach einer Rückfrage. Das Anwenden lässt sich rückgängig machen, der Zuschnitt bleibt. Die
  Dateien liegen im Ordner `voreinstellungen` neben `pixelkorn.json` ([stapel.md](stapel.md)).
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
  löscht ein eigenes ([profile.md](profile.md)). Eigene Profile liegen als JSON-Dateien im Ordner `profile`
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
neuerer Fassungen, die sie nicht kennen. Erst beim ersten Fehler entsteht dort auch
`pixelkorn_fehler.log`.

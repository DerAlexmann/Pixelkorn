"""Pixelkorn – Oberfläche.

Verwandelt Bildvorlagen in echte Pixel-Art. Die Rechnung steckt in
``pixelkern.py``; diese Datei zeigt Regler, Vorschau und Speichern und rechnet
im Hintergrund-Thread, damit das Fenster nicht einfriert.

MIT License
Copyright 2026 Alexander Unverhau
Created with assistance of Claude AI
"""

from __future__ import annotations

import atexit
import json
import locale
import logging
import math
import queue
import re
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import colorchooser, filedialog, ttk

import numpy as np
from PIL import Image, ImageGrab, ImageTk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pixelkern as pk  # noqa: E402

APP_NAME = pk.APP_NAME
APP_VERSION = pk.APP_VERSION
CONFIG_NAME = "pixelkorn.json"
LOG_NAME = "pixelkorn_fehler.log"

# Nach der letzten Reglerbewegung so lange warten, bevor gerechnet wird.
ENTPRELLUNG_MS = 300
PUMPE_MS = 50
# Längste Kante der Vorschaukopie des Originals. Darüber würde jedes Neuzeichnen
# (Zoom, Fenstergröße, neues Ergebnis) das volle Bild verkleinern und die
# Oberfläche bei großen Fotos spürbar anhalten.
VORSCHAU_KANTE = 4096
# Größtes Vorschaubild in Pixeln. Hoher Zoom auf großem Ergebnis würde sonst
# Gigabytes anfordern (1374 × 2064 bei 32× wären etwa 11 GB).
VORSCHAU_MAX_PIXEL = 1 << 23
# So lange wartet das Schließen auf ein noch laufendes Speichern.
SPEICHERN_WARTEN_S = 60
ZOOM_STUFEN = (1, 2, 3, 4, 6, 8, 12, 16, 24, 32)
ANSICHTEN = ("nebeneinander", "ueberblenden")
# Rasterlinien erst, wenn eine Zelle so viele Bildschirmpixel breit ist – darunter
# bestünde die Vorschau nur noch aus Linien.
RASTER_MIN_PX = 4
RASTER_FARBE = "#808080"
# Bis zu dieser Mausbewegung gilt ein Druck als Klick (Pipette), darüber als Ziehen.
KLICK_TOLERANZ_PX = 4
# So nah muss der Zeiger an der Trennlinie sein, um sie zu greifen (wie Silberkorn).
TRENNER_FANG_PX = 9
# Halbmesser des runden Griffs in der Mitte der Trennlinie.
TRENNER_GRIFF_PX = 13
# Doppelklick aus „Einpassen“ zoomt mindestens so weit, dass Pixel deutlich zu sehen sind.
DETAIL_ZOOM = 8
FARBLISTE_ZEILE_PX = 22
ROLLBALKEN_PX = 10
ROLLGRIFF_MIN_PX = 24
FARBLISTE_BREITE_PX = 170
BILDENDUNGEN = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".jfif")


# ---------------------------------------------------------------------------
# Ablageort für Einstellungen und Fehlerprotokoll (Muster der Bild-Toolbox)
# ---------------------------------------------------------------------------

_APP_ORDNER: Path | None = None


def _beschreibbar(ordner: Path) -> bool:
    probe = ordner / ".pixelkorn-schreibtest"
    try:
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def app_ordner() -> Path:
    """Ordner des Programms bzw. der EXE; ist er schreibgeschützt, das Benutzerverzeichnis.

    Im gepackten Zustand liegt ``__file__`` in einem temporären Entpackordner,
    der beim Beenden verschwindet – dort wären die Einstellungen verloren.
    """
    global _APP_ORDNER
    if _APP_ORDNER is None:
        if getattr(sys, "frozen", False):
            ordner = Path(sys.executable).resolve().parent
        else:
            ordner = Path(__file__).resolve().parent
        _APP_ORDNER = ordner if _beschreibbar(ordner) else Path.home()
    return _APP_ORDNER


class NurFehlerProtokoll(logging.Handler):
    """Legt die Protokolldatei erst beim ersten echten Fehler an."""

    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.datei: logging.FileHandler | None = None

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.ERROR:
            return
        try:
            if self.datei is None:
                self.datei = logging.FileHandler(app_ordner() / LOG_NAME, encoding="utf-8")
                self.datei.setFormatter(
                    logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
                )
            self.datei.emit(record)
        except Exception:  # noqa: BLE001 – ein Protokollfehler darf den Aufrufer nicht treffen
            self.handleError(record)

    def close(self) -> None:
        if self.datei is not None:
            self.datei.close()
        super().close()


log = logging.getLogger("pixelkorn")


def protokoll_einrichten() -> None:
    if not any(isinstance(h, NurFehlerProtokoll) for h in log.handlers):
        log.addHandler(NurFehlerProtokoll())
        log.setLevel(logging.ERROR)
        atexit.register(logging.shutdown)


def config_laden() -> dict:
    datei = app_ordner() / CONFIG_NAME
    if not datei.exists():
        return {}
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError) as fehler:
        log.error("Einstellungen nicht lesbar, es gelten die Vorgaben: %s", fehler)
        return {}
    if not isinstance(daten, dict):
        log.error("Einstellungen haben ein falsches Format, es gelten die Vorgaben")
        return {}
    return daten


def config_speichern(daten: dict) -> bool:
    try:
        pk.sicher_schreiben(
            app_ordner() / CONFIG_NAME,
            lambda ziel: ziel.write_text(json.dumps(daten, indent=2), encoding="utf-8"),
        )
    except OSError as fehler:
        log.error("Einstellungen nicht speicherbar: %s", fehler)
        return False
    return True


# ---------------------------------------------------------------------------
# Hausstil (aus der Bild-Toolbox übernommen, gekürzt)
# ---------------------------------------------------------------------------

THEMES = {
    "light": {
        "BG": "#eef1f5",
        "CARD": "#ffffff",
        "BORDER": "#d7dce4",
        "TEXT": "#1b2430",
        "MUTED": "#6c7684",
        "ACCENT": "#2f7de1",
        "ACCENT_DARK": "#1f66c4",
        "ON_ACCENT": "#ffffff",
        "OK": "#2e9e5b",
        "DANGER": "#d64545",
        "BTN_BG": "#e3e8f0",
        "BTN_HOVER": "#d2d9e6",
        "BTN_TEXT": "#1b2430",
        "BTN_DISABLED": "#9aa3b0",
        "FIELD_BG": "#ffffff",
        "TROUGH": "#e3e8f0",
        "STATUS_BG": "#e4e8ef",
        "VIEWER_BG": "#2b3038",
        "VIEWER_TEXT": "#c3cad5",
    },
    "dark": {
        "BG": "#12161d",
        "CARD": "#1a1f28",
        "BORDER": "#2c3441",
        "TEXT": "#e6eaf0",
        "MUTED": "#98a2b3",
        "ACCENT": "#4a90e8",
        "ACCENT_DARK": "#3a7ad0",
        "ON_ACCENT": "#ffffff",
        "OK": "#3fb972",
        "DANGER": "#e05a5a",
        "BTN_BG": "#2a323f",
        "BTN_HOVER": "#353f4f",
        "BTN_TEXT": "#e6eaf0",
        "BTN_DISABLED": "#626c7a",
        "FIELD_BG": "#232b36",
        "TROUGH": "#2a323f",
        "STATUS_BG": "#0e1218",
        "VIEWER_BG": "#0d1014",
        "VIEWER_TEXT": "#8b95a5",
    },
}
STANDARD_THEMA = "light"

FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_TINY = ("Segoe UI", 8)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_H1 = ("Segoe UI", 18, "bold")
FONT_MONO = ("Consolas", 10)


# ---------------------------------------------------------------------------
# Texte (Deutsch / Englisch)
# ---------------------------------------------------------------------------

SPRACHEN = {"de": "Deutsch", "en": "English"}
STANDARD_SPRACHE = "de"

TEXTE: dict[str, tuple[str, str]] = {
    "untertitel": (
        "Bildvorlagen in echte Pixel-Art verwandeln",
        "Turn images into true pixel art",
    ),
    "reiter_bearbeiten": ("Bearbeiten", "Edit"),
    "reiter_info": ("Info", "About"),
    "sprache": ("Sprache", "Language"),
    "darstellung": ("Darstellung", "Theme"),
    "thema_light": ("Hell", "Light"),
    "thema_dark": ("Dunkel", "Dark"),
    "karte_datei": ("Vorlage", "Source"),
    "oeffnen": ("Öffnen …", "Open …"),
    "einfuegen": ("Einfügen", "Paste"),
    "keine_vorlage": ("Noch keine Vorlage geladen.", "No source loaded yet."),
    "vorlage_info": ("{name}\n{breite} × {hoehe} Pixel", "{name}\n{breite} × {hoehe} pixels"),
    "zwischenablage": ("Zwischenablage", "Clipboard"),
    "karte_vorbereiten": ("1  Vorbereiten", "1  Prepare"),
    "helligkeit": ("Helligkeit", "Brightness"),
    "kontrast": ("Kontrast", "Contrast"),
    "saettigung": ("Sättigung", "Saturation"),
    "schaerfe": ("Schärfe", "Sharpness"),
    "zuruecksetzen": ("Zurücksetzen", "Reset"),
    "karte_raster": ("2  Raster", "2  Grid"),
    "breite": ("Breite", "Width"),
    "hoehe": ("Höhe", "Height"),
    "block": ("Blockgröße", "Block size"),
    "auto": ("Automatisch erkennen", "Detect automatically"),
    "karte_verkleinern": ("3  Verkleinern", "3  Downscale"),
    "verkleinern_auto": ("Passend zum Raster", "Match the grid"),
    "verkleinern_mittelwert": ("Mittelwert", "Average"),
    "verkleinern_mehrheit": ("Mehrheitsfarbe", "Majority colour"),
    "karte_farben": ("4  Farben", "4  Colours"),
    "farbanzahl": ("Anzahl Farben", "Number of colours"),
    "feste_palette": ("Feste Palette", "Fixed palette"),
    "palette_waehlen": ("Palette wählen …", "Choose palette …"),
    "keine_palette": ("keine gewählt", "none chosen"),
    "palette_info": ("{name} ({anzahl} Farben)", "{name} ({anzahl} colours)"),
    "karte_aufraeumen": ("6  Aufräumen", "6  Clean up"),
    "transparenz": ("Harte Transparenz ab Deckkraft", "Hard transparency from opacity"),
    "einzelpixel": ("Einzelpixel entfernen", "Remove single pixels"),
    "umriss": ("1-px-Umriss", "1 px outline"),
    "umriss_farbe": ("Farbe …", "Colour …"),
    "umriss_erweitern": ("Bild dafür um 1 px erweitern", "Grow image by 1 px for it"),
    "karte_speichern": ("7  Speichern", "7  Save"),
    "skalieren": ("Vergrößern ×", "Scale ×"),
    "indiziert": ("Indiziertes PNG", "Indexed PNG"),
    "bild_speichern": ("Bild speichern …", "Save image …"),
    "palette_speichern": ("Palette speichern …", "Save palette …"),
    # Tooltips: ganze Sätze für Laien, Kürzel in Klammern (Vorbild Silberkorn).
    "tipp_darstellung": (
        "Helles oder dunkles Farbschema für das Fenster.",
        "Light or dark colour scheme for the window.",
    ),
    "tipp_sprache": ("Sprache der Oberfläche.", "Language of the interface."),
    "tipp_oeffnen": (
        "Eine Bilddatei als Vorlage öffnen (Strg+O). Die Datei selbst wird nie verändert.",
        "Open an image file as the source (Ctrl+O). The file itself is never changed.",
    ),
    "tipp_einfuegen": (
        "Ein kopiertes Bild aus der Zwischenablage als Vorlage nehmen (Strg+V).",
        "Use a copied image from the clipboard as the source (Ctrl+V).",
    ),
    "tipp_helligkeit": (
        "Macht die Vorlage vor dem Umwandeln heller oder dunkler. 100 % lässt sie, wie sie ist.",
        "Makes the source lighter or darker before converting. 100 % leaves it as it is.",
    ),
    "tipp_kontrast": (
        "Verstärkt oder mildert den Unterschied zwischen hellen und dunklen Stellen. "
        "100 % lässt die Vorlage, wie sie ist.",
        "Strengthens or softens the difference between light and dark areas. "
        "100 % leaves the source as it is.",
    ),
    "tipp_saettigung": (
        "Macht die Farben kräftiger oder blasser; 0 % ergibt Graustufen. "
        "100 % lässt die Vorlage, wie sie ist.",
        "Makes colours stronger or paler; 0 % gives greyscale. 100 % leaves the source as it is.",
    ),
    "tipp_schaerfe": (
        "Schärft Kanten nach oder zeichnet sie weich, bevor das Bild verkleinert wird. "
        "100 % lässt die Vorlage, wie sie ist.",
        "Sharpens or softens edges before the image is downscaled. "
        "100 % leaves the source as it is.",
    ),
    "tipp_zuruecksetzen": (
        "Setzt Helligkeit, Kontrast, Sättigung und Schärfe wieder auf 100 %.",
        "Sets brightness, contrast, saturation and sharpness back to 100 %.",
    ),
    "tipp_breite": (
        "So viele Pixel breit wird die Pixel-Art. Die Höhe folgt dem Seitenverhältnis.",
        "The pixel art becomes this many pixels wide. The height follows the aspect ratio.",
    ),
    "tipp_hoehe": (
        "So viele Pixel hoch wird die Pixel-Art. Die Breite folgt dem Seitenverhältnis.",
        "The pixel art becomes this many pixels high. The width follows the aspect ratio.",
    ),
    "tipp_block": (
        "So viele Pixel der Vorlage werden zu einem Pixel zusammengefasst, etwa 8 für "
        "Blöcke von 8 × 8. Halbe Werte wie 7,5 sind erlaubt.",
        "This many source pixels become one pixel, e.g. 8 for blocks of 8 × 8. "
        "Half values such as 7.5 are allowed.",
    ),
    "tipp_auto": (
        "Für Bilder, die schon nach Pixel-Art aussehen, aber vergrößert oder unscharf "
        "sind: Pixelkorn sucht das Raster selbst und stellt jedes Pixel wieder her.",
        "For images that already look like pixel art but are scaled up or blurred: "
        "Pixelkorn finds the grid itself and restores every pixel.",
    ),
    "tipp_verkleinern_auto": (
        "Wählt das Verfahren selbst: Mehrheitsfarbe bei automatisch erkanntem Raster, "
        "sonst Mittelwert.",
        "Picks the method itself: majority colour with a detected grid, average otherwise.",
    ),
    "tipp_verkleinern_mittelwert": (
        "Jedes neue Pixel bekommt den Durchschnitt seiner Fläche – gut für Fotos und Verläufe.",
        "Each new pixel gets the average of its area – good for photos and gradients.",
    ),
    "tipp_verkleinern_mehrheit": (
        "Jedes neue Pixel bekommt die häufigste Farbe seiner Fläche – hält Kanten hart und "
        "erfindet keine Zwischentöne.",
        "Each new pixel gets the most frequent colour of its area – keeps edges crisp and "
        "invents no in-between shades.",
    ),
    "tipp_farben": (
        "Mit so vielen Farben (2 bis 256) kommt das Ergebnis aus. Pixelkorn sucht die "
        "passendsten Farben selbst.",
        "The result uses this many colours (2 to 256). Pixelkorn finds the best-fitting "
        "colours itself.",
    ),
    "tipp_feste_palette": (
        "Nur die Farben einer Palettendatei verwenden, etwa die eines alten Spielsystems.",
        "Use only the colours from a palette file, e.g. those of an old games system.",
    ),
    "tipp_palette_waehlen": (
        "Eine Palettendatei öffnen (GPL, HEX, PAL oder ASE).",
        "Open a palette file (GPL, HEX, PAL or ASE).",
    ),
    "tipp_transparenz": (
        "Halb durchsichtige Pixel werden ganz durchsichtig oder ganz deckend – Pixel-Art "
        "kennt kein „halb“. Der Wert ist die Grenze: ab dieser Deckkraft (1 bis 255) bleibt "
        "ein Pixel sichtbar.",
        "Semi-transparent pixels become fully transparent or fully opaque – pixel art has "
        "no “half”. The value is the limit: from this opacity (1 to 255) a pixel stays "
        "visible.",
    ),
    "tipp_einzelpixel": (
        "Einzelne Pixel, die keinem Nachbarn gleichen, nehmen die häufigste Farbe ringsum "
        "an. Das beseitigt Rauschen und Krümel.",
        "Single pixels that match no neighbour take the most frequent colour around them. "
        "This removes noise and specks.",
    ),
    "tipp_umriss": (
        "Zieht eine 1 Pixel breite Linie um alle Formen. Wirkt nur bei Bildern mit "
        "durchsichtigem Hintergrund.",
        "Draws a 1 pixel line around all shapes. Only works on images with a transparent "
        "background.",
    ),
    "tipp_umriss_farbe": ("Farbe des Umrisses wählen.", "Choose the outline colour."),
    "tipp_umriss_erweitern": (
        "Macht das Bild an jeder Seite 1 Pixel größer, damit der Umriss auch am Bildrand "
        "Platz hat.",
        "Makes the image 1 pixel larger on each side so the outline also fits at the edge.",
    ),
    "tipp_skalieren": (
        "Speichert jedes Pixel als Quadrat dieser Größe (1 bis 64), damit die kleine "
        "Pixel-Art auf dem Bildschirm gut zu sehen ist. Kanten bleiben scharf.",
        "Saves each pixel as a square of this size (1 to 64) so the small pixel art is "
        "easy to see on screen. Edges stay crisp.",
    ),
    "tipp_indiziert": (
        "Speichert die Farben einmal als Tabelle; jedes Pixel verweist nur auf eine Nummer "
        "darin. Die Datei wird kleiner, und viele Spiele-Werkzeuge und alte Systeme "
        "erwarten genau das. Geht nur bis 256 Farben.",
        "Stores the colours once as a table; each pixel only refers to a number in it. "
        "The file gets smaller, and many game tools and old systems expect exactly this. "
        "Only works up to 256 colours.",
    ),
    "tipp_bild_speichern": (
        "Das Ergebnis als PNG speichern (Strg+S). Die Vorlage wird nie überschrieben.",
        "Save the result as PNG (Ctrl+S). The source is never overwritten.",
    ),
    "tipp_palette_speichern": (
        "Die Farben des Ergebnisses als Palettendatei speichern, etwa für ein "
        "Zeichenprogramm (Strg+Umschalt+S).",
        "Save the colours of the result as a palette file, e.g. for a drawing program "
        "(Ctrl+Shift+S).",
    ),
    "tipp_zoom": (
        "Vergrößerung der Vorschau. „Einpassen“ zeigt das ganze Bild (Strg+0). "
        "Das Mausrad über der Vorschau zoomt um den Zeiger, ein Doppelklick wechselt "
        "zwischen Einpassen und Nahansicht, Ziehen verschiebt.",
        "Magnification of the preview. “Fit” shows the whole image (Ctrl+0). "
        "The mouse wheel over the preview zooms around the pointer, a double-click "
        "switches between fit and close-up, dragging moves.",
    ),
    "tipp_ansicht": (
        "Nebeneinander: Original links, Ergebnis rechts. Überblenden: beide übereinander, "
        "eine Trennlinie zeigt links das Original und rechts das Ergebnis. Den runden "
        "Griff ziehen; ein Doppelklick darauf setzt ihn in die Mitte.",
        "Side by side: source left, result right. Split: both on top of each other, a "
        "divider shows the source on the left and the result on the right. Drag the round "
        "handle; a double-click on it puts it back in the middle.",
    ),
    "tipp_rasterlinien": (
        "Zeigt in der Vorschau, wo die Pixel-Grenzen liegen – im Original und im Ergebnis. "
        "Erst ab starkem Zoom zu sehen.",
        "Shows in the preview where the pixel borders are – in the source and the result. "
        "Only visible at high zoom.",
    ),
    "tipp_farbliste": (
        "Zeigt rechts alle Farben des Ergebnisses mit ihrem Anteil. Ein Klick auf eine "
        "Farbe hebt sie im Bild hervor.",
        "Shows all colours of the result on the right with their share. A click on a "
        "colour highlights it in the image.",
    ),
    "original": ("Original", "Original"),
    "ergebnis": ("Ergebnis", "Result"),
    "zoom": ("Zoom", "Zoom"),
    "einpassen": ("Einpassen", "Fit"),
    "ansicht": ("Ansicht", "View"),
    "ansicht_nebeneinander": ("Nebeneinander", "Side by side"),
    "ansicht_ueberblenden": ("Überblenden", "Split"),
    "ueberblendung_titel": (
        "Original  ◂ Trennlinie ziehen ▸  Ergebnis",
        "Source  ◂ drag the divider ▸  Result",
    ),
    "rasterlinien": ("Rasterlinien", "Grid lines"),
    "raster_ab": ("Rasterlinien ab {zoom}×", "grid lines from {zoom}×"),
    "farbliste": ("Farbliste", "Colour list"),
    "farbliste_titel": ("{anzahl} Farben", "{anzahl} colours"),
    "pipette_hinweis": (
        "Zeiger über das Bild führen – ein Klick hält die Farbe fest.",
        "Move the pointer over the image – a click pins the colour.",
    ),
    "pipette_pos": ("x {x}, y {y}", "x {x}, y {y}"),
    "pipette_farbe": (
        "{hex} · RGB {r}, {g}, {b} · {anteil} %",
        "{hex} · RGB {r}, {g}, {b} · {anteil} %",
    ),
    "pipette_durchsichtig": ("durchsichtig", "transparent"),
    "pipette_fest": ("Festgehalten: {inhalt}", "Pinned: {inhalt}"),
    "leer_hinweis": (
        "Bild hierher ziehen,\nmit Strg+O öffnen oder mit Strg+V einfügen",
        "Drop an image here,\nopen it with Ctrl+O or paste it with Ctrl+V",
    ),
    "leer_hinweis_ohne_ablage": (
        "Mit Strg+O öffnen oder mit Strg+V einfügen\n(Ziehen und Ablegen ist nicht verfügbar)",
        "Open with Ctrl+O or paste with Ctrl+V\n(drag and drop is not available)",
    ),
    "zoom_begrenzt": ("auf {faktor}× begrenzt", "limited to {faktor}×"),
    "status_leer": ("Bereit – bitte ein Bild laden.", "Ready – please load an image."),
    "status_rechnet": ("Rechnet …", "Working …"),
    "status_fertig": (
        "{breite} × {hoehe} Pixel, {farben} Farben",
        "{breite} × {hoehe} pixels, {farben} colours",
    ),
    "status_raster": (" · Raster ca. {schritt} px", " · grid approx. {schritt} px"),
    "status_gespeichert": ("Gespeichert: {pfad}", "Saved: {pfad}"),
    "status_laedt": ("Lädt {name} …", "Loading {name} …"),
    "fehler_zwischenablage": (
        "In der Zwischenablage ist kein Bild.",
        "There is no image on the clipboard.",
    ),
    "fehler_zwischenablage_lesen": (
        "Das Bild in der Zwischenablage ist nicht lesbar.",
        "The image on the clipboard is not readable.",
    ),
    "fehler_ablage": (
        "Die abgelegten Dateien ließen sich nicht lesen.",
        "The dropped files could not be read.",
    ),
    "fehler_palette_wiederherstellen": (
        "Die zuletzt gewählte Palette ließ sich nicht laden: {grund}",
        "The last chosen palette could not be loaded: {grund}",
    ),
    "fehler_kein_ergebnis": (
        "Noch kein Ergebnis zum Speichern.",
        "No result to save yet.",
    ),
    "fehler_zahl": (
        "{feld}: bitte eine ganze Zahl von {unten} bis {oben} eingeben.",
        "{feld}: please enter a whole number from {unten} to {oben}.",
    ),
    "fehler_block": (
        "Blockgröße: bitte eine Zahl ab 1 eingeben.",
        "Block size: please enter a number of at least 1.",
    ),
    "fehler_palette_fehlt": (
        "Feste Palette: bitte erst eine Palettendatei wählen.",
        "Fixed palette: please choose a palette file first.",
    ),
    "fehler_unerwartet": (
        "Unerwarteter Fehler – Einzelheiten in {datei}.",
        "Unexpected error – details in {datei}.",
    ),
    "dateityp_bilder": ("Bilder", "Images"),
    "dateityp_paletten": ("Paletten", "Palettes"),
    "dateityp_alle": ("Alle Dateien", "All files"),
    "info_titel": ("Über Pixelkorn", "About Pixelkorn"),
    "info_text": (
        "Pixelkorn verwandelt Bildvorlagen in echte Pixel-Art: jedes Pixel ein Pixel, "
        "eine begrenzte Palette, auf Wunsch mit erkanntem Raster bei Bildern im "
        "Pixel-Look.\n\n"
        "Tastatur: Strg+O öffnen, Strg+V einfügen, Strg+S Bild speichern, "
        "Strg+Umschalt+S Palette speichern, Strg+Plus und Strg+Minus zoomen, "
        "Strg+0 einpassen.",
        "Pixelkorn turns images into true pixel art: every pixel one pixel, a limited "
        "palette, optionally with a detected grid for images in pixel-art style.\n\n"
        "Keyboard: Ctrl+O open, Ctrl+V paste, Ctrl+S save image, Ctrl+Shift+S save "
        "palette, Ctrl+Plus and Ctrl+Minus zoom, Ctrl+0 fit.",
    ),
    "info_fremd": (
        "Die Rastererkennung ist ein Nachbau von spritefusion-pixel-snapper "
        "(Hugo Duprez, MIT) – siehe DRITTANBIETER-LIZENZEN.md.",
        "Grid detection is a port of spritefusion-pixel-snapper (Hugo Duprez, MIT) – "
        "see DRITTANBIETER-LIZENZEN.md.",
    ),
    "info_lizenz": (
        "MIT License\nCopyright 2026 Alexander Unverhau\nmit Unterstützung von Claude AI",
        "MIT License\nCopyright 2026 Alexander Unverhau\nwith assistance of Claude AI",
    ),
}


def text(sprache: str, schluessel: str, **werte: object) -> str:
    deutsch, englisch = TEXTE[schluessel]
    vorlage = englisch if sprache == "en" else deutsch
    return vorlage.format(**werte) if werte else vorlage


def system_sprache() -> str:
    try:
        code = (locale.getlocale()[0] or "").lower()
    except ValueError:
        code = ""
    return "de" if code.startswith(("de", "german")) else "en" if code else STANDARD_SPRACHE


# ---------------------------------------------------------------------------
# Werte der Regler → Einstellungen des Kerns
# ---------------------------------------------------------------------------

RASTER_MODI = ("breite", "hoehe", "block", "auto")
VERKLEINERN_MODI = ("auto", *pk.VERKLEINERN)
FARBEN_MODI = ("anzahl", "palette")
PROZENT_MAX = round(pk.FAKTOR_MAX * 100)

# Name → Vorgabe. Der Typ der Vorgabe bestimmt die tk-Variable und die Prüfung
# beim Laden aus der Einstellungsdatei.
VORGABEN: dict[str, object] = {
    "helligkeit": 100,
    "kontrast": 100,
    "saettigung": 100,
    "schaerfe": 100,
    "raster_modus": "breite",
    "breite": "64",
    "hoehe": "64",
    "block": "8",
    "verkleinern": "auto",
    "farben_modus": "anzahl",
    "farben": "16",
    "palette_pfad": "",
    "transparenz_an": False,
    "transparenz": 128,
    "einzelpixel": False,
    "umriss_an": False,
    "umriss_farbe": "#000000",
    "umriss_erweitern": False,
    "skalieren": "4",
    "indiziert": False,
}

_AUSWAHL = {
    "raster_modus": RASTER_MODI,
    "verkleinern": VERKLEINERN_MODI,
    "farben_modus": FARBEN_MODI,
}
_BEREICHE = {
    "helligkeit": (0, PROZENT_MAX),
    "kontrast": (0, PROZENT_MAX),
    "saettigung": (0, PROZENT_MAX),
    "schaerfe": (0, PROZENT_MAX),
    "transparenz": (1, 255),
}


def werte_bereinigen(roh: object) -> dict[str, object]:
    """Gespeicherte Reglerwerte prüfen; Unbrauchbares fällt auf die Vorgabe zurück."""
    roh = roh if isinstance(roh, dict) else {}
    werte = {}
    for name, vorgabe in VORGABEN.items():
        wert = roh.get(name, vorgabe)
        if type(wert) is not type(vorgabe):
            wert = vorgabe
        elif name in _AUSWAHL and wert not in _AUSWAHL[name]:
            wert = vorgabe
        elif name in _BEREICHE and not _BEREICHE[name][0] <= wert <= _BEREICHE[name][1]:
            wert = vorgabe
        elif name == "umriss_farbe" and not re.fullmatch(r"#[0-9a-fA-F]{6}", wert):
            wert = vorgabe
        werte[name] = wert
    return werte


def _ganzzahl(werte: dict, name: str, unten: int, oben: int, sprache_feld: str) -> int:
    try:
        zahl = int(str(werte[name]).strip())
    except ValueError:
        zahl = None
    if zahl is None or not unten <= zahl <= oben:
        raise pk.PixelkornFehler(
            text("de", "fehler_zahl", feld=text("de", sprache_feld), unten=unten, oben=oben),
            text("en", "fehler_zahl", feld=text("en", sprache_feld), unten=unten, oben=oben),
        )
    return zahl


def einstellungen_aus(werte: dict, palette: pk.Palette | None) -> pk.Einstellungen:
    """Reglerwerte in Kern-Einstellungen; ungültige Eingaben werden zu PixelkornFehler."""
    modus = werte["raster_modus"]
    e = pk.Einstellungen(
        helligkeit=werte["helligkeit"] / 100,
        kontrast=werte["kontrast"] / 100,
        saettigung=werte["saettigung"] / 100,
        schaerfe=werte["schaerfe"] / 100,
        automatisch=modus == "auto",
        verkleinern=None if werte["verkleinern"] == "auto" else werte["verkleinern"],
        transparenz_schwelle=werte["transparenz"] if werte["transparenz_an"] else None,
        einzelpixel=werte["einzelpixel"],
        umriss_erweitern=werte["umriss_erweitern"],
    )
    if modus == "breite":
        e.ziel_breite = _ganzzahl(werte, "breite", 1, 4096, "breite")
    elif modus == "hoehe":
        e.ziel_hoehe = _ganzzahl(werte, "hoehe", 1, 4096, "hoehe")
    elif modus == "block":
        try:
            block = float(str(werte["block"]).strip().replace(",", "."))
        except ValueError:
            block = float("nan")
        if not (np.isfinite(block) and block >= 1):
            raise pk.PixelkornFehler(text("de", "fehler_block"), text("en", "fehler_block"))
        e.block = block
    if werte["farben_modus"] == "palette":
        if palette is None:
            raise pk.PixelkornFehler(
                text("de", "fehler_palette_fehlt"), text("en", "fehler_palette_fehlt")
            )
        e.palette = palette.farben
    else:
        e.farben = _ganzzahl(werte, "farben", 2, 256, "farbanzahl")
    if werte["umriss_an"]:
        farbe = werte["umriss_farbe"]
        e.umriss_farbe = tuple(int(farbe[i : i + 2], 16) for i in (1, 3, 5))
    return e


def geometrie_pruefen(geometrie: object, bildschirm: tuple[int, int, int, int]) -> str | None:
    """Gespeicherte Fenstergeometrie an den Bildschirm anpassen.

    ``bildschirm`` ist (x, y, Breite, Höhe) der gesamten Arbeitsfläche. Ein Fenster,
    dessen Titelleiste dort nicht mehr liegt (Zweitmonitor abgesteckt), bekommt
    keine Position – sonst wäre es unerreichbar.
    """
    if not isinstance(geometrie, str):
        return None
    treffer = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geometrie)
    if not treffer:
        return None
    w, h, x, y = (int(t) for t in treffer.groups())
    bx, by, bw, bh = bildschirm
    w, h = max(1, min(w, bw)), max(1, min(h, bh))
    sichtbar = bx <= x + w - 100 and x + 100 <= bx + bw and by <= y and y + 40 <= by + bh
    return f"{w}x{h}+{x}+{y}" if sichtbar else f"{w}x{h}"


def virtueller_bildschirm(root: tk.Misc) -> tuple[int, int, int, int]:
    """Arbeitsfläche über alle Monitore (unter Windows), sonst der Hauptbildschirm."""
    if sys.platform == "win32":
        import ctypes

        metrik = ctypes.windll.user32.GetSystemMetrics
        # SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN
        werte = tuple(metrik(n) for n in (76, 77, 78, 79))
        if werte[2] > 0 and werte[3] > 0:
            return werte
    return (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())


def freier_name(pfad: Path) -> Path:
    """``pfad`` oder der erste freie ``name_2.ext``, ``name_3.ext`` … – nur als Vorschlag."""
    if not pfad.exists():
        return pfad
    for nummer in range(2, pk.MAX_NUMMER + 1):
        kandidat = pfad.with_name(f"{pfad.stem}_{nummer}{pfad.suffix}")
        if not kandidat.exists():
            return kandidat
    return pfad


# ---------------------------------------------------------------------------
# Rechnen im Hintergrund
# ---------------------------------------------------------------------------


@dataclass
class Auftrag:
    vorlage: np.ndarray
    einstellungen: pk.Einstellungen
    # Schon erkanntes Raster (oder der Fehler der Erkennung) dieser Vorlage.
    erkannt: pk.Raster | pk.PixelkornFehler | None = None


# Ohne Gleichheit: Sie verglich NumPy-Felder und wäre mehrdeutig; zählt ist die Identität.
@dataclass(eq=False)
class Ergebnis:
    bild: np.ndarray
    palette: np.ndarray
    erkannt: pk.Raster | None
    # Das verwendete Raster (für die Rasterlinien auf dem Original) und die
    # sichtbaren Farben mit Pixelzahl, häufigste zuerst (für die Farbliste).
    raster: pk.Raster | None = None
    haeufigkeit: tuple[tuple[tuple[int, int, int], int], ...] = ()


class ErkennungsFehler(pk.PixelkornFehler):
    """Die Rastererkennung fand nichts – merkbar, damit sie nicht wiederholt wird."""


def rechnen(auftrag: Auftrag) -> Ergebnis:
    e = auftrag.einstellungen
    erkannt = auftrag.erkannt
    if not e.automatisch:
        erkannt = None
    elif isinstance(erkannt, pk.PixelkornFehler):
        raise erkannt
    if e.automatisch and erkannt is None:
        try:
            erkannt = pk.raster_erkennen(auftrag.vorlage, e.seed)
        except pk.PixelkornFehler as fehler:
            raise ErkennungsFehler(str(fehler), fehler.englisch) from fehler
    raster = erkannt if e.automatisch else pk.raster_waehlen(auftrag.vorlage, e)
    bild, palette = pk.verarbeiten(auftrag.vorlage, e, erkannt)
    return Ergebnis(bild, palette, erkannt, raster, tuple(farb_haeufigkeit(bild)))


class Rechner:
    """Führt immer nur eine Rechnung zugleich aus; neue Aufträge warten.

    Kommt während einer Rechnung ein Auftrag, ersetzt er einen schon wartenden
    – nur der neueste zählt. Jeder Auftrag bekommt eine Generationsnummer; die
    Oberfläche zeigt nur das Ergebnis der neuesten (``aktuell``), denn eine
    laufende NumPy-Rechnung lässt sich nicht abbrechen.
    """

    def __init__(
        self,
        arbeit: Callable[[object], object],
        melden: Callable[[int, bool, object], None],
        starten: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        self._arbeit = arbeit
        self._melden = melden
        self._starten = starten or (lambda ziel: threading.Thread(target=ziel, daemon=True).start())
        self._sperre = threading.Lock()
        self._laeuft = False
        self._wartend: tuple[int, object] | None = None
        self.aktuell = 0

    def auftrag(self, daten: object) -> int:
        with self._sperre:
            self.aktuell += 1
            generation = self.aktuell
            if self._laeuft:
                self._wartend = (generation, daten)
                return generation
            self._laeuft = True
        try:
            self._starten(lambda: self._abarbeiten(generation, daten))
        except BaseException:
            # Ohne Faden bliebe „läuft“ für immer gesetzt und nichts würde mehr gerechnet.
            with self._sperre:
                self._laeuft = False
                self._wartend = None
            raise
        return generation

    def verwerfen(self) -> None:
        """Alle laufenden und wartenden Ergebnisse gelten als veraltet."""
        with self._sperre:
            self.aktuell += 1
            self._wartend = None

    def _abarbeiten(self, generation: int, daten: object) -> None:
        while True:
            try:
                ergebnis, ok = self._arbeit(daten), True
            except Exception as fehler:  # noqa: BLE001 – geht als Meldung an die Oberfläche
                ergebnis, ok = fehler, False
            try:
                self._melden(generation, ok, ergebnis)
            except Exception:  # noqa: BLE001 – die Schleife muss weiterlaufen
                log.exception("Ergebnis nicht zustellbar")
            with self._sperre:
                if self._wartend is None:
                    self._laeuft = False
                    return
                generation, daten = self._wartend
                self._wartend = None


# ---------------------------------------------------------------------------
# Drag & Drop unter Windows (WM_DROPFILES, ohne Zusatzpaket)
# ---------------------------------------------------------------------------


class DateiAblage:
    """Nimmt unter Windows auf das Fenster gezogene Dateien an.

    tkinter kennt kein Drag & Drop. Statt eines Zusatzpakets meldet sich das
    Fenster per ``DragAcceptFiles`` bei Windows an, und eine eigene
    Fensterprozedur fängt ``WM_DROPFILES`` ab. Die Pfade gehen an ``melden``,
    das sie nur in eine Warteschlange legen soll: Die Prozedur läuft mitten in
    der Nachrichtenschleife von Tk.
    """

    WM_DROPFILES = 0x0233
    GWLP_WNDPROC = -4

    def __init__(
        self,
        hwnd: int,
        melden: Callable[[list[str]], None],
        gescheitert: Callable[[Exception], None] | None = None,
    ) -> None:
        import ctypes
        from ctypes import wintypes

        self._ct = ctypes
        lresult = ctypes.c_ssize_t
        self._prozedur_typ = ctypes.WINFUNCTYPE(
            lresult, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        u, s = self._user32, self._shell32
        u.SetWindowLongPtrW.restype = ctypes.c_void_p
        u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        u.CallWindowProcW.restype = lresult
        u.CallWindowProcW.argtypes = [
            ctypes.c_void_p,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        s.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        s.DragQueryFileW.restype = wintypes.UINT
        s.DragQueryFileW.argtypes = [
            wintypes.HANDLE,
            wintypes.UINT,
            wintypes.LPWSTR,
            wintypes.UINT,
        ]
        s.DragFinish.argtypes = [wintypes.HANDLE]

        self.hwnd = hwnd
        self._melden = melden
        self._gescheitert = gescheitert
        # Die Prozedur muss am Leben bleiben, solange Windows sie aufruft.
        self._prozedur = self._prozedur_typ(self._fensterprozedur)
        self._alt = u.SetWindowLongPtrW(
            hwnd, self.GWLP_WNDPROC, ctypes.cast(self._prozedur, ctypes.c_void_p)
        )
        if not self._alt:
            raise OSError(ctypes.get_last_error(), "SetWindowLongPtrW fehlgeschlagen")
        s.DragAcceptFiles(hwnd, True)

    def _fensterprozedur(self, hwnd, nachricht, wparam, lparam):
        if nachricht == self.WM_DROPFILES:
            try:
                self._melden(self._pfade(wparam))
            except Exception as fehler:  # noqa: BLE001 – darf nie in die Fensterprozedur durchschlagen
                log.exception("Abgelegte Dateien nicht lesbar")
                if self._gescheitert is not None:
                    self._gescheitert(fehler)
            finally:
                self._shell32.DragFinish(wparam)
            return 0
        return self._user32.CallWindowProcW(self._alt, hwnd, nachricht, wparam, lparam)

    def _pfade(self, ablage: int) -> list[str]:
        anzahl = self._shell32.DragQueryFileW(ablage, 0xFFFFFFFF, None, 0)
        pfade = []
        for i in range(anzahl):
            laenge = self._shell32.DragQueryFileW(ablage, i, None, 0)
            puffer = self._ct.create_unicode_buffer(laenge + 1)
            self._shell32.DragQueryFileW(ablage, i, puffer, laenge + 1)
            pfade.append(puffer.value)
        return pfade

    def loesen(self) -> None:
        if self._alt:
            self._shell32.DragAcceptFiles(self.hwnd, False)
            self._user32.SetWindowLongPtrW(self.hwnd, self.GWLP_WNDPROC, self._alt)
            self._alt = None


# ---------------------------------------------------------------------------
# Vorschau
# ---------------------------------------------------------------------------


def auf_schachbrett(bild: np.ndarray, zelle: int = 8) -> np.ndarray:
    """RGBA über ein graues Schachbrett legen, damit Transparenz sichtbar wird."""
    h, w = bild.shape[:2]
    yy, xx = np.indices((h, w))
    feld = np.where(((yy // zelle) + (xx // zelle)) % 2 == 0, 204, 153).astype(np.float32)
    alpha = bild[..., 3:4].astype(np.float32) / 255
    rgb = bild[..., :3].astype(np.float32) * alpha + feld[..., None] * (1 - alpha)
    return np.round(rgb).astype(np.uint8)


def vorschau_quelle(bild: np.ndarray, kante: int = VORSCHAU_KANTE) -> np.ndarray:
    """Verkleinert große Vorlagen um einen ganzzahligen Faktor (Mittel je Block)."""
    h, w = bild.shape[:2]
    faktor = -(-max(h, w) // kante)
    if faktor <= 1:
        return bild
    return np.asarray(Image.fromarray(bild, "RGBA").reduce(faktor))


def vorschau_faktor_grenze(breite: int, hoehe: int, grenze: int | None = None) -> int:
    """Größter Zoom, bei dem das Vorschaubild höchstens ``grenze`` Pixel hat (mindestens 1)."""
    grenze = VORSCHAU_MAX_PIXEL if grenze is None else grenze
    return max(1, math.isqrt(grenze // max(breite * hoehe, 1)))


def farb_haeufigkeit(bild: np.ndarray) -> list[tuple[tuple[int, int, int], int]]:
    """Sichtbare Farben mit ihrer Pixelzahl, häufigste zuerst (bei Gleichstand nach Farbwert)."""
    rgb = bild[..., :3][bild[..., 3] > 0].astype(np.uint32)
    if not len(rgb):
        return []
    schluessel = (rgb[:, 0] << 16) | (rgb[:, 1] << 8) | rgb[:, 2]
    werte, anzahl = np.unique(schluessel, return_counts=True)
    folge = np.lexsort((werte, -anzahl))
    return [
        (((int(w) >> 16) & 255, (int(w) >> 8) & 255, int(w) & 255), int(n))
        for w, n in zip(werte[folge], anzahl[folge], strict=True)
    ]


def hex_farbe(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def anteil_text(anzahl: int, gesamt: int, sprache: str) -> str:
    """Anteil in Prozent mit einer Nachkommastelle, im Deutschen mit Komma."""
    zahl = f"{100 * anzahl / max(gesamt, 1):.1f}"
    return zahl.replace(".", ",") if sprache == "de" else zahl


def pixel_unter(
    x: float, y: float, ursprung: tuple[int, int], faktor: int, breite: int, hoehe: int
) -> tuple[int, int] | None:
    """Ergebnispixel (Spalte, Zeile) unter einem Leinwandpunkt – oder None daneben."""
    spalte = math.floor((x - ursprung[0]) / faktor)
    zeile = math.floor((y - ursprung[1]) / faktor)
    if 0 <= spalte < breite and 0 <= zeile < hoehe:
        return spalte, zeile
    return None


def linien(kanten, massstab: float, versatz: float) -> list[int]:
    """Bildschirmlage von Zellgrenzen: Grenze ``k`` liegt bei ``versatz + k * massstab``."""
    return [round(versatz + float(k) * massstab) for k in kanten]


def passender_zoom(bild_groesse: tuple[int, int], flaeche: tuple[int, int]) -> int:
    """Größter ganzzahlige Faktor, mit dem das Bild in die Fläche passt (mindestens 1)."""
    (bw, bh), (fw, fh) = bild_groesse, flaeche
    return max(1, min(fw // max(bw, 1), fh // max(bh, 1)))


# ---------------------------------------------------------------------------
# Oberfläche
# ---------------------------------------------------------------------------


class Rollbalken(tk.Canvas):
    """Schlanker senkrechter Rollbalken in den Hausfarben.

    ttk.Scrollbar kostete beim Ziehen am Fensterrand ein Siebtel jedes Schritts,
    tk.Scrollbar folgt unter Windows keinem Farbschema – daher selbst gezeichnet.
    """

    def __init__(self, eltern, leinwand: tk.Canvas, farben: dict, breite: int) -> None:
        super().__init__(
            eltern, width=breite, bg=farben["BG"], highlightthickness=0, bd=0, takefocus=0
        )
        self.leinwand = leinwand
        self._farben = farben
        self._anteil = (0.0, 1.0)
        # Abstand des Zeigers zur Oberkante des Griffs, solange er gezogen wird.
        self._greift: float | None = None
        self._ueber = False
        leinwand.configure(yscrollcommand=self.set)
        self.bind("<Configure>", self._zeichnen)
        self.bind("<ButtonPress-1>", self._druecken)
        self.bind("<B1-Motion>", self._ziehen)
        self.bind("<ButtonRelease-1>", self._loslassen)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))

    def set(self, erster, letzter) -> None:
        anteil = (float(erster), float(letzter))
        if anteil != self._anteil:
            self._anteil = anteil
            self._zeichnen()

    def griff(self) -> tuple[float, float] | None:
        """Ober- und Unterkante des Griffs; None, wenn alles hineinpasst."""
        erster, letzter = self._anteil
        if erster <= 0 and letzter >= 1:
            return None
        hoehe = max(self.winfo_height(), 1)
        laenge = min(max((letzter - erster) * hoehe, ROLLGRIFF_MIN_PX), hoehe)
        # Ein Mindestgriff verkürzt die Laufstrecke; der Anteil wird darauf umgerechnet.
        rest = 1 - (letzter - erster)
        oben = (hoehe - laenge) * (erster / rest if rest > 0 else 0)
        return oben, oben + laenge

    def _zeichnen(self, _ereignis=None) -> None:
        self.delete("griff")
        lage = self.griff()
        if lage is None:
            return
        f = self._farben
        farbe = f["ACCENT"] if self._greift is not None or self._ueber else f["MUTED"]
        rand = max(1, self.winfo_width() // 5)
        self.create_rectangle(
            rand, lage[0], self.winfo_width() - rand, lage[1], fill=farbe, outline="", tags="griff"
        )

    def _hover(self, ueber: bool) -> None:
        self._ueber = ueber
        self._zeichnen()

    def _druecken(self, ereignis) -> None:
        lage = self.griff()
        if lage is None:
            return
        if lage[0] <= ereignis.y <= lage[1]:
            self._greift = ereignis.y - lage[0]
            self._zeichnen()
        else:
            self.leinwand.yview_scroll(-1 if ereignis.y < lage[0] else 1, "pages")

    def _ziehen(self, ereignis) -> None:
        lage = self.griff()
        if self._greift is None or lage is None:
            return
        laenge = lage[1] - lage[0]
        strecke = self.winfo_height() - laenge
        erster, letzter = self._anteil
        rest = 1 - (letzter - erster)
        if strecke > 0:
            oben = min(max(ereignis.y - self._greift, 0), strecke)
            self.leinwand.yview_moveto(oben / strecke * rest)

    def _loslassen(self, _ereignis=None) -> None:
        self._greift = None
        self._zeichnen()


TIPP_VERZOEGERUNG_MS = 500
TIPP_BREITE_PX = 320
TIPP_ABSTAND_PX = 6
# Maustasten 1 bis 3 im Zustand eines Ereignisses: gedrückt heißt Ziehen, kein Zeigen.
_MAUSTASTEN = 0x100 | 0x200 | 0x400


def tipp_lage(
    anker: tuple[int, int, int, int],
    groesse: tuple[int, int],
    bildschirm: tuple[int, int, int, int],
    abstand: int,
) -> tuple[int, int]:
    """Tipp unter das Element, passt er dort nicht, darüber; immer ganz auf dem Bildschirm."""
    ax, ay, aw, ah = anker
    breite, hoehe = groesse
    bx, by, bw, bh = bildschirm
    x = max(bx, min(ax, bx + bw - breite))
    y = ay + ah + abstand
    if y + hoehe > by + bh:
        y = ay - abstand - hoehe
    return x, max(by, y)


class Tipp:
    """Hinweis zu einem Bedienelement: erscheint nach kurzer Ruhe unter dem Zeiger oder
    beim Ansteuern mit der Tab-Taste; verschwindet beim Verlassen, Klicken und mit Esc."""

    def __init__(
        self, widget: tk.Widget, inhalt: str, farben: dict, breite: int, abstand: int
    ) -> None:
        self.widget = widget
        self.inhalt = inhalt
        self._farben = farben
        self._breite = breite
        self._abstand = abstand
        self.fenster: tk.Toplevel | None = None
        self._plan: str | None = None
        # Ein Klick gibt manchen Feldern den Fokus; der Tipp soll dann nicht beim Tippen stören.
        self._maus = False
        for folge, rueckruf in (
            ("<Enter>", self._betreten),
            ("<Leave>", self._verlassen),
            ("<ButtonPress>", self._gedrueckt),
            ("<FocusIn>", self._fokus),
            ("<FocusOut>", self.verbergen),
            ("<Escape>", self.verbergen),
            ("<Destroy>", self.verbergen),
        ):
            widget.bind(folge, rueckruf, add="+")

    def _betreten(self, ereignis) -> None:
        if isinstance(ereignis.state, int) and ereignis.state & _MAUSTASTEN:
            return
        self._planen()

    def _planen(self) -> None:
        self._abbrechen()
        self._plan = self.widget.after(TIPP_VERZOEGERUNG_MS, self.zeigen)

    def _verlassen(self, _ereignis=None) -> None:
        self._maus = False
        self.verbergen()

    def _gedrueckt(self, _ereignis=None) -> None:
        self._maus = True
        self.verbergen()

    def _fokus(self, _ereignis=None) -> None:
        if not self._maus:
            self._planen()

    def _abbrechen(self) -> None:
        if self._plan is not None:
            self.widget.after_cancel(self._plan)
            self._plan = None

    def zeigen(self) -> None:
        self._plan = None
        if self.fenster is not None or not self.widget.winfo_viewable():
            return
        f = self._farben
        # Am Hauptfenster statt am Element: So bleibt das Schließen beim Abbau des
        # Elements in eigener Hand.
        fenster = tk.Toplevel(self.widget.winfo_toplevel())
        fenster.withdraw()
        fenster.overrideredirect(True)
        fenster.attributes("-topmost", True)
        tk.Label(
            fenster,
            text=self.inhalt,
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["TEXT"],
            justify="left",
            wraplength=self._breite,
            padx=8,
            pady=5,
            highlightthickness=1,
            highlightbackground=f["BORDER"],
        ).pack()
        fenster.update_idletasks()
        w = self.widget
        x, y = tipp_lage(
            (w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()),
            (fenster.winfo_reqwidth(), fenster.winfo_reqheight()),
            virtueller_bildschirm(w),
            self._abstand,
        )
        fenster.geometry(f"+{x}+{y}")
        fenster.deiconify()
        self.fenster = fenster

    def verbergen(self, _ereignis=None) -> None:
        self._abbrechen()
        if self.fenster is not None:
            self.fenster.destroy()
            self.fenster = None


class App:
    """Hauptfenster. Sprache und Farbschema bauen die Widgets neu auf; die
    Werte stecken in tk-Variablen und überstehen das."""

    def __init__(self, root: tk.Tk, ablage_aktiv: bool = True) -> None:
        self.root = root
        self.config = config_laden()
        self.sprache = self.config.get("sprache")
        if self.sprache not in SPRACHEN:
            self.sprache = system_sprache()
        self.thema = self.config.get("thema")
        if self.thema not in THEMES:
            self.thema = STANDARD_THEMA
        self.farben = THEMES[self.thema]

        self.vars: dict[str, tk.Variable] = {}
        for name, wert in werte_bereinigen(self.config.get("werte")).items():
            typ = {bool: tk.BooleanVar, int: tk.IntVar}.get(type(wert), tk.StringVar)
            self.vars[name] = typ(root, value=wert)
        self.zoom = tk.StringVar(root, value="fit")
        ansicht = self.config.get("ansicht")
        self.ansicht = tk.StringVar(root, value=ansicht if ansicht in ANSICHTEN else ANSICHTEN[0])
        self.rasterlinien = tk.BooleanVar(root, value=self.config.get("rasterlinien") is True)
        self.farbliste_zeigen = tk.BooleanVar(root, value=self.config.get("farbliste") is not False)
        # Lage der Trennlinie beim Überblenden, Anteil des sichtbaren Bildteils von links:
        # So bleibt sie beim Zoomen und Verschieben im Blick statt aus dem Bild zu wandern.
        self._trenner = 0.5
        self._festgehalten: tuple[int, int, int] | None = None
        # Wo die Bilder in der Vorschau liegen (für Pipette, Linien, Trennlinie).
        self._lage: dict | None = None
        self._ziehen: dict = {}
        self._liste_fuer: object = None
        self._anteile: dict[tuple[int, int, int], int] = {}

        self.vorlage: np.ndarray | None = None
        self._vorschau_quelle: np.ndarray | None = None
        self.vorlage_name = ""
        self.palette: pk.Palette | None = None
        self.ergebnis: Ergebnis | None = None
        # Erkanntes Raster der aktuellen Vorlage je Startwert (oder der Fehlschlag).
        self.erkannt_cache: dict[int, pk.Raster | pk.PixelkornFehler] = {}
        self._letzter_fehler: Exception | None = None
        self._rollspalte: tk.Canvas | None = None
        self._ablage_gescheitert = False
        self._palette_fehler: pk.PixelkornFehler | None = None
        self._speicherfaeden: list[threading.Thread] = []
        self.status = ("leer", text(self.sprache, "status_leer"))
        self._entprellen_id: str | None = None
        self._ereignisse: queue.Queue = queue.Queue()
        self._fotos: dict[str, ImageTk.PhotoImage] = {}
        # Tooltips je Widget-Pfad; der Neuaufbau (Sprache, Farbschema) legt sie neu an.
        self._tipps: dict[str, Tipp] = {}
        self._geschlossen = False
        # Bildpunkte je Zoll gegenüber 96 – Windows-Skalierung, z. B. 1,5 bei 150 %.
        self._skala = max(1.0, root.winfo_fpixels("1i") / 96)
        self.rechner = Rechner(rechnen, self._ergebnis_melden)

        root.title(APP_NAME)
        root.minsize(self._px(900), self._px(600))
        geometrie = geometrie_pruefen(self.config.get("geometrie"), virtueller_bildschirm(root))
        root.geometry(geometrie or "1200x780")
        # Fehler aus Knöpfen, Tasten und after-Rückrufen: sichtbar und im Protokoll
        # statt auf stderr, das es unter pythonw nicht gibt.
        root.report_callback_exception = lambda _typ, wert, _tb: self.fehler_zeigen(wert)
        self._palette_wiederherstellen()
        self._aufbauen()
        if self._palette_fehler is not None:
            self.fehler_zeigen(self._palette_fehler)
        for name, var in self.vars.items():
            var.trace_add("write", lambda *_a, n=name: self._wert_geaendert(n))
        self._tasten_binden()
        root.protocol("WM_DELETE_WINDOW", self.schliessen)

        self.ablage: DateiAblage | None = None
        if ablage_aktiv and sys.platform == "win32":
            try:
                root.update_idletasks()
                self.ablage = DateiAblage(
                    int(root.wm_frame(), 16),
                    lambda p: self._ereignisse.put(("ablage", p)),
                    lambda _f: self._ereignisse.put(("fehler", self._ablage_fehler())),
                )
            except Exception:  # noqa: BLE001 – ohne Ablage bleibt das Fenster nutzbar
                log.exception("Drag & Drop nicht verfügbar")
                self._ablage_gescheitert = True
                self._vorschau_zeichnen()
        self._pumpe()

    @staticmethod
    def _ablage_fehler() -> pk.PixelkornFehler:
        return pk.PixelkornFehler(text("de", "fehler_ablage"), text("en", "fehler_ablage"))

    # ------------------------------------------------------------- Texte
    def t(self, schluessel: str, **werte: object) -> str:
        return text(self.sprache, schluessel, **werte)

    # ------------------------------------------------------------- Aufbau
    def _stil(self) -> None:
        f = self.farben
        stil = ttk.Style(self.root)
        if stil.theme_use() != "clam":
            stil.theme_use("clam")
        for art in ("TEntry", "TCombobox", "TSpinbox"):
            stil.configure(
                art,
                fieldbackground=f["FIELD_BG"],
                foreground=f["TEXT"],
                background=f["BTN_BG"],
                bordercolor=f["BORDER"],
                lightcolor=f["BORDER"],
                darkcolor=f["BORDER"],
                arrowcolor=f["TEXT"],
                insertcolor=f["TEXT"],
                padding=3,
            )
            stil.map(
                art,
                fieldbackground=[("readonly", f["FIELD_BG"]), ("disabled", f["BG"])],
                foreground=[("disabled", f["BTN_DISABLED"])],
                bordercolor=[("focus", f["ACCENT"])],
                lightcolor=[("focus", f["ACCENT"])],
                darkcolor=[("focus", f["ACCENT"])],
            )
        self.root.option_add("*TCombobox*Listbox.background", f["FIELD_BG"])
        self.root.option_add("*TCombobox*Listbox.foreground", f["TEXT"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", f["ACCENT"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", f["ON_ACCENT"])
        for art in ("TCheckbutton", "TRadiobutton"):
            stil.configure(
                art,
                background=f["CARD"],
                foreground=f["TEXT"],
                indicatorbackground=f["FIELD_BG"],
                indicatorforeground=f["TEXT"],
                upperbordercolor=f["BORDER"],
                lowerbordercolor=f["BORDER"],
                focuscolor=f["ACCENT"],
                font=FONT_SMALL,
            )
            stil.map(
                art,
                background=[("active", f["CARD"])],
                indicatorbackground=[("selected", f["ACCENT"]), ("pressed", f["BTN_HOVER"])],
                foreground=[("disabled", f["BTN_DISABLED"])],
            )
        # Haken in der Vorschauleiste stehen auf dem Fenster-, nicht dem Kartenhintergrund.
        stil.configure("Leiste.TCheckbutton", background=f["BG"])
        stil.map("Leiste.TCheckbutton", background=[("active", f["BG"])])
        stil.configure(
            "Horizontal.TScale",
            background=f["ACCENT"],
            troughcolor=f["TROUGH"],
            bordercolor=f["TROUGH"],
            lightcolor=f["ACCENT"],
            darkcolor=f["ACCENT"],
        )
        stil.map("Horizontal.TScale", background=[("focus", f["ACCENT_DARK"])])
        stil.configure(
            "TNotebook",
            background=f["BG"],
            bordercolor=f["BORDER"],
            lightcolor=f["BORDER"],
            darkcolor=f["BORDER"],
        )
        stil.configure(
            "TNotebook.Tab",
            background=f["BTN_BG"],
            foreground=f["TEXT"],
            padding=(14, 6),
            font=FONT_SMALL,
            bordercolor=f["BORDER"],
            lightcolor=f["BG"],
        )
        stil.map(
            "TNotebook.Tab",
            background=[("selected", f["CARD"])],
            foreground=[("selected", f["ACCENT"])],
        )

    def _aufbauen(self) -> None:
        for kind in self.root.winfo_children():
            kind.destroy()
        self._tipps = {}
        self._rollbalken_liste: list[Rollbalken] = []
        self.farben = THEMES[self.thema]
        f = self.farben
        self._stil()
        self.root.configure(bg=f["BG"])

        # Statusleiste zuerst packen, damit sie bei kleiner Höhe sichtbar bleibt.
        self.statuszeile = tk.Label(
            self.root, bg=f["STATUS_BG"], fg=f["TEXT"], font=FONT_SMALL, anchor="w", padx=12
        )
        self.statuszeile.pack(side="bottom", fill="x", ipady=4)

        kopf = tk.Frame(self.root, bg=f["BG"])
        kopf.pack(fill="x", padx=16, pady=(12, 4))
        tk.Label(kopf, text=APP_NAME, font=FONT_H1, bg=f["BG"], fg=f["TEXT"]).pack(side="left")
        tk.Label(kopf, text=self.t("untertitel"), font=FONT_SMALL, bg=f["BG"], fg=f["MUTED"]).pack(
            side="left", padx=(12, 0), pady=(8, 0)
        )
        self.thema_wahl = self._auswahl(
            kopf,
            "darstellung",
            {name: self.t(f"thema_{name}") for name in THEMES},
            self.thema,
            self._thema_setzen,
        )
        self.sprache_wahl = self._auswahl(
            kopf, "sprache", SPRACHEN, self.sprache, self._sprache_setzen
        )

        self.reiter = ttk.Notebook(self.root)
        self.reiter.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        bearbeiten = tk.Frame(self.reiter, bg=f["BG"])
        info = tk.Frame(self.reiter, bg=f["BG"])
        self.reiter.add(bearbeiten, text=self.t("reiter_bearbeiten"))
        self.reiter.add(info, text=self.t("reiter_info"))
        self._bearbeiten_aufbauen(bearbeiten)
        self._info_aufbauen(info)
        self._status_zeigen()
        self._vorlage_zeigen()
        self._vorschau_zeichnen()

    def _auswahl(self, eltern, schluessel, optionen: dict, aktuell, setzen) -> ttk.Combobox:
        f = self.farben
        rahmen = tk.Frame(eltern, bg=f["BG"])
        rahmen.pack(side="right", padx=(12, 0))
        tk.Label(rahmen, text=self.t(schluessel), font=FONT_TINY, bg=f["BG"], fg=f["MUTED"]).pack(
            anchor="w"
        )
        namen = list(optionen.values())
        wahl = ttk.Combobox(rahmen, values=namen, state="readonly", width=10, font=FONT_SMALL)
        wahl.set(optionen[aktuell])
        schluessel_von = {v: k for k, v in optionen.items()}
        wahl.bind("<<ComboboxSelected>>", lambda _e: setzen(schluessel_von[wahl.get()]))
        wahl.pack()
        self._tipp(schluessel, wahl)
        return wahl

    def _karte(self, eltern, titel: str) -> tk.Frame:
        f = self.farben
        karte = tk.Frame(
            eltern,
            bg=f["CARD"],
            highlightbackground=f["BORDER"],
            highlightcolor=f["BORDER"],
            highlightthickness=1,
        )
        karte.pack(fill="x", pady=(0, 8))
        tk.Label(
            karte, text=self.t(titel), font=FONT_BOLD, bg=f["CARD"], fg=f["TEXT"], anchor="w"
        ).pack(fill="x", padx=12, pady=(10, 4))
        innen = tk.Frame(karte, bg=f["CARD"])
        innen.pack(fill="x", padx=12, pady=(0, 10))
        return innen

    def _knopf(self, eltern, schluessel: str, befehl, art: str = "secondary") -> tk.Button:
        f = self.farben
        bg, hover, fg = {
            "primary": (f["ACCENT"], f["ACCENT_DARK"], f["ON_ACCENT"]),
            "secondary": (f["BTN_BG"], f["BTN_HOVER"], f["BTN_TEXT"]),
        }[art]
        knopf = tk.Button(
            eltern,
            text=self.t(schluessel),
            command=befehl,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            disabledforeground=f["BTN_DISABLED"],
            relief="flat",
            bd=0,
            padx=12,
            pady=5,
            cursor="hand2",
            font=FONT_SMALL,
            highlightthickness=2,
            highlightbackground=f["CARD"],
            highlightcolor=f["ACCENT"],
            takefocus=1,
        )
        knopf.bind("<Enter>", lambda _e: knopf.configure(bg=hover))
        knopf.bind("<Leave>", lambda _e: knopf.configure(bg=bg))
        knopf.bind("<Return>", lambda _e: knopf.invoke())
        self._tipp(schluessel, knopf)
        return knopf

    def _rollbalken(self, eltern, leinwand: tk.Canvas) -> Rollbalken:
        balken = Rollbalken(eltern, leinwand, self.farben, self._px(ROLLBALKEN_PX))
        self._rollbalken_liste.append(balken)
        return balken

    def _tipp(self, schluessel: str, *widgets: tk.Widget) -> None:
        inhalt = self.t(f"tipp_{schluessel}")
        for widget in widgets:
            self._tipps[str(widget)] = Tipp(
                widget,
                inhalt,
                self.farben,
                self._px(TIPP_BREITE_PX),
                self._px(TIPP_ABSTAND_PX),
            )

    def _px(self, wert: int) -> int:
        return round(wert * self._skala)

    def _bearbeiten_aufbauen(self, eltern: tk.Frame) -> None:
        f = self.farben
        # Links die Karten in einer rollbaren Spalte, rechts die Vorschau.
        spalte = tk.Frame(eltern, bg=f["BG"], width=340)
        spalte.pack(side="left", fill="y", pady=(8, 0))
        spalte.pack_propagate(False)
        leinwand = tk.Canvas(spalte, bg=f["BG"], highlightthickness=0, width=320)
        rollen = self._rollbalken(spalte, leinwand)
        rollen.pack(side="right", fill="y", padx=(self._px(4), 0))
        leinwand.pack(side="left", fill="both", expand=True)
        karten = tk.Frame(leinwand, bg=f["BG"])
        fenster = leinwand.create_window(0, 0, window=karten, anchor="nw")
        karten.bind("<Configure>", lambda _e: leinwand.configure(scrollregion=leinwand.bbox("all")))
        leinwand.bind("<Configure>", lambda e: leinwand.itemconfigure(fenster, width=e.width))
        self._rollspalte = leinwand

        self._karte_datei(karten)
        self._karte_vorbereiten(karten)
        self._karte_raster(karten)
        self._karte_verkleinern(karten)
        self._karte_farben(karten)
        self._karte_aufraeumen(karten)
        self._karte_speichern(karten)
        # Bei Windows-Skalierung über 100 % wächst die Schrift, feste Pixel nicht:
        # Die Spalte richtet sich deshalb nach dem breitesten Inhalt.
        karten.update_idletasks()
        breite = max(self._px(320), karten.winfo_reqwidth())
        leinwand.configure(width=breite)
        spalte.configure(width=breite + rollen.winfo_reqwidth() + self._px(4))

        rechts = tk.Frame(eltern, bg=f["BG"])
        rechts.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=(8, 0))
        leiste = tk.Frame(rechts, bg=f["BG"])
        leiste.pack(fill="x")
        zoom_titel = tk.Label(
            leiste, text=self.t("zoom"), font=FONT_SMALL, bg=f["BG"], fg=f["MUTED"]
        )
        zoom_titel.pack(side="left")
        zoom_namen = {"fit": self.t("einpassen"), **{str(z): f"{z}×" for z in ZOOM_STUFEN}}
        self.zoom_wahl = ttk.Combobox(
            leiste, values=list(zoom_namen.values()), state="readonly", width=10, font=FONT_SMALL
        )
        self.zoom_wahl.set(zoom_namen.get(self.zoom.get(), zoom_namen["fit"]))
        zoom_von = {v: k for k, v in zoom_namen.items()}

        def zoom_gewaehlt(_e=None):
            self._zoom_setzen(zoom_von[self.zoom_wahl.get()])

        self.zoom_wahl.bind("<<ComboboxSelected>>", zoom_gewaehlt)
        self.zoom_wahl.pack(side="left", padx=(6, 0))
        self._tipp("zoom", zoom_titel, self.zoom_wahl)

        haken = ttk.Checkbutton(
            leiste,
            text=self.t("farbliste"),
            variable=self.farbliste_zeigen,
            style="Leiste.TCheckbutton",
            command=self._farbliste_umschalten,
        )
        haken.pack(side="right", padx=(12, 0))
        self._tipp("farbliste", haken)
        haken = ttk.Checkbutton(
            leiste,
            text=self.t("rasterlinien"),
            variable=self.rasterlinien,
            style="Leiste.TCheckbutton",
            command=self._vorschau_zeichnen,
        )
        haken.pack(side="right", padx=(12, 0))
        self._tipp("rasterlinien", haken)
        ansicht_namen = {name: self.t(f"ansicht_{name}") for name in ANSICHTEN}
        self.ansicht_wahl = ttk.Combobox(
            leiste, values=list(ansicht_namen.values()), state="readonly", width=15, font=FONT_SMALL
        )
        self.ansicht_wahl.set(ansicht_namen[self.ansicht.get()])
        ansicht_von = {v: k for k, v in ansicht_namen.items()}

        def ansicht_gewaehlt(_e=None):
            self.ansicht.set(ansicht_von[self.ansicht_wahl.get()])
            self._ansicht_anwenden()

        self.ansicht_wahl.bind("<<ComboboxSelected>>", ansicht_gewaehlt)
        self.ansicht_wahl.pack(side="right")
        ansicht_titel = tk.Label(
            leiste, text=self.t("ansicht"), font=FONT_SMALL, bg=f["BG"], fg=f["MUTED"]
        )
        ansicht_titel.pack(side="right", padx=(0, 6))
        self._tipp("ansicht", ansicht_titel, self.ansicht_wahl)

        info = tk.Frame(rechts, bg=f["BG"])
        info.pack(fill="x", pady=(4, 6))
        self.pipette_info = tk.Label(
            info, text="", font=FONT_SMALL, bg=f["BG"], fg=f["TEXT"], anchor="w"
        )
        self.pipette_info.pack(side="left", fill="x", expand=True)
        self.zoom_hinweis = tk.Label(info, text="", font=FONT_SMALL, bg=f["BG"], fg=f["MUTED"])
        self.zoom_hinweis.pack(side="right")

        flaechen = tk.Frame(rechts, bg=f["BG"])
        flaechen.pack(fill="both", expand=True)
        flaechen.columnconfigure((0, 1), weight=1, uniform="vorschau")
        flaechen.rowconfigure(1, weight=1)
        self.ansichten: dict[str, tk.Canvas] = {}
        self._ansicht_titel: dict[str, tk.Label] = {}
        for spalte_nr, name in enumerate(("original", "ergebnis")):
            titel = tk.Label(
                flaechen, text=self.t(name), font=FONT_BOLD, bg=f["BG"], fg=f["TEXT"], anchor="w"
            )
            titel.grid(row=0, column=spalte_nr, sticky="w", padx=(0 if spalte_nr == 0 else 6, 0))
            self._ansicht_titel[name] = titel
            ansicht = tk.Canvas(
                flaechen,
                bg=f["VIEWER_BG"],
                highlightthickness=1,
                highlightbackground=f["BORDER"],
                highlightcolor=f["ACCENT"],
                takefocus=0,
            )
            ansicht.grid(
                row=1,
                column=spalte_nr,
                sticky="nsew",
                padx=(0, 6) if spalte_nr == 0 else (6, 0),
                pady=(4, 0),
            )
            ansicht.bind("<Configure>", lambda _e: self._vorschau_spaeter())
            ansicht.bind("<ButtonPress-1>", lambda e, a=ansicht: self._druecken(a, e))
            ansicht.bind("<B1-Motion>", lambda e, a=ansicht: self._ziehen_bewegen(a, e))
            ansicht.bind("<ButtonRelease-1>", lambda e, a=ansicht: self._loslassen(a, e))
            ansicht.bind("<Double-Button-1>", lambda e, a=ansicht: self._doppelklick(a, e))
            ansicht.bind("<Motion>", lambda e, a=ansicht: self._zeiger(a, e))
            ansicht.bind("<Leave>", lambda _e, a=ansicht: self._zeiger_weg(a))
            self.ansichten[name] = ansicht

        self.farbliste_rahmen = tk.Frame(flaechen, bg=f["BG"])
        self.farbliste_rahmen.grid(row=0, column=2, rowspan=2, sticky="ns", padx=(12, 0))
        self.farbliste_titel = tk.Label(
            self.farbliste_rahmen,
            text=self.t("farbliste"),
            font=FONT_BOLD,
            bg=f["BG"],
            fg=f["TEXT"],
            anchor="w",
        )
        self.farbliste_titel.pack(fill="x")
        innen = tk.Frame(self.farbliste_rahmen, bg=f["BG"])
        innen.pack(fill="both", expand=True, pady=(4, 0))
        self.farbliste = tk.Canvas(
            innen,
            bg=f["CARD"],
            highlightthickness=1,
            highlightbackground=f["BORDER"],
            width=self._px(FARBLISTE_BREITE_PX),
            takefocus=0,
        )
        self._rollbalken(innen, self.farbliste).pack(side="right", fill="y", padx=(self._px(4), 0))
        self.farbliste.pack(side="left", fill="both", expand=True)
        self.farbliste.bind("<ButtonRelease-1>", self._farbliste_klick)
        self.farbliste.bind("<Configure>", self._farbliste_breite)
        self._liste_fuer = None
        self._liste_breite = None
        if not self.farbliste_zeigen.get():
            self.farbliste_rahmen.grid_remove()
        self._ansicht_anwenden(zeichnen=False)

    def _ansicht_anwenden(self, zeichnen: bool = True) -> None:
        """Nebeneinander: zwei Flächen. Überblenden: eine Fläche über beide Spalten."""
        original, ergebnis = self.ansichten["original"], self.ansichten["ergebnis"]
        titel_o, titel_e = self._ansicht_titel["original"], self._ansicht_titel["ergebnis"]
        if self.ansicht.get() == "ueberblenden":
            titel_o.grid_remove()
            original.grid_remove()
            titel_e.configure(text=self.t("ueberblendung_titel"))
            titel_e.grid(column=0, columnspan=2, padx=(0, 0))
            ergebnis.grid(column=0, columnspan=2, padx=(0, 0))
        else:
            titel_o.grid()
            original.grid()
            titel_e.configure(text=self.t("ergebnis"))
            titel_e.grid(column=1, columnspan=1, padx=(6, 0))
            ergebnis.grid(column=1, columnspan=1, padx=(6, 0))
        if zeichnen:
            self._vorschau_spaeter()

    def _farbliste_umschalten(self) -> None:
        if self.farbliste_zeigen.get():
            self.farbliste_rahmen.grid()
            self._liste_fuer = None
        else:
            self.farbliste_rahmen.grid_remove()
        self._vorschau_spaeter()

    def _mausrad(self, ereignis) -> str | None:
        """Rollt die Kartenspalte oder die Farbliste, wo immer der Zeiger in ihr steht.

        Eine Bindung über <Enter>/<Leave> der Spalte reißt ab, sobald der Zeiger
        auf einen Regler wechselt; deshalb wird hier bei jedem Dreh nachgesehen.
        """
        try:
            unter = self.root.winfo_containing(ereignis.x_root, ereignis.y_root)
        except (tk.TclError, KeyError):
            unter = None
        if unter is None or not ereignis.delta:
            return "break"
        if unter in getattr(self, "ansichten", {}).values():
            punkt = (
                unter,
                ereignis.x_root - unter.winfo_rootx(),
                ereignis.y_root - unter.winfo_rooty(),
            )
            self.zoomen(1 if ereignis.delta > 0 else -1, punkt)
            return "break"
        pfad = str(unter)
        zu_balken = {str(b): b.leinwand for b in self._rollbalken_liste}
        for leinwand in (self._rollspalte, getattr(self, "farbliste", None)):
            if leinwand is None or not leinwand.winfo_exists():
                continue
            name = str(leinwand)
            if pfad == name or pfad.startswith(name + ".") or zu_balken.get(pfad) is leinwand:
                schritte = ereignis.delta // 120 or (1 if ereignis.delta > 0 else -1)
                leinwand.yview_scroll(-schritte, "units")
                break
        # Auch außerhalb: Eingabefelder und Listen verstellen ihren Wert nicht
        # beim bloßen Drehen – das führte beim Rollen zu ungewollten Änderungen.
        return "break"

    def _zeile(self, eltern) -> tk.Frame:
        zeile = tk.Frame(eltern, bg=self.farben["CARD"])
        zeile.pack(fill="x", pady=2)
        return zeile

    def _beschriftung(self, eltern, schluessel: str, **pack) -> tk.Label:
        f = self.farben
        label = tk.Label(
            eltern, text=self.t(schluessel), font=FONT_SMALL, bg=f["CARD"], fg=f["TEXT"]
        )
        label.pack(side="left", **pack)
        return label

    def _karte_datei(self, eltern) -> None:
        innen = self._karte(eltern, "karte_datei")
        knoepfe = self._zeile(innen)
        self._knopf(knoepfe, "oeffnen", self.oeffnen, "primary").pack(side="left")
        self._knopf(knoepfe, "einfuegen", self.einfuegen).pack(side="left", padx=(8, 0))
        f = self.farben
        self.vorlage_label = tk.Label(
            innen, font=FONT_SMALL, bg=f["CARD"], fg=f["MUTED"], anchor="w", justify="left"
        )
        self.vorlage_label.pack(fill="x", pady=(6, 0))

    def _schieber(self, eltern, name: str, unten: int, oben: int, einheit: str = "%") -> None:
        f = self.farben
        zeile = self._zeile(eltern)
        titel = self._beschriftung(zeile, name)
        anzeige = tk.Label(zeile, font=FONT_MONO, bg=f["CARD"], fg=f["MUTED"], width=6, anchor="e")
        anzeige.pack(side="right")
        var = self.vars[name]

        def zeigen(*_a):
            wert = self._ganz(var)
            anzeige.configure(text=f"{'–' if wert is None else wert} {einheit}".strip())

        zeigen()
        # Die Variablen überleben den Neuaufbau, die Anzeige nicht: Die
        # Verknüpfung muss mit ihr verschwinden.
        spur = var.trace_add("write", zeigen)
        anzeige.bind("<Destroy>", lambda _e: var.trace_remove("write", spur))
        schieber = ttk.Scale(eltern, from_=unten, to=oben, orient="horizontal", variable=var)
        schieber.pack(fill="x", pady=(0, 4))
        self._tipp(name, titel, schieber)

    def _ganz(self, var: tk.Variable) -> int | None:
        # ttk.Scale schreibt Kommazahlen in die Variable; IntVar.get() würde sie
        # abschneiden statt runden. None heißt: nicht lesbar (nie still 0).
        try:
            return round(float(self.root.getvar(str(var))))
        except (tk.TclError, ValueError, OverflowError):
            return None

    def _karte_vorbereiten(self, eltern) -> None:
        innen = self._karte(eltern, "karte_vorbereiten")
        for name in ("helligkeit", "kontrast", "saettigung", "schaerfe"):
            self._schieber(innen, name, 0, PROZENT_MAX)
        self._knopf(innen, "zuruecksetzen", self._vorbereiten_zuruecksetzen).pack(anchor="w")

    def _vorbereiten_zuruecksetzen(self) -> None:
        for name in ("helligkeit", "kontrast", "saettigung", "schaerfe"):
            self.vars[name].set(100)

    def _zahlfeld(self, eltern, name: str, unten, oben, schritt=1) -> ttk.Spinbox:
        feld = ttk.Spinbox(
            eltern,
            from_=unten,
            to=oben,
            increment=schritt,
            textvariable=self.vars[name],
            width=7,
            font=FONT_SMALL,
        )
        self._tipp(name, feld)
        return feld

    def _karte_raster(self, eltern) -> None:
        innen = self._karte(eltern, "karte_raster")
        for modus, unten, oben, schritt in (
            ("breite", 1, 4096, 1),
            ("hoehe", 1, 4096, 1),
            ("block", 1, 512, 0.5),
        ):
            zeile = self._zeile(innen)
            wahl = ttk.Radiobutton(
                zeile, text=self.t(modus), value=modus, variable=self.vars["raster_modus"]
            )
            wahl.pack(side="left")
            self._tipp(modus, wahl)
            self._zahlfeld(zeile, modus, unten, oben, schritt).pack(side="right")
        wahl = ttk.Radiobutton(
            self._zeile(innen),
            text=self.t("auto"),
            value="auto",
            variable=self.vars["raster_modus"],
        )
        wahl.pack(side="left")
        self._tipp("auto", wahl)

    def _karte_verkleinern(self, eltern) -> None:
        innen = self._karte(eltern, "karte_verkleinern")
        for modus in VERKLEINERN_MODI:
            wahl = ttk.Radiobutton(
                self._zeile(innen),
                text=self.t(f"verkleinern_{modus}"),
                value=modus,
                variable=self.vars["verkleinern"],
            )
            wahl.pack(side="left")
            self._tipp(f"verkleinern_{modus}", wahl)

    def _karte_farben(self, eltern) -> None:
        innen = self._karte(eltern, "karte_farben")
        zeile = self._zeile(innen)
        wahl = ttk.Radiobutton(
            zeile, text=self.t("farbanzahl"), value="anzahl", variable=self.vars["farben_modus"]
        )
        wahl.pack(side="left")
        self._tipp("farben", wahl)
        self._zahlfeld(zeile, "farben", 2, 256).pack(side="right")
        zeile = self._zeile(innen)
        wahl = ttk.Radiobutton(
            zeile, text=self.t("feste_palette"), value="palette", variable=self.vars["farben_modus"]
        )
        wahl.pack(side="left")
        self._tipp("feste_palette", wahl)
        zeile = self._zeile(innen)
        self._knopf(zeile, "palette_waehlen", self.palette_waehlen).pack(side="left")
        f = self.farben
        self.palette_label = tk.Label(
            innen, font=FONT_SMALL, bg=f["CARD"], fg=f["MUTED"], anchor="w", justify="left"
        )
        self.palette_label.pack(fill="x", pady=(4, 0))
        self._palette_zeigen()

    def _karte_aufraeumen(self, eltern) -> None:
        innen = self._karte(eltern, "karte_aufraeumen")
        for schluessel, var in (("transparenz", "transparenz_an"), ("einzelpixel", "einzelpixel")):
            haken = ttk.Checkbutton(
                self._zeile(innen), text=self.t(schluessel), variable=self.vars[var]
            )
            haken.pack(side="left")
            self._tipp(schluessel, haken)
            if schluessel == "transparenz":
                self._schieber(innen, "transparenz", 1, 255, einheit="")
        zeile = self._zeile(innen)
        haken = ttk.Checkbutton(zeile, text=self.t("umriss"), variable=self.vars["umriss_an"])
        haken.pack(side="left")
        self._tipp("umriss", haken)
        self.umriss_muster = tk.Label(
            zeile, width=3, bg=self.vars["umriss_farbe"].get(), relief="solid", bd=1
        )
        self.umriss_muster.pack(side="right")
        self._tipp("umriss_farbe", self.umriss_muster)
        self._knopf(zeile, "umriss_farbe", self.umrissfarbe_waehlen).pack(side="right", padx=(0, 6))
        haken = ttk.Checkbutton(
            self._zeile(innen),
            text=self.t("umriss_erweitern"),
            variable=self.vars["umriss_erweitern"],
        )
        haken.pack(side="left", padx=(20, 0))
        self._tipp("umriss_erweitern", haken)

    def _karte_speichern(self, eltern) -> None:
        innen = self._karte(eltern, "karte_speichern")
        zeile = self._zeile(innen)
        self._tipp("skalieren", self._beschriftung(zeile, "skalieren"))
        self._zahlfeld(zeile, "skalieren", 1, 64).pack(side="right")
        haken = ttk.Checkbutton(
            self._zeile(innen), text=self.t("indiziert"), variable=self.vars["indiziert"]
        )
        haken.pack(side="left")
        self._tipp("indiziert", haken)
        zeile = self._zeile(innen)
        self._knopf(zeile, "bild_speichern", self.bild_speichern, "primary").pack(side="left")
        self._knopf(zeile, "palette_speichern", self.palette_speichern).pack(
            side="left", padx=(8, 0)
        )

    def _info_aufbauen(self, eltern: tk.Frame) -> None:
        f = self.farben
        innen = self._karte(eltern, "info_titel")
        innen.master.pack_configure(fill="both", expand=True, pady=(8, 0))
        for inhalt, schrift, farbe in (
            (f"{APP_NAME} {APP_VERSION}", FONT_BOLD, f["TEXT"]),
            (self.t("info_text"), FONT_SMALL, f["TEXT"]),
            (self.t("info_fremd"), FONT_SMALL, f["MUTED"]),
            (self.t("info_lizenz"), FONT_SMALL, f["MUTED"]),
        ):
            tk.Label(
                innen,
                text=inhalt,
                font=schrift,
                bg=f["CARD"],
                fg=farbe,
                justify="left",
                anchor="w",
                wraplength=self._px(760),
            ).pack(fill="x", pady=(0, 12))

    def _tasten_binden(self) -> None:
        r = self.root
        r.bind_all("<MouseWheel>", self._mausrad)
        for klasse in ("TSpinbox", "TCombobox", "TScale"):
            r.bind_class(klasse, "<MouseWheel>", self._mausrad)
        r.bind_all("<Control-o>", lambda _e: self.oeffnen())
        r.bind_all("<Control-v>", self._einfuegen_taste)
        r.bind_all("<Control-s>", lambda _e: self.bild_speichern())
        r.bind_all("<Control-S>", lambda _e: self.palette_speichern())
        for taste in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            r.bind_all(taste, lambda _e: self.zoomen(1))
        for taste in ("<Control-minus>", "<Control-KP_Subtract>"):
            r.bind_all(taste, lambda _e: self.zoomen(-1))
        for taste in ("<Control-Key-0>", "<Control-KP_0>", "<Control-KP_Insert>"):
            r.bind_all(taste, lambda _e: self._zoom_setzen("fit"))

    def _einfuegen_taste(self, ereignis) -> str | None:
        # In Eingabefeldern bleibt Strg+V das normale Einfügen von Text.
        if isinstance(ereignis.widget, (tk.Entry, ttk.Entry)):
            return None
        self.einfuegen()
        return "break"

    # ------------------------------------------------------------- Umschalten
    def _sprache_setzen(self, sprache: str) -> None:
        if sprache != self.sprache:
            self.sprache = sprache
            self._status_uebersetzen()
            self._aufbauen()

    def _thema_setzen(self, thema: str) -> None:
        if thema != self.thema:
            self.thema = thema
            self._aufbauen()

    def _status_uebersetzen(self) -> None:
        art, _alt = self.status
        if art == "leer":
            self.status = ("leer", self.t("status_leer"))
        elif art == "fertig" and self.ergebnis is not None:
            self._status_fertig()
        elif art == "rechnet":
            self.status = ("rechnet", self.t("status_rechnet"))
        elif art == "fehler" and isinstance(self._letzter_fehler, pk.PixelkornFehler):
            self.status = ("fehler", self._letzter_fehler.text(self.sprache))

    # ------------------------------------------------------------- Status
    def _status_setzen(self, art: str, inhalt: str) -> None:
        self.status = (art, inhalt)
        self._status_zeigen()

    def _status_zeigen(self) -> None:
        if not hasattr(self, "statuszeile") or not self.statuszeile.winfo_exists():
            return
        art, inhalt = self.status
        farbe = {"fehler": "DANGER", "rechnet": "ACCENT", "fertig": "OK"}.get(art, "TEXT")
        self.statuszeile.configure(text=inhalt, fg=self.farben[farbe])

    def fehler_zeigen(self, fehler: Exception) -> None:
        self._letzter_fehler = fehler
        if isinstance(fehler, pk.PixelkornFehler):
            meldung = fehler.text(self.sprache)
        elif isinstance(fehler, OSError):
            meldung = str(fehler)
        else:
            log.error("Unerwarteter Fehler", exc_info=fehler)
            meldung = self.t("fehler_unerwartet", datei=app_ordner() / LOG_NAME)
        self._status_setzen("fehler", meldung)

    def _status_fertig(self) -> None:
        e = self.ergebnis
        h, w = e.bild.shape[:2]
        inhalt = self.t("status_fertig", breite=w, hoehe=h, farben=len(e.palette))
        if e.erkannt is not None and self.vorlage is not None:
            schritt = self.vorlage.shape[1] / e.erkannt.spalten
            zahl = f"{schritt:.1f}"
            inhalt += self.t(
                "status_raster", schritt=zahl.replace(".", ",") if self.sprache == "de" else zahl
            )
        self.status = ("fertig", inhalt)

    # ------------------------------------------------------------- Laden
    def oeffnen(self) -> None:
        muster = " ".join(f"*{e}" for e in BILDENDUNGEN)
        pfad = filedialog.askopenfilename(
            parent=self.root,
            initialdir=self.config.get("ordner") or None,
            filetypes=[(self.t("dateityp_bilder"), muster), (self.t("dateityp_alle"), "*.*")],
        )
        if pfad:
            self.laden(Path(pfad))

    def laden(self, pfad: Path) -> None:
        try:
            bild = pk.bild_laden(pfad)
        except pk.PixelkornFehler as fehler:
            self.fehler_zeigen(fehler)
            return
        self.config["ordner"] = str(pfad.parent)
        self.vorlage_setzen(bild, pfad.name)

    def einfuegen(self) -> None:
        try:
            inhalt = ImageGrab.grabclipboard()
        except OSError as fehler:
            self.fehler_zeigen(fehler)
            return
        if isinstance(inhalt, Image.Image):
            try:
                bild = pk.bild_aus_pillow(inhalt)
            except (OSError, ValueError, MemoryError):
                log.exception("Bild aus der Zwischenablage nicht lesbar")
                self.fehler_zeigen(
                    pk.PixelkornFehler(
                        text("de", "fehler_zwischenablage_lesen"),
                        text("en", "fehler_zwischenablage_lesen"),
                    )
                )
                return
            self.vorlage_setzen(bild, self.t("zwischenablage"))
        elif isinstance(inhalt, list) and inhalt:
            self.laden(Path(inhalt[0]))
        else:
            self.fehler_zeigen(
                pk.PixelkornFehler(
                    text("de", "fehler_zwischenablage"), text("en", "fehler_zwischenablage")
                )
            )

    def vorlage_setzen(self, bild: np.ndarray, name: str) -> None:
        self.vorlage = bild
        self._vorschau_quelle = vorschau_quelle(bild)
        self.vorlage_name = name
        # Ergebnisse zur alten Vorlage, die noch unterwegs sind, gelten nicht mehr.
        self.rechner.verwerfen()
        self.erkannt_cache.clear()
        self.ergebnis = None
        self._fotos.clear()
        # Ein neues Bild beginnt mit frischer Ansicht; die Regler bleiben, damit sich
        # mehrere Bilder gleich behandeln lassen.
        self._lage = None
        self._trenner = 0.5
        self.zoom.set("fit")
        if hasattr(self, "zoom_wahl"):
            self.zoom_wahl.set(self._zoom_name("fit"))
        self._vorlage_zeigen()
        self._vorschau_zeichnen()
        self.neu_rechnen()

    def _vorlage_zeigen(self) -> None:
        if self.vorlage is None:
            inhalt = self.t("keine_vorlage")
        else:
            h, w = self.vorlage.shape[:2]
            inhalt = self.t("vorlage_info", name=self.vorlage_name, breite=w, hoehe=h)
        self.vorlage_label.configure(text=inhalt)

    # ------------------------------------------------------------- Palette
    def palette_waehlen(self) -> None:
        muster = " ".join(f"*{e}" for e in pk.PALETTENFORMATE)
        pfad = filedialog.askopenfilename(
            parent=self.root,
            filetypes=[(self.t("dateityp_paletten"), muster), (self.t("dateityp_alle"), "*.*")],
        )
        if not pfad:
            return
        try:
            self.palette = pk.palette_laden(pfad)
        except pk.PixelkornFehler as fehler:
            self.fehler_zeigen(fehler)
            return
        self.vars["palette_pfad"].set(pfad)
        self.vars["farben_modus"].set("palette")
        self._palette_zeigen()
        self.neu_rechnen()

    def _palette_wiederherstellen(self) -> None:
        pfad = self.vars["palette_pfad"].get()
        if pfad:
            try:
                self.palette = pk.palette_laden(pfad)
            except pk.PixelkornFehler as fehler:
                self.vars["palette_pfad"].set("")
                if self.vars["farben_modus"].get() == "palette":
                    self.vars["farben_modus"].set("anzahl")
                self._palette_fehler = pk.PixelkornFehler(
                    text("de", "fehler_palette_wiederherstellen", grund=fehler.text("de")),
                    text("en", "fehler_palette_wiederherstellen", grund=fehler.text("en")),
                )

    def _palette_zeigen(self) -> None:
        if self.palette is None:
            inhalt = self.t("keine_palette")
        else:
            name = self.palette.titel or Path(self.vars["palette_pfad"].get()).stem
            inhalt = self.t("palette_info", name=name, anzahl=len(self.palette.farben))
        self.palette_label.configure(text=inhalt)

    def umrissfarbe_waehlen(self) -> None:
        _rgb, farbe = colorchooser.askcolor(
            self.vars["umriss_farbe"].get(), parent=self.root, title=self.t("umriss")
        )
        if farbe:
            self.vars["umriss_farbe"].set(farbe.lower())
            self.vars["umriss_an"].set(True)
            self.umriss_muster.configure(bg=farbe)

    # ------------------------------------------------------------- Rechnen
    def _wert_geaendert(self, name: str) -> None:
        if name in ("skalieren", "indiziert"):
            return  # betrifft nur das Speichern
        self.neu_rechnen()

    def neu_rechnen(self) -> None:
        """Rechnet nach kurzer Ruhe neu – so löst ein gezogener Regler nur eine Rechnung aus."""
        if self._entprellen_id is not None:
            self.root.after_cancel(self._entprellen_id)
        self._entprellen_id = self.root.after(ENTPRELLUNG_MS, self._rechnen_starten)

    def werte(self) -> dict[str, object]:
        werte = {}
        for name, var in self.vars.items():
            try:
                wert = self._ganz(var) if isinstance(var, tk.IntVar) else var.get()
            except tk.TclError:
                wert = None
            werte[name] = VORGABEN[name] if wert is None else wert
        return werte

    def _rechnen_starten(self) -> None:
        self._entprellen_id = None
        if self.vorlage is None:
            return
        try:
            e = einstellungen_aus(self.werte(), self.palette)
        except pk.PixelkornFehler as fehler:
            self.rechner.verwerfen()
            # Das alte Ergebnis passt nicht mehr zu den Reglern: nicht mehr speicherbar.
            self.ergebnis = None
            self._fotos.pop("ergebnis", None)
            self.fehler_zeigen(fehler)
            self._vorschau_zeichnen()
            return
        self._status_setzen("rechnet", self.t("status_rechnet"))
        self.rechner.auftrag(Auftrag(self.vorlage, e, self.erkannt_cache.get(e.seed)))

    def _ergebnis_melden(self, generation: int, ok: bool, ergebnis: object) -> None:
        # Läuft im Hintergrund-Thread: nur in die Warteschlange legen.
        self._ereignisse.put(("ergebnis", generation, ok, ergebnis))

    def _pumpe(self) -> None:
        if self._geschlossen:
            return
        try:
            while True:
                try:
                    ereignis = self._ereignisse.get_nowait()
                except queue.Empty:
                    break
                self._ereignis(ereignis)
        finally:
            # Eine Ausnahme zeigt report_callback_exception; die Pumpe läuft weiter.
            if not self._geschlossen:
                self.root.after(PUMPE_MS, self._pumpe)

    def _ereignis(self, ereignis: tuple) -> None:
        art = ereignis[0]
        if art == "ablage":
            bilder = [p for p in ereignis[1] if Path(p).suffix.lower() in BILDENDUNGEN]
            if bilder or ereignis[1]:
                self.laden(Path((bilder or ereignis[1])[0]))
            else:
                self.fehler_zeigen(self._ablage_fehler())
        elif art == "ergebnis":
            _art, generation, ok, inhalt = ereignis
            if generation != self.rechner.aktuell:
                return  # veraltet: Inzwischen wurde etwas geändert
            self._ergebnis_uebernehmen(ok, inhalt)
        elif art == "gespeichert":
            self._status_setzen("fertig", self.t("status_gespeichert", pfad=ereignis[1]))
        elif art == "fehler":
            self.fehler_zeigen(ereignis[1])

    def _ergebnis_uebernehmen(self, ok: bool, inhalt: object) -> None:
        seed = pk.Einstellungen().seed
        self._fotos.pop("ergebnis", None)
        if not ok:
            if isinstance(inhalt, ErkennungsFehler):
                # Auch ein Fehlschlag wird gemerkt, damit ein Farbregler die
                # Erkennung nicht immer wieder anstößt.
                self.erkannt_cache[seed] = inhalt
            self.ergebnis = None
            self.fehler_zeigen(inhalt)
            self._vorschau_zeichnen()
            return
        self.ergebnis = inhalt
        if inhalt.erkannt is not None:
            self.erkannt_cache[seed] = inhalt.erkannt
        self._status_fertig()
        self._status_zeigen()
        self._vorschau_zeichnen()

    # ------------------------------------------------------------- Vorschau
    def zoomen(self, richtung: int, punkt: tuple | None = None) -> None:
        """Eine Stufe hinein oder hinaus; der Bildpunkt unter ``punkt`` (Fläche, x, y)
        bleibt stehen, ohne ``punkt`` die Mitte der Ansicht."""
        if self.ergebnis is None:
            return
        aktuell = self._zoomfaktor()
        stufen = ZOOM_STUFEN
        if richtung > 0:
            neu = next((z for z in stufen if z > aktuell), stufen[-1])
        else:
            neu = next((z for z in reversed(stufen) if z < aktuell), stufen[0])
        self._zoom_setzen(str(neu), punkt)

    def _zoom_setzen(self, wert: str, punkt: tuple | None = None) -> None:
        anker = self._anker(punkt)
        self.zoom.set(wert)
        if hasattr(self, "zoom_wahl"):
            self.zoom_wahl.set(self._zoom_name(wert))
        self._vorschau_zeichnen(anker)

    def _zoom_name(self, wert: str) -> str:
        return self.t("einpassen") if wert == "fit" else f"{wert}×"

    def _anker(self, punkt: tuple | None = None) -> tuple[float, float, float, float] | None:
        """Fensterpunkt und die Bildstelle darunter (als Anteil des Bildes), die nach
        dem Neuzeichnen wieder übereinanderliegen sollen."""
        lage = self._lage
        if lage is None or not hasattr(self, "ansichten"):
            return None
        if punkt is None:
            ansicht = self.ansichten["ergebnis"]
            punkt = (ansicht, ansicht.winfo_width() / 2, ansicht.winfo_height() / 2)
        quelle, wx, wy = punkt
        gw, gh = lage["groesse"]
        fx = (quelle.canvasx(wx) - lage["x"]) / gw
        fy = (quelle.canvasy(wy) - lage["y"]) / gh
        return wx, wy, min(max(fx, 0.0), 1.0), min(max(fy, 0.0), 1.0)

    def _ansicht_ruecken(self, anker: tuple[float, float, float, float] | None) -> None:
        lage = self._lage
        if anker is None or lage is None:
            return
        wx, wy, fx, fy = anker
        ansicht = self.ansichten["ergebnis"]
        gw, gh = lage["groesse"]
        links = lage["x"] + fx * gw - wx
        oben = lage["y"] + fy * gh - wy
        ansicht.xview_moveto(max(0.0, links) / max(ansicht.winfo_width(), gw))
        ansicht.yview_moveto(max(0.0, oben) / max(ansicht.winfo_height(), gh))
        self._gleichlauf(ansicht)

    def _doppelklick(self, ansicht: tk.Canvas, e) -> None:
        if self._am_trenner(ansicht, e):
            self._trenner = 0.5
            self._trenner_zeichnen()
            return
        if self.ergebnis is None:
            return
        if self.zoom.get() != "fit":
            ziel = "fit"
        else:
            mindestens = max(2 * self._zoomfaktor(), DETAIL_ZOOM)
            ziel = str(next((z for z in ZOOM_STUFEN if z >= mindestens), ZOOM_STUFEN[-1]))
        self._zoom_setzen(ziel, (ansicht, e.x, e.y))

    def _zoomfaktor(self) -> int:
        if self.zoom.get() != "fit":
            return int(self.zoom.get())
        ansicht = self.ansichten["ergebnis"]
        h, w = self.ergebnis.bild.shape[:2]
        return passender_zoom((w, h), (ansicht.winfo_width() - 8, ansicht.winfo_height() - 8))

    def _vorschau_spaeter(self) -> None:
        # Beim Ziehen am Fensterrand kommen viele Configure-Ereignisse.
        if getattr(self, "_vorschau_id", None) is not None:
            self.root.after_cancel(self._vorschau_id)
        self._vorschau_id = self.root.after(80, self._vorschau_zeichnen)

    def _vorschau_zeichnen(self, anker: tuple | None = None) -> None:
        """Zeichnet beide Flächen neu. Die Stelle in der Mitte der Ansicht (oder
        ``anker``) bleibt dabei stehen – nach einem neuen Ergebnis, einer neuen
        Fenstergröße oder einem Zoom muss man nicht neu suchen."""
        self._vorschau_id = None
        if not hasattr(self, "ansichten"):
            return
        if anker is None:
            anker = self._anker()
        f = self.farben
        self._lage = None
        for ansicht in self.ansichten.values():
            ansicht.delete("all")
            ansicht.xview_moveto(0)
            ansicht.yview_moveto(0)
        ueberblenden = self.ansicht.get() == "ueberblenden"
        if self._liste_fuer is not self.ergebnis:
            self._farbliste_zeichnen()
        hinweise = []
        if self.vorlage is None:
            ansicht = self.ansichten["ergebnis" if ueberblenden else "original"]
            ansicht.create_text(
                max(ansicht.winfo_width(), 200) // 2,
                max(ansicht.winfo_height(), 200) // 2,
                text=self.t(
                    "leer_hinweis_ohne_ablage" if self._ablage_gescheitert else "leer_hinweis"
                ),
                fill=f["VIEWER_TEXT"],
                font=FONT,
                justify="center",
            )
        elif self.ergebnis is None:
            ansicht = self.ansichten["ergebnis"]
            vh, vw = self.vorlage.shape[:2]
            fw, fh = max(ansicht.winfo_width() - 8, 1), max(ansicht.winfo_height() - 8, 1)
            massstab = min(fw / vw, fh / vh)
            groesse = (max(1, round(vw * massstab)), max(1, round(vh * massstab)))
            foto = self._foto("original", self._vorschau_quelle, groesse, Image.Resampling.LANCZOS)
            ziel = self.ansichten["ergebnis" if ueberblenden else "original"]
            x, y = self._ursprung(ziel, groesse)
            ziel.create_image(x, y, image=foto, anchor="nw")
            self._rollbereich(ziel, groesse)
        else:
            hinweise += self._ergebnis_zeichnen(ueberblenden)
            self._ansicht_ruecken(anker)
            if ueberblenden:
                # Die Trennlinie hängt am sichtbaren Ausschnitt, also erst nach dem Rücken.
                self._trenner_zeichnen()
        self.zoom_hinweis.configure(text=" · ".join(hinweise))
        self._pipette_zeigen()

    def _ergebnis_zeichnen(self, ueberblenden: bool) -> list[str]:
        hinweise = []
        gewaehlt = self._zoomfaktor()
        h, w = self.ergebnis.bild.shape[:2]
        faktor = min(gewaehlt, vorschau_faktor_grenze(w, h))
        if faktor < gewaehlt:
            hinweise.append(self.t("zoom_begrenzt", faktor=faktor))
        groesse = (w * faktor, h * faktor)
        raster = self.ergebnis.raster
        spalten, zeilen = (raster.spalten, raster.zeilen) if raster is not None else (w, h)
        # Ein erweiterter Umriss macht das Ergebnis je Seite 1 px größer; das Original
        # liegt dann um diesen Rand versetzt, damit beide Zelle für Zelle übereinander passen.
        rand = ((w - spalten) // 2, (h - zeilen) // 2)
        ergebnis_foto = self._foto(
            "ergebnis", self.ergebnis.bild, groesse, Image.Resampling.NEAREST
        )
        original_foto = self._foto(
            "original",
            self._vorschau_quelle,
            (spalten * faktor, zeilen * faktor),
            Image.Resampling.LANCZOS,
        )
        ansicht = self.ansichten["ergebnis"]
        x, y = self._ursprung(ansicht, groesse)
        self._lage = {
            "faktor": faktor,
            "x": x,
            "y": y,
            "breite": w,
            "hoehe": h,
            "groesse": groesse,
            "original": (x + rand[0] * faktor, y + rand[1] * faktor, spalten, zeilen),
        }
        ox, oy = self._lage["original"][:2]
        self._rollbereich(ansicht, groesse)
        if ueberblenden:
            ansicht.create_image(ox, oy, image=original_foto, anchor="nw")
        else:
            ansicht.create_image(x, y, image=ergebnis_foto, anchor="nw")
            links = self.ansichten["original"]
            links.create_image(ox, oy, image=original_foto, anchor="nw")
            self._rollbereich(links, groesse)
        if self.rasterlinien.get() and faktor < RASTER_MIN_PX:
            hinweise.append(self.t("raster_ab", zoom=RASTER_MIN_PX))
        if not ueberblenden:
            self._rasterlinien_zeichnen()
        return hinweise

    def _foto(self, name: str, bild: np.ndarray, groesse, verfahren) -> ImageTk.PhotoImage:
        schluessel = (name, groesse, self.thema)
        foto = self._fotos.get(name)
        if foto is None or getattr(foto, "pixelkorn_schluessel", None) != schluessel:
            gross = Image.fromarray(bild, "RGBA").resize(groesse, verfahren)
            foto = ImageTk.PhotoImage(
                Image.fromarray(auf_schachbrett(np.asarray(gross)), "RGB"), master=self.root
            )
            foto.pixelkorn_schluessel = schluessel
            self._fotos[name] = foto
        return foto

    @staticmethod
    def _ursprung(ansicht: tk.Canvas, groesse) -> tuple[int, int]:
        return (
            max((ansicht.winfo_width() - groesse[0]) // 2, 0),
            max((ansicht.winfo_height() - groesse[1]) // 2, 0),
        )

    @staticmethod
    def _rollbereich(ansicht: tk.Canvas, groesse) -> None:
        breite, hoehe = ansicht.winfo_width(), ansicht.winfo_height()
        ansicht.configure(scrollregion=(0, 0, max(breite, groesse[0]), max(hoehe, groesse[1])))

    # ------------------------------------------------------------- Trennlinie
    def _sichtbar(self) -> tuple[float, float]:
        """Linker und rechter Rand des sichtbaren Bildteils in Leinwandkoordinaten."""
        lage = self._lage
        ansicht = self.ansichten["ergebnis"]
        bild_links, bild_rechts = lage["x"], lage["x"] + lage["groesse"][0]
        links = max(ansicht.canvasx(0), bild_links)
        rechts = min(ansicht.canvasx(ansicht.winfo_width()), bild_rechts)
        return (links, rechts) if rechts > links else (bild_links, bild_rechts)

    def _trenner_x(self) -> int:
        """Lage der Trennlinie: Anteil des sichtbaren Bildteils. Passt das Bild ganz
        hinein, ist 0,5 seine Mitte, sonst die Mitte der Ansicht."""
        links, rechts = self._sichtbar()
        return round(links + self._trenner * (rechts - links))

    def _griff_y(self) -> float:
        """Der Griff sitzt in der Mitte des sichtbaren Teils der Linie."""
        lage = self._lage
        ansicht = self.ansichten["ergebnis"]
        r = self._px(TRENNER_GRIFF_PX)
        oben, unten = lage["y"], lage["y"] + lage["groesse"][1]
        mitte = ansicht.canvasy(ansicht.winfo_height() / 2)
        if unten - oben <= 2 * r:
            return (oben + unten) / 2
        return min(max(mitte, oben + r), unten - r)

    def _am_trenner(self, ansicht: tk.Canvas, e) -> bool:
        if (
            self.ansicht.get() != "ueberblenden"
            or self._lage is None
            or ansicht is not self.ansichten["ergebnis"]
        ):
            return False
        dx = ansicht.canvasx(e.x) - self._trenner_x()
        dy = ansicht.canvasy(e.y) - self._griff_y()
        r = self._px(TRENNER_GRIFF_PX)
        return abs(dx) <= self._px(TRENNER_FANG_PX) or dx * dx + dy * dy <= r * r

    def _trenner_zeichnen(self) -> None:
        """Rechts der Linie das Ergebnis über dem Original, links das Original."""
        lage = self._lage
        ansicht = self.ansichten["ergebnis"]
        ansicht.delete("trenner")
        breite, hoehe = lage["groesse"]
        x0 = self._trenner_x() - lage["x"]
        if x0 < breite:
            # Tk kopiert den Bildausschnitt selbst – schnell genug zum Ziehen,
            # anders als ein neues Bild aus NumPy bei jeder Bewegung.
            rechts = tk.PhotoImage(master=self.root)
            self.root.tk.call(
                str(rechts), "copy", str(self._fotos["ergebnis"]), "-from", x0, 0, breite, hoehe
            )
            self._fotos["ergebnis_rechts"] = rechts
            ansicht.create_image(
                lage["x"] + x0, lage["y"], image=rechts, anchor="nw", tags="trenner"
            )
        self._rasterlinien_zeichnen()
        f = self.farben
        xt = lage["x"] + x0
        y0, y1 = lage["y"], lage["y"] + hoehe
        # Heller Rand unter der Akzentlinie: auf dunklen wie hellen Bildern sichtbar.
        ansicht.create_line(xt, y0, xt, y1, fill="#ffffff", width=self._px(5), tags="trenner")
        ansicht.create_line(
            xt, y0, xt, y1, fill=f["ACCENT"], width=self._px(3), tags=("trenner", "trennlinie")
        )
        # Griff wie in Silberkorn: Kreis mit zwei Pfeilen – auch am Bildrand gut zu finden.
        r = self._px(TRENNER_GRIFF_PX)
        yg = self._griff_y()
        # Rand als zweiter Kreis: Tk zeichnet breite Kreisränder mit Zacken.
        for halb, farbe in ((r + self._px(2), "#ffffff"), (r, f["ACCENT"])):
            ansicht.create_oval(
                xt - halb,
                yg - halb,
                xt + halb,
                yg + halb,
                fill=farbe,
                outline="",
                tags=("trenner", "griff"),
            )
        spitze, tiefe, halb = r * 0.75, r * 0.3, r * 0.35
        for richtung in (-1, 1):
            ansicht.create_polygon(
                xt + richtung * spitze,
                yg,
                xt + richtung * tiefe,
                yg - halb,
                xt + richtung * tiefe,
                yg + halb,
                fill="#ffffff",
                outline="",
                tags=("trenner", "griff"),
            )

    def _trenner_auf(self, x: float) -> None:
        links, rechts = self._sichtbar()
        self._trenner = min(max((x - links) / max(rechts - links, 1), 0.0), 1.0)
        self._trenner_zeichnen()

    # ------------------------------------------------------------- Rasterlinien
    def _rasterlinien_zeichnen(self) -> None:
        for ansicht in self.ansichten.values():
            ansicht.delete("raster")
        lage = self._lage
        if lage is None or not self.rasterlinien.get() or lage["faktor"] < RASTER_MIN_PX:
            return
        faktor, x, y = lage["faktor"], lage["x"], lage["y"]
        breite, hoehe = lage["groesse"]
        ergebnis_x = linien(range(lage["breite"] + 1), faktor, x)
        ergebnis_y = linien(range(lage["hoehe"] + 1), faktor, y)
        ox, oy, spalten, zeilen = lage["original"]
        raster = self.ergebnis.raster
        if raster is not None:
            vh, vw = self.vorlage.shape[:2]
            original_x = linien(raster.kanten_x, spalten * faktor / vw, ox)
            original_y = linien(raster.kanten_y, zeilen * faktor / vh, oy)
        else:
            original_x, original_y = ergebnis_x, ergebnis_y
        o_rechts, o_unten = ox + spalten * faktor, oy + zeilen * faktor
        if self.ansicht.get() == "ueberblenden":
            trenner = self._trenner_x()
            leinwand = self.ansichten["ergebnis"]
            self._linien_setzen(
                leinwand, original_x, original_y, ox, min(trenner, o_rechts), oy, o_unten
            )
            self._linien_setzen(leinwand, ergebnis_x, ergebnis_y, trenner, x + breite, y, y + hoehe)
        else:
            self._linien_setzen(
                self.ansichten["original"], original_x, original_y, ox, o_rechts, oy, o_unten
            )
            self._linien_setzen(
                self.ansichten["ergebnis"], ergebnis_x, ergebnis_y, x, x + breite, y, y + hoehe
            )

    @staticmethod
    def _linien_setzen(ansicht, xs, ys, links, rechts, oben, unten) -> None:
        if rechts <= links:
            return
        for lx in xs:
            if links <= lx <= rechts:
                ansicht.create_line(lx, oben, lx, unten, fill=RASTER_FARBE, tags="raster")
        for ly in ys:
            ansicht.create_line(links, ly, rechts, ly, fill=RASTER_FARBE, tags="raster")

    # ------------------------------------------------------------- Maus in der Vorschau
    def _druecken(self, ansicht: tk.Canvas, e) -> None:
        greift = self._am_trenner(ansicht, e)
        if not greift:
            ansicht.scan_mark(e.x, e.y)
        self._ziehen = {
            "art": "trenner" if greift else "schieben",
            "start": (e.x, e.y),
            "bewegt": False,
        }

    def _ziehen_bewegen(self, ansicht: tk.Canvas, e) -> None:
        z = self._ziehen
        if not z:
            return
        sx, sy = z["start"]
        if abs(e.x - sx) > KLICK_TOLERANZ_PX or abs(e.y - sy) > KLICK_TOLERANZ_PX:
            z["bewegt"] = True
        if not z["bewegt"]:
            return
        if z["art"] == "trenner":
            if self._lage is not None:
                self._trenner_auf(ansicht.canvasx(e.x))
        else:
            ansicht.scan_dragto(e.x, e.y, gain=1)
            self._gleichlauf(ansicht)
            if self.ansicht.get() == "ueberblenden" and self._lage is not None:
                self._trenner_zeichnen()
        self._zeiger(ansicht, e)

    def _loslassen(self, ansicht: tk.Canvas, e) -> None:
        z, self._ziehen = self._ziehen, {}
        # Ein Klick auf die Trennlinie greift sie nur; er hält keine Farbe fest.
        if z and not z["bewegt"] and z["art"] == "schieben":
            self._festhalten(self._pixel_bei(ansicht, e))

    def _gleichlauf(self, quelle: tk.Canvas) -> None:
        """Nebeneinander zeigen beide Flächen dieselbe Stelle."""
        if self.ansicht.get() != "nebeneinander":
            return
        for ansicht in self.ansichten.values():
            if ansicht is not quelle:
                ansicht.xview_moveto(quelle.xview()[0])
                ansicht.yview_moveto(quelle.yview()[0])

    def _pixel_bei(self, ansicht: tk.Canvas, e) -> tuple[int, int] | None:
        lage = self._lage
        if lage is None:
            return None
        return pixel_unter(
            ansicht.canvasx(e.x),
            ansicht.canvasy(e.y),
            (lage["x"], lage["y"]),
            lage["faktor"],
            lage["breite"],
            lage["hoehe"],
        )

    def _zeiger(self, ansicht: tk.Canvas, e) -> None:
        if self.ansicht.get() == "ueberblenden" and self._lage is not None:
            nah = self._am_trenner(ansicht, e)
            ansicht.configure(cursor="sb_h_double_arrow" if nah else "")
        self._pipette_zeigen(self._pixel_bei(ansicht, e))

    def _zeiger_weg(self, ansicht: tk.Canvas) -> None:
        ansicht.configure(cursor="")
        self._pipette_zeigen()

    # ------------------------------------------------------------- Pipette
    def _farb_text(self, rgb: tuple[int, int, int]) -> str:
        gesamt = sum(self._anteile.values())
        return self.t(
            "pipette_farbe",
            hex=hex_farbe(rgb),
            r=rgb[0],
            g=rgb[1],
            b=rgb[2],
            anteil=anteil_text(self._anteile.get(rgb, 0), gesamt, self.sprache),
        )

    def _pipette_zeigen(self, pos: tuple[int, int] | None = None) -> None:
        if not hasattr(self, "pipette_info") or not self.pipette_info.winfo_exists():
            return
        if self.ergebnis is None:
            inhalt = ""
        elif pos is not None:
            px = self.ergebnis.bild[pos[1], pos[0]]
            farbe = (
                self.t("pipette_durchsichtig")
                if px[3] == 0
                else self._farb_text((int(px[0]), int(px[1]), int(px[2])))
            )
            inhalt = f"{self.t('pipette_pos', x=pos[0], y=pos[1])} · {farbe}"
        elif self._festgehalten is not None:
            inhalt = self.t("pipette_fest", inhalt=self._farb_text(self._festgehalten))
        else:
            inhalt = self.t("pipette_hinweis")
        self.pipette_info.configure(text=inhalt)

    def _festhalten(self, pos: tuple[int, int] | None) -> None:
        rgb = None
        if pos is not None and self.ergebnis is not None:
            px = self.ergebnis.bild[pos[1], pos[0]]
            if px[3] > 0:
                rgb = (int(px[0]), int(px[1]), int(px[2]))
        self._festgehalten = rgb
        self._farbliste_zeichnen()
        self._pipette_zeigen()

    # ------------------------------------------------------------- Farbliste
    def _farbliste_zeichnen(self) -> None:
        if not hasattr(self, "farbliste") or not self.farbliste.winfo_exists():
            return
        f = self.farben
        liste = self.farbliste
        liste.delete("all")
        neu = self._liste_fuer is not self.ergebnis
        self._liste_fuer = self.ergebnis
        eintraege = self.ergebnis.haeufigkeit if self.ergebnis is not None else []
        self._anteile = dict(eintraege)
        if self._festgehalten not in self._anteile:
            self._festgehalten = None
        gesamt = sum(self._anteile.values())
        self.farbliste_titel.configure(
            text=self.t("farbliste_titel", anzahl=len(eintraege))
            if eintraege
            else self.t("farbliste")
        )
        zeile = self._px(FARBLISTE_ZEILE_PX)
        breite = max(liste.winfo_width(), self._px(FARBLISTE_BREITE_PX))
        markiert = None
        for i, (rgb, anzahl) in enumerate(eintraege):
            y = i * zeile
            schrift = f["TEXT"]
            if rgb == self._festgehalten:
                markiert = i
                schrift = f["ON_ACCENT"]
                liste.create_rectangle(
                    0, y, breite, y + zeile, fill=f["ACCENT"], outline="", tags="markierung"
                )
            feld = zeile - 8
            liste.create_rectangle(
                6,
                y + 4,
                6 + feld,
                y + 4 + feld,
                fill=hex_farbe(rgb),
                outline=f["BORDER"],
                tags="feld",
            )
            liste.create_text(
                12 + feld,
                y + zeile // 2,
                text=hex_farbe(rgb),
                anchor="w",
                font=FONT_MONO,
                fill=schrift,
            )
            liste.create_text(
                breite - 8,
                y + zeile // 2,
                text=f"{anteil_text(anzahl, gesamt, self.sprache)} %",
                anchor="e",
                font=FONT_SMALL,
                fill=schrift,
            )
        hoehe = len(eintraege) * zeile
        liste.configure(scrollregion=(0, 0, breite, hoehe))
        if neu:
            liste.yview_moveto(0)
        elif markiert is not None and hoehe:
            sichtbar = liste.winfo_height()
            oben, unten = liste.canvasy(0), liste.canvasy(sichtbar)
            y = markiert * zeile
            if y < oben or y + zeile > unten:
                liste.yview_moveto(max(0, y - sichtbar // 2) / hoehe)

    def _farbliste_breite(self, e) -> None:
        # Nur die Breite verschiebt Inhalte; beim Ziehen am Fensterrand ändert sich
        # meist nur die Höhe, und 256 Zeilen neu zu zeichnen kostet dann umsonst.
        if e.width != getattr(self, "_liste_breite", None):
            self._liste_breite = e.width
            self._farbliste_zeichnen()

    def _farbliste_klick(self, e) -> None:
        eintraege = self.ergebnis.haeufigkeit if self.ergebnis is not None else []
        i = int(self.farbliste.canvasy(e.y) // self._px(FARBLISTE_ZEILE_PX))
        if 0 <= i < len(eintraege):
            rgb = eintraege[i][0]
            self._festgehalten = None if rgb == self._festgehalten else rgb
            self._farbliste_zeichnen()
            self._pipette_zeigen()

    # ------------------------------------------------------------- Speichern
    def _speichern_im_hintergrund(self, arbeit: Callable[[], Path]) -> None:
        def ziel():
            try:
                self._ereignisse.put(("gespeichert", arbeit()))
            except Exception as fehler:  # noqa: BLE001 – fehler_zeigen protokolliert Unerwartetes
                self._ereignisse.put(("fehler", fehler))

        self._status_setzen("rechnet", self.t("status_rechnet"))
        faden = threading.Thread(target=ziel, daemon=True)
        self._speicherfaeden = [t for t in self._speicherfaeden if t.is_alive()] + [faden]
        faden.start()

    def _vorschlag(self, endung: str) -> Path:
        ordner = Path(self.config.get("ordner") or Path.home())
        stamm = Path(self.vorlage_name).stem if self.vorlage_name else "pixelkorn"
        return freier_name(ordner / f"{stamm}_pixelkorn{endung}")

    def bild_speichern(self) -> None:
        if self.ergebnis is None:
            self.fehler_zeigen(
                pk.PixelkornFehler(
                    text("de", "fehler_kein_ergebnis"), text("en", "fehler_kein_ergebnis")
                )
            )
            return
        try:
            faktor = _ganzzahl(self.werte(), "skalieren", 1, 64, "skalieren")
        except pk.PixelkornFehler as fehler:
            self.fehler_zeigen(fehler)
            return
        vorschlag = self._vorschlag(".png")
        pfad = filedialog.asksaveasfilename(
            parent=self.root,
            initialdir=str(vorschlag.parent),
            initialfile=vorschlag.name,
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
        )
        if not pfad:
            return
        bild = self.ergebnis.bild
        indiziert = bool(self.vars["indiziert"].get())

        def arbeit() -> Path:
            pk.png_speichern(pk.vergroessern(bild, faktor), pfad, indiziert)
            return Path(pfad)

        self._speichern_im_hintergrund(arbeit)

    def palette_speichern(self) -> None:
        if self.ergebnis is None:
            self.fehler_zeigen(
                pk.PixelkornFehler(
                    text("de", "fehler_kein_ergebnis"), text("en", "fehler_kein_ergebnis")
                )
            )
            return
        vorschlag = self._vorschlag(".gpl")
        muster = [(e.lstrip(".").upper(), f"*{e}") for e in pk.PALETTENFORMATE]
        pfad = filedialog.asksaveasfilename(
            parent=self.root,
            initialdir=str(vorschlag.parent),
            initialfile=vorschlag.name,
            defaultextension=".gpl",
            filetypes=muster,
        )
        if not pfad:
            return
        namen = (
            self.palette.namen
            if self.palette and self.vars["farben_modus"].get() == "palette"
            else []
        )
        palette = pk.Palette(self.ergebnis.palette, namen, Path(self.vorlage_name).stem)

        def arbeit() -> Path:
            pk.palette_speichern(palette, pfad)
            return Path(pfad)

        self._speichern_im_hintergrund(arbeit)

    # ------------------------------------------------------------- Ende
    def schliessen(self) -> None:
        # Ein laufendes Speichern darf das Schließen nicht still abbrechen.
        for faden in self._speicherfaeden:
            faden.join(SPEICHERN_WARTEN_S)
            if faden.is_alive():
                log.error("Speichern beim Schließen nicht beendet")
        self._geschlossen = True
        self.config.update(
            sprache=self.sprache,
            thema=self.thema,
            werte=self.werte(),
            geometrie=self.root.geometry(),
            ansicht=self.ansicht.get(),
            rasterlinien=self.rasterlinien.get(),
            farbliste=self.farbliste_zeigen.get(),
        )
        config_speichern(self.config)
        if self.ablage is not None:
            self.ablage.loesen()
        self.root.destroy()


def main() -> None:
    protokoll_einrichten()
    if sys.platform == "win32":
        import ctypes

        # Scharfe Schrift auf hochauflösenden Bildschirmen statt hochskalierter Unschärfe.
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

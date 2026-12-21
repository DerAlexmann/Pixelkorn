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
import copy
import dataclasses
import hashlib
import json
import locale
import logging
import math
import os
import queue
import re
import struct
import sys
import tempfile
import threading
import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import colorchooser, filedialog, ttk

import numpy as np
from PIL import Image, ImageDraw, ImageGrab, ImageTk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pixelkern as pk  # noqa: E402

APP_NAME = pk.APP_NAME
APP_VERSION = pk.APP_VERSION
CONFIG_NAME = "pixelkorn.json"
SYMBOL_NAME = "pixelkorn.ico"
# Die Einstellungen sind wenige Kilobyte; mehr ist keine echte Einstellungsdatei.
MAX_CONFIG = 1024 * 1024
LOG_NAME = "pixelkorn_fehler.log"

# Nach der letzten Reglerbewegung so lange warten, bevor gerechnet wird.
ENTPRELLUNG_MS = 300
# Einstellungs-Verlauf: so viele Schritte, und so lange Ruhe macht aus Änderungen einen.
VERLAUF_MAX = 200
VERLAUF_RUHE_MS = 400
# Betreffen nur das Speichern, nicht das Ergebnis.
# Nur hier hält eine gedrückte Maustaste den Schritt auf: Ziehen am Regler, Halten am
# Pfeil des Zahlfelds. Andere Elemente melden ihr Loslassen nicht immer.
ZIEHENDE_KLASSEN = ("TScale", "Scale", "TSpinbox", "Spinbox")
NUR_SPEICHERN = ("skalieren", "indiziert", "bildschirm")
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
# Zellgrenzen schwarz unter weiß: auf jeder Pixelfarbe zu sehen.
ZELL_LINIE = ("#000000", "#ffffff")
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
# Hold-and-Modify ergibt tausende Farben; mehr Zeilen zeichnet die Liste nicht.
FARBLISTE_MAX = 256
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
        roh = pk.begrenzt_lesen(datei, MAX_CONFIG)
        if roh is None:
            raise ValueError(f"größer als {MAX_CONFIG} Bytes")
        daten = json.loads(roh.decode("utf-8"))
    # RecursionError: tief verschachteltes JSON darf den Start nicht verhindern.
    except (OSError, ValueError, RecursionError) as fehler:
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
    "stapel": ("Stapel …", "Batch …"),
    "tipp_stapel": (
        "Wandelt viele Bilder auf einmal mit den aktuellen Einstellungen um.",
        "Converts many images at once with the current settings.",
    ),
    "st_titel": ("Stapel", "Batch"),
    "st_dateien": ("Bilder", "Images"),
    "st_leer": (
        "Noch keine Bilder – „Hinzufügen …“ wählen oder Bilder auf dieses Fenster ziehen.",
        "No images yet – choose “Add …” or drag images onto this window.",
    ),
    "st_leer_ohne_ablage": (
        "Noch keine Bilder – „Hinzufügen …“ wählen.",
        "No images yet – choose “Add …”.",
    ),
    "st_anzahl": ("{anzahl} Bilder", "{anzahl} images"),
    "st_hinzufuegen": ("Hinzufügen …", "Add …"),
    "tipp_st_hinzufuegen": (
        "Bilder für den Stapel auswählen; mehrere auf einmal gehen.",
        "Select images for the batch; several at once are possible.",
    ),
    "st_entfernen": ("Entfernen", "Remove"),
    "tipp_st_entfernen": (
        "Nimmt die markierten Bilder aus dem Stapel; die Dateien bleiben.",
        "Takes the selected images out of the batch; the files stay.",
    ),
    "st_leeren": ("Alle entfernen", "Remove all"),
    "tipp_st_leeren": (
        "Leert die Liste; die Dateien bleiben.",
        "Clears the list; the files stay.",
    ),
    "st_ordner": ("Zielordner", "Target folder"),
    "st_ordner_waehlen": ("Wählen …", "Choose …"),
    "tipp_st_ordner_waehlen": (
        "Ordner, in den die Ergebnisse kommen.",
        "Folder the results go into.",
    ),
    "st_gemeinsam": ("Gemeinsame Palette", "Shared palette"),
    "tipp_st_gemeinsam": (
        "Rechnet eine Palette über alle Bilder, damit sie dieselben Farben bekommen. "
        "Nur mit freier Farbanzahl ohne Systemprofil.",
        "Computes one palette across all images so they get the same colours. "
        "Only with a free colour count and no system profile.",
    ),
    "st_ausgabe": ("Speichern als", "Save as"),
    "st_einzeln": ("Einzelbilder", "Single images"),
    "st_beides": ("Einzelbilder und Sprite-Sheet", "Single images and sprite sheet"),
    "st_nur_sheet": ("Nur Sprite-Sheet", "Sprite sheet only"),
    "tipp_st_ausgabe": (
        "Das Sprite-Sheet legt alle Ergebnisse in ein Bild und schreibt die Koordinaten "
        "als JSON-Datei daneben.",
        "The sprite sheet puts all results into one image and writes the coordinates "
        "next to it as a JSON file.",
    ),
    "st_spalten": ("Spalten", "Columns"),
    "tipp_st_spalten": (
        "Wie viele Bilder nebeneinander im Sprite-Sheet stehen.",
        "How many images sit side by side in the sprite sheet.",
    ),
    "st_abstand": ("Abstand (px)", "Spacing (px)"),
    "tipp_st_abstand": (
        "Durchsichtiger Abstand zwischen den Bildern im Sprite-Sheet.",
        "Transparent spacing between the images in the sprite sheet.",
    ),
    "st_hinweis": (
        "Es gelten die aktuellen Einstellungen, ohne Zuschnitt. Vorhandene Dateien bleiben "
        "stehen, belegte Namen bekommen eine Nummer.",
        "The current settings apply, without the crop. Existing files stay, "
        "taken names get a number.",
    ),
    "st_starten": ("Starten", "Start"),
    "st_abbrechen": ("Abbrechen", "Cancel"),
    "st_schliessen": ("Schließen", "Close"),
    "st_palette_laeuft": (
        "Gemeinsame Palette: Bild {nr} von {gesamt} …",
        "Shared palette: image {nr} of {gesamt} …",
    ),
    "st_laeuft": ("Bild {nr} von {gesamt} …", "Image {nr} of {gesamt} …"),
    "st_sheet_laeuft": ("Sprite-Sheet …", "Sprite sheet …"),
    "st_bricht_ab": (
        "Bricht nach dem laufenden Bild ab …",
        "Stopping after the current image …",
    ),
    "st_fertig": (
        "Fertig: {gespeichert} gespeichert, {fehler} gescheitert.",
        "Done: {gespeichert} saved, {fehler} failed.",
    ),
    "st_abgebrochen": (
        "Abgebrochen: {gespeichert} gespeichert, {fehler} gescheitert, der Rest nicht bearbeitet.",
        "Cancelled: {gespeichert} saved, {fehler} failed, the rest not processed.",
    ),
    "st_fehler_koordinaten": (
        "Sprite-Sheet {datei} gespeichert, die Koordinaten nicht: {grund}",
        "Sprite sheet {datei} saved, the coordinates not: {grund}",
    ),
    "frage_stapel_titel": ("Stapel abbrechen?", "Cancel batch?"),
    "frage_stapel": (
        "Der Stapel läuft noch. Abbrechen und schließen? Das laufende Bild wird noch fertig, "
        "schon Gespeichertes bleibt.",
        "The batch is still running. Cancel and close? The current image is finished, "
        "what is saved stays.",
    ),
    "antwort_stapel_abbrechen": ("Abbrechen und schließen", "Cancel and close"),
    "st_sheet_fertig": ("Sprite-Sheet: {datei}.", "Sprite sheet: {datei}."),
    "st_gescheitert": ("Gescheitert", "Failed"),
    "st_palette_name": ("Gemeinsame Palette", "Shared palette"),
    "st_fehler_keine": ("Bitte erst Bilder hinzufügen.", "Please add images first."),
    "st_fehler_ordner": (
        "Der Zielordner fehlt oder ist kein Ordner: {ordner}",
        "The target folder is missing or not a folder: {ordner}",
    ),
    "st_fehler_zu_viele": (
        "Höchstens {anzahl} Bilder je Stapel; {weg} wurden nicht aufgenommen.",
        "At most {anzahl} images per batch; {weg} were not added.",
    ),
    "st_fehler_keine_bilder": (
        "Keine Bilddatei dabei.",
        "No image file among them.",
    ),
    "st_fehler_gemeinsam": (
        "Die gemeinsame Palette geht nur mit freier Farbanzahl ohne Systemprofil.",
        "The shared palette needs a free colour count and no system profile.",
    ),
    "st_fehler_zahl": (
        "{feld}: bitte eine ganze Zahl von {unten} bis {oben}.",
        "{feld}: please a whole number from {unten} to {oben}.",
    ),
    "karte_voreinstellung": ("Voreinstellung", "Preset"),
    "vor_wahl": ("Gespeicherte Voreinstellungen", "Saved presets"),
    "tipp_vor_wahl": (
        "Setzt alle Regler auf die Werte der gewählten Voreinstellung. Ein Zuschnitt bleibt, "
        "wie er ist; Rückgängig nimmt das Anwenden zurück.",
        "Sets all controls to the values of the selected preset. A crop stays as it is; "
        "Undo reverts applying it.",
    ),
    "vor_speichern": ("Speichern …", "Save …"),
    "tipp_vor_speichern": (
        "Speichert die aktuellen Reglerwerte unter einem Namen im Ordner „voreinstellungen“. "
        "Die Kommandozeile liest die Datei mit --voreinstellung.",
        "Saves the current control values under a name in the “voreinstellungen” folder. "
        "The command line reads the file with --voreinstellung.",
    ),
    "vor_loeschen": ("Löschen …", "Delete …"),
    "tipp_vor_loeschen": (
        "Löscht die Datei der gewählten Voreinstellung nach einer Rückfrage.",
        "Deletes the file of the selected preset after a confirmation.",
    ),
    "vor_ohne": ("Noch keine Voreinstellung gespeichert.", "No preset saved yet."),
    "vor_angewendet": ("„{name}“ angewendet.", "“{name}” applied."),
    "vor_palette_fehlt": (
        "Die Palette der Voreinstellung ließ sich nicht laden und wird nicht übernommen ({grund}).",
        "The preset's palette could not be loaded and is not applied ({grund}).",
    ),
    "vor_gespeichert": ("„{name}“ gespeichert.", "“{name}” saved."),
    "vor_geloescht": ("„{name}“ gelöscht.", "“{name}” deleted."),
    "vor_speichern_titel": ("Voreinstellung speichern", "Save preset"),
    "vor_speichern_frage": ("Name der Voreinstellung:", "Name of the preset:"),
    "vor_antwort_speichern": ("Speichern", "Save"),
    "vor_ersetzen_titel": ("Voreinstellung ersetzen", "Replace preset"),
    "vor_ersetzen": (
        "Eine Voreinstellung „{name}“ gibt es schon. Ersetzen?",
        "A preset “{name}” already exists. Replace it?",
    ),
    "vor_antwort_ersetzen": ("Ersetzen", "Replace"),
    "vor_loeschen_titel": ("Voreinstellung löschen", "Delete preset"),
    "vor_loeschen_frage": (
        "„{name}“ löschen? Die Datei {datei} wird entfernt.",
        "Delete “{name}”? The file {datei} will be removed.",
    ),
    "vor_antwort_loeschen": ("Löschen", "Delete"),
    "vor_fehler_ordner": (
        "Der Ordner „{ordner}“ für Voreinstellungen ließ sich nicht lesen ({grund}).",
        "The folder “{ordner}” for presets could not be read ({grund}).",
    ),
    "vor_fehler_ordner_voll": (
        "Im Ordner „voreinstellungen“ liegen mehr als {anzahl} Einträge; nicht alle werden "
        "gelesen, und gespeichert wird erst, wenn es weniger sind.",
        "The “voreinstellungen” folder holds more than {anzahl} entries; not all are read, "
        "and nothing is saved until it holds fewer.",
    ),
    "vor_fehler_zu_viele": (
        "Es gibt schon {anzahl} Voreinstellungen; zum Speichern bitte eine löschen.",
        "There are already {anzahl} presets; please delete one to save.",
    ),
    "vor_fehler_name": ("Der Name der Voreinstellung fehlt.", "The preset name is missing."),
    "vor_fehler_palette": (
        "Voreinstellung „{name}“: Die Palette ließ sich nicht laden ({grund}).",
        "Preset “{name}”: the palette could not be loaded ({grund}).",
    ),
    "oeffnen": ("Öffnen …", "Open …"),
    "einfuegen": ("Einfügen", "Paste"),
    "keine_vorlage": ("Noch keine Vorlage geladen.", "No source loaded yet."),
    "vorlage_info": ("{name}\n{breite} × {hoehe} Pixel", "{name}\n{breite} × {hoehe} pixels"),
    "vorlage_info_zuschnitt": (
        "{name}\n{breite} × {hoehe} Pixel, zugeschnitten",
        "{name}\n{breite} × {hoehe} pixels, cropped",
    ),
    "zwischenablage": ("Zwischenablage", "Clipboard"),
    "karte_profil": ("Systemprofil", "System profile"),
    "profil_system": ("System", "System"),
    "profil_modus": ("Modus", "Mode"),
    "profil_keins": ("Keins – freie Wahl", "None – free choice"),
    "profil_unbekannt": ("{name} (nicht gefunden)", "{name} (not found)"),
    "profil_info": (
        "Pixelform {a} : {b} (Breite : Höhe eines Bildschirmpixels)",
        "Pixel shape {a} : {b} (width : height of a screen pixel)",
    ),
    "profil_modus_waehlen": (
        "Bitte einen Modus wählen – bis dahin rechnet Pixelkorn nicht.",
        "Please choose a mode – until then Pixelkorn does not compute.",
    ),
    "profil_ohne": (
        "Ohne Profil gelten Raster und Farben aus den Einstellungen darunter.",
        "Without a profile, the grid and colour settings below apply.",
    ),
    "farben_vom_profil": (
        "Die Farben kommen aus dem Systemprofil.",
        "The colours come from the system profile.",
    ),
    "raster_einpassen": ("Ins Systemprofil einpassen", "Fit to system profile"),
    "bildschirm": ("Pixelform des Systems", "System pixel shape"),
    "profil_eigen": ("{name} (eigen)", "{name} (custom)"),
    "profil_neu": ("Neues Profil …", "New profile …"),
    "profil_bearbeiten": ("Bearbeiten …", "Edit …"),
    "tipp_profil_neu": (
        "Legt ein eigenes Systemprofil an. Ist ein Profil gewählt, dient es als Vorlage.",
        "Creates a custom system profile. If a profile is selected, it serves as the template.",
    ),
    "tipp_profil_bearbeiten": (
        "Ändert das gewählte eigene Profil. Eingebaute Profile dienen über „Neues Profil …“ "
        "als Vorlage.",
        "Changes the selected custom profile. Built-in profiles serve as a template via "
        "“New profile …”.",
    ),
    "pd_titel_neu": ("Neues Systemprofil", "New system profile"),
    "pd_titel_bearbeiten": ("Systemprofil bearbeiten", "Edit system profile"),
    "pd_name": ("Name", "Name"),
    "pd_herkunft": ("Herkunft (optional)", "Source (optional)"),
    "pd_modi": ("Modi", "Modes"),
    "pd_modus_neu": ("Neu", "New"),
    "pd_modus_kopieren": ("Kopieren", "Copy"),
    "pd_modus_entfernen": ("Entfernen", "Remove"),
    "pd_modus_hoch": ("Hoch", "Up"),
    "pd_modus_runter": ("Runter", "Down"),
    "tipp_pd_modus_neu": (
        "Hängt einen leeren Modus hinten an.",
        "Appends an empty mode at the end.",
    ),
    "tipp_pd_modus_kopieren": (
        "Fügt eine Kopie des gewählten Modus dahinter ein.",
        "Inserts a copy of the selected mode after it.",
    ),
    "tipp_pd_modus_entfernen": (
        "Entfernt den gewählten Modus aus diesem Profil. Ein Profil braucht mindestens einen "
        "Modus; ganze Profile löscht „Profil löschen …“.",
        "Removes the selected mode from this profile. A profile needs at least one mode; "
        "“Delete profile …” deletes whole profiles.",
    ),
    "tipp_pd_modus_hoch": (
        "Rückt den gewählten Modus in der Liste nach oben.",
        "Moves the selected mode up the list.",
    ),
    "tipp_pd_modus_runter": (
        "Rückt den gewählten Modus in der Liste nach unten.",
        "Moves the selected mode down the list.",
    ),
    "pd_modus_ohne_name": ("Modus {nummer}", "Mode {nummer}"),
    "pd_modus_name": ("Name des Modus (optional)", "Mode name (optional)"),
    "pd_breite": ("Breite", "Width"),
    "pd_hoehe": ("Höhe", "Height"),
    "pd_pixelform": ("Pixelform (Breite : Höhe)", "Pixel shape (width : height)"),
    "pd_art": ("Farben", "Colours"),
    "pd_art_palette": ("Feste Farben", "Fixed colours"),
    "pd_art_farbraum": ("Auswahl aus einer Farbliste", "Chosen from a colour list"),
    "pd_art_bits": ("Farbtiefe je Kanal", "Colour depth per channel"),
    "pd_farben": (
        "Farben als #RRGGBB, getrennt durch Leerzeichen oder Zeilen",
        "Colours as #RRGGBB, separated by spaces or lines",
    ),
    "pd_aus_datei": ("Aus Datei …", "From file …"),
    "pd_aus_ergebnis": ("Aus Ergebnis", "From result"),
    "pd_bits": ("Bits Rot, Grün, Blau", "Bits red, green, blue"),
    "pd_gleichzeitig": ("Farben gleichzeitig", "Colours at once"),
    "pd_zellen": ("Farbgrenze je Zelle", "Colour limit per cell"),
    "pd_zelle": ("Zelle", "Cell"),
    "pd_zell_farben": ("Farben je Zelle", "Colours per cell"),
    "pd_zell_gemeinsam": ("davon für alle gemeinsam", "of which shared by all"),
    "pd_kacheln": ("Unterpaletten je Kachel", "Subpalettes per tile"),
    "pd_kachel": ("Kachel", "Tile"),
    "pd_kachel_unter": ("Unterpaletten", "Subpalettes"),
    "pd_kachel_farben": ("Farben je Unterpalette", "Colours per subpalette"),
    "pd_kachel_gesamt": ("ergibt {anzahl} Farben gleichzeitig", "gives {anzahl} colours at once"),
    "pd_kachel_offen": (
        "Farben gleichzeitig folgen aus den Feldern",
        "Colours at once follow from the fields",
    ),
    "pd_zell_gruppen": (
        "Die {anzahl} Farbgruppen aus der Profildatei bleiben erhalten; ändern lassen sie "
        "sich nur in der Datei. Ohne Farbgrenze je Zelle entfallen sie beim Speichern.",
        "The {anzahl} colour groups from the profile file are kept; they can only be "
        "changed in the file. Without the colour limit per cell they are dropped on saving.",
    ),
    "pd_ordner": ("Ordner öffnen", "Open folder"),
    "pd_speichern": ("Speichern", "Save"),
    "pd_loeschen": ("Profil löschen …", "Delete profile …"),
    "tipp_pd_loeschen": (
        "Löscht dieses eigene Profil samt seiner Datei im Ordner „profile“.",
        "Deletes this custom profile together with its file in the “profile” folder.",
    ),
    "pd_frage_loeschen_titel": ("Profil löschen?", "Delete profile?"),
    "pd_frage_loeschen": (
        "Das Profil „{name}“ und seine Datei „{datei}“ werden gelöscht. Das lässt sich "
        "nicht rückgängig machen.",
        "The profile “{name}” and its file “{datei}” are deleted. This cannot be undone.",
    ),
    "antwort_loeschen": ("Löschen", "Delete"),
    "pd_fehler_loeschen": ("Nicht gelöscht: {grund}", "Not deleted: {grund}"),
    "pd_fehler_eingebaut": (
        "Eingebaute Profile lassen sich nicht löschen.",
        "Built-in profiles cannot be deleted.",
    ),
    "pd_fehler_keine_datei": (
        "Zum Profil „{datei}“ gibt es keine Datei im Ordner „profile“.",
        "There is no file for the profile “{datei}” in the “profile” folder.",
    ),
    "pd_abgeleitet": (
        "Die Vorlage bildet aus den gewählten Farben weitere (wie Amiga EHB oder "
        "Hold-and-Modify) oder folgt der Hi-Res-Regel des Apple II. Das fasst keine "
        "Profildatei; die Kopie nutzt nur die Grundfarben, jeder Pixel darf jede davon haben.",
        "The template derives further colours from the chosen ones (like Amiga EHB or "
        "hold-and-modify) or follows the Apple II hi-res rule. No profile file can hold that; "
        "the copy uses the base colours only, and any pixel may take any of them.",
    ),
    "pd_kopie_name": ("{name} – Kopie", "{name} – copy"),
    "pd_fehler_name": ("Das Profil braucht einen Namen.", "The profile needs a name."),
    "pd_fehler_zahl": (
        "Modus {nummer}: „{feld}“ braucht eine ganze Zahl.",
        "Mode {nummer}: “{feld}” needs a whole number.",
    ),
    "pd_fehler_ordner": (
        "Der Ordner lässt sich nicht öffnen: {grund}",
        "The folder cannot be opened: {grund}",
    ),
    "pd_fehler_speichern": ("Nicht gespeichert: {grund}", "Not saved: {grund}"),
    "pd_fehler_intern": ("Unerwarteter Fehler: {grund}", "Unexpected error: {grund}"),
    "pd_fehler_ordner_voll": (
        "Im Ordner „profile“ liegen mehr als {anzahl} Einträge; gespeichert wird erst, "
        "wenn es weniger sind.",
        "The “profile” folder holds more than {anzahl} entries; nothing is saved until "
        "it holds fewer.",
    ),
    "pd_fehler_zu_viele": (
        "Es gibt schon {anzahl} eigene Profile; mehr lädt Pixelkorn nicht.",
        "There are already {anzahl} custom profiles; Pixelkorn loads no more.",
    ),
    "pd_fehler_nicht_geladen": (
        "Gespeichert als „{datei}“, aber nicht in die Liste geladen.",
        "Saved as “{datei}” but not loaded into the list.",
    ),
    "pd_frage_verwerfen_titel": ("Änderungen verwerfen?", "Discard changes?"),
    "pd_frage_verwerfen": (
        "Die Änderungen am Profil sind nicht gespeichert.",
        "The changes to the profile are not saved.",
    ),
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
    "karte_dithering": ("5  Dithering", "5  Dithering"),
    "dithering": ("Verfahren", "Method"),
    "dithering_aus": ("Aus", "Off"),
    "dithering_bayer2": ("Bayer 2 × 2", "Bayer 2 × 2"),
    "dithering_bayer4": ("Bayer 4 × 4", "Bayer 4 × 4"),
    "dithering_bayer8": ("Bayer 8 × 8", "Bayer 8 × 8"),
    "dithering_floyd-steinberg": ("Floyd-Steinberg", "Floyd-Steinberg"),
    "dithering_atkinson": ("Atkinson", "Atkinson"),
    "dither_staerke": ("Stärke", "Strength"),
    "karte_aufraeumen": ("6  Aufräumen", "6  Clean up"),
    "transparenz": ("Harte Transparenz ab Deckkraft", "Hard transparency from opacity"),
    "einzelpixel": ("Einzelpixel entfernen", "Remove single pixels"),
    "umriss": ("1-px-Umriss", "1 px outline"),
    "umriss_farbe": ("Farbe …", "Colour …"),
    "umriss_erweitern": ("Bild dafür um 1 px erweitern", "Grow image by 1 px for it"),
    "karte_sprite": ("7  Sprite", "7  Sprite"),
    "hintergrund": ("Hintergrund durchsichtig", "Transparent background"),
    "hintergrund_aus": ("Aus", "Off"),
    "hintergrund_farbe": ("Diese Farbe", "This colour"),
    "hintergrund_auto": ("Eckfarbe", "Corner colour"),
    "hintergrund_waehlen": ("Farbe …", "Colour …"),
    "hintergrund_fest": ("Festgehaltene", "Held colour"),
    "hintergrund_nur_rand": ("Nur vom Rand aus", "Only from the edge"),
    "auf_inhalt_rand": ("Auf Inhalt zuschneiden, Rand", "Crop to content, margin"),
    "hintergrund_kein_fest": (
        "Erst eine Farbe festhalten: Pipette oder Klick in die Farbliste.",
        "Hold a colour first: pipette or click in the colour list.",
    ),
    "karte_speichern": ("8  Speichern", "8  Save"),
    "skalieren": ("Vergrößern ×", "Scale ×"),
    "indiziert": ("Indiziertes PNG", "Indexed PNG"),
    "bild_speichern": ("Bild speichern …", "Save image …"),
    "karte_crt": ("9  CRT", "9  CRT"),
    "crt_karte_hinweis": (
        "Wirkt in der Vorschau, wenn „CRT“ über der Vorschau eingeschaltet ist. "
        "„Bild speichern“ bleibt unverändert Pixel-Art.",
        "Applies to the preview when “CRT” above the preview is ticked. "
        "“Save image” keeps saving plain pixel art.",
    ),
    "crt_scanlines": ("Scanlines", "Scanlines"),
    "crt_maske": ("Maske", "Mask"),
    "crt_maske_keine": ("keine", "none"),
    "crt_maske_streifen": ("Streifen", "Stripes"),
    "crt_maske_lochmaske": ("Lochmaske", "Shadow mask"),
    "crt_leuchten": ("Leuchten", "Glow"),
    "crt_speichern": ("CRT-Bild speichern …", "Save CRT image …"),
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
        "100 % lässt die Vorlage, wie sie ist. Bei kleinen Paletten wie NES oder C64 "
        "landen blasse Töne auf Grau; mehr Sättigung lenkt sie auf die bunten Farben.",
        "Makes colours stronger or paler; 0 % gives greyscale. 100 % leaves the source as it is. "
        "With small palettes such as NES or C64, pale shades end up grey; more saturation "
        "steers them to the colourful ones.",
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
    "tipp_dithering": (
        "Mischt Zwischentöne, die die Palette nicht hat, aus Mustern ihrer Farben. Bayer "
        "setzt ein gleichmäßiges Raster (2, 4 oder 8 Pixel groß), Floyd-Steinberg und "
        "Atkinson streuen die Pixel; Atkinson wirkt heller und kontrastreicher. "
        "„Einzelpixel entfernen“ glättet die Muster wieder. Beim Apple II Hi-Res "
        "geht nur Bayer.",
        "Mixes in-between shades the palette lacks from patterns of its colours. Bayer "
        "lays an even grid (2, 4 or 8 pixels large), Floyd-Steinberg and Atkinson scatter "
        "the pixels; Atkinson looks brighter and more contrasty. "
        "“Remove single pixels” smooths the patterns away again. Apple II hi-res "
        "only allows Bayer.",
    ),
    "tipp_dither_staerke": (
        "Wie stark gemischt wird (0 bis 100 %). Bei 0 % gibt es kein Muster.",
        "How strongly colours are mixed (0 to 100 %). At 0 % there is no pattern.",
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
    "tipp_hintergrund": (
        "Macht eine Farbe des Ergebnisses durchsichtig, etwa einen einfarbigen Hintergrund. "
        "„Diese Farbe“ nimmt die Ergebnisfarbe, die der gewählten am nächsten liegt; "
        "„Eckfarbe“ die häufigste Farbe der vier Ecken. Geschieht vor dem Umriss.",
        "Makes one colour of the result transparent, such as a plain background. "
        "“This colour” takes the result colour closest to the chosen one; "
        "“Corner colour” the most frequent colour of the four corners. Happens before "
        "the outline.",
    ),
    "tipp_hintergrund_waehlen": (
        "Farbe wählen, die durchsichtig werden soll.",
        "Choose the colour that becomes transparent.",
    ),
    "tipp_hintergrund_fest": (
        "Übernimmt die mit Pipette oder Farbliste festgehaltene Farbe.",
        "Takes the colour held with the pipette or the colour list.",
    ),
    "tipp_hintergrund_nur_rand": (
        "Nur Flächen dieser Farbe, die zusammenhängend den Bildrand berühren. Gleiche "
        "Farben im Motiv, etwa Augen, bleiben stehen.",
        "Only areas of this colour that touch the image edge without a gap. The same "
        "colour inside the motif, such as eyes, stays.",
    ),
    "tipp_auf_inhalt": (
        "Schneidet den durchsichtigen Rand weg; die Zahl gibt an, wie viele Pixel Rand "
        "stehen bleiben. Mit Zellen oder Kacheln wird auf deren Raster gerundet, bei HAM "
        "nur oben und unten geschnitten.",
        "Cuts away the transparent border; the number says how many pixels of margin stay. "
        "With cells or tiles it rounds to their grid; with HAM it cuts only top and bottom.",
    ),
    "tipp_auf_inhalt_rand": (
        "Pixel Rand, die nach dem Zuschneiden stehen bleiben (0 bis 16).",
        "Pixels of margin that stay after cropping (0 to 16).",
    ),
    "tipp_umriss_erweitern": (
        "Macht das Bild an jeder Seite 1 Pixel größer, damit der Umriss auch am Bildrand "
        "Platz hat. Mit Systemprofil wird das Bild dafür 2 Pixel kleiner eingepasst.",
        "Makes the image 1 pixel larger on each side so the outline also fits at the edge. "
        "With a system profile the image is fitted 2 pixels smaller for this.",
    ),
    "tipp_profil_system": (
        "Übernimmt Auflösung, Farben und Pixelform eines alten Computers oder einer Konsole. "
        "Eigene Profile legt „Neues Profil …“ an; sie stehen oben in der Liste.",
        "Takes the resolution, colours and pixel shape of an old computer or console. "
        "“New profile …” creates custom profiles; they are listed first.",
    ),
    "tipp_profil_modus": (
        "Der Bildschirmmodus des Systems: Auflösung und wie viele Farben gleichzeitig gehen.",
        "The system's screen mode: resolution and how many colours work at once.",
    ),
    "tipp_raster_einpassen": (
        "Macht das Ergebnis so groß, wie der Modus des Systemprofils es zulässt, und hält "
        "dabei das Seitenverhältnis auf dem Bildschirm.",
        "Makes the result as large as the system profile's mode allows while keeping the "
        "aspect ratio on screen.",
    ),
    "tipp_bildschirm": (
        "Speichert jedes Pixel in der Form des Systems statt quadratisch – bei CGA 5 breit "
        "und 6 hoch. So wird aus 320 × 200 ein 4:3-Bild wie auf dem Monitor von damals. "
        "Jedes Pixel wird dabei mindestens so groß wie „Vergrößern“. Ohne Profil und bei "
        "quadratischen Pixeln gesperrt, weil sich nichts ändern würde.",
        "Saves each pixel in the system's shape instead of square – 5 wide and 6 tall for "
        "CGA. This turns 320 × 200 into a 4:3 image as on the monitor of the time. Each "
        "pixel is at least as large as “Scale”. Disabled without a profile and for square "
        "pixels, since nothing would change.",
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
    "tipp_crt": (
        "Zeigt das Ergebnis wie auf einem Röhrenbildschirm: dunkle Zeilen zwischen den "
        "Bildzeilen (Scanlines), eine Leuchtmaske und ein weiches Leuchten. Erst ab Zoom "
        "3× zu sehen. Die Regler stehen in der Karte „CRT“.",
        "Shows the result as on a tube screen: dark lines between the picture lines "
        "(scanlines), a phosphor mask and a soft glow. Visible from 3× zoom. The controls "
        "are in the “CRT” card.",
    ),
    "tipp_crt_scanlines": (
        "Wie dunkel die Lücken zwischen den Bildzeilen sind. Helle Pixel füllen die Lücke "
        "stärker, wie der breitere Strahl einer echten Röhre. 0 % schaltet die Scanlines ab.",
        "How dark the gaps between the picture lines are. Bright pixels fill the gap more, "
        "like the wider beam of a real tube. 0 % turns scanlines off.",
    ),
    "tipp_crt_maske": (
        "Das Muster der Leuchtpunkte: Streifen wie bei Trinitron-Röhren, Lochmaske mit "
        "versetzten Farbtripeln wie bei den meisten Fernsehern, oder keine Maske.",
        "The pattern of the phosphors: stripes as on Trinitron tubes, a shadow mask with "
        "staggered colour triads as on most TV sets, or no mask.",
    ),
    "tipp_crt_leuchten": (
        "Ein weicher Schein um helle Stellen, wie das Nachleuchten einer Röhre. Hellt das "
        "Bild zugleich etwas auf. 0 % schaltet ihn ab.",
        "A soft halo around bright areas, like the afterglow of a tube. Also brightens the "
        "picture a little. 0 % turns it off.",
    ),
    "tipp_crt_speichern": (
        "Speichert das Ergebnis im Röhrenlook als PNG, etwa zum Vorzeigen. Vergrößert wird "
        "wie unter „Vergrößern“, mindestens 3×; „Pixelform des Systems“ gilt auch hier.",
        "Saves the result in the tube look as PNG, for example to show it off. Scaled as set "
        "under “Scale”, at least 3×; “Pixel shape of the system” applies here too.",
    ),
    "tipp_bild_speichern": (
        "Das Ergebnis als PNG speichern (Strg+S), mit passendem Systemprofil auch im "
        "Dateiformat des Systems (Dateityp im Dialog). Die Vorlage wird nie überschrieben.",
        "Save the result as PNG (Ctrl+S), with a matching system profile also in the "
        "system's file format (file type in the dialog). The source is never overwritten.",
    ),
    "format_ersetzen_titel": ("Datei ersetzen", "Replace file"),
    "format_ersetzen": (
        "„{name}“ gibt es schon. Ersetzen?",
        "“{name}” already exists. Replace it?",
    ),
    "format_ersetzen_mehrere": (
        "Diese Dateien gibt es schon: {namen}. Ersetzen?",
        "These files already exist: {namen}. Replace them?",
    ),
    "format_antwort_ersetzen": ("Ersetzen", "Replace"),
    "hinweis_begleitdatei": ("Begleitdatei: {namen}", "Companion file: {namen}"),
    "hinweis_als_png": (
        "Als PNG gespeichert (Endung „{endung}“).",
        "Saved as PNG (extension “{endung}”).",
    ),
    "hinweis_format_eins_zu_eins": (
        "Das Systemformat speichert 1 : 1 mit den Farbnummern des Systems; "
        "„Skalieren“, „Indiziert“ und „Wie auf dem Bildschirm“ gelten dafür nicht.",
        "The system format saves at 1 : 1 with the system's colour numbers; "
        "“Scale”, “Indexed” and “As on screen” do not apply to it.",
    ),
    "tipp_palette_speichern": (
        "Die Farben des Ergebnisses als Palettendatei speichern, etwa für ein "
        "Zeichenprogramm (Strg+Umschalt+S). Bei Hold-and-Modify sind es die Grundfarben.",
        "Save the colours of the result as a palette file, e.g. for a drawing program "
        "(Ctrl+Shift+S). With hold-and-modify these are the base colours.",
    ),
    "tipp_zoom": (
        "Vergrößerung der Vorschau. „Einpassen“ zeigt das ganze Bild (Strg+0). "
        "Das Mausrad über der Vorschau zoomt um den Zeiger, ein Doppelklick wechselt "
        "zwischen Einpassen und Nahansicht, Ziehen verschiebt. Bei großen Ergebnissen "
        "stehen nur die Stufen zur Wahl, die die Vorschau noch zeigen kann.",
        "Magnification of the preview. “Fit” shows the whole image (Ctrl+0). "
        "The mouse wheel over the preview zooms around the pointer, a double-click "
        "switches between fit and close-up, dragging moves. For large results only the "
        "levels the preview can still show are offered.",
    ),
    "tipp_ansicht": (
        "Nebeneinander: Original links, Ergebnis rechts. Überblenden: beide übereinander, "
        "eine Trennlinie zeigt links das Original und rechts das Ergebnis. Den runden "
        "Griff ziehen; ein Doppelklick darauf setzt ihn in die Mitte.",
        "Side by side: source left, result right. Split: both on top of each other, a "
        "divider shows the source on the left and the result on the right. Drag the round "
        "handle; a double-click on it puts it back in the middle.",
    ),
    "rueckgaengig": ("↶", "↶"),
    "wiederholen": ("↷", "↷"),
    "alles_zuruecksetzen": ("Alles zurücksetzen", "Reset all"),
    "leeren": ("Leeren", "Clear"),
    "tipp_rueckgaengig": (
        "Rückgängig (Strg+Z): nimmt die letzte Änderung an den Einstellungen zurück. Ein "
        "gezogener Regler zählt als ein Schritt.",
        "Undo (Ctrl+Z): takes back the last change to the settings. A dragged slider counts "
        "as one step.",
    ),
    "tipp_wiederholen": (
        "Wiederholen (Strg+Y): stellt eine zurückgenommene Änderung wieder her.",
        "Redo (Ctrl+Y): restores a change that was undone.",
    ),
    "tipp_alles_zuruecksetzen": (
        "Setzt alle Einstellungen auf die Vorgaben zurück, auch Palette und "
        "Speicheroptionen. Lässt sich mit „Rückgängig“ zurücknehmen.",
        "Sets all settings back to their defaults, including palette and save options. "
        "Can be taken back with Undo.",
    ),
    "tipp_leeren": (
        "Entfernt Vorlage und Ergebnis aus dem Fenster; die Einstellungen bleiben. Lässt sich "
        "nicht rückgängig machen, deshalb fragt Pixelkorn vorher.",
        "Removes source and result from the window; the settings stay. This cannot be "
        "undone, so Pixelkorn asks first.",
    ),
    "frage_speichern_titel": ("Ergebnis speichern?", "Save result?"),
    "frage_speichern": (
        "Das Ergebnis zu „{name}“ wurde seit dem letzten Speichern geändert. Vorher speichern?",
        "The result for “{name}” has changed since it was last saved. Save it first?",
    ),
    "frage_leeren_titel": ("Leeren?", "Clear?"),
    "frage_leeren": (
        "Vorlage und Ergebnis aus dem Fenster entfernen? Das lässt sich nicht rückgängig "
        "machen; die Einstellungen bleiben.",
        "Remove source and result from the window? This cannot be undone; the settings stay.",
    ),
    "antwort_speichern": ("Speichern", "Save"),
    "antwort_verwerfen": ("Verwerfen", "Discard"),
    "antwort_abbrechen": ("Abbrechen", "Cancel"),
    "tipp_zuschnitt": (
        "Zuschnitt ein- und ausschalten (Taste C, Esc beendet). Eingeschaltet ein Rechteck "
        "über das Bild ziehen: Nur dieser Teil der Vorlage wird umgewandelt. Strg+Z nimmt "
        "den Zuschnitt zurück; er gilt nur für dieses Bild und wird nicht gespeichert.",
        "Switch cropping on and off (key C, Esc ends it). When on, drag a rectangle over the "
        "image: only that part of the source is converted. Ctrl+Z undoes the crop; it applies "
        "to this image only and is not saved.",
    ),
    "tipp_zuschnitt_weg": (
        "Zuschnitt aufheben und wieder das ganze Bild umwandeln.",
        "Remove the crop and convert the whole image again.",
    ),
    "tipp_pipette": (
        "Pipette ein- und ausschalten (Taste I, Esc beendet). Eingeschaltet steht über dem "
        "Bild Position, Farbe und Anteil des Pixels unter dem Zeiger; ein Klick hält die "
        "Farbe fest und markiert sie in der Farbliste. Ziehen verschiebt die Vorschau immer.",
        "Switch the colour picker on and off (key I, Esc ends it). When on, position, colour "
        "and share of the pixel under the pointer appear above the image; a click pins the "
        "colour and highlights it in the colour list. Dragging always moves the preview.",
    ),
    "tipp_rasterlinien": (
        "Zeigt in der Vorschau, wo die Pixel-Grenzen liegen – im Original und im Ergebnis. "
        "Erst ab starkem Zoom zu sehen. Gilt im Systemprofil eine Farbgrenze je Zelle oder "
        "eine Unterpalette je Kachel, zeigt das Ergebnis zusätzlich die Zell- oder "
        "Kachelgrenzen schwarz-weiß.",
        "Shows in the preview where the pixel borders are – in the source and the result. "
        "Only visible at high zoom. If the system profile limits the colours per cell or "
        "tile, the result also shows the cell or tile borders in black and white.",
    ),
    "tipp_farbliste": (
        "Zeigt rechts alle Farben des Ergebnisses mit ihrem Anteil. Ein Klick auf eine "
        "Farbe hebt sie im Bild hervor und zeigt den Kontrast der anderen Farben zu ihr "
        "(WCAG); ▲ markiert Paare unter 3 : 1.",
        "Shows all colours of the result on the right with their share. A click on a "
        "colour highlights it in the image and shows the contrast of the other colours to "
        "it (WCAG); ▲ marks pairs below 3 : 1.",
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
    "crt": ("CRT", "CRT"),
    "crt_ab": ("CRT ab {zoom}×", "CRT from {zoom}×"),
    "crt_fehlgeschlagen": ("CRT nicht möglich: {grund}", "CRT not possible: {grund}"),
    "crt_speicher": ("zu wenig Arbeitsspeicher", "not enough memory"),
    "farbliste": ("Farbliste", "Colour list"),
    "farbliste_titel": ("{anzahl} Farben", "{anzahl} colours"),
    "farbliste_weitere": ("… und {anzahl} weitere", "… and {anzahl} more"),
    "pipette": ("Pipette", "Colour picker"),
    "zuschnitt": ("Zuschnitt", "Crop"),
    "zuschnitt_weg": ("Ganzes Bild", "Full image"),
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
    "status_leer": ("Bereit – bitte ein Bild laden.", "Ready – please load an image."),
    "status_rechnet": ("Rechnet …", "Working …"),
    "status_fertig": (
        "{breite} × {hoehe} Pixel, {farben} Farben",
        "{breite} × {hoehe} pixels, {farben} colours",
    ),
    "status_fertig_ham": (
        "{breite} × {hoehe} Pixel, {farben} Farben aus {grund} Grundfarben",
        "{breite} × {hoehe} pixels, {farben} colours from {grund} base colours",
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
    "fehler_profil_fehlt": (
        "Systemprofil „{name}“ gibt es nicht – bitte neu wählen.",
        "System profile “{name}” does not exist – please choose again.",
    ),
    "fehler_profil_ordner_voll": (
        "Im Ordner „profile“ liegen mehr als {anzahl} Einträge; gelesen wurden nur {anzahl}.",
        "The “profile” folder holds more than {anzahl} entries; only {anzahl} were read.",
    ),
    "fehler_profil_endung": (
        "Profile müssen auf .json enden, bitte umbenennen: {dateien}",
        "Profiles must end in .json, please rename: {dateien}",
    ),
    "fehler_profil_kennung": (
        "Profil {datei}: Den Namen „{kennung}“ hat schon ein anderes Profil – bitte die "
        "Datei umbenennen.",
        "Profile {datei}: another profile already has the name “{kennung}” – please "
        "rename the file.",
    ),
    "fehler_profil_ordner": (
        "Der Ordner „{ordner}“ für eigene Profile ließ sich nicht lesen ({grund}).",
        "The folder “{ordner}” for custom profiles could not be read ({grund}).",
    ),
    "fehler_profil_zu_viele": (
        "Im Ordner „profile“ liegen mehr als {anzahl} Profile; die übrigen fehlen in der Liste.",
        "The “profile” folder holds more than {anzahl} profiles; the rest are missing "
        "from the list.",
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
        "Strg+0 einpassen, Strg+Z rückgängig, Strg+Y wiederholen, I Pipette ein und aus, "
        "Esc beendet sie.",
        "Pixelkorn turns images into true pixel art: every pixel one pixel, a limited "
        "palette, optionally with a detected grid for images in pixel-art style.\n\n"
        "Keyboard: Ctrl+O open, Ctrl+V paste, Ctrl+S save image, Ctrl+Shift+S save "
        "palette, Ctrl+Plus and Ctrl+Minus zoom, Ctrl+0 fit, Ctrl+Z undo, Ctrl+Y redo, "
        "I colour picker on and off, "
        "Esc ends it.",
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

# Die Werte und ihre Umrechnung liegen im Kern; Voreinstellungen und Kommandozeile
# nutzen dieselben.
RASTER_MODI = pk.RASTER_MODI
VERKLEINERN_MODI = pk.VERKLEINERN_MODI
FARBEN_MODI = pk.FARBEN_MODI
PROZENT_MAX = pk.PROZENT_MAX
VORGABEN = pk.WERTE_VORGABEN
_AUSWAHL = pk.WERTE_AUSWAHL
_BEREICHE = pk.WERTE_BEREICHE

PROFIL_ORDNER = "profile"
MAX_EIGENE_PROFILE = 100
# Gelesen werden nur so viele Einträge; ein überfüllter Ordner bremst den Start nicht.
MAX_ORDNER_EINTRAEGE = 1000


def _eintraege_lesen(ordner: Path) -> tuple[list[Path], bool]:
    """Höchstens MAX_ORDNER_EINTRAEGE Einträge; True, wenn es mehr gab."""
    eintraege = []
    with os.scandir(ordner) as liste:
        for eintrag in liste:
            if len(eintraege) == MAX_ORDNER_EINTRAEGE:
                return eintraege, True
            eintraege.append(Path(eintrag.path))
    return eintraege, False


def profile_sammeln(ordner: Path) -> tuple[list[pk.Profil], list[pk.PixelkornFehler]]:
    """Eingebaute Profile und die JSON-Profile des Ordners. Fehlerhafte Dateien fehlen in
    der Liste; ihre Fehler kommen mit zurück, damit sie sichtbar werden."""
    profile = list(pk.EINGEBAUTE_PROFILE)
    fehler: list[pk.PixelkornFehler] = []
    try:
        eintraege, voll = _eintraege_lesen(ordner)
        dateien = sorted(
            (d for d in eintraege if d.suffix.lower() == ".json" and d.is_file()),
            key=lambda d: d.name.lower(),
        )
    except FileNotFoundError:
        return profile, fehler
    except OSError as grund:
        log.error("Profilordner %s nicht lesbar: %s", ordner, grund)
        werte = {"ordner": pk.lesbar(ordner.name), "grund": grund}
        return profile, [
            pk.PixelkornFehler(
                text("de", "fehler_profil_ordner", **werte),
                text("en", "fehler_profil_ordner", **werte),
            )
        ]
    if voll:
        fehler.append(
            pk.PixelkornFehler(
                text("de", "fehler_profil_ordner_voll", anzahl=MAX_ORDNER_EINTRAEGE),
                text("en", "fehler_profil_ordner_voll", anzahl=MAX_ORDNER_EINTRAEGE),
            )
        )
    # Der Explorer blendet Endungen aus; aus „mein.json“ wird so leicht „mein.json.txt“.
    falsch = sorted(
        (pk.lesbar(d.name) for d in eintraege if d.name.lower().endswith(".json.txt")),
        key=str.lower,
    )
    if falsch:
        # Eine Sammelmeldung: Viele solcher Dateien sollen die Statuszeile nicht fluten.
        namen = ", ".join(falsch[:3]) + (" …" if len(falsch) > 3 else "")
        fehler.append(
            pk.PixelkornFehler(
                text("de", "fehler_profil_endung", dateien=namen),
                text("en", "fehler_profil_endung", dateien=namen),
            )
        )
    if len(dateien) > MAX_EIGENE_PROFILE:
        dateien = dateien[:MAX_EIGENE_PROFILE]
        fehler.append(
            pk.PixelkornFehler(
                text("de", "fehler_profil_zu_viele", anzahl=MAX_EIGENE_PROFILE),
                text("en", "fehler_profil_zu_viele", anzahl=MAX_EIGENE_PROFILE),
            )
        )
    vergeben = {p.kennung for p in profile}
    for datei in dateien:
        try:
            profil = pk.profil_laden(datei)
        except pk.PixelkornFehler as grund:
            fehler.append(grund)
            continue
        if profil.kennung in vergeben:
            werte = {"datei": pk.lesbar(datei.name), "kennung": pk.lesbar(profil.kennung)}
            fehler.append(
                pk.PixelkornFehler(
                    text("de", "fehler_profil_kennung", **werte),
                    text("en", "fehler_profil_kennung", **werte),
                )
            )
            continue
        vergeben.add(profil.kennung)
        profile.append(profil)
    for grund in fehler:
        log.error("Profil nicht geladen: %s", grund)
    return profile, fehler


_EINGEBAUT = frozenset(p.kennung for p in pk.EINGEBAUTE_PROFILE)


def profil_reihe(profile: Sequence[pk.Profil], sprache: str) -> list[pk.Profil]:
    """Reihenfolge der Auswahlliste: eigene Profile zuerst – wer sie anlegt, nutzt sie
    auch –, dann die eingebauten, beide alphabetisch nach dem angezeigten Namen."""

    def name(p: pk.Profil) -> str:
        return p.anzeigename(sprache).casefold()

    eigene = sorted((p for p in profile if p.kennung not in _EINGEBAUT), key=name)
    eingebaute = sorted((p for p in profile if p.kennung in _EINGEBAUT), key=name)
    return eigene + eingebaute


def profil_listenname(profil: pk.Profil, sprache: str) -> str:
    if profil.kennung in _EINGEBAUT:
        return profil.anzeigename(sprache)
    return text(sprache, "profil_eigen", name=profil.anzeigename(sprache))


def profil_zu(kennung: str, profile: Sequence[pk.Profil]) -> pk.Profil | None:
    return next((p for p in profile if p.kennung == kennung), None)


FARBEN_JE_ZEILE = 8


@dataclass
class ModusEntwurf:
    """Ein Modus, wie ihn der Dialog bearbeitet: alle Felder als Text, geprüft wird erst
    beim Zusammenbau. ``name_paar`` hält deutschen und englischen Namen der Vorlage fest."""

    name: str = ""
    breite: str = "320"
    hoehe: str = "200"
    pixel_b: str = "1"
    pixel_h: str = "1"
    art: str = "palette"
    farben: str = "#000000 #FFFFFF"
    bits_r: str = "3"
    bits_g: str = "3"
    bits_b: str = "2"
    gleichzeitig: str = "16"
    name_paar: tuple[str, str] | None = None
    # Farbgrenze je Zelle; gilt nur mit fester Palette.
    zellen_an: bool = False
    zell_b: str = "8"
    zell_h: str = "8"
    zell_farben: str = "2"
    zell_gemeinsam: str = "0"
    # Farbgruppen der Vorlage: Der Dialog zeigt sie nicht, behält sie aber bei.
    zell_gruppen: list[list[int]] | None = None
    # Unterpaletten je Kachel; gilt nur mit Farbliste oder Farbtiefe und bestimmt dann
    # die Zahl gleichzeitiger Farben.
    kacheln_an: bool = False
    kachel_b: str = "8"
    kachel_h: str = "8"
    kachel_unter: str = "4"
    kachel_farben: str = "16"
    kachel_gemeinsam: str = "1"


@dataclass
class ProfilEntwurf:
    sprache: str = "de"
    name: str = ""
    herkunft: str = ""
    modi: list[ModusEntwurf] = field(default_factory=lambda: [ModusEntwurf()])
    name_paar: tuple[str, str] | None = None
    herkunft_paar: tuple[str, str] | None = None
    # Die Vorlage hatte abgeleitete Farben, die keine Profildatei fasst.
    abgeleitet: bool = False


def farben_als_text(farben: np.ndarray) -> str:
    werte = [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in np.asarray(farben)[:, :3].tolist()]
    return "\n".join(
        " ".join(werte[i : i + FARBEN_JE_ZEILE]) for i in range(0, len(werte), FARBEN_JE_ZEILE)
    )


def _paar_text(paar: tuple[str, str], sprache: str) -> str:
    return paar[0] if sprache == "de" else paar[1]


def entwurf_aus_profil(profil: pk.Profil, sprache: str) -> ProfilEntwurf:
    modi = []
    for m in profil.modi:
        farben = m.palette if m.palette is not None else m.farbraum
        art = "palette" if m.palette is not None else "farbraum" if farben is not None else "bits"
        r, g, b = m.bits or (3, 3, 2)
        z = m.zellen or pk.Zellen(8, 8, 2)
        k = m.kacheln or pk.Kacheln(8, 8, 4, 16, 1)
        modi.append(
            ModusEntwurf(
                name=m.anzeigename(sprache),
                breite=str(m.breite),
                hoehe=str(m.hoehe),
                pixel_b=str(m.pixelform[0]),
                pixel_h=str(m.pixelform[1]),
                art=art,
                farben="" if farben is None else farben_als_text(farben),
                bits_r=str(r),
                bits_g=str(g),
                bits_b=str(b),
                gleichzeitig=str(m.gleichzeitig or 16),
                name_paar=(m.name, m.name_en),
                zellen_an=m.zellen is not None,
                zell_b=str(z.breite),
                zell_h=str(z.hoehe),
                zell_farben=str(z.farben),
                zell_gemeinsam=str(z.gemeinsam),
                zell_gruppen=[list(g) for g in z.gruppen] or None,
                kacheln_an=m.kacheln is not None,
                kachel_b=str(k.breite),
                kachel_h=str(k.hoehe),
                kachel_unter=str(k.unterpaletten),
                kachel_farben=str(k.farben),
                kachel_gemeinsam=str(k.gemeinsam),
            )
        )
    herkunft_paar = (profil.herkunft, profil.herkunft_en)
    ohne_herkunft = herkunft_paar == ("–", "–")
    return ProfilEntwurf(
        sprache=sprache,
        name=profil.anzeigename(sprache),
        herkunft="" if ohne_herkunft else _paar_text(herkunft_paar, sprache),
        modi=modi,
        name_paar=(profil.name, profil.name_en),
        herkunft_paar=None if ohne_herkunft else herkunft_paar,
        abgeleitet=pk.hat_sonderregeln(profil),
    )


def _text_daten(inhalt: str, paar: tuple[str, str] | None, sprache: str) -> object:
    # Unverändert übernommene Namen behalten ihre zweite Sprache.
    inhalt = inhalt.strip()
    if paar is not None and inhalt == _paar_text(paar, sprache).strip():
        return paar[0] if paar[0] == paar[1] else {"de": paar[0], "en": paar[1]}
    return inhalt


def _zahl_daten(inhalt: str) -> object:
    inhalt = inhalt.strip()
    return int(inhalt) if re.fullmatch(r"[0-9]{1,9}", inhalt) else inhalt


def _zellen_daten(m: ModusEntwurf) -> dict:
    zellen: dict[str, object] = {
        "breite": _zahl_daten(m.zell_b),
        "hoehe": _zahl_daten(m.zell_h),
        "farben": _zahl_daten(m.zell_farben),
    }
    gemeinsam = _zahl_daten(m.zell_gemeinsam)
    if gemeinsam != 0:
        zellen["gemeinsam"] = gemeinsam
    if m.zell_gruppen:
        zellen["gruppen"] = [list(g) for g in m.zell_gruppen]
    return zellen


def _kacheln_daten(m: ModusEntwurf) -> dict:
    kacheln: dict[str, object] = {
        "breite": _zahl_daten(m.kachel_b),
        "hoehe": _zahl_daten(m.kachel_h),
        "unterpaletten": _zahl_daten(m.kachel_unter),
        "farben": _zahl_daten(m.kachel_farben),
    }
    gemeinsam = _zahl_daten(m.kachel_gemeinsam)
    if gemeinsam != 0:
        kacheln["gemeinsam"] = gemeinsam
    return kacheln


def kachel_gesamt(m: ModusEntwurf) -> int | None:
    """Farben gleichzeitig, die die Kachelregel des Entwurfs ergibt; None bei
    unvollständigen Feldern."""
    werte = [_zahl_daten(x) for x in (m.kachel_unter, m.kachel_farben, m.kachel_gemeinsam)]
    if not all(type(x) is int for x in werte):
        return None
    unter, farben, gemeinsam = werte
    if unter < 1 or not 0 <= gemeinsam < farben:
        # Die Prüfung meldet den Fehler; eine Zahl daraus wäre nur irreführend.
        return None
    return unter * (farben - gemeinsam) + gemeinsam


def entwurf_als_daten(entwurf: ProfilEntwurf) -> dict:
    """Der Entwurf im Format einer Profildatei; geprüft wird er mit ``pk.profil_aus_daten``."""
    modi = []
    for m in entwurf.modi:
        daten: dict[str, object] = {}
        name = _text_daten(m.name, m.name_paar, entwurf.sprache)
        if name:
            daten["name"] = name
        daten["breite"] = _zahl_daten(m.breite)
        daten["hoehe"] = _zahl_daten(m.hoehe)
        pixelform = [_zahl_daten(m.pixel_b), _zahl_daten(m.pixel_h)]
        if pixelform != [1, 1]:
            daten["pixelform"] = pixelform
        if m.art == "bits":
            daten["bits"] = [_zahl_daten(x) for x in (m.bits_r, m.bits_g, m.bits_b)]
        else:
            daten[m.art] = [w for w in re.split(r"[\s,;]+", m.farben) if w]
        if m.art != "palette" and m.kacheln_an:
            # Die Kachelregel bestimmt die Zahl gleichzeitiger Farben.
            daten["kacheln"] = _kacheln_daten(m)
        elif m.art != "palette":
            daten["gleichzeitig"] = _zahl_daten(m.gleichzeitig)
        elif m.zellen_an:
            daten["zellen"] = _zellen_daten(m)
        modi.append(daten)
    ergebnis: dict[str, object] = {
        "format": pk.PROFIL_FORMAT,
        "name": _text_daten(entwurf.name, entwurf.name_paar, entwurf.sprache),
        "modi": modi,
    }
    herkunft = _text_daten(entwurf.herkunft, entwurf.herkunft_paar, entwurf.sprache)
    if herkunft:
        ergebnis["herkunft"] = herkunft
    return ergebnis


def _zweisprachig(schluessel: str, feld: str | None = None, **werte) -> pk.PixelkornFehler:
    return pk.PixelkornFehler(
        *(
            text(s, schluessel, **werte, **({} if feld is None else {"feld": text(s, feld)}))
            for s in SPRACHEN
        )
    )


def entwurf_pruefen(
    entwurf: ProfilEntwurf, kennung: str = "entwurf"
) -> tuple[pk.Profil | None, pk.PixelkornFehler | None]:
    """Das fertige Profil oder der erste Fehler, in Worten der Oberfläche."""
    if not entwurf.name.strip():
        return None, _zweisprachig("pd_fehler_name")
    for nummer, m in enumerate(entwurf.modi, 1):
        felder = [("pd_breite", m.breite), ("pd_hoehe", m.hoehe)]
        felder += [("pd_pixelform", m.pixel_b), ("pd_pixelform", m.pixel_h)]
        if m.art == "bits":
            felder += [("pd_bits", x) for x in (m.bits_r, m.bits_g, m.bits_b)]
        if m.art != "palette" and m.kacheln_an:
            felder += [("pd_kachel", m.kachel_b), ("pd_kachel", m.kachel_h)]
            felder += [("pd_kachel_unter", m.kachel_unter)]
            felder += [("pd_kachel_farben", m.kachel_farben)]
            felder += [("pd_zell_gemeinsam", m.kachel_gemeinsam)]
        elif m.art != "palette":
            felder.append(("pd_gleichzeitig", m.gleichzeitig))
        elif m.zellen_an:
            felder += [("pd_zelle", m.zell_b), ("pd_zelle", m.zell_h)]
            felder += [("pd_zell_farben", m.zell_farben)]
            felder += [("pd_zell_gemeinsam", m.zell_gemeinsam)]
        for schluessel, wert in felder:
            if not re.fullmatch(r"[0-9]{1,9}", wert.strip()):
                return None, _zweisprachig("pd_fehler_zahl", schluessel, nummer=nummer)
    try:
        return pk.profil_aus_daten(entwurf_als_daten(entwurf), kennung), None
    except pk.PixelkornFehler as fehler:
        return None, fehler


def _profildateien(ordner: Path) -> list[Path]:
    try:
        eintraege, voll = _eintraege_lesen(ordner)
    except FileNotFoundError:
        return []
    if voll:
        # Ungelesene Einträge könnten belegte Namen sein; geschrieben wird dann nichts.
        raise _zweisprachig("pd_fehler_ordner_voll", anzahl=MAX_ORDNER_EINTRAEGE)
    return [d for d in eintraege if d.suffix.lower() == ".json"]


def profil_ablegen(
    entwurf: ProfilEntwurf, ordner: Path, profile: Sequence[pk.Profil], kennung: str | None
) -> pk.Profil:
    """Prüft den Entwurf und schreibt ihn in den Profilordner. Ohne Kennung entsteht ein
    neues Profil unter einem freien Dateinamen, mit Kennung ersetzt es dessen Datei."""
    dateien = _profildateien(ordner)
    if kennung is None:
        if sum(d.is_file() for d in dateien) >= MAX_EIGENE_PROFILE:
            raise _zweisprachig("pd_fehler_zu_viele", anzahl=MAX_EIGENE_PROFILE)
        belegt = {p.kennung for p in profile} | {d.stem for d in dateien}
        kennung = pk.kennung_aus_name(entwurf.name, belegt)
    pfad = next((d for d in dateien if d.stem.lower() == kennung), ordner / f"{kennung}.json")
    profil, fehler = entwurf_pruefen(entwurf, kennung)
    if fehler is not None:
        raise fehler
    ordner.mkdir(parents=True, exist_ok=True)
    pk.profil_speichern(profil, pfad)
    return profil


def profil_datei(ordner: Path, kennung: str) -> Path:
    """Die Datei eines eigenen Profils; eingebaute Profile haben keine."""
    if kennung in _EINGEBAUT:
        raise _zweisprachig("pd_fehler_eingebaut")
    pfad = next((d for d in _profildateien(ordner) if d.stem.lower() == kennung), None)
    if pfad is None or not pfad.is_file():
        raise _zweisprachig("pd_fehler_keine_datei", datei=kennung)
    return pfad


def profil_loeschen(ordner: Path, kennung: str) -> None:
    """Löscht die Datei eines eigenen Profils. Ist sie schon fort, gilt das Ziel als erreicht."""
    profil_datei(ordner, kennung).unlink(missing_ok=True)


VOREINSTELLUNG_ORDNER = "voreinstellungen"
MAX_VOREINSTELLUNGEN = 100

Voreinstellungen = list[tuple[Path, pk.Voreinstellung]]


def voreinstellungen_sammeln(ordner: Path) -> tuple[Voreinstellungen, list[pk.PixelkornFehler]]:
    """Die Voreinstellungen des Ordners, nach Namen sortiert. Fehlerhafte Dateien fehlen in
    der Liste; ihre Fehler kommen mit zurück, damit sie sichtbar werden."""
    fehler: list[pk.PixelkornFehler] = []
    try:
        eintraege, voll = _eintraege_lesen(ordner)
    except FileNotFoundError:
        return [], fehler
    except OSError as grund:
        log.error("Ordner für Voreinstellungen %s nicht lesbar: %s", ordner, grund)
        return [], [_zweisprachig("vor_fehler_ordner", ordner=pk.lesbar(ordner.name), grund=grund)]
    if voll:
        fehler.append(_zweisprachig("vor_fehler_ordner_voll", anzahl=MAX_ORDNER_EINTRAEGE))
    liste: Voreinstellungen = []
    for datei in sorted(eintraege, key=lambda d: d.name.lower()):
        if datei.suffix.lower() != ".json" or not datei.is_file():
            continue
        try:
            liste.append((datei, pk.voreinstellung_laden(datei)))
        except pk.PixelkornFehler as grund:
            fehler.append(grund)
    liste.sort(key=lambda paar: paar[1].name.casefold())
    return liste, fehler


def voreinstellung_datei(name: str, vorhandene: Voreinstellungen) -> Path | None:
    """Die Datei der Voreinstellung dieses Namens; Groß und Klein zählen nicht."""
    gesucht = name.strip().casefold()
    return next((datei for datei, v in vorhandene if v.name.casefold() == gesucht), None)


def voreinstellung_ablegen(
    name: str, werte: dict, ordner: Path, vorhandene: Voreinstellungen
) -> Path:
    """Speichert die Werte unter dem Namen. Gibt es den Namen schon, wird dessen Datei
    ersetzt; sonst entsteht eine neue Datei unter einem freien Dateinamen."""
    name = name.strip()
    if not name:
        raise _zweisprachig("vor_fehler_name")
    pfad = voreinstellung_datei(name, vorhandene)
    if pfad is None:
        if len(vorhandene) >= MAX_VOREINSTELLUNGEN:
            raise _zweisprachig("vor_fehler_zu_viele", anzahl=MAX_VOREINSTELLUNGEN)
        try:
            eintraege, voll = _eintraege_lesen(ordner)
        except FileNotFoundError:
            eintraege, voll = [], False
        if voll:
            # Ungelesene Einträge könnten belegte Namen sein; geschrieben wird dann nichts.
            raise _zweisprachig("vor_fehler_ordner_voll", anzahl=MAX_ORDNER_EINTRAEGE)
        belegt = {d.stem for d in eintraege if d.suffix.lower() == ".json"}
        pfad = ordner / f"{pk.kennung_aus_name(name, belegt)}.json"
    voreinstellung = pk.Voreinstellung(name, werte)
    # Erst prüfen, dann den Ordner anlegen: Ein unbrauchbarer Wert hinterlässt nichts.
    pk.voreinstellung_aus_daten({"format": pk.VOREINSTELLUNG_FORMAT, "name": name, "werte": werte})
    ordner.mkdir(parents=True, exist_ok=True)
    pk.voreinstellung_speichern(voreinstellung, pfad)
    return pfad


def voreinstellung_auspacken(
    voreinstellung: pk.Voreinstellung, datei: Path
) -> tuple[dict, pk.Palette | None, pk.PixelkornFehler | None]:
    """Werte, Palette und ein Hinweis zum Anwenden. Ein relativer Palettenpfad gilt ab der
    Datei. Fehlt die Palette, ist das nur ein Fehler, wenn sie die Farben bestimmen soll;
    sonst bleibt sie weg, und der Hinweis sagt warum."""
    werte = dict(voreinstellung.werte)
    pfad = pk.voreinstellung_palette(voreinstellung, datei)
    if pfad is None:
        return werte, None, None
    try:
        palette = pk.palette_laden(pfad)
    except pk.PixelkornFehler as grund:
        if werte["farben_modus"] == "palette" and not werte["profil"]:
            name = voreinstellung.name
            raise pk.PixelkornFehler(
                *(text(s, "vor_fehler_palette", name=name, grund=grund.text(s)) for s in SPRACHEN)
            ) from grund
        log.warning("Palette %s der Voreinstellung %s nicht geladen: %s", pfad, datei, grund)
        werte["palette_pfad"] = ""
        hinweis = pk.PixelkornFehler(
            *(text(s, "vor_palette_fehlt", grund=grund.text(s)) for s in SPRACHEN)
        )
        return werte, None, hinweis
    werte["palette_pfad"] = str(pfad)
    return werte, palette, None


def fehler_buendeln(fehler: list[pk.PixelkornFehler]) -> pk.PixelkornFehler:
    """Mehrere Meldungen als eine: Die Statuszeile fasst nur eine, keine soll verschwinden."""
    return pk.PixelkornFehler(*(" · ".join(f.text(s) for f in fehler) for s in SPRACHEN))


# ---------------------------------------------------------------------------
# Stapel: viele Bilder mit denselben Einstellungen
# ---------------------------------------------------------------------------

STAPEL_SHEET_NAME = "sprite-sheet.png"
STAPEL_AUSGABEN = ("einzeln", "beides", "sheet")


@dataclass
class StapelAuftrag:
    eingaben: list[Path]
    ordner: Path
    einstellungen: pk.Einstellungen
    faktoren: tuple[int, int] = (1, 1)
    indiziert: bool = False
    gemeinsam: bool = False
    ausgabe: str = "einzeln"
    spalten: int = 8
    abstand: int = 0


class Platzhalter:
    """Reservierte, noch leere Zieldateien des laufenden Stapels – threadsicher, damit
    das Schließen sie aufräumen kann, wenn der Stapel nicht mehr fertig wird."""

    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self._pfade: set[Path] = set()

    def merken(self, *pfade: Path) -> None:
        with self._sperre:
            self._pfade.update(pfade)

    def vergessen(self, *pfade: Path) -> None:
        with self._sperre:
            self._pfade.difference_update(pfade)

    def alle(self) -> list[Path]:
        with self._sperre:
            return sorted(self._pfade)


@dataclass
class StapelBericht:
    gespeichert: list[Path] = field(default_factory=list)
    # (Dateiname oder leer, Fehler) – leer, wenn der Fehler keine einzelne Datei betrifft.
    fehler: list[tuple[str, Exception]] = field(default_factory=list)
    sheet: Path | None = None
    abgebrochen: bool = False


def fehler_meldung(fehler: Exception, sprache: str) -> str:
    """Meldung für den Anwender; Unerwartetes verweist auf das Protokoll."""
    if isinstance(fehler, pk.PixelkornFehler):
        return fehler.text(sprache)
    if isinstance(fehler, OSError):
        return str(fehler)
    return text(sprache, "fehler_unerwartet", datei=app_ordner() / LOG_NAME)


def sheet_ablegen(
    teile: Sequence[tuple[str, np.ndarray]],
    ordner: Path,
    spalten: int,
    abstand: int,
    faktoren: tuple[int, int],
    indiziert: bool,
    platzhalter: Platzhalter | None = None,
) -> Path:
    """Sprite-Sheet und Koordinaten mit derselben Nummer in ``ordner``.

    Scheitern nur die Koordinaten, bleibt das Sheet wie in der Kommandozeile stehen;
    die Meldung nennt es."""
    platzhalter = platzhalter or Platzhalter()
    sheet, rahmen = pk.sheet_bauen([b for _, b in teile], spalten, abstand, faktoren)
    ziel, koordinaten = pk.paar_reservieren(ordner / STAPEL_SHEET_NAME)
    platzhalter.merken(ziel, koordinaten)
    try:
        try:
            pk.png_speichern(sheet, ziel, indiziert)
        except BaseException:
            pk.reservierung_freigeben(ziel)
            pk.reservierung_freigeben(koordinaten)
            raise
        groesse = (sheet.shape[1], sheet.shape[0])
        daten = pk.sheet_daten(ziel.name, groesse, [n for n, _ in teile], rahmen)
        try:
            pk.sheet_json_speichern(daten, koordinaten)
        except (pk.PixelkornFehler, OSError) as fehler:
            pk.reservierung_freigeben(koordinaten)
            datei = pk.lesbar(ziel.name)
            raise pk.PixelkornFehler(
                *(
                    text(s, "st_fehler_koordinaten", datei=datei, grund=fehler_meldung(fehler, s))
                    for s in SPRACHEN
                )
            ) from fehler
        except BaseException:
            pk.reservierung_freigeben(koordinaten)
            raise
    finally:
        platzhalter.vergessen(ziel, koordinaten)
    return ziel


def stapel_ausfuehren(
    auftrag: StapelAuftrag,
    melden: Callable[[str, int, int], None] = lambda _s, _n, _g: None,
    abbrechen: threading.Event | None = None,
    platzhalter: Platzhalter | None = None,
) -> StapelBericht:
    """Rechnet und speichert jedes Bild; läuft im Hintergrund-Thread.

    Ein Fehler betrifft nur seine Datei. ``abbrechen`` wirkt vor dem nächsten Bild,
    schon Gespeichertes bleibt; das Sprite-Sheet entsteht nur bei vollem Durchlauf.
    """
    bericht = StapelBericht()
    abbrechen = abbrechen or threading.Event()
    platzhalter = platzhalter or Platzhalter()
    e = auftrag.einstellungen
    eingaben = list(auftrag.eingaben)

    def versuchen(name: str, arbeit: Callable[[], object]) -> object | None:
        try:
            return arbeit()
        except (pk.PixelkornFehler, OSError) as fehler:
            bericht.fehler.append((name, fehler))
        except Exception as fehler:  # noqa: BLE001 – ein Bild soll den Stapel nicht beenden
            log.exception("Stapel: %s gescheitert", name)
            bericht.fehler.append((name, fehler))
        return None

    if auftrag.gemeinsam:
        kleine, lesbare = [], []
        for nr, eingabe in enumerate(eingaben, 1):
            if abbrechen.is_set():
                bericht.abgebrochen = True
                return bericht
            melden("palette", nr, len(eingaben))
            klein = versuchen(eingabe.name, lambda p=eingabe: pk.verkleinert(pk.bild_laden(p), e))
            if klein is not None:
                kleine.append(klein)
                lesbare.append(eingabe)
        if not kleine:
            return bericht
        palette = versuchen("", lambda: pk.gemeinsame_palette(kleine, e.farben, e.seed))
        del kleine
        if palette is None:
            return bericht
        e = dataclasses.replace(e, palette=palette)
        eingaben = lesbare
    einzeln = auftrag.ausgabe != "sheet"
    sheet = auftrag.ausgabe != "einzeln"
    teile: list[tuple[str, np.ndarray]] = []

    def bearbeiten(eingabe: Path) -> np.ndarray:
        ergebnis, _palette = pk.verarbeiten(pk.bild_laden(eingabe), e)
        if einzeln:
            gross = pk.vergroessern(ergebnis, *auftrag.faktoren)
            ziel = pk.pfad_reservieren(auftrag.ordner / pk.zielname(eingabe))
            platzhalter.merken(ziel)
            try:
                pk.png_speichern(gross, ziel, auftrag.indiziert)
            except BaseException:
                pk.reservierung_freigeben(ziel)
                raise
            finally:
                platzhalter.vergessen(ziel)
            bericht.gespeichert.append(ziel)
        return ergebnis

    for nr, eingabe in enumerate(eingaben, 1):
        if abbrechen.is_set():
            bericht.abgebrochen = True
            return bericht
        melden("bild", nr, len(eingaben))
        ergebnis = versuchen(eingabe.name, lambda p=eingabe: bearbeiten(p))
        if ergebnis is not None and sheet:
            teile.append((pk.eindeutig(eingabe.stem, {n for n, _ in teile}), ergebnis))
    if teile:
        melden("sheet", len(eingaben), len(eingaben))
        bericht.sheet = versuchen(
            STAPEL_SHEET_NAME,
            lambda: sheet_ablegen(
                teile,
                auftrag.ordner,
                auftrag.spalten,
                auftrag.abstand,
                auftrag.faktoren,
                auftrag.indiziert,
                platzhalter,
            ),
        )
    return bericht


def stapel_aufnehmen(
    vorhanden: Sequence[Path], neue: Sequence[Path]
) -> tuple[list[Path], int, int]:
    """Fügt Bilddateien an, ohne Doppelte und bis ``pk.MAX_STAPEL``.

    Liefert die Liste, die Zahl der übergangenen Nicht-Bilder und der zu vielen."""

    def schluessel(pfad: Path) -> str:
        return os.path.normcase(str(pfad.resolve()))

    liste = list(vorhanden)
    bekannt = set()
    for pfad in liste:
        try:
            bekannt.add(schluessel(pfad))
        except OSError:
            bekannt.add(os.path.normcase(str(pfad)))
    keine_bilder = zu_viele = 0
    for pfad in neue:
        try:
            # Ein nicht erreichbarer Pfad (Netzlaufwerk weg) zählt wie ein Nicht-Bild.
            if pfad.suffix.lower() not in BILDENDUNGEN or not pfad.is_file():
                raise OSError
            neu = schluessel(pfad)
        except OSError:
            keine_bilder += 1
            continue
        if neu in bekannt:
            continue
        if len(liste) >= pk.MAX_STAPEL:
            zu_viele += 1
            continue
        bekannt.add(neu)
        liste.append(pfad)
    return liste, keine_bilder, zu_viele


werte_bereinigen = pk.werte_bereinigen


def crt_werte_bereinigen(daten: object) -> dict[str, object]:
    """CRT-Werte aus der Einstellungsdatei; Fehlendes und Unbrauchbares wird zur Vorgabe."""
    werte = dict(pk.CRT_VORGABEN)
    if not isinstance(daten, dict):
        return werte
    for name in ("scanlines", "leuchten"):
        wert = daten.get(name)
        if isinstance(wert, int) and not isinstance(wert, bool) and 0 <= wert <= 100:
            werte[name] = wert
    if daten.get("maske") in pk.CRT_MASKEN:
        werte["maske"] = daten["maske"]
    return werte


def _ganzzahl(werte: dict, name: str, unten: int, oben: int, sprache_feld: str) -> int:
    return pk.werte_zahl(werte, name, unten, oben, sprache_feld)


def einstellungen_aus(
    werte: dict, palette: pk.Palette | None, profile: Sequence[pk.Profil] = ()
) -> pk.Einstellungen:
    """Reglerwerte in Kern-Einstellungen; ungültige Eingaben werden zu PixelkornFehler."""
    try:
        return pk.einstellungen_aus_werte(
            werte, palette.farben if palette is not None else None, profile
        )
    except pk.WerteUnlesbar as fehler:
        log.error("Einstellung nicht lesbar: %s", ", ".join(fehler.namen))
        raise


DATEITYP_PNG = "PNG – *.png"


def speicherformat(
    pfad: Path, typ: str, formate: Sequence[pk.Systemformat], sprache: str
) -> pk.Systemformat | None:
    """Das Systemformat zu Endung oder gewähltem Dateityp; ``None`` heißt PNG.

    Die Endung geht vor; ohne bekannte Endung zählt der Dateityp im Dialog."""
    endung = pfad.suffix.lower()
    if endung == ".png":
        return None
    for f in formate:
        if endung == f.endung:
            return f
    return next((f for f in formate if f.dateityp(sprache) == typ), None)


def zu_ersetzen(pfad: Path, format_: pk.Systemformat | None) -> list[Path]:
    """Alle Dateien, die das Speichern ersetzen würde: Hauptdatei und Begleitdateien.

    Gefragt wird einmal für alle; die Rückfrage des Windows-Dialogs ist abgeschaltet,
    weil sie nur die Hauptdatei kennt."""
    pfade = [pfad] + (pk.begleitpfade(pfad, format_) if format_ is not None else [])
    return [p for p in pfade if p.exists()]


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
    # Pixelform des Systemprofils, mit dem gerechnet wurde (für „wie auf dem Bildschirm“).
    pixelform: tuple[int, int] | None = None
    # Zellen oder Kacheln des Modus, mit dem gerechnet wurde (für das Gitter ihrer Grenzen).
    zellen: pk.Zellen | pk.Kacheln | None = None
    # Hold-and-Modify (6 oder 8): Die Palette sind dann nur die Grundfarben.
    ham: int = 0
    # Einstellungen, die nichts bewirkt haben, als (deutsch, englisch).
    hinweise: tuple[tuple[str, str], ...] = ()
    # Der Modus, mit dem gerechnet wurde (für die Systemformate beim Speichern).
    modus: pk.Modus | None = None
    # Unterpaletten je Kachel (Konsolenformate brauchen sie für die Kachelkarte).
    unterpaletten: np.ndarray | None = None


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
    hinweise: list[tuple[str, str]] = []
    unterpaletten: list[np.ndarray] = []
    bild, palette = pk.verarbeiten(
        auftrag.vorlage, e, erkannt, hinweise, unterpaletten_aus=unterpaletten
    )
    pixelform = e.modus.pixelform if e.modus is not None else None
    zellen = (e.modus.zellen or e.modus.kacheln) if e.modus is not None else None
    haeufigkeit = tuple(farb_haeufigkeit(bild))
    ham = e.modus.ham if e.modus is not None else 0
    return Ergebnis(
        bild,
        palette,
        erkannt,
        raster,
        haeufigkeit,
        pixelform,
        zellen,
        ham,
        tuple(hinweise),
        e.modus,
        unterpaletten[0] if unterpaletten else None,
    )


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


def zoom_stufen(grenze: int) -> list[int]:
    """Die Zoomstufen bis ``grenze``; liegt sie zwischen zwei Stufen, ist sie selbst die
    letzte – so lässt sich das Mögliche ganz ausschöpfen."""
    letzte = min(max(grenze, 1), ZOOM_STUFEN[-1])
    return [z for z in ZOOM_STUFEN if z < letzte] + [letzte]


def farbliste_eintraege(haeufigkeit: Sequence) -> tuple[Sequence, int]:
    """Die Einträge, die die Farbliste zeigt, und wie viele danach fehlen."""
    return haeufigkeit[:FARBLISTE_MAX], max(0, len(haeufigkeit) - FARBLISTE_MAX)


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


def kontrast_text(verhaeltnis: float, sprache: str) -> str:
    """Kontrastverhältnis mit einer Nachkommastelle, im Deutschen mit Komma; abgerundet,
    damit 2,96 nicht als „3,0 : 1“ über der Grenze zu liegen scheint."""
    zahl = f"{math.floor(verhaeltnis * 10) / 10:.1f}"
    return (zahl.replace(".", ",") if sprache == "de" else zahl) + " : 1"


def kontrast_schwach(verhaeltnis: float) -> bool:
    return verhaeltnis < pk.KONTRAST_GRENZE


def pixel_unter(
    x: float, y: float, ursprung: tuple[int, int], faktor: int, breite: int, hoehe: int
) -> tuple[int, int] | None:
    """Ergebnispixel (Spalte, Zeile) unter einem Leinwandpunkt – oder None daneben."""
    spalte = math.floor((x - ursprung[0]) / faktor)
    zeile = math.floor((y - ursprung[1]) / faktor)
    if 0 <= spalte < breite and 0 <= zeile < hoehe:
        return spalte, zeile
    return None


def zuschnitt_rechteck(
    a: tuple[float, float],
    b: tuple[float, float],
    original: tuple[float, float, int, int],
    faktor: int,
    vorlage_groesse: tuple[int, int],
) -> tuple[int, int, int, int] | None:
    """Ein zwischen den Leinwandpunkten ``a`` und ``b`` gezogenes Rechteck in Pixeln der
    Vorlage (x, y, Breite, Höhe), auf das Bild begrenzt; None, wenn nichts davon bleibt.
    Angeschnittene Vorlagepixel zählen mit, damit der Rand nicht abgeschnitten wird."""
    ox, oy, spalten, zeilen = original
    vh, vw = vorlage_groesse
    sx, sy = vw / (spalten * faktor), vh / (zeilen * faktor)
    links = max(0, math.floor((min(a[0], b[0]) - ox) * sx))
    rechts = min(vw, math.ceil((max(a[0], b[0]) - ox) * sx))
    oben = max(0, math.floor((min(a[1], b[1]) - oy) * sy))
    unten = min(vh, math.ceil((max(a[1], b[1]) - oy) * sy))
    if rechts - links < 1 or unten - oben < 1:
        return None
    return links, oben, rechts - links, unten - oben


def zuschnitt_verketten(
    alt: tuple[int, int, int, int] | None, neu: tuple[int, int, int, int]
) -> tuple[int, int, int, int]:
    """Ein Zuschnitt im schon zugeschnittenen Bild, umgerechnet auf das ganze Bild."""
    if alt is None:
        return neu
    return alt[0] + neu[0], alt[1] + neu[1], neu[2], neu[3]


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


PIPETTE_GROESSEN = (32, 48, 64)
# Spitze der Pipette in Einheiten eines 32er-Rasters; dort misst der Zeiger.
PIPETTE_SPITZE = (2, 29)


def _strich(zeichnung, a, b, breite: float, farbe) -> None:
    """Linie mit runden Enden; ImageDraw kennt nur eckige."""
    zeichnung.line([a, b], fill=farbe, width=max(1, round(breite)))
    r = breite / 2
    for x, y in (a, b):
        zeichnung.ellipse([x - r, y - r, x + r, y + r], fill=farbe)


def pipette_bild(groesse: int) -> Image.Image:
    """Pipette schräg nach unten links: schwarz mit weißem Saum, damit sie auf hellen
    wie dunklen Bildern zu sehen ist; das Glasrohr bleibt weiß."""
    fein = 4  # überabgetastet zeichnen, dann glätten
    k = groesse * fein / 32
    bild = Image.new("RGBA", (groesse * fein,) * 2, (0, 0, 0, 0))
    zeichnung = ImageDraw.Draw(bild)

    def p(x, y):
        return x * k, y * k

    formen = [  # (von, bis, Breite) in Einheiten des 32er-Rasters
        (PIPETTE_SPITZE, (18, 13), 5),  # Glasrohr
        ((14.5, 9.5), (21.5, 16.5), 3),  # Ring
        ((19, 12), (25, 6), 7),  # Saugball
    ]
    saum = 1.25
    for farbe, extra in (((255, 255, 255, 255), 2 * saum), ((0, 0, 0, 255), 0)):
        for von, bis, breite in formen:
            _strich(zeichnung, p(*von), p(*bis), (breite + extra) * k, farbe)
    _strich(zeichnung, p(4, 27), p(16, 15), 2 * k, (255, 255, 255, 255))
    return bild.resize((groesse, groesse), Image.Resampling.BOX)


def cur_daten(bilder: list[tuple[Image.Image, tuple[int, int]]]) -> bytes:
    """Windows-Cursordatei (.cur) aus RGBA-Bildern mit je einem Messpunkt.

    Aufbau wie .ico, nur Typ 2 und der Messpunkt statt Ebenen und Farbtiefe; die
    Bilder liegen als 32-Bit-DIB (BGRA, unten zuerst) mit 1-Bit-Maske dahinter.
    """
    kopf = struct.pack("<HHH", 0, 2, len(bilder))
    eintraege, teile = [], []
    versatz = len(kopf) + 16 * len(bilder)
    for bild, (hx, hy) in bilder:
        w, h = bild.size
        px = np.asarray(bild.convert("RGBA"))[::-1]
        bgra = px[:, :, [2, 1, 0, 3]]
        zeile = (w + 31) // 32 * 4
        maske = np.zeros((h, zeile), np.uint8)
        bits = np.packbits(px[:, :, 3] == 0, axis=1)
        maske[:, : bits.shape[1]] = bits
        info = struct.pack(
            "<IiiHHIIiiII", 40, w, 2 * h, 1, 32, 0, bgra.size + maske.size, 0, 0, 0, 0
        )
        teil = info + bgra.tobytes() + maske.tobytes()
        eintraege.append(
            struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, hx, hy, len(teil), versatz)
        )
        teile.append(teil)
        versatz += len(teil)
    return kopf + b"".join(eintraege) + b"".join(teile)


def pipette_cur() -> bytes:
    return cur_daten(
        [
            (
                pipette_bild(g),
                (round(PIPETTE_SPITZE[0] * g / 32), round(PIPETTE_SPITZE[1] * g / 32)),
            )
            for g in PIPETTE_GROESSEN
        ]
    )


def pipette_zeiger_datei(ordner: Path) -> Path:
    """Schreibt den Pipetten-Zeiger nach ``ordner``; Tk lädt Zeiger nur aus Dateien.
    Der Name trägt eine Prüfsumme: Eine geänderte Zeichnung überschreibt nichts."""
    daten = pipette_cur()
    datei = ordner / f"pixelkorn_pipette_{hashlib.sha256(daten).hexdigest()[:12]}.cur"
    if not datei.is_file() or datei.read_bytes() != daten:
        pk.sicher_schreiben(datei, lambda ziel: ziel.write_bytes(daten))
    return datei


TIPP_VERZOEGERUNG_MS = 500
# Danach geht der Tipp von selbst: Er soll nicht über der Arbeitsfläche stehen bleiben.
TIPP_DAUER_MS = 10_000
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
    beim Ansteuern mit der Tab-Taste; verschwindet beim Verlassen, Klicken, mit Esc und
    nach TIPP_DAUER_MS.

    ``per_tastatur`` sagt, ob die letzte Eingabe von der Tastatur kam: Nur dann zeigt der
    Fokus den Tipp. Nach der Wahl aus einer Aufklappliste kehrt der Fokus sonst ins Feld
    zurück, und der Tipp bliebe stehen, bis man woanders hin tabbt."""

    def __init__(
        self,
        widget: tk.Widget,
        inhalt: str,
        farben: dict,
        breite: int,
        abstand: int,
        per_tastatur: Callable[[], bool] = lambda: True,
    ) -> None:
        self.widget = widget
        self.inhalt = inhalt
        self._farben = farben
        self._breite = breite
        self._abstand = abstand
        self.fenster: tk.Toplevel | None = None
        self._plan: str | None = None
        self._per_tastatur = per_tastatur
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
        self.verbergen()

    def _gedrueckt(self, _ereignis=None) -> None:
        self.verbergen()

    def _fokus(self, _ereignis=None) -> None:
        if self._per_tastatur():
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
        self._plan = self.widget.after(TIPP_DAUER_MS, self.verbergen)

    def verbergen(self, _ereignis=None) -> None:
        self._abbrechen()
        if self.fenster is not None:
            self.fenster.destroy()
            self.fenster = None


@dataclass(eq=False)
class Stand:
    """Die Einstellungen in einem Moment: Werte der Bedienelemente und die geladene Palette."""

    werte: dict[str, object]
    palette: pk.Palette | None
    # Zuschnitt der Vorlage (x, y, Breite, Höhe); gehört zum Bild, nicht zu den Einstellungen.
    zuschnitt: tuple[int, int, int, int] | None = None

    def gleich(self, anderer: Stand, ohne: tuple[str, ...] = ()) -> bool:
        # Die Palette zählt als dieselbe Datei, wenn es dasselbe geladene Objekt ist.
        return (self.palette is anderer.palette and self.zuschnitt == anderer.zuschnitt) and all(
            self.werte.get(n) == anderer.werte.get(n)
            for n in self.werte.keys() | anderer.werte.keys()
            if n not in ohne
        )


class Verlauf:
    """Stände für Rückgängig und Wiederholen, höchstens ``groesse``; der älteste fällt weg."""

    def __init__(self, stand: Stand, groesse: int = VERLAUF_MAX) -> None:
        self.staende = [stand]
        self.pos = 0
        self.groesse = groesse

    @property
    def aktuell(self) -> Stand:
        return self.staende[self.pos]

    def merken(self, stand: Stand) -> bool:
        """Neuer Schritt, falls sich etwas geändert hat; Wiederholbares verfällt dann."""
        if stand.gleich(self.aktuell):
            return False
        del self.staende[self.pos + 1 :]
        self.staende.append(stand)
        del self.staende[: max(0, len(self.staende) - self.groesse)]
        self.pos = len(self.staende) - 1
        return True

    def kann_zurueck(self) -> bool:
        return self.pos > 0

    def kann_vor(self) -> bool:
        return self.pos < len(self.staende) - 1

    def zurueck(self) -> Stand | None:
        if not self.kann_zurueck():
            return None
        self.pos -= 1
        return self.aktuell

    def vor(self) -> Stand | None:
        if not self.kann_vor():
            return None
        self.pos += 1
        return self.aktuell


ZELL_FELDER = ("zellen_an", "zell_b", "zell_h", "zell_farben", "zell_gemeinsam")
KACHEL_FELDER = (
    "kacheln_an",
    "kachel_b",
    "kachel_h",
    "kachel_unter",
    "kachel_farben",
    "kachel_gemeinsam",
)


class ProfilDialog:
    """Fenster für eigene Profile. Es entsteht, ohne zu warten – so lässt es sich auch im
    Test bedienen; ``zeigen`` macht es modal und gibt das gespeicherte Profil zurück."""

    def __init__(self, app: App, entwurf: ProfilEntwurf, kennung: str | None) -> None:
        self.app = app
        self.entwurf = entwurf
        self._anfang = copy.deepcopy(entwurf)
        self.kennung = kennung
        self.ergebnis: pk.Profil | None = None
        self.geloescht = False
        self._index = 0
        self._laden = False
        f = app.farben
        self.fenster = tk.Toplevel(app.root, bg=f["CARD"], padx=app._px(16), pady=app._px(12))
        self.fenster.withdraw()
        self.fenster.title(app.t("pd_titel_bearbeiten" if kennung else "pd_titel_neu"))
        self.fenster.transient(app.root)
        self.fenster.resizable(False, False)
        namen = ("name", "herkunft", "modus_name", "breite", "hoehe", "pixel_b", "pixel_h")
        namen += ("art", "bits_r", "bits_g", "bits_b", "gleichzeitig")
        namen += ZELL_FELDER + KACHEL_FELDER
        self.vars = {n: tk.StringVar(self.fenster) for n in namen}
        self._bauen()
        self.vars["name"].set(entwurf.name)
        self.vars["herkunft"].set(entwurf.herkunft)
        self._modus_laden(0)
        for var in self.vars.values():
            var.trace_add("write", self._geaendert)
        self.fenster.bind("<Escape>", lambda _e: self.abbrechen())
        self._pruefen()

    # ---------------------------------------------------------- Aufbau
    def _label(self, eltern, schluessel: str) -> tk.Label:
        f = self.app.farben
        return tk.Label(
            eltern, text=self.app.t(schluessel), font=FONT_SMALL, bg=f["CARD"], fg=f["TEXT"]
        )

    def _feld(self, eltern, name: str, breite: int) -> ttk.Entry:
        return ttk.Entry(eltern, textvariable=self.vars[name], width=breite, font=FONT_SMALL)

    def _bauen(self) -> None:
        app, f, fenster = self.app, self.app.farben, self.fenster
        kopf = tk.Frame(fenster, bg=f["CARD"])
        kopf.pack(fill="x")
        for zeile, (name, schluessel) in enumerate(
            (("name", "pd_name"), ("herkunft", "pd_herkunft"))
        ):
            self._label(kopf, schluessel).grid(row=zeile, column=0, sticky="w", padx=(0, 8), pady=2)
            feld = self._feld(kopf, name, 56)
            feld.grid(row=zeile, column=1, sticky="we", pady=2)
            if name == "name":
                self.name_feld = feld
        kopf.columnconfigure(1, weight=1)
        if self.entwurf.abgeleitet:
            tk.Label(
                fenster,
                text=app.t("pd_abgeleitet"),
                font=FONT_SMALL,
                bg=f["CARD"],
                fg=f["MUTED"],
                justify="left",
                anchor="w",
                wraplength=app._px(560),
            ).pack(fill="x", pady=(8, 0))
        mitte = tk.Frame(fenster, bg=f["CARD"])
        mitte.pack(fill="x", pady=(12, 0))
        self._liste_bauen(mitte)
        self._modus_bauen(mitte)
        fehler = tk.Frame(fenster, bg=f["CARD"])
        fehler.pack(fill="x", pady=(12, 0))
        # Das Zeichen trägt die Warnung, nicht die Farbe allein (Farbsehschwäche).
        self.fehler_zeichen = tk.Label(fehler, font=FONT_SMALL, bg=f["CARD"], fg=f["DANGER"])
        self.fehler_zeichen.pack(side="left", anchor="n")
        self.fehler_label = tk.Label(
            fehler,
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["TEXT"],
            justify="left",
            anchor="w",
            wraplength=app._px(540),
        )
        self.fehler_label.pack(side="left", fill="x", expand=True)
        unten = tk.Frame(fenster, bg=f["CARD"])
        unten.pack(fill="x", pady=(12, 0))
        app._knopf(unten, "pd_ordner", self.ordner_oeffnen, tipp=False).pack(side="left")
        # Nur ein gespeichertes eigenes Profil hat eine Datei, die sich löschen lässt.
        self.loeschen_knopf = None
        if self.kennung is not None:
            self.loeschen_knopf = app._knopf(unten, "pd_loeschen", self.loeschen)
            self.loeschen_knopf.pack(side="left", padx=(8, 0))
        app._knopf(unten, "antwort_abbrechen", self.abbrechen, tipp=False).pack(side="right")
        self.speichern_knopf = app._knopf(
            unten, "pd_speichern", self.speichern, "primary", tipp=False
        )
        self.speichern_knopf.pack(side="right", padx=(0, 8))

    def _liste_bauen(self, eltern) -> None:
        app, f = self.app, self.app.farben
        links = tk.Frame(eltern, bg=f["CARD"])
        links.pack(side="left", fill="y", padx=(0, 16))
        self._label(links, "pd_modi").pack(anchor="w")
        self.liste = tk.Listbox(
            links,
            height=9,
            width=26,
            exportselection=False,
            font=FONT_SMALL,
            bg=f["FIELD_BG"],
            fg=f["TEXT"],
            selectbackground=f["ACCENT"],
            selectforeground=f["ON_ACCENT"],
            highlightthickness=1,
            highlightbackground=f["BORDER"],
            highlightcolor=f["ACCENT"],
            relief="flat",
        )
        self.liste.pack(fill="y", expand=True, pady=(2, 6))
        self.liste.bind("<<ListboxSelect>>", self._liste_gewaehlt)
        knoepfe = tk.Frame(links, bg=f["CARD"])
        knoepfe.pack(fill="x")
        self.modus_knoepfe = {}
        for i, (schluessel, befehl) in enumerate(
            (
                ("pd_modus_neu", self.modus_neu),
                ("pd_modus_kopieren", self.modus_kopieren),
                ("pd_modus_entfernen", self.modus_entfernen),
                ("pd_modus_hoch", lambda: self.modus_verschieben(-1)),
                ("pd_modus_runter", lambda: self.modus_verschieben(1)),
            )
        ):
            knopf = app._knopf(knoepfe, schluessel, befehl)
            knopf.grid(row=i // 2, column=i % 2, sticky="we", padx=(0, 4), pady=(0, 4))
            self.modus_knoepfe[schluessel] = knopf
        knoepfe.columnconfigure((0, 1), weight=1)

    def _modus_bauen(self, eltern) -> None:
        f = self.app.farben
        rechts = tk.Frame(eltern, bg=f["CARD"])
        rechts.pack(side="left", fill="both", expand=True)
        self._label(rechts, "pd_modus_name").grid(row=0, column=0, sticky="w", pady=2)
        self._feld(rechts, "modus_name", 34).grid(row=0, column=1, sticky="we", pady=2)
        zahlen = tk.Frame(rechts, bg=f["CARD"])
        zahlen.grid(row=1, column=0, columnspan=2, sticky="w", pady=2)
        for name, schluessel in (("breite", "pd_breite"), ("hoehe", "pd_hoehe")):
            self._label(zahlen, schluessel).pack(side="left", padx=(0, 4))
            self._feld(zahlen, name, 6).pack(side="left", padx=(0, 12))
        form = tk.Frame(rechts, bg=f["CARD"])
        form.grid(row=2, column=0, columnspan=2, sticky="w", pady=2)
        self._label(form, "pd_pixelform").pack(side="left", padx=(0, 4))
        self._feld(form, "pixel_b", 4).pack(side="left")
        tk.Label(form, text=":", font=FONT_SMALL, bg=f["CARD"], fg=f["TEXT"]).pack(
            side="left", padx=4
        )
        self._feld(form, "pixel_h", 4).pack(side="left")
        arten = tk.Frame(rechts, bg=f["CARD"])
        arten.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 2))
        self._label(arten, "pd_art").pack(anchor="w")
        for art in ("palette", "farbraum", "bits"):
            ttk.Radiobutton(
                arten, text=self.app.t(f"pd_art_{art}"), value=art, variable=self.vars["art"]
            ).pack(anchor="w")
        self.farben_rahmen = tk.Frame(rechts, bg=f["CARD"])
        self.farben_rahmen.grid(row=4, column=0, columnspan=2, sticky="we", pady=2)
        self._label(self.farben_rahmen, "pd_farben").pack(anchor="w")
        self.farben_text = tk.Text(
            self.farben_rahmen,
            height=6,
            width=64,
            wrap="word",
            font=FONT_MONO,
            bg=f["FIELD_BG"],
            fg=f["TEXT"],
            insertbackground=f["TEXT"],
            highlightthickness=1,
            highlightbackground=f["BORDER"],
            highlightcolor=f["ACCENT"],
            relief="flat",
        )
        self.farben_text.pack(fill="x", pady=(2, 4))
        self.farben_text.bind("<<Modified>>", self._text_geaendert)
        # Tab soll weiterspringen, nicht ein Tabzeichen in die Farbliste schreiben.
        self.farben_text.bind("<Tab>", lambda e: (e.widget.tk_focusNext().focus_set(), "break")[1])
        quellen = tk.Frame(self.farben_rahmen, bg=f["CARD"])
        quellen.pack(anchor="w")
        self.app._knopf(quellen, "pd_aus_datei", self.farben_aus_datei, tipp=False).pack(
            side="left"
        )
        self.ergebnis_knopf = self.app._knopf(
            quellen, "pd_aus_ergebnis", self.farben_aus_ergebnis, tipp=False
        )
        self.ergebnis_knopf.pack(side="left", padx=(8, 0))
        ergebnis = self.app.ergebnis
        if ergebnis is None or ergebnis.palette is None or not len(ergebnis.palette):
            self.ergebnis_knopf.configure(state="disabled")
        self.bits_rahmen = tk.Frame(rechts, bg=f["CARD"])
        self.bits_rahmen.grid(row=5, column=0, columnspan=2, sticky="w", pady=2)
        self._label(self.bits_rahmen, "pd_bits").pack(side="left", padx=(0, 4))
        for name in ("bits_r", "bits_g", "bits_b"):
            self._feld(self.bits_rahmen, name, 3).pack(side="left", padx=(0, 4))
        self.gleich_rahmen = tk.Frame(rechts, bg=f["CARD"])
        self.gleich_rahmen.grid(row=6, column=0, columnspan=2, sticky="w", pady=2)
        self._label(self.gleich_rahmen, "pd_gleichzeitig").pack(side="left", padx=(0, 4))
        self._feld(self.gleich_rahmen, "gleichzeitig", 6).pack(side="left")
        self._zellen_bauen(rechts)
        self._kacheln_bauen(rechts)
        rechts.columnconfigure(1, weight=1)

    def _zellen_bauen(self, rechts) -> None:
        f = self.app.farben
        self.zell_rahmen = tk.Frame(rechts, bg=f["CARD"])
        self.zell_rahmen.grid(row=7, column=0, columnspan=2, sticky="we", pady=(8, 2))
        ttk.Checkbutton(
            self.zell_rahmen,
            text=self.app.t("pd_zellen"),
            variable=self.vars["zellen_an"],
            onvalue="1",
            offvalue="0",
        ).pack(anchor="w")
        zeile = tk.Frame(self.zell_rahmen, bg=f["CARD"])
        zeile.pack(anchor="w", pady=(2, 0))
        self._label(zeile, "pd_zelle").pack(side="left", padx=(0, 4))
        self.zell_felder = [self._feld(zeile, "zell_b", 3)]
        self.zell_felder[0].pack(side="left")
        tk.Label(zeile, text="×", font=FONT_SMALL, bg=f["CARD"], fg=f["TEXT"]).pack(
            side="left", padx=4
        )
        self.zell_felder.append(self._feld(zeile, "zell_h", 3))
        self.zell_felder[-1].pack(side="left", padx=(0, 12))
        for name, schluessel in (
            ("zell_farben", "pd_zell_farben"),
            ("zell_gemeinsam", "pd_zell_gemeinsam"),
        ):
            self._label(zeile, schluessel).pack(side="left", padx=(0, 4))
            feld = self._feld(zeile, name, 3)
            feld.pack(side="left", padx=(0, 12))
            self.zell_felder.append(feld)
        self.zell_gruppen_label = tk.Label(
            self.zell_rahmen,
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["MUTED"],
            justify="left",
            anchor="w",
            wraplength=self.app._px(480),
        )

    def _kacheln_bauen(self, rechts) -> None:
        f = self.app.farben
        self.kachel_rahmen = tk.Frame(rechts, bg=f["CARD"])
        self.kachel_rahmen.grid(row=8, column=0, columnspan=2, sticky="we", pady=(8, 2))
        ttk.Checkbutton(
            self.kachel_rahmen,
            text=self.app.t("pd_kacheln"),
            variable=self.vars["kacheln_an"],
            onvalue="1",
            offvalue="0",
        ).pack(anchor="w")
        zeile = tk.Frame(self.kachel_rahmen, bg=f["CARD"])
        zeile.pack(anchor="w", pady=(2, 0))
        self._label(zeile, "pd_kachel").pack(side="left", padx=(0, 4))
        self.kachel_felder = [self._feld(zeile, "kachel_b", 3)]
        self.kachel_felder[0].pack(side="left")
        tk.Label(zeile, text="×", font=FONT_SMALL, bg=f["CARD"], fg=f["TEXT"]).pack(
            side="left", padx=4
        )
        self.kachel_felder.append(self._feld(zeile, "kachel_h", 3))
        self.kachel_felder[-1].pack(side="left", padx=(0, 12))
        zeile2 = tk.Frame(self.kachel_rahmen, bg=f["CARD"])
        zeile2.pack(anchor="w", pady=(2, 0))
        for name, schluessel in (
            ("kachel_unter", "pd_kachel_unter"),
            ("kachel_farben", "pd_kachel_farben"),
            ("kachel_gemeinsam", "pd_zell_gemeinsam"),
        ):
            self._label(zeile2, schluessel).pack(side="left", padx=(0, 4))
            feld = self._feld(zeile2, name, 3)
            feld.pack(side="left", padx=(0, 12))
            self.kachel_felder.append(feld)
        # Mit Kachelregel folgt „Farben gleichzeitig“ aus den Feldern; das Ergebnis steht hier.
        self.kachel_gesamt_label = tk.Label(
            self.kachel_rahmen, font=FONT_SMALL, bg=f["CARD"], fg=f["MUTED"], anchor="w"
        )
        self.kachel_gesamt_label.pack(fill="x", pady=(2, 0))

    # ---------------------------------------------------------- Zustand
    def _modus_laden(self, index: int) -> None:
        self._index = index
        m = self.entwurf.modi[index]
        self._laden = True
        try:
            for name in ("breite", "hoehe", "pixel_b", "pixel_h", "art", "gleichzeitig"):
                self.vars[name].set(getattr(m, name))
            for name in ("bits_r", "bits_g", "bits_b", *ZELL_FELDER[1:], *KACHEL_FELDER[1:]):
                self.vars[name].set(getattr(m, name))
            self.vars["zellen_an"].set("1" if m.zellen_an else "0")
            self.vars["kacheln_an"].set("1" if m.kacheln_an else "0")
            self.vars["modus_name"].set(m.name)
            self.farben_text.delete("1.0", "end")
            self.farben_text.insert("1.0", m.farben)
            self.farben_text.edit_modified(False)
        finally:
            self._laden = False
        self._anzeigen()

    def _modus_schreiben(self) -> None:
        m = self.entwurf.modi[self._index]
        m.name = self.vars["modus_name"].get()
        for name in ("breite", "hoehe", "pixel_b", "pixel_h", "art", "gleichzeitig"):
            setattr(m, name, self.vars[name].get())
        for name in ("bits_r", "bits_g", "bits_b", *ZELL_FELDER[1:], *KACHEL_FELDER[1:]):
            setattr(m, name, self.vars[name].get())
        m.zellen_an = self.vars["zellen_an"].get() == "1"
        m.kacheln_an = self.vars["kacheln_an"].get() == "1"
        m.farben = self.farben_text.get("1.0", "end-1c")

    def _geaendert(self, *_a) -> None:
        if self._laden:
            return
        self.entwurf.name = self.vars["name"].get()
        self.entwurf.herkunft = self.vars["herkunft"].get()
        self._modus_schreiben()
        self._anzeigen()
        self._pruefen()

    def _text_geaendert(self, _e=None) -> None:
        if self.farben_text.edit_modified():
            self.farben_text.edit_modified(False)
            self._geaendert()

    def _anzeigen(self) -> None:
        modi = self.entwurf.modi
        namen = [
            m.name.strip() or self.app.t("pd_modus_ohne_name", nummer=i)
            for i, m in enumerate(modi, 1)
        ]
        if list(self.liste.get(0, "end")) != namen:
            self.liste.delete(0, "end")
            self.liste.insert("end", *namen)
        self.liste.selection_clear(0, "end")
        self.liste.selection_set(self._index)
        self.liste.activate(self._index)
        self.liste.see(self._index)
        voll = len(modi) >= pk.MAX_PROFIL_MODI
        zustaende = {
            "pd_modus_neu": not voll,
            "pd_modus_kopieren": not voll,
            "pd_modus_entfernen": len(modi) > 1,
            "pd_modus_hoch": self._index > 0,
            "pd_modus_runter": self._index < len(modi) - 1,
        }
        for schluessel, an in zustaende.items():
            self.modus_knoepfe[schluessel].configure(state="normal" if an else "disabled")
        art = self.vars["art"].get()
        kacheln_an = self.vars["kacheln_an"].get() == "1"
        for rahmen, sichtbar in (
            (self.farben_rahmen, art != "bits"),
            (self.bits_rahmen, art == "bits"),
            (self.gleich_rahmen, art != "palette" and not kacheln_an),
            (self.zell_rahmen, art == "palette"),
            (self.kachel_rahmen, art != "palette"),
        ):
            if sichtbar:
                rahmen.grid()
            else:
                rahmen.grid_remove()
        m = self.entwurf.modi[self._index]
        zustand = ["!disabled"] if self.vars["zellen_an"].get() == "1" else ["disabled"]
        for feld in self.zell_felder:
            feld.state(zustand)
        for feld in self.kachel_felder:
            feld.state(["!disabled"] if kacheln_an else ["disabled"])
        if kacheln_an:
            gesamt = kachel_gesamt(m)
            self.kachel_gesamt_label.configure(
                text=self.app.t("pd_kachel_offen")
                if gesamt is None
                else self.app.t("pd_kachel_gesamt", anzahl=gesamt)
            )
            self.kachel_gesamt_label.pack(fill="x", pady=(2, 0))
        else:
            self.kachel_gesamt_label.pack_forget()
        if m.zell_gruppen:
            self.zell_gruppen_label.configure(
                text=self.app.t("pd_zell_gruppen", anzahl=len(m.zell_gruppen))
            )
            self.zell_gruppen_label.pack(fill="x", pady=(2, 0))
        else:
            self.zell_gruppen_label.pack_forget()

    def _fehler_zeigen(self, meldung: str | None) -> None:
        self.fehler_zeichen.configure(text="" if meldung is None else "▲")
        self.fehler_label.configure(text=meldung or "")

    def _pruefen(self) -> pk.Profil | None:
        try:
            profil, fehler = entwurf_pruefen(self.entwurf)
        except Exception as grund:
            # Hinter dem Dialog bliebe die Meldung unsichtbar, „Speichern“ womöglich frei.
            log.exception("Profilentwurf nicht prüfbar")
            profil, fehler = None, _zweisprachig("pd_fehler_intern", grund=grund)
        self._fehler_zeigen(None if fehler is None else fehler.text(self.app.sprache))
        self.speichern_knopf.configure(state="normal" if profil is not None else "disabled")
        return profil

    # ---------------------------------------------------------- Modi
    def _liste_gewaehlt(self, _e=None) -> None:
        auswahl = self.liste.curselection()
        if auswahl and auswahl[0] != self._index:
            self._modus_laden(auswahl[0])

    def _modus_einfuegen(self, index: int, modus: ModusEntwurf) -> None:
        self.entwurf.modi.insert(index, modus)
        self._modus_laden(index)
        self._pruefen()

    def modus_neu(self) -> None:
        self._modus_einfuegen(len(self.entwurf.modi), ModusEntwurf())

    def modus_kopieren(self) -> None:
        # Tief kopiert: Die Farbgruppen sind Listen und dürfen nicht geteilt werden.
        self._modus_einfuegen(self._index + 1, copy.deepcopy(self.entwurf.modi[self._index]))

    def modus_entfernen(self) -> None:
        if len(self.entwurf.modi) > 1:
            del self.entwurf.modi[self._index]
            self._modus_laden(min(self._index, len(self.entwurf.modi) - 1))
            self._pruefen()

    def modus_verschieben(self, schritt: int) -> None:
        ziel = self._index + schritt
        modi = self.entwurf.modi
        if 0 <= ziel < len(modi):
            modi[self._index], modi[ziel] = modi[ziel], modi[self._index]
            self._modus_laden(ziel)
            self._pruefen()

    # ---------------------------------------------------------- Farben
    def _farben_setzen(self, farben: np.ndarray) -> None:
        self.farben_text.delete("1.0", "end")
        self.farben_text.insert("1.0", farben_als_text(farben))
        self._text_geaendert()

    def farben_aus_datei(self) -> None:
        muster = " ".join(f"*{e}" for e in pk.PALETTENFORMATE)
        pfad = filedialog.askopenfilename(
            parent=self.fenster,
            filetypes=[
                (self.app.t("dateityp_paletten"), muster),
                (self.app.t("dateityp_alle"), "*.*"),
            ],
        )
        if not pfad:
            return
        try:
            farben = pk.palette_laden(pfad).farben
        except pk.PixelkornFehler as fehler:
            self._fehler_zeigen(fehler.text(self.app.sprache))
            return
        self._farben_setzen(farben)

    def farben_aus_ergebnis(self) -> None:
        ergebnis = self.app.ergebnis
        if ergebnis is not None and ergebnis.palette is not None and len(ergebnis.palette):
            self._farben_setzen(ergebnis.palette)

    # ---------------------------------------------------------- Abschluss
    def ordner_oeffnen(self) -> None:
        ordner = app_ordner() / PROFIL_ORDNER
        try:
            ordner.mkdir(parents=True, exist_ok=True)
            os.startfile(ordner)
        except OSError as grund:
            log.error("Profilordner nicht zu öffnen: %s", grund)
            self._fehler_zeigen(self.app.t("pd_fehler_ordner", grund=grund))

    def speichern(self) -> None:
        if self._pruefen() is None:
            return
        try:
            self.ergebnis = profil_ablegen(
                self.entwurf, app_ordner() / PROFIL_ORDNER, self.app.profile, self.kennung
            )
        except Exception as fehler:
            log.error("Profil nicht gespeichert: %s", fehler, exc_info=True)
            grund = (
                fehler.text(self.app.sprache) if isinstance(fehler, pk.PixelkornFehler) else fehler
            )
            self._fehler_zeigen(self.app.t("pd_fehler_speichern", grund=grund))
            return
        self.fenster.destroy()

    def _fragen(self, titel: str, inhalt: str, antworten: list[tuple[str, str]]) -> str | None:
        """Frage über dem Dialog; None auch, wenn der Dialog währenddessen zuging."""
        antwort = self.app._fragen(titel, inhalt, antworten)
        if not self.fenster.winfo_exists():
            return None
        # Die Frage hat Fokussperre und Kürzelsperre an sich genommen.
        self.app._frage_fenster = self.fenster
        if self.fenster.winfo_viewable():
            self.fenster.grab_set()
        return antwort

    def _loeschfehler(self, fehler: Exception) -> None:
        log.error("Profil nicht gelöscht: %s", fehler)
        grund = fehler.text(self.app.sprache) if isinstance(fehler, pk.PixelkornFehler) else fehler
        self._fehler_zeigen(self.app.t("pd_fehler_loeschen", grund=grund))

    def loeschen(self) -> None:
        ordner = app_ordner() / PROFIL_ORDNER
        try:
            datei = profil_datei(ordner, self.kennung).name
        except (OSError, pk.PixelkornFehler) as fehler:
            self._loeschfehler(fehler)
            return
        antwort = self._fragen(
            self.app.t("pd_frage_loeschen_titel"),
            self.app.t("pd_frage_loeschen", name=self._anfang.name, datei=datei),
            [("loeschen", "antwort_loeschen")],
        )
        if antwort != "loeschen":
            return
        try:
            profil_loeschen(ordner, self.kennung)
        except (OSError, pk.PixelkornFehler) as fehler:
            self._loeschfehler(fehler)
            return
        self.geloescht = True
        self.fenster.destroy()

    def abbrechen(self) -> None:
        if self.entwurf != self._anfang:
            antwort = self._fragen(
                self.app.t("pd_frage_verwerfen_titel"),
                self.app.t("pd_frage_verwerfen"),
                [("verwerfen", "antwort_verwerfen")],
            )
            if antwort != "verwerfen":
                return
        self.fenster.destroy()

    def zeigen(self) -> pk.Profil | None:
        app, fenster = self.app, self.fenster
        fenster.protocol("WM_DELETE_WINDOW", self.abbrechen)
        fenster.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - fenster.winfo_reqwidth()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - fenster.winfo_reqheight()) // 3
        fenster.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        # Solange das Fenster offen ist, schweigen die Kürzel des Hauptfensters.
        app._frage_fenster = fenster
        try:
            fenster.deiconify()
            fenster.grab_set()
            self.name_feld.focus_set()
            app.root.wait_window(fenster)
        finally:
            app._frage_fenster = None
            if fenster.winfo_exists():
                fenster.destroy()
        return self.ergebnis


class StapelDialog:
    """Fenster für den Stapel: Bilder, Zielordner, Ausgabe; rechnet im Hintergrund.
    Nicht modal – die Einstellungen gelten so, wie sie beim Start sind."""

    def __init__(self, app: App) -> None:
        self.app = app
        self.eingaben: list[Path] = []
        self.laeuft = False
        self.abbrechen_signal = threading.Event()
        self.bericht: StapelBericht | None = None
        self.platzhalter = Platzhalter()
        self.ablage: DateiAblage | None = None
        # Im Test läuft die Arbeit gleich hier statt in einem eigenen Faden.
        self.starten: Callable[[Callable[[], None]], None] = self._faden_starten
        f = app.farben
        self.fenster = tk.Toplevel(app.root, bg=f["CARD"], padx=app._px(16), pady=app._px(12))
        self.fenster.withdraw()
        self.fenster.title(app.t("st_titel"))
        self.fenster.transient(app.root)
        ordner = app.config.get("stapel_ordner") or app.config.get("ordner") or str(Path.home())
        self.vars = {
            "ordner": tk.StringVar(self.fenster, ordner),
            "gemeinsam": tk.StringVar(self.fenster, "0"),
            "ausgabe": tk.StringVar(self.fenster, "einzeln"),
            "spalten": tk.StringVar(self.fenster, "8"),
            "abstand": tk.StringVar(self.fenster, "0"),
        }
        self._bauen()
        self.vars["ausgabe"].trace_add("write", lambda *_a: self._zustand())
        self.fenster.protocol("WM_DELETE_WINDOW", self.schliessen)
        self.fenster.bind("<Escape>", lambda _e: self.schliessen())
        self.fenster.bind("<FocusIn>", lambda _e: self._zustand(), add="+")
        self._liste_zeigen()
        self._zustand()

    # ---------------------------------------------------------- Aufbau
    def _label(self, eltern, schluessel: str, farbe: str = "TEXT") -> tk.Label:
        f = self.app.farben
        return tk.Label(
            eltern,
            text=self.app.t(schluessel),
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f[farbe],
            anchor="w",
            justify="left",
        )

    def _bauen(self) -> None:
        app, f, fenster = self.app, self.app.farben, self.fenster
        self._label(fenster, "st_dateien").pack(anchor="w")
        rahmen = tk.Frame(fenster, bg=f["CARD"])
        rahmen.pack(fill="both", expand=True, pady=(2, 4))
        self.liste = tk.Listbox(
            rahmen,
            height=8,
            width=56,
            selectmode="extended",
            exportselection=False,
            font=FONT_SMALL,
            bg=f["FIELD_BG"],
            fg=f["TEXT"],
            selectbackground=f["ACCENT"],
            selectforeground=f["ON_ACCENT"],
            highlightthickness=1,
            highlightbackground=f["BORDER"],
            highlightcolor=f["ACCENT"],
            relief="flat",
        )
        rollen = ttk.Scrollbar(rahmen, orient="vertical", command=self.liste.yview)
        self.liste.configure(yscrollcommand=rollen.set)
        self.liste.pack(side="left", fill="both", expand=True)
        rollen.pack(side="left", fill="y")
        self.liste.bind("<Delete>", lambda _e: self.entfernen())
        self.liste_label = self._label(fenster, "st_leer", "MUTED")
        self.liste_label.pack(fill="x")
        knoepfe = tk.Frame(fenster, bg=f["CARD"])
        knoepfe.pack(fill="x", pady=(4, 8))
        self.hinzufuegen_knopf = app._knopf(knoepfe, "st_hinzufuegen", self.hinzufuegen_waehlen)
        self.hinzufuegen_knopf.pack(side="left")
        self.entfernen_knopf = app._knopf(knoepfe, "st_entfernen", self.entfernen)
        self.entfernen_knopf.pack(side="left", padx=(8, 0))
        self.leeren_knopf = app._knopf(knoepfe, "st_leeren", self.leeren)
        self.leeren_knopf.pack(side="left", padx=(8, 0))

        raster = tk.Frame(fenster, bg=f["CARD"])
        raster.pack(fill="x")
        self._label(raster, "st_ordner").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        self.ordner_feld = ttk.Entry(
            raster, textvariable=self.vars["ordner"], width=44, font=FONT_SMALL
        )
        self.ordner_feld.grid(row=0, column=1, sticky="we", pady=2)
        self.ordner_knopf = app._knopf(raster, "st_ordner_waehlen", self.ordner_waehlen)
        self.ordner_knopf.grid(row=0, column=2, padx=(8, 0), pady=2)
        self._label(raster, "st_ausgabe").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=2)
        self.ausgabe_wahl = ttk.Combobox(
            raster,
            state="readonly",
            width=30,
            font=FONT_SMALL,
            values=[app.t(f"st_{n}") for n in ("einzeln", "beides", "nur_sheet")],
        )
        self.ausgabe_wahl.current(0)
        self.ausgabe_wahl.grid(row=1, column=1, sticky="w", pady=2)
        self.ausgabe_wahl.bind(
            "<<ComboboxSelected>>",
            lambda _e: self.vars["ausgabe"].set(STAPEL_AUSGABEN[self.ausgabe_wahl.current()]),
        )
        app._tipp("st_ausgabe", self.ausgabe_wahl)
        sheet = tk.Frame(raster, bg=f["CARD"])
        sheet.grid(row=2, column=1, sticky="w", pady=2)
        self.sheet_felder = []
        for name, oben in (("spalten", pk.MAX_SHEET_SPALTEN), ("abstand", pk.MAX_SHEET_ABSTAND)):
            self._label(sheet, f"st_{name}").pack(side="left", padx=(0, 4))
            feld = ttk.Spinbox(
                sheet,
                from_=0 if name == "abstand" else 1,
                to=oben,
                textvariable=self.vars[name],
                width=6,
                font=FONT_SMALL,
            )
            feld.pack(side="left", padx=(0, 12))
            app._tipp(f"st_{name}", feld)
            self.sheet_felder.append(feld)
        raster.columnconfigure(1, weight=1)
        self.gemeinsam_haken = ttk.Checkbutton(
            fenster,
            text=app.t("st_gemeinsam"),
            variable=self.vars["gemeinsam"],
            onvalue="1",
            offvalue="0",
        )
        self.gemeinsam_haken.pack(anchor="w", pady=(6, 0))
        app._tipp("st_gemeinsam", self.gemeinsam_haken)
        hinweis = self._label(fenster, "st_hinweis", "MUTED")
        hinweis.configure(wraplength=app._px(440))
        hinweis.pack(fill="x", pady=(6, 0))

        self.fortschritt = ttk.Progressbar(fenster, mode="determinate", maximum=1)
        self.fortschritt.pack(fill="x", pady=(10, 2))
        self.status_label = self._label(fenster, "st_leer_ohne_ablage")
        self.status_label.configure(text="", wraplength=app._px(440))
        self.status_label.pack(fill="x")
        self.fehler_liste = tk.Text(
            fenster,
            height=0,
            width=56,
            font=FONT_SMALL,
            bg=f["FIELD_BG"],
            fg=f["TEXT"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=f["BORDER"],
            wrap="word",
        )
        self.fehler_liste.configure(state="disabled")

        unten = tk.Frame(fenster, bg=f["CARD"])
        unten.pack(fill="x", pady=(12, 0))
        self.schliessen_knopf = app._knopf(unten, "st_schliessen", self.schliessen, tipp=False)
        self.schliessen_knopf.pack(side="right")
        self.start_knopf = app._knopf(unten, "st_starten", self.start, "primary", tipp=False)
        self.start_knopf.pack(side="right", padx=(0, 8))

    def zeigen(self) -> None:
        fenster = self.fenster
        fenster.update_idletasks()
        root = self.app.root
        x = root.winfo_rootx() + (root.winfo_width() - fenster.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - fenster.winfo_reqheight()) // 3
        fenster.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        fenster.deiconify()
        fenster.lift()
        self.hinzufuegen_knopf.focus_set()
        if self.app.ablage is not None:
            try:
                fenster.update_idletasks()
                self.ablage = DateiAblage(
                    int(fenster.wm_frame(), 16),
                    lambda p: self.app._ereignisse.put(("stapel_ablage", self, p)),
                )
            except Exception:  # noqa: BLE001 – ohne Ablage bleibt „Hinzufügen …“
                log.exception("Drag & Drop im Stapel nicht verfügbar")
        self._liste_zeigen()

    # ---------------------------------------------------------- Liste
    def _liste_zeigen(self) -> None:
        self.liste.delete(0, "end")
        for pfad in self.eingaben:
            self.liste.insert("end", pk.lesbar(str(pfad)))
        if self.eingaben:
            inhalt = self.app.t("st_anzahl", anzahl=len(self.eingaben))
        else:
            inhalt = self.app.t("st_leer" if self.ablage is not None else "st_leer_ohne_ablage")
        self.liste_label.configure(text=inhalt)
        self._zustand()

    def hinzufuegen(self, pfade: Sequence[Path]) -> None:
        self.eingaben, keine_bilder, zu_viele = stapel_aufnehmen(self.eingaben, pfade)
        self._liste_zeigen()
        if zu_viele:
            self._melden(self.app.t("st_fehler_zu_viele", anzahl=pk.MAX_STAPEL, weg=zu_viele))
        elif keine_bilder and len(pfade) == keine_bilder:
            self._melden(self.app.t("st_fehler_keine_bilder"))

    def hinzufuegen_waehlen(self) -> None:
        muster = " ".join(f"*{e}" for e in BILDENDUNGEN)
        pfade = filedialog.askopenfilenames(
            parent=self.fenster,
            initialdir=self.app.config.get("ordner") or None,
            filetypes=[
                (self.app.t("dateityp_bilder"), muster),
                (self.app.t("dateityp_alle"), "*.*"),
            ],
        )
        if pfade:
            self.app.config["ordner"] = str(Path(pfade[0]).parent)
            self.hinzufuegen([Path(p) for p in pfade])

    def entfernen(self) -> None:
        if self.laeuft:
            return
        weg = set(self.liste.curselection())
        self.eingaben = [p for i, p in enumerate(self.eingaben) if i not in weg]
        self._liste_zeigen()

    def leeren(self) -> None:
        if self.laeuft:
            return
        self.eingaben = []
        self._liste_zeigen()

    def ordner_waehlen(self) -> None:
        ordner = filedialog.askdirectory(
            parent=self.fenster, initialdir=self.vars["ordner"].get() or None, mustexist=True
        )
        if ordner:
            self.vars["ordner"].set(ordner)

    # ---------------------------------------------------------- Zustand
    def _gemeinsam_moeglich(self) -> bool:
        werte = self.app.vars
        return werte["farben_modus"].get() == "anzahl" and not werte["profil"].get()

    def _zustand(self) -> None:
        if not self.fenster.winfo_exists():
            return
        frei = "disabled" if self.laeuft else "normal"
        for knopf in (self.hinzufuegen_knopf, self.ordner_knopf, self.start_knopf):
            knopf.configure(state=frei)
        for knopf in (self.entfernen_knopf, self.leeren_knopf):
            knopf.configure(state="normal" if self.eingaben and not self.laeuft else "disabled")
        self.ordner_feld.state(["disabled" if self.laeuft else "!disabled"])
        self.ausgabe_wahl.state(["disabled" if self.laeuft else "!disabled"])
        sheet_an = self.vars["ausgabe"].get() != "einzeln" and not self.laeuft
        for feld in self.sheet_felder:
            feld.state(["!disabled" if sheet_an else "disabled"])
        moeglich = self._gemeinsam_moeglich()
        if not moeglich:
            self.vars["gemeinsam"].set("0")
        self.gemeinsam_haken.state(["!disabled" if moeglich and not self.laeuft else "disabled"])
        schluessel = "st_abbrechen" if self.laeuft else "st_schliessen"
        self.schliessen_knopf.configure(text=self.app.t(schluessel))

    def _melden(self, inhalt: str, fehler: bool = True) -> None:
        f = self.app.farben
        self.status_label.configure(text=inhalt, fg=f["DANGER" if fehler else "TEXT"])

    def _zahl(self, name: str, unten: int, oben: int) -> int:
        try:
            zahl = int(self.vars[name].get().strip())
        except ValueError:
            zahl = None
        if zahl is None or not unten <= zahl <= oben:
            raise _zweisprachig("st_fehler_zahl", f"st_{name}", unten=unten, oben=oben)
        return zahl

    def auftrag(self) -> StapelAuftrag:
        """Der Auftrag aus Liste, Dialog und den aktuellen Reglern; Fehler als PixelkornFehler."""
        app = self.app
        if not self.eingaben:
            raise _zweisprachig("st_fehler_keine")
        ordner = Path(self.vars["ordner"].get().strip())
        if not str(ordner).strip() or not ordner.is_dir():
            raise _zweisprachig("st_fehler_ordner", ordner=pk.lesbar(str(ordner)))
        ausgabe = self.vars["ausgabe"].get()
        spalten = abstand = 0
        if ausgabe != "einzeln":
            spalten = self._zahl("spalten", 1, pk.MAX_SHEET_SPALTEN)
            abstand = self._zahl("abstand", 0, pk.MAX_SHEET_ABSTAND)
        gemeinsam = self.vars["gemeinsam"].get() == "1"
        if gemeinsam and not self._gemeinsam_moeglich():
            raise _zweisprachig("st_fehler_gemeinsam")
        werte = app.werte()
        e = einstellungen_aus(werte, app.palette, app.profile)
        faktor = _ganzzahl(werte, "skalieren", 1, 64, "skalieren")
        faktoren = (faktor, faktor)
        if werte["bildschirm"] and e.modus is not None:
            faktoren = pk.bildschirm_faktoren(e.modus.pixelform, faktor)
        return StapelAuftrag(
            list(self.eingaben),
            ordner,
            e,
            faktoren,
            bool(werte["indiziert"]),
            gemeinsam,
            ausgabe,
            spalten,
            abstand,
        )

    # ---------------------------------------------------------- Ablauf
    def start(self) -> None:
        if self.laeuft:
            return
        try:
            auftrag = self.auftrag()
        except pk.PixelkornFehler as fehler:
            self._melden(fehler.text(self.app.sprache))
            return
        self.app.config["stapel_ordner"] = str(auftrag.ordner)
        self.laeuft = True
        self.bericht = None
        self.abbrechen_signal = threading.Event()
        self.fortschritt.configure(maximum=len(auftrag.eingaben), value=0)
        self._fehler_zeigen([])
        self._melden("", fehler=False)
        self._zustand()
        signal = self.abbrechen_signal
        platzhalter = self.platzhalter
        ereignisse = self.app._ereignisse

        def arbeit() -> None:
            try:
                bericht = stapel_ausfuehren(
                    auftrag,
                    lambda schritt, nr, gesamt: ereignisse.put(
                        ("stapel", self, "schritt", (schritt, nr, gesamt))
                    ),
                    signal,
                    platzhalter,
                )
            except Exception as fehler:  # noqa: BLE001 – sonst bliebe der Dialog „läuft“
                log.exception("Stapel gescheitert")
                bericht = StapelBericht(fehler=[("", fehler)])
            ereignisse.put(("stapel", self, "fertig", bericht))

        try:
            self.starten(arbeit)
        except Exception as fehler:  # noqa: BLE001 – Faden nicht startbar
            log.exception("Stapel nicht gestartet")
            self.laeuft = False
            self._zustand()
            self._melden(fehler_meldung(fehler, self.app.sprache))

    def _faden_starten(self, arbeit: Callable[[], None]) -> None:
        faden = threading.Thread(target=arbeit, daemon=True)
        app = self.app
        app._speicherfaeden = [t for t in app._speicherfaeden if t.is_alive()] + [faden]
        faden.start()

    def ereignis(self, art: str, daten: object) -> None:
        if not self.fenster.winfo_exists():
            return
        if art == "schritt":
            schritt, nr, gesamt = daten
            if self.abbrechen_signal.is_set():
                return
            schluessel = {"palette": "st_palette_laeuft", "bild": "st_laeuft"}.get(
                schritt, "st_sheet_laeuft"
            )
            self.fortschritt.configure(maximum=gesamt, value=nr - 1 if schritt != "sheet" else nr)
            self._melden(self.app.t(schluessel, nr=nr, gesamt=gesamt), fehler=False)
        elif art == "fertig":
            self._fertig(daten)

    def _fertig(self, bericht: StapelBericht) -> None:
        self.laeuft = False
        self.bericht = bericht
        t = self.app.t
        gespeichert = len(bericht.gespeichert)
        if bericht.abgebrochen:
            inhalt = t("st_abgebrochen", gespeichert=gespeichert, fehler=len(bericht.fehler))
        else:
            inhalt = t("st_fertig", gespeichert=gespeichert, fehler=len(bericht.fehler))
            self.fortschritt.configure(value=self.fortschritt.cget("maximum"))
        if bericht.sheet is not None:
            inhalt += " " + t("st_sheet_fertig", datei=pk.lesbar(bericht.sheet.name))
        self._melden(inhalt, fehler=bool(bericht.fehler))
        self._fehler_zeigen(bericht.fehler)
        self._zustand()

    def _fehler_zeigen(self, fehler: Sequence[tuple[str, Exception]]) -> None:
        sprache = self.app.sprache
        zeilen = [
            f"{pk.lesbar(name)}: {fehler_meldung(grund, sprache)}"
            if name
            else fehler_meldung(grund, sprache)
            for name, grund in fehler
        ]
        liste = self.fehler_liste
        liste.configure(state="normal")
        liste.delete("1.0", "end")
        if zeilen:
            liste.insert("end", f"{self.app.t('st_gescheitert')}:\n" + "\n".join(zeilen))
            liste.configure(height=min(len(zeilen) + 1, 8))
            liste.pack(fill="x", pady=(6, 0), before=self.schliessen_knopf.master)
        else:
            liste.pack_forget()
        liste.configure(state="disabled")

    def schliessen(self) -> None:
        if self.laeuft:
            # Abbrechen statt schließen: Das laufende Bild wird fertig, dann endet der Stapel.
            self.abbrechen_signal.set()
            self._melden(self.app.t("st_bricht_ab"), fehler=False)
            return
        if self.ablage is not None:
            self.ablage.loesen()
            self.ablage = None
        if self.app.stapel_dialog is self:
            self.app.stapel_dialog = None
        self.fenster.destroy()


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
        # Nur eine Ansicht: nicht in den Werten, also weder in Voreinstellungen noch im Verlauf.
        self.crt = tk.BooleanVar(root, value=self.config.get("crt") is True)
        crt = crt_werte_bereinigen(self.config.get("crt_werte"))
        self.crt_vars: dict[str, tk.Variable] = {
            "crt_scanlines": tk.IntVar(root, value=crt["scanlines"]),
            "crt_maske": tk.StringVar(root, value=crt["maske"]),
            "crt_leuchten": tk.IntVar(root, value=crt["leuchten"]),
        }
        for var in self.crt_vars.values():
            var.trace_add("write", lambda *_a: self.crt.get() and self._vorschau_spaeter())
        # Werkzeug, kein Zustand des Bildes: Es startet immer aus, damit ein Klick zum
        # Verschieben nicht unerwartet eine Farbe festhält.
        self.pipette = tk.BooleanVar(root, value=False)
        self._pipette_zeiger_spec: str | None = None
        self._frage_fenster: tk.Toplevel | None = None
        # Einstellungen des laufenden Auftrags und des gezeigten Ergebnisses: Gespeichert
        # wird das gezeigte Bild, auch wenn die Regler schon weiter sind.
        self._auftrag_stand: Stand | None = None
        # Das erkannte Raster gilt für den Seed, mit dem es erkannt wurde.
        self._auftrag_seed = pk.Einstellungen().seed
        self._ergebnis_stand: Stand | None = None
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
        # Das geladene Bild ohne Zuschnitt; ``vorlage`` ist der umgewandelte Ausschnitt.
        self.quelle: np.ndarray | None = None
        self.zuschnitt: tuple[int, int, int, int] | None = None
        self._zuschnitt_werkzeug = False
        self._vorschau_quelle: np.ndarray | None = None
        self.vorlage_name = ""
        # Zuletzt beim Speichern gewählter Ordner; gilt bis zur nächsten Vorlage.
        self._speicherordner: Path | None = None
        self.palette: pk.Palette | None = None
        self.ergebnis: Ergebnis | None = None
        # Erkanntes Raster der aktuellen Vorlage je Startwert (oder der Fehlschlag).
        self.erkannt_cache: dict[int, pk.Raster | pk.PixelkornFehler] = {}
        self._letzter_fehler: Exception | None = None
        self._rollspalte: tk.Canvas | None = None
        self._ablage_gescheitert = False
        self._palette_fehler: pk.PixelkornFehler | None = None
        self._speicherfaeden: list[threading.Thread] = []
        self.stapel_dialog: StapelDialog | None = None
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
        self.profile, profilfehler = profile_sammeln(app_ordner() / PROFIL_ORDNER)
        self.voreinstellungen, vorfehler = voreinstellungen_sammeln(
            app_ordner() / VOREINSTELLUNG_ORDNER
        )
        # Die zuletzt angewendete oder gespeicherte Voreinstellung und die Meldung dazu.
        self._vor_name: str | None = None
        self._vor_meldung: tuple[str, str] | None = None
        self._verlauf = Verlauf(self._stand())
        self._verlauf_id: str | None = None
        # Was zuletzt gespeichert wurde – oder beim Laden da war: Daran misst die
        # Nachfrage, ob ein Ergebnis verloren ginge.
        self._gespeichert = self._verlauf.aktuell
        self._maus_unten = False
        self._aufbauen()
        startfehler = [
            f for f in [*profilfehler, *vorfehler, self._palette_fehler] if f is not None
        ]
        if startfehler:
            self.fehler_zeigen(fehler_buendeln(startfehler))
        for name, var in self.vars.items():
            var.trace_add("write", lambda *_a, n=name: self._wert_geaendert(n))
        self._per_tastatur = True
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

    def _knopf(
        self, eltern, schluessel: str, befehl, art: str = "secondary", tipp: bool = True
    ) -> tk.Button:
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
        if tipp:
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
                lambda: self._per_tastatur,
            )

    def _taste_irgendwo(self, _e=None) -> None:
        self._per_tastatur = True

    def _klick_irgendwo(self, _e=None) -> None:
        """Ein Klick, wo auch immer im Fenster, schließt offene Tipps – auch in die
        Vorschau, die den Fokus nicht nimmt."""
        self._per_tastatur = False
        self._maus_unten = self._klasse(getattr(_e, "widget", None)) in ZIEHENDE_KLASSEN
        for tipp in self._tipps.values():
            tipp.verbergen()

    def _klasse(self, widget: object) -> str:
        # Tk liefert manches Element nur als Pfadnamen, etwa Teile fremder Fenster.
        if widget is None:
            return ""
        try:
            return str(self.root.tk.call("winfo", "class", str(widget)))
        except tk.TclError:
            return ""

    def _loslassen_irgendwo(self, _e=None) -> None:
        self._maus_unten = False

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

        self._karte_voreinstellung(karten)
        self._karte_datei(karten)
        self._karte_profil(karten)
        self._karte_vorbereiten(karten)
        self._karte_raster(karten)
        self._karte_verkleinern(karten)
        self._karte_farben(karten)
        self._karte_dithering(karten)
        self._karte_aufraeumen(karten)
        self._karte_sprite(karten)
        self._karte_speichern(karten)
        self._karte_crt(karten)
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
        self.zoom_wahl = ttk.Combobox(leiste, state="readonly", width=10, font=FONT_SMALL)
        self._zoom_angebot()

        def zoom_gewaehlt(_e=None):
            name = self.zoom_wahl.get()
            self._zoom_setzen("fit" if name == self.t("einpassen") else name.rstrip("×"))

        self.zoom_wahl.bind("<<ComboboxSelected>>", zoom_gewaehlt)
        self.zoom_wahl.pack(side="left", padx=(6, 0))
        self._tipp("zoom", zoom_titel, self.zoom_wahl)
        self.pipette_knopf = self._knopf(leiste, "pipette", self._pipette_umschalten)
        self.pipette_knopf.configure(highlightbackground=f["BG"], pady=2)
        # Nach den Farben von _knopf und neben dem Tooltip: Ein an Knopf ist farbig.
        self.pipette_knopf.bind(
            "<Enter>", lambda _e: self._pipette_knopf_faerben(hover=True), add="+"
        )
        self.pipette_knopf.bind("<Leave>", lambda _e: self._pipette_knopf_faerben(), add="+")
        self.pipette_knopf.pack(side="left", padx=(12, 0))
        self._pipette_knopf_faerben()
        for schluessel, befehl, abstand in (
            ("alles_zuruecksetzen", self.alles_zuruecksetzen, 12),
            ("rueckgaengig", self.rueckgaengig, 6),
            ("wiederholen", self.wiederholen, 2),
        ):
            knopf = self._knopf(leiste, schluessel, befehl)
            knopf.configure(highlightbackground=f["BG"], pady=2)
            knopf.pack(side="left", padx=(abstand, 0))
            setattr(self, f"{schluessel}_knopf", knopf)
        self._verlauf_knoepfe()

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
        self.crt_haken = ttk.Checkbutton(
            leiste,
            text=self.t("crt"),
            variable=self.crt,
            style="Leiste.TCheckbutton",
            command=self._vorschau_zeichnen,
        )
        self.crt_haken.pack(side="right", padx=(12, 0))
        self._tipp("crt", self.crt_haken)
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
        self.leeren_knopf = self._knopf(knoepfe, "leeren", self.leeren)
        self.leeren_knopf.pack(side="left", padx=(8, 0))
        self._knopf(knoepfe, "stapel", self.stapel_oeffnen).pack(side="left", padx=(8, 0))
        f = self.farben
        self.vorlage_label = tk.Label(
            innen, font=FONT_SMALL, bg=f["CARD"], fg=f["MUTED"], anchor="w", justify="left"
        )
        self.vorlage_label.pack(fill="x", pady=(6, 0))
        zeile = self._zeile(innen)
        self.zuschnitt_knopf = self._knopf(zeile, "zuschnitt", self._zuschnitt_umschalten)
        # Nach den Farben von _knopf und neben dem Tooltip: Ein an Knopf ist farbig.
        self.zuschnitt_knopf.bind(
            "<Enter>", lambda _e: self._zuschnitt_knopf_faerben(hover=True), add="+"
        )
        self.zuschnitt_knopf.bind("<Leave>", lambda _e: self._zuschnitt_knopf_faerben(), add="+")
        self.zuschnitt_knopf.pack(side="left")
        self._zuschnitt_knopf_faerben()
        self.zuschnitt_weg_knopf = self._knopf(
            zeile, "zuschnitt_weg", lambda: self._zuschnitt_aendern(None)
        )
        self.zuschnitt_weg_knopf.pack(side="left", padx=(8, 0))
        self._zuschnitt_knoepfe()

    def _karte_voreinstellung(self, eltern) -> None:
        innen = self._karte(eltern, "karte_voreinstellung")
        f = self.farben
        self.vor_wahl = self._wahlzeile(innen, "vor_wahl", self._voreinstellung_gewaehlt)
        knoepfe = self._zeile(innen)
        self._knopf(knoepfe, "vor_speichern", self.voreinstellung_speichern).pack(side="left")
        self.vor_loeschen_knopf = self._knopf(knoepfe, "vor_loeschen", self.voreinstellung_loeschen)
        self.vor_loeschen_knopf.pack(side="left", padx=(8, 0))
        self.vor_label = tk.Label(
            innen,
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["MUTED"],
            anchor="w",
            justify="left",
            wraplength=self._px(290),
        )
        self.vor_label.pack(fill="x", pady=(6, 0))
        self._voreinstellungen_zeigen()

    def _schieber(
        self,
        eltern,
        name: str,
        unten: int,
        oben: int,
        einheit: str = "%",
        var: tk.Variable | None = None,
    ) -> ttk.Scale:
        f = self.farben
        zeile = self._zeile(eltern)
        titel = self._beschriftung(zeile, name)
        anzeige = tk.Label(zeile, font=FONT_MONO, bg=f["CARD"], fg=f["MUTED"], width=6, anchor="e")
        anzeige.pack(side="right")
        var = self.vars[name] if var is None else var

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
        return schieber

    def _ganz(self, var: tk.Variable) -> int | None:
        # ttk.Scale schreibt Kommazahlen in die Variable; IntVar.get() würde sie
        # abschneiden statt runden. None heißt: nicht lesbar (nie still 0).
        try:
            return round(float(self.root.getvar(str(var))))
        except (tk.TclError, ValueError, OverflowError):
            return None

    def _karte_profil(self, eltern) -> None:
        innen = self._karte(eltern, "karte_profil")
        f = self.farben
        self.profil_wahl = self._wahlzeile(innen, "profil_system", self._profil_gewaehlt)
        self.modus_wahl = self._wahlzeile(innen, "profil_modus", self._modus_gewaehlt)
        self.profil_label = tk.Label(
            innen,
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["MUTED"],
            anchor="w",
            justify="left",
            wraplength=self._px(290),
        )
        self.profil_label.pack(fill="x", pady=(4, 0))
        knoepfe = self._zeile(innen)
        knoepfe.pack_configure(pady=(8, 0))
        self._knopf(knoepfe, "profil_neu", self.profil_neu).pack(side="left")
        self.profil_bearbeiten_knopf = self._knopf(
            knoepfe, "profil_bearbeiten", self.profil_bearbeiten
        )
        self.profil_bearbeiten_knopf.pack(side="left", padx=(8, 0))
        spuren = [
            (self.vars[n], self.vars[n].trace_add("write", self._profil_anwenden))
            for n in ("profil", "profil_modus")
        ]
        # Die Variablen überleben den Neuaufbau, die Karte nicht.
        self.profil_label.bind(
            "<Destroy>", lambda _e: [var.trace_remove("write", s) for var, s in spuren]
        )

    def _wahlzeile(self, eltern, schluessel: str, gewaehlt) -> ttk.Combobox:
        self._tipp(schluessel, self._beschriftung(self._zeile(eltern), schluessel))
        # Schmal angefordert, über die ganze Breite gezogen: Lange Modusnamen sollen die
        # Spalte nicht verbreitern.
        wahl = ttk.Combobox(eltern, state="readonly", width=8, font=FONT_SMALL)
        wahl.pack(fill="x", pady=(0, 4))
        wahl.bind("<<ComboboxSelected>>", lambda _e: gewaehlt(wahl.current()))
        self._tipp(schluessel, wahl)
        return wahl

    def _aktuelles_profil(self) -> pk.Profil | None:
        return profil_zu(self.vars["profil"].get(), self.profile)

    def _profil_gewaehlt(self, index: int) -> None:
        # Eine Wahl von Hand passt das Raster gleich mit an; Rückgängig und Zurücksetzen
        # schreiben nur die Variablen und lassen das Raster, wie es war.
        if index <= 0:
            self.vars["profil"].set("")
            if self.vars["raster_modus"].get() == "einpassen":
                self.vars["raster_modus"].set("breite")
            return
        self.vars["profil"].set(profil_reihe(self.profile, self.sprache)[index - 1].kennung)
        self.vars["profil_modus"].set(1)
        self.vars["raster_modus"].set("einpassen")

    def profil_neu(self) -> None:
        vorlage = self._aktuelles_profil()
        if vorlage is None:
            entwurf = ProfilEntwurf(self.sprache)
        else:
            entwurf = entwurf_aus_profil(vorlage, self.sprache)
            entwurf.name = self.t("pd_kopie_name", name=entwurf.name)
            entwurf.name_paar = None
        self._profil_dialog(entwurf, None)

    def profil_bearbeiten(self) -> None:
        profil = self._aktuelles_profil()
        if profil is not None and profil.kennung not in _EINGEBAUT:
            self._profil_dialog(entwurf_aus_profil(profil, self.sprache), profil.kennung)

    def _profil_dialog(self, entwurf: ProfilEntwurf, kennung: str | None) -> None:
        dialog = ProfilDialog(self, entwurf, kennung)
        profil = dialog.zeigen()
        if dialog.geloescht:
            self.profil_entfernt()
        elif profil is not None:
            self.profil_uebernehmen(profil)

    def profil_entfernt(self) -> None:
        """Liest die Profile nach dem Löschen neu ein; die Wahl fällt auf „Keins“."""
        self.profile, fehler = profile_sammeln(app_ordner() / PROFIL_ORDNER)
        if fehler:
            self.fehler_zeigen(fehler[0])
        self._profil_gewaehlt(0)
        self._profil_anwenden()
        self.neu_rechnen()

    def profil_uebernehmen(self, profil: pk.Profil) -> None:
        """Liest die Profile neu ein und wählt das eben gespeicherte – ohne Neustart."""
        self.profile, fehler = profile_sammeln(app_ordner() / PROFIL_ORDNER)
        reihe = profil_reihe(self.profile, self.sprache)
        index = next((i for i, p in enumerate(reihe, 1) if p.kennung == profil.kennung), None)
        if index is None:
            self.fehler_zeigen(_zweisprachig("pd_fehler_nicht_geladen", datei=profil.kennung))
            self._profil_anwenden()
            return
        if fehler:
            self.fehler_zeigen(fehler[0])
        if profil.kennung != self.vars["profil"].get():
            self._profil_gewaehlt(index)
            return
        # Bearbeitet: Modus und Raster bleiben, solange es den Modus noch gibt.
        nummer = self._ganz(self.vars["profil_modus"])
        if nummer is None or nummer > len(profil.modi):
            self.vars["profil_modus"].set(1)
        self._profil_anwenden()
        self.neu_rechnen()

    def _modus_gewaehlt(self, index: int) -> None:
        if index >= 0:
            self.vars["profil_modus"].set(index + 1)

    def _profil_anwenden(self, *_a) -> None:
        """Zeigt Profil und Modus und sperrt, was das Profil vorgibt."""
        if not hasattr(self, "bildschirm_haken"):
            return  # Die Karten entstehen noch.
        kennung = self.vars["profil"].get()
        profil = self._aktuelles_profil()
        reihe = profil_reihe(self.profile, self.sprache)
        namen = [self.t("profil_keins")] + [profil_listenname(p, self.sprache) for p in reihe]
        self.profil_wahl.configure(values=namen)
        modus = None
        if profil is None:
            self.profil_wahl.set(self.t("profil_unbekannt", name=kennung) if kennung else namen[0])
            self.modus_wahl.configure(values=[])
            self.modus_wahl.set("")
        else:
            self.profil_wahl.current(reihe.index(profil) + 1)
            self.modus_wahl.configure(values=[m.anzeigename(self.sprache) for m in profil.modi])
            nummer = self._ganz(self.vars["profil_modus"])
            if nummer is not None and 1 <= nummer <= len(profil.modi):
                modus = profil.modi[nummer - 1]
                self.modus_wahl.current(nummer - 1)
            else:
                self.modus_wahl.set("")
        self.modus_wahl.state(["disabled" if profil is None else "!disabled"])
        eigen = profil is not None and profil.kennung not in _EINGEBAUT
        self.profil_bearbeiten_knopf.configure(state="normal" if eigen else "disabled")
        self.profil_label.configure(text=self._profil_text(profil, modus))
        self._dither_werte_setzen(modus)
        mit = bool(kennung)
        for widget in self._farben_steuer:
            if isinstance(widget, tk.Button):
                widget.configure(state="disabled" if mit else "normal")
            else:
                widget.state(["disabled" if mit else "!disabled"])
        self.einpassen_wahl.state(["!disabled" if mit else "disabled"])
        # Bei quadratischen Pixeln speichert die Option nichts anders – also gesperrt.
        eckig = modus is not None and modus.pixelform[0] != modus.pixelform[1]
        self.bildschirm_haken.state(["!disabled" if eckig else "disabled"])
        self._palette_zeigen()

    def _profil_text(self, profil: pk.Profil | None, modus: pk.Modus | None) -> str:
        if profil is None:
            return self.t("profil_ohne")
        if modus is None:
            return self.t("profil_modus_waehlen")
        a, b = modus.pixelform
        info = self.t("profil_info", a=a, b=b)
        regel = modus.regel(self.sprache)
        if regel is not None:
            info += "\n" + regel
        herkunft = profil.herkunft if self.sprache == "de" else profil.herkunft_en
        return f"{info}\n{herkunft}"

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
        for modus, schluessel in (("auto", "auto"), ("einpassen", "raster_einpassen")):
            wahl = ttk.Radiobutton(
                self._zeile(innen),
                text=self.t(schluessel),
                value=modus,
                variable=self.vars["raster_modus"],
            )
            wahl.pack(side="left")
            self._tipp(schluessel, wahl)
        self.einpassen_wahl = wahl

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
        anzahl = ttk.Radiobutton(
            zeile, text=self.t("farbanzahl"), value="anzahl", variable=self.vars["farben_modus"]
        )
        anzahl.pack(side="left")
        self._tipp("farben", anzahl)
        feld = self._zahlfeld(zeile, "farben", 2, 256)
        feld.pack(side="right")
        zeile = self._zeile(innen)
        fest = ttk.Radiobutton(
            zeile, text=self.t("feste_palette"), value="palette", variable=self.vars["farben_modus"]
        )
        fest.pack(side="left")
        self._tipp("feste_palette", fest)
        zeile = self._zeile(innen)
        knopf = self._knopf(zeile, "palette_waehlen", self.palette_waehlen)
        knopf.pack(side="left")
        # Mit Systemprofil gesperrt: Die Farben kommen dann aus dem Modus.
        self._farben_steuer = (anzahl, feld, fest, knopf)
        f = self.farben
        self.palette_label = tk.Label(
            innen, font=FONT_SMALL, bg=f["CARD"], fg=f["MUTED"], anchor="w", justify="left"
        )
        self.palette_label.pack(fill="x", pady=(4, 0))
        self._palette_zeigen()

    def _karte_dithering(self, eltern) -> None:
        innen = self._karte(eltern, "karte_dithering")
        zeile = self._zeile(innen)
        self._tipp("dithering", self._beschriftung(zeile, "dithering"))
        var = self.vars["dithering"]
        namen = {v: self.t(f"dithering_{v}") for v in pk.DITHERING}
        verfahren_von = {name: v for v, name in namen.items()}
        wahl = ttk.Combobox(
            zeile, values=list(namen.values()), state="readonly", width=16, font=FONT_SMALL
        )
        wahl.pack(side="right")
        self._tipp("dithering", wahl)
        wahl.bind("<<ComboboxSelected>>", lambda _e: var.set(verfahren_von[wahl.get()]))
        schieber = self._schieber(innen, "dither_staerke", 0, 100)

        def zeigen(*_a):
            # Auch Rückgängig und Zurücksetzen schreiben die Variable: Anzeige folgt ihr.
            wert = var.get()
            wahl.set(namen.get(wert, ""))
            schieber.state(["disabled" if wert == "aus" else "!disabled"])

        zeigen()
        spur = var.trace_add("write", zeigen)
        wahl.bind("<Destroy>", lambda _e: var.trace_remove("write", spur))
        self.dither_wahl, self.dither_schieber = wahl, schieber
        # Die Werte stellt _profil_anwenden ein, das nach allen Karten läuft.
        self._dither_namen = namen

    def _dither_werte_setzen(self, modus: pk.Modus | None) -> None:
        # Ein schon gewähltes, nicht erlaubtes Verfahren bleibt stehen: Die Rechnung
        # meldet es, statt es still zu ändern.
        if hasattr(self, "dither_wahl") and self.dither_wahl.winfo_exists():
            werte = [self._dither_namen[v] for v in pk.verfahren_fuer(modus)]
            self.dither_wahl.configure(values=werte)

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

    def _karte_sprite(self, eltern) -> None:
        innen = self._karte(eltern, "karte_sprite")
        zeile = self._zeile(innen)
        self._tipp("hintergrund", self._beschriftung(zeile, "hintergrund"))
        var = self.vars["hintergrund"]
        namen = {v: self.t(f"hintergrund_{v}") for v in pk.HINTERGRUND_MODI}
        modus_von = {name: v for v, name in namen.items()}
        wahl = ttk.Combobox(
            zeile, values=list(namen.values()), state="readonly", width=12, font=FONT_SMALL
        )
        wahl.pack(side="right")
        self._tipp("hintergrund", wahl)
        wahl.bind("<<ComboboxSelected>>", lambda _e: var.set(modus_von[wahl.get()]))
        zeile = self._zeile(innen)
        self.hintergrund_muster = tk.Label(
            zeile, width=3, bg=self.vars["hintergrund_farbe"].get(), relief="solid", bd=1
        )
        self.hintergrund_muster.pack(side="right")
        self._tipp("hintergrund_waehlen", self.hintergrund_muster)
        waehlen = self._knopf(zeile, "hintergrund_waehlen", self.hintergrundfarbe_waehlen)
        waehlen.pack(side="right", padx=(0, 6))
        self.hintergrund_fest_knopf = self._knopf(
            zeile, "hintergrund_fest", self.hintergrund_festgehalten
        )
        self.hintergrund_fest_knopf.pack(side="right", padx=(0, 6))
        self._fest_knopf_zeigen()
        nur_rand = ttk.Checkbutton(
            self._zeile(innen),
            text=self.t("hintergrund_nur_rand"),
            variable=self.vars["hintergrund_nur_rand"],
        )
        nur_rand.pack(side="left", padx=(20, 0))
        self._tipp("hintergrund_nur_rand", nur_rand)
        zeile = self._zeile(innen)
        haken = ttk.Checkbutton(
            zeile, text=self.t("auf_inhalt_rand"), variable=self.vars["auf_inhalt"]
        )
        haken.pack(side="left")
        self._tipp("auf_inhalt", haken)
        rand = self._zahlfeld(zeile, "auf_inhalt_rand", 0, pk.MAX_INHALT_RAND)
        rand.pack(side="right")

        def zeigen(*_a):
            # Auch Rückgängig, Voreinstellungen und Zurücksetzen schreiben die Variablen.
            wert = var.get()
            wahl.set(namen.get(wert, ""))
            nur_rand.state(["disabled" if wert == "aus" else "!disabled"])
            rand.state(["!disabled" if self.vars["auf_inhalt"].get() else "disabled"])

        zeigen()
        spuren = [(v, v.trace_add("write", zeigen)) for v in (var, self.vars["auf_inhalt"])]
        wahl.bind("<Destroy>", lambda _e: [v.trace_remove("write", spur) for v, spur in spuren])
        self.hintergrund_wahl, self.inhalt_rand_feld = wahl, rand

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
        self.bildschirm_haken = ttk.Checkbutton(
            self._zeile(innen), text=self.t("bildschirm"), variable=self.vars["bildschirm"]
        )
        self.bildschirm_haken.pack(side="left")
        self._tipp("bildschirm", self.bildschirm_haken)
        self._profil_anwenden()
        zeile = self._zeile(innen)
        self._knopf(zeile, "bild_speichern", self.bild_speichern, "primary").pack(side="left")
        self._knopf(zeile, "palette_speichern", self.palette_speichern).pack(
            side="left", padx=(8, 0)
        )

    def _karte_crt(self, eltern) -> None:
        innen = self._karte(eltern, "karte_crt")
        f = self.farben
        tk.Label(
            innen,
            text=self.t("crt_karte_hinweis"),
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["MUTED"],
            anchor="w",
            justify="left",
            wraplength=self._px(290),
        ).pack(fill="x", pady=(0, 4))
        self._schieber(innen, "crt_scanlines", 0, 100, var=self.crt_vars["crt_scanlines"])
        zeile = self._zeile(innen)
        self._tipp("crt_maske", self._beschriftung(zeile, "crt_maske"))
        var = self.crt_vars["crt_maske"]
        namen = {m: self.t(f"crt_maske_{m}") for m in pk.CRT_MASKEN}
        maske_von = {name: m for m, name in namen.items()}
        wahl = ttk.Combobox(
            zeile, values=list(namen.values()), state="readonly", width=12, font=FONT_SMALL
        )
        wahl.set(namen.get(var.get(), ""))
        wahl.pack(side="right")
        self._tipp("crt_maske", wahl)
        wahl.bind("<<ComboboxSelected>>", lambda _e: var.set(maske_von[wahl.get()]))
        self.crt_maske_wahl = wahl
        self._schieber(innen, "crt_leuchten", 0, 100, var=self.crt_vars["crt_leuchten"])
        zeile = self._zeile(innen)
        self._knopf(zeile, "crt_speichern", self.crt_bild_speichern).pack(side="left")

    def _crt_werte(self) -> dict[str, object]:
        v = self.crt_vars
        return crt_werte_bereinigen(
            {
                "scanlines": self._ganz(v["crt_scanlines"]),
                "maske": v["crt_maske"].get(),
                "leuchten": self._ganz(v["crt_leuchten"]),
            }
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
        # Am Hauptfenster statt an "all": Dort lägen Tk's eigene Tab-Bindungen davor.
        r.bind("<KeyPress>", self._taste_irgendwo, add="+")
        r.bind("<ButtonPress>", self._klick_irgendwo, add="+")
        r.bind("<ButtonRelease>", self._loslassen_irgendwo, add="+")
        # Über alle Fenster, also auch in der Nachfrage – dort ruhen sie (frei).
        frei = self._ohne_nachfrage
        r.bind_all("<Control-z>", frei(lambda _e: self._taste(self.rueckgaengig)))
        for taste in ("<Control-y>", "<Control-Y>"):
            r.bind_all(taste, frei(lambda _e: self._taste(self.wiederholen)))
        r.bind_all("<MouseWheel>", frei(self._mausrad))
        for klasse in ("TSpinbox", "TCombobox", "TScale"):
            r.bind_class(klasse, "<MouseWheel>", self._mausrad)
        r.bind_all("<Control-o>", frei(lambda _e: self.oeffnen()))
        r.bind_all("<Control-v>", frei(self._einfuegen_taste))
        r.bind_all("<Control-s>", frei(lambda _e: self.bild_speichern()))
        r.bind_all("<Control-S>", frei(lambda _e: self.palette_speichern()))
        for taste in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            r.bind_all(taste, frei(lambda _e: self.zoomen(1)))
        for taste in ("<Control-minus>", "<Control-KP_Subtract>"):
            r.bind_all(taste, frei(lambda _e: self.zoomen(-1)))
        for taste in ("<Control-Key-0>", "<Control-KP_0>", "<Control-KP_Insert>"):
            r.bind_all(taste, frei(lambda _e: self._zoom_setzen("fit")))
        for taste in ("<KeyPress-i>", "<KeyPress-I>"):
            r.bind_all(taste, frei(self._pipette_taste))
        for taste in ("<KeyPress-c>", "<KeyPress-C>"):
            r.bind_all(taste, frei(self._zuschnitt_taste))
        r.bind_all("<Escape>", frei(self._pipette_beenden_taste), add="+")

    def _ohne_nachfrage(self, rueckruf: Callable) -> Callable:
        """Ein Kürzel in der offenen Nachfrage öffnete sonst eine zweite oder änderte
        den Stand, über den gerade entschieden wird."""

        def gefiltert(e):
            if self._frage_fenster is not None:
                return "break"
            return rueckruf(e)

        return gefiltert

    @staticmethod
    def _taste(befehl: Callable[[], object]) -> str:
        befehl()
        return "break"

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
        elif art in ("fertig", "hinweis") and self.ergebnis is not None:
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
        if e.ham:
            inhalt = self.t(
                "status_fertig_ham",
                breite=w,
                hoehe=h,
                farben=len(e.haeufigkeit),
                grund=len(e.palette),
            )
        else:
            inhalt = self.t("status_fertig", breite=w, hoehe=h, farben=len(e.palette))
        if e.erkannt is not None and self.vorlage is not None:
            schritt = self.vorlage.shape[1] / e.erkannt.spalten
            zahl = f"{schritt:.1f}"
            inhalt += self.t(
                "status_raster", schritt=zahl.replace(".", ",") if self.sprache == "de" else zahl
            )
        for deutsch, englisch in e.hinweise:
            inhalt += " · " + (deutsch if self.sprache == "de" else englisch)
        self.status = ("hinweis" if e.hinweise else "fertig", inhalt)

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
        if not self._verwerfen_ok():
            return
        self.quelle = bild
        self.zuschnitt = None
        self.vorlage_name = name
        self._speicherordner = None
        self._vorlage_wechseln(bild)
        self._zuschnitt_knoepfe()
        # Ein neues Bild beginnt einen neuen Verlauf; ungespeichert ist es erst nach Änderungen.
        self._verlauf_neu()
        self._gespeichert = self._verlauf.aktuell

    def _vorlage_wechseln(self, bild: np.ndarray) -> None:
        self.vorlage = bild
        self._vorschau_quelle = vorschau_quelle(bild)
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
            schluessel = "vorlage_info" if self.zuschnitt is None else "vorlage_info_zuschnitt"
            inhalt = self.t(schluessel, name=self.vorlage_name, breite=w, hoehe=h)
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
        kennung = self.vars["profil"].get()
        if kennung and self._aktuelles_profil() is None:
            inhalt = self.t("fehler_profil_fehlt", name=kennung)
        elif kennung:
            inhalt = self.t("farben_vom_profil")
        elif self.palette is None:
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

    def _hintergrund_setzen(self, farbe: str) -> None:
        self.vars["hintergrund_farbe"].set(farbe)
        self.vars["hintergrund"].set("farbe")
        self.hintergrund_muster.configure(bg=farbe)

    def hintergrundfarbe_waehlen(self) -> None:
        _rgb, farbe = colorchooser.askcolor(
            self.vars["hintergrund_farbe"].get(), parent=self.root, title=self.t("hintergrund")
        )
        if farbe:
            self._hintergrund_setzen(farbe.lower())

    def _fest_knopf_zeigen(self) -> None:
        knopf = getattr(self, "hintergrund_fest_knopf", None)
        if knopf is not None and knopf.winfo_exists():
            knopf.configure(state="disabled" if self._festgehalten is None else "normal")

    def hintergrund_festgehalten(self) -> None:
        if self._festgehalten is None:
            self._status_setzen("hinweis", self.t("hintergrund_kein_fest"))
            return
        self._hintergrund_setzen("#{:02x}{:02x}{:02x}".format(*self._festgehalten))

    # ------------------------------------------------------------- Verlauf
    def _stand(self) -> Stand:
        werte = {n: self.root.getvar(str(v)) for n, v in self.vars.items()}
        return Stand(werte, self.palette, self.zuschnitt)

    def _stand_setzen(self, werte: dict[str, object], palette: pk.Palette | None) -> None:
        for name, wert in werte.items():
            self.vars[name].set(wert)
        self.palette = palette
        if hasattr(self, "palette_label"):
            self._palette_zeigen()
            self.umriss_muster.configure(bg=self.vars["umriss_farbe"].get())
            self.hintergrund_muster.configure(bg=self.vars["hintergrund_farbe"].get())

    def _verlauf_planen(self) -> None:
        if self._verlauf_id is not None:
            self.root.after_cancel(self._verlauf_id)
        self._verlauf_id = self.root.after(VERLAUF_RUHE_MS, self._verlauf_festhalten)

    def _verlauf_festhalten(self, sofort: bool = False) -> None:
        """Hält den Stand als Schritt fest – nicht, solange eine Maustaste noch zieht:
        Ein gezogener Regler soll ein Schritt sein, nicht viele."""
        if not sofort and self._maus_unten:
            self._verlauf_id = self.root.after(VERLAUF_RUHE_MS, self._verlauf_festhalten)
            return
        if self._verlauf_id is not None:
            self.root.after_cancel(self._verlauf_id)
            self._verlauf_id = None
        if self._verlauf.merken(self._stand()):
            self._verlauf_knoepfe()

    def _verlauf_neu(self) -> None:
        if self._verlauf_id is not None:
            self.root.after_cancel(self._verlauf_id)
            self._verlauf_id = None
        self._verlauf = Verlauf(self._stand())
        self._verlauf_knoepfe()

    def _verlauf_knoepfe(self) -> None:
        for knopf, moeglich in (
            (getattr(self, "rueckgaengig_knopf", None), self._verlauf.kann_zurueck()),
            (getattr(self, "wiederholen_knopf", None), self._verlauf.kann_vor()),
        ):
            if knopf is not None and knopf.winfo_exists():
                knopf.configure(state="normal" if moeglich else "disabled")

    def rueckgaengig(self) -> None:
        self._im_verlauf_gehen(self._verlauf.zurueck)

    def wiederholen(self) -> None:
        self._im_verlauf_gehen(self._verlauf.vor)

    def _im_verlauf_gehen(self, schritt: Callable[[], Stand | None]) -> None:
        # Eine eben gemachte Änderung zuerst festhalten, sonst nähme Strg+Z eine zu viel zurück.
        self._verlauf_festhalten(sofort=True)
        stand = schritt()
        if stand is not None:
            self._stand_setzen(stand.werte, stand.palette)
            self._zuschnitt_anwenden(stand.zuschnitt)
            self._verlauf_festhalten(sofort=True)
        self._verlauf_knoepfe()

    def alles_zuruecksetzen(self) -> None:
        self._verlauf_festhalten(sofort=True)
        self._stand_setzen(dict(VORGABEN), None)
        self._verlauf_festhalten(sofort=True)

    # ------------------------------------------------------------- Voreinstellungen
    def _voreinstellungen_zeigen(self) -> None:
        if not hasattr(self, "vor_wahl") or not self.vor_wahl.winfo_exists():
            return
        namen = [v.name for _datei, v in self.voreinstellungen]
        self.vor_wahl.configure(values=namen)
        if self._vor_name is not None and voreinstellung_datei(
            self._vor_name, self.voreinstellungen
        ):
            self.vor_wahl.set(self._vor_name)
        else:
            self._vor_name = None
            self.vor_wahl.set("")
        self.vor_wahl.state(["!disabled" if namen else "disabled"])
        self.vor_loeschen_knopf.configure(state="normal" if self._vor_name else "disabled")
        if self._vor_meldung is not None:
            inhalt = self._vor_meldung[0 if self.sprache == "de" else 1]
        else:
            inhalt = "" if namen else self.t("vor_ohne")
        self.vor_label.configure(text=inhalt)

    def _voreinstellungen_neu(self) -> bool:
        """Liest den Ordner neu; False, wenn dabei etwas schiefging (dann gemeldet)."""
        self.voreinstellungen, fehler = voreinstellungen_sammeln(
            app_ordner() / VOREINSTELLUNG_ORDNER
        )
        if fehler:
            self.fehler_zeigen(fehler_buendeln(fehler))
        return not fehler

    def _vor_melden(self, schluessel: str, name: str) -> None:
        self._vor_meldung = (text("de", schluessel, name=name), text("en", schluessel, name=name))

    def _voreinstellung_gewaehlt(self, index: int) -> None:
        if not 0 <= index < len(self.voreinstellungen):
            return
        datei, voreinstellung = self.voreinstellungen[index]
        try:
            werte, palette, palettenhinweis = voreinstellung_auspacken(voreinstellung, datei)
        except pk.PixelkornFehler as fehler:
            self._voreinstellungen_zeigen()  # die Liste zeigt wieder die vorige Wahl
            self.fehler_zeigen(fehler)
            return
        # Ein Schritt im Verlauf, wie Zurücksetzen: Rückgängig nimmt das Anwenden zurück.
        self._verlauf_festhalten(sofort=True)
        self._stand_setzen(werte, palette)
        self._verlauf_festhalten(sofort=True)
        self._vor_name = voreinstellung.name
        self._vor_melden("vor_angewendet", voreinstellung.name)
        hinweise = [pk.unbekannt_text(voreinstellung)]
        if palettenhinweis is not None:
            hinweise.append((palettenhinweis.text("de"), palettenhinweis.text("en")))
        for hinweis in filter(None, hinweise):
            self._vor_meldung = tuple(
                f"{a} {b}" for a, b in zip(self._vor_meldung, hinweis, strict=True)
            )
        self._voreinstellungen_zeigen()

    def voreinstellung_speichern(self) -> None:
        name = self._name_fragen(
            self.t("vor_speichern_titel"), self.t("vor_speichern_frage"), self._vor_name or ""
        )
        if name is None:
            return
        if voreinstellung_datei(name, self.voreinstellungen) is not None and (
            self._fragen(
                self.t("vor_ersetzen_titel"),
                self.t("vor_ersetzen", name=name),
                [("ersetzen", "vor_antwort_ersetzen")],
            )
            != "ersetzen"
        ):
            return
        try:
            voreinstellung_ablegen(
                name, self.werte(), app_ordner() / VOREINSTELLUNG_ORDNER, self.voreinstellungen
            )
        except (pk.PixelkornFehler, OSError) as fehler:
            self.fehler_zeigen(fehler)
            return
        self._vor_name = name
        # Ohne frische Liste stünde die Erfolgsmeldung neben einer leeren Auswahl.
        if self._voreinstellungen_neu():
            self._vor_melden("vor_gespeichert", name)
        else:
            self._vor_meldung = None
        self._voreinstellungen_zeigen()

    def voreinstellung_loeschen(self) -> None:
        name = self._vor_name
        datei = None if name is None else voreinstellung_datei(name, self.voreinstellungen)
        if datei is None:
            return
        if (
            self._fragen(
                self.t("vor_loeschen_titel"),
                self.t("vor_loeschen_frage", name=name, datei=pk.lesbar(datei.name)),
                [("loeschen", "vor_antwort_loeschen")],
            )
            != "loeschen"
        ):
            return
        try:
            datei.unlink(missing_ok=True)
        except OSError as fehler:
            self.fehler_zeigen(fehler)
            return
        self._vor_name = None
        if self._voreinstellungen_neu():
            self._vor_melden("vor_geloescht", name)
        else:
            self._vor_meldung = None
        self._voreinstellungen_zeigen()

    # ------------------------------------------------------------- Nachfragen
    def _ungespeichert(self) -> bool:
        # Nach einem Zuschnitt fehlt das Ergebnis kurz (oder ganz, wenn die Rechnung
        # scheitert); verloren ginge trotzdem etwas.
        etwas_da = self.ergebnis is not None or self.zuschnitt is not None
        return etwas_da and not self._stand().gleich(self._gespeichert, ohne=NUR_SPEICHERN)

    def _verwerfen_ok(self) -> bool:
        """Vor neuem Bild, Leeren und Schließen: Ginge ein geändertes Ergebnis verloren,
        wird gefragt – Speichern, Verwerfen oder Abbrechen."""
        if not self._ungespeichert():
            return True
        antwort = self._fragen(
            self.t("frage_speichern_titel"),
            self.t("frage_speichern", name=self.vorlage_name),
            [("speichern", "antwort_speichern"), ("verwerfen", "antwort_verwerfen")],
        )
        if antwort == "speichern":
            return self.bild_speichern(warten=True)
        return antwort == "verwerfen"

    def _fragen(self, titel: str, inhalt: str, antworten: list[tuple[str, str]]) -> str | None:
        return self._nachfrage(titel, inhalt, antworten)

    def _nachfrage(self, titel: str, inhalt: str, antworten: list[tuple[str, str]]) -> str | None:
        """Modale Frage im Hausstil. Die erste Antwort ist hervorgehoben und hat den Fokus;
        „Abbrechen“, Esc und das Schließen des Fensters geben None."""
        f = self.farben
        fenster = tk.Toplevel(self.root, bg=f["CARD"], padx=self._px(16), pady=self._px(12))
        fenster.withdraw()
        fenster.title(titel)
        fenster.transient(self.root)
        fenster.resizable(False, False)
        self._frage_fenster = fenster
        try:
            return self._nachfrage_zeigen(fenster, inhalt, antworten)
        finally:
            # Sonst blieben alle Kürzel stumm, und ein halb gebautes Fenster stünde herum.
            self._frage_fenster = None
            if fenster.winfo_exists():
                fenster.destroy()

    def _nachfrage_zeigen(
        self, fenster: tk.Toplevel, inhalt: str, antworten: list[tuple[str, str]]
    ) -> str | None:
        f = self.farben
        gewaehlt: list[str | None] = [None]

        def waehlen(wert: str | None) -> None:
            gewaehlt[0] = wert
            fenster.destroy()

        tk.Label(
            fenster,
            text=inhalt,
            font=FONT_SMALL,
            bg=f["CARD"],
            fg=f["TEXT"],
            justify="left",
            wraplength=self._px(360),
        ).pack(anchor="w", pady=(0, self._px(12)))
        zeile = tk.Frame(fenster, bg=f["CARD"])
        zeile.pack(anchor="e")
        knoepfe = []
        for i, (wert, schluessel) in enumerate([*antworten, (None, "antwort_abbrechen")]):
            knopf = self._knopf(
                zeile,
                schluessel,
                lambda w=wert: waehlen(w),
                "primary" if i == 0 else "secondary",
                tipp=False,
            )
            knopf.pack(side="left", padx=(0 if i == 0 else 8, 0))
            knoepfe.append(knopf)
        fenster.bind("<Escape>", lambda _e: waehlen(None))
        fenster.protocol("WM_DELETE_WINDOW", lambda: waehlen(None))
        self._modal_zeigen(fenster)
        knoepfe[0].focus_set()
        self.root.wait_window(fenster)
        return gewaehlt[0]

    def _modal_zeigen(self, fenster: tk.Toplevel) -> None:
        fenster.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - fenster.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - fenster.winfo_reqheight()) // 3
        fenster.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        fenster.deiconify()
        fenster.grab_set()

    def _name_fragen(self, titel: str, inhalt: str, vorschlag: str) -> str | None:
        """Modale Frage nach einem Namen im Hausstil; None bei Abbrechen, Esc oder Schließen."""
        f = self.farben
        fenster = tk.Toplevel(self.root, bg=f["CARD"], padx=self._px(16), pady=self._px(12))
        fenster.withdraw()
        fenster.title(titel)
        fenster.transient(self.root)
        fenster.resizable(False, False)
        self._frage_fenster = fenster
        try:
            return self._name_fragen_zeigen(fenster, inhalt, vorschlag)
        finally:
            self._frage_fenster = None
            if fenster.winfo_exists():
                fenster.destroy()

    def _name_fragen_zeigen(self, fenster: tk.Toplevel, inhalt: str, vorschlag: str) -> str | None:
        f = self.farben
        ergebnis: list[str | None] = [None]
        name = tk.StringVar(fenster, value=vorschlag)

        def fertig(wert: str | None) -> None:
            ergebnis[0] = wert
            fenster.destroy()

        tk.Label(
            fenster, text=inhalt, font=FONT_SMALL, bg=f["CARD"], fg=f["TEXT"], anchor="w"
        ).pack(fill="x", pady=(0, self._px(4)))
        feld = ttk.Entry(fenster, textvariable=name, width=36, font=FONT_SMALL)
        feld.pack(fill="x", pady=(0, self._px(12)))
        zeile = tk.Frame(fenster, bg=f["CARD"])
        zeile.pack(anchor="e")
        ok = self._knopf(
            zeile,
            "vor_antwort_speichern",
            lambda: fertig(name.get().strip()),
            "primary",
            tipp=False,
        )
        ok.pack(side="left")
        self._knopf(zeile, "antwort_abbrechen", lambda: fertig(None), tipp=False).pack(
            side="left", padx=(8, 0)
        )

        def pruefen(*_a) -> None:
            # Ein leerer Name lässt sich nicht speichern; der Knopf zeigt das gleich.
            ok.configure(state="normal" if name.get().strip() else "disabled")

        name.trace_add("write", pruefen)
        pruefen()
        feld.bind("<Return>", lambda _e: ok.invoke())
        fenster.bind("<Escape>", lambda _e: fertig(None))
        fenster.protocol("WM_DELETE_WINDOW", lambda: fertig(None))
        self._modal_zeigen(fenster)
        feld.focus_set()
        feld.select_range(0, "end")
        self.root.wait_window(fenster)
        return ergebnis[0]

    def leeren(self) -> None:
        if self.vorlage is None:
            return
        if self._ungespeichert():
            if not self._verwerfen_ok():
                return
        elif (
            self._fragen(
                self.t("frage_leeren_titel"), self.t("frage_leeren"), [("leeren", "leeren")]
            )
            != "leeren"
        ):
            return
        self.rechner.verwerfen()
        if self._entprellen_id is not None:
            self.root.after_cancel(self._entprellen_id)
            self._entprellen_id = None
        self.vorlage = None
        self.quelle = None
        self.zuschnitt = None
        self._zuschnitt_umschalten(False)
        self._zuschnitt_knoepfe()
        self._vorschau_quelle = None
        self.vorlage_name = ""
        self._speicherordner = None
        self.erkannt_cache.clear()
        self.ergebnis = None
        self._fotos.clear()
        self._lage = None
        self._trenner = 0.5
        self.zoom.set("fit")
        self._zoom_angebot()
        self._vorlage_zeigen()
        self._status_setzen("leer", self.t("status_leer"))
        self._vorschau_zeichnen()

    # ------------------------------------------------------------- Rechnen
    def _wert_geaendert(self, name: str) -> None:
        self._verlauf_planen()
        if name in NUR_SPEICHERN:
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
                log.warning("Einstellung %s nicht lesbar", name)
                wert = None
            # None statt Vorgabe: einstellungen_aus meldet es, statt still anders zu rechnen;
            # beim Speichern der Einstellungsdatei setzt werte_bereinigen die Vorgabe.
            werte[name] = wert
        return werte

    def _rechnen_starten(self) -> None:
        self._entprellen_id = None
        if self.vorlage is None:
            return
        try:
            e = einstellungen_aus(self.werte(), self.palette, self.profile)
        except pk.PixelkornFehler as fehler:
            self.rechner.verwerfen()
            # Das alte Ergebnis passt nicht mehr zu den Reglern: nicht mehr speicherbar.
            self.ergebnis = None
            self._fotos.pop("ergebnis", None)
            self.fehler_zeigen(fehler)
            self._vorschau_zeichnen()
            return
        self._status_setzen("rechnet", self.t("status_rechnet"))
        self._auftrag_stand = self._stand()
        self._auftrag_seed = e.seed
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
        elif art == "stapel":
            _art, dialog, was, daten = ereignis
            dialog.ereignis(was, daten)
        elif art == "stapel_ablage":
            _art, dialog, pfade = ereignis
            if dialog.fenster.winfo_exists() and not dialog.laeuft:
                dialog.hinzufuegen([Path(p) for p in pfade])
        elif art == "ergebnis":
            _art, generation, ok, inhalt = ereignis
            if generation != self.rechner.aktuell:
                return  # veraltet: Inzwischen wurde etwas geändert
            self._ergebnis_uebernehmen(ok, inhalt)
        elif art == "gespeichert":
            _art, pfad, stand, vorlage, hinweise = ereignis
            # Kam inzwischen ein neues Bild, gilt das Speichern nicht für dessen Stand.
            if stand is not None and vorlage is self.vorlage:
                self._gespeichert = stand
            self._gespeichert_melden(pfad, hinweise)
        elif art == "fehler":
            self.fehler_zeigen(ereignis[1])

    def _ergebnis_uebernehmen(self, ok: bool, inhalt: object) -> None:
        seed = self._auftrag_seed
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
        self._ergebnis_stand = self._auftrag_stand
        if inhalt.erkannt is not None:
            self.erkannt_cache[seed] = inhalt.erkannt
        self._status_fertig()
        self._status_zeigen()
        self._vorschau_zeichnen()

    # ------------------------------------------------------------- Vorschau
    def zoomen(self, richtung: int, punkt: tuple | None = None) -> None:
        """Eine Stufe hinein oder hinaus; der Bildpunkt unter ``punkt`` (Fläche, x, y)
        bleibt stehen, ohne ``punkt`` die Mitte der Ansicht. Über die Grenze großer
        Ergebnisse holt _zoom_angebot beim Zeichnen zurück."""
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

    def _moegliche_stufen(self) -> list[int]:
        if self.ergebnis is None:
            return list(ZOOM_STUFEN)
        h, w = self.ergebnis.bild.shape[:2]
        return zoom_stufen(vorschau_faktor_grenze(w, h))

    def _zoom_angebot(self) -> None:
        """Bietet nur die Stufen an, die das Ergebnis zulässt, und holt eine zu hohe
        Wahl auf die höchste zurück: Angezeigt wird immer der Zoom, den man sieht."""
        stufen = self._moegliche_stufen()
        if self.zoom.get() != "fit" and int(self.zoom.get()) > stufen[-1]:
            self.zoom.set(str(stufen[-1]))
        if not hasattr(self, "zoom_wahl") or not self.zoom_wahl.winfo_exists():
            return
        self.zoom_wahl.configure(
            values=[self.t("einpassen"), *(self._zoom_name(str(z)) for z in stufen)]
        )
        self.zoom_wahl.set(self._zoom_name(self.zoom.get()))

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
        # Ein halb gezogenes Rechteck bezöge sich auf die alte Lage des Bildes.
        if self._ziehen.get("art") == "zuschnitt":
            self._ziehen = {}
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
            self._zoom_angebot()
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
        # Gewählte Stufen liegen schon darunter (_zoom_angebot); „Einpassen“ nicht immer.
        faktor = min(gewaehlt, vorschau_faktor_grenze(w, h))
        groesse = (w * faktor, h * faktor)
        raster = self.ergebnis.raster
        spalten, zeilen = (raster.spalten, raster.zeilen) if raster is not None else (w, h)
        # Ein erweiterter Umriss macht das Ergebnis je Seite 1 px größer; das Original
        # liegt dann um diesen Rand versetzt, damit beide Zelle für Zelle übereinander passen.
        rand = ((w - spalten) // 2, (h - zeilen) // 2)
        crt = None
        if self.crt.get():
            if faktor >= pk.CRT_MIN_FAKTOR:
                crt = tuple(sorted(self._crt_werte().items()))
            else:
                hinweise.append(self.t("crt_ab", zoom=pk.CRT_MIN_FAKTOR))
        try:
            ergebnis_foto = self._foto(
                "ergebnis", self.ergebnis.bild, groesse, Image.Resampling.NEAREST, crt
            )
        except (pk.PixelkornFehler, MemoryError) as fehler:
            if crt is None:
                raise
            # Lieber die Pixel-Art ohne Röhrenlook zeigen als eine leere Vorschau.
            grund = (
                fehler.text(self.sprache)
                if isinstance(fehler, pk.PixelkornFehler)
                else self.t("crt_speicher")
            )
            hinweise.append(self.t("crt_fehlgeschlagen", grund=grund))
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
        if self.rasterlinien.get() and faktor < RASTER_MIN_PX and not self._zellgitter_sichtbar():
            hinweise.append(self.t("raster_ab", zoom=RASTER_MIN_PX))
        if not ueberblenden:
            self._rasterlinien_zeichnen()
        return hinweise

    def _foto(
        self, name: str, bild: np.ndarray, groesse, verfahren, crt: tuple | None = None
    ) -> ImageTk.PhotoImage:
        """``crt``: die CRT-Werte als sortierte Paare; dann im Röhrenlook statt vergrößert."""
        schluessel = (name, groesse, self.thema, crt)
        foto = self._fotos.get(name)
        if foto is None or getattr(foto, "pixelkorn_schluessel", None) != schluessel:
            if crt is not None:
                faktor = groesse[0] // bild.shape[1], groesse[1] // bild.shape[0]
                gross = Image.fromarray(pk.crt_bild(bild, *faktor, **dict(crt)), "RGBA")
            else:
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
    def _zellgitter_sichtbar(self) -> bool:
        """Zell- oder Kachelgrenzen gibt es nur mit einer solchen Regel, und nur solange sie
        sich trennen lassen."""
        lage, ergebnis = self._lage, self.ergebnis
        if lage is None or ergebnis is None or ergebnis.zellen is None:
            return False
        zellen = ergebnis.zellen
        return min(zellen.breite, zellen.hoehe) * lage["faktor"] >= RASTER_MIN_PX

    def _rasterlinien_zeichnen(self) -> None:
        for ansicht in self.ansichten.values():
            ansicht.delete("raster")
        lage = self._lage
        if lage is None or not self.rasterlinien.get():
            return
        if lage["faktor"] >= RASTER_MIN_PX:
            self._pixellinien_zeichnen(lage)
        # Danach, damit die Pixellinien die Zellgrenzen nicht übermalen.
        if self._zellgitter_sichtbar():
            self._zellgitter_zeichnen(lage)

    def _pixellinien_zeichnen(self, lage: dict) -> None:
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

    def _zellgitter_zeichnen(self, lage: dict) -> None:
        zellen = self.ergebnis.zellen
        faktor, x, y = lage["faktor"], lage["x"], lage["y"]
        breite, hoehe = lage["groesse"]
        xs = linien(range(0, lage["breite"] + 1, zellen.breite), faktor, x)
        ys = linien(range(0, lage["hoehe"] + 1, zellen.hoehe), faktor, y)
        links = x
        if self.ansicht.get() == "ueberblenden":
            links = max(x, self._trenner_x())
        leinwand = self.ansichten["ergebnis"]
        for farbe, staerke in zip(ZELL_LINIE, (3, 1), strict=True):
            self._linien_setzen(
                leinwand,
                xs,
                ys,
                links,
                x + breite,
                y,
                y + hoehe,
                farbe,
                self._px(staerke),
                ("raster", "zellen"),
            )

    @staticmethod
    def _linien_setzen(
        ansicht, xs, ys, links, rechts, oben, unten, farbe=RASTER_FARBE, staerke=1, tags="raster"
    ) -> None:
        if rechts <= links:
            return
        for lx in xs:
            if links <= lx <= rechts:
                ansicht.create_line(lx, oben, lx, unten, fill=farbe, width=staerke, tags=tags)
        for ly in ys:
            ansicht.create_line(links, ly, rechts, ly, fill=farbe, width=staerke, tags=tags)

    # ------------------------------------------------------------- Maus in der Vorschau
    def _druecken(self, ansicht: tk.Canvas, e) -> None:
        if self._zuschnitt_werkzeug:
            if self._lage is None:  # noch kein Ergebnis: nichts zu messen, nichts zu schieben
                self._ziehen = {}
                return
            self._ziehen = {
                "art": "zuschnitt",
                "start": (e.x, e.y),
                "punkt": (ansicht.canvasx(e.x), ansicht.canvasy(e.y)),
                "bewegt": False,
            }
            return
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
        if z["art"] == "zuschnitt":
            self._zuschnitt_rahmen(
                ansicht, z["punkt"], (ansicht.canvasx(e.x), ansicht.canvasy(e.y))
            )
        elif z["art"] == "trenner":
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
        if z and z["art"] == "zuschnitt":
            self._zuschnitt_rahmen_weg()
            if z["bewegt"] and self._lage is not None and self.vorlage is not None:
                rechteck = zuschnitt_rechteck(
                    z["punkt"],
                    (ansicht.canvasx(e.x), ansicht.canvasy(e.y)),
                    self._lage["original"],
                    self._lage["faktor"],
                    self.vorlage.shape[:2],
                )
                if rechteck is not None:
                    self._zuschnitt_umschalten(False)
                    self._zuschnitt_aendern(zuschnitt_verketten(self.zuschnitt, rechteck))
            return
        # Ein Klick auf die Trennlinie greift sie nur; er hält keine Farbe fest.
        if z and not z["bewegt"] and z["art"] == "schieben" and self.pipette.get():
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
        pos = self._pixel_bei(ansicht, e)
        if (
            self.ansicht.get() == "ueberblenden"
            and self._lage is not None
            and not self._zuschnitt_werkzeug
            and self._am_trenner(ansicht, e)
        ):
            zeiger = "sb_h_double_arrow"
        elif self._zuschnitt_werkzeug and pos is not None:
            zeiger = "tcross"
        elif self.pipette.get() and pos is not None:
            zeiger = self._pipette_zeiger()
        else:
            zeiger = ""
        if str(ansicht.cget("cursor")) != zeiger:
            try:
                ansicht.configure(cursor=zeiger)
            except tk.TclError as fehler:
                # Etwa wenn eine Bereinigung die Zeigerdatei aus dem Temp-Ordner nahm.
                log.error("Pipetten-Zeiger verloren, nehme das Fadenkreuz: %s", fehler)
                self._pipette_zeiger_spec = "tcross"
                ansicht.configure(cursor="tcross")
        self._pipette_zeigen(pos if self.pipette.get() else None)

    def _zeiger_weg(self, ansicht: tk.Canvas) -> None:
        ansicht.configure(cursor="")
        self._pipette_zeigen()

    def _zeiger_auffrischen(self) -> None:
        """Zeiger und Infozeile sofort anpassen, nicht erst bei der nächsten Bewegung."""
        if not hasattr(self, "ansichten"):
            return
        x, y = self.root.winfo_pointerxy()
        unter = self.root.winfo_containing(x, y)
        for ansicht in self.ansichten.values():
            if ansicht is unter:
                ereignis = tk.Event()
                ereignis.x, ereignis.y = x - ansicht.winfo_rootx(), y - ansicht.winfo_rooty()
                self._zeiger(ansicht, ereignis)
                return
            ansicht.configure(cursor="")
        self._pipette_zeigen()

    # ------------------------------------------------------------- Zuschnitt
    def _zuschnitt_umschalten(self, an: bool | None = None) -> None:
        an = (not self._zuschnitt_werkzeug) if an is None else an
        if an and self.vorlage is None:
            an = False
        if an and self.pipette.get():
            self._pipette_umschalten(False)
        self._zuschnitt_werkzeug = an
        if not an and self._ziehen.get("art") == "zuschnitt":
            self._ziehen = {}
        self._zuschnitt_rahmen_weg()
        self._zuschnitt_knopf_faerben()
        self._zeiger_auffrischen()

    def _zuschnitt_knopf_faerben(self, hover: bool = False) -> None:
        self._werkzeug_knopf_faerben("zuschnitt_knopf", self._zuschnitt_werkzeug, hover)

    def _zuschnitt_knoepfe(self) -> None:
        knopf = getattr(self, "zuschnitt_weg_knopf", None)
        if knopf is not None and knopf.winfo_exists():
            knopf.configure(state="disabled" if self.zuschnitt is None else "normal")

    def _zuschnitt_rahmen(
        self, ansicht: tk.Canvas, a: tuple[float, float], b: tuple[float, float]
    ) -> None:
        self._zuschnitt_rahmen_weg()
        # Schwarz unter weißen Strichen: auf hellen wie dunklen Bildern zu sehen.
        ansicht.create_rectangle(*a, *b, outline="#000000", width=1, tags="zuschnitt")
        ansicht.create_rectangle(*a, *b, outline="#ffffff", dash=(4, 4), tags="zuschnitt")

    def _zuschnitt_rahmen_weg(self) -> None:
        for ansicht in getattr(self, "ansichten", {}).values():
            ansicht.delete("zuschnitt")

    def _zuschnitt_aendern(self, zuschnitt: tuple[int, int, int, int] | None) -> None:
        """Ein Zuschnitt ist ein eigener Schritt im Verlauf."""
        if self.quelle is None or zuschnitt == self.zuschnitt:
            return
        self._verlauf_festhalten(sofort=True)
        self._zuschnitt_anwenden(zuschnitt)
        self._verlauf_festhalten(sofort=True)

    def _zuschnitt_anwenden(self, zuschnitt: tuple[int, int, int, int] | None) -> None:
        if self.quelle is None or zuschnitt == self.zuschnitt:
            return
        bild = self.quelle if zuschnitt is None else pk.zuschneiden(self.quelle, *zuschnitt)
        self.zuschnitt = zuschnitt
        self._vorlage_wechseln(bild)
        self._zuschnitt_knoepfe()

    # ------------------------------------------------------------- Pipette als Werkzeug
    def _pipette_umschalten(self, an: bool | None = None) -> None:
        self.pipette.set(not self.pipette.get() if an is None else an)
        if self.pipette.get() and self._zuschnitt_werkzeug:
            self._zuschnitt_umschalten(False)
        self._pipette_knopf_faerben()
        self._zeiger_auffrischen()

    def _pipette_knopf_faerben(self, hover: bool = False) -> None:
        self._werkzeug_knopf_faerben("pipette_knopf", self.pipette.get(), hover)

    def _werkzeug_knopf_faerben(self, name: str, an: bool, hover: bool) -> None:
        knopf = getattr(self, name, None)
        if knopf is None or not knopf.winfo_exists():
            return
        f = self.farben
        if an:
            bg, fg = (f["ACCENT_DARK"] if hover else f["ACCENT"]), f["ON_ACCENT"]
        else:
            bg, fg = (f["BTN_HOVER"] if hover else f["BTN_BG"]), f["BTN_TEXT"]
        knopf.configure(bg=bg, fg=fg, activebackground=bg, activeforeground=fg)

    def _pipette_taste(self, e) -> str | None:
        return self._werkzeug_taste(e, self._pipette_umschalten)

    def _zuschnitt_taste(self, e) -> str | None:
        if self.vorlage is None:
            return None
        return self._werkzeug_taste(e, self._zuschnitt_umschalten)

    def _werkzeug_taste(self, e, umschalten: Callable[[], None]) -> str | None:
        # In Eingabefeldern ist ein Buchstabe ein Buchstabe; nur feste Auswahllisten tippen nichts.
        w = e.widget
        if isinstance(w, (tk.Entry, ttk.Entry)) and not (
            isinstance(w, ttk.Combobox) and w.instate(["readonly"])
        ):
            return None
        if e.state & 0x4:  # Strg+I und Strg+C bleiben frei
            return None
        umschalten()
        return "break"

    def _pipette_beenden_taste(self, _e) -> str | None:
        # Esc bricht zuerst ein laufendes Rechteck ab, dann das Zuschnitt-Werkzeug.
        if self._ziehen.get("art") == "zuschnitt":
            self._ziehen = {}
            self._zuschnitt_rahmen_weg()
            return "break"
        if self._zuschnitt_werkzeug:
            self._zuschnitt_umschalten(False)
            return "break"
        if not self.pipette.get():
            return None
        self._pipette_umschalten(False)
        return "break"

    def _pipette_zeiger(self) -> str:
        """Der eigene Pipetten-Zeiger; geht das Schreiben oder Laden schief, das
        Fadenkreuz von Tk – gemessen wird trotzdem, nur sieht der Zeiger anders aus."""
        if self._pipette_zeiger_spec is None:
            try:
                datei = pipette_zeiger_datei(Path(tempfile.gettempdir()))
                # Als einelementige Tcl-Liste: So übersteht ein Pfad mit Leerzeichen das
                # Zerlegen; cget liefert sie fertig gequotet zurück.
                self.root.configure(cursor=("@" + datei.as_posix(),))
                spec = str(self.root.cget("cursor"))
                self.root.configure(cursor="")
            except (OSError, tk.TclError) as fehler:
                log.error("Pipetten-Zeiger nicht nutzbar, nehme das Fadenkreuz: %s", fehler)
                spec = "tcross"
            self._pipette_zeiger_spec = spec
        return self._pipette_zeiger_spec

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
        elif not self.pipette.get():
            # Ohne Pipette nur, was fest markiert ist (z. B. über die Farbliste).
            inhalt = (
                ""
                if self._festgehalten is None
                else self.t("pipette_fest", inhalt=self._farb_text(self._festgehalten))
            )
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
        self._fest_knopf_zeigen()
        gesamt = sum(self._anteile.values())
        self.farbliste_titel.configure(
            text=self.t("farbliste_titel", anzahl=len(eintraege))
            if eintraege
            else self.t("farbliste")
        )
        zeile = self._px(FARBLISTE_ZEILE_PX)
        breite = max(liste.winfo_width(), self._px(FARBLISTE_BREITE_PX))
        markiert = None
        gezeigt, weitere = farbliste_eintraege(eintraege)
        for i, (rgb, anzahl) in enumerate(gezeigt):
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
            vergleich = self._festgehalten is not None and rgb != self._festgehalten
            if vergleich:
                wert = pk.kontrastverhaeltnis(rgb, self._festgehalten)
                rechts = kontrast_text(wert, self.sprache)
            else:
                rechts = f"{anteil_text(anzahl, gesamt, self.sprache)} %"
            text_id = liste.create_text(
                breite - 8,
                y + zeile // 2,
                text=rechts,
                anchor="e",
                font=FONT_SMALL,
                fill=schrift,
                tags="rechts",
            )
            # Das Zeichen trägt die Warnung, nicht die Farbe allein (Farbsehschwäche).
            if vergleich and kontrast_schwach(wert):
                links = liste.bbox(text_id)[0]
                liste.create_text(
                    links - 4,
                    y + zeile // 2,
                    text="▲",
                    anchor="e",
                    font=FONT_SMALL,
                    fill=f["DANGER"],
                    tags="schwach",
                )
        if weitere:
            liste.create_text(
                12,
                len(gezeigt) * zeile + zeile // 2,
                text=self.t("farbliste_weitere", anzahl=weitere),
                anchor="w",
                font=FONT_SMALL,
                fill=f["MUTED"],
                tags="weitere",
            )
        hoehe = (len(gezeigt) + (1 if weitere else 0)) * zeile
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
        if 0 <= i < len(farbliste_eintraege(eintraege)[0]):
            rgb = eintraege[i][0]
            self._festgehalten = None if rgb == self._festgehalten else rgb
            self._farbliste_zeichnen()
            self._pipette_zeigen()

    # ------------------------------------------------------------- Speichern
    def _speichern_im_hintergrund(
        self,
        arbeit: Callable[[], Path],
        stand: Stand | None = None,
        hinweise: list[tuple[str, str]] | None = None,
    ) -> None:
        """``stand``: die Einstellungen des gespeicherten Bildes (None bei der Palette).
        ``hinweise`` füllt ``arbeit``; sie erscheinen nach dem Speichern im Status."""
        vorlage = self.vorlage

        def ziel():
            try:
                pfad = arbeit()
                self._ereignisse.put(("gespeichert", pfad, stand, vorlage, tuple(hinweise or ())))
            except Exception as fehler:  # noqa: BLE001 – fehler_zeigen protokolliert Unerwartetes
                self._ereignisse.put(("fehler", fehler))

        self._status_setzen("rechnet", self.t("status_rechnet"))
        faden = threading.Thread(target=ziel, daemon=True)
        self._speicherfaeden = [t for t in self._speicherfaeden if t.is_alive()] + [faden]
        faden.start()

    def _gespeichert_melden(self, pfad: Path, hinweise: Sequence[tuple[str, str]]) -> None:
        inhalt = self.t("status_gespeichert", pfad=pfad)
        for deutsch, englisch in hinweise:
            inhalt += " · " + (deutsch if self.sprache == "de" else englisch)
        self._status_setzen("hinweis" if hinweise else "fertig", inhalt)

    def _systemformate(self) -> tuple[pk.Systemformat, ...]:
        modus = self.ergebnis.modus if self.ergebnis is not None else None
        return pk.systemformate(pk.profil_zum_modus(modus), modus)

    def _vorschlag(self, endung: str) -> Path:
        # Ein inzwischen fehlender Ordner (gelöscht, Laufwerk ab) fällt auf den nächsten zurück.
        kandidaten = (self._speicherordner, self.config.get("ordner"))
        ordner = next((Path(k) for k in kandidaten if k and Path(k).is_dir()), Path.home())
        stamm = Path(self.vorlage_name).stem if self.vorlage_name else "pixelkorn"
        return freier_name(ordner / f"{stamm}_pixelkorn{endung}")

    def bild_speichern(self, warten: bool = False) -> bool:
        """Fragt nach dem Ziel und speichert. Mit ``warten`` gleich hier statt im
        Hintergrund – die Nachfrage vor dem Verwerfen muss wissen, ob es geklappt hat.
        False heißt: abgebrochen oder gescheitert."""
        if self.ergebnis is None:
            self.fehler_zeigen(
                pk.PixelkornFehler(
                    text("de", "fehler_kein_ergebnis"), text("en", "fehler_kein_ergebnis")
                )
            )
            return False
        try:
            faktor = _ganzzahl(self.werte(), "skalieren", 1, 64, "skalieren")
        except pk.PixelkornFehler as fehler:
            self.fehler_zeigen(fehler)
            return False
        # Vor dem Dialog: Ein Ergebnis, das währenddessen eintrifft, passt nicht zu den Formaten.
        ergebnis = self.ergebnis
        stand = self._ergebnis_stand
        formate = self._systemformate()
        sprache = self.sprache  # Die Dateitypen tragen die Sprache beim Öffnen des Dialogs.
        vorschlag = self._vorschlag(".png")
        typ = tk.StringVar(self.root, DATEITYP_PNG)
        pfad = filedialog.asksaveasfilename(
            parent=self.root,
            initialdir=str(vorschlag.parent),
            initialfile=vorschlag.name,
            defaultextension=".png",
            filetypes=[(DATEITYP_PNG, "*.png")]
            + [(f.dateityp(sprache), f"*{f.endung}") for f in formate],
            typevariable=typ,
            confirmoverwrite=False,
        )
        if not pfad:
            return False
        pfad = Path(pfad)
        self._speicherordner = pfad.parent
        systemformat = speicherformat(pfad, typ.get(), formate, sprache)
        begleitung: list[Path] = []
        if systemformat is not None:
            if pfad.suffix.lower() != systemformat.endung:
                pfad = pfad.with_name(pfad.name + systemformat.endung)
            begleitung = pk.begleitpfade(pfad, systemformat)
        vorhanden = zu_ersetzen(pfad, systemformat)
        if vorhanden:
            frage = (
                self.t("format_ersetzen", name=vorhanden[0].name)
                if len(vorhanden) == 1
                else self.t("format_ersetzen_mehrere", namen=", ".join(p.name for p in vorhanden))
            )
            antworten = [("ersetzen", "format_antwort_ersetzen")]
            if self._fragen(self.t("format_ersetzen_titel"), frage, antworten) != "ersetzen":
                return False
        bild = ergebnis.bild
        indiziert = bool(self.vars["indiziert"].get())
        faktoren = (faktor, faktor)
        if self.vars["bildschirm"].get() and ergebnis.pixelform is not None:
            faktoren = pk.bildschirm_faktoren(ergebnis.pixelform, faktor)
        hinweise: list[tuple[str, str]] = []
        if systemformat is not None and (faktoren != (1, 1) or indiziert):
            hinweise.append(TEXTE["hinweis_format_eins_zu_eins"])
        if begleitung:
            namen = ", ".join(p.name for p in begleitung)
            hinweise.append(
                (
                    text("de", "hinweis_begleitdatei", namen=namen),
                    text("en", "hinweis_begleitdatei", namen=namen),
                )
            )
        gewaehlt = any(typ.get() == f.dateityp(sprache) for f in formate)
        if systemformat is None and (pfad.suffix.lower() != ".png" or gewaehlt):
            endung = pfad.suffix or "–"
            hinweise.append(
                (
                    text("de", "hinweis_als_png", endung=endung),
                    text("en", "hinweis_als_png", endung=endung),
                )
            )

        def arbeit() -> Path:
            if systemformat is not None:
                pk.systemformat_speichern(
                    systemformat.kennung,
                    bild,
                    ergebnis.palette,
                    ergebnis.modus,
                    pfad,
                    hinweise,
                    ergebnis.unterpaletten,
                )
            else:
                pk.png_speichern(pk.vergroessern(bild, *faktoren), pfad, indiziert)
            return pfad

        if not warten:
            self._speichern_im_hintergrund(arbeit, stand, hinweise)
            return True
        try:
            ziel = arbeit()
        except Exception as fehler:  # noqa: BLE001 – fehler_zeigen protokolliert Unerwartetes
            self.fehler_zeigen(fehler)
            return False
        self._gespeichert = stand
        self._gespeichert_melden(ziel, hinweise)
        return True

    def crt_bild_speichern(self) -> None:
        """Speichert das Ergebnis im Röhrenlook; zählt nicht als gespeicherte Pixel-Art."""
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
        form = self.ergebnis.pixelform if self.vars["bildschirm"].get() else None
        faktoren = pk.crt_faktoren(form, faktor)
        bild = self.ergebnis.bild
        try:
            pk.crt_groesse_pruefen(bild.shape[1] * faktoren[0], bild.shape[0] * faktoren[1])
        except pk.PixelkornFehler as fehler:
            self.fehler_zeigen(fehler)
            return
        werte = self._crt_werte()
        vorschlag = self._vorschlag("_crt.png")
        pfad = filedialog.asksaveasfilename(
            parent=self.root,
            initialdir=str(vorschlag.parent),
            initialfile=vorschlag.name,
            defaultextension=".png",
            filetypes=[(DATEITYP_PNG, "*.png")],
        )
        if not pfad:
            return
        self._speicherordner = Path(pfad).parent

        def arbeit() -> Path:
            pk.png_speichern(pk.crt_bild(bild, *faktoren, **werte), pfad)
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
        self._speicherordner = Path(pfad).parent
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

    def stapel_oeffnen(self) -> None:
        dialog = self.stapel_dialog
        if dialog is not None and dialog.fenster.winfo_exists():
            dialog.fenster.deiconify()
            dialog.fenster.lift()
            dialog.fenster.focus_set()
            return
        self.stapel_dialog = StapelDialog(self)
        self.stapel_dialog.zeigen()

    # ------------------------------------------------------------- Ende
    def schliessen(self) -> None:
        stapel = self.stapel_dialog
        try:
            if not self._verwerfen_ok():
                return
            if (
                stapel is not None
                and stapel.laeuft
                and (
                    self._fragen(
                        self.t("frage_stapel_titel"),
                        self.t("frage_stapel"),
                        [("stapel_abbrechen", "antwort_stapel_abbrechen")],
                    )
                    != "stapel_abbrechen"
                )
            ):
                return
        except Exception:
            # Sonst ließe sich das Fenster nie mehr schließen.
            log.exception("Nachfrage vor dem Schließen gescheitert")
        if stapel is not None:
            stapel.abbrechen_signal.set()
        # Ein laufendes Speichern darf das Schließen nicht still abbrechen.
        for faden in self._speicherfaeden:
            faden.join(SPEICHERN_WARTEN_S)
            if faden.is_alive():
                log.error("Speichern beim Schließen nicht beendet")
        if stapel is not None:
            # Wurde das letzte Bild nicht mehr fertig, soll kein leerer Platzhalter bleiben.
            for pfad in stapel.platzhalter.alle():
                pk.reservierung_freigeben(pfad)
                log.error("Stapel beim Schließen nicht fertig: %s", pfad)
        self._geschlossen = True
        self.config.update(
            sprache=self.sprache,
            thema=self.thema,
            werte=werte_bereinigen(self.werte()),
            geometrie=self.root.geometry(),
            ansicht=self.ansicht.get(),
            rasterlinien=self.rasterlinien.get(),
            farbliste=self.farbliste_zeigen.get(),
            crt=self.crt.get(),
            crt_werte=self._crt_werte(),
        )
        config_speichern(self.config)
        if self.ablage is not None:
            self.ablage.loesen()
        self.root.destroy()


def symbol_quelle() -> Path:
    """Woher die Titelleiste ihr Symbol nimmt.

    Die EXE trägt das Symbol als Ressource, Windows liest es direkt aus ihr;
    das Skript nimmt die .ico neben sich. Bewusst nicht ``app_ordner()``: Der
    weicht bei schreibgeschütztem Programmordner auf das Benutzerverzeichnis aus.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    return Path(__file__).resolve().parent / SYMBOL_NAME


def fenstersymbol_setzen(root: tk.Tk) -> None:
    quelle = symbol_quelle()
    if sys.platform != "win32" or not quelle.is_file():
        return
    try:
        root.iconbitmap(default=str(quelle))
    except tk.TclError as fehler:
        # Ohne Symbol ist das Programm unschön, aber benutzbar – kein Startabbruch.
        log.error("Programmsymbol nicht gesetzt: %s", fehler)


def selbsttest(bericht: Path) -> int:
    """Oberfläche einmal aufbauen und wieder schließen – Rauchtest der fertigen EXE.

    Die Einstellungen gehen in einen Wegwerfordner, damit neben der EXE nichts
    entsteht, was danach ins ZIP gepackt würde. Das Ergebnis steht in ``bericht``,
    weil eine Fenster-EXE keine Konsole hat; protokollierte Fehler zählen mit.
    """
    global _APP_ORDNER
    import shutil
    import traceback

    class Sammler(logging.Handler):
        def __init__(self) -> None:
            super().__init__(logging.ERROR)
            self.meldungen: list[str] = []

        def emit(self, record: logging.LogRecord) -> None:
            self.meldungen.append(self.format(record))

    sammler = Sammler()
    log.addHandler(sammler)
    log.setLevel(logging.ERROR)
    vorher, ordner = _APP_ORDNER, Path(tempfile.mkdtemp(prefix="pixelkorn-selbsttest-"))
    _APP_ORDNER = ordner
    try:
        root = tk.Tk()
        root.withdraw()
        fenstersymbol_setzen(root)
        App(root)
        root.update_idletasks()
        root.destroy()
        ergebnis = "\n".join(sammler.meldungen)
    except Exception:  # der Bericht ist der einzige Weg nach draußen
        ergebnis = traceback.format_exc()
    finally:
        log.removeHandler(sammler)
        _APP_ORDNER = vorher
        shutil.rmtree(ordner, ignore_errors=True)
    bericht.write_text(ergebnis or "ok", encoding="utf-8")
    return 1 if ergebnis else 0


def main() -> None:
    argumente = sys.argv[1:]
    if len(argumente) == 2 and argumente[0] == "--selbsttest":
        sys.exit(selbsttest(Path(argumente[1])))
    protokoll_einrichten()
    if sys.platform == "win32":
        import ctypes

        # Scharfe Schrift auf hochauflösenden Bildschirmen statt hochskalierter Unschärfe.
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    fenstersymbol_setzen(root)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

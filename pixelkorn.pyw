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
    "original": ("Original", "Original"),
    "ergebnis": ("Ergebnis", "Result"),
    "zoom": ("Zoom", "Zoom"),
    "einpassen": ("Einpassen", "Fit"),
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
        "Strg+Umschalt+S Palette speichern, Strg+Plus und Strg+Minus zoomen.",
        "Pixelkorn turns images into true pixel art: every pixel one pixel, a limited "
        "palette, optionally with a detected grid for images in pixel-art style.\n\n"
        "Keyboard: Ctrl+O open, Ctrl+V paste, Ctrl+S save image, Ctrl+Shift+S save "
        "palette, Ctrl+Plus and Ctrl+Minus zoom.",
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


@dataclass
class Ergebnis:
    bild: np.ndarray
    palette: np.ndarray
    erkannt: pk.Raster | None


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
    bild, palette = pk.verarbeiten(auftrag.vorlage, e, erkannt)
    return Ergebnis(bild, palette, erkannt)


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


def passender_zoom(bild_groesse: tuple[int, int], flaeche: tuple[int, int]) -> int:
    """Größter ganzzahlige Faktor, mit dem das Bild in die Fläche passt (mindestens 1)."""
    (bw, bh), (fw, fh) = bild_groesse, flaeche
    return max(1, min(fw // max(bw, 1), fh // max(bh, 1)))


# ---------------------------------------------------------------------------
# Oberfläche
# ---------------------------------------------------------------------------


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
        stil.configure(
            "Vertical.TScrollbar",
            background=f["BTN_BG"],
            troughcolor=f["BG"],
            bordercolor=f["BG"],
            arrowcolor=f["MUTED"],
        )

    def _aufbauen(self) -> None:
        for kind in self.root.winfo_children():
            kind.destroy()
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
        return knopf

    def _px(self, wert: int) -> int:
        return round(wert * self._skala)

    def _bearbeiten_aufbauen(self, eltern: tk.Frame) -> None:
        f = self.farben
        # Links die Karten in einer rollbaren Spalte, rechts die Vorschau.
        spalte = tk.Frame(eltern, bg=f["BG"], width=340)
        spalte.pack(side="left", fill="y", pady=(8, 0))
        spalte.pack_propagate(False)
        leinwand = tk.Canvas(spalte, bg=f["BG"], highlightthickness=0, width=320)
        rollen = ttk.Scrollbar(spalte, orient="vertical", command=leinwand.yview)
        leinwand.configure(yscrollcommand=rollen.set)
        rollen.pack(side="right", fill="y")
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
        spalte.configure(width=breite + rollen.winfo_reqwidth())

        rechts = tk.Frame(eltern, bg=f["BG"])
        rechts.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=(8, 0))
        leiste = tk.Frame(rechts, bg=f["BG"])
        leiste.pack(fill="x", pady=(0, 6))
        tk.Label(leiste, text=self.t("zoom"), font=FONT_SMALL, bg=f["BG"], fg=f["MUTED"]).pack(
            side="left"
        )
        zoom_namen = {"fit": self.t("einpassen"), **{str(z): f"{z}×" for z in ZOOM_STUFEN}}
        self.zoom_wahl = ttk.Combobox(
            leiste, values=list(zoom_namen.values()), state="readonly", width=10, font=FONT_SMALL
        )
        self.zoom_wahl.set(zoom_namen.get(self.zoom.get(), zoom_namen["fit"]))
        zoom_von = {v: k for k, v in zoom_namen.items()}

        def zoom_gewaehlt(_e=None):
            self.zoom.set(zoom_von[self.zoom_wahl.get()])
            self._vorschau_zeichnen()

        self.zoom_wahl.bind("<<ComboboxSelected>>", zoom_gewaehlt)
        self.zoom_wahl.pack(side="left", padx=(6, 0))
        self.zoom_hinweis = tk.Label(leiste, text="", font=FONT_SMALL, bg=f["BG"], fg=f["MUTED"])
        self.zoom_hinweis.pack(side="left", padx=(8, 0))

        flaechen = tk.Frame(rechts, bg=f["BG"])
        flaechen.pack(fill="both", expand=True)
        flaechen.columnconfigure((0, 1), weight=1, uniform="vorschau")
        flaechen.rowconfigure(1, weight=1)
        self.ansichten: dict[str, tk.Canvas] = {}
        for spalte_nr, name in enumerate(("original", "ergebnis")):
            tk.Label(
                flaechen, text=self.t(name), font=FONT_BOLD, bg=f["BG"], fg=f["TEXT"], anchor="w"
            ).grid(row=0, column=spalte_nr, sticky="w", padx=(0 if spalte_nr == 0 else 6, 0))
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
            ansicht.bind("<ButtonPress-1>", lambda e, a=ansicht: a.scan_mark(e.x, e.y))
            ansicht.bind("<B1-Motion>", lambda e, a=ansicht: a.scan_dragto(e.x, e.y, gain=1))
            self.ansichten[name] = ansicht

    def _mausrad(self, ereignis) -> str | None:
        """Rollt die Kartenspalte, wo immer der Zeiger in ihr steht.

        Eine Bindung über <Enter>/<Leave> der Spalte reißt ab, sobald der Zeiger
        auf einen Regler wechselt; deshalb wird hier bei jedem Dreh nachgesehen.
        """
        leinwand = self._rollspalte
        try:
            unter = self.root.winfo_containing(ereignis.x_root, ereignis.y_root)
        except (tk.TclError, KeyError):
            unter = None
        if leinwand is None or unter is None or not leinwand.winfo_exists():
            return "break"
        pfad, spalte = str(unter), str(leinwand)
        if ereignis.delta and (pfad == spalte or pfad.startswith(spalte + ".")):
            schritte = ereignis.delta // 120 or (1 if ereignis.delta > 0 else -1)
            leinwand.yview_scroll(-schritte, "units")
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
        self._beschriftung(zeile, name)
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
        ttk.Scale(eltern, from_=unten, to=oben, orient="horizontal", variable=var).pack(
            fill="x", pady=(0, 4)
        )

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
        return ttk.Spinbox(
            eltern,
            from_=unten,
            to=oben,
            increment=schritt,
            textvariable=self.vars[name],
            width=7,
            font=FONT_SMALL,
        )

    def _karte_raster(self, eltern) -> None:
        innen = self._karte(eltern, "karte_raster")
        for modus, unten, oben, schritt in (
            ("breite", 1, 4096, 1),
            ("hoehe", 1, 4096, 1),
            ("block", 1, 512, 0.5),
        ):
            zeile = self._zeile(innen)
            ttk.Radiobutton(
                zeile, text=self.t(modus), value=modus, variable=self.vars["raster_modus"]
            ).pack(side="left")
            self._zahlfeld(zeile, modus, unten, oben, schritt).pack(side="right")
        ttk.Radiobutton(
            self._zeile(innen),
            text=self.t("auto"),
            value="auto",
            variable=self.vars["raster_modus"],
        ).pack(side="left")

    def _karte_verkleinern(self, eltern) -> None:
        innen = self._karte(eltern, "karte_verkleinern")
        for modus in VERKLEINERN_MODI:
            ttk.Radiobutton(
                self._zeile(innen),
                text=self.t(f"verkleinern_{modus}"),
                value=modus,
                variable=self.vars["verkleinern"],
            ).pack(side="left")

    def _karte_farben(self, eltern) -> None:
        innen = self._karte(eltern, "karte_farben")
        zeile = self._zeile(innen)
        ttk.Radiobutton(
            zeile, text=self.t("farbanzahl"), value="anzahl", variable=self.vars["farben_modus"]
        ).pack(side="left")
        self._zahlfeld(zeile, "farben", 2, 256).pack(side="right")
        zeile = self._zeile(innen)
        ttk.Radiobutton(
            zeile, text=self.t("feste_palette"), value="palette", variable=self.vars["farben_modus"]
        ).pack(side="left")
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
        ttk.Checkbutton(
            self._zeile(innen), text=self.t("transparenz"), variable=self.vars["transparenz_an"]
        ).pack(side="left")
        self._schieber(innen, "transparenz", 1, 255, einheit="")
        ttk.Checkbutton(
            self._zeile(innen), text=self.t("einzelpixel"), variable=self.vars["einzelpixel"]
        ).pack(side="left")
        zeile = self._zeile(innen)
        ttk.Checkbutton(zeile, text=self.t("umriss"), variable=self.vars["umriss_an"]).pack(
            side="left"
        )
        self.umriss_muster = tk.Label(
            zeile, width=3, bg=self.vars["umriss_farbe"].get(), relief="solid", bd=1
        )
        self.umriss_muster.pack(side="right")
        self._knopf(zeile, "umriss_farbe", self.umrissfarbe_waehlen).pack(side="right", padx=(0, 6))
        ttk.Checkbutton(
            self._zeile(innen),
            text=self.t("umriss_erweitern"),
            variable=self.vars["umriss_erweitern"],
        ).pack(side="left", padx=(20, 0))

    def _karte_speichern(self, eltern) -> None:
        innen = self._karte(eltern, "karte_speichern")
        zeile = self._zeile(innen)
        self._beschriftung(zeile, "skalieren")
        self._zahlfeld(zeile, "skalieren", 1, 64).pack(side="right")
        ttk.Checkbutton(
            self._zeile(innen), text=self.t("indiziert"), variable=self.vars["indiziert"]
        ).pack(side="left")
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
    def zoomen(self, richtung: int) -> None:
        if self.ergebnis is None:
            return
        aktuell = self._zoomfaktor()
        stufen = ZOOM_STUFEN
        if richtung > 0:
            neu = next((z for z in stufen if z > aktuell), stufen[-1])
        else:
            neu = next((z for z in reversed(stufen) if z < aktuell), stufen[0])
        self.zoom.set(str(neu))
        if hasattr(self, "zoom_wahl"):
            self.zoom_wahl.set(f"{neu}×")
        self._vorschau_zeichnen()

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

    def _vorschau_zeichnen(self) -> None:
        self._vorschau_id = None
        if not hasattr(self, "ansichten"):
            return
        f = self.farben
        for ansicht in self.ansichten.values():
            ansicht.delete("all")
            ansicht.xview_moveto(0)
            ansicht.yview_moveto(0)
        if self.vorlage is None:
            ansicht = self.ansichten["original"]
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
            return
        hinweis = ""
        if self.ergebnis is not None:
            gewaehlt = self._zoomfaktor()
            h, w = self.ergebnis.bild.shape[:2]
            faktor = min(gewaehlt, vorschau_faktor_grenze(w, h))
            if faktor < gewaehlt:
                hinweis = self.t("zoom_begrenzt", faktor=faktor)
            groesse = (w * faktor, h * faktor)
            self._bild_zeigen("ergebnis", self.ergebnis.bild, groesse, Image.Resampling.NEAREST)
        else:
            ansicht = self.ansichten["ergebnis"]
            vh, vw = self.vorlage.shape[:2]
            fw, fh = max(ansicht.winfo_width() - 8, 1), max(ansicht.winfo_height() - 8, 1)
            massstab = min(fw / vw, fh / vh)
            groesse = (max(1, round(vw * massstab)), max(1, round(vh * massstab)))
        self._bild_zeigen("original", self._vorschau_quelle, groesse, Image.Resampling.LANCZOS)
        self.zoom_hinweis.configure(text=hinweis)

    def _bild_zeigen(self, name: str, bild: np.ndarray, groesse, verfahren) -> None:
        ansicht = self.ansichten[name]
        schluessel = (name, groesse, self.thema)
        foto = self._fotos.get(name)
        if foto is None or getattr(foto, "pixelkorn_schluessel", None) != schluessel:
            gross = Image.fromarray(bild, "RGBA").resize(groesse, verfahren)
            foto = ImageTk.PhotoImage(
                Image.fromarray(auf_schachbrett(np.asarray(gross)), "RGB"), master=self.root
            )
            foto.pixelkorn_schluessel = schluessel
            self._fotos[name] = foto
        breite, hoehe = ansicht.winfo_width(), ansicht.winfo_height()
        x = max((breite - groesse[0]) // 2, 0)
        y = max((hoehe - groesse[1]) // 2, 0)
        ansicht.create_image(x, y, image=foto, anchor="nw")
        ansicht.configure(scrollregion=(0, 0, max(breite, groesse[0]), max(hoehe, groesse[1])))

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

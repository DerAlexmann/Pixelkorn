"""Pixelkorn-Kern: reine Funktionen von der Bildvorlage zur Pixel-Art.

Bilder sind NumPy-Felder (Höhe × Breite × 4, uint8, RGBA), Paletten Felder
(N × 3, uint8). Keine Funktion verändert ihre Eingaben; Ein- und Ausgabe gibt es
nur in den ausdrücklichen Lade- und Speicherfunktionen. Die Oberfläche und die
Kommandozeile bauen darauf auf.

Verarbeitungskette (Schritte nach docs/konzept.md):
1 Vorbereiten → 2 Raster → 3 Verkleinern → 4 Farben → 6 Aufräumen → 7 Export.
"""

from __future__ import annotations

import argparse
import contextlib
import itertools
import json
import math
import os
import re
import struct
import sys
import threading
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError

APP_NAME = "Pixelkorn"
APP_VERSION = "1.0.0"

# Palettendateien sind klein; die Grenze schützt vor versehentlich gewählten
# Riesendateien, die sonst vollständig in den Speicher gelesen würden.
MAX_PALETTENDATEI = 1024 * 1024
MAX_INDIZIERT = 256
# Mehr Farben braucht keine Pixel-Art, und jede weitere kostet in der Farbwahl Speicher
# (Abstände eindeutige Farben × Palette); 1 MiB Text fasst sonst rund 150 000.
MAX_PALETTENFARBEN = MAX_INDIZIERT
# Obergrenze für angehängte Nummern (bild_2.png …), damit die Suche endet.
MAX_NUMMER = 9999
# Pixel je Rechenstreifen beim Mittelwert: rund 128 MB Zwischenspeicher.
_STREIFEN_PIXEL = 1 << 22
# Größtes Bild, das vergroessern() erzeugt: 2**28 Pixel sind als RGBA 1 GiB.
# Darüber würde ein hoher Faktor auf großem Ergebnis den Rechner auslagern lassen.
MAX_AUSGABE_PIXEL = 1 << 28


class PixelkornFehler(Exception):
    """Fehler mit einer Meldung, die sich direkt dem Anwender zeigen lässt.

    ``str(fehler)`` ist deutsch (Kommandozeile); ``text("en")`` liefert die
    englische Fassung für die Oberfläche.
    """

    def __init__(self, deutsch: str, englisch: str) -> None:
        super().__init__(deutsch)
        self.englisch = englisch

    def text(self, sprache: str) -> str:
        return self.englisch if sprache == "en" else str(self)


# ---------------------------------------------------------------------------
# Grundlagen
# ---------------------------------------------------------------------------


def _pruefe_bild(bild: np.ndarray) -> None:
    if bild.ndim != 3 or bild.shape[2] != 4 or bild.dtype != np.uint8:
        raise PixelkornFehler(
            f"Erwartet wird ein RGBA-Bild (H × B × 4, uint8), nicht {bild.shape} {bild.dtype}.",
            f"Expected an RGBA image (H × W × 4, uint8), not {bild.shape} {bild.dtype}.",
        )
    if bild.shape[0] == 0 or bild.shape[1] == 0:
        raise PixelkornFehler("Das Bild ist leer.", "The image is empty.")


def _pruefe_palette(palette: np.ndarray) -> None:
    if palette.ndim != 2 or palette.shape[1] != 3 or palette.dtype != np.uint8:
        raise PixelkornFehler(
            f"Erwartet wird eine Palette (N × 3, uint8), nicht {palette.shape} {palette.dtype}.",
            f"Expected a palette (N × 3, uint8), not {palette.shape} {palette.dtype}.",
        )
    if len(palette) == 0:
        raise PixelkornFehler("Die Palette ist leer.", "The palette is empty.")


def _packen(bild: np.ndarray) -> np.ndarray:
    """RGBA-Pixel als eine uint32-Zahl je Pixel; voll Transparentes wird gleich."""
    b = bild.astype(np.uint32)
    gepackt = (b[..., 0] << 24) | (b[..., 1] << 16) | (b[..., 2] << 8) | b[..., 3]
    return np.where(b[..., 3] == 0, np.uint32(0), gepackt)


def _entpacken(gepackt: np.ndarray) -> np.ndarray:
    g = gepackt.astype(np.uint32)
    kanaele = [(g >> s) & 0xFF for s in (24, 16, 8, 0)]
    return np.stack(kanaele, axis=-1).astype(np.uint8)


# ---------------------------------------------------------------------------
# Schritt 1: Vorbereiten
# ---------------------------------------------------------------------------

# Faktoren wie bei Pillow ImageEnhance: 1 lässt das Bild unverändert.
FAKTOR_MIN = 0.0
FAKTOR_MAX = 3.0


def vorbereiten(
    bild: np.ndarray,
    helligkeit: float = 1.0,
    kontrast: float = 1.0,
    saettigung: float = 1.0,
    schaerfe: float = 1.0,
) -> np.ndarray:
    """Helligkeit, Kontrast, Sättigung und Schärfe der Vorlage; Deckkraft bleibt."""
    _pruefe_bild(bild)
    faktoren = {
        ("Helligkeit", "Brightness"): helligkeit,
        ("Kontrast", "Contrast"): kontrast,
        ("Sättigung", "Saturation"): saettigung,
        ("Schärfe", "Sharpness"): schaerfe,
    }
    for (name, englisch), faktor in faktoren.items():
        if not (math.isfinite(faktor) and FAKTOR_MIN <= faktor <= FAKTOR_MAX):
            raise PixelkornFehler(
                f"{name} muss zwischen {FAKTOR_MIN:g} und {FAKTOR_MAX:g} liegen, nicht {faktor}.",
                f"{englisch} must be between {FAKTOR_MIN:g} and {FAKTOR_MAX:g}, not {faktor}.",
            )
    if all(f == 1.0 for f in faktoren.values()):
        return bild.copy()
    # Pillow rechnet in uint8 – kein Zwischenfeld in float über das ganze Bild.
    rgb = Image.fromarray(np.ascontiguousarray(bild[..., :3]), "RGB")
    if helligkeit != 1.0:
        rgb = ImageEnhance.Brightness(rgb).enhance(helligkeit)
    if kontrast != 1.0:
        # Wie ImageEnhance.Contrast, aber der Mittelwert zählt nur sichtbare
        # Pixel – sonst zögen unsichtbare (oft schwarze) ihn nach unten.
        grau = Image.new("L", rgb.size, _sichtbare_mittelhelligkeit(rgb, bild[..., 3]))
        rgb = Image.blend(grau.convert("RGB"), rgb, kontrast)
    if saettigung != 1.0:
        rgb = ImageEnhance.Color(rgb).enhance(saettigung)
    if schaerfe != 1.0:
        rgb = ImageEnhance.Sharpness(rgb).enhance(schaerfe)
    ergebnis = bild.copy()
    ergebnis[..., :3] = np.asarray(rgb)
    return ergebnis


def _sichtbare_mittelhelligkeit(rgb: Image.Image, alpha: np.ndarray) -> int:
    hell = np.asarray(rgb.convert("L"))
    sichtbar = alpha > 0
    if not sichtbar.any():
        return 0
    # Summe in int64, damit auch sehr große Bilder nicht überlaufen.
    return int(hell[sichtbar].sum(dtype=np.int64) / np.count_nonzero(sichtbar) + 0.5)


# ---------------------------------------------------------------------------
# Schritt 2: Raster
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Raster:
    """Zellgrenzen in Bildpixeln: ``kanten_x[i]`` bis ``kanten_x[i+1]`` ist Spalte i.

    Die Grenzen dürfen ungleichmäßig sein – so übergibt die Rastererkennung
    gefundene Zellen direkt.
    """

    kanten_x: np.ndarray
    kanten_y: np.ndarray

    @property
    def spalten(self) -> int:
        return len(self.kanten_x) - 1

    @property
    def zeilen(self) -> int:
        return len(self.kanten_y) - 1


def _kanten(laenge: int, zellen: int) -> np.ndarray:
    if zellen < 1:
        raise PixelkornFehler(
            "Das Raster braucht mindestens eine Zelle je Richtung.",
            "The grid needs at least one cell in each direction.",
        )
    if zellen > laenge:
        raise PixelkornFehler(
            f"{zellen} Zellen passen nicht in {laenge} Pixel – die Zielgröße ist "
            "größer als die Vorlage.",
            f"{zellen} cells do not fit into {laenge} pixels – the target size is "
            "larger than the source.",
        )
    return np.round(np.linspace(0, laenge, zellen + 1)).astype(np.int64)


def raster_aus_zielgroesse(
    breite: int,
    hoehe: int,
    ziel_breite: int | None = None,
    ziel_hoehe: int | None = None,
    pixelform: tuple[int, int] = (1, 1),
) -> Raster:
    """Raster für eine Zielgröße; fehlt eine Seite, folgt sie dem Seitenverhältnis.

    ``pixelform`` (Breite : Höhe eines Bildschirmpixels) hält das Verhältnis auch
    auf Bildschirmen mit nicht quadratischen Pixeln.
    """
    if ziel_breite is None and ziel_hoehe is None:
        raise PixelkornFehler("Zielbreite oder Zielhöhe angeben.", "Give a target width or height.")
    a, b = pixelform
    if ziel_breite is None:
        ziel_breite = max(1, round(breite * ziel_hoehe * b / (hoehe * a)))
    if ziel_hoehe is None:
        ziel_hoehe = max(1, round(hoehe * ziel_breite * a / (breite * b)))
    return Raster(_kanten(breite, ziel_breite), _kanten(hoehe, ziel_hoehe))


def raster_aus_blockgroesse(
    breite: int, hoehe: int, block: float, pixelform: tuple[int, int] = (1, 1)
) -> Raster:
    """Raster aus Blöcken von ``block`` Pixeln Breite; Reste verteilen sich gleichmäßig.

    Die Höhe der Blöcke folgt der ``pixelform`` – bei quadratischen Pixeln quadratisch.
    """
    # Blöcke unter einem Pixel ergäben mehr Zellen als Pixel; die Prüfung fängt
    # zugleich NaN und Unendlich ab, an denen round() sonst scheitert.
    if not (math.isfinite(block) and block >= 1):
        raise PixelkornFehler(
            f"Die Blockgröße muss eine endliche Zahl ab 1 sein, nicht {block}.",
            f"The block size must be a finite number of at least 1, not {block}.",
        )
    a, b = pixelform
    block_hoehe = block * b / a
    if block_hoehe < 1:
        # Bei sehr breiten Pixeln wäre ein schmaler Block weniger als ein Pixel hoch.
        # Aufgerundet: Wer genau die genannte Zahl eingibt, soll nicht dieselbe Meldung sehen.
        mindestens = f"{math.ceil(a / b * 100) / 100:g}"
        raise PixelkornFehler(
            f"Bei der Pixelform {a} : {b} muss ein Block mindestens {mindestens} Pixel breit "
            "sein, sonst wäre er weniger als ein Pixel hoch.",
            f"With the pixel shape {a} : {b} a block must be at least {mindestens} pixels "
            "wide, otherwise it would be less than one pixel tall.",
        )
    return Raster(
        _kanten(breite, max(1, round(breite / block))),
        _kanten(hoehe, max(1, round(hoehe / block_hoehe))),
    )


# Steuer-, Format- und Umbruchzeichen: Sie brechen oder verdrehen Log- und Anzeigezeilen.
_UNSICHTBAR = ("Cc", "Cf", "Cs", "Zl", "Zp")


def hat_steuerzeichen(text: str) -> bool:
    return any(unicodedata.category(z) in _UNSICHTBAR for z in text)


def lesbar(text: str) -> str:
    """Text aus fremder Quelle (etwa ein Dateiname) für Meldungen: Steuerzeichen
    werden zu „?“."""
    return "".join("?" if unicodedata.category(z) in _UNSICHTBAR else z for z in text)


def begrenzt_lesen(pfad: Path, grenze: int) -> bytes | None:
    """Höchstens ``grenze`` Bytes einer Datei; None, wenn sie größer ist.

    Die Grenze gilt beim Lesen selbst: Zwischen einer Größenprüfung und dem Lesen kann
    die Datei wachsen oder ausgetauscht werden.
    """
    with pfad.open("rb") as datei:
        daten = datei.read(grenze + 1)
    return None if len(daten) > grenze else daten


def _pruefe_raster(bild: np.ndarray, raster: Raster) -> None:
    for kanten, laenge, achse in (
        (raster.kanten_x, bild.shape[1], "x"),
        (raster.kanten_y, bild.shape[0], "y"),
    ):
        if len(kanten) < 2 or kanten[0] != 0 or kanten[-1] != laenge:
            raise PixelkornFehler(
                f"Das Raster passt in Richtung {achse} nicht zum Bild.",
                f"The grid does not match the image in direction {achse}.",
            )
        if np.any(np.diff(kanten) <= 0):
            raise PixelkornFehler(
                f"Das Raster hat in Richtung {achse} leere Zellen.",
                f"The grid has empty cells in direction {achse}.",
            )


# ---------------------------------------------------------------------------
# Schritt 3: Verkleinern
# ---------------------------------------------------------------------------

VERKLEINERN = ("mittelwert", "mehrheit")


def verkleinern(bild: np.ndarray, raster: Raster, verfahren: str = "mittelwert") -> np.ndarray:
    """Ein Pixel je Rasterzelle, nach Mittelwert oder Mehrheitsfarbe."""
    _pruefe_bild(bild)
    _pruefe_raster(bild, raster)
    if verfahren == "mittelwert":
        return _verkleinern_mittelwert(bild, raster)
    if verfahren == "mehrheit":
        return _verkleinern_mehrheit(bild, raster)
    raise PixelkornFehler(
        f"Unbekanntes Verfahren {verfahren!r}; möglich: {', '.join(VERKLEINERN)}.",
        f"Unknown method {verfahren!r}; possible: {', '.join(VERKLEINERN)}.",
    )


def _verkleinern_mittelwert(
    bild: np.ndarray, raster: Raster, streifen_pixel: int = _STREIFEN_PIXEL
) -> np.ndarray:
    # Gerechnet wird in Streifen aus ganzen Zellzeilen: Eine float64-Kopie des
    # ganzen Bildes bräuchte 32 Byte je Pixel, bei sehr großen Vorlagen
    # mehrere GB. Je Zelle bleibt die Summationsreihenfolge gleich.
    kanten_y = raster.kanten_y
    zeilen_je_streifen = max(1, streifen_pixel // bild.shape[1])
    teile = []
    start = 0
    while start < raster.zeilen:
        ende = start + 1
        while ende < raster.zeilen and kanten_y[ende + 1] - kanten_y[start] <= zeilen_je_streifen:
            ende += 1
        y0, y1 = kanten_y[start], kanten_y[ende]
        teile.append(_zellsummen(bild[y0:y1], kanten_y[start:ende] - y0, raster.kanten_x))
        start = ende
    summen = np.concatenate(teile, axis=0)
    flaeche = np.outer(np.diff(raster.kanten_y), np.diff(raster.kanten_x))[..., None]
    alpha_summe = summen[..., 3:4]
    with np.errstate(invalid="ignore", divide="ignore"):
        rgb = np.where(alpha_summe > 0, summen[..., :3] / alpha_summe, 0.0)
    a = alpha_summe / flaeche
    return np.clip(np.round(np.concatenate([rgb, a], axis=-1)), 0, 255).astype(np.uint8)


def _zellsummen(streifen: np.ndarray, starts_y: np.ndarray, kanten_x: np.ndarray) -> np.ndarray:
    # Farben werden mit der Deckkraft gewichtet, damit unsichtbare Pixel
    # (oft schwarz gespeichert) keine dunklen Säume erzeugen.
    alpha = streifen[..., 3:4].astype(np.float64)
    werte = np.concatenate([streifen[..., :3] * alpha, alpha], axis=-1)
    werte = np.add.reduceat(werte, starts_y, axis=0)
    return np.add.reduceat(werte, kanten_x[:-1], axis=1)


def _zellnummern(raster: Raster) -> np.ndarray:
    ix = np.repeat(np.arange(raster.spalten), np.diff(raster.kanten_x))
    iy = np.repeat(np.arange(raster.zeilen), np.diff(raster.kanten_y))
    return (iy[:, None] * raster.spalten + ix[None, :]).astype(np.int64)


def _sieger_je_zelle(schluessel: np.ndarray, zellen: int, verschiebung: int) -> np.ndarray:
    """Häufigster Schlüssel je Zelle; die Zelle steckt in den oberen Bits."""
    werte, anzahl = np.unique(schluessel, return_counts=True)
    zelle = werte >> verschiebung
    ordnung = np.lexsort((anzahl, zelle))
    zelle, werte = zelle[ordnung], werte[ordnung]
    letzte = np.r_[zelle[1:] != zelle[:-1], True]
    sieger = np.zeros(zellen, dtype=np.int64)
    sieger[zelle[letzte]] = werte[letzte]
    return sieger


def _verkleinern_mehrheit(bild: np.ndarray, raster: Raster) -> np.ndarray:
    # Zweistufig, damit es auch bei Fotos und KI-Bildern mit Rauschen trägt:
    # erst gewinnt der häufigste grobe Farbbereich (4 Bit je Kanal), darin dann
    # die häufigste exakte Farbe. Das Ergebnis ist immer eine Farbe der Vorlage.
    zellen = raster.spalten * raster.zeilen
    zelle = _zellnummern(raster)
    gepackt = _packen(bild).astype(np.int64)
    bereich = (
        ((gepackt >> 28) & 0xF) << 12
        | ((gepackt >> 20) & 0xF) << 8
        | ((gepackt >> 12) & 0xF) << 4
        | ((gepackt >> 4) & 0xF)
    )
    grob = (zelle << 16) | bereich
    sieger_grob = _sieger_je_zelle(grob.ravel(), zellen, 16)
    im_sieger = grob == sieger_grob[zelle]
    fein = (zelle[im_sieger] << 32) | gepackt[im_sieger]
    sieger_fein = _sieger_je_zelle(fein, zellen, 32) & 0xFFFFFFFF
    return _entpacken(sieger_fein.reshape(raster.zeilen, raster.spalten))


# ---------------------------------------------------------------------------
# Schritt 4: Farben (OKLab, k-means, feste Palette)
# ---------------------------------------------------------------------------

# Matrizen nach Björn Ottosson, "A perceptual color space for image processing"
# (2020, https://bottosson.github.io/posts/oklab/), dort gemeinfrei/MIT veröffentlicht.
_RGB_ZU_LMS = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]
)
_LMS_ZU_LAB = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]
)
_LAB_ZU_LMS = np.array(
    [
        [1.0, 0.3963377774, 0.2158037573],
        [1.0, -0.1055613458, -0.0638541728],
        [1.0, -0.0894841775, -1.2914855480],
    ]
)
_LMS_ZU_RGB = np.array(
    [
        [4.0767416621, -3.3077115913, 0.2309699292],
        [-1.2684380046, 2.6097574011, -0.3413193965],
        [-0.0041960863, -0.7034186147, 1.7076147010],
    ]
)


def srgb_zu_oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0–255, beliebige Form … × 3) nach OKLab (L 0–1)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lms = np.cbrt(linear @ _RGB_ZU_LMS.T)
    return lms @ _LMS_ZU_LAB.T


KONTRAST_GRENZE = 3.0
KONTRAST_LISTE = 10


def relative_luminanz(rgb: np.ndarray) -> np.ndarray:
    """Relative Leuchtdichte nach WCAG 2 (0 Schwarz bis 1 Weiß), Form … × 3 → …."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return linear @ np.array([0.2126, 0.7152, 0.0722])


def kontrastverhaeltnis(a: Sequence[int], b: Sequence[int]) -> float:
    """Kontrast zweier Farben nach WCAG 2, von 1 (gleich hell) bis 21 (Schwarz/Weiß)."""
    hell, dunkel = sorted(relative_luminanz(np.array([a, b])).tolist(), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


def kontrast_paare(
    palette: np.ndarray, grenze: float = KONTRAST_GRENZE
) -> list[tuple[tuple[int, int, int], tuple[int, int, int], float]]:
    """Farbpaare der Palette mit Kontrast unter ``grenze``, schwächste zuerst.

    Gleiche Farben zählen nur einmal; jedes Paar steht einmal in der Liste.
    """
    farben = np.asarray(palette, np.uint8)
    if farben.ndim != 2 or farben.shape[1] != 3:
        raise PixelkornFehler(
            "Die Palette braucht drei Kanäle (RGB) je Farbe.",
            "The palette needs three channels (RGB) per colour.",
        )
    farben = np.unique(farben, axis=0)
    lum = relative_luminanz(farben) + 0.05
    verhaeltnis = np.maximum(lum[:, None], lum[None, :]) / np.minimum(lum[:, None], lum[None, :])
    i, j = np.triu_indices(len(farben), k=1)
    schwach = verhaeltnis[i, j] < grenze
    i, j, werte = i[schwach], j[schwach], verhaeltnis[i, j][schwach]
    ordnung = np.argsort(werte, kind="stable")
    return [
        (tuple(farben[i[k]].tolist()), tuple(farben[j[k]].tolist()), float(werte[k]))
        for k in ordnung
    ]


def oklab_zu_srgb(lab: np.ndarray) -> np.ndarray:
    """OKLab nach sRGB (0–255, gerundet und begrenzt, uint8)."""
    lms = (np.asarray(lab, dtype=np.float64) @ _LAB_ZU_LMS.T) ** 3
    linear = np.clip(lms @ _LMS_ZU_RGB.T, 0.0, 1.0)
    c = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.clip(np.round(c * 255.0), 0, 255).astype(np.uint8)


def _abstand2(punkte: np.ndarray, zentren: np.ndarray) -> np.ndarray:
    """Quadrierte Abstände N × K, ohne ein Zwischenfeld N × K × 3 anzulegen."""
    quadrate = (punkte**2).sum(1)[:, None] - 2 * punkte @ zentren.T + (zentren**2).sum(1)
    return np.maximum(quadrate, 0.0)


def _rgb_eindeutig(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Wie ``np.unique(rgb, axis=0, return_inverse=True)``, aber über eine gepackte Zahl je
    Farbe – gleiche Reihenfolge, ein Vielfaches schneller bei großen Bildern."""
    b = rgb.reshape(-1, 3).astype(np.uint32)
    gepackt, inverse = np.unique((b[:, 0] << 16) | (b[:, 1] << 8) | b[:, 2], return_inverse=True)
    farben = np.stack([gepackt >> 16, (gepackt >> 8) & 0xFF, gepackt & 0xFF], axis=1)
    return farben.astype(np.uint8), inverse.ravel()


def _sichtbare_farben(bild: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Eindeutige RGB-Farben sichtbarer Pixel und ihr Gewicht (Anzahl × Deckkraft)."""
    sichtbar = bild[..., 3] > 0
    rgb = bild[..., :3][sichtbar]
    if len(rgb) == 0:
        return np.zeros((0, 3), np.uint8), np.zeros(0)
    farben, inverse = _rgb_eindeutig(rgb)
    gewicht = np.bincount(inverse, weights=bild[..., 3][sichtbar] / 255.0)
    return farben, gewicht


def kmeans_palette(
    bild: np.ndarray, anzahl: int, seed: int = 0, iterationen: int = 50
) -> np.ndarray:
    """Palette mit höchstens ``anzahl`` Farben per gewichtetem k-means in OKLab.

    Gleiche Eingabe und gleicher ``seed`` ergeben immer dieselbe Palette.
    Sortiert nach Helligkeit. Ein Bild ohne sichtbare Pixel ist ein Fehler.
    """
    _pruefe_bild(bild)
    if anzahl < 1:
        raise PixelkornFehler(
            "Die Palette braucht mindestens eine Farbe.", "The palette needs at least one colour."
        )
    farben, gewicht = _sichtbare_farben(bild)
    if len(farben) == 0:
        raise PixelkornFehler(
            "Das Bild hat keine sichtbaren Pixel.", "The image has no visible pixels."
        )
    if len(farben) <= anzahl:
        return _nach_helligkeit(farben)

    punkte = srgb_zu_oklab(farben)
    zentren = _kmeans_plusplus(punkte, gewicht, anzahl, np.random.default_rng(seed))
    zentren = _kmeans_schleife(punkte, gewicht, zentren, iterationen)
    return _nach_helligkeit(np.unique(oklab_zu_srgb(zentren), axis=0))


def _kmeans_schleife(
    punkte: np.ndarray, gewicht: np.ndarray, zentren: np.ndarray, iterationen: int, fest: int = 0
) -> np.ndarray:
    """Gewichtetes k-means ab ``zentren``; die ersten ``fest`` Zentren bleiben stehen."""
    anzahl = len(zentren)
    quadrate = (punkte**2).sum(1)[:, None]
    gewichtet = punkte * gewicht[:, None]
    for _ in range(iterationen):
        abstand = quadrate - 2 * punkte @ zentren.T + (zentren**2).sum(1)
        zuordnung = abstand.argmin(1)
        summe = np.stack(
            [np.bincount(zuordnung, weights=gewichtet[:, c], minlength=anzahl) for c in range(3)],
            1,
        )
        masse = np.bincount(zuordnung, weights=gewicht, minlength=anzahl)
        neu = zentren.copy()
        belegt = masse > 0
        belegt[:fest] = False
        neu[belegt] = summe[belegt] / masse[belegt, None]
        # Leere Cluster springen zum Punkt, der am schlechtesten vertreten ist.
        leer = np.flatnonzero(masse == 0)
        for k in leer[leer >= fest]:
            naechster = _abstand2(punkte, neu).min(1)
            neu[k] = punkte[np.argmax(naechster * gewicht)]
        bewegung = np.abs(neu - zentren).max()
        zentren = neu
        if bewegung < 1e-7:
            break
    return zentren


def _kmeans_plusplus(
    punkte: np.ndarray, gewicht: np.ndarray, anzahl: int, rng: np.random.Generator
) -> np.ndarray:
    zentren = [punkte[rng.choice(len(punkte), p=gewicht / gewicht.sum())]]
    naechster = ((punkte - zentren[0]) ** 2).sum(1)
    for _ in range(1, anzahl):
        chance = naechster * gewicht
        if chance.sum() <= 0:
            break
        zentren.append(punkte[rng.choice(len(punkte), p=chance / chance.sum())])
        naechster = np.minimum(naechster, ((punkte - zentren[-1]) ** 2).sum(1))
    while len(zentren) < anzahl:
        zentren.append(zentren[-1])
    return np.array(zentren)


def _nach_helligkeit(farben: np.ndarray) -> np.ndarray:
    ordnung = np.lexsort(srgb_zu_oklab(farben).T[::-1])
    return farben[ordnung].astype(np.uint8)


def palette_anwenden(bild: np.ndarray, palette: np.ndarray) -> np.ndarray:
    """Jedes Pixel bekommt die in OKLab nächste Palettenfarbe; Deckkraft bleibt."""
    _pruefe_bild(bild)
    _pruefe_palette(palette)
    farben, inverse = _rgb_eindeutig(bild[..., :3])
    naechste = _abstand2(srgb_zu_oklab(farben), srgb_zu_oklab(palette)).argmin(1)
    neu = palette[naechste][inverse].reshape(bild.shape[:2] + (3,))
    return np.concatenate([neu, bild[..., 3:4]], axis=-1)


# ---------------------------------------------------------------------------
# Schritt 5: Dithering
#
# Eigene Umsetzung der Lehrbuchverfahren (Bayer 1973, Floyd-Steinberg 1976,
# Atkinson) in OKLab, wie die Farbwahl.
# ---------------------------------------------------------------------------

DITHERING = ("aus", "bayer2", "bayer4", "bayer8", "floyd-steinberg", "atkinson")
# Apple II Hi-Res: Der Löser wählt die Bytes einer Zeile gemeinsam, eine Fehlerverteilung
# würde er beim nächsten Byte wieder umwerfen.
APPLE_VERFAHREN = tuple(v for v in DITHERING if v == "aus" or v.startswith("bayer"))

# (dy, dx, Gewicht) – Atkinson verteilt absichtlich nur 6/8 des Fehlers.
_FEHLERKERNE = {
    "floyd-steinberg": ((0, 1, 7 / 16), (1, -1, 3 / 16), (1, 0, 5 / 16), (1, 1, 1 / 16)),
    "atkinson": tuple(
        (dy, dx, 1 / 8) for dy, dx in ((0, 1), (0, 2), (1, -1), (1, 0), (1, 1), (2, 0))
    ),
}
# Paarsuche des geordneten Ditherings: so viele nächste Palettenfarben kommen als
# Partner in Frage, und so stark zählt die Unruhe eines Musters (Varianz des
# Mischens) gegen seine Farbtreue – ohne sie streut schon ein leichter Farbstich
# vereinzelte Pixel einer fernen Palettenfarbe ein.
_PARTNER = 8
_MUSTER_GEWICHT = 0.1
# Die Fehlerverteilung rechnet ihre Fronten (Breite + 2 × Höhe) nacheinander; ein
# 4096 × 4096 großes Ergebnis hat 12 286. Lange, schmale Ergebnisse (1 × 1 Mio.)
# bräuchten sonst Minuten.
MAX_FRONTEN = 3 * 4096


def bayer_matrix(n: int) -> np.ndarray:
    """Schwellen der Bayer-Matrix n × n (n Zweierpotenz) als (Rang + ½) / n², nach Formel."""
    if n < 1 or n & (n - 1):
        raise PixelkornFehler(
            f"Bayer-Matrix braucht eine Zweierpotenz, nicht {n}.",
            f"A Bayer matrix needs a power of two, not {n}.",
        )
    m = np.zeros((1, 1), np.int64)
    while m.shape[0] < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    return (m + 0.5) / (n * n)


def dithern(
    bild: np.ndarray,
    palette: np.ndarray,
    verfahren: str = "aus",
    staerke: float = 1.0,
    erlaubt: np.ndarray | None = None,
) -> np.ndarray:
    """Wie ``palette_anwenden``, aber mit Dithering; Deckkraft bleibt.

    ``staerke`` 0–1; bei 0 ist das Ergebnis gleich ``palette_anwenden``. Durchsichtige
    Pixel (Deckkraft 0) nehmen keinen Fehler an und geben keinen weiter.
    ``erlaubt`` (H × W × k, Palettennummern) beschränkt jeden Pixel auf diese Farben –
    so hält das Dithering die Farbgrenzen je Zelle ein (``zellen_anwenden``).
    """
    _pruefe_bild(bild)
    _pruefe_palette(palette)
    if erlaubt is not None:
        return _dithern_erlaubt(bild, palette, verfahren, staerke, erlaubt)
    _verfahren_pruefen(verfahren, staerke)
    if verfahren == "aus":
        return palette_anwenden(bild, palette)
    farben, inverse = _rgb_eindeutig(bild[..., :3])
    lab = srgb_zu_oklab(farben)
    pal_lab = srgb_zu_oklab(palette)
    form = bild.shape[:2]
    sichtbar = bild[..., 3] > 0
    # Durchsichtige Pixel bekommen wie bei ``palette_anwenden`` die nächste Farbe.
    naechste = _abstand2(lab, pal_lab).argmin(1)[inverse].reshape(form)
    if verfahren.startswith("bayer"):
        index = _geordnet(lab, inverse, pal_lab, form, int(verfahren[5:]), staerke)
        index = np.where(sichtbar, index, naechste)
    else:
        _fronten_pruefen(form, verfahren)
        index = _fehler_verteilen(
            lab[inverse].reshape(form + (3,)),
            sichtbar,
            pal_lab,
            _FEHLERKERNE[verfahren],
            staerke,
            naechste,
        )
    return np.concatenate([palette[index], bild[..., 3:4]], axis=-1)


def _verfahren_pruefen(verfahren: str, staerke: float) -> None:
    if verfahren not in DITHERING:
        raise PixelkornFehler(
            f"Unbekanntes Dithering: {verfahren}", f"Unknown dithering: {verfahren}"
        )
    if not (math.isfinite(staerke) and 0.0 <= staerke <= 1.0):
        raise PixelkornFehler(
            "Die Dithering-Stärke liegt zwischen 0 und 1.",
            "The dithering strength lies between 0 and 1.",
        )


def _fronten_pruefen(form: tuple[int, int], verfahren: str) -> None:
    fronten = form[1] + 2 * form[0] - 2
    if fronten > MAX_FRONTEN:
        raise PixelkornFehler(
            f"Für {verfahren} ist das Ergebnis zu lang ({form[1]} × {form[0]} Pixel; "
            f"Breite + 2 × Höhe höchstens {MAX_FRONTEN + 2}) – Bayer wählen oder "
            "kleiner rechnen.",
            f"The result is too long for {verfahren} ({form[1]} × {form[0]} pixels; "
            f"width + 2 × height at most {MAX_FRONTEN + 2}) – choose Bayer or "
            "make it smaller.",
        )


def _dithern_erlaubt(
    bild: np.ndarray, palette: np.ndarray, verfahren: str, staerke: float, erlaubt: np.ndarray
) -> np.ndarray:
    _verfahren_pruefen(verfahren, staerke)
    form = bild.shape[:2]
    if (
        not isinstance(erlaubt, np.ndarray)
        or erlaubt.ndim != 3
        or erlaubt.shape[:2] != form
        or erlaubt.shape[2] < 1
        or not np.issubdtype(erlaubt.dtype, np.integer)
        or erlaubt.min() < 0
        or erlaubt.max() >= len(palette)
    ):
        raise PixelkornFehler(
            "Die erlaubten Farben passen nicht zu Bild und Palette.",
            "The allowed colours do not match image and palette.",
        )
    kand = erlaubt.reshape(-1, erlaubt.shape[2]).astype(np.intp)
    farben, inverse = _rgb_eindeutig(bild[..., :3])
    lab = srgb_zu_oklab(farben)[inverse]
    pal_lab = srgb_zu_oklab(palette)
    zeilen = np.arange(len(kand))
    naechste = kand[zeilen, _naechste_erlaubt(lab, pal_lab, kand)[0]].reshape(form)
    sichtbar = bild[..., 3] > 0
    if verfahren == "aus":
        index = naechste
    elif verfahren.startswith("bayer"):
        index = _geordnet_erlaubt(lab, pal_lab, kand, form, int(verfahren[5:]), staerke)
        index = np.where(sichtbar, index, naechste)
    else:
        _fronten_pruefen(form, verfahren)
        index = _fehler_verteilen(
            lab.reshape(form + (3,)),
            sichtbar,
            pal_lab,
            _FEHLERKERNE[verfahren],
            staerke,
            naechste,
            kand,
        )
    return np.concatenate([palette[index], bild[..., 3:4]], axis=-1)


def _naechste_erlaubt(
    lab: np.ndarray, pal_lab: np.ndarray, kand: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Spalte der nächsten erlaubten Farbe je Zeile und ihr quadrierter Abstand.

    Spalte für Spalte, damit kein Feld N × k × 3 entsteht."""
    bester = np.full(len(lab), np.inf)
    wahl = np.zeros(len(lab), np.intp)
    for j, spalte in enumerate(kand.T):
        abstand = ((lab - pal_lab[spalte]) ** 2).sum(1)
        besser = abstand < bester
        bester[besser] = abstand[besser]
        wahl[besser] = j
    return wahl, bester


def _mischung(lab: np.ndarray, pa: np.ndarray, pb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mischanteil t von b an der Strecke a → b und die Kosten dieses Musters."""
    strecke = pb - pa
    laenge2 = (strecke**2).sum(1)
    t = np.clip(((lab - pa) * strecke).sum(1) / np.maximum(laenge2, 1e-12), 0.0, 1.0)
    rest = lab - (pa + t[:, None] * strecke)
    return t, (rest**2).sum(1) + _MUSTER_GEWICHT * t * (1 - t) * laenge2


def _bayer_schwelle(form: tuple[int, int], n: int, staerke: float) -> np.ndarray:
    h, w = form
    matrix = bayer_matrix(n)
    return 0.5 + (np.tile(matrix, (-(-h // n), -(-w // n)))[:h, :w] - 0.5) * staerke


def _geordnet_erlaubt(
    lab: np.ndarray,
    pal_lab: np.ndarray,
    kand: np.ndarray,
    form: tuple[int, int],
    n: int,
    staerke: float,
) -> np.ndarray:
    """Wie ``_geordnet``, aber je Pixel nur unter seinen erlaubten Farben."""
    a, beste_kosten = _naechste_erlaubt(lab, pal_lab, kand)
    a = kand[np.arange(len(kand)), a]
    pa = pal_lab[a]
    bester_b = a.copy()
    bestes_t = np.zeros(len(lab))
    for spalte in kand.T:
        t, kosten = _mischung(lab, pa, pal_lab[spalte])
        besser = kosten < beste_kosten
        bester_b[besser] = spalte[besser]
        bestes_t[besser] = t[besser]
        beste_kosten[besser] = kosten[besser]
    schwelle = _bayer_schwelle(form, n, staerke).ravel()
    return np.where(bestes_t > schwelle, bester_b, a).reshape(form)


def _geordnet(
    lab: np.ndarray,
    inverse: np.ndarray,
    pal_lab: np.ndarray,
    form: tuple[int, int],
    n: int,
    staerke: float,
) -> np.ndarray:
    """Je Farbe die nächste Palettenfarbe a und den besten Partner b samt Mischanteil t;
    die Bayer-Schwelle wählt je Pixel a oder b. Weil a die nächste Farbe ist, ergibt die
    Schwelle ½ (Stärke 0) genau ``palette_anwenden``."""
    abstand = _abstand2(lab, pal_lab)
    a = abstand.argmin(1)
    if len(pal_lab) > _PARTNER:
        # Nur die nächsten Partner zählen; ihre Reihenfolge ist gleich, die beste gewinnt.
        partner = np.argpartition(abstand, _PARTNER - 1, axis=1)[:, :_PARTNER]
    else:
        partner = np.broadcast_to(np.arange(len(pal_lab)), abstand.shape)
    pa = pal_lab[a]
    bester_b = a.copy()
    bestes_t = np.zeros(len(lab))
    beste_kosten = abstand[np.arange(len(lab)), a]
    for spalte in partner.T:
        t, kosten = _mischung(lab, pa, pal_lab[spalte])
        besser = kosten < beste_kosten
        bester_b[besser] = spalte[besser]
        bestes_t[besser] = t[besser]
        beste_kosten[besser] = kosten[besser]
    schwelle = _bayer_schwelle(form, n, staerke)
    t_pixel = bestes_t[inverse].reshape(form)
    return np.where(t_pixel > schwelle, bester_b[inverse].reshape(form), a[inverse].reshape(form))


def _fehler_verteilen(
    lab: np.ndarray,
    sichtbar: np.ndarray,
    pal_lab: np.ndarray,
    kern: tuple[tuple[int, int, float], ...],
    staerke: float,
    vorbelegt: np.ndarray,
    kand: np.ndarray | None = None,
) -> np.ndarray:
    """Fehlerverteilung in OKLab, Front für Front statt Pixel für Pixel.

    Alle Kerne geben den Fehler nur an Pixel mit größerem x + 2y weiter; die Pixel einer
    Front x + 2y = t hängen also nicht voneinander ab, und NumPy rechnet sie gemeinsam.
    Das Ergebnis gleicht dem zeilenweisen Durchgang. Die aufgelaufene Farbe wird auf den
    Bereich von Palette und Ausgangsfarbe begrenzt, damit sich kein Fehler aufschaukelt.
    Unsichtbare Pixel behalten ihren Eintrag aus ``vorbelegt``. ``kand`` (Pixel × k)
    beschränkt jeden Pixel auf seine erlaubten Farben; dann gilt auch die Begrenzung je
    Pixel, damit sich kein Fehler staut, den die Zelle gar nicht darstellen kann.
    """
    h, w = sichtbar.shape
    flach = lab.reshape(-1, 3).copy()
    if kand is None:
        unten = np.minimum(flach, pal_lab.min(0))
        oben = np.maximum(flach, pal_lab.max(0))
    else:
        unten, oben = flach.copy(), flach.copy()
        for spalte in kand.T:
            np.minimum(unten, pal_lab[spalte], out=unten)
            np.maximum(oben, pal_lab[spalte], out=oben)
    sichtbar_flach = sichtbar.ravel()
    index = vorbelegt.ravel().copy()
    ys, xs = np.divmod(np.arange(h * w), w)
    front = xs + 2 * ys
    ordnung = np.argsort(front, kind="stable")
    grenzen = np.searchsorted(front[ordnung], np.arange(front.max() + 2))
    for t in range(front.max() + 1):
        teil = ordnung[grenzen[t] : grenzen[t + 1]]
        teil = teil[sichtbar_flach[teil]]
        if not len(teil):
            continue
        farbe = np.clip(flach[teil], unten[teil], oben[teil])
        if kand is None:
            k = _abstand2(farbe, pal_lab).argmin(1)
        else:
            erlaubt = kand[teil]
            k = erlaubt[np.arange(len(teil)), _naechste_erlaubt(farbe, pal_lab, erlaubt)[0]]
        index[teil] = k
        fehler = (farbe - pal_lab[k]) * staerke
        y, x = ys[teil], xs[teil]
        for dy, dx, gewicht in kern:
            ny, nx = y + dy, x + dx
            ok = (ny < h) & (nx >= 0) & (nx < w)
            # Je Versatz trifft jede Quelle ein anderes Ziel; += ist hier also eindeutig.
            flach[ny[ok] * w + nx[ok]] += fehler[ok] * gewicht
    return index.reshape(h, w)


# ---------------------------------------------------------------------------
# Schritt 5b: Farbgrenzen je Zelle
#
# Viele Systeme zeigen je Zelle (C64 8 × 8, TMS9918A 8 × 1) nur wenige Farben.
# Der Löser wählt je Zelle die Farben, deren Summe der quadrierten OKLab-Abstände
# am kleinsten ist – erschöpfend über alle erlaubten Kombinationen. Farben, die für
# das ganze Bild gelten (C64 Multicolor: Hintergrund), probiert er alle durch.
# ---------------------------------------------------------------------------

MAX_ZELLE = 64
MAX_ZELLFARBEN = 16
MAX_ZELLGRUPPEN = 64
# Kombinationen × (freie Farben + Proben der gemeinsamen Farben): so viel rechnet der
# Löser je Pixel. C64 Multicolor braucht 560 × (3 + 16) = 10 640.
MAX_ZELL_AUFWAND = 16384
# Dasselbe mal Pixel des Modus; darüber würde ein Durchgang zu lang.
MAX_ZELL_RECHNUNG = 1 << 30
# So viele Werte rechnet der Löser auf einmal (Speicher).
_ZELL_BLOCK = 1 << 22


@dataclass(frozen=True)
class Zellen:
    """Farbgrenze je Zelle: In jedem Feld ``breite`` × ``hoehe`` Ergebnispixel (von
    links oben gezählt) stehen höchstens ``farben`` Palettenfarben. ``gemeinsam`` davon
    gelten für das ganze Bild (C64 Multicolor: die Hintergrundfarbe). ``gruppen``:
    Palettennummern; die übrigen Farben einer Zelle stammen dann alle aus einer Gruppe
    (ZX Spectrum: beide normal oder beide hell)."""

    breite: int
    hoehe: int
    farben: int
    gemeinsam: int = 0
    gruppen: tuple[tuple[int, ...], ...] = ()

    @property
    def frei(self) -> int:
        return self.farben - self.gemeinsam

    def beschreibung(self, sprache: str = "de") -> str:
        if sprache == "de":
            text = f"{self.farben} {'Farbe' if self.farben == 1 else 'Farben'} je Zelle"
            text = f"Zellen {self.breite} × {self.hoehe}, {text}"
            if self.gemeinsam:
                text += f", davon {self.gemeinsam} für alle gemeinsam"
            if self.gruppen:
                text += f", aus einer von {len(self.gruppen)} Gruppen"
            return text
        text = f"{self.farben} {'colour' if self.farben == 1 else 'colours'} per cell"
        text = f"cells {self.breite} × {self.hoehe}, {text}"
        if self.gemeinsam:
            text += f", {self.gemeinsam} of them shared by all"
        if self.gruppen:
            text += f", from one of {len(self.gruppen)} groups"
        return text


def _zell_gruppen(zellen: Zellen, n: int) -> tuple[tuple[int, ...], ...]:
    return zellen.gruppen or (tuple(range(n)),)


def _zell_aufwand(zellen: Zellen, n: int) -> int:
    kombis = sum(math.comb(len(g), min(zellen.frei, len(g))) for g in _zell_gruppen(zellen, n))
    proben = math.comb(n, zellen.gemeinsam) if zellen.gemeinsam else 0
    return kombis * (zellen.frei + proben)


def zellen_pruefen(zellen: Zellen, n: int, pixel: int = 0) -> None:
    """Prüft eine Zellregel für eine Palette mit ``n`` Farben und einen Modus mit
    ``pixel`` Bildpunkten; meldet Fehler als ``PixelkornFehler``."""

    def zahl(x: object) -> bool:
        return type(x) is int

    if not isinstance(zellen, Zellen):
        raise PixelkornFehler("Die Zellregel fehlt.", "The cell rule is missing.")
    if not all(zahl(x) and 1 <= x <= MAX_ZELLE for x in (zellen.breite, zellen.hoehe)):
        raise PixelkornFehler(
            f"Eine Zelle ist 1 bis {MAX_ZELLE} Pixel breit und hoch.",
            f"A cell is 1 to {MAX_ZELLE} pixels wide and high.",
        )
    if not (zahl(zellen.farben) and 1 <= zellen.farben <= min(n, MAX_ZELLFARBEN)):
        raise PixelkornFehler(
            f"Farben je Zelle: 1 bis {min(n, MAX_ZELLFARBEN)} (die Palette hat {n}).",
            f"Colours per cell: 1 to {min(n, MAX_ZELLFARBEN)} (the palette has {n}).",
        )
    if not (zahl(zellen.gemeinsam) and 0 <= zellen.gemeinsam < zellen.farben):
        raise PixelkornFehler(
            "Gemeinsame Farben: 0 bis eine weniger als die Farben je Zelle.",
            "Shared colours: 0 to one less than the colours per cell.",
        )
    if not isinstance(zellen.gruppen, tuple) or len(zellen.gruppen) > MAX_ZELLGRUPPEN:
        raise PixelkornFehler(
            f"Höchstens {MAX_ZELLGRUPPEN} Gruppen.", f"At most {MAX_ZELLGRUPPEN} groups."
        )
    for gruppe in zellen.gruppen:
        if (
            not isinstance(gruppe, tuple)
            or not gruppe
            or not all(zahl(i) and 0 <= i < n for i in gruppe)
            or len(set(gruppe)) != len(gruppe)
        ):
            raise PixelkornFehler(
                f"Eine Gruppe braucht verschiedene Palettennummern von 0 bis {n - 1}.",
                f"A group needs distinct palette numbers from 0 to {n - 1}.",
            )
    aufwand = _zell_aufwand(zellen, n)
    if aufwand > MAX_ZELL_AUFWAND:
        raise PixelkornFehler(
            f"Die Zellregel ließe zu viele Farbkombinationen zu ({aufwand}, höchstens "
            f"{MAX_ZELL_AUFWAND}) – weniger Farben je Zelle oder kleinere Gruppen.",
            f"The cell rule allows too many colour combinations ({aufwand}, at most "
            f"{MAX_ZELL_AUFWAND}) – fewer colours per cell or smaller groups.",
        )
    if pixel * aufwand > MAX_ZELL_RECHNUNG:
        raise PixelkornFehler(
            "Die Zellregel ist für diese Auflösung zu aufwendig – kleinere Auflösung, "
            "weniger Farben je Zelle oder kleinere Gruppen.",
            "The cell rule is too costly for this resolution – smaller resolution, "
            "fewer colours per cell or smaller groups.",
        )


def _zell_kombinationen(zellen: Zellen, n: int) -> np.ndarray:
    """Alle Mengen freier Farben (Zeilen gleich lang); kleinere Gruppen füllen mit ihrer
    letzten Farbe auf. Sortiert, damit gleich gute Lösungen immer gleich ausfallen."""
    mengen = set()
    for gruppe in _zell_gruppen(zellen, n):
        anzahl = min(zellen.frei, len(gruppe))
        for kombi in itertools.combinations(sorted(gruppe), anzahl):
            mengen.add(kombi + (kombi[-1],) * (zellen.frei - anzahl))
    return np.array(sorted(mengen), np.intp).reshape(-1, zellen.frei)


def zellen_farben(bild: np.ndarray, palette: np.ndarray, zellen: Zellen) -> np.ndarray:
    """Je Pixel die Palettennummern, die seine Zelle zeigt (H × W × ``farben``).

    Je Zelle gewinnt die Farbwahl mit der kleinsten Summe der quadrierten OKLab-Abstände
    jedes Pixels zur nächsten gewählten Farbe; durchsichtige Pixel zählen nicht.
    """
    _pruefe_bild(bild)
    _pruefe_palette(palette)
    n = len(palette)
    h, w = bild.shape[:2]
    zellen_pruefen(zellen, n, h * w)
    zb, zh = zellen.breite, zellen.hoehe
    ny, nx = -(-h // zh), -(-w // zb)
    farben, inverse = _rgb_eindeutig(bild[..., :3])
    lab = srgb_zu_oklab(farben)
    inverse = inverse.reshape(h, w)
    sichtbar = bild[..., 3] > 0
    pal_lab = srgb_zu_oklab(palette)
    kombis = _zell_kombinationen(zellen, n)
    g = zellen.gemeinsam
    proben = (
        np.array(list(itertools.combinations(range(n), g)), np.intp)
        if g
        else np.zeros((1, 0), np.intp)
    )
    # Streifen aus Zellzeilen und Blöcke aus Zellen halten den Speicher begrenzt.
    band = max(1, _ZELL_BLOCK // (zh * nx * zb * n))
    schritt = max(1, _ZELL_BLOCK // (zh * zb * len(kombis) * zellen.frei))

    def bloecke():
        for y0 in range(0, ny, band):
            y1 = min(ny, y0 + band)
            zeilen = slice(y0 * zh, min(h, y1 * zh))
            nummern = inverse[zeilen]
            abstand = _abstand2(lab[nummern.ravel()], pal_lab).astype(np.float32)
            abstand[~sichtbar[zeilen].ravel()] = 0.0
            # Randzellen sind mit Abstand 0 aufgefüllt.
            feld = np.zeros(((y1 - y0) * zh, nx * zb, n), np.float32)
            feld[: len(nummern), :w] = abstand.reshape(nummern.shape + (n,))
            zellfeld = (
                feld.reshape(y1 - y0, zh, nx, zb, n)
                .transpose(0, 2, 1, 3, 4)
                .reshape(-1, zh * zb, n)
            )
            for start in range(0, len(zellfeld), schritt):
                teil = zellfeld[start : start + schritt]
                yield teil, teil[:, :, kombis].min(-1)

    def kosten(teil, frei_min, probe):
        if len(probe):
            frei_min = np.minimum(frei_min, teil[:, :, probe].min(-1)[:, :, None])
        return frei_min.sum(1)

    # Gemeinsame Farben: erst die Summe je Probe über alle Zellen, dann die Wahl je Zelle.
    probe = proben[0]
    if g:
        gesamt = np.zeros(len(proben))
        for teil, frei_min in bloecke():
            for j, p in enumerate(proben):
                gesamt[j] += kosten(teil, frei_min, p).min(1).astype(np.float64).sum()
        probe = proben[int(gesamt.argmin())]
    beste = np.concatenate([kosten(t, f, probe).argmin(1) for t, f in bloecke()])
    zellzahl = len(beste)
    je_zelle = np.concatenate([np.repeat(probe[None], zellzahl, 0), kombis[beste]], 1)
    je_pixel = np.broadcast_to(je_zelle.reshape(ny, nx, 1, 1, -1), (ny, nx, zh, zb, zellen.farben))
    return je_pixel.transpose(0, 2, 1, 3, 4).reshape(ny * zh, nx * zb, -1)[:h, :w].copy()


def zellen_anwenden(
    bild: np.ndarray,
    palette: np.ndarray,
    zellen: Zellen,
    verfahren: str = "aus",
    staerke: float = 1.0,
) -> np.ndarray:
    """Palette anwenden und die Farbgrenze je Zelle einhalten; Dithering nur innerhalb der
    Farben jeder Zelle. Ein Bild, das die Regel schon einhält, bleibt ohne Dithering gleich."""
    _verfahren_pruefen(verfahren, staerke)
    return dithern(bild, palette, verfahren, staerke, zellen_farben(bild, palette, zellen))


# ---------------------------------------------------------------------------
# Schritt 5c: Unterpaletten je Kachel
#
# Konsolen wie NES, Mega Drive oder SNES wählen die Farben frei aus ihrem Farbraum,
# aber jede Kachel (meist 8 × 8) nutzt nur eine von wenigen Unterpaletten. Der Löser
# gruppiert ähnliche Kacheln, wählt je Gruppe die Farben per k-means und ordnet die
# Kacheln danach der Unterpalette mit dem kleinsten Fehler zu – mehrmals im Wechsel.
# ---------------------------------------------------------------------------

MAX_KACHEL = MAX_ZELLE
MAX_UNTERPALETTEN = 64
# Pixel × Farben je Kachel (samt abgeleiteten) × max(Unterpaletten, 8): so viel rechnet
# der Löser je Runde, und so groß wird höchstens das Feld der erlaubten Farben.
# PC Engine 512 × 240 braucht 122 880 × 16 × 16 ≈ 31 Mio.
MAX_KACHEL_RECHNUNG = 1 << 28
_KACHEL_RUNDEN = 8
_KACHEL_KMEANS = 10
_KACHEL_KANDIDATEN = 32


@dataclass(frozen=True)
class Kacheln:
    """Unterpaletten je Kachel: Jedes Feld ``breite`` × ``hoehe`` Ergebnispixel (von links
    oben gezählt) nutzt eine von ``unterpaletten`` Unterpaletten mit je ``farben`` Farben.
    ``gemeinsam`` davon stehen in allen Unterpaletten (NES, Mega Drive: die
    Hintergrundfarbe). Pixelkorn wählt die Farben selbst; der Modus zeigt ``gesamt``."""

    breite: int
    hoehe: int
    unterpaletten: int
    farben: int
    gemeinsam: int = 0

    @property
    def gesamt(self) -> int:
        return self.unterpaletten * (self.farben - self.gemeinsam) + self.gemeinsam

    def beschreibung(self, sprache: str = "de") -> str:
        if sprache == "de":
            text = (
                f"Kacheln {self.breite} × {self.hoehe}, {self.unterpaletten} "
                f"{'Unterpalette' if self.unterpaletten == 1 else 'Unterpaletten'} mit je "
                f"{self.farben} {'Farbe' if self.farben == 1 else 'Farben'}"
            )
            if self.gemeinsam:
                text += f", davon {self.gemeinsam} für alle gemeinsam"
            return text
        text = (
            f"tiles {self.breite} × {self.hoehe}, {self.unterpaletten} "
            f"{'subpalette' if self.unterpaletten == 1 else 'subpalettes'} of "
            f"{self.farben} {'colour' if self.farben == 1 else 'colours'} each"
        )
        if self.gemeinsam:
            text += f", {self.gemeinsam} of them shared by all"
        return text


def kacheln_pruefen(
    kacheln: Kacheln, gleichzeitig: int, ableitungen: int = 0, pixel: int = 0
) -> None:
    """Prüft eine Kachelregel für einen Modus mit ``gleichzeitig`` gewählten Farben,
    ``ableitungen`` abgeleiteten Farben je Farbe und ``pixel`` Bildpunkten."""

    def zahl(x: object) -> bool:
        return type(x) is int

    if not isinstance(kacheln, Kacheln):
        raise PixelkornFehler("Die Kachelregel fehlt.", "The tile rule is missing.")
    if not all(zahl(x) and 1 <= x <= MAX_KACHEL for x in (kacheln.breite, kacheln.hoehe)):
        raise PixelkornFehler(
            f"Eine Kachel ist 1 bis {MAX_KACHEL} Pixel breit und hoch.",
            f"A tile is 1 to {MAX_KACHEL} pixels wide and high.",
        )
    if not (zahl(kacheln.unterpaletten) and 1 <= kacheln.unterpaletten <= MAX_UNTERPALETTEN):
        raise PixelkornFehler(
            f"Unterpaletten: 1 bis {MAX_UNTERPALETTEN}.",
            f"Subpalettes: 1 to {MAX_UNTERPALETTEN}.",
        )
    if not (zahl(kacheln.farben) and 1 <= kacheln.farben <= MAX_PALETTENFARBEN):
        raise PixelkornFehler(
            f"Farben je Unterpalette: 1 bis {MAX_PALETTENFARBEN}.",
            f"Colours per subpalette: 1 to {MAX_PALETTENFARBEN}.",
        )
    if not (zahl(kacheln.gemeinsam) and 0 <= kacheln.gemeinsam < kacheln.farben):
        raise PixelkornFehler(
            "Gemeinsame Farben: 0 bis eine weniger als die Farben je Unterpalette.",
            "Shared colours: 0 to one less than the colours per subpalette.",
        )
    if kacheln.gesamt != gleichzeitig:
        raise PixelkornFehler(
            f"Mit dieser Kachelregel zeigt der Modus {kacheln.gesamt} Farben "
            f"(Unterpaletten × (Farben − gemeinsame) + gemeinsame), gleichzeitig ist aber "
            f"{gleichzeitig}.",
            f"With this tile rule the mode shows {kacheln.gesamt} colours "
            f"(subpalettes × (colours − shared) + shared), but gleichzeitig is {gleichzeitig}.",
        )
    je_kachel = kacheln.farben * (1 + ableitungen)
    if pixel * je_kachel * max(kacheln.unterpaletten, 8) > MAX_KACHEL_RECHNUNG:
        raise PixelkornFehler(
            "Die Kachelregel ist für diese Auflösung zu aufwendig – kleinere Auflösung, "
            "weniger Unterpaletten oder weniger Farben je Unterpalette.",
            "The tile rule is too costly for this resolution – smaller resolution, "
            "fewer subpalettes or fewer colours per subpalette.",
        )


# ---------------------------------------------------------------------------
# Schritt 5d: Hold-and-Modify (Amiga HAM6, HAM8)
#
# Jeder Pixel nimmt eine von wenigen Grundfarben oder übernimmt die Farbe links von
# ihm und ändert genau einen Kanal (Amiga Hardware Reference Manual, Tabelle 3-19;
# für HAM8 die Lisa-Spezifikation: 6 Bitplanes Farbe, 2 Steuerung, die Änderung setzt
# die oberen 6 Bit eines Kanals). Jede Zeile beginnt mit Grundfarbe 0 (COLOR00). Der
# Löser geht jede Zeile von links nach rechts und nimmt je Pixel die nächste
# erreichbare Farbe; alle Zeilen rechnet er gemeinsam. Für eine Änderung probiert er
# je Kanal den Wert nächst dem Ziel und seine beiden Nachbarn.
# ---------------------------------------------------------------------------

HAM_ARTEN = (6, 8)
_HAM_NACHBARN = np.array([-1, 0, 1])


def ham_daten_bits(ham: int) -> int:
    """Bits je Änderung: zwei Bitplanes steuern, die übrigen tragen den neuen Wert."""
    return ham - 2


def ham_beschreibung(ham: int, grundfarben: int, sprache: str = "de") -> str:
    if sprache == "de":
        return (
            f"Hold-and-Modify (HAM{ham}): {grundfarben} Grundfarben, sonst die Farbe links "
            "mit einem geänderten Kanal"
        )
    return (
        f"hold-and-modify (HAM{ham}): {grundfarben} base colours, otherwise the colour to "
        "the left with one channel changed"
    )


def ham_pruefen_regel(ham: int, bits: int, grundfarben: int) -> None:
    """Prüft HAM-Art, Kanaltiefe und Zahl der Grundfarben; meldet ``PixelkornFehler``."""
    if type(ham) is not int or ham not in HAM_ARTEN:
        raise PixelkornFehler(
            "Hold-and-Modify gibt es mit 6 oder 8 Bitplanes.",
            "Hold-and-modify exists with 6 or 8 bitplanes.",
        )
    daten = ham_daten_bits(ham)
    if not daten <= bits <= 8:
        raise PixelkornFehler(
            f"HAM{ham} braucht {daten} bis 8 Bit je Kanal.",
            f"HAM{ham} needs {daten} to 8 bits per channel.",
        )
    if not 1 <= grundfarben <= 1 << daten:
        raise PixelkornFehler(
            f"HAM{ham} hat 1 bis {1 << daten} Grundfarben.",
            f"HAM{ham} has 1 to {1 << daten} base colours.",
        )


def _auf_stufen(farben: np.ndarray, bits: int) -> np.ndarray:
    """Farben (… × 3, uint8) als Stufen 0 … 2^bits − 1; sie müssen genau darauf liegen."""
    hoechste = (1 << bits) - 1
    stufen = np.rint(farben.astype(np.float64) * hoechste / 255).astype(np.int64)
    if not (_stufen(bits)[stufen] == farben).all():
        raise PixelkornFehler(
            f"Die Farben liegen nicht auf {bits} Bit je Kanal.",
            f"The colours are not on {bits} bits per channel.",
        )
    return stufen


def _ham_kandidaten(zustand: np.ndarray, ziel: np.ndarray, bits: int, daten: int) -> np.ndarray:
    """Je Zeile der Zustand mit einem geänderten Kanal: je Kanal der Wert nächst dem Ziel
    und seine Nachbarn, Form Z × 9 × 3 (Stufen). ``ziel`` sind Stufen als Kommazahlen.
    Die unteren ``bits − daten`` Bit eines Kanals bleiben bei einer Änderung stehen."""
    unten = bits - daten
    rest = zustand & ((1 << unten) - 1)
    wert = np.rint((ziel - rest) / (1 << unten)).astype(np.int64)
    werte = np.clip(wert[:, :, None] + _HAM_NACHBARN, 0, (1 << daten) - 1)
    neu = rest[:, :, None] + (werte << unten)
    kand = np.repeat(zustand[:, None, None, :], 3, axis=1).repeat(3, axis=2)
    for k in range(3):
        kand[:, k, :, k] = neu[:, k, :]
    return kand.reshape(len(zustand), 9, 3)


def _ham_lauf(
    lab: np.ndarray,
    sichtbar: np.ndarray,
    grund: np.ndarray,
    bits: int,
    daten: int,
    kern: tuple[tuple[int, int, float], ...] | None = None,
    staerke: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Die HAM-Wahl für ein Bild (``lab`` H·W × 3, Ziel in OKLab).

    Liefert die Stufen je Pixel (H × W × 3), die Nummer der Grundfarbe je Pixel (−1 bei
    einer Änderung oder einem durchsichtigen Pixel) und die Summe der quadrierten
    Abstände. Ohne ``kern`` läuft der Löser Spalte für Spalte über alle Zeilen; mit
    Fehlerverteilung Front für Front wie ``_fehler_verteilen`` – ein Pixel hängt nur von
    seinem linken Nachbarn ab, und der liegt eine Front früher. Durchsichtige Pixel
    halten die Farbe links von ihnen und geben keinen Fehler weiter.
    """
    h, w = sichtbar.shape
    stufen = _stufen(bits)
    hoechste = (1 << bits) - 1
    grund_lab = srgb_zu_oklab(stufen[grund])
    flach = lab.reshape(-1, 3).copy()
    if kern is not None:
        ecken = srgb_zu_oklab(stufen_farben((0, 255)))
        unten = np.minimum(flach, ecken.min(0))
        oben = np.maximum(flach, ecken.max(0))
    ergebnis = np.zeros((h * w, 3), np.int64)
    basis = np.full(h * w, -1, np.int64)
    zustand = np.repeat(grund[:1], h, axis=0)
    sichtbar_flach = sichtbar.ravel()
    ys, xs = np.divmod(np.arange(h * w), w)
    front = xs + (2 * ys if kern is not None else 0)
    ordnung = np.argsort(front, kind="stable")
    grenzen = np.searchsorted(front[ordnung], np.arange(front.max() + 2))
    summe = 0.0
    for t in range(front.max() + 1):
        teil = ordnung[grenzen[t] : grenzen[t + 1]]
        ergebnis[teil] = zustand[ys[teil]]
        teil = teil[sichtbar_flach[teil]]
        if not len(teil):
            continue
        y = ys[teil]
        ziel = flach[teil]
        if kern is not None:
            ziel = np.clip(ziel, unten[teil], oben[teil])
        ziel_stufen = oklab_zu_srgb(ziel).astype(np.float64) * hoechste / 255
        kand = _ham_kandidaten(zustand[y], ziel_stufen, bits, daten)
        kand_lab = srgb_zu_oklab(stufen[kand])
        ab_aendern = ((kand_lab - ziel[:, None, :]) ** 2).sum(-1)
        ab_grund = _abstand2(ziel, grund_lab)
        zeilen = np.arange(len(teil))
        j_aendern = ab_aendern.argmin(1)
        j_grund = ab_grund.argmin(1)
        nimm_grund = ab_grund[zeilen, j_grund] <= ab_aendern[zeilen, j_aendern]
        neu = np.where(nimm_grund[:, None], grund[j_grund], kand[zeilen, j_aendern])
        neu_lab = np.where(nimm_grund[:, None], grund_lab[j_grund], kand_lab[zeilen, j_aendern])
        zustand[y] = neu
        ergebnis[teil] = neu
        basis[teil] = np.where(nimm_grund, j_grund, -1)
        abweichung = ziel - neu_lab
        summe += float((abweichung**2).sum())
        if kern is None:
            continue
        fehler = abweichung * staerke
        x = xs[teil]
        for dy, dx, gewicht in kern:
            ny, nx = y + dy, x + dx
            ok = (ny < h) & (nx >= 0) & (nx < w)
            flach[ny[ok] * w + nx[ok]] += fehler[ok] * gewicht
    return ergebnis.reshape(h, w, 3), basis.reshape(h, w), summe


def ham_anwenden(
    bild: np.ndarray,
    grund: np.ndarray,
    ham: int,
    bits: int,
    verfahren: str = "aus",
    staerke: float = 1.0,
) -> np.ndarray:
    """Das Bild nach der HAM-Regel mit den Grundfarben ``grund``; Deckkraft bleibt.

    ``bits`` ist die Tiefe je Kanal (HAM6: 4, HAM8: 8); die Grundfarben müssen darauf
    liegen, die erste beginnt jede Zeile. Bayer verschiebt das Ziel vor der Wahl um
    Bruchteile einer Änderungsstufe; Floyd-Steinberg und Atkinson verteilen den Fehler
    der gewählten Farben. Farben, die die Regel schon erreicht, bleiben ohne Dithering
    unverändert – so stellt ein zweiter Durchgang nach Filtern die Regel wieder her.
    """
    _pruefe_bild(bild)
    _pruefe_palette(grund)
    _verfahren_pruefen(verfahren, staerke)
    ham_pruefen_regel(ham, bits, len(grund))
    daten = ham_daten_bits(ham)
    form = bild.shape[:2]
    rgb = bild[..., :3]
    kern = None
    if verfahren.startswith("bayer"):
        schritt = 255 / ((1 << bits) - 1) * (1 << (bits - daten))
        versatz = (_bayer_schwelle(form, int(verfahren[5:]), staerke) - 0.5) * schritt
        rgb = np.clip(np.rint(rgb + versatz[..., None]), 0, 255).astype(np.uint8)
    elif verfahren != "aus":
        _fronten_pruefen(form, verfahren)
        kern = _FEHLERKERNE[verfahren]
    farben, inverse = _rgb_eindeutig(rgb)
    lab = srgb_zu_oklab(farben)[inverse]
    grund_stufen = _auf_stufen(grund, bits)
    zustand, _, _ = _ham_lauf(lab, bild[..., 3] > 0, grund_stufen, bits, daten, kern, staerke)
    return np.concatenate([_stufen(bits)[zustand], bild[..., 3:4]], axis=-1)


def ham_verstoss(
    bild: np.ndarray, grund: np.ndarray, ham: int, bits: int
) -> tuple[int, int] | None:
    """Erste Stelle (y, x), deren Farbe die HAM-Regel mit diesen Grundfarben nicht
    erreicht; ``None``, wenn das ganze Bild sie einhält. Durchsichtige Pixel zählen mit,
    denn die Hardware zeigt auch sie."""
    _pruefe_bild(bild)
    _pruefe_palette(grund)
    ham_pruefen_regel(ham, bits, len(grund))
    unten = bits - ham_daten_bits(ham)
    hoechste = (1 << bits) - 1
    rgb = bild[..., :3]
    stufen = np.rint(rgb.astype(np.float64) * hoechste / 255).astype(np.int64)
    abseits = (_stufen(bits)[stufen] != rgb).any(-1)
    grund_stufen = _auf_stufen(grund, bits)
    schluessel = (grund_stufen[:, 0] << 16) | (grund_stufen[:, 1] << 8) | grund_stufen[:, 2]
    zustand = np.repeat(grund_stufen[:1], bild.shape[0], axis=0)
    for x in range(bild.shape[1]):
        p = stufen[:, x]
        ist_grund = np.isin((p[:, 0] << 16) | (p[:, 1] << 8) | p[:, 2], schluessel)
        anders = p != zustand
        rest_gleich = ((p ^ zustand) & ((1 << unten) - 1)) == 0
        geaendert = (anders.sum(1) <= 1) & (rest_gleich | ~anders).all(1)
        falsch = abseits[:, x] | ~(ist_grund | geaendert)
        if falsch.any():
            return int(np.argmax(falsch)), x
        zustand = p
    return None


# ---------------------------------------------------------------------------
# Schritt 5e: Apple II Hi-Res
#
# 280 × 192 Punkte; jedes Byte zeigt 7 Punkte (Bit 0 links), sein Bit 7 wählt die
# Farbgruppe (Apple II Reference Manual, 1979, S. 19–20): Ein Punkt allein ist in
# geraden Spalten violett (Bit 7 aus) oder blau (an), in ungeraden grün oder orange;
# zwei benachbarte Punkte sind weiß, ein gelöschter Punkt schwarz. Weil ein Punkt von
# seinen Nachbarn abhängt, auch über Bytegrenzen hinweg, wählt der Löser je Zeile alle
# 40 Bytes gemeinsam (dynamische Programmierung). Zustand zwischen zwei Bytes: der
# letzte Punkt des einen und der angenommene erste Punkt des nächsten. Die Farbsäume,
# wenn Bit 7 zwischen zwei Bytes wechselt, beschreibt das Handbuch nicht; sie fehlen.
# ---------------------------------------------------------------------------

APPLE_PUNKTE = 7
# Reihenfolge der sechs Anzeigefarben: schwarz, violett, grün, blau, orange, weiß.
APPLE_FARBZAHL = 6
# Bayer verschiebt das Ziel um bis zu eine halbe Kanalhöhe: Die sechs Farben liegen
# weit auseinander, ein kleinerer Schritt würde fast nie eine andere wählen.
_APPLE_BAYER_SCHRITT = 128.0


def _apple_tabellen() -> np.ndarray:
    """Anzeigefarbe je Lage des Bytes (gerade/ungerade Bytenummer), Bytewert (256),
    letztem Punkt davor (2), erstem Punkt danach (2) und Punkt (7)."""
    o = np.arange(256)[:, None, None, None]
    davor = np.arange(2)[None, :, None, None]
    danach = np.arange(2)[None, None, :, None]
    i = np.arange(APPLE_PUNKTE)[None, None, None, :]
    an = (o >> i) & 1
    links = np.where(i > 0, (o >> np.maximum(i - 1, 0)) & 1, davor)
    rechts = np.where(i < APPLE_PUNKTE - 1, (o >> np.minimum(i + 1, 6)) & 1, danach)
    gruppe = (o >> 7) & 1
    tabellen = []
    for lage in (0, 1):
        # Spalte 7·k + i ist ungerade, wenn k + i ungerade ist.
        farbe = 1 + ((i + lage) & 1) + 2 * gruppe
        anzeige = np.where(an == 0, 0, np.where((links | rechts) == 1, 5, farbe))
        tabellen.append(np.broadcast_to(anzeige, (256, 2, 2, APPLE_PUNKTE)))
    return np.stack(tabellen).astype(np.intp)


_APPLE_ANZEIGE = _apple_tabellen()


def verfahren_fuer(modus) -> tuple[str, ...]:
    """Die Dithering-Verfahren, die ein Modus zulässt (alle ohne Modus)."""
    if modus is not None and modus.apple_hires:
        return APPLE_VERFAHREN
    return DITHERING


def apple_beschreibung(sprache: str = "de") -> str:
    if sprache == "de":
        return (
            "Apple II Hi-Res: je 7 Punkte teilen sich eine Farbgruppe (violett/grün oder "
            "blau/orange), benachbarte Punkte sind weiß."
        )
    return (
        "Apple II hi-res: every 7 dots share one colour group (violet/green or "
        "blue/orange), adjacent dots are white."
    )


# Der Löser hält je Byte eine Tabelle von 1024 Kosten; mehr braucht kein Modus.
APPLE_MAX_BREITE = 4096
APPLE_MAX_PIXEL = 1 << 20
_APPLE_BLOCK = 4096  # Bytes je Rechenschritt, rund 32 MB


def apple_pruefen(breite: int, farben: np.ndarray) -> None:
    """Die Regel braucht ganze Bytes und die sechs Anzeigefarben in fester Reihenfolge."""
    if breite % APPLE_PUNKTE:
        raise PixelkornFehler(
            f"Apple II Hi-Res braucht eine Breite, die durch {APPLE_PUNKTE} teilbar ist.",
            f"Apple II hi-res needs a width divisible by {APPLE_PUNKTE}.",
        )
    if len(farben) != APPLE_FARBZAHL:
        raise PixelkornFehler(
            f"Apple II Hi-Res braucht genau {APPLE_FARBZAHL} Anzeigefarben.",
            f"Apple II hi-res needs exactly {APPLE_FARBZAHL} display colours.",
        )
    # Der Löser liest die Farben nach ihrer Stelle; eine andere Folge färbte still falsch.
    if not np.array_equal(farben, apple_farben()):
        raise PixelkornFehler(
            "Apple II Hi-Res braucht die Anzeigefarben des Apple II in der Folge Schwarz, "
            "Violett, Grün, Blau, Orange, Weiß.",
            "Apple II hi-res needs the Apple II display colours in the order black, violet, "
            "green, blue, orange, white.",
        )


def apple_anzeige(werte: np.ndarray) -> np.ndarray:
    """Anzeigefarbe (0–5) je Punkt für Bytes ``werte`` (H × Bytes) → H × 7·Bytes.
    Links vom ersten und rechts vom letzten Byte ist kein Punkt gesetzt."""
    werte = np.asarray(werte, np.intp)
    h, n = werte.shape
    davor = np.zeros((h, n), np.intp)
    davor[:, 1:] = (werte[:, :-1] >> 6) & 1
    danach = np.zeros((h, n), np.intp)
    danach[:, :-1] = werte[:, 1:] & 1
    lage = (np.arange(n) % 2)[None, :]
    return _APPLE_ANZEIGE[lage, werte, davor, danach].reshape(h, n * APPLE_PUNKTE)


def _apple_lauf(kosten: np.ndarray) -> np.ndarray:
    """Bytes je Zeile (H × Bytes) mit der kleinsten Summe der Kosten; ``kosten`` ist
    H × W × 6, der Abstand jedes Punkts zu jeder Anzeigefarbe. Bei Gleichstand gewinnt
    der kleinere Bytewert, damit gleiche Bilder immer gleich ausfallen."""
    h, w, _ = kosten.shape
    n = w // APPLE_PUNKTE
    je_punkt = kosten.reshape(h, n, APPLE_PUNKTE, APPLE_FARBZAHL)
    tabelle = _APPLE_ANZEIGE[np.arange(n) % 2]
    stelle = np.arange(n)[:, None, None, None]
    # Kosten je Byte, Bytewert, letztem Punkt davor und erstem danach.
    summe = np.zeros((h, n, 256, 2, 2))
    for i in range(APPLE_PUNKTE):
        summe += je_punkt[:, :, i, :][:, stelle, tabelle[..., i]]
    werte = np.arange(256)
    erster, letzter = werte & 1, (werte >> 6) & 1
    gruppen = [np.flatnonzero(letzter == s) for s in (0, 1)]
    # bisher[y, letzter Punkt, angenommener erster Punkt des nächsten Bytes]
    bisher = np.full((h, 2, 2), np.inf)
    bisher[:, 0, :] = 0.0
    wahl = np.empty((n, h, 2, 2), np.intp)
    woher = np.empty((n, h, 2, 2), np.intp)
    for j in range(n):
        vorher = bisher[:, :, erster].transpose(0, 2, 1)
        kand = vorher[:, :, :, None] + summe[:, j]
        bestes_davor = kand.argmin(2)
        kand = np.take_along_axis(kand, bestes_davor[:, :, None, :], 2)[:, :, 0, :]
        neu = np.empty((h, 2, 2))
        for s, gruppe in enumerate(gruppen):
            teil = kand[:, gruppe, :]
            beste = teil.argmin(1)
            neu[:, s, :] = np.take_along_axis(teil, beste[:, None, :], 1)[:, 0, :]
            o = gruppe[beste]
            wahl[j, :, s, :] = o
            woher[j, :, s, :] = np.take_along_axis(bestes_davor, o[:, None, :], 1)[:, 0, :]
        bisher = neu
    zeilen = np.arange(h)
    s = bisher[:, :, 0].argmin(1)
    f = np.zeros(h, np.intp)
    ergebnis = np.empty((h, n), np.intp)
    for j in range(n - 1, -1, -1):
        o = wahl[j, zeilen, s, f]
        ergebnis[:, j] = o
        s, f = woher[j, zeilen, s, f], erster[o]
    return ergebnis


def apple_bytes(rgb: np.ndarray, sichtbar: np.ndarray, farben: np.ndarray) -> np.ndarray:
    """Die Bytes (H × Bytes), deren Anzeige ``rgb`` (H × W × 3) am nächsten kommt, mit
    den Anzeigefarben ``farben``; unsichtbare Pixel zählen nicht."""
    h, w = rgb.shape[:2]
    apple_pruefen(w, farben)
    if w > APPLE_MAX_BREITE or h * w > APPLE_MAX_PIXEL:
        raise PixelkornFehler(
            f"{w} × {h} Pixel sind zu groß für Apple II Hi-Res (höchstens "
            f"{APPLE_MAX_BREITE} Pixel breit und {APPLE_MAX_PIXEL} Pixel).",
            f"{w} × {h} pixels are too large for Apple II hi-res (at most "
            f"{APPLE_MAX_BREITE} pixels wide and {APPLE_MAX_PIXEL} pixels).",
        )
    eindeutig, inverse = _rgb_eindeutig(rgb)
    abstand = _abstand2(srgb_zu_oklab(eindeutig), srgb_zu_oklab(farben))[inverse]
    abstand = abstand.reshape(rgb.shape[:2] + (APPLE_FARBZAHL,))
    abstand[~sichtbar] = 0.0
    zeilen = max(1, _APPLE_BLOCK // (w // APPLE_PUNKTE))
    return np.concatenate(
        [_apple_lauf(abstand[y : y + zeilen]) for y in range(0, h, zeilen)], axis=0
    )


def apple_anwenden(
    bild: np.ndarray, farben: np.ndarray, verfahren: str = "aus", staerke: float = 1.0
) -> np.ndarray:
    """Das Bild nach der Hi-Res-Regel mit den sechs Anzeigefarben; Deckkraft bleibt.

    Nur Bayer-Dithering: Es verschiebt das Ziel vor der Wahl. Eine Fehlerverteilung
    würde der zeilenweise Löser wieder verwerfen. Ein Bild, das die Regel schon
    einhält, bleibt ohne Dithering gleich. Ist die Breite nicht durch 7 teilbar (etwa
    nach einem erweiterten Umriss), rechnet der Löser rechts mit freien Punkten weiter.
    """
    _pruefe_bild(bild)
    _pruefe_palette(farben)
    _verfahren_pruefen(verfahren, staerke)
    h, w = bild.shape[:2]
    rest = -w % APPLE_PUNKTE
    apple_pruefen(w + rest, farben)
    rgb = bild[..., :3]
    if verfahren.startswith("bayer"):
        schwelle = _bayer_schwelle(bild.shape[:2], int(verfahren[5:]), staerke)
        versatz = (schwelle - 0.5) * _APPLE_BAYER_SCHRITT
        rgb = np.clip(np.rint(rgb + versatz[..., None]), 0, 255).astype(np.uint8)
    elif verfahren not in APPLE_VERFAHREN:
        raise PixelkornFehler(
            "Apple II Hi-Res erlaubt nur Bayer-Dithering.",
            "Apple II hi-res only allows Bayer dithering.",
        )
    rgb = np.pad(rgb, ((0, 0), (0, rest), (0, 0)))
    sichtbar = np.pad(bild[..., 3] > 0, ((0, 0), (0, rest)))
    index = apple_anzeige(apple_bytes(rgb, sichtbar, farben))[:, :w]
    return np.concatenate([farben[index], bild[..., 3:4]], axis=-1)


def apple_verstoss(bild: np.ndarray, farben: np.ndarray) -> tuple[int, int] | None:
    """Eine Stelle (y, x), an der das Bild die Hi-Res-Regel nicht einhält – die erste in
    Lesereihenfolge, an der die beste Anzeige abweicht; ``None``, wenn es sie einhält.
    Durchsichtige Pixel zählen mit, denn die Hardware zeigt auch sie."""
    _pruefe_bild(bild)
    _pruefe_palette(farben)
    h, w = bild.shape[:2]
    rest = -w % APPLE_PUNKTE
    apple_pruefen(w + rest, farben)
    rgb = bild[..., :3]
    gepolstert = np.pad(rgb, ((0, 0), (0, rest), (0, 0)))
    zaehlt = np.pad(np.ones((h, w), bool), ((0, 0), (0, rest)))
    anzeige = farben[apple_anzeige(apple_bytes(gepolstert, zaehlt, farben))[:, :w]]
    falsch = (anzeige != rgb).any(-1)
    if not falsch.any():
        return None
    y, x = divmod(int(np.argmax(falsch)), bild.shape[1])
    return y, x


# ---------------------------------------------------------------------------
# Schritt 2b: Rastererkennung für Pseudo-Pixel-Bilder
#
# Nachbau des Verfahrens aus spritefusion-pixel-snapper (MIT, Copyright (c) 2025
# Hugo Duprez, siehe DRITTANBIETER-LIZENZEN.md): Farben vereinfachen, Kanten je
# Spalte/Zeile aufsummieren, Schrittweite aus Spitzenabständen schätzen, Schnitte
# elastisch auf starke Kanten setzen, beide Achsen gegeneinander stabilisieren.
# Abweichungen: Das Kantenprofil nutzt die Vorwärtsdifferenz, damit eine scharfe
# Kante genau eine Spitze auf der Zellgrenze ergibt statt eines Plateaus davor.
# Die Schrittweite kommt aus der Autokorrelation des Profils statt aus dem Median
# der Spitzenabstände: Einzelne sehr harte Kanten (Fensterrahmen) hoben dort die
# Spitzenschwelle so an, dass nur lückenhafte Spitzen und ein Vielfaches blieben.
# Das Suchfenster des Läufers schließt seinen rechten Rand ein, damit er auch bei
# Versatz am Bildrand auf die Kanten einrastet.
# ---------------------------------------------------------------------------

_ERKENNUNG_FARBEN = 16
_ERKENNUNG_ITERATIONEN = 15
_MIN_PERIODE = 2
_MIN_KORRELATION = 0.05
# Im Rauschen schwankt die Autokorrelation um etwa 1/√Länge; ein Gipfel zählt erst
# deutlich darüber (Rauschen erreichte gemessen höchstens 2,1/√Länge, echte
# Pseudo-Pixel-Bilder mindestens 15/√Länge).
_SIGNIFIKANZ = 3.0
# Ein Bruchteil der Periode gilt, wenn höchstens einen halben Pixel neben jedem
# seiner Vielfachen ein eigener Gipfel liegt und der erste über der Grundlinie
# (Minimum der Korrelation) wenigstens diesen Anteil der Periode erreicht.
# Abwechselnd 6 und 7 Pixel breite Zellen ergäben sonst die Doppelperiode 13.
_TEILPERIODE_ANTEIL = 0.4
# Wenige extrem harte Kanten (Fensterrahmen) würden die Korrelation beherrschen.
_PROFIL_KAPPUNG_PERZENTIL = 99
_SUCHFENSTER_ANTEIL = 0.35
_SUCHFENSTER_MIN = 2.0
_KANTEN_SCHWELLE = 0.5
_MIN_SCHNITTE = 4
_RUECKFALL_SEGMENTE = 64
_MAX_SCHRITT_VERHAELTNIS = 1.8


def raster_erkennen(bild: np.ndarray, seed: int = 0) -> Raster:
    """Erkennt das (auch ungleichmäßige) Raster eines Bildes im Pixel-Look."""
    _pruefe_bild(bild)
    h, w = bild.shape[:2]
    if w < 3 or h < 3:
        raise PixelkornFehler(
            "Für die Rastererkennung braucht das Bild mindestens 3 × 3 Pixel.",
            "Grid detection needs an image of at least 3 × 3 pixels.",
        )
    sichtbar = bild[..., 3] > 0
    if sichtbar.any():
        palette = kmeans_palette(bild, _ERKENNUNG_FARBEN, seed, _ERKENNUNG_ITERATIONEN)
        vereinfacht = palette_anwenden(bild, palette)
    else:
        vereinfacht = bild
    grau = vereinfacht[..., :3].astype(np.float64) @ np.array([0.299, 0.587, 0.114])
    grau[~sichtbar] = 0.0
    profil_x = np.zeros(w)
    profil_x[1:] = np.abs(np.diff(grau, axis=1)).sum(axis=0)
    profil_y = np.zeros(h)
    profil_y[1:] = np.abs(np.diff(grau, axis=0)).sum(axis=1)

    geschaetzt_x = _schrittweite_schaetzen(profil_x)
    geschaetzt_y = _schrittweite_schaetzen(profil_y)
    if geschaetzt_x is None and geschaetzt_y is None:
        raise PixelkornFehler(
            "Kein Raster erkannt – das Bild zeigt keine wiederkehrenden Pixelkanten. "
            "Bitte die Größe mit --breite, --hoehe oder --block angeben.",
            "No grid detected – the image shows no repeating pixel edges. "
            "Please set the width, height or block size by hand.",
        )
    schritt = _schritte_abgleichen(geschaetzt_x, geschaetzt_y)
    roh_x = _schnitte_laufen(profil_x, schritt, w)
    roh_y = _schnitte_laufen(profil_y, schritt, h)
    kanten_x, kanten_y = _achsen_stabilisieren(profil_x, profil_y, roh_x, roh_y, w, h)
    return Raster(np.array(kanten_x, np.int64), np.array(kanten_y, np.int64))


def _schrittweite_schaetzen(profil: np.ndarray) -> float | None:
    """Periode des Kantenprofils aus seiner Autokorrelation, sonst ``None``."""
    gekappt = np.minimum(profil, np.percentile(profil, _PROFIL_KAPPUNG_PERZENTIL))
    abweichung = gekappt - gekappt.mean()
    energie = float(abweichung @ abweichung)
    if energie <= 0:
        return None
    # Per FFT statt np.correlate: Der Aufwand wächst fast linear statt quadratisch mit
    # der Bildkante. Gerundet, damit exakt gleiche Nachbarwerte gleich bleiben.
    laenge = 1 << (2 * len(profil) - 1).bit_length()
    spektrum = np.fft.rfft(abweichung, laenge)
    korrelation = np.round(
        np.fft.irfft(spektrum * np.conj(spektrum), laenge)[: len(profil)] / energie, 12
    )
    stellen = np.arange(_MIN_PERIODE, len(profil) // 3)
    mitte = korrelation[stellen]
    gipfel = stellen[
        (mitte > korrelation[stellen - 1])
        & (mitte >= korrelation[stellen + 1])
        & (mitte > max(_MIN_KORRELATION, _SIGNIFIKANZ / math.sqrt(len(profil))))
    ]
    if len(gipfel) == 0:
        return None
    # Der stärkste Gipfel ist oft ein Vielfaches der Zellbreite (dort wiederholt sich
    # auch eine Folge wie 6, 7, 6, 7 genau); die Teilersuche führt zur Zelle zurück.
    periode = int(gipfel[np.argmax(korrelation[gipfel])])
    grundlinie = float(korrelation[stellen].min())
    # Vom kleinsten möglichen Bruchteil aufwärts, damit Vielfache nicht gewinnen.
    for teiler in range(periode // _MIN_PERIODE, 1, -1):
        teil = periode / teiler
        if (_naechster_abstand(gipfel, teil * np.arange(1, teiler)) > 0.5).any():
            continue
        nahe = gipfel[np.abs(gipfel - teil) <= 0.5]
        if (korrelation[nahe].max() - grundlinie) >= (
            korrelation[periode] - grundlinie
        ) * _TEILPERIODE_ANTEIL:
            return float(teil)
    # Parabel durch den Gipfel und seine Nachbarn ergibt die Periode mit Nachkommastellen.
    links, oben, rechts = korrelation[periode - 1 : periode + 2]
    kruemmung = links - 2 * oben + rechts
    versatz = 0.5 * (links - rechts) / kruemmung if kruemmung < 0 else 0.0
    return float(periode + max(-0.5, min(0.5, versatz)))


def _naechster_abstand(sortiert: np.ndarray, werte: np.ndarray) -> np.ndarray:
    """Abstand jedes Werts zum nächsten Eintrag der aufsteigend sortierten Liste."""
    rechts = np.searchsorted(sortiert, werte).clip(0, len(sortiert) - 1)
    links = (rechts - 1).clip(0)
    return np.minimum(np.abs(sortiert[links] - werte), np.abs(sortiert[rechts] - werte))


def _schritte_abgleichen(schritt_x: float | None, schritt_y: float | None) -> float:
    """Pixel sind quadratisch gedacht: beide Achsen bekommen dieselbe Schrittweite.

    Mindestens eine Achse muss eine Schrittweite haben.
    """
    if schritt_x is None or schritt_y is None:
        return schritt_x if schritt_x is not None else schritt_y
    verhaeltnis = max(schritt_x, schritt_y) / min(schritt_x, schritt_y)
    if verhaeltnis > _MAX_SCHRITT_VERHAELTNIS:
        return min(schritt_x, schritt_y)
    return (schritt_x + schritt_y) / 2


def _schnitte_laufen(profil: np.ndarray, schritt: float, grenze: int) -> list[int]:
    """Geht in Schritten voran und rastet jeden Schnitt auf die stärkste Kante nahebei ein."""
    schnitte = [0]
    position = 0.0
    fenster = max(schritt * _SUCHFENSTER_ANTEIL, _SUCHFENSTER_MIN)
    schwelle = profil.mean() * _KANTEN_SCHWELLE
    # Jeder Durchlauf rückt um mindestens einen Pixel vor; die Obergrenze sichert das ab.
    for _ in range(grenze + 1):
        ziel = position + schritt
        # Ein Rest unter einer halben Zelle wird kein eigener Splitter am Rand.
        if ziel + schritt / 2 >= grenze:
            schnitte.append(grenze)
            break
        anfang = max(int(ziel - fenster), int(position + 1))
        ende = min(int(ziel + fenster) + 1, grenze)
        if ende <= anfang:
            position = ziel
            continue
        stelle = anfang + int(np.argmax(profil[anfang:ende]))
        if profil[stelle] > schwelle:
            schnitte.append(stelle)
            position = float(stelle)
        else:
            schnitte.append(int(ziel))
            position = ziel
    return schnitte


def _achsen_stabilisieren(
    profil_x: np.ndarray,
    profil_y: np.ndarray,
    roh_x: list[int],
    roh_y: list[int],
    breite: int,
    hoehe: int,
) -> tuple[list[int], list[int]]:
    spalten = _schnitte_stabilisieren(profil_x, roh_x, breite, roh_y, hoehe)
    zeilen = _schnitte_stabilisieren(profil_y, roh_y, hoehe, roh_x, breite)
    schritt_x = breite / max(len(spalten) - 1, 1)
    schritt_y = hoehe / max(len(zeilen) - 1, 1)
    if max(schritt_x, schritt_y) / min(schritt_x, schritt_y) <= _MAX_SCHRITT_VERHAELTNIS:
        return spalten, zeilen
    ziel = min(schritt_x, schritt_y)
    if schritt_x > ziel * 1.2:
        spalten = _gleichmaessig_einrasten(profil_x, breite, ziel, _MIN_SCHNITTE)
    if schritt_y > ziel * 1.2:
        zeilen = _gleichmaessig_einrasten(profil_y, hoehe, ziel, _MIN_SCHNITTE)
    return spalten, zeilen


def _schnitte_stabilisieren(
    profil: np.ndarray,
    schnitte: list[int],
    grenze: int,
    nachbar: list[int],
    nachbar_grenze: int,
) -> list[int]:
    """Zu wenige oder gegenüber der anderen Achse verzerrte Schnitte gleichmäßig neu setzen."""
    schnitte = _schnitte_bereinigen(schnitte, grenze)
    noetig = min(max(_MIN_SCHNITTE, 2), grenze + 1)
    zellen = len(schnitte) - 1
    nachbar_zellen = len(nachbar) - 1
    nachbar_hat_raster = nachbar_zellen > 0 and nachbar_zellen >= noetig - 1
    verzerrt = False
    if nachbar_hat_raster and zellen > 0:
        verhaeltnis = (grenze / zellen) / (nachbar_grenze / nachbar_zellen)
        verzerrt = not (1 / _MAX_SCHRITT_VERHAELTNIS <= verhaeltnis <= _MAX_SCHRITT_VERHAELTNIS)
    if len(schnitte) >= noetig and not verzerrt:
        return schnitte
    if nachbar_hat_raster:
        ziel = nachbar_grenze / nachbar_zellen
    else:
        ziel = grenze / _RUECKFALL_SEGMENTE
    return _gleichmaessig_einrasten(profil, grenze, ziel, noetig)


def _schnitte_bereinigen(schnitte: list[int], grenze: int) -> list[int]:
    return sorted({0, grenze, *(min(s, grenze) for s in schnitte)})


def _gleichmaessig_einrasten(
    profil: np.ndarray, grenze: int, schritt: float, noetig: int
) -> list[int]:
    """Gleichmäßiges Raster mit Schrittweite ``schritt``, jede Linie auf eine Kante nahebei."""
    if grenze == 1:
        return [0, 1]
    zellen = round(grenze / schritt) if math.isfinite(schritt) and schritt > 0 else 0
    zellen = min(max(zellen, noetig - 1, 1), grenze)
    breite = grenze / zellen
    fenster = max(breite * _SUCHFENSTER_ANTEIL, _SUCHFENSTER_MIN)
    schwelle = profil.mean() * _KANTEN_SCHWELLE
    schnitte = [0]
    for nummer in range(1, zellen):
        ziel = breite * nummer
        vorher = schnitte[-1]
        if vorher + 1 >= grenze:
            break
        anfang = max(math.floor(ziel - fenster), vorher + 1)
        ende = min(math.ceil(ziel + fenster), grenze - 1)
        if ende < anfang:
            anfang = ende = vorher + 1
        stelle = anfang + int(np.argmax(profil[anfang : ende + 1]))
        if profil[stelle] < schwelle:
            stelle = min(max(round(ziel), vorher + 1), max(grenze - 1, vorher + 1))
        schnitte.append(stelle)
    return _schnitte_bereinigen(schnitte, grenze)


# ---------------------------------------------------------------------------
# Schritt 6: Aufräumen
# ---------------------------------------------------------------------------


def harte_transparenz(bild: np.ndarray, schwelle: int = 128) -> np.ndarray:
    """Deckkraft nur noch 0 oder 255; ab ``schwelle`` deckend."""
    _pruefe_bild(bild)
    if not 1 <= schwelle <= 255:
        raise PixelkornFehler(
            "Die Transparenz-Schwelle muss zwischen 1 und 255 liegen.",
            "The transparency threshold must be between 1 and 255.",
        )
    ergebnis = bild.copy()
    deckend = bild[..., 3] >= schwelle
    ergebnis[..., 3] = np.where(deckend, 255, 0)
    ergebnis[~deckend, :3] = 0
    return ergebnis


_NACHBARN_8 = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0)]


def einzelpixel_entfernen(bild: np.ndarray) -> np.ndarray:
    """Pixel ohne gleichfarbigen 8er-Nachbarn nehmen die häufigste Nachbarfarbe an."""
    _pruefe_bild(bild)
    h, w = bild.shape[:2]
    # Der Rand bekommt einen Wert, den keine echte Farbe hat (> 32 Bit).
    rand = np.int64(1) << 40
    gepackt = np.pad(_packen(bild).astype(np.int64), 1, constant_values=rand)
    mitte = gepackt[1:-1, 1:-1]
    nachbarn = np.stack(
        [gepackt[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w] for dy, dx in _NACHBARN_8], axis=-1
    )
    einzeln = ~(nachbarn == mitte[..., None]).any(-1)
    if not einzeln.any():
        return bild.copy()
    kandidaten = nachbarn[einzeln]
    stimmen = (kandidaten[:, :, None] == kandidaten[:, None, :]).sum(-1)
    stimmen[kandidaten == rand] = -1
    ersatz = kandidaten[np.arange(len(kandidaten)), stimmen.argmax(1)]
    ergebnis = bild.copy()
    ergebnis[einzeln] = _entpacken(ersatz)
    return ergebnis


def umriss(bild: np.ndarray, farbe: Sequence[int], erweitern: bool = False) -> np.ndarray:
    """1-px-Umriss: transparente Pixel neben deckenden (4er-Nachbarschaft) werden ``farbe``.

    Mit ``erweitern`` wächst das Bild vorher um 1 px je Seite, damit der Umriss
    auch am Bildrand Platz hat.
    """
    _pruefe_bild(bild)
    _farbe_pruefen(farbe, "Die Umrissfarbe", "The outline colour")
    if erweitern:
        bild = np.pad(bild, ((1, 1), (1, 1), (0, 0)))
    deckend = np.pad(bild[..., 3] > 0, 1)
    nachbar = deckend[:-2, 1:-1] | deckend[2:, 1:-1] | deckend[1:-1, :-2] | deckend[1:-1, 2:]
    rand = nachbar & (bild[..., 3] == 0)
    ergebnis = bild.copy()
    ergebnis[rand] = [*map(int, farbe), 255]
    return ergebnis


MAX_INHALT_RAND = 16


def _farbe_pruefen(farbe: Sequence[int], de: str, en: str) -> tuple[int, int, int]:
    if len(farbe) != 3 or not all(0 <= int(k) <= 255 for k in farbe):
        raise PixelkornFehler(
            f"{de} braucht drei Werte von 0 bis 255.", f"{en} needs three values from 0 to 255."
        )
    return tuple(int(k) for k in farbe)


def _vom_rand(maske: np.ndarray) -> np.ndarray:
    """Der Teil von ``maske``, der zusammenhängend (4er-Nachbarschaft) den Bildrand
    berührt. Waagerechte Läufe sind Knoten, Läufe benachbarter Zeilen mit gemeinsamer
    Spalte verbunden; jede Runde hängt Wurzeln an die kleinere Nachbarwurzel und
    verkürzt alle Wege. So bleibt die Zahl der Runden auch bei verschlungenen Flächen
    klein, anders als beim schrittweisen Ausbreiten."""
    if not maske.any():
        return np.zeros_like(maske)
    links = np.zeros_like(maske)
    links[:, 1:] = maske[:, :-1]
    nummer = np.cumsum((maske & ~links).ravel()).reshape(maske.shape) * maske
    laeufe = int(nummer.max())
    beide = maske[:-1] & maske[1:]
    oben, unten = nummer[:-1][beide], nummer[1:][beide]
    wurzel = np.arange(laeufe + 1)
    # Jede Runde senkt mindestens eine Wurzel; die Grenze ist nur eine Absicherung.
    for _ in range(laeufe + 1):
        wo, wu = wurzel[oben], wurzel[unten]
        anders = wo != wu
        if not anders.any():
            break
        np.minimum.at(wurzel, np.maximum(wo, wu)[anders], np.minimum(wo, wu)[anders])
        while True:
            weiter = wurzel[wurzel]
            if (weiter == wurzel).all():
                break
            wurzel = weiter
    rand = np.concatenate([nummer[0], nummer[-1], nummer[:, 0], nummer[:, -1]])
    getroffen = np.zeros(laeufe + 1, bool)
    getroffen[wurzel[rand[rand > 0]]] = True
    getroffen[0] = False
    return getroffen[wurzel][nummer]


def farbe_transparent(bild: np.ndarray, farbe: Sequence[int], nur_rand: bool = False) -> np.ndarray:
    """Deckende Pixel in ``farbe`` werden durchsichtig; mit ``nur_rand`` nur Flächen,
    die zusammenhängend den Bildrand berühren – gleiche Farben im Motiv bleiben."""
    _pruefe_bild(bild)
    farbe = _farbe_pruefen(farbe, "Die Hintergrundfarbe", "The background colour")
    maske = (bild[..., 3] > 0) & (bild[..., :3] == np.asarray(farbe, np.uint8)).all(axis=2)
    if nur_rand and maske.any():
        maske = _vom_rand(maske)
    ergebnis = bild.copy()
    ergebnis[maske] = 0
    return ergebnis


def eckfarbe(bild: np.ndarray) -> tuple[int, int, int] | None:
    """Die häufigste Farbe der vier deckenden Ecken, bei Gleichstand die erste in der
    Reihenfolge oben links, oben rechts, unten links, unten rechts; ``None``, wenn alle
    Ecken durchsichtig sind."""
    _pruefe_bild(bild)
    ecken = [bild[0, 0], bild[0, -1], bild[-1, 0], bild[-1, -1]]
    farben = [tuple(int(k) for k in p[:3]) for p in ecken if p[3] > 0]
    if not farben:
        return None
    return max(farben, key=farben.count)


def naechste_bildfarbe(bild: np.ndarray, farbe: Sequence[int]) -> tuple[int, int, int] | None:
    """Die deckende Farbe im Bild, die ``farbe`` am nächsten liegt (RGB-Abstand)."""
    _pruefe_bild(bild)
    farbe = _farbe_pruefen(farbe, "Die Hintergrundfarbe", "The background colour")
    deckend = bild[..., :3][bild[..., 3] > 0]
    if not len(deckend):
        return None
    vorhanden = np.unique(deckend, axis=0).astype(np.int32)
    abstand = ((vorhanden - np.asarray(farbe, np.int32)) ** 2).sum(axis=1)
    return tuple(int(k) for k in vorhanden[abstand.argmin()])


def auf_inhalt_zuschneiden(
    bild: np.ndarray, rand: int = 0, raster: tuple[int, int] = (1, 1), nur_senkrecht: bool = False
) -> np.ndarray:
    """Durchsichtigen Rand wegschneiden; ``rand`` Pixel bleiben stehen, soweit das Bild
    sie hergibt. ``raster``: Der Ausschnitt beginnt und endet auf Vielfachen dieser
    Zellgröße (Breite, Höhe), damit Zellen und Kacheln an ihrem Platz bleiben.
    ``nur_senkrecht``: nur oben und unten schneiden (HAM: Jede Zeile beginnt links)."""
    _pruefe_bild(bild)
    if not 0 <= rand <= MAX_INHALT_RAND:
        raise PixelkornFehler(
            f"Der Rand muss zwischen 0 und {MAX_INHALT_RAND} Pixeln liegen.",
            f"The margin must be between 0 and {MAX_INHALT_RAND} pixels.",
        )
    sichtbar = bild[..., 3] > 0
    if not sichtbar.any():
        raise PixelkornFehler(
            "Das Ergebnis hat keine sichtbaren Pixel, es gibt nichts zuzuschneiden.",
            "The result has no visible pixels, there is nothing to crop.",
        )
    h, w = sichtbar.shape
    zeilen = np.flatnonzero(sichtbar.any(axis=1))
    spalten = np.flatnonzero(sichtbar.any(axis=0))
    rb, rh = raster

    def grenzen(erste: int, letzte: int, schritt: int, laenge: int) -> tuple[int, int]:
        anfang = max(0, erste - rand) // schritt * schritt
        ende = min(laenge, -(-min(laenge, letzte + 1 + rand) // schritt) * schritt)
        return anfang, ende

    oben, unten = grenzen(zeilen[0], zeilen[-1], rh, h)
    links, rechts = (0, w) if nur_senkrecht else grenzen(spalten[0], spalten[-1], rb, w)
    return bild[oben:unten, links:rechts].copy()


# ---------------------------------------------------------------------------
# Schritt 7: Export
# ---------------------------------------------------------------------------


def zuschneiden(bild: np.ndarray, x: int, y: int, breite: int, hoehe: int) -> np.ndarray:
    """Ausschnitt ab Spalte ``x``, Zeile ``y`` als eigene Kopie; das Rechteck muss
    ganz im Bild liegen und mindestens ein Pixel groß sein."""
    h, w = bild.shape[:2]
    if breite < 1 or hoehe < 1:
        raise PixelkornFehler(
            f"Der Zuschnitt muss mindestens 1 × 1 Pixel groß sein, nicht {breite} × {hoehe}.",
            f"The crop must be at least 1 × 1 pixel, not {breite} × {hoehe}.",
        )
    if x < 0 or y < 0 or x + breite > w or y + hoehe > h:
        raise PixelkornFehler(
            f"Der Zuschnitt {x},{y},{breite},{hoehe} reicht über das Bild ({w} × {h}) hinaus.",
            f"The crop {x},{y},{breite},{hoehe} extends beyond the image ({w} × {h}).",
        )
    return bild[y : y + hoehe, x : x + breite].copy()


def vergroessern(bild: np.ndarray, faktor_x: int, faktor_y: int | None = None) -> np.ndarray:
    """Ganzzahlig vergrößern (Pixelwiederholung); getrennte Faktoren für nicht
    quadratische Bildschirmpixel."""
    _pruefe_bild(bild)
    faktor_y = faktor_x if faktor_y is None else faktor_y
    if faktor_x < 1 or faktor_y < 1:
        raise PixelkornFehler(
            "Der Vergrößerungsfaktor muss mindestens 1 sein.",
            "The scale factor must be at least 1.",
        )
    hoehe, breite = bild.shape[0] * faktor_y, bild.shape[1] * faktor_x
    if hoehe * breite > MAX_AUSGABE_PIXEL:
        raise PixelkornFehler(
            f"{breite} × {hoehe} Pixel wären zu groß zum Speichern – bitte kleiner vergrößern.",
            f"{breite} × {hoehe} pixels would be too large to save – please use a smaller scale.",
        )
    return np.repeat(np.repeat(bild, faktor_y, axis=0), faktor_x, axis=1)


def bild_laden(pfad: str | Path) -> np.ndarray:
    """Bilddatei als RGBA-Feld; die EXIF-Ausrichtung wird angewandt.

    Von Animationen zählt das erste Bild; Farbprofile werden nicht ausgewertet.
    """
    try:
        with Image.open(pfad) as datei:
            datei.seek(0)
            return bild_aus_pillow(ImageOps.exif_transpose(datei))
    except FileNotFoundError as fehler:
        raise PixelkornFehler(
            f"Datei nicht gefunden: {pfad}", f"File not found: {pfad}"
        ) from fehler
    except Image.DecompressionBombError as fehler:
        raise PixelkornFehler(
            f"Bild zu groß zum sicheren Laden: {pfad}", f"Image too large to load safely: {pfad}"
        ) from fehler
    except (UnidentifiedImageError, ValueError, SyntaxError) as fehler:
        raise PixelkornFehler(
            f"Kein lesbares Bild: {pfad}", f"Not a readable image: {pfad}"
        ) from fehler
    except OSError as fehler:
        # Gesperrt, abgeschnitten, Netzlaufwerk weg – mit Ursache, nicht verschluckt.
        raise PixelkornFehler(
            f"Bild nicht lesbar: {pfad} ({fehler})", f"Image not readable: {pfad} ({fehler})"
        ) from fehler
    except MemoryError as fehler:
        raise PixelkornFehler(
            f"Zu wenig Arbeitsspeicher für {pfad}", f"Not enough memory for {pfad}"
        ) from fehler


def bild_aus_pillow(bild: Image.Image) -> np.ndarray:
    """Pillow-Bild als RGBA-Feld (auch für Bilder aus der Zwischenablage)."""
    # Pillow begrenzt 16-Bit-Graustufen beim Umwandeln auf 255 statt sie zu
    # skalieren – alles Helle würde weiß. Deshalb hier selbst auf 8 Bit bringen.
    if bild.mode == "I" or bild.mode.startswith("I;16"):
        grau = np.clip(np.round(np.asarray(bild, np.float64) / 257), 0, 255).astype(np.uint8)
        return np.dstack([grau, grau, grau, np.full_like(grau, 255)])
    return np.array(bild.convert("RGBA"))


def sicher_schreiben(pfad: str | Path, schreiben: Callable[[Path], None]) -> None:
    """Schreibt über eine Temp-Datei daneben und benennt sie erst am Ende um.

    So hinterlässt ein Abbruch (Datenträger voll, Fehler beim Kodieren) weder eine
    halbe Datei noch eine zerstörte frühere Fassung.
    """
    pfad = Path(pfad)
    temp = pfad.with_name(f".{pfad.name}.{os.getpid()}.tmp")
    try:
        schreiben(temp)
        os.replace(temp, pfad)
    except BaseException:
        # Scheitert auch das Aufräumen (Virenscanner hält die Datei), soll der
        # eigentliche Fehler sichtbar bleiben.
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)
        raise


def pfad_reservieren(pfad: str | Path) -> Path:
    """Legt ``pfad`` oder, falls belegt, ``name_2.ext``, ``name_3.ext`` … leer und
    exklusiv an und gibt den Pfad zurück.

    Das exklusive Anlegen verhindert, dass zwei gleichzeitige Läufe denselben
    freien Namen wählen und einer die Datei des anderen überschreibt.
    """
    pfad = Path(pfad)
    kandidaten = [pfad] + [
        pfad.with_name(f"{pfad.stem}_{nummer}{pfad.suffix}") for nummer in range(2, MAX_NUMMER + 1)
    ]
    for kandidat in kandidaten:
        try:
            with open(kandidat, "xb"):
                return kandidat
        except FileExistsError:
            continue
    raise PixelkornFehler(
        f"Keine freie Nummer bis {MAX_NUMMER} für {pfad}",
        f"No free number up to {MAX_NUMMER} for {pfad}",
    )


def reservierung_freigeben(pfad: Path) -> None:
    """Entfernt eine nicht gefüllte Reservierung; Gefülltes bleibt unangetastet."""
    with contextlib.suppress(OSError):
        if pfad.stat().st_size == 0:
            pfad.unlink()


def png_speichern(bild: np.ndarray, pfad: str | Path, indiziert: bool = False) -> None:
    """Als PNG speichern; ``indiziert`` schreibt ein Palettenbild (höchstens 256 Farben,
    Deckkraft je Eintrag bleibt erhalten)."""
    _pruefe_bild(bild)
    if not indiziert:
        sicher_schreiben(pfad, lambda ziel: Image.fromarray(bild, "RGBA").save(ziel, format="PNG"))
        return
    farben, inverse = np.unique(_packen(bild).ravel(), return_inverse=True)
    if len(farben) > MAX_INDIZIERT:
        raise PixelkornFehler(
            f"Ein indiziertes PNG fasst höchstens {MAX_INDIZIERT} Farben, "
            f"das Bild hat {len(farben)}.",
            f"An indexed PNG holds at most {MAX_INDIZIERT} colours, the image has {len(farben)}.",
        )
    h, w = bild.shape[:2]
    rgba = _entpacken(farben)
    palettenbild = Image.frombytes("P", (w, h), inverse.astype(np.uint8).tobytes())
    palettenbild.putpalette(rgba[:, :3].tobytes(), rawmode="RGB")
    optionen = {"transparency": rgba[:, 3].tobytes()} if (rgba[:, 3] < 255).any() else {}
    sicher_schreiben(pfad, lambda ziel: palettenbild.save(ziel, format="PNG", **optionen))


# ---------------------------------------------------------------------------
# Systemformate: das Ergebnis im Dateiformat des Systems (Quellen in docs/formate.md)
#
# Jedes Format rechnet aus dem fertigen Bild und seiner Palette die Werte zurück, die
# die Hardware speichert: Farbnummern, Bitebenen, HAM-Steuerbits, Palettenwörter.
# Gespeichert wird immer das unvergrößerte Ergebnis. Durchsichtige Pixel kennt keines
# der Formate; sie bekommen Farbnummer 0 (HAM: die gehaltene Farbe, die die Hardware
# dort zeigt).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Systemformat:
    kennung: str
    name: str
    name_en: str
    endung: str
    begleitung: tuple[str, ...] = ()

    def anzeigename(self, sprache: str = "de") -> str:
        return self.name if sprache == "de" else self.name_en

    def dateityp(self, sprache: str = "de") -> str:
        """Name im Speicherdialog: Format, System und alle Endungen, die entstehen."""
        endungen = " + ".join(f"*{e}" for e in (self.endung, *self.begleitung))
        return f"{self.anzeigename(sprache)} – {endungen}"


_FORMATE = {
    "iff": ("IFF/ILBM (Amiga)", "IFF/ILBM (Amiga)", ".iff"),
    "pcx": ("PCX (PC Paintbrush)", "PCX (PC Paintbrush)", ".pcx"),
    "degas": ("Degas (Atari ST)", "Degas (Atari ST)", ""),
    "macpaint": ("MacPaint (Macintosh)", "MacPaint (Macintosh)", ".mac"),
    "koala": ("Koala Painter (C64)", "Koala Painter (C64)", ".koa"),
    "artstudio": ("Art Studio (C64)", "Art Studio (C64)", ".art"),
    "sc2": ("SC2, Screen 2 (MSX)", "SC2, Screen 2 (MSX)", ".sc2"),
    "sc3": ("SC3, Screen 3 (MSX)", "SC3, Screen 3 (MSX)", ".sc3"),
    "hgr": ("Hi-Res roh (Apple II)", "Hi-res raw (Apple II)", ".hgr"),
    "dos33": (
        "Hi-Res mit DOS-3.3-Kopf (Apple II)",
        "Hi-res with DOS 3.3 header (Apple II)",
        ".bin",
    ),
    "cpc": ("OCP Art Studio (Amstrad CPC)", "OCP Art Studio (Amstrad CPC)", ".scr"),
    "bbc": ("Bildschirmabzug (BBC Micro)", "Screen dump (BBC Micro)", ""),
    "nes": ("Kacheln (NES)", "Tiles (NES)", ".chr"),
    "sms": ("Kacheln (Master System)", "Tiles (Master System)", ".chr"),
    "gg": ("Kacheln (Game Gear)", "Tiles (Game Gear)", ".chr"),
    "md": ("Kacheln (Mega Drive)", "Tiles (Mega Drive)", ".chr"),
    "snes": ("Kacheln 4 Bit (SNES)", "4-bit tiles (SNES)", ".chr"),
    "snes8": ("Kacheln 8 Bit (SNES)", "8-bit tiles (SNES)", ".chr"),
    "gbc": ("Kacheln (Game Boy Color)", "Tiles (Game Boy Color)", ".chr"),
    "gba": ("Kacheln 4 Bit (Game Boy Advance)", "4-bit tiles (Game Boy Advance)", ".chr"),
    "gba8": ("Kacheln 8 Bit (Game Boy Advance)", "8-bit tiles (Game Boy Advance)", ".chr"),
    "gba-bitmap": (
        "Bitmap Modus 4 (Game Boy Advance)",
        "Bitmap mode 4 (Game Boy Advance)",
        ".bin",
    ),
    "pce": ("Kacheln (PC Engine)", "Tiles (PC Engine)", ".chr"),
}
SYSTEMFORMATE = tuple(_FORMATE)
_SYSTEM_ENDUNGEN = (
    ".iff",
    ".pcx",
    ".pi1",
    ".pi2",
    ".pi3",
    ".mac",
    ".koa",
    ".art",
    ".sc2",
    ".sc3",
    ".hgr",
    ".bin",
    ".scr",
    ".bb0",
    ".bb1",
    ".bb2",
    ".chr",
)
_KACHEL_BEGLEITUNG = (".pal", ".map")
_BEGLEITUNG = {
    "cpc": (".pal",),
    **dict.fromkeys(
        ("nes", "sms", "gg", "md", "snes", "snes8", "gba", "gba8", "pce"), _KACHEL_BEGLEITUNG
    ),
    "gbc": (*_KACHEL_BEGLEITUNG, ".atr"),
    "gba-bitmap": (".pal",),
}
_PROFIL_FORMATE = {
    "amiga-ocs": "iff",
    "amiga-aga": "iff",
    "cga": "pcx",
    "tandy": "pcx",
    "ega": "pcx",
    "vga": "pcx",
    "hercules": "pcx",
    "atari-st": "degas",
    "atari-st-mono": "degas",
    "atari-ste": "degas",
    "mac": "macpaint",
    "apple-ii": ("hgr", "dos33"),
    "cpc": "cpc",
    "bbc": "bbc",
    "nes": "nes",
    "master-system": "sms",
    "game-gear": "gg",
    "mega-drive": "md",
    "snes": "snes",
    "game-boy-color": "gbc",
    "game-boy-advance": "gba",
    "pc-engine": "pce",
}
# Degas: Auflösungswort 0, 1, 2 mit Bildschirmgröße und Zahl der Bitebenen.
_DEGAS_AUFLOESUNGEN = ((320, 200, 4), (640, 200, 2), (640, 400, 1))
DEGAS_GROESSE = 2 + 32 + 32000
MACPAINT_BREITE, MACPAINT_HOEHE = 576, 720
# CAMG (ILBM-Spezifikation und Display Database im AmigaOS-Wiki).
_CAMG_HIRES = 0x8000
_CAMG_SUPERHIRES = 0x0020
_CAMG_HAM = 0x0800
_CAMG_EHB = 0x0080
# HAM-Steuerbits (Hardware Reference Manual, Tabelle 3-19): 0 Register, 1 Blau,
# 2 Rot, 3 Grün; hier nach Kanal R, G, B.
_HAM_STEUERUNG = np.array([2, 3, 1])

HINWEIS_FORMAT_DURCHSICHTIG = (
    "Das Format kennt keine Durchsichtigkeit; durchsichtige Pixel haben Farbnummer 0, "
    "halbdurchsichtige werden deckend.",
    "The format has no transparency; transparent pixels get colour number 0, "
    "semi-transparent ones become opaque.",
)
HINWEIS_FORMAT_DURCHSICHTIG_HAM = (
    "Das Format kennt keine Durchsichtigkeit; durchsichtige Pixel zeigen die gehaltene Farbe.",
    "The format has no transparency; transparent pixels show the held colour.",
)
HINWEIS_FORMAT_DURCHSICHTIG_ZELLE = (
    "Das Format kennt keine Durchsichtigkeit; durchsichtige Pixel bekommen die "
    "Hintergrundfarbe ihrer Zelle.",
    "The format has no transparency; transparent pixels get the background colour of their cell.",
)
HINWEIS_FORMAT_DURCHSICHTIG_TMS = (
    "Durchsichtige Pixel bekommen Farbe 0 des TMS9918A; dort scheint die Hintergrundfarbe durch.",
    "Transparent pixels get colour 0 of the TMS9918A, which shows the backdrop colour.",
)
HINWEIS_FORMAT_DURCHSICHTIG_APPLE = (
    "Das Format kennt keine Durchsichtigkeit; unter durchsichtigen Pixeln wählt Pixelkorn "
    "die Punkte, die zu den Nachbarn passen.",
    "The format has no transparency; under transparent pixels Pixelkorn chooses the dots "
    "that suit the neighbours.",
)
HINWEIS_FORMAT_KLEINER = (
    "Das Ergebnis ist kleiner als der Bildschirm des Formats; es steht oben links, der "
    "Rest hat Farbnummer 0.",
    "The result is smaller than the format's screen; it sits top left, the rest has "
    "colour number 0.",
)
HINWEIS_FORMAT_DURCHSICHTIG_KACHEL = (
    "Das Format kennt keine Durchsichtigkeit; durchsichtige Pixel bekommen Farbe 0 ihrer "
    "Unterpalette, halbdurchsichtige werden deckend.",
    "The format has no transparency; transparent pixels get colour 0 of their subpalette, "
    "semi-transparent ones become opaque.",
)
HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND = (
    "Durchsichtige Pixel bekommen Farbe 0; dort zeigt die Konsole die Hintergrundfarbe. "
    "Halbdurchsichtige werden deckend.",
    "Transparent pixels get colour 0, where the console shows the backdrop colour. "
    "Semi-transparent ones become opaque.",
)
HINWEIS_KACHELN_AUFGEFUELLT = (
    "Das Ergebnis ist rechts und unten auf ganze Kacheln aufgefüllt; der Rand hat Farbe 0.",
    "The result is padded to whole tiles on the right and bottom; the margin has colour 0.",
)
HINWEIS_SCHATTEN_LICHT = (
    "Schatten und Licht stehen nicht in den Dateien: Pixel mit abgedunkelter oder "
    "aufgehellter Farbe haben dort ihre Grundfarbe, alle Kacheln die Priorität 1.",
    "Shadow and highlight are not in the files: pixels with a darkened or brightened "
    "colour have their base colour there, all tiles have priority 1.",
)
HINWEIS_FORMAT_KLEINER_HINTERGRUND = (
    "Das Ergebnis ist kleiner als der Bildschirm des Formats; es steht oben links, der "
    "Rest hat die Hintergrundfarbe.",
    "The result is smaller than the format's screen; it sits top left, the rest has the "
    "background colour.",
)


def systemformate(profil: Profil | None, modus: Modus | None) -> tuple[Systemformat, ...]:
    """Die Systemformate, in denen ein Ergebnis dieses Profils und Modus gespeichert
    werden kann; leer ohne Profil."""
    if profil is None or modus is None:
        return ()
    kennungen = _PROFIL_FORMATE.get(profil.kennung, ())
    if isinstance(kennungen, str):
        kennungen = (kennungen,)
    if profil.kennung == "c64" and modus.zellen is not None:
        kennungen = ("artstudio",) if modus.zellen.breite == 8 else ("koala",)
    elif profil.kennung == "tms9918a":
        kennungen = {(256, 192): ("sc2",), (64, 48): ("sc3",)}.get((modus.breite, modus.hoehe), ())
    elif profil.kennung == "snes" and modus.kacheln is None:
        kennungen = ("snes8",)
    elif profil.kennung == "game-boy-advance" and modus.kacheln is None:
        kennungen = ("gba8", "gba-bitmap")
    formate = []
    for kennung in kennungen:
        name, name_en, endung = _FORMATE[kennung]
        if kennung == "degas":
            aufloesung = _degas_aufloesung(modus)
            if aufloesung is None:
                continue
            endung = f".pi{aufloesung + 1}"
        elif kennung == "bbc":
            nummer = _bbc_modus(modus)
            if nummer is None:
                continue
            endung = f".bb{nummer}"
        elif kennung == "cpc" and (modus.breite, modus.hoehe) not in _CPC_GROESSEN:
            continue
        formate.append(Systemformat(kennung, name, name_en, endung, _BEGLEITUNG.get(kennung, ())))
    return tuple(formate)


def profil_zum_modus(modus: Modus | None) -> Profil | None:
    """Das eingebaute Profil, zu dem genau dieser Modus gehört; ``None`` sonst."""
    if modus is None:
        return None
    return next((p for p in EINGEBAUTE_PROFILE if any(m is modus for m in p.modi)), None)


def systemformat_finden(profil: Profil | None, modus: Modus | None, angabe: str) -> Systemformat:
    """Das Systemformat zu einer Kennung (``iff``) oder Endung (``.iff``)."""
    angabe = angabe.strip().lower()
    if profil is not None and modus is not None and not systemformate(profil, modus):
        raise PixelkornFehler(
            f"Für {profil.name}, {modus.name} gibt es kein Systemformat.",
            f"There is no system format for {profil.name_en}, {modus.name_en}.",
        )
    if not systemformate(profil, modus):
        raise PixelkornFehler(
            "Für dieses Profil und diesen Modus gibt es kein Systemformat; Systemformate gibt "
            "es nur mit einem eingebauten Systemprofil.",
            "There is no system format for this profile and mode; system formats need a "
            "built-in system profile.",
        )
    for format_ in systemformate(profil, modus):
        if angabe in (format_.kennung, format_.endung):
            return format_
    moeglich = ", ".join(f"{f.kennung} ({f.endung})" for f in systemformate(profil, modus))
    raise PixelkornFehler(
        f"Das Format „{angabe}“ passt nicht zu diesem Profil und Modus (möglich: {moeglich}).",
        f"The format “{angabe}” does not fit this profile and mode (possible: {moeglich}).",
    )


def _rgb_schluessel(rgb: np.ndarray) -> np.ndarray:
    rgb = rgb.astype(np.int64)
    return (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]


def _farbnummern(bild: np.ndarray, palette: np.ndarray) -> np.ndarray:
    """Nummer der Palettenfarbe je Pixel (H × W); durchsichtige Pixel bekommen 0."""
    schluessel = _rgb_schluessel(palette)
    ordnung = np.argsort(schluessel, kind="stable")
    sortiert = schluessel[ordnung]
    pixel = _rgb_schluessel(bild[..., :3])
    lage = np.minimum(np.searchsorted(sortiert, pixel), len(sortiert) - 1)
    sichtbar = bild[..., 3] > 0
    fremd = sichtbar & (sortiert[lage] != pixel)
    if fremd.any():
        y, x = np.argwhere(fremd)[0]
        raise PixelkornFehler(
            f"Die Farbe bei ({int(x)}, {int(y)}) fehlt in der Palette des Formats.",
            f"The colour at ({int(x)}, {int(y)}) is missing from the format's palette.",
        )
    return np.where(sichtbar, ordnung[lage], 0)


def _flaeche_pruefen(
    w: int,
    h: int,
    breite: int,
    hoehe: int,
    hinweise: list[tuple[str, str]] | None,
    kleiner: tuple[str, str] = HINWEIS_FORMAT_KLEINER,
) -> None:
    if h > hoehe or w > breite:
        raise PixelkornFehler(
            f"Das Ergebnis ({w} × {h}) ist größer als der Bildschirm des Formats "
            f"({breite} × {hoehe}).",
            f"The result ({w} × {h}) is larger than the format's screen ({breite} × {hoehe}).",
        )
    if (h, w) != (hoehe, breite) and hinweise is not None:
        hinweise.append(kleiner)


def _auf_flaeche(
    nummern: np.ndarray,
    breite: int,
    hoehe: int,
    hinweise: list[tuple[str, str]] | None,
    fuellung: int = 0,
    kleiner: tuple[str, str] = HINWEIS_FORMAT_KLEINER,
) -> np.ndarray:
    """Die Nummern oben links auf eine Fläche fester Größe, der Rest ``fuellung``."""
    h, w = nummern.shape
    _flaeche_pruefen(w, h, breite, hoehe, hinweise, kleiner)
    flaeche = np.full((hoehe, breite), fuellung, np.int64)
    flaeche[:h, :w] = nummern
    return flaeche


def _bitebenen(nummern: np.ndarray, ebenen: int) -> np.ndarray:
    """Bitebenen (Ebene × Zeile × Byte), jede Zeile auf ganze 16-Bit-Wörter aufgefüllt;
    Ebene 0 ist das niedrigste Bit, das höchste Bit eines Bytes der linke Pixel."""
    h, w = nummern.shape
    gepolstert = np.zeros((h, -(-w // 16) * 16), np.int64)
    gepolstert[:, :w] = nummern
    bits = (gepolstert[None] >> np.arange(ebenen)[:, None, None]) & 1
    return np.packbits(bits.astype(np.uint8), axis=-1)


def _packbits(zeile: bytes) -> bytes:
    """ByteRun1 (IFF) bzw. PackBits (Mac, Degas): n = 0…127 heißt n + 1 Bytes wörtlich,
    n = −1…−127 das nächste Byte −n + 1-mal."""
    aus = bytearray()
    i, n = 0, len(zeile)
    while i < n:
        lauf = 1
        while i + lauf < n and lauf < 128 and zeile[i + lauf] == zeile[i]:
            lauf += 1
        if lauf >= 2:
            aus += bytes(((257 - lauf) & 0xFF, zeile[i]))
            i += lauf
            continue
        start = i
        i += 1
        while i < n and i - start < 128 and not (i + 1 < n and zeile[i] == zeile[i + 1]):
            i += 1
        aus.append(i - start - 1)
        aus += zeile[start:i]
    return bytes(aus)


def _pcx_rle(zeile: bytes) -> bytes:
    """PCX: Zähler mit gesetzten oberen zwei Bits (höchstens 63) vor dem Byte; ein
    einzelnes Byte ab 0xC0 braucht ebenfalls einen Zähler."""
    aus = bytearray()
    i, n = 0, len(zeile)
    while i < n:
        lauf = 1
        while i + lauf < n and lauf < 63 and zeile[i + lauf] == zeile[i]:
            lauf += 1
        if lauf > 1 or zeile[i] >= 0xC0:
            aus.append(0xC0 | lauf)
        aus.append(zeile[i])
        i += lauf
    return bytes(aus)


def _iff_chunk(kennung: bytes, daten: bytes) -> bytes:
    return kennung + struct.pack(">I", len(daten)) + daten + (b"\0" if len(daten) % 2 else b"")


def _ham_kodieren(bild: np.ndarray, grund: np.ndarray, ham: int, bits: int) -> np.ndarray:
    """Der Wert je Pixel aus 6 bzw. 8 Bitebenen: Steuerbits in den obersten zwei Ebenen
    (HAM6 nach Hardware Reference Manual; HAM8 ebenso, gegengeprüft mit RECOIL)."""
    daten = ham_daten_bits(ham)
    ham_pruefen_regel(ham, bits, len(grund))
    unten = bits - daten
    sichtbar = bild[..., 3] > 0
    # Unter durchsichtigen Pixeln zählt die Farbe nicht: Dort zeigt die Hardware die
    # gehaltene Farbe, kodiert als Grundfarbe oder unveränderter Kanal.
    stufen = _auf_stufen(np.where(sichtbar[..., None], bild[..., :3], 0), bits)
    grund_stufen = _auf_stufen(grund, bits)
    schluessel = _rgb_schluessel(grund_stufen)
    ordnung = np.argsort(schluessel, kind="stable")
    sortiert = schluessel[ordnung]
    h, w = bild.shape[:2]
    werte = np.zeros((h, w), np.int64)
    zustand = np.repeat(grund_stufen[:1], h, axis=0)
    zeilen = np.arange(h)
    for x in range(w):
        p = np.where(sichtbar[:, x, None], stufen[:, x], zustand)
        k = _rgb_schluessel(p)
        lage = np.minimum(np.searchsorted(sortiert, k), len(sortiert) - 1)
        ist_grund = sortiert[lage] == k
        anders = p != zustand
        rest_gleich = (((p ^ zustand) & ((1 << unten) - 1)) == 0).all(1)
        aenderbar = (anders.sum(1) <= 1) & rest_gleich
        falsch = ~(ist_grund | aenderbar)
        if falsch.any():
            y = int(np.argmax(falsch))
            raise PixelkornFehler(
                f"Das Ergebnis hält die HAM-Regel bei ({x}, {y}) nicht ein.",
                f"The result breaks the HAM rule at ({x}, {y}).",
            )
        # Ohne geänderten Kanal: Blau mit demselben Wert neu setzen.
        kanal = np.where(anders.any(1), np.argmax(anders, 1), 2)
        steuer = _HAM_STEUERUNG[kanal]
        neu = p[zeilen, kanal] >> unten
        nummer = ordnung[lage]
        werte[:, x] = np.where(ist_grund, nummer, (steuer << daten) | neu)
        zustand = p
    return werte


def _ehb_grundfarben(bild: np.ndarray, tabelle: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Extra Half-Brite: möglichst wenige Grundfarben, aus denen sich alle Bildfarben
    ergeben (selbst oder halbiert), und der Wert je Pixel (Grundfarbe i: i, halbiert:
    32 + i)."""
    sichtbar = bild[..., 3] > 0
    farben = np.unique(bild[..., :3][sichtbar], axis=0)
    # Halbieren macht jede Farbe außer Schwarz dunkler: Von hell nach dunkel wird jede
    # noch nicht erreichte Farbe Grundfarbe und erreicht ihre halbierte mit.
    reihenfolge = np.argsort(-farben.astype(np.int64).sum(1), kind="stable")
    grund: list[tuple[int, ...]] = []
    erreicht: set[tuple[int, ...]] = set()
    for farbe in farben[reihenfolge]:
        eintrag = tuple(int(v) for v in farbe)
        if eintrag in erreicht:
            continue
        grund.append(eintrag)
        erreicht.add(eintrag)
        erreicht.add(tuple(int(v) for v in tabelle[farbe]))
    if len(grund) > 32:
        raise PixelkornFehler(
            f"Extra Half-Brite braucht hier {len(grund)} Grundfarben, möglich sind 32.",
            f"Extra half-brite needs {len(grund)} base colours here, 32 are possible.",
        )
    grund_feld = np.zeros((32, 3), np.uint8)
    if grund:
        grund_feld[: len(grund)] = np.array(grund, np.uint8)
    nummer: dict[tuple[int, ...], int] = {}
    for i in range(len(grund) - 1, -1, -1):
        nummer[tuple(int(v) for v in tabelle[grund_feld[i]])] = 32 + i
    for i in range(len(grund) - 1, -1, -1):
        nummer[grund[i]] = i
    werte = np.zeros(bild.shape[:2], np.int64)
    for farbe in farben:
        eintrag = tuple(int(v) for v in farbe)
        werte[sichtbar & (bild[..., :3] == farbe).all(-1)] = nummer[eintrag]
    return grund_feld, werte


def ilbm_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """IFF/ILBM (EA IFF 85, ILBM-Spezifikation): BMHD, CMAP, CAMG und ein mit ByteRun1
    gepackter BODY; HAM6, HAM8 und Extra Half-Brite über CAMG."""
    if modus.bits is None or len(set(modus.bits)) != 1:
        raise PixelkornFehler(
            "IFF/ILBM braucht einen Modus mit gleicher Tiefe je Kanal.",
            "IFF/ILBM needs a mode with the same depth per channel.",
        )
    bits = modus.bits[0]
    camg = 0
    if modus.ham:
        werte = _ham_kodieren(bild, palette, modus.ham, bits)
        ebenen = modus.ham
        cmap = palette
        camg |= _CAMG_HAM
    elif modus.ableitungen:
        if len(modus.ableitungen) != 1 or bits != 4:
            raise PixelkornFehler(
                "Extra Half-Brite gibt es nur mit einer Ableitung und 4 Bit je Kanal.",
                "Extra half-brite exists only with one derivation and 4 bits per channel.",
            )
        cmap, werte = _ehb_grundfarben(bild, modus.ableitungen[0])
        ebenen = 6
        camg |= _CAMG_EHB
    else:
        if not 1 <= len(palette) <= 256:
            raise PixelkornFehler(
                "IFF/ILBM fasst 1 bis 256 Palettenfarben.",
                "IFF/ILBM holds 1 to 256 palette colours.",
            )
        werte = _farbnummern(bild, palette)
        ebenen = max(1, (len(palette) - 1).bit_length())
        cmap = palette
    _auf_stufen(cmap, bits)
    if modus.breite >= 1280:
        camg |= _CAMG_HIRES | _CAMG_SUPERHIRES
    elif modus.breite >= 640:
        camg |= _CAMG_HIRES
    eintraege = 1 << (ebenen - 2 if modus.ham else ebenen)
    if modus.ableitungen:
        eintraege = 32
    voll = np.zeros((eintraege, 3), np.uint8)
    voll[: len(cmap)] = cmap[:eintraege]
    h, w = bild.shape[:2]
    if not (1 <= w <= 0xFFFF and 1 <= h <= 0xFFFF):
        raise PixelkornFehler(
            "Das Bild ist zu groß für IFF/ILBM.", "The image is too large for IFF/ILBM."
        )
    x_form, y_form = modus.pixelform
    bmhd = struct.pack(
        ">HHhhBBBBHBBhh", w, h, 0, 0, ebenen, 0, 1, 0, 0, x_form, y_form, modus.breite, modus.hoehe
    )
    ebenen_daten = _bitebenen(werte, ebenen)
    body = b"".join(
        _packbits(ebenen_daten[e, y].tobytes()) for y in range(h) for e in range(ebenen)
    )
    inhalt = (
        b"ILBM"
        + _iff_chunk(b"BMHD", bmhd)
        + _iff_chunk(b"CMAP", voll.tobytes())
        + _iff_chunk(b"CAMG", struct.pack(">I", camg))
        + _iff_chunk(b"BODY", body)
    )
    return _iff_chunk(b"FORM", inhalt)


def pcx_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """PCX Version 5 (ZSoft Technical Reference Manual, Rev. 5): 2 Farben mit 1 Bit,
    4 Farben mit 2 Bit, 16 Farben in 4 Bitebenen, 256 Farben mit 8 Bit und Palette am
    Dateiende. Feste Paletten (CGA, Tandy, EGA, Hercules) behalten ihre Reihenfolge."""
    farben = modus.palette if modus.palette is not None else palette
    n = len(farben)
    if not 1 <= n <= 256:
        raise PixelkornFehler(
            "PCX fasst 1 bis 256 Palettenfarben.", "PCX holds 1 to 256 palette colours."
        )
    werte = _farbnummern(bild, farben)
    h, w = werte.shape
    if not (1 <= w <= 0x10000 and 1 <= h <= 0x10000):
        raise PixelkornFehler("Das Bild ist zu groß für PCX.", "The image is too large for PCX.")
    if n <= 2:
        tiefe, ebenen = 1, 1
    elif n <= 4:
        tiefe, ebenen = 2, 1
    elif n <= 16:
        tiefe, ebenen = 1, 4
    else:
        tiefe, ebenen = 8, 1
    if tiefe == 8:
        breite = w + (w % 2)
        gepolstert = np.zeros((h, breite), np.uint8)
        gepolstert[:, :w] = werte
        zeilen = gepolstert[None]
    elif tiefe == 2:
        breite = -(-w // 8) * 8
        gepolstert = np.zeros((h, breite), np.int64)
        gepolstert[:, :w] = werte
        bits = np.stack([(gepolstert >> 1) & 1, gepolstert & 1], -1).reshape(h, -1)
        zeilen = np.packbits(bits.astype(np.uint8), axis=-1)[None]
    else:
        zeilen = _bitebenen(werte, ebenen)
    pro_zeile = zeilen.shape[-1]
    kopf_palette = np.zeros((16, 3), np.uint8)
    kopf_palette[: min(n, 16)] = farben[:16]
    kopf = (
        struct.pack("<BBBBHHHHHH", 10, 5, 1, tiefe, 0, 0, w - 1, h - 1, 72, 72)
        + kopf_palette.tobytes()
        + struct.pack("<BBHHHH", 0, ebenen, pro_zeile, 1, 0, 0)
    )
    kopf += bytes(128 - len(kopf))
    daten = b"".join(_pcx_rle(zeilen[e, y].tobytes()) for y in range(h) for e in range(ebenen))
    if tiefe == 8:
        voll = np.zeros((256, 3), np.uint8)
        voll[:n] = farben
        daten += b"\x0c" + voll.tobytes()
    return kopf + daten


def _degas_aufloesung(modus: Modus) -> int | None:
    for nummer, (breite, hoehe, _) in enumerate(_DEGAS_AUFLOESUNGEN):
        if (modus.breite, modus.hoehe) == (breite, hoehe):
            return nummer
    return None


def _st_farbwort(farbe: np.ndarray, bits: int) -> int:
    """Palettenwort des ST (0RRR0GGG0BBB) bzw. STE: beim STE liegt das neue niedrigste
    Bit über den drei alten (Atari, „Introduction to the STE“)."""
    stufen = _auf_stufen(farbe[None], bits)[0]
    if bits == 4:
        stufen = ((stufen & 1) << 3) | (stufen >> 1)
    return int((stufen[0] << 8) | (stufen[1] << 4) | stufen[2])


def degas_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """Degas PI1/PI2/PI3: Auflösungswort, 16 Palettenwörter, 32 000 Bytes
    Bildschirmspeicher (je 16 Pixel ein Wort je Bitebene)."""
    aufloesung = _degas_aufloesung(modus)
    if aufloesung is None:
        raise PixelkornFehler(
            "Degas gibt es nur für 320 × 200, 640 × 200 und 640 × 400.",
            "Degas exists only for 320 × 200, 640 × 200 and 640 × 400.",
        )
    breite, hoehe, ebenen = _DEGAS_AUFLOESUNGEN[aufloesung]
    bits = modus.bits[0] if modus.bits is not None else 3
    if aufloesung == 2:
        # Monochrom: ein gesetztes Bit ist schwarz, Farbe 0 weiß.
        farben = np.array([[255, 255, 255], [0, 0, 0]], np.uint8)
    elif modus.palette is not None:
        farben = modus.palette
    else:
        farben = palette
    if not 1 <= len(farben) <= 1 << ebenen:
        raise PixelkornFehler(
            f"Diese Auflösung zeigt höchstens {1 << ebenen} Farben.",
            f"This resolution shows at most {1 << ebenen} colours.",
        )
    werte = _auf_flaeche(_farbnummern(bild, farben), breite, hoehe, hinweise)
    ebenen_daten = _bitebenen(werte, ebenen)
    worte = ebenen_daten.reshape(ebenen, hoehe, breite // 16, 2).transpose(1, 2, 0, 3)
    woerter = [_st_farbwort(f, bits) for f in farben] + [0] * (16 - len(farben))
    return struct.pack(">H16H", aufloesung, *woerter) + worte.tobytes()


def macpaint_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """MacPaint (Apple Technical Note PT24): 512 Bytes Kopf, dann 720 Zeilen zu
    576 Punkten, jede einzeln mit PackBits gepackt; ein gesetztes Bit ist schwarz."""
    farben = np.array([[255, 255, 255], [0, 0, 0]], np.uint8)
    werte = _auf_flaeche(_farbnummern(bild, farben), MACPAINT_BREITE, MACPAINT_HOEHE, hinweise)
    zeilen = np.packbits(werte.astype(np.uint8), axis=1)
    return bytes(512) + b"".join(_packbits(z.tobytes()) for z in zeilen)


# --- Etappe 8b: C64, MSX, Apple II, Amstrad CPC, BBC Micro ---------------------------
#
# Durchsichtige Pixel bekommen in diesen Formaten Nummer −1 (``_LEER``); jedes Format
# entscheidet, was dort steht.

_LEER = -1
C64_BREITE, C64_HOEHE = 320, 200
KOALA_GROESSE = 2 + 8000 + 1000 + 1000 + 1
ARTSTUDIO_GROESSE = 2 + 8000 + 1000
TMS_GROESSE = 0x4000
APPLE_BREITE, APPLE_HOEHE = 280, 192
APPLE_SEITE = 0x2000
CPC_GROESSE = 0x4000
CPC_PAL_GROESSE = 239
BBC_GROESSE = 20480
_BBC_BREITEN = (640, 320, 160)
# Standardpalette je Modus: logische Farbe → physische Farbe (Bit 0 Rot, 1 Grün, 2 Blau).
_BBC_PALETTEN = ((0, 7), (0, 1, 3, 7), tuple(range(8)))
_BBC_NAMEN = (
    ("Schwarz", "black"),
    ("Rot", "red"),
    ("Grün", "green"),
    ("Gelb", "yellow"),
    ("Blau", "blue"),
    ("Magenta", "magenta"),
    ("Cyan", "cyan"),
    ("Weiß", "white"),
)
# Hardware-Farbnummer des Gate Arrays je Firmware-Farbe 0–26 (Firmware-Farbe =
# 9 · Grün + 3 · Rot + Blau mit Stufen 0, 1, 2); gegengeprüft mit RECOIL.
_CPC_HARDWARE = (
    20, 4, 21, 28, 24, 29, 12, 5, 13, 22, 6, 23, 30, 0, 31, 14, 7, 15,
    18, 2, 19, 26, 25, 27, 10, 3, 11,
)  # fmt: skip


def _nummern_leer(bild: np.ndarray, farben: np.ndarray) -> np.ndarray:
    """Wie ``_farbnummern``, durchsichtige Pixel aber −1."""
    return np.where(bild[..., 3] > 0, _farbnummern(bild, farben), _LEER)


def _zellen_von(nummern: np.ndarray, zb: int, zh: int) -> np.ndarray:
    """Zellen (Zeilen × Spalten × zh × zb) einer Fläche, deren Größe aufgeht."""
    h, w = nummern.shape
    return nummern.reshape(h // zh, zh, w // zb, zb).transpose(0, 2, 1, 3)


def _c64_farben(modus: Modus) -> np.ndarray:
    if modus.palette is None or len(modus.palette) != 16:
        raise PixelkornFehler(
            "Die C64-Formate brauchen die 16 Farben des C64 in seiner Reihenfolge.",
            "The C64 formats need the 16 colours of the C64 in its order.",
        )
    return modus.palette


def _bitmap_c64(zellen: np.ndarray, bits: int) -> bytes:
    """8000 Bytes Bitmap: je Zelle 8 Bytes, Zellen zeilenweise; ``zellen`` enthält den
    Bitwert je Pixel (Zeilen × Spalten × 8 × Pixel je Byte), der linke oben im Byte."""
    je_byte = 8 // bits
    gewicht = 1 << (bits * np.arange(je_byte - 1, -1, -1))
    return (zellen * gewicht).sum(-1).astype(np.uint8).tobytes()


def koala_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """Koala Painter: Ladeadresse $6000, 8000 Bytes Bitmap, 1000 Bytes Bildschirmspeicher,
    1000 Bytes Farb-RAM, 1 Byte Hintergrund. Je 4 × 8 Punkte: 00 Hintergrund, 01 oberes
    und 10 unteres Halbbyte des Bildschirmspeichers, 11 Farb-RAM (Programmer's Reference
    Guide, S. 128)."""
    nummern = _auf_flaeche(
        _nummern_leer(bild, _c64_farben(modus)),
        C64_BREITE // 2,
        C64_HOEHE,
        hinweise,
        _LEER,
        HINWEIS_FORMAT_KLEINER_HINTERGRUND,
    )
    zellen = _zellen_von(nummern, 4, 8).reshape(25, 40, 32)
    belegt = np.zeros((25, 40, 16), bool)
    for farbe in range(16):
        belegt[..., farbe] = (zellen == farbe).any(-1)
    zahl = belegt.sum(-1)
    # Hintergrund: eine Farbe, ohne die jede Zelle mit höchstens drei Farben auskommt;
    # unter mehreren die häufigste.
    moeglich = [f for f in range(16) if (zahl - belegt[..., f] <= 3).all()]
    if not moeglich:
        raise PixelkornFehler(
            "Das Ergebnis hält die Multicolor-Regel nicht ein (höchstens drei Farben je "
            "Zelle neben der gemeinsamen Hintergrundfarbe).",
            "The result breaks the multicolour rule (at most three colours per cell besides "
            "the shared background colour).",
        )
    hintergrund = max(moeglich, key=lambda f: (int((nummern == f).sum()), -f))
    # Hintergrund und leere Pixel behalten Code 0.
    bitwerte = np.zeros_like(zellen)
    bildschirm = np.zeros((25, 40), np.uint8)
    farb_ram = np.zeros((25, 40), np.uint8)
    for zy in range(25):
        for zx in range(40):
            echte = [int(f) for f in np.flatnonzero(belegt[zy, zx]) if f != hintergrund]
            eigene = echte + [0] * (3 - len(echte))
            bildschirm[zy, zx] = (eigene[0] << 4) | eigene[1]
            farb_ram[zy, zx] = eigene[2]
            zelle = zellen[zy, zx]
            for code, farbe in enumerate(echte, 1):
                bitwerte[zy, zx][zelle == farbe] = code
    return (
        b"\x00\x60"
        + _bitmap_c64(bitwerte.reshape(25, 40, 8, 4), 2)
        + bildschirm.tobytes()
        + farb_ram.tobytes()
        + bytes((hintergrund,))
    )


def artstudio_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """Art Studio (Hires): Ladeadresse $2000, 8000 Bytes Bitmap, 1000 Bytes
    Bildschirmspeicher. Je 8 × 8 Punkte zwei Farben: gesetztes Bit oberes, gelöschtes
    unteres Halbbyte (Programmer's Reference Guide, S. 121/122)."""
    nummern = _auf_flaeche(
        _nummern_leer(bild, _c64_farben(modus)), C64_BREITE, C64_HOEHE, hinweise, _LEER
    )
    zellen = _zellen_von(nummern, 8, 8).reshape(25, 40, 64)
    bitwerte = np.zeros_like(zellen)
    bildschirm = np.zeros((25, 40), np.uint8)
    for zy in range(25):
        for zx in range(40):
            zelle = zellen[zy, zx]
            farben = np.unique(zelle[zelle != _LEER])
            if len(farben) > 2:
                raise PixelkornFehler(
                    f"Die Zelle bei ({zx * 8}, {zy * 8}) hat mehr als zwei Farben.",
                    f"The cell at ({zx * 8}, {zy * 8}) has more than two colours.",
                )
            unten = int(farben[0]) if len(farben) else 0
            oben = int(farben[-1]) if len(farben) == 2 else 0
            bildschirm[zy, zx] = (oben << 4) | unten
            bitwerte[zy, zx] = (zelle == oben) & (len(farben) == 2)
    return b"\x00\x20" + _bitmap_c64(bitwerte.reshape(25, 40, 8, 8), 1) + bildschirm.tobytes()


def _tms_nummern(bild: np.ndarray, modus: Modus, breite: int, hoehe: int, hinweise) -> np.ndarray:
    """Farbnummern des TMS9918A (1–15, 0 durchsichtig) auf der vollen Fläche."""
    if modus.palette is None or len(modus.palette) != 15:
        raise PixelkornFehler(
            "Die MSX-Formate brauchen die 15 Farben des TMS9918A in seiner Reihenfolge.",
            "The MSX formats need the 15 colours of the TMS9918A in its order.",
        )
    return _auf_flaeche(_nummern_leer(bild, modus.palette) + 1, breite, hoehe, hinweise)


def _bsave(vram: bytearray) -> bytes:
    """BSAVE-Kopf: &HFE, Start-, End- (einschließlich) und Ausführadresse."""
    vram[0x1B00] = 0xD0  # Ende der Sprite-Liste: keine Sprites
    return struct.pack("<BHHH", 0xFE, 0, len(vram) - 1, 0) + bytes(vram)


def sc2_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """MSX Screen 2 als BSAVE-Abzug des VRAM (0000–3FFF): Mustertabelle 0000, Namen
    1800 (in jedem Drittel 0–255 der Reihe nach), Farben 2000. Je 8 × 1 Punkte zwei
    Farben: gesetztes Bit oberes Halbbyte (TMS9918A Data Manual, 2.4.2)."""
    nummern = _tms_nummern(bild, modus, 256, 192, hinweise)
    reihen = _zellen_von(nummern, 8, 1).reshape(192, 32, 8)
    muster = np.zeros((192, 32), np.uint8)
    farben = np.zeros((192, 32), np.uint8)
    for y in range(192):
        for x in range(32):
            reihe = reihen[y, x]
            werte = np.unique(reihe)
            if len(werte) > 2:
                raise PixelkornFehler(
                    f"Die Musterzeile bei ({x * 8}, {y}) hat mehr als zwei Farben.",
                    f"The pattern row at ({x * 8}, {y}) has more than two colours.",
                )
            vorn, hinten = int(werte[-1]), int(werte[0])
            farben[y, x] = (vorn << 4) | hinten
            muster[y, x] = np.packbits(reihe == vorn)[0] if len(werte) == 2 else 0
    vram = bytearray(TMS_GROESSE)
    # Byte einer Zeile: Drittel · 0x800 + (Zeichen im Drittel) · 8 + Zeile im Zeichen.
    lage = muster.reshape(3, 8, 8, 32).transpose(0, 1, 3, 2).reshape(-1)
    vram[0:0x1800] = lage.tobytes()
    vram[0x1800:0x1B00] = bytes(range(256)) * 3
    vram[0x2000:0x3800] = farben.reshape(3, 8, 8, 32).transpose(0, 1, 3, 2).tobytes()
    return _bsave(vram)


def sc3_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """MSX Screen 3 (Multicolor) als BSAVE-Abzug: Muster 0000, Namen 0800. Jede Farbe
    gilt für einen Block von 4 × 4 Punkten; ein Musterbyte hält zwei Blöcke, den linken
    im oberen Halbbyte. Namen wie MSX-BASIC: Zeile r, Spalte c → (r ÷ 4) · 32 + c, das
    Byte (r mod 4) · 2 + oben/unten (TMS9918A Data Manual, 2.4.3)."""
    bloecke = _tms_nummern(bild, modus, 64, 48, hinweise)
    vram = bytearray(TMS_GROESSE)
    for r in range(24):
        for c in range(32):
            name = (r // 4) * 32 + c
            vram[0x800 + r * 32 + c] = name
            for halb in range(2):
                links, rechts = bloecke[r * 2 + halb, c * 2 : c * 2 + 2]
                vram[name * 8 + (r % 4) * 2 + halb] = (int(links) << 4) | int(rechts)
    return _bsave(vram)


def _apple_seite(bild: np.ndarray, modus: Modus, hinweise) -> bytes:
    """8192 Bytes der Hi-Res-Seite: Zeile y bei (y mod 8) · $400 + ((y ÷ 8) mod 8) · $80
    + (y ÷ 64) · $28, Bit 0 der linke Punkt (Apple II Reference Manual)."""
    if not modus.apple_hires:
        raise PixelkornFehler(
            "Die Apple-II-Formate brauchen den Hi-Res-Modus.",
            "The Apple II formats need the hi-res mode.",
        )
    h, w = bild.shape[:2]
    if h > APPLE_HOEHE or w > APPLE_BREITE:
        raise PixelkornFehler(
            f"Das Ergebnis ({w} × {h}) ist größer als der Bildschirm des Formats "
            f"({APPLE_BREITE} × {APPLE_HOEHE}).",
            f"The result ({w} × {h}) is larger than the format's screen "
            f"({APPLE_BREITE} × {APPLE_HOEHE}).",
        )
    if (h, w) != (APPLE_HOEHE, APPLE_BREITE) and hinweise is not None:
        hinweise.append(HINWEIS_FORMAT_KLEINER)
    farben = apple_farben()
    rgb = np.zeros((APPLE_HOEHE, APPLE_BREITE, 3), np.uint8)
    sichtbar = np.zeros((APPLE_HOEHE, APPLE_BREITE), bool)
    rgb[:h, :w] = bild[..., :3]
    sichtbar[:h, :w] = bild[..., 3] > 0
    werte = apple_bytes(rgb, sichtbar, farben)
    anzeige = farben[apple_anzeige(werte)]
    falsch = sichtbar & (anzeige != rgb).any(-1)
    if falsch.any():
        y, x = np.argwhere(falsch)[0]
        raise PixelkornFehler(
            f"Das Ergebnis hält die Hi-Res-Regel bei ({int(x)}, {int(y)}) nicht ein.",
            f"The result breaks the hi-res rule at ({int(x)}, {int(y)}).",
        )
    seite = bytearray(APPLE_SEITE)
    for y in range(APPLE_HOEHE):
        start = (y % 8) * 0x400 + ((y // 8) % 8) * 0x80 + (y // 64) * 0x28
        seite[start : start + 40] = werte[y].astype(np.uint8).tobytes()
    return bytes(seite)


def hgr_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """Apple II Hi-Res, die rohen 8192 Bytes der Seite ab $2000."""
    return _apple_seite(bild, modus, hinweise)


def dos33_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """Apple II Hi-Res als B-Datei von DOS 3.3: Ladeadresse und Länge vor den Daten."""
    return struct.pack("<HH", APPLE_SEITE, APPLE_SEITE) + _apple_seite(bild, modus, hinweise)


_CPC_GROESSEN = ((160, 200), (320, 200), (640, 200))


def _cpc_modus(modus: Modus) -> int:
    if (modus.breite, modus.hoehe) in _CPC_GROESSEN:
        return _CPC_GROESSEN.index((modus.breite, modus.hoehe))
    raise PixelkornFehler(
        "OCP Art Studio gibt es nur für 160, 320 und 640 × 200.",
        "OCP Art Studio exists only for 160, 320 and 640 × 200.",
    )


def _cpc_hardware(farbe: np.ndarray) -> int:
    stufen = np.round(farbe.astype(np.float64) / 127.5).astype(int)
    if (np.abs(stufen * 127.5 - farbe) > 2).any():
        raise PixelkornFehler(
            f"Die Farbe #{int(farbe[0]):02x}{int(farbe[1]):02x}{int(farbe[2]):02x} gibt es "
            "beim CPC nicht.",
            f"The colour #{int(farbe[0]):02x}{int(farbe[1]):02x}{int(farbe[2]):02x} does not "
            "exist on the CPC.",
        )
    rot, gruen, blau = (int(v) for v in stufen)
    return _CPC_HARDWARE[9 * gruen + 3 * rot + blau]


def _amsdos_name(stamm: str) -> bytes:
    zeichen = "".join(z for z in stamm.upper() if z.isascii() and z.isalnum())
    return (zeichen[:8] or "PIXELKOR").ljust(8).encode("ascii")


def _amsdos_kopf(stamm: str, endung: str, laenge: int, laden: int) -> bytes:
    """AMSDOS-Kopf, 128 Bytes: Name, Typ 2 (binär), Länge, Ladeadresse und die Summe der
    Bytes 0–66 in 67–68."""
    kopf = bytearray(128)
    kopf[1:9] = _amsdos_name(stamm)
    kopf[9:12] = endung.encode("ascii")
    kopf[18] = 2
    kopf[19:23] = struct.pack("<HH", laenge, laden)
    kopf[24:26] = struct.pack("<H", laenge)
    kopf[64:67] = laenge.to_bytes(3, "little")
    kopf[67:69] = struct.pack("<H", sum(kopf[:67]))
    return bytes(kopf)


def cpc_dateien(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
    stamm: str = "",
) -> list[tuple[str, bytes]]:
    """OCP Art Studio: .scr (16 KB Bildschirmspeicher ab &C000, Zeile y bei (y mod 8) ·
    &800 + (y ÷ 8) · 80) und .pal (Modus, 16 Stifte zu je 12 Hardware-Farben, Rand),
    beide mit AMSDOS-Kopf. Stift n ist Farbe n der Ergebnispalette."""
    nummer = _cpc_modus(modus)
    if not 1 <= len(palette) <= modus.farbzahl:
        raise PixelkornFehler(
            f"Dieser Modus zeigt höchstens {modus.farbzahl} Farben.",
            f"This mode shows at most {modus.farbzahl} colours.",
        )
    hardware = [_cpc_hardware(f) for f in palette]
    stifte = _auf_flaeche(_farbnummern(bild, palette), modus.breite, 200, hinweise)
    bits = (4, 2, 1)[nummer]
    je_byte = 8 // bits
    gruppen = stifte.reshape(200, 80, je_byte)
    werte = np.zeros((200, 80), np.int64)
    for pixel in range(je_byte):
        stift = gruppen[..., pixel]
        if nummer == 0:
            # Bit 7/6: Stiftbit 0, 5/4: Bit 2, 3/2: Bit 1, 1/0: Bit 3 (links/rechts).
            for stiftbit, bytebit in ((0, 7), (2, 5), (1, 3), (3, 1)):
                werte |= ((stift >> stiftbit) & 1) << (bytebit - pixel)
        elif nummer == 1:
            werte |= (stift & 1) << (7 - pixel)
            werte |= ((stift >> 1) & 1) << (3 - pixel)
        else:
            werte |= stift << (7 - pixel)
    speicher = bytearray(CPC_GROESSE)
    for y in range(200):
        start = (y % 8) * 0x800 + (y // 8) * 80
        speicher[start : start + 80] = werte[y].astype(np.uint8).tobytes()
    pal = bytearray(CPC_PAL_GROESSE)
    pal[0] = nummer
    # Unbenutzte Stifte bekommen die Farbe von Stift 0: Leser erwarten in allen 16
    # gültige Hardware-Farben.
    for stift in range(16):
        farbe = hardware[stift] if stift < len(hardware) else hardware[0]
        pal[3 + 12 * stift : 15 + 12 * stift] = bytes([0x40 | farbe]) * 12
    pal[195:207] = bytes([0x40 | hardware[0]]) * 12
    return [
        ("", _amsdos_kopf(stamm, "SCR", CPC_GROESSE, 0xC000) + bytes(speicher)),
        (".pal", _amsdos_kopf(stamm, "PAL", CPC_PAL_GROESSE, 0x8809) + bytes(pal)),
    ]


def _bbc_modus(modus: Modus) -> int | None:
    if modus.hoehe != 256 or modus.breite not in _BBC_BREITEN:
        return None
    return _BBC_BREITEN.index(modus.breite)


def bbc_daten(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
) -> bytes:
    """BBC Micro, Abzug des Bildschirmspeichers ab &3000 (20 KB) in Mode 0, 1 oder 2:
    je Zeichenzelle 8 Bytes für 8 Zeilen, je Zeichenzeile 640 Bytes. Die Farben müssen
    zur Standardpalette des Modus passen, die der Abzug nicht mitspeichert."""
    nummer = _bbc_modus(modus)
    if nummer is None:
        raise PixelkornFehler(
            "Ein BBC-Bildschirmabzug geht nur in Mode 0, 1 und 2.",
            "A BBC screen dump works only in mode 0, 1 and 2.",
        )
    physisch = _BBC_PALETTEN[nummer]
    farben = np.array([[(p & 1) * 255, (p >> 1 & 1) * 255, (p >> 2 & 1) * 255] for p in physisch])
    try:
        logisch = _farbnummern(bild, farben.astype(np.uint8))
    except PixelkornFehler as fehler:
        de = ", ".join(_BBC_NAMEN[p][0] for p in physisch)
        en = ", ".join(_BBC_NAMEN[p][1] for p in physisch)
        raise PixelkornFehler(
            f"{fehler} Mode {nummer} speichert nur die Farben seiner Standardpalette ({de}); "
            f"dafür gibt es den Modus „Mode {nummer}, Standardfarben“.",
            f"{fehler.text('en')} Mode {nummer} stores only the colours of its default "
            f"palette ({en}); use the mode “mode {nummer}, default colours” for that.",
        ) from fehler
    breite = _BBC_BREITEN[nummer]
    logisch = _auf_flaeche(logisch, breite, 256, hinweise)
    je_byte = (8, 4, 2)[nummer]
    gruppen = logisch.reshape(256, 80, je_byte)
    werte = np.zeros((256, 80), np.int64)
    for pixel in range(je_byte):
        farbe = gruppen[..., pixel]
        if nummer == 0:
            werte |= farbe << (7 - pixel)
        elif nummer == 1:
            werte |= ((farbe >> 1) & 1) << (7 - pixel)
            werte |= (farbe & 1) << (3 - pixel)
        else:
            for farbbit in range(4):
                werte |= ((farbe >> farbbit) & 1) << (2 * farbbit + 1 - pixel)
    # Zeichenzeile, Zeichenspalte, Zeile in der Zelle.
    return werte.reshape(32, 8, 80).transpose(0, 2, 1).astype(np.uint8).tobytes()


# ---------------------------------------------------------------------------
# Konsolen: Kacheln, Palette und Kachelkarte im Format der Hardware
# ---------------------------------------------------------------------------
# Belege (Hardware-Referenzen der Entwicklergemeinden, Herstellerhandbücher waren nicht
# erreichbar); jede Belegung ist mit SuperFamiconv bzw. NESTiler gegengeprüft:
# NES nesdev-Wiki (PPU pattern tables, nametables, attribute tables, palettes);
# SNES fullsnes und SNES-Dev-Wiki; Game Boy Color Pan Docs; Game Boy Advance GBATEK;
# Master System und Game Gear SMS Power (Talbot-Watkins, VDP-Doku; CRAM des Game Gear);
# Mega Drive WSdev-Wiki und Sega-Retro „Plane mappings“; PC Engine Data Crystal
# „Video (TG-16)“ und „VDC Reference Manual“.

KACHEL = 8


def _ebenen_bytes(kacheln: np.ndarray, ebenen: int) -> np.ndarray:
    """Je Kachel, Bitebene und Zeile ein Byte, das höchste Bit ist der linke Pixel
    (Kacheln × Ebenen × 8)."""
    gewichte = 1 << np.arange(7, -1, -1)
    return np.stack(
        [(((kacheln >> ebene) & 1) * gewichte).sum(-1) for ebene in range(ebenen)], axis=1
    ).astype(np.uint8)


def _kacheln_nes(k: np.ndarray) -> np.ndarray:
    # Ebene 0 mit 8 Zeilen, dann Ebene 1.
    return _ebenen_bytes(k, 2)


def _kacheln_gb(k: np.ndarray) -> np.ndarray:
    # Je Zeile das Byte der niedrigen, dann das der hohen Bits.
    return _ebenen_bytes(k, 2).transpose(0, 2, 1)


def _kacheln_paarweise(k: np.ndarray, ebenen: int) -> np.ndarray:
    # SNES, PC Engine: je zwei Ebenen zeilenweise verschränkt, dann die nächsten zwei.
    e = _ebenen_bytes(k, ebenen).reshape(len(k), ebenen // 2, 2, KACHEL)
    return e.transpose(0, 1, 3, 2)


def _kacheln_sms(k: np.ndarray) -> np.ndarray:
    # Je Zeile vier Bytes, Ebene 0 zuerst.
    return _ebenen_bytes(k, 4).transpose(0, 2, 1)


def _kacheln_md(k: np.ndarray) -> np.ndarray:
    # Je Byte zwei Pixel, das hohe Halbbyte ist der linke.
    return ((k[..., 0::2] << 4) | k[..., 1::2]).astype(np.uint8)


def _kacheln_gba4(k: np.ndarray) -> np.ndarray:
    # Je Byte zwei Pixel, das niedrige Halbbyte ist der linke.
    return (k[..., 0::2] | (k[..., 1::2] << 4)).astype(np.uint8)


def _kacheln_gba8(k: np.ndarray) -> np.ndarray:
    return k.astype(np.uint8)


def _kanal_stufen(farben: np.ndarray, stufen: Sequence[int], system: str) -> np.ndarray:
    """Je Farbe und Kanal die Nummer der Stufe (M × 3); Farben außerhalb der Stufen sind
    ein Fehler, denn das Ergebnis besteht nur aus Farben des Systems."""
    stufen_ = np.asarray(stufen, np.int64)
    lage = np.abs(farben.astype(np.int64)[..., None] - stufen_).argmin(-1)
    falsch = (stufen_[lage] != farben).any(1)
    if falsch.any():
        r, g, b = (int(c) for c in farben[int(np.argmax(falsch))])
        raise PixelkornFehler(
            f"Die Farbe #{r:02x}{g:02x}{b:02x} kann {system} nicht zeigen.",
            f"{system} cannot show the colour #{r:02x}{g:02x}{b:02x}.",
        )
    return lage


def _farben_bgr555(farben: np.ndarray) -> bytes:
    s = _kanal_stufen(farben, _stufen(5), "die Konsole")
    return (s[:, 0] | s[:, 1] << 5 | s[:, 2] << 10).astype("<u2").tobytes()


def _farben_sms(farben: np.ndarray) -> bytes:
    s = _kanal_stufen(farben, _stufen(2), "das Master System")
    return (s[:, 0] | s[:, 1] << 2 | s[:, 2] << 4).astype(np.uint8).tobytes()


def _farben_gg(farben: np.ndarray) -> bytes:
    s = _kanal_stufen(farben, _stufen(4), "der Game Gear")
    return (s[:, 0] | s[:, 1] << 4 | s[:, 2] << 8).astype("<u2").tobytes()


def _farben_md(farben: np.ndarray) -> bytes:
    s = _kanal_stufen(farben, MEGA_DRIVE_STUFEN, "der Mega Drive")
    return (s[:, 0] << 1 | s[:, 1] << 5 | s[:, 2] << 9).astype(">u2").tobytes()


def _farben_pce(farben: np.ndarray) -> bytes:
    s = _kanal_stufen(farben, _stufen(3), "die PC Engine")
    return (s[:, 2] | s[:, 0] << 3 | s[:, 1] << 6).astype("<u2").tobytes()


def nes_nummern(farben: np.ndarray) -> np.ndarray:
    """Je Farbe ihre Nummer im NES-Farbraum. Schwarz wird $0F, denn $0D liegt unter dem
    Austastpegel und stört manche Fernseher; sonst gilt bei gleichen Farben die
    kleinste Nummer."""
    tabelle = _rgb_schluessel(nes_farben())
    reihenfolge = [0x0F, *(n for n in range(64) if n not in (0x0D, 0x0F))]
    nummern = {}
    for n in reversed(reihenfolge):
        nummern[int(tabelle[n])] = n
    ergebnis = []
    for farbe, schluessel in zip(farben, _rgb_schluessel(farben), strict=True):
        if int(schluessel) not in nummern:
            r, g, b = (int(c) for c in farbe)
            raise PixelkornFehler(
                f"Die Farbe #{r:02x}{g:02x}{b:02x} kann das NES nicht zeigen.",
                f"The NES cannot show the colour #{r:02x}{g:02x}{b:02x}.",
            )
        ergebnis.append(nummern[int(schluessel)])
    return np.array(ergebnis, np.uint8)


def _farben_nes(farben: np.ndarray) -> bytes:
    return nes_nummern(farben).tobytes()


@dataclass(frozen=True)
class _Konsole:
    name: tuple[str, str]
    kachel: Callable[[np.ndarray], np.ndarray]
    farbe: Callable[[np.ndarray], bytes]
    # Platz im Kachelspeicher und Zahl der Kachelnummern, die die Karte fassen kann.
    grenze: int
    feld: int
    spiegeln: bool
    # Bitlage eines Karteneintrags: Spiegeln waagerecht, senkrecht, Unterpalette,
    # Priorität (je ``None``, wenn es das nicht gibt) und Byte-Reihenfolge.
    h_bit: int | None = None
    v_bit: int | None = None
    pal_bit: int | None = None
    prio_bit: int | None = None
    format_: str = "<u2"
    # Was die Hardware für die Kachelregel des Modus zulässt: Größe der Farbregion,
    # Farben und Unterpaletten; ``None`` für die Formate mit 256 Farben ohne Regel.
    regel: tuple[int, int, int, int] | None = (8, 8, 16, 16)

    def eintraege(
        self, nummer: np.ndarray, pal: np.ndarray, h: np.ndarray, v: np.ndarray, prio: int
    ) -> bytes:
        wert = nummer & (self.feld - 1)
        if self.h_bit is not None:
            wert = wert | h << self.h_bit | v << self.v_bit
        if self.pal_bit is not None:
            wert = wert | pal << self.pal_bit
        if self.prio_bit is not None:
            wert = wert | prio << self.prio_bit
        return wert.astype(self.format_).tobytes()


_KONSOLEN = {
    "nes": _Konsole(
        ("Das NES", "The NES"),
        _kacheln_nes,
        _farben_nes,
        grenze=256,
        feld=256,
        spiegeln=False,
        regel=(16, 16, 4, 4),
    ),
    "sms": _Konsole(
        ("Das Master System", "The Master System"),
        _kacheln_sms,
        _farben_sms,
        grenze=448,
        feld=512,
        spiegeln=True,
        h_bit=9,
        v_bit=10,
        pal_bit=11,
        regel=(8, 8, 16, 2),
    ),
    "gg": _Konsole(
        ("Der Game Gear", "The Game Gear"),
        _kacheln_sms,
        _farben_gg,
        grenze=448,
        feld=512,
        spiegeln=True,
        h_bit=9,
        v_bit=10,
        pal_bit=11,
        regel=(8, 8, 16, 2),
    ),
    "md": _Konsole(
        ("Der Mega Drive", "The Mega Drive"),
        _kacheln_md,
        _farben_md,
        grenze=2048,
        feld=2048,
        spiegeln=True,
        h_bit=11,
        v_bit=12,
        pal_bit=13,
        prio_bit=15,
        format_=">u2",
        regel=(8, 8, 16, 4),
    ),
    "snes": _Konsole(
        ("Das SNES", "The SNES"),
        lambda k: _kacheln_paarweise(k, 4),
        _farben_bgr555,
        grenze=1024,
        feld=1024,
        spiegeln=True,
        h_bit=14,
        v_bit=15,
        pal_bit=10,
        regel=(8, 8, 16, 8),
    ),
    "snes8": _Konsole(
        ("Das SNES", "The SNES"),
        lambda k: _kacheln_paarweise(k, 8),
        _farben_bgr555,
        grenze=1024,
        feld=1024,
        spiegeln=True,
        h_bit=14,
        v_bit=15,
        regel=None,
    ),
    # Der Game Boy Color hat eine eigene Attributkarte (siehe konsole_dateien).
    "gbc": _Konsole(
        ("Der Game Boy Color", "The Game Boy Color"),
        _kacheln_gb,
        _farben_bgr555,
        grenze=512,
        feld=512,
        spiegeln=True,
        regel=(8, 8, 4, 8),
    ),
    "gba": _Konsole(
        ("Der Game Boy Advance", "The Game Boy Advance"),
        _kacheln_gba4,
        _farben_bgr555,
        grenze=1024,
        feld=1024,
        spiegeln=True,
        h_bit=10,
        v_bit=11,
        pal_bit=12,
        regel=(8, 8, 16, 16),
    ),
    "gba8": _Konsole(
        ("Der Game Boy Advance", "The Game Boy Advance"),
        _kacheln_gba8,
        _farben_bgr555,
        grenze=1024,
        feld=1024,
        spiegeln=True,
        h_bit=10,
        v_bit=11,
        regel=None,
    ),
    "pce": _Konsole(
        ("Die PC Engine", "The PC Engine"),
        lambda k: _kacheln_paarweise(k, 4),
        _farben_pce,
        grenze=2048,
        feld=4096,
        spiegeln=False,
        pal_bit=12,
        regel=(8, 8, 16, 16),
    ),
}
# Hier ist Farbe 0 jeder Unterpalette durchsichtig, die Konsole zeigt dort die
# Hintergrundfarbe; beim Master System, Game Gear und Game Boy Color nicht.
_FARBE0_HINTERGRUND = ("nes", "md", "snes", "snes8", "gba", "gba8", "pce")
NES_BREITE, NES_HOEHE = 256, 240


def _auf_kacheln(
    bild: np.ndarray, hinweise: list[tuple[str, str]] | None, flaeche: tuple[int, int] | None
) -> np.ndarray:
    """Das Bild oben links auf ganze Kacheln (oder eine feste Fläche B × H), der Rest
    durchsichtig."""
    h, w = bild.shape[:2]
    if flaeche is not None:
        _flaeche_pruefen(w, h, *flaeche, hinweise)
        breite, hoehe = flaeche
    else:
        breite, hoehe = -(-w // KACHEL) * KACHEL, -(-h // KACHEL) * KACHEL
        if (breite, hoehe) != (w, h) and hinweise is not None:
            hinweise.append(HINWEIS_KACHELN_AUFGEFUELLT)
    neu = np.zeros((hoehe, breite, 4), np.uint8)
    neu[:h, :w] = bild
    return neu


def _pruefe_unterpaletten(unterpaletten: object, palette: np.ndarray, modus: Modus) -> np.ndarray:
    kacheln = modus.kacheln
    spalten = kacheln.farben * (1 + len(modus.ableitungen))
    if not isinstance(unterpaletten, np.ndarray):
        raise PixelkornFehler(
            "Für das Kachelformat fehlen die Unterpaletten des Ergebnisses.",
            "The tile format needs the result's subpalettes.",
        )
    if (
        unterpaletten.ndim != 2
        or not 1 <= len(unterpaletten) <= kacheln.unterpaletten
        or unterpaletten.shape[1] != spalten
        or not np.issubdtype(unterpaletten.dtype, np.integer)
    ):
        form = " × ".join(map(str, unterpaletten.shape))
        raise PixelkornFehler(
            f"Die Unterpaletten haben die Form {form} ({unterpaletten.dtype}); der Modus "
            f"braucht 1 bis {kacheln.unterpaletten} Reihen mit je {spalten} ganzen Zahlen.",
            f"The subpalettes have the shape {form} ({unterpaletten.dtype}); the mode needs "
            f"1 to {kacheln.unterpaletten} rows of {spalten} integers each.",
        )
    if unterpaletten.min() < 0 or unterpaletten.max() >= len(palette):
        raise PixelkornFehler(
            f"Die Unterpaletten verweisen auf Farbe {int(unterpaletten.min())} bis "
            f"{int(unterpaletten.max())}; die Palette hat nur 0 bis {len(palette) - 1}.",
            f"The subpalettes refer to colours {int(unterpaletten.min())} to "
            f"{int(unterpaletten.max())}; the palette only has 0 to {len(palette) - 1}.",
        )
    return unterpaletten


def unterpaletten_zuordnen(
    bild: np.ndarray, palette: np.ndarray, unterpaletten: np.ndarray, kacheln: Kacheln
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Je Pixel die Farbnummer in der Unterpalette seiner Kachel (0 … ``farben`` − 1),
    die Nummer dieser Unterpalette und ob die Farbe eine abgeleitete ist (H × W je).

    Jede Kachel nimmt die erste Unterpalette, die alle ihre sichtbaren Farben als
    Grundfarben enthält, sonst die erste, die sie mit abgeleiteten Farben enthält; bei
    gleichen Farben zählt die kleinste Nummer, also die Grundfarbe vor der abgeleiteten.
    Durchsichtige Pixel bekommen Farbe 0."""
    h, w = bild.shape[:2]
    sichtbar = bild[..., 3] > 0
    pixel = _rgb_schluessel(bild[..., :3])
    nummer, zahl = _kachel_nummern(h, w, kacheln)
    spalten = np.empty((len(unterpaletten), h, w), np.int64)
    gueltig = np.empty((len(unterpaletten), zahl), bool)
    exakt = np.empty((len(unterpaletten), zahl), bool)
    for p, reihe in enumerate(unterpaletten):
        schluessel = _rgb_schluessel(palette[reihe])
        ordnung = np.argsort(schluessel, kind="stable")
        sortiert = schluessel[ordnung]
        lage = np.minimum(np.searchsorted(sortiert, pixel), len(sortiert) - 1)
        passt = sortiert[lage] == pixel
        spalten[p] = np.where(passt, ordnung[lage], -1)
        gueltig[p] = np.bincount(nummer[sichtbar & ~passt], minlength=zahl) == 0
        grund = passt & (spalten[p] < kacheln.farben)
        exakt[p] = np.bincount(nummer[sichtbar & ~grund], minlength=zahl) == 0
    irgendeine = gueltig.any(0)
    if not irgendeine.all():
        k = int(np.argmin(irgendeine))
        nx = -(-w // kacheln.breite)
        x, y = (k % nx) * kacheln.breite, (k // nx) * kacheln.hoehe
        raise PixelkornFehler(
            f"Die Kachel bei ({x}, {y}) passt in keine Unterpalette des Ergebnisses.",
            f"The tile at ({x}, {y}) fits no subpalette of the result.",
        )
    wahl = np.where(exakt.any(0), exakt.argmax(0), gueltig.argmax(0))[nummer]
    spalte = np.where(sichtbar, np.take_along_axis(spalten, wahl[None], 0)[0], 0)
    return spalte % kacheln.farben, wahl, spalte >= kacheln.farben


def kacheln_sammeln(
    nummern: np.ndarray, spiegeln: bool
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Zerlegt die Farbnummern (H × W, Vielfache von 8) in Kacheln 8 × 8: liefert die
    verschiedenen Kacheln (N × 8 × 8) in der Reihenfolge ihres ersten Auftretens und je
    Kachelplatz Nummer, Spiegeln waagerecht und senkrecht. Mit ``spiegeln`` stehen auch
    gespiegelte Kacheln nur einmal im Satz."""
    h, w = nummern.shape
    ty, tx = h // KACHEL, w // KACHEL
    bloecke = nummern.reshape(ty, KACHEL, tx, KACHEL).transpose(0, 2, 1, 3).astype(np.uint8)
    nummer = np.zeros((ty, tx), np.int64)
    waagerecht = np.zeros((ty, tx), np.int64)
    senkrecht = np.zeros((ty, tx), np.int64)
    gesehen: dict[bytes, int] = {}
    satz = []
    for y in range(ty):
        for x in range(tx):
            block = bloecke[y, x]
            varianten = [(block, 0, 0)]
            if spiegeln:
                varianten += [
                    (block[:, ::-1], 1, 0),
                    (block[::-1], 0, 1),
                    (block[::-1, ::-1], 1, 1),
                ]
            for variante, hs, vs in varianten:
                # Zeigt die Hardware den gespeicherten Block gespiegelt, ergibt sich dieser.
                schon = gesehen.get(variante.tobytes())
                if schon is not None:
                    nummer[y, x], waagerecht[y, x], senkrecht[y, x] = schon, hs, vs
                    break
            else:
                gesehen[block.tobytes()] = nummer[y, x] = len(satz)
                satz.append(block)
    return np.array(satz, np.uint8).reshape(-1, KACHEL, KACHEL), nummer, waagerecht, senkrecht


def _nes_attribute(pal: np.ndarray) -> bytes:
    """Attributtabelle (64 Bytes): je Byte vier Bereiche 16 × 16, links oben in den
    niedrigsten Bits, rechts unten in den höchsten."""
    bereiche = np.zeros((16, 16), np.int64)
    bereiche[: pal.shape[0], : pal.shape[1]] = pal
    viertel = bereiche.reshape(8, 2, 8, 2)
    werte = (
        viertel[:, 0, :, 0]
        | viertel[:, 0, :, 1] << 2
        | viertel[:, 1, :, 0] << 4
        | viertel[:, 1, :, 1] << 6
    )
    return werte.astype(np.uint8).tobytes()


def _genitiv(name: str) -> str:
    """„Das NES“ → „des NES“, „Der Game Gear“ → „des Game Gear“, „Die PC Engine“ →
    „der PC Engine“."""
    artikel, _, rest = name.partition(" ")
    return f"{'der' if artikel == 'Die' else 'des'} {rest}"


def _pruefe_kachelregel(konsole: _Konsole, modus: Modus) -> None:
    kacheln = modus.kacheln
    if konsole.regel is None:
        passt = kacheln is None
    else:
        breite, hoehe, farben, unterpaletten = konsole.regel
        passt = (
            kacheln is not None
            and (kacheln.breite, kacheln.hoehe) == (breite, hoehe)
            and kacheln.farben <= farben
            and kacheln.unterpaletten <= unterpaletten
        )
    if not passt:
        de, en = konsole.name
        raise PixelkornFehler(
            f"Der Modus „{modus.name}“ passt nicht zum Kachelformat; "
            f"{de[0].lower() + de[1:]} braucht eine andere Kachelregel.",
            f"The mode “{modus.name}” does not fit the tile format; "
            f"{en[0].lower() + en[1:]} needs a different tile rule.",
        )


def konsole_dateien(
    kennung: str,
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
    unterpaletten: np.ndarray | None = None,
) -> list[tuple[str, bytes]]:
    """Kacheln (``.chr``), Palette (``.pal``) und Kachelkarte (``.map``, beim Game Boy
    Color dazu die Attribute ``.atr``) im Format der Konsole.

    Die Karte hat die Größe des Bildes (auf ganze Kacheln aufgefüllt), beim NES immer
    die ganze Nametable mit Attributtabelle. Kachelnummern zählen ab 0. Die Palette
    enthält alle Unterpaletten des Modus nacheinander, bei Modi ohne Kachelregel 256
    Farben."""
    konsole = _KONSOLEN[kennung]
    _pruefe_kachelregel(konsole, modus)
    flaeche = (NES_BREITE, NES_HOEHE) if kennung == "nes" else None
    bild = _auf_kacheln(bild, hinweise, flaeche)
    h, w = bild.shape[:2]
    kacheln = modus.kacheln
    if kacheln is None:
        if len(palette) > 256:
            raise PixelkornFehler(
                f"Das Format fasst 256 Farben, das Ergebnis hat {len(palette)}.",
                f"The format holds 256 colours, the result has {len(palette)}.",
            )
        nummern = _farbnummern(bild, palette)
        pal = np.zeros((h, w), np.int64)
        farben = _auffuellen(palette, 256)
    else:
        unterpaletten = _pruefe_unterpaletten(unterpaletten, palette, modus)
        nummern, pal, abgeleitet = unterpaletten_zuordnen(bild, palette, unterpaletten, kacheln)
        if abgeleitet.any() and hinweise is not None:
            hinweise.append(HINWEIS_SCHATTEN_LICHT)
        reihen = unterpaletten[:, : kacheln.farben]
        reihen = np.vstack([reihen, np.repeat(reihen[:1], kacheln.unterpaletten - len(reihen), 0)])
        farben = palette[reihen].reshape(-1, 3)
    satz, nummer, waagerecht, senkrecht = kacheln_sammeln(nummern, konsole.spiegeln)
    de, en = konsole.name
    if len(satz) > konsole.feld:
        # Die Karte könnte diese Kacheln nicht erreichen; die Dateien wären unbrauchbar.
        raise PixelkornFehler(
            f"{len(satz)} verschiedene Kacheln; die Karte {_genitiv(de)} kann nur "
            f"{konsole.feld} nummerieren. Weniger Farben, eine kleinere Zielgröße oder "
            "kein Dithering ergeben weniger verschiedene Kacheln.",
            f"{len(satz)} different tiles; the map of {en[0].lower() + en[1:]} can only "
            f"number {konsole.feld}. Fewer colours, a smaller target size or no dithering "
            "give fewer different tiles.",
        )
    if len(satz) > konsole.grenze and hinweise is not None:
        hinweise.append(
            (
                f"{len(satz)} verschiedene Kacheln; {de} fasst höchstens {konsole.grenze} "
                "im Kachelspeicher.",
                f"{len(satz)} different tiles; {en} holds at most {konsole.grenze} in tile memory.",
            )
        )
    dateien = [("", konsole.kachel(satz).tobytes()), (".pal", konsole.farbe(farben))]
    pal_kachel = pal[::KACHEL, ::KACHEL]
    if kennung == "nes":
        karte = (nummer & 0xFF).astype(np.uint8).tobytes() + _nes_attribute(pal[::16, ::16])
        dateien.append((".map", karte))
    elif kennung == "gbc":
        attribute = pal_kachel | (nummer >> 8 & 1) << 3 | waagerecht << 5 | senkrecht << 6
        dateien.append((".map", (nummer & 0xFF).astype(np.uint8).tobytes()))
        dateien.append((".atr", attribute.astype(np.uint8).tobytes()))
    else:
        # Mit Schatten und Licht dunkelt die Hardware Kacheln mit Priorität 0 ab.
        prio = 1 if kennung == "md" and modus.ableitungen else 0
        dateien.append((".map", konsole.eintraege(nummer, pal_kachel, waagerecht, senkrecht, prio)))
    return dateien


GBA_BREITE, GBA_HOEHE = 240, 160


def gba_bitmap_dateien(
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
    stamm: str = "",
) -> list[tuple[str, bytes]]:
    """Game Boy Advance, Bitmap-Modus 4: je Pixel ein Byte (240 × 160), dazu die
    Palette mit 256 Farben in BGR555."""
    if modus.kacheln is not None:
        raise PixelkornFehler(
            f"Der Modus „{modus.name}“ passt nicht zum Bitmap-Modus 4; dafür braucht es "
            "256 Farben ohne Kachelregel.",
            f"The mode “{modus.name}” does not fit bitmap mode 4; it needs 256 colours "
            "without a tile rule.",
        )
    if len(palette) > 256:
        raise PixelkornFehler(
            f"Das Format fasst 256 Farben, das Ergebnis hat {len(palette)}.",
            f"The format holds 256 colours, the result has {len(palette)}.",
        )
    nummern = _auf_flaeche(_farbnummern(bild, palette), GBA_BREITE, GBA_HOEHE, hinweise)
    return [
        ("", nummern.astype(np.uint8).tobytes()),
        (".pal", _farben_bgr555(_auffuellen(palette, 256))),
    ]


_SCHREIBER = {
    "iff": ilbm_daten,
    "pcx": pcx_daten,
    "degas": degas_daten,
    "macpaint": macpaint_daten,
    "koala": koala_daten,
    "artstudio": artstudio_daten,
    "sc2": sc2_daten,
    "sc3": sc3_daten,
    "hgr": hgr_daten,
    "dos33": dos33_daten,
    "bbc": bbc_daten,
}
_MEHRERE = {"cpc": cpc_dateien, "gba-bitmap": gba_bitmap_dateien}
_DURCHSICHTIG = {
    "koala": HINWEIS_FORMAT_DURCHSICHTIG_ZELLE,
    "artstudio": HINWEIS_FORMAT_DURCHSICHTIG_ZELLE,
    "sc2": HINWEIS_FORMAT_DURCHSICHTIG_TMS,
    "sc3": HINWEIS_FORMAT_DURCHSICHTIG_TMS,
    "hgr": HINWEIS_FORMAT_DURCHSICHTIG_APPLE,
    "dos33": HINWEIS_FORMAT_DURCHSICHTIG_APPLE,
    **dict.fromkeys(("sms", "gg", "gbc"), HINWEIS_FORMAT_DURCHSICHTIG_KACHEL),
    **dict.fromkeys((*_FARBE0_HINTERGRUND, "gba-bitmap"), HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
}


def systemformat_dateien(
    kennung: str,
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
    stamm: str = "",
    unterpaletten: np.ndarray | None = None,
) -> list[tuple[str, bytes]]:
    """Das Ergebnis (unvergrößert) mit seiner Palette als Dateien im Systemformat: zuerst
    die Hauptdatei (Endung ""), dann Begleitdateien mit ihrer Endung. ``stamm`` ist der
    Dateiname ohne Endung, wo das Format ihn mitspeichert. Kachelformate brauchen die
    ``unterpaletten`` des Ergebnisses (siehe ``verarbeiten``)."""
    _pruefe_bild(bild)
    palette = np.asarray(palette, np.uint8).reshape(-1, 3)
    if kennung not in _SCHREIBER and kennung not in _MEHRERE and kennung not in _KONSOLEN:
        raise PixelkornFehler(
            f"Unbekanntes Systemformat „{kennung}“.", f"Unknown system format “{kennung}”."
        )
    if hinweise is not None and (bild[..., 3] < 255).any():
        hinweise.append(
            _DURCHSICHTIG.get(
                kennung,
                HINWEIS_FORMAT_DURCHSICHTIG_HAM if modus.ham else HINWEIS_FORMAT_DURCHSICHTIG,
            )
        )
    if kennung in _KONSOLEN:
        return konsole_dateien(kennung, bild, palette, modus, hinweise, unterpaletten)
    if kennung in _MEHRERE:
        return _MEHRERE[kennung](bild, palette, modus, hinweise, stamm)
    return [("", _SCHREIBER[kennung](bild, palette, modus, hinweise))]


def systemformat_daten(
    kennung: str,
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    hinweise: list[tuple[str, str]] | None = None,
    unterpaletten: np.ndarray | None = None,
) -> bytes:
    """Die Hauptdatei des Systemformats (ohne Begleitdateien)."""
    return systemformat_dateien(
        kennung, bild, palette, modus, hinweise, unterpaletten=unterpaletten
    )[0][1]


def begleitpfade(pfad: str | Path, format_: Systemformat) -> list[Path]:
    """Die Pfade der Begleitdateien neben ``pfad``."""
    pfad = Path(pfad)
    return [pfad.with_suffix(endung) for endung in format_.begleitung]


def _temp_pfad(ziel: Path) -> Path:
    # Mit Faden-Kennung: Zwei Speichervorgänge der Oberfläche dürfen sich nicht treffen.
    return ziel.with_name(f".{ziel.name}.{os.getpid()}.{threading.get_ident()}.tmp")


def systemformat_speichern(
    kennung: str,
    bild: np.ndarray,
    palette: np.ndarray,
    modus: Modus,
    pfad: str | Path,
    hinweise: list[tuple[str, str]] | None = None,
    unterpaletten: np.ndarray | None = None,
) -> None:
    """Schreibt die Hauptdatei nach ``pfad`` und Begleitdateien daneben (gleicher Name,
    deren Endung); vorhandene Dateien werden ersetzt.

    Erst entstehen alle Dateien als Temp-Dateien, dann werden sie umbenannt. Scheitert
    das Schreiben (Datenträger voll, Schreibschutz), bleiben die früheren Dateien also
    unberührt. Scheitert erst ein Umbenennen, sagt die Meldung, welche Dateien schon neu
    sind – Bild und Palette passen dann nicht zusammen."""
    pfad = Path(pfad)
    dateien = systemformat_dateien(
        kennung, bild, palette, modus, hinweise, pfad.stem, unterpaletten
    )
    ziele = [pfad.with_suffix(endung) if endung else pfad for endung, _ in dateien]
    temps = [_temp_pfad(ziel) for ziel in ziele]

    def aufraeumen(reste: list[Path]) -> None:
        # Scheitert auch das Aufräumen (Virenscanner hält die Datei), soll der eigentliche
        # Fehler sichtbar bleiben; der Name der Temp-Datei steht dann in seiner Meldung.
        for temp in reste:
            with contextlib.suppress(OSError):
                temp.unlink(missing_ok=True)

    geschrieben = 0
    try:
        for temp, (_endung, daten) in zip(temps, dateien, strict=True):
            temp.write_bytes(daten)
            geschrieben += 1
    except BaseException as fehler:
        aufraeumen(temps)
        if len(ziele) == 1 or not isinstance(fehler, OSError):
            raise
        name = ziele[geschrieben].name
        raise PixelkornFehler(
            f"{name} ließ sich nicht schreiben ({fehler}); es wurde nichts gespeichert, "
            "vorhandene Dateien sind unverändert.",
            f"{name} could not be written ({fehler}); nothing was saved, existing files "
            "are unchanged.",
        ) from fehler
    for nummer, (temp, ziel) in enumerate(zip(temps, ziele, strict=True)):
        try:
            os.replace(temp, ziel)
        except BaseException as fehler:
            aufraeumen(temps[nummer:])
            if nummer == 0 or not isinstance(fehler, OSError):
                raise
            neu = ", ".join(z.name for z in ziele[:nummer])
            raise PixelkornFehler(
                f"{ziel.name} ließ sich nicht speichern ({fehler}); {neu} ist schon neu "
                "gespeichert, die Dateien passen so nicht zusammen. Bitte noch einmal "
                "speichern.",
                f"{ziel.name} could not be saved ({fehler}); {neu} is already saved anew, so "
                "the files do not fit together. Please save again.",
            ) from fehler


# ---------------------------------------------------------------------------
# Palettendateien: .gpl, .hex, .pal (JASC lesen/schreiben, RIFF lesen), .ase
# ---------------------------------------------------------------------------


@dataclass
class Palette:
    farben: np.ndarray
    namen: list[str] = field(default_factory=list)
    titel: str = ""

    def __post_init__(self) -> None:
        self.farben = np.asarray(self.farben, dtype=np.uint8).reshape(-1, 3)
        _pruefe_palette(self.farben)
        if len(self.namen) < len(self.farben):
            self.namen = self.namen + [""] * (len(self.farben) - len(self.namen))


PALETTENFORMATE = (".gpl", ".hex", ".pal", ".ase")


def palette_laden(pfad: str | Path) -> Palette:
    pfad = Path(pfad)
    endung = pfad.suffix.lower()
    if endung not in PALETTENFORMATE:
        raise PixelkornFehler(
            f"Unbekanntes Palettenformat {endung or '(ohne Endung)'}; "
            f"möglich: {', '.join(PALETTENFORMATE)}.",
            f"Unknown palette format {endung or '(no extension)'}; "
            f"possible: {', '.join(PALETTENFORMATE)}.",
        )
    try:
        groesse = pfad.stat().st_size
        if groesse > MAX_PALETTENDATEI:
            raise PixelkornFehler(
                f"Palettendatei zu groß ({groesse} Bytes): {pfad}",
                f"Palette file too large ({groesse} bytes): {pfad}",
            )
        daten = begrenzt_lesen(pfad, MAX_PALETTENDATEI)
        if daten is None:
            raise PixelkornFehler(
                f"Palettendatei zu groß (über {MAX_PALETTENDATEI} Bytes): {pfad}",
                f"Palette file too large (over {MAX_PALETTENDATEI} bytes): {pfad}",
            )
    except FileNotFoundError as fehler:
        raise PixelkornFehler(
            f"Datei nicht gefunden: {pfad}", f"File not found: {pfad}"
        ) from fehler
    except OSError as fehler:
        raise PixelkornFehler(
            f"Palettendatei nicht lesbar: {pfad} ({fehler})",
            f"Palette file not readable: {pfad} ({fehler})",
        ) from fehler
    leser = {".gpl": _gpl_lesen, ".hex": _hex_lesen, ".pal": _pal_lesen, ".ase": _ase_lesen}
    try:
        palette = leser[endung](daten)
    except (ValueError, struct.error, UnicodeDecodeError) as fehler:
        raise PixelkornFehler(
            f"Palettendatei beschädigt: {pfad} ({fehler})",
            f"Palette file damaged: {pfad} ({fehler})",
        ) from fehler
    except PixelkornFehler as fehler:
        raise PixelkornFehler(f"{pfad}: {fehler}", f"{pfad}: {fehler.englisch}") from fehler
    if len(palette.farben) > MAX_PALETTENFARBEN:
        raise PixelkornFehler(
            f"Die Palette hat {len(palette.farben)} Farben, höchstens {MAX_PALETTENFARBEN} "
            f"gehen: {pfad}",
            f"The palette has {len(palette.farben)} colours, at most {MAX_PALETTENFARBEN} "
            f"are allowed: {pfad}",
        )
    if not palette.titel:
        palette.titel = pfad.stem
    return palette


def palette_speichern(palette: Palette, pfad: str | Path) -> None:
    pfad = Path(pfad)
    endung = pfad.suffix.lower()
    schreiber = {
        ".gpl": _gpl_schreiben,
        ".hex": _hex_schreiben,
        ".pal": _pal_schreiben,
        ".ase": _ase_schreiben,
    }
    if endung not in schreiber:
        raise PixelkornFehler(
            f"Unbekanntes Palettenformat {endung or '(ohne Endung)'}; "
            f"möglich: {', '.join(PALETTENFORMATE)}.",
            f"Unknown palette format {endung or '(no extension)'}; "
            f"possible: {', '.join(PALETTENFORMATE)}.",
        )
    # Sonst entstünde eine Datei, die palette_laden später ablehnt (etwa 256 Farben
    # aus k-means plus die Umrissfarbe).
    if len(palette.farben) > MAX_PALETTENFARBEN:
        raise PixelkornFehler(
            f"Die Palette hat {len(palette.farben)} Farben; gespeichert werden höchstens "
            f"{MAX_PALETTENFARBEN}, damit sie sich wieder laden lässt – Farbzahl senken.",
            f"The palette has {len(palette.farben)} colours; at most {MAX_PALETTENFARBEN} "
            "are saved so it can be loaded again – lower the number of colours.",
        )
    daten = schreiber[endung](palette)
    sicher_schreiben(pfad, lambda ziel: ziel.write_bytes(daten))


def _text(daten: bytes) -> list[str]:
    return daten.decode("utf-8-sig").splitlines()


def _kanal(wert: str) -> int:
    zahl = int(wert)
    if not 0 <= zahl <= 255:
        raise ValueError(f"Farbwert {zahl} außerhalb 0–255")
    return zahl


def _gpl_lesen(daten: bytes) -> Palette:
    zeilen = _text(daten)
    if not zeilen or zeilen[0].strip() != "GIMP Palette":
        raise ValueError("Kopfzeile 'GIMP Palette' fehlt")
    farben, namen, titel = [], [], ""
    for zeile in zeilen[1:]:
        inhalt = zeile.strip()
        if not inhalt or inhalt.startswith("#"):
            continue
        if inhalt.lower().startswith("name:"):
            titel = inhalt[5:].strip()
            continue
        if inhalt.lower().startswith("columns:"):
            continue
        teile = inhalt.split(None, 3)
        if len(teile) < 3:
            raise ValueError(f"Zeile nicht lesbar: {inhalt!r}")
        farben.append([_kanal(t) for t in teile[:3]])
        namen.append(teile[3] if len(teile) > 3 else "")
    return Palette(np.array(farben), namen, titel)


def _gpl_schreiben(palette: Palette) -> bytes:
    zeilen = ["GIMP Palette", f"Name: {palette.titel or APP_NAME}", "Columns: 16", "#"]
    for (r, g, b), name in zip(palette.farben.tolist(), palette.namen, strict=True):
        zeilen.append(f"{r:3d} {g:3d} {b:3d}\t{name or f'#{r:02X}{g:02X}{b:02X}'}")
    return ("\n".join(zeilen) + "\n").encode("utf-8")


def _hex_lesen(daten: bytes) -> Palette:
    farben = []
    for zeile in _text(daten):
        inhalt = zeile.strip().removeprefix("#")
        if not inhalt:
            continue
        if not re.fullmatch(r"[0-9a-fA-F]{6}", inhalt):
            raise ValueError(f"keine sechsstellige Hex-Farbe: {zeile.strip()!r}")
        farben.append([int(inhalt[i : i + 2], 16) for i in (0, 2, 4)])
    return Palette(np.array(farben))


def _hex_schreiben(palette: Palette) -> bytes:
    return "".join(f"{r:02x}{g:02x}{b:02x}\n" for r, g, b in palette.farben.tolist()).encode()


def _pal_lesen(daten: bytes) -> Palette:
    if daten[:4] == b"RIFF":
        return _riff_pal_lesen(daten)
    zeilen = [z.strip() for z in _text(daten) if z.strip()]
    if len(zeilen) < 3 or zeilen[0] != "JASC-PAL":
        raise ValueError("weder JASC-PAL noch RIFF-Palette")
    anzahl = int(zeilen[2])
    if anzahl < 1 or len(zeilen) < 3 + anzahl:
        raise ValueError(f"angekündigt {anzahl} Farben, vorhanden {len(zeilen) - 3}")
    farben = []
    for zeile in zeilen[3 : 3 + anzahl]:
        teile = zeile.split()
        if len(teile) < 3:
            raise ValueError(f"Zeile nicht lesbar: {zeile!r}")
        farben.append([_kanal(t) for t in teile[:3]])
    return Palette(np.array(farben))


def _riff_pal_lesen(daten: bytes) -> Palette:
    if len(daten) < 12 or daten[8:12] != b"PAL ":
        raise ValueError("RIFF-Datei ist keine Palette")
    pos = 12
    while pos + 8 <= len(daten):
        kennung, laenge = daten[pos : pos + 4], struct.unpack_from("<I", daten, pos + 4)[0]
        inhalt = daten[pos + 8 : pos + 8 + laenge]
        if len(inhalt) < laenge:
            raise ValueError("RIFF-Abschnitt abgeschnitten")
        if kennung == b"data":
            _version, anzahl = struct.unpack_from("<HH", inhalt, 0)
            if anzahl < 1 or len(inhalt) < 4 + 4 * anzahl:
                raise ValueError("RIFF-Palette unvollständig")
            eintraege = np.frombuffer(inhalt, np.uint8, 4 * anzahl, 4).reshape(-1, 4)
            return Palette(eintraege[:, :3].copy())
        pos += 8 + laenge + (laenge & 1)
    raise ValueError("RIFF-Palette ohne data-Abschnitt")


def _pal_schreiben(palette: Palette) -> bytes:
    zeilen = ["JASC-PAL", "0100", str(len(palette.farben))]
    zeilen += [f"{r} {g} {b}" for r, g, b in palette.farben.tolist()]
    return ("\r\n".join(zeilen) + "\r\n").encode("ascii")


def _ase_lesen(daten: bytes) -> Palette:
    if daten[:4] != b"ASEF":
        raise ValueError("Kennung 'ASEF' fehlt")
    (bloecke,) = struct.unpack_from(">I", daten, 8)
    pos, farben, namen = 12, [], []
    for _ in range(bloecke):
        typ, laenge = struct.unpack_from(">HI", daten, pos)
        pos += 6
        block = daten[pos : pos + laenge]
        if len(block) < laenge:
            raise ValueError("Block abgeschnitten")
        pos += laenge
        if typ != 0x0001:  # Gruppenanfang und -ende tragen keine Farbe
            continue
        (zeichen,) = struct.unpack_from(">H", block, 0)
        name = block[2 : 2 + 2 * zeichen].decode("utf-16-be").rstrip("\0")
        modell = block[2 + 2 * zeichen : 6 + 2 * zeichen]
        werte_ab = 6 + 2 * zeichen
        if modell == b"RGB ":
            rgb = struct.unpack_from(">3f", block, werte_ab)
        elif modell == b"Gray":
            rgb = struct.unpack_from(">f", block, werte_ab) * 3
        elif modell == b"CMYK":
            c, m, y, k = struct.unpack_from(">4f", block, werte_ab)
            rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
        else:
            raise ValueError(f"Farbmodell {modell.decode('latin-1')!r} wird nicht unterstützt")
        farben.append([round(min(max(v, 0.0), 1.0) * 255) for v in rgb])
        namen.append(name)
    return Palette(np.array(farben), namen)


def _ase_schreiben(palette: Palette) -> bytes:
    bloecke = []
    for (r, g, b), name in zip(palette.farben.tolist(), palette.namen, strict=True):
        text = (name or f"#{r:02X}{g:02X}{b:02X}") + "\0"
        inhalt = (
            struct.pack(">H", len(text))
            + text.encode("utf-16-be")
            + b"RGB "
            + struct.pack(">3fH", r / 255, g / 255, b / 255, 2)
        )
        bloecke.append(struct.pack(">HI", 0x0001, len(inhalt)) + inhalt)
    return b"ASEF" + struct.pack(">HHI", 1, 0, len(bloecke)) + b"".join(bloecke)


# ---------------------------------------------------------------------------
# Systemprofile
#
# Eingebaute Profile entstehen aus Formeln der Hardware (RGBI, Bit je Kanal,
# Stufen je Kanal), nicht aus abgeschriebenen Tabellen. Eigene Profile sind
# JSON-Dateien im selben Aufbau (docs/profile.md).
# ---------------------------------------------------------------------------

PROFIL_FORMAT = 1
MAX_PROFILDATEI = 256 * 1024
MAX_PROFIL_MODI = 64
MAX_KENNUNG = 255
MAX_FARBRAUM = 4096
MAX_PIXELFORM = 64
# Für die 4:3-Näherung eingebauter Profile; größere Zahlen änderten deren Pixelform.
_MAX_FORM_4_3 = 16
MAX_NAME = 100
# Die Herkunft nennt Quellen; die eingebauten Profile brauchen über 400 Zeichen.
MAX_HERKUNFT = 600


def _modusfehler(name: str, name_en: str, de: str, en: str) -> PixelkornFehler:
    return PixelkornFehler(f"Modus „{name}“: {de}", f"Mode “{name_en}”: {en}")


@dataclass(frozen=True, eq=False)
class Modus:
    """Ein Bildschirmmodus: Auflösung, Form eines Bildschirmpixels und Farben.

    Genau eine Farbangabe: ``palette`` (alle Farben fest, gleichzeitig nutzbar),
    ``farbraum`` (Liste darstellbarer Farben) oder ``bits`` (Farbtiefe je Kanal);
    bei den beiden letzten wählt Pixelkorn ``gleichzeitig`` Farben passend zum Bild.
    ``pixelform`` ist Breite : Höhe eines Bildschirmpixels.
    ``ableitungen``: Tabellen je Kanal (256 Einträge), mit denen die Hardware aus jeder
    gewählten Farbe weitere bildet – etwa die halbe Helligkeit bei Amiga EHB. Nur für
    eingebaute Profile; die gewählten Farben bleiben ``gleichzeitig``.
    ``zellen``: Farbgrenze je Zelle (nur mit ``palette``).
    ``kacheln``: Unterpaletten je Kachel (nur mit ``farbraum`` oder ``bits``).
    ``ham``: Hold-and-Modify mit 6 oder 8 Bitplanes (nur mit ``bits``, gleiche Tiefe je
    Kanal); ``gleichzeitig`` zählt dann die Grundfarben. Nur für eingebaute Profile.
    ``apple_hires``: Apple II Hi-Res (nur mit ``palette`` aus den sechs Anzeigefarben,
    Breite durch 7 teilbar). Nur für eingebaute Profile.
    """

    name: str
    name_en: str
    breite: int
    hoehe: int
    pixelform: tuple[int, int] = (1, 1)
    palette: np.ndarray | None = None
    farbraum: np.ndarray | None = None
    bits: tuple[int, int, int] | None = None
    gleichzeitig: int = 0
    ableitungen: tuple[np.ndarray, ...] = ()
    zellen: Zellen | None = None
    kacheln: Kacheln | None = None
    ham: int = 0
    apple_hires: bool = False

    def __post_init__(self) -> None:
        def fehler(de: str, en: str) -> PixelkornFehler:
            return _modusfehler(self.name, self.name_en, de, en)

        if not (1 <= self.breite <= 4096 and 1 <= self.hoehe <= 4096):
            raise fehler(
                f"Auflösung {self.breite} × {self.hoehe} liegt nicht zwischen 1 und 4096.",
                f"resolution {self.breite} × {self.hoehe} is not between 1 and 4096.",
            )
        if len(self.pixelform) != 2 or not all(1 <= p <= MAX_PIXELFORM for p in self.pixelform):
            raise fehler(
                f"Die Pixelform braucht zwei ganze Zahlen von 1 bis {MAX_PIXELFORM}.",
                f"the pixel shape needs two whole numbers from 1 to {MAX_PIXELFORM}.",
            )
        angaben = [x is not None for x in (self.palette, self.farbraum, self.bits)]
        if sum(angaben) != 1:
            raise fehler(
                "Genau eine Farbangabe nötig: palette, farbraum oder bits.",
                "exactly one colour entry is needed: palette, farbraum or bits.",
            )
        if self.palette is not None:
            _pruefe_palette(self.palette)
            if len(self.palette) > MAX_PALETTENFARBEN:
                raise fehler(
                    f"Die Palette hat {len(self.palette)} Farben, höchstens "
                    f"{MAX_PALETTENFARBEN} gehen.",
                    f"the palette has {len(self.palette)} colours, at most "
                    f"{MAX_PALETTENFARBEN} are allowed.",
                )
            if self.zellen is not None:
                try:
                    zellen_pruefen(self.zellen, len(self.palette), self.breite * self.hoehe)
                except PixelkornFehler as grund:
                    raise fehler(str(grund), grund.englisch) from grund
            if self.kacheln is not None:
                raise fehler(
                    "Kachelregeln gelten nur mit farbraum oder bits.",
                    "tile rules only apply with farbraum or bits.",
                )
            if self.ham:
                raise fehler(
                    "Hold-and-Modify gilt nur mit bits.", "hold-and-modify only applies with bits."
                )
            if self.apple_hires:
                if self.zellen is not None:
                    raise fehler(
                        "Apple II Hi-Res verträgt keine Zellregel.",
                        "Apple II hi-res allows no cell rule.",
                    )
                try:
                    apple_pruefen(self.breite, self.palette)
                except PixelkornFehler as grund:
                    raise fehler(str(grund), grund.englisch) from grund
            return
        if self.apple_hires:
            raise fehler(
                "Apple II Hi-Res gilt nur mit einer festen Palette (palette).",
                "Apple II hi-res only applies with a fixed palette (palette).",
            )
        if self.zellen is not None:
            raise fehler(
                "Zellregeln gelten nur mit einer festen Palette (palette).",
                "cell rules only apply with a fixed palette (palette).",
            )
        if self.farbraum is not None:
            _pruefe_palette(self.farbraum)
            if len(self.farbraum) > MAX_FARBRAUM:
                raise fehler(
                    f"Der Farbraum hat {len(self.farbraum)} Farben, höchstens {MAX_FARBRAUM} "
                    "gehen – größere über bits angeben.",
                    f"the colour space has {len(self.farbraum)} colours, at most "
                    f"{MAX_FARBRAUM} are allowed – give larger ones as bits.",
                )
            # Doppelte Einträge würden Plätze der Palette doppelt belegen.
            _, erste = np.unique(self.farbraum, axis=0, return_index=True)
            object.__setattr__(self, "farbraum", self.farbraum[np.sort(erste)])
        elif len(self.bits) != 3 or not all(1 <= b <= 8 for b in self.bits):
            raise fehler(
                "bits braucht drei ganze Zahlen von 1 bis 8.",
                "bits needs three whole numbers from 1 to 8.",
            )
        if not 1 <= self.gleichzeitig <= MAX_PALETTENFARBEN:
            raise fehler(
                f"gleichzeitig muss zwischen 1 und {MAX_PALETTENFARBEN} liegen.",
                f"gleichzeitig must be between 1 and {MAX_PALETTENFARBEN}.",
            )
        for tabelle in self.ableitungen:
            if not (isinstance(tabelle, np.ndarray) and tabelle.shape == (256,)
                    and tabelle.dtype == np.uint8):  # fmt: skip
                raise fehler(
                    "Eine Ableitung braucht eine Tabelle mit 256 Werten (uint8).",
                    "a derivation needs a table of 256 values (uint8).",
                )
        if self.ham:
            self._ham_pruefen(fehler)
            return
        if self.farbzahl > MAX_PALETTENFARBEN:
            raise fehler(
                f"Mit Ableitungen wären es {self.farbzahl} Farben, höchstens "
                f"{MAX_PALETTENFARBEN} gehen.",
                f"with derivations there would be {self.farbzahl} colours, at most "
                f"{MAX_PALETTENFARBEN} are allowed.",
            )
        if self.kacheln is not None:
            try:
                kacheln_pruefen(
                    self.kacheln, self.gleichzeitig, len(self.ableitungen), self.breite * self.hoehe
                )
            except PixelkornFehler as grund:
                raise fehler(str(grund), grund.englisch) from grund

    def _ham_pruefen(self, fehler: Callable[[str, str], PixelkornFehler]) -> None:
        if self.bits is None or len(set(self.bits)) != 1:
            raise fehler(
                "Hold-and-Modify braucht bits mit gleicher Tiefe je Kanal.",
                "hold-and-modify needs bits with the same depth per channel.",
            )
        if self.ableitungen or self.kacheln is not None:
            raise fehler(
                "Hold-and-Modify verträgt keine Ableitungen und keine Kachelregel.",
                "hold-and-modify allows no derivations and no tile rule.",
            )
        try:
            ham_pruefen_regel(self.ham, self.bits[0], self.gleichzeitig)
        except PixelkornFehler as grund:
            raise fehler(str(grund), grund.englisch) from grund

    def anzeigename(self, sprache: str = "de") -> str:
        return self.name if sprache == "de" else self.name_en

    def regel(self, sprache: str = "de") -> str | None:
        """Die Farbregel des Modus in Worten (Zellen, Kacheln, HAM, Apple II) oder
        ``None``."""
        objekt = self.zellen or self.kacheln
        if objekt is not None:
            return objekt.beschreibung(sprache)
        if self.apple_hires:
            return apple_beschreibung(sprache)
        if self.ham:
            return ham_beschreibung(self.ham, self.gleichzeitig, sprache)
        return None

    @property
    def farbzahl(self) -> int:
        """Wie viele Farben gleichzeitig auf dem Bildschirm stehen können."""
        if self.palette is not None:
            return len(self.palette)
        if self.ham:
            return self.raumgroesse
        return min(self.gleichzeitig, self.raumgroesse) * (1 + len(self.ableitungen))

    @property
    def raumgroesse(self) -> int:
        """Wie viele Farben der Modus überhaupt darstellen kann."""
        if self.palette is not None:
            return len(self.palette)
        if self.farbraum is not None:
            return len(self.farbraum)
        return 1 << sum(self.bits)


@dataclass(frozen=True, eq=False)
class Profil:
    kennung: str
    name: str
    name_en: str
    herkunft: str
    herkunft_en: str
    modi: tuple[Modus, ...]

    def anzeigename(self, sprache: str = "de") -> str:
        return self.name if sprache == "de" else self.name_en

    def modus(self, nummer: int) -> Modus:
        """Modus nach Nummer, gezählt ab 1 wie in der Liste."""
        if not 1 <= nummer <= len(self.modi):
            raise PixelkornFehler(
                f"{self.name} hat die Modi 1 bis {len(self.modi)}, nicht {nummer}.",
                f"{self.name} has the modes 1 to {len(self.modi)}, not {nummer}.",
            )
        return self.modi[nummer - 1]


# --- Formeln ---------------------------------------------------------------


def _stufen(bits: int) -> np.ndarray:
    """Gleichmäßige Stufen eines Kanals mit ``bits`` Bit, auf 0–255 gestreckt."""
    hoechste = (1 << bits) - 1
    return np.round(np.arange(hoechste + 1) * 255 / hoechste).astype(np.uint8)


def _alle_farben(bits: Sequence[int]) -> np.ndarray:
    r, g, b = (_stufen(n) for n in bits)
    gitter = np.stack(np.meshgrid(r, g, b, indexing="ij"), axis=-1)
    return gitter.reshape(-1, 3)


def apple_farben() -> np.ndarray:
    """Die sechs Hi-Res-Farben des Apple II: schwarz, violett, grün, blau, orange, weiß.

    Werte aus Apples IIgs Technical Note #63, Tabelle 1 (Purple $D2D, Light Green $1D0,
    Medium Blue $22F, Orange $F60). Es sind die Lo-Res-Farben 3, 12, 6 und 9: Ein
    Hi-Res-Punkt ist so breit wie zwei der vier Bits eines Lo-Res-Musters und erzeugt
    dasselbe Signal. 4 Bit je Kanal, ×17 auf 0–255 gestreckt.
    """
    werte = (0x000, 0xD2D, 0x1D0, 0x22F, 0xF60, 0xFFF)
    return np.array([[(w >> s & 0xF) * 17 for s in (8, 4, 0)] for w in werte], np.uint8)


ATARI_SAETTIGUNG = 0.15


def atari_farben(saettigung: float = ATARI_SAETTIGUNG) -> np.ndarray:
    """128 Farben des Atari 2600 (NTSC) als Näherung, Reihenfolge Farbton · 8 + Helligkeit.

    Nach dem Stella Programmer's Guide: Farbton 0 hat keine Farbe, 1 liegt in Phase mit
    dem Farbburst, 2 bis 15 verschieben die Phase gleichmäßig bis fast 360° (hier je
    24°). Eine verzögerte Phase dreht den Farbwinkel in der UV-Ebene zurück; der Burst
    liegt bei 180°. Helligkeit in 8 gleichen Stufen von schwarz bis weiß, Sättigung
    geschätzt – beides ist nicht gemessen. YUV → RGB nach BT.601.
    """
    farben = []
    for ton in range(16):
        winkel = np.radians(180 - (ton - 1) * 24)
        u, v = (
            (0.0, 0.0) if ton == 0 else (saettigung * np.cos(winkel), saettigung * np.sin(winkel))
        )
        for hell in range(8):
            y = hell / 7
            farben.append((y + 1.140 * v, y - 0.395 * u - 0.581 * v, y + 2.032 * u))
    return np.clip(np.rint(np.array(farben) * 255), 0, 255).astype(np.uint8)


def rgbi_farben(braun: bool = True) -> np.ndarray:
    """Die 16 RGBI-Farben: Grundbit 2/3, Intensität 1/3 der vollen Helligkeit.

    ``braun``: Farbe 6 mit halbem Grün, wie sie der IBM-5153-Monitor zeigt.
    """
    farben = []
    for nummer in range(16):
        hell = 0x55 * (nummer >> 3)
        r, g, b = ((nummer >> s) & 1 for s in (2, 1, 0))
        farbe = [0xAA * r + hell, 0xAA * g + hell, 0xAA * b + hell]
        if braun and nummer == 6:
            farbe[1] = 0x55
        farben.append(farbe)
    return np.array(farben, np.uint8)


def ega_farben() -> np.ndarray:
    """Die 64 EGA-Farben rgbRGB: Großbuchstaben 2/3, Kleinbuchstaben 1/3."""
    farben = []
    for nummer in range(64):
        kanal = [
            0xAA * ((nummer >> gross) & 1) + 0x55 * ((nummer >> klein) & 1)
            for gross, klein in ((2, 5), (1, 4), (0, 3))
        ]
        farben.append(kanal)
    return np.array(farben, np.uint8)


# Pepto, „Calculating the color palette of the VIC II“ (Colodore, v1 Feb. 2017):
# Helligkeitsstufen 0–32 (häufigste VIC-II-Revision) und Farbwinkel in 16 Sektoren.
_VIC_STUFEN = (0, 32, 10, 20, 12, 16, 8, 24, 12, 8, 16, 10, 15, 24, 15, 20)
_VIC_WINKEL = (0, 0, 4, 12, 2, 10, 15, 7, 5, 6, 4, 0, 0, 10, 15, 0)


def colodore_farben(helligkeit: float = 50, kontrast: float = 100, saettigung: float = 50):
    """Die 16 Farben des C64 nach Peptos Colodore-Modell, Vorgaben wie dort.

    YUV mit dem Abgleich des Commodore-1084S, Umrechnung nach RGB, Gamma PAL 2,8 → sRGB 2,2.
    Werte außerhalb 0–255 werden vor dem Gamma begrenzt (Weiß liegt schon mit den Vorgaben darüber).
    """
    sektor = 360 / 16
    schirm = 1 / 5
    farben = []
    for stufe, winkel in zip(_VIC_STUFEN, _VIC_WINKEL, strict=True):
        u = v = 0.0
        if winkel:
            grad = math.radians(sektor / 2 + winkel * sektor)
            u = math.cos(grad) * saettigung * (1 - schirm)
            v = math.sin(grad) * saettigung * (1 - schirm)
        y = 8 * stufe + helligkeit - 50
        faktor = kontrast / 100 + schirm
        y, u, v = y * faktor, u * faktor, v * faktor
        rgb = (y + 1.140 * v, y - 0.396 * u - 0.581 * v, y + 2.029 * u)
        kanal = []
        for wert in rgb:
            wert = min(max(wert, 0.0), 255.0)
            wert = 255 ** (1 - 2.8) * wert**2.8
            kanal.append(round(255 ** (1 - 1 / 2.2) * wert ** (1 / 2.2)))
        farben.append(kanal)
    return np.array(farben, np.uint8)


def pepto_2001_farben() -> np.ndarray:
    """Peptos ältere C64-Palette von 2001, so wie er sie selbst veröffentlicht."""
    hexwerte = (
        "000000 FFFFFF 68372B 70A4B2 6F3D86 588D43 352879 B8C76F "
        "6F4F25 433900 9A6759 444444 6C6C6C 9AD284 6C5EB5 959595"
    )
    return np.array(
        [[int(h[i : i + 2], 16) for i in (0, 2, 4)] for h in hexwerte.split()], np.uint8
    )


# TI, TMS9918A/TMS9928A/TMS9929A Data Manual (Nov. 1982), Tabelle 2-3: Y, R-Y, B-Y der
# Farben 1–15 als Anteil des Weiß-Schwarz-Hubs; Nullpunkt der Farbdifferenzen 0,47.
_TMS_TABELLE = (
    (0.00, 0.47, 0.47),
    (0.53, 0.07, 0.20),
    (0.67, 0.17, 0.27),
    (0.40, 0.40, 1.00),
    (0.53, 0.43, 0.93),
    (0.47, 0.83, 0.30),
    (0.73, 0.00, 0.70),
    (0.53, 0.93, 0.27),
    (0.67, 0.93, 0.27),
    (0.73, 0.57, 0.07),
    (0.80, 0.57, 0.17),
    (0.47, 0.13, 0.23),
    (0.53, 0.73, 0.67),
    (0.80, 0.47, 0.47),
    (1.00, 0.47, 0.47),
)


def tms9918a_farben() -> np.ndarray:
    """Die 15 Farben des TMS9918A (ohne „transparent“) aus Tabelle 2-3 des Datenblatts.

    R und B folgen aus den Farbdifferenzen, G aus Y = 0,299 R + 0,587 G + 0,114 B.
    """
    farben = []
    for y, r_y, b_y in _TMS_TABELLE:
        r = y + r_y - 0.47
        b = y + b_y - 0.47
        g = (y - 0.299 * r - 0.114 * b) / 0.587
        farben.append([round(min(max(k, 0.0), 1.0) * 255) for k in (r, g, b)])
    return np.array(farben, np.uint8)


# lidnariq (NESdev, „NTSC video“): Spannung des 2C02 an 75 Ω in Volt, je Helligkeitszeile.
_NES_TIEF = (0.228, 0.312, 0.552, 0.880)
_NES_HOCH = (0.616, 0.840, 1.100, 1.100)
_NES_SCHWARZ, _NES_WEISS = 0.312, 1.100


def nes_farben() -> np.ndarray:
    """Die 64 Palettenplätze des NES (2C02, NTSC) aus den gemessenen Spannungen.

    Farbtöne 1–12 sind Rechteckwellen zwischen tiefem und hohem Pegel; ihre Grundwelle
    (Faktor 4/π) gibt die Farbsättigung, Ton 8 liegt auf dem Farbburst (−U). Normiert
    zwischen Austastpegel und $20, YUV nach SMPTE 170M; Farbbetonung und
    Phasenverzerrung nicht nachgebildet. Kanäle außerhalb 0–1 werden begrenzt, so wird
    $0D (unter dem Austastpegel) Schwarz.
    """
    hub = _NES_WEISS - _NES_SCHWARZ
    farben = []
    for zeile in range(4):
        tief, hoch = _NES_TIEF[zeile], _NES_HOCH[zeile]
        for ton in range(16):
            u = v = 0.0
            if ton == 0:
                y = hoch
            elif ton == 13:
                y = tief
            elif ton >= 14:
                y = _NES_SCHWARZ
            else:
                y = (tief + hoch) / 2
                staerke = 4 / math.pi * (hoch - tief) / 2 / hub
                grad = math.radians(30 * ton - 60)
                u, v = staerke * math.cos(grad), staerke * math.sin(grad)
            y = (y - _NES_SCHWARZ) / hub
            rgb = (y + 1.139883 * v, y - 0.394642 * u - 0.580622 * v, y + 2.032062 * u)
            farben.append([round(min(max(k, 0.0), 1.0) * 255) for k in rgb])
    return np.array(farben, np.uint8)


# TmEE, „MD VDP color levels“ (Spritesmind, 20.10.2015): gemessene Stufen je Kanal.
MEGA_DRIVE_STUFEN = (0, 52, 87, 116, 144, 172, 206, 255)
MEGA_DRIVE_SCHATTEN = (0, 29, 52, 70, 87, 101, 116, 130)
MEGA_DRIVE_LICHT = (130, 144, 158, 172, 187, 206, 228, 255)


def _stufentabelle(von: Sequence[int], nach: Sequence[int]) -> np.ndarray:
    """Tabelle 0–255: jeder Wert rastet auf die nächste Stufe in ``von`` und wird zur
    Stufe gleichen Rangs in ``nach``."""
    von_ = np.asarray(von, np.int64)
    rang = np.abs(np.arange(256)[:, None] - von_[None, :]).argmin(1)
    return np.asarray(nach, np.uint8)[rang]


def ehb_tabelle() -> np.ndarray:
    """Amiga Extra Half-Brite: jeder 4-Bit-Kanal halbiert und abgerundet."""
    stufen = _stufen(4)
    return _stufentabelle(stufen, stufen[np.arange(16) // 2])


def stufen_farben(stufen: Sequence[int]) -> np.ndarray:
    """Alle Mischungen aus gleichen Stufen je Kanal (z. B. 3 Stufen → 27 Farben)."""
    werte = np.asarray(stufen, np.uint8)
    gitter = np.stack(np.meshgrid(werte, werte, werte, indexing="ij"), axis=-1)
    return gitter.reshape(-1, 3)


def pixelform_4_3(breite: int, hoehe: int) -> tuple[int, int]:
    """Pixelform, wenn ``breite × hoehe`` eine 4:3-Bildfläche füllt; kleinste
    ganzzahlige Näherung bis 16."""
    ziel = (4 / 3) / (breite / hoehe)
    paare = [(a, b) for b in range(1, _MAX_FORM_4_3 + 1) for a in range(1, _MAX_FORM_4_3 + 1)]
    return min(paare, key=lambda p: (round(abs(p[0] / p[1] / ziel - 1), 3), p[0] + p[1]))


def _fest(
    name: str, name_en: str, breite: int, hoehe: int, farben, form=None, zellen=None
) -> Modus:
    return Modus(
        name,
        name_en,
        breite,
        hoehe,
        form or pixelform_4_3(breite, hoehe),
        np.asarray(farben),
        zellen=zellen,
    )


def _auswahl(
    name: str,
    name_en: str,
    breite: int,
    hoehe: int,
    n: int,
    *,
    raum=None,
    bits=None,
    form=None,
    kacheln=None,
    ableitungen=(),
) -> Modus:
    return Modus(
        name,
        name_en,
        breite,
        hoehe,
        form or pixelform_4_3(breite, hoehe),
        farbraum=None if raum is None else np.asarray(raum, np.uint8),
        bits=bits,
        gleichzeitig=n,
        ableitungen=ableitungen,
        kacheln=kacheln,
    )


def _cga_modi(rgbi: np.ndarray) -> list[Modus]:
    modi = []
    for name, name_en, nummern in (
        ("Palette 0", "palette 0", (2, 4, 6)),
        ("Palette 1", "palette 1", (3, 5, 7)),
        ("Modus 5", "mode 5", (3, 4, 7)),
    ):
        for hell, hell_en, plus in (("dunkel", "dark", 0), ("hell", "bright", 8)):
            farben = [rgbi[0], *(rgbi[n + plus] for n in nummern)]
            modi.append(
                _fest(
                    f"320 × 200, {name} {hell}, 4 Farben",
                    f"320 × 200, {name_en} {hell_en}, 4 colours",
                    320,
                    200,
                    farben,
                )
            )
    modi.append(_fest("640 × 200, 2 Farben", "640 × 200, 2 colours", 640, 200, rgbi[[0, 15]]))
    return modi


def _eingebaute_profile() -> tuple[Profil, ...]:
    rgbi = rgbi_farben()
    schwarzweiss = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    rgbi_herkunft = (
        "RGBI nach Formel: Grundbit 2/3, Intensität 1/3, Farbe 6 Braun mit halbem Grün – "
        "die Umsetzung aus IBMs Standard-Palettenregistern von EGA und VGA; einzelne "
        "Monitore weichen davon ab.",
        "RGBI by formula: base bit 2/3, intensity 1/3, colour 6 brown with half green – "
        "the mapping from IBM's default EGA and VGA palette registers; single monitors "
        "deviate from it.",
    )

    def bits_modi(bits, liste, form=None, kacheln=None, vor=("", "")):
        return tuple(
            _auswahl(
                f"{vor[0]}{b} × {h}, {n} aus {1 << sum(bits)} Farben",
                f"{vor[1]}{b} × {h}, {n} of {1 << sum(bits)} colours",
                b,
                h,
                n,
                bits=bits,
                form=form,
                kacheln=kacheln,
            )
            for b, h, n in liste
        )

    def bits_profil(kennung, name, bits, liste, de, en, form=None, extra=(), kacheln=None):
        modi = bits_modi(bits, liste, form, kacheln)
        return Profil(kennung, name, name, de, en, modi + tuple(extra))

    def raum_profil(kennung, name, raum, liste, de, en, extra=(), kacheln=None):
        verschieden = len(np.unique(raum, axis=0))
        modi = tuple(
            _auswahl(
                f"{b} × {h}, {n} aus {verschieden} Farben",
                f"{b} × {h}, {n} of {verschieden} colours",
                b,
                h,
                n,
                raum=raum,
                kacheln=kacheln,
            )
            for b, h, n in liste
        )
        return Profil(kennung, name, name, de, en, modi + tuple(extra))

    ehb = tuple(
        Modus(
            f"{b} × {h}, 32 aus 4096 Farben, EHB",
            f"{b} × {h}, 32 of 4096 colours, EHB",
            b,
            h,
            pixelform_4_3(b, h),
            bits=(4, 4, 4),
            gleichzeitig=32,
            ableitungen=(ehb_tabelle(),),
        )
        for b, h in ((320, 256), (320, 200))
    )

    def ham_modi(ham, bits, aufloesungen):
        grund = 1 << ham_daten_bits(ham)
        return tuple(
            Modus(
                f"{b} × {h}, HAM{ham}, {grund} Grundfarben",
                f"{b} × {h}, HAM{ham}, {grund} base colours",
                b,
                h,
                pixelform_4_3(b, h),
                bits=(bits,) * 3,
                gleichzeitig=grund,
                ham=ham,
            )
            for b, h in aufloesungen
        )

    md_raum = stufen_farben(MEGA_DRIVE_STUFEN)
    schatten_licht = (
        _stufentabelle(MEGA_DRIVE_STUFEN, MEGA_DRIVE_SCHATTEN),
        _stufentabelle(MEGA_DRIVE_STUFEN, MEGA_DRIVE_LICHT),
    )
    md_kacheln = Kacheln(8, 8, 4, 16, 1)
    md_sh = tuple(
        _auswahl(
            f"{b} × {h}, 61 aus 512 Farben, Shadow/Highlight",
            f"{b} × {h}, 61 of 512 colours, shadow/highlight",
            b,
            h,
            61,
            raum=md_raum,
            ableitungen=schatten_licht,
            kacheln=md_kacheln,
        )
        for b, h in ((320, 224), (320, 240), (256, 224))
    )

    lcd_de = " Pixel des LCD als quadratisch angenommen."
    lcd_en = " LCD pixels assumed square."
    kachel_de = " Farbgrenzen je Kachel bildet Pixelkorn noch nicht nach."
    kachel_en = " Pixelkorn does not yet model colour limits per tile."
    colodore = colodore_farben()
    pepto = pepto_2001_farben()
    tms = tms9918a_farben()

    stufen_de = "{} Bit je Kanal, gleichmäßige Stufen."
    stufen_en = "{} bits per channel, even steps."
    return (
        Profil("cga", "IBM CGA", "IBM CGA", *rgbi_herkunft, tuple(_cga_modi(rgbi))),
        Profil(
            "tandy",
            "IBM PCjr / Tandy 1000",
            "IBM PCjr / Tandy 1000",
            *rgbi_herkunft,
            (
                _fest("160 × 200, 16 Farben", "160 × 200, 16 colours", 160, 200, rgbi),
                _fest("320 × 200, 16 Farben", "320 × 200, 16 colours", 320, 200, rgbi),
                _auswahl(
                    "640 × 200, 4 aus 16 Farben",
                    "640 × 200, 4 of 16 colours",
                    640,
                    200,
                    4,
                    raum=rgbi,
                ),
            ),
        ),
        Profil(
            "ega",
            "IBM EGA",
            "IBM EGA",
            "RGBI wie CGA (200 Zeilen); 64 Farben rgbRGB: Grundbit 2/3, Zusatzbit 1/3.",
            "RGBI as CGA (200 lines); 64 colours rgbRGB: primary bit 2/3, secondary bit 1/3.",
            (
                _fest("320 × 200, 16 Farben", "320 × 200, 16 colours", 320, 200, rgbi),
                _fest("640 × 200, 16 Farben", "640 × 200, 16 colours", 640, 200, rgbi),
                _auswahl(
                    "640 × 350, 16 aus 64 Farben",
                    "640 × 350, 16 of 64 colours",
                    640,
                    350,
                    16,
                    raum=ega_farben(),
                ),
            ),
        ),
        bits_profil(
            "vga",
            "IBM VGA",
            (6, 6, 6),
            ((320, 200, 256), (640, 480, 16)),
            stufen_de.format(6),
            stufen_en.format(6),
        ),
        bits_profil(
            "atari-st",
            "Atari ST",
            (3, 3, 3),
            ((320, 200, 16), (640, 200, 4)),
            stufen_de.format(3),
            stufen_en.format(3),
        ),
        Profil(
            "atari-st-mono",
            "Atari ST (SM124)",
            "Atari ST (SM124)",
            "Monochrom, Schwarz und Weiß.",
            "Monochrome, black and white.",
            (_fest("640 × 400, Schwarz/Weiß", "640 × 400, black/white", 640, 400, schwarzweiss),),
        ),
        bits_profil(
            "atari-ste",
            "Atari STE",
            (4, 4, 4),
            ((320, 200, 16), (640, 200, 4)),
            stufen_de.format(4),
            stufen_en.format(4),
        ),
        bits_profil(
            "amiga-ocs",
            "Amiga OCS/ECS",
            (4, 4, 4),
            ((320, 256, 32), (320, 200, 32), (640, 256, 16), (640, 200, 16)),
            stufen_de.format(4) + " 256 Zeilen PAL, 200 Zeilen NTSC. Amiga Hardware "
            "Reference Manual: Extra Half-Brite mit 32 freien Farben und denselben mit halber "
            "Helligkeit, je Kanal abgerundet; HAM6 mit 16 Grundfarben, sonst ändert ein Pixel "
            "einen Kanal der Farbe links von ihm. Beides nur in Lowres; jede HAM-Zeile "
            "beginnt mit Farbe 0.",
            stufen_en.format(4) + " 256 lines PAL, 200 lines NTSC. Amiga Hardware Reference "
            "Manual: Extra Half-Brite with 32 free colours and the same at half brightness, "
            "rounded down per channel; HAM6 with 16 base colours, otherwise a pixel changes "
            "one channel of the colour to its left. Both lowres only; every HAM line starts "
            "with colour 0.",
            extra=ehb + ham_modi(6, 4, ((320, 256), (320, 200))),
        ),
        bits_profil(
            "amiga-aga",
            "Amiga AGA",
            (8, 8, 8),
            tuple((b, h, 256) for b in (320, 640, 1280) for h in (256, 200)),
            stufen_de.format(8) + " 256 Zeilen PAL, 200 Zeilen NTSC. Commodore Lisa Display "
            "Controller Specification (391227-01): 256 Farbregister mit 8 Bit je Kanal, 256 "
            "Farben in allen Auflösungen, SuperHires 1280 Pixel breit; HAM8 mit 6 Bitplanes "
            "Farbe und 2 Steuerung in allen Auflösungen: 64 Grundfarben, eine Änderung setzt "
            "die oberen 6 Bit eines Kanals.",
            stufen_en.format(8) + " 256 lines PAL, 200 lines NTSC. Commodore Lisa Display "
            "Controller Specification (391227-01): 256 colour registers with 8 bits per "
            "channel, 256 colours in all resolutions, SuperHires 1280 pixels wide; HAM8 with "
            "6 bitplanes colour and 2 control in all resolutions: 64 base colours, a change "
            "sets the upper 6 bits of a channel.",
            extra=ham_modi(8, 8, tuple((b, h) for b in (320, 640, 1280) for h in (256, 200))),
        ),
        Profil(
            "cpc",
            "Amstrad CPC",
            "Amstrad CPC",
            "27 Farben aus drei Stufen je Kanal (0, halb, voll).",
            "27 colours from three steps per channel (0, half, full).",
            tuple(
                _auswahl(
                    f"Modus {m}, {b} × 200, {n} aus 27 Farben",
                    f"mode {m}, {b} × 200, {n} of 27 colours",
                    b,
                    200,
                    n,
                    raum=stufen_farben((0, 128, 255)),
                )
                for m, b, n in ((0, 160, 16), (1, 320, 4), (2, 640, 2))
            ),
        ),
        Profil(
            "bbc",
            "BBC Micro",
            "BBC Micro",
            "8 Farben aus 1 Bit je Kanal; Blinkfarben nicht nachgebildet. Die Modi mit "
            "Standardfarben nutzen die Palette nach dem Einschalten (Mode 0 Schwarz und Weiß, "
            "Mode 1 Schwarz, Rot, Gelb, Weiß); nur so passt ein Bildschirmabzug ohne VDU 19.",
            "8 colours from 1 bit per channel; flashing colours not modelled. The modes with "
            "default colours use the palette after power-on (mode 0 black and white, mode 1 "
            "black, red, yellow, white); only then does a screen dump fit without VDU 19.",
            tuple(
                _auswahl(
                    f"Mode {m}, {b} × 256, {n} aus 8 Farben",
                    f"mode {m}, {b} × 256, {n} of 8 colours",
                    b,
                    256,
                    n,
                    bits=(1, 1, 1),
                )
                for m, b, n in ((0, 640, 2), (1, 320, 4), (2, 160, 8))
            )
            + tuple(
                _fest(
                    f"Mode {m}, {b} × 256, Standardfarben",
                    f"mode {m}, {b} × 256, default colours",
                    b,
                    256,
                    np.array(
                        [[(c & 1) * 255, (c >> 1 & 1) * 255, (c >> 2 & 1) * 255] for c in farben],
                        np.uint8,
                    ),
                )
                for m, b, farben in ((0, 640, (0, 7)), (1, 320, (0, 1, 3, 7)))
            ),
        ),
        bits_profil(
            "pc-98",
            "NEC PC-98",
            (4, 4, 4),
            ((640, 400, 16),),
            stufen_de.format(4),
            stufen_en.format(4),
        ),
        Profil(
            "lynx",
            "Atari Lynx",
            "Atari Lynx",
            stufen_de.format(4) + " 16 Farben im ganzen Bild (die Hardware erlaubt 16 je "
            "Zeile); Pixel des LCD als quadratisch angenommen.",
            stufen_en.format(4) + " 16 colours in the whole image (the hardware allows 16 "
            "per line); LCD pixels assumed square.",
            (
                _auswahl(
                    "160 × 102, 16 aus 4096 Farben",
                    "160 × 102, 16 of 4096 colours",
                    160,
                    102,
                    16,
                    bits=(4, 4, 4),
                    form=(1, 1),
                ),
            ),
        ),
        Profil(
            "hercules",
            "Hercules",
            "Hercules",
            "Monochrom, Schwarz und Weiß.",
            "Monochrome, black and white.",
            (_fest("720 × 348, Schwarz/Weiß", "720 × 348, black/white", 720, 348, schwarzweiss),),
        ),
        Profil(
            "mac",
            "Apple Macintosh (1 Bit)",
            "Apple Macintosh (1 bit)",
            "Schwarz und Weiß, quadratische Pixel.",
            "Black and white, square pixels.",
            (
                _fest(
                    "512 × 342, Schwarz/Weiß",
                    "512 × 342, black/white",
                    512,
                    342,
                    schwarzweiss,
                    form=(1, 1),
                ),
            ),
        ),
        Profil(
            "c64",
            "Commodore 64",
            "Commodore 64",
            "16 feste Farben nach Peptos Colodore-Modell (Vorgaben Helligkeit 50, Kontrast "
            "100, Sättigung 50; Gamma PAL 2,8 → sRGB 2,2); zum Vergleich Peptos ältere "
            "Palette von 2001. Hi-Res: 2 Farben je 8 × 8 Pixel; Multicolor: 3 je 4 × 8 und "
            "eine gemeinsame Hintergrundfarbe (Programmer's Reference Guide, S. 121–128).",
            "16 fixed colours from Pepto's Colodore model (defaults brightness 50, contrast "
            "100, saturation 50; gamma PAL 2.8 → sRGB 2.2); for comparison Pepto's older "
            "palette from 2001. Hi-res: 2 colours per 8 × 8 pixels; multicolour: 3 per 4 × 8 "
            "and one shared background colour (Programmer's Reference Guide, pp. 121–128).",
            tuple(
                _fest(
                    f"{art} {b} × 200, {name}",
                    f"{art_en} {b} × 200, {name}",
                    b,
                    200,
                    farben,
                    zellen=zellen,
                )
                for name, farben in (("Colodore", colodore), ("Pepto 2001", pepto))
                for art, art_en, b, zellen in (
                    ("Hi-Res", "hi-res", 320, Zellen(8, 8, 2)),
                    ("Multicolor", "multicolour", 160, Zellen(4, 8, 4, gemeinsam=1)),
                )
            ),  # fmt: skip
        ),
        Profil(
            "tms9918a",
            "TMS9918A (MSX1, TI-99/4A, ColecoVision)",
            "TMS9918A (MSX1, TI-99/4A, ColecoVision)",
            "15 feste Farben aus Tabelle 2-3 des TI-Datenblatts (Nov. 1982): R und B aus den "
            "Farbdifferenzen um 0,47, G aus Y; Hellrot über Weiß begrenzt. Der Textmodus hat "
            "denselben Pixeltakt, nur breitere Ränder. Graphics II: 2 Farben je 8 Pixel einer "
            "Zeile (Abschnitt 2.4.2).",
            "15 fixed colours from table 2-3 of the TI data manual (Nov. 1982): R and B from "
            "the colour differences around 0.47, G from Y; light red clipped at white. Text "
            "mode has the same pixel clock, only wider borders. Graphics II: 2 colours per 8 "
            "pixels of a line (section 2.4.2).",
            (
                _fest(
                    "Graphics II 256 × 192, 15 Farben",
                    "graphics II 256 × 192, 15 colours",
                    256,
                    192,
                    tms,
                    zellen=Zellen(8, 1, 2),
                ),
                _auswahl(
                    "Text 240 × 192, 2 aus 15 Farben",
                    "text 240 × 192, 2 of 15 colours",
                    240,
                    192,
                    2,
                    raum=tms,
                    form=(1, 1),
                ),
                _fest(
                    "Multicolor 64 × 48, 15 Farben", "multicolour 64 × 48, 15 colours", 64, 48, tms
                ),
            ),
        ),
        raum_profil(
            "nes",
            "Nintendo NES",
            nes_farben(),
            ((256, 240, 13), (256, 224, 13)),
            "Palette des 2C02 (NTSC) aus den Spannungen von lidnariq (NESdev „NTSC video“), "
            "Farbtöne als Rechteckwelle, normiert zwischen Austastpegel und $20, YUV nach "
            "SMPTE 170M; ohne Farbbetonung und Phasenverzerrung. Hintergrund: Jeder Bereich "
            "von 16 × 16 Pixeln wählt eine von 4 Unterpaletten mit je 3 Farben, dazu die "
            "gemeinsame Hintergrundfarbe – 13 Farben (NESdev „PPU attribute tables“, „PPU "
            "palettes“). Die 12 Farben der Sprites sind nicht nachgebildet; 224 Zeilen ohne "
            "den Rand, den NTSC-Fernseher oft abschneiden.",
            "2C02 palette (NTSC) from lidnariq's voltages (NESdev “NTSC video”), hues as "
            "square waves, normalised between blanking level and $20, YUV per SMPTE 170M; "
            "without emphasis and phase distortion. Background: each area of 16 × 16 pixels "
            "picks one of 4 subpalettes of 3 colours each, plus the shared backdrop colour – "
            "13 colours (NESdev “PPU attribute tables”, “PPU palettes”). The 12 sprite "
            "colours are not modelled; 224 lines without the border NTSC TVs often cut off.",
            kacheln=Kacheln(16, 16, 4, 4, 1),
        ),
        bits_profil(
            "master-system",
            "Sega Master System",
            (2, 2, 2),
            ((256, 192, 32),),
            stufen_de.format(2) + " Jede Kachel von 8 × 8 Pixeln wählt eine von zwei Paletten "
            "mit je 16 Farben (SMS Power „Tilemap“, %00BBGGRR); dass Farbe 0 im Hintergrund "
            "sichtbar bleibt, ist abgeleitet.",
            stufen_en.format(2) + " Each tile of 8 × 8 pixels picks one of two palettes of 16 "
            "colours each (SMS Power “Tilemap”, %00BBGGRR); that colour 0 stays visible in "
            "the background is inferred.",
            kacheln=Kacheln(8, 8, 2, 16),
        ),
        bits_profil(
            "game-gear",
            "Sega Game Gear",
            (4, 4, 4),
            ((160, 144, 32),),
            stufen_de.format(4) + " Jede Kachel von 8 × 8 Pixeln wählt eine von zwei Paletten "
            "mit je 16 Farben, wie beim Master System." + lcd_de,
            stufen_en.format(4) + " Each tile of 8 × 8 pixels picks one of two palettes of 16 "
            "colours each, as on the Master System." + lcd_en,
            form=(1, 1),
            kacheln=Kacheln(8, 8, 2, 16),
        ),
        raum_profil(
            "mega-drive",
            "Sega Mega Drive",
            md_raum,
            ((320, 224, 61), (320, 240, 61), (256, 224, 61)),
            "Stufen je Kanal gemessen von TmEE (Spritesmind „MD VDP color levels“, 2015): "
            "0 52 87 116 144 172 206 255. Jede Kachel von 8 × 8 Pixeln wählt eine von 4 "
            "Paletten mit 15 Farben, dazu die gemeinsame Hintergrundfarbe – 61 Farben "
            "(rasterscroll „Mega Drive VDP“); 240 Zeilen PAL, 256 breit im H32-Modus (Sega "
            "Retro). Shadow/Highlight: jede Farbe zusätzlich abgedunkelt (0 29 52 70 87 101 "
            "116 130) und aufgehellt (130 144 158 172 187 206 228 255), ebenfalls nach TmEE; "
            "eine Kachel zeigt nur die Stufen ihrer eigenen Palette.",
            "Steps per channel measured by TmEE (Spritesmind “MD VDP color levels”, 2015): "
            "0 52 87 116 144 172 206 255. Each tile of 8 × 8 pixels picks one of 4 palettes "
            "of 15 colours, plus the shared backdrop colour – 61 colours (rasterscroll “Mega "
            "Drive VDP”); 240 lines PAL, 256 wide in H32 mode (Sega Retro). "
            "Shadow/highlight: every colour also darkened (0 29 52 70 87 101 116 130) and "
            "brightened (130 144 158 172 187 206 228 255), also after TmEE; a tile shows only "
            "the steps of its own palette.",
            extra=md_sh,
            kacheln=md_kacheln,
        ),
        Profil(
            "snes",
            "Super Nintendo",
            "Super Nintendo",
            stufen_de.format(5) + " 256 Farben: Modus 3, jede Kachel frei aus dem CGRAM. "
            "Modus 1 (Ebene 1): jede Kachel von 8 × 8 Pixeln wählt eine von 8 Paletten mit 15 "
            "Farben, dazu die gemeinsame Hintergrundfarbe – 121 Farben (fullsnes). 224 Zeilen "
            "NTSC, 239 Zeilen PAL.",
            stufen_en.format(5) + " 256 colours: mode 3, every tile free from CGRAM. Mode 1 "
            "(layer 1): each tile of 8 × 8 pixels picks one of 8 palettes of 15 colours, plus "
            "the shared backdrop colour – 121 colours (fullsnes). 224 lines NTSC, 239 lines "
            "PAL.",
            bits_modi((5, 5, 5), ((256, 224, 256), (256, 239, 256)))
            + bits_modi(
                (5, 5, 5),
                ((256, 224, 121), (256, 239, 121)),
                kacheln=Kacheln(8, 8, 8, 16, 1),
                vor=("Modus 1, ", "mode 1, "),
            ),
        ),
        bits_profil(
            "game-boy-color",
            "Game Boy Color",
            (5, 5, 5),
            ((160, 144, 32),),
            stufen_de.format(5) + " Hintergrund: Jede Kachel von 8 × 8 Pixeln wählt eine von 8 "
            "Paletten mit je 4 Farben – 32 Farben (Pan Docs „Palettes“, „VRAM Tile Maps“); "
            "dass Farbe 0 sichtbar bleibt, ist abgeleitet. Die Sprite-Paletten sind nicht "
            "nachgebildet; ohne Farbkorrektur des Bildschirms." + lcd_de,
            stufen_en.format(5) + " Background: each tile of 8 × 8 pixels picks one of 8 "
            "palettes of 4 colours each – 32 colours (Pan Docs “Palettes”, “VRAM Tile Maps”); "
            "that colour 0 stays visible is inferred. The sprite palettes are not modelled; "
            "without the screen's colour correction." + lcd_en,
            form=(1, 1),
            kacheln=Kacheln(8, 8, 8, 4),
        ),
        Profil(
            "game-boy-advance",
            "Game Boy Advance",
            "Game Boy Advance",
            stufen_de.format(5) + " Modus 4 mit 256 Farben. Kachelmodus mit 4 Bit: jede Kachel "
            "von 8 × 8 Pixeln wählt eine von 16 Paletten mit 15 Farben, dazu die gemeinsame "
            "Hintergrundfarbe – 241 Farben (GBATEK). Ohne Farbkorrektur des Bildschirms." + lcd_de,
            stufen_en.format(5) + " Mode 4 with 256 colours. 4-bit tile mode: each tile of "
            "8 × 8 pixels picks one of 16 palettes of 15 colours, plus the shared backdrop "
            "colour – 241 colours (GBATEK). Without the screen's colour correction." + lcd_en,
            bits_modi((5, 5, 5), ((240, 160, 256),), form=(1, 1))
            + bits_modi(
                (5, 5, 5),
                ((240, 160, 241),),
                form=(1, 1),
                kacheln=Kacheln(8, 8, 16, 16, 1),
                vor=("Kacheln 4 Bit, ", "4-bit tiles, "),
            ),
        ),
        Profil(
            "apple-ii",
            "Apple II",
            "Apple II",
            "Hi-Res nach dem Apple II Reference Manual (1979): 280 × 192 Punkte, je 7 Punkte "
            "teilen sich mit Bit 7 eine Farbgruppe, benachbarte Punkte sind weiß. Farben aus "
            "Apples IIgs Technical Note #63. Farbsäume an Bytegrenzen sind nicht nachgebildet. "
            "Pixelform 6 : 7 aus dem Punkttakt von 7,16 MHz.",
            "Hi-res after the Apple II Reference Manual (1979): 280 × 192 dots, every 7 dots "
            "share a colour group via bit 7, adjacent dots are white. Colours from Apple's "
            "IIgs Technical Note #63. Colour fringes at byte borders are not modelled. Pixel "
            "shape 6 : 7 from the 7.16 MHz dot clock.",
            (
                Modus(
                    "280 × 192, Hi-Res",
                    "280 × 192, hi-res",
                    280,
                    192,
                    (6, 7),
                    apple_farben(),
                    apple_hires=True,
                ),
            ),
        ),
        Profil(
            "atari-2600",
            "Atari 2600 (NTSC)",
            "Atari 2600 (NTSC)",
            "Näherung: Playfield mit 40 Punkten je Zeile und 2 Farben je Zeile aus 128 "
            "(Stella Programmer's Guide). Farbtöne gleichmäßig um den Farbkreis, Farbton 1 in "
            "Phase mit dem Burst; Helligkeit und Sättigung sind nicht gemessen, sondern "
            "gleichmäßig geschätzt. Ohne Sprites, ohne PAL und SECAM. Pixelform 48 : 7 aus "
            "4 Farbtakten je Punkt.",
            "Approximation: playfield with 40 dots per line and 2 colours per line out of 128 "
            "(Stella Programmer's Guide). Hues spread evenly around the colour wheel, hue 1 "
            "in phase with the burst; brightness and saturation are not measured but evenly "
            "estimated. Without sprites, PAL and SECAM. Pixel shape 48 : 7 from 4 colour "
            "clocks per dot.",
            (
                _fest(
                    "40 × 192, 2 aus 128 Farben je Zeile",
                    "40 × 192, 2 of 128 colours per line",
                    40,
                    192,
                    atari_farben(),
                    form=(48, 7),
                    zellen=Zellen(40, 1, 2),
                ),
            ),
        ),
        bits_profil(
            "pc-engine",
            "NEC PC Engine / TurboGrafx-16",
            (3, 3, 3),
            ((256, 224, 241), (512, 240, 241)),
            stufen_de.format(3) + " 9-Bit-Farben (GGRRRBBB); die Ausgangspegel sind nicht "
            "gemessen. Jede Kachel von 8 × 8 Pixeln wählt eine von 16 Hintergrundpaletten mit "
            "16 Farben (ChibiAkumas „PC Engine“); Farbe 0 als gemeinsamer Hintergrund ist "
            "abgeleitet. 256 × 224 bis 512 × 240 Pixel (HuC6270).",
            stufen_en.format(3) + " 9-bit colours (GGRRRBBB); the output levels are not "
            "measured. Each tile of 8 × 8 pixels picks one of 16 background palettes of 16 "
            "colours (ChibiAkumas “PC Engine”); colour 0 as shared backdrop is inferred. "
            "256 × 224 to 512 × 240 pixels (HuC6270).",
            kacheln=Kacheln(8, 8, 16, 16, 1),
        ),
        bits_profil(
            "neo-geo",
            "SNK Neo Geo",
            (5, 5, 5),
            ((320, 224, 256),),
            stufen_de.format(5) + " Das Dunkel-Bit ist nicht nachgebildet. Die Hardware zeigt "
            "bis zu 3840 Farben gleichzeitig, Pixelkorn höchstens 256." + kachel_de,
            stufen_en.format(5) + " The dark bit is not modelled. The hardware shows up to "
            "3840 colours at once, Pixelkorn at most 256." + kachel_en,
        ),
    )


EINGEBAUTE_PROFILE = _eingebaute_profile()


# --- Eigene Profile (JSON) ------------------------------------------------


def _profilfehler(pfad: Path, de: str, en: str) -> PixelkornFehler:
    name = lesbar(pfad.name)
    return PixelkornFehler(f"Profil {name}: {de}", f"Profile {name}: {en}")


class _Datenfehler(ValueError):
    """Aufbaufehler einer Profildatei; Feldnamen wie „breite“ bleiben in beiden Sprachen."""

    def __init__(self, de: str, en: str) -> None:
        super().__init__(de)
        self.englisch = en


def _farbliste(werte: object) -> np.ndarray:
    if not isinstance(werte, list) or not werte:
        raise _Datenfehler("Farbliste fehlt oder ist leer", "colour list missing or empty")
    if len(werte) > MAX_FARBRAUM:
        raise _Datenfehler(f"mehr als {MAX_FARBRAUM} Farben", f"more than {MAX_FARBRAUM} colours")
    farben = []
    for wert in werte:
        if not isinstance(wert, str) or not re.fullmatch(r"#?[0-9a-fA-F]{6}", wert.strip()):
            raise _Datenfehler(
                f"keine Farbe im Format #RRGGBB: {wert!r}",
                f"not a colour in the format #RRGGBB: {wert!r}",
            )
        inhalt = wert.strip().removeprefix("#")
        farben.append([int(inhalt[i : i + 2], 16) for i in (0, 2, 4)])
    return np.array(farben, np.uint8)


def _ganze_zahlen(wert: object, anzahl: int, feld: str) -> tuple[int, ...]:
    if not isinstance(wert, list) or len(wert) != anzahl or not all(type(x) is int for x in wert):
        raise _Datenfehler(
            f"{feld} braucht {anzahl} ganze Zahlen", f"{feld} needs {anzahl} whole numbers"
        )
    return tuple(wert)


def _zahl(wert: object, feld: str) -> int:
    if type(wert) is not int:
        raise _Datenfehler(f"{feld} braucht eine ganze Zahl", f"{feld} needs a whole number")
    return wert


def _name(
    wert: object, feld: str, grenze: int = MAX_NAME, feld_en: str | None = None
) -> tuple[str, str]:
    feld_en = feld_en or feld
    if isinstance(wert, dict):
        de, en = wert.get("de"), wert.get("en", wert.get("de"))
    else:
        de = en = wert
    if not all(isinstance(x, str) and x.strip() for x in (de, en)):
        raise _Datenfehler(f"{feld} fehlt oder ist kein Text", f"{feld_en} is missing or not text")
    # Steuerzeichen (Zeilenumbruch, Richtungswechsel) verfälschten Log und Anzeige.
    if hat_steuerzeichen(de + en):
        raise _Datenfehler(
            f"{feld} enthält Steuerzeichen", f"{feld_en} contains control characters"
        )
    if max(len(de), len(en)) > grenze:
        raise _Datenfehler(
            f"{feld} ist länger als {grenze} Zeichen",
            f"{feld_en} is longer than {grenze} characters",
        )
    return de.strip(), en.strip()


_MODUS_SCHLUESSEL = {
    "name", "breite", "hoehe", "pixelform", "palette", "farbraum", "bits", "gleichzeitig",
    "zellen", "kacheln",
}  # fmt: skip
_ZELLEN_SCHLUESSEL = {"breite", "hoehe", "farben", "gemeinsam", "gruppen"}
_KACHELN_SCHLUESSEL = {"breite", "hoehe", "unterpaletten", "farben", "gemeinsam"}
_PROFIL_SCHLUESSEL = {"format", "name", "herkunft", "modi"}


def _schluessel_pruefen(daten: dict, erlaubt: set[str], wo: str, wo_en: str) -> None:
    # Ein Tippfehler wie "pixelfrom" soll nicht still zur Vorgabe werden.
    fremd = sorted(set(daten) - erlaubt)
    if fremd:
        liste = ", ".join(map(repr, fremd))
        raise _Datenfehler(
            f"unbekannter Schlüssel {liste} in {wo}", f"unknown key {liste} in {wo_en}"
        )


def _modus_aus_json(daten: object, nummer: int) -> Modus:
    if not isinstance(daten, dict):
        raise _Datenfehler(f"Modus {nummer} ist kein Objekt", f"mode {nummer} is not an object")
    _schluessel_pruefen(daten, _MODUS_SCHLUESSEL, f"Modus {nummer}", f"mode {nummer}")
    vorgabe = {"de": f"Modus {nummer}", "en": f"Mode {nummer}"}
    name, name_en = _name(
        daten.get("name", vorgabe), f"Name von Modus {nummer}", feld_en=f"name of mode {nummer}"
    )
    breite = _zahl(daten.get("breite"), "breite")
    hoehe = _zahl(daten.get("hoehe"), "hoehe")
    pixelform = (
        _ganze_zahlen(daten["pixelform"], 2, "pixelform") if "pixelform" in daten else (1, 1)
    )
    palette = farbraum = bits = None
    if "palette" in daten:
        palette = _farbliste(daten["palette"])
    if "farbraum" in daten:
        farbraum = _farbliste(daten["farbraum"])
    if "bits" in daten:
        bits = _ganze_zahlen(daten["bits"], 3, "bits")
    kacheln = _kacheln_aus_json(daten["kacheln"], nummer) if "kacheln" in daten else None
    gleichzeitig = daten.get("gleichzeitig")
    if palette is None and gleichzeitig is None and kacheln is not None:
        # Die Kachelregel bestimmt die Zahl; Modus prüft sie bei Angabe nach.
        gleichzeitig = kacheln.gesamt
    if palette is None:
        gleichzeitig = _zahl(gleichzeitig, "gleichzeitig")
    elif "gleichzeitig" in daten:
        raise _Datenfehler(
            f"gleichzeitig gilt nur mit farbraum oder bits (Modus {nummer})",
            f"gleichzeitig only applies with farbraum or bits (mode {nummer})",
        )
    zellen = _zellen_aus_json(daten["zellen"], nummer) if "zellen" in daten else None
    return Modus(
        name,
        name_en,
        breite,
        hoehe,
        pixelform,
        palette,
        farbraum,
        bits,
        gleichzeitig or 0,
        zellen=zellen,
        kacheln=kacheln,
    )


def _kacheln_aus_json(daten: object, nummer: int) -> Kacheln:
    if not isinstance(daten, dict):
        raise _Datenfehler(
            f"kacheln ist kein Objekt (Modus {nummer})",
            f"kacheln is not an object (mode {nummer})",
        )
    _schluessel_pruefen(
        daten, _KACHELN_SCHLUESSEL, f"kacheln von Modus {nummer}", f"kacheln of mode {nummer}"
    )
    # Die Grenzen prüft kacheln_pruefen beim Bau des Modus.
    return Kacheln(
        _zahl(daten.get("breite"), "kacheln.breite"),
        _zahl(daten.get("hoehe"), "kacheln.hoehe"),
        _zahl(daten.get("unterpaletten"), "kacheln.unterpaletten"),
        _zahl(daten.get("farben"), "kacheln.farben"),
        _zahl(daten.get("gemeinsam", 0), "kacheln.gemeinsam"),
    )


def _zellen_aus_json(daten: object, nummer: int) -> Zellen:
    if not isinstance(daten, dict):
        raise _Datenfehler(
            f"zellen ist kein Objekt (Modus {nummer})", f"zellen is not an object (mode {nummer})"
        )
    _schluessel_pruefen(
        daten, _ZELLEN_SCHLUESSEL, f"zellen von Modus {nummer}", f"zellen of mode {nummer}"
    )
    gruppen = daten.get("gruppen", [])
    # Anzahl und Umfang der Gruppen prüft zellen_pruefen beim Bau des Modus.
    if not isinstance(gruppen, list) or not all(
        isinstance(g, list) and all(type(i) is int for i in g) for g in gruppen
    ):
        raise _Datenfehler(
            f"gruppen braucht Listen ganzer Zahlen (Modus {nummer})",
            f"gruppen needs lists of whole numbers (mode {nummer})",
        )
    return Zellen(
        _zahl(daten.get("breite"), "zellen.breite"),
        _zahl(daten.get("hoehe"), "zellen.hoehe"),
        _zahl(daten.get("farben"), "zellen.farben"),
        _zahl(daten.get("gemeinsam", 0), "zellen.gemeinsam"),
        tuple(tuple(g) for g in gruppen),
    )


def profil_laden(pfad: str | Path) -> Profil:
    """Eigenes Profil aus einer JSON-Datei; Aufbau in docs/profile.md."""
    pfad = Path(pfad)
    try:
        groesse = pfad.stat().st_size
        if groesse > MAX_PROFILDATEI:
            raise _profilfehler(
                pfad, f"Datei zu groß ({groesse} Bytes).", f"file too large ({groesse} bytes)."
            )
        roh = begrenzt_lesen(pfad, MAX_PROFILDATEI)
        if roh is None:
            raise _profilfehler(
                pfad,
                f"Datei zu groß (über {MAX_PROFILDATEI} Bytes).",
                f"file too large (over {MAX_PROFILDATEI} bytes).",
            )
        daten = json.loads(roh.decode("utf-8"))
    except FileNotFoundError as fehler:
        ort = lesbar(str(pfad))
        raise PixelkornFehler(f"Datei nicht gefunden: {ort}", f"File not found: {ort}") from fehler
    except OSError as fehler:
        grund = lesbar(str(fehler))
        raise _profilfehler(
            pfad, f"nicht lesbar ({grund}).", f"not readable ({grund})."
        ) from fehler
    except (ValueError, UnicodeDecodeError, RecursionError) as fehler:
        grund = lesbar(str(fehler))
        raise _profilfehler(
            pfad, f"kein gültiges JSON ({grund}).", f"no valid JSON ({grund})."
        ) from fehler
    try:
        return profil_aus_daten(daten, pfad.stem.lower())
    except PixelkornFehler as fehler:
        name_datei = lesbar(pfad.name)
        raise PixelkornFehler(
            f"Profil {name_datei}: {fehler}", f"Profile {name_datei}: {fehler.englisch}"
        ) from fehler


def profil_aus_daten(daten: object, kennung: str) -> Profil:
    """Profil aus gelesenen JSON-Daten; dieselbe Prüfung für Dateien und den Dialog.

    Fehler kommen ohne Dateinamen, ``profil_laden`` stellt ihn voran.
    """
    version = daten.get("format") if isinstance(daten, dict) else None
    if type(version) is int and version > PROFIL_FORMAT:
        raise PixelkornFehler(
            f"Formatversion {version} ist neuer als diese Fassung von {APP_NAME} "
            f"({PROFIL_FORMAT}).",
            f"format version {version} is newer than this version of {APP_NAME} ({PROFIL_FORMAT}).",
        )
    try:
        if not isinstance(daten, dict):
            raise _Datenfehler(
                "die Datei enthält kein JSON-Objekt", "the file does not contain a JSON object"
            )
        if type(version) is not int or version < 1:
            raise _Datenfehler("format fehlt oder ist ungültig", "format is missing or invalid")
        _schluessel_pruefen(daten, _PROFIL_SCHLUESSEL, "der Datei", "the file")
        name, name_en = _name(daten.get("name"), "name")
        herkunft, herkunft_en = _name(daten.get("herkunft", "–"), "herkunft", MAX_HERKUNFT)
        modi = daten.get("modi")
        if not isinstance(modi, list) or not modi:
            raise _Datenfehler("modi fehlt oder ist leer", "modi is missing or empty")
        if len(modi) > MAX_PROFIL_MODI:
            raise _Datenfehler(
                f"mehr als {MAX_PROFIL_MODI} Modi", f"more than {MAX_PROFIL_MODI} modes"
            )
        modi = tuple(_modus_aus_json(m, i) for i, m in enumerate(modi, 1))
    except _Datenfehler as fehler:
        raise PixelkornFehler(f"{fehler}.", f"{fehler.englisch}.") from fehler
    # Die Oberfläche merkt sich die Kennung; was sie nicht speichern dürfte, wird hier gemeldet.
    if not kennung or len(kennung) > MAX_KENNUNG or hat_steuerzeichen(kennung):
        raise PixelkornFehler(
            f"Der Dateiname ist leer, zu lang (über {MAX_KENNUNG} Zeichen) oder enthält "
            "Steuerzeichen.",
            f"the file name is empty, too long (over {MAX_KENNUNG} characters) or contains "
            "control characters.",
        )
    return Profil(kennung, name, name_en, herkunft, herkunft_en, modi)


def _name_als_daten(de: str, en: str) -> str | dict[str, str]:
    return de if de == en else {"de": de, "en": en}


def _farben_als_daten(farben: np.ndarray) -> list[str]:
    return [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in farben.tolist()]


def profil_als_daten(profil: Profil) -> dict:
    """JSON-Daten eines Profils im Format von ``profil_laden``.

    Abgeleitete Farben (Amiga EHB, Shadow/Highlight), Hold-and-Modify und die Apple-II-
    Hi-Res-Regel kennt das
    Dateiformat nicht; ein Profil mit ihnen wird abgelehnt, statt still ohne sie
    gespeichert zu werden – ``ohne_ableitungen`` liefert die Fassung ohne.
    """
    if hat_sonderregeln(profil):
        if any(m.apple_hires for m in profil.modi):
            raise PixelkornFehler(
                f"{profil.name} nutzt die Hi-Res-Regel des Apple II, die eine Profildatei "
                "nicht fassen kann.",
                f"{profil.name_en} uses the Apple II hi-res rule that a profile file cannot hold.",
            )
        raise PixelkornFehler(
            f"{profil.name} nutzt abgeleitete Farben oder Hold-and-Modify, die eine "
            "Profildatei nicht fassen kann.",
            f"{profil.name_en} uses derived colours or hold-and-modify that a profile file "
            "cannot hold.",
        )
    modi = []
    for modus in profil.modi:
        eintrag: dict = {
            "name": _name_als_daten(modus.name, modus.name_en),
            "breite": modus.breite,
            "hoehe": modus.hoehe,
        }
        if modus.pixelform != (1, 1):
            eintrag["pixelform"] = list(modus.pixelform)
        if modus.palette is not None:
            eintrag["palette"] = _farben_als_daten(modus.palette)
        else:
            if modus.farbraum is not None:
                eintrag["farbraum"] = _farben_als_daten(modus.farbraum)
            else:
                eintrag["bits"] = list(modus.bits)
            eintrag["gleichzeitig"] = modus.gleichzeitig
        if modus.zellen is not None:
            eintrag["zellen"] = zellen_als_daten(modus.zellen)
        if modus.kacheln is not None:
            eintrag["kacheln"] = kacheln_als_daten(modus.kacheln)
        modi.append(eintrag)
    daten: dict = {"format": PROFIL_FORMAT, "name": _name_als_daten(profil.name, profil.name_en)}
    if (profil.herkunft, profil.herkunft_en) != ("–", "–"):
        daten["herkunft"] = _name_als_daten(profil.herkunft, profil.herkunft_en)
    daten["modi"] = modi
    return daten


def zellen_als_daten(zellen: Zellen) -> dict:
    """Die Zellregel im Format einer Profildatei; Vorgaben fallen weg."""
    daten: dict = {"breite": zellen.breite, "hoehe": zellen.hoehe, "farben": zellen.farben}
    if zellen.gemeinsam:
        daten["gemeinsam"] = zellen.gemeinsam
    if zellen.gruppen:
        daten["gruppen"] = [list(g) for g in zellen.gruppen]
    return daten


def kacheln_als_daten(kacheln: Kacheln) -> dict:
    """Die Kachelregel im Format einer Profildatei; Vorgaben fallen weg."""
    daten: dict = {
        "breite": kacheln.breite,
        "hoehe": kacheln.hoehe,
        "unterpaletten": kacheln.unterpaletten,
        "farben": kacheln.farben,
    }
    if kacheln.gemeinsam:
        daten["gemeinsam"] = kacheln.gemeinsam
    return daten


def hat_sonderregeln(profil: Profil) -> bool:
    """Ob ein Modus Regeln nutzt, die nur eingebaute Profile haben (Ableitungen, HAM,
    Apple II Hi-Res)."""
    return any(m.ableitungen or m.ham or m.apple_hires for m in profil.modi)


def ohne_ableitungen(profil: Profil) -> Profil:
    """Dasselbe Profil ohne abgeleitete Farben, Hold-and-Modify und Apple-II-Regel,
    etwa als Vorlage für ein eigenes; ein HAM-Modus behält seine Grundfarben, ein
    Apple-II-Modus seine sechs Farben."""
    modi = tuple(
        Modus(
            m.name, m.name_en, m.breite, m.hoehe, m.pixelform, m.palette, m.farbraum, m.bits,
            m.gleichzeitig, zellen=m.zellen, kacheln=m.kacheln,
        )
        for m in profil.modi
    )  # fmt: skip
    return Profil(
        profil.kennung, profil.name, profil.name_en, profil.herkunft, profil.herkunft_en, modi
    )


def profil_speichern(profil: Profil, pfad: str | Path) -> None:
    """Schreibt ein Profil so, dass ``profil_laden`` es unverändert wieder liest."""
    pfad = Path(pfad)
    inhalt = profil_als_daten(profil)
    # Dieselbe Prüfung wie beim Laden: Sonst verschwände ein eben gespeichertes Profil
    # beim nächsten Start wieder aus der Liste.
    profil_aus_daten(inhalt, pfad.stem.lower())
    # Steuerzeichen und einzelne Surrogate hat die Prüfung schon abgelehnt.
    daten = (json.dumps(inhalt, ensure_ascii=False, indent=2) + "\n").encode()
    # Sonst entstünde eine Datei, die profil_laden später als zu groß ablehnt.
    if len(daten) > MAX_PROFILDATEI:
        raise PixelkornFehler(
            f"Das Profil wäre {len(daten)} Bytes groß, höchstens {MAX_PROFILDATEI} gehen – "
            "weniger Modi oder kleinere Farblisten.",
            f"The profile would be {len(daten)} bytes, at most {MAX_PROFILDATEI} are allowed – "
            "fewer modes or shorter colour lists.",
        )
    sicher_schreiben(pfad, lambda ziel: ziel.write_bytes(daten))


_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
# Windows verweigert diese Namen mit jeder Endung.
_GERAETENAMEN = {"con", "prn", "aux", "nul"} | {
    f"{g}{n}" for g in ("com", "lpt") for n in range(1, 10)
}
MAX_KENNUNG_AUS_NAME = 60


def kennung_aus_name(name: str, belegt: set[str] | frozenset[str] = frozenset()) -> str:
    """Dateiname ohne Endung für ein neues Profil: klein, nur a–z, 0–9 und Bindestrich,
    nicht unter Windows reserviert und nicht in ``belegt`` (sonst mit -2, -3 …)."""
    flach = unicodedata.normalize("NFKD", name.lower().translate(_UMLAUTE))
    ascii_text = flach.encode("ascii", "ignore").decode()
    grund = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:MAX_KENNUNG_AUS_NAME].strip("-")
    if not grund:
        grund = "profil"
    if grund in _GERAETENAMEN:
        grund += "-profil"
    # Windows unterscheidet Groß und Klein nicht: „CGA.json“ belegt auch „cga“.
    belegt = {b.lower() for b in belegt}
    kennung, nummer = grund, 2
    while kennung in belegt:
        kennung, nummer = f"{grund}-{nummer}", nummer + 1
    return kennung


def profil_finden(angabe: str) -> tuple[Profil, Modus]:
    """``KENNUNG[:NUMMER]`` eines eingebauten Profils oder ``DATEI.json[:NUMMER]``."""
    kopf, _, ende = angabe.rpartition(":")
    if kopf and re.fullmatch(r"[0-9]+", ende):
        angabe, nummer = kopf, int(ende)
    else:
        nummer = 1
    if angabe.lower().endswith(".json"):
        profil = profil_laden(angabe)
    else:
        treffer = [p for p in EINGEBAUTE_PROFILE if p.kennung == angabe.strip().lower()]
        if not treffer:
            namen = ", ".join(p.kennung for p in EINGEBAUTE_PROFILE)
            raise PixelkornFehler(
                f"Unbekanntes Profil {angabe!r}; möglich: {namen} oder eine .json-Datei.",
                f"Unknown profile {angabe!r}; possible: {namen} or a .json file.",
            )
        profil = treffer[0]
    return profil, profil.modus(nummer)


# --- Anwenden --------------------------------------------------------------


def farben_einrasten(farben: np.ndarray, modus: Modus) -> np.ndarray:
    """Jede Farbe auf die nächste, die der Modus darstellen kann."""
    _pruefe_palette(farben)
    if modus.bits is not None:
        kanaele = []
        for k, n in enumerate(modus.bits):
            hoechste = (1 << n) - 1
            stufe = np.round(farben[:, k].astype(np.float64) * hoechste / 255)
            kanaele.append(np.round(stufe * 255 / hoechste))
        return np.stack(kanaele, axis=1).astype(np.uint8)
    ziel = modus.palette if modus.palette is not None else modus.farbraum
    naechste = _abstand2(srgb_zu_oklab(farben), srgb_zu_oklab(ziel)).argmin(1)
    return ziel[naechste]


def modus_palette(bild: np.ndarray, modus: Modus, seed: int = 0, frei: int = 0) -> np.ndarray:
    """Die Farben, die der Modus für dieses Bild gleichzeitig zeigt.

    Feste Paletten gelten ganz. Sonst wählt k-means die Farben in OKLab, die danach
    auf darstellbare Farben einrasten; ``frei`` hält Plätze frei (für den Umriss).
    Bei HAM sind es die Grundfarben; die erste (die dunkelste) beginnt jede Zeile.
    """
    if modus.palette is not None:
        return modus.palette
    platz = modus.gleichzeitig - frei
    if platz < 1:
        raise PixelkornFehler(
            f"Der Modus zeigt nur {modus.gleichzeitig} Farbe(n) – zu wenig für den Umriss.",
            f"The mode shows only {modus.gleichzeitig} colour(s) – too few for the outline.",
        )
    if modus.ham:
        # Bei HAM sind es die Grundfarben; k-means über alle Pixel trifft auch die
        # Stellen, an denen eine Änderung eines Kanals nicht reicht.
        return _nach_helligkeit(
            np.unique(farben_einrasten(kmeans_palette(bild, platz, seed), modus), axis=0)
        )
    if modus.raumgroesse <= min(platz, MAX_FARBRAUM):
        alle = modus.farbraum if modus.farbraum is not None else _alle_farben(modus.bits)
        return _nach_helligkeit(_mit_ableitungen(alle, modus))
    gewaehlt = np.unique(farben_einrasten(kmeans_palette(bild, platz, seed), modus), axis=0)
    return _nach_helligkeit(_mit_ableitungen(gewaehlt, modus))


def _mit_ableitungen(grund: np.ndarray, modus: Modus) -> np.ndarray:
    """Grundfarben samt allen Farben, die die Hardware daraus ableitet."""
    return np.unique(np.vstack([grund, *(t[grund] for t in modus.ableitungen)]), axis=0)


def _kachel_nummern(h: int, w: int, kacheln: Kacheln) -> tuple[np.ndarray, int]:
    """Nummer der Kachel je Pixel (H × W) und Zahl der Kacheln."""
    nx = -(-w // kacheln.breite)
    ny = -(-h // kacheln.hoehe)
    ys = np.arange(h) // kacheln.hoehe
    xs = np.arange(w) // kacheln.breite
    return ys[:, None] * nx + xs[None, :], ny * nx


def _kachel_kosten(
    lab: np.ndarray, gewicht: np.ndarray, nummer: np.ndarray, zahl: int, saetze: list
) -> np.ndarray:
    """Je Kachel und Farbsatz (OKLab) die gewichtete Summe der quadrierten Abstände
    jedes Pixels zur nächsten Farbe des Satzes (Kacheln × Sätze)."""
    kosten = np.empty((zahl, len(saetze)))
    quadrate = (lab**2).sum(1)
    for j, satz in enumerate(saetze):
        naechste = _abstand_zum_satz(lab, satz, quadrate)
        kosten[:, j] = np.bincount(nummer, weights=naechste * gewicht, minlength=zahl)
    return kosten


def _abstand_zum_satz(
    lab: np.ndarray, satz: np.ndarray, quadrate: np.ndarray | None = None
) -> np.ndarray:
    """Je Punkt der quadrierte OKLab-Abstand zur nächsten Farbe des Satzes.

    Gerechnet in Streifen, damit eigene Profile mit großen Bildern den Speicher
    nicht sprengen."""
    lab = np.asarray(lab, np.float32)
    satz = np.asarray(satz, np.float32)
    if quadrate is None:
        quadrate = (lab**2).sum(1)
    laengen = (satz**2).sum(1)
    naechste = np.empty(len(lab), np.float32)
    schritt = max(1, _STREIFEN_PIXEL // max(1, len(satz)))
    for anfang in range(0, len(lab), schritt):
        teil = slice(anfang, anfang + schritt)
        naechste[teil] = (quadrate[teil, None] - 2 * lab[teil] @ satz.T + laengen).min(1)
    return np.maximum(naechste, 0.0, out=naechste)


def _gewichtete_farben(rgb: np.ndarray, gewicht: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    farben, inverse = _rgb_eindeutig(rgb)
    return farben, np.bincount(inverse, weights=gewicht, minlength=len(farben))


def _auffuellen(farben: np.ndarray, laenge: int) -> np.ndarray:
    """Genau ``laenge`` Zeilen; fehlende wiederholen die letzte Farbe."""
    return np.vstack([farben, np.repeat(farben[-1:], laenge - len(farben), 0)])[:laenge]


def kacheln_waehlen(
    bild: np.ndarray,
    modus: Modus,
    seed: int = 0,
    umriss: Sequence[int] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Palette und Unterpaletten für einen Modus mit Kachelregel.

    Liefert die Palette (nach Helligkeit) und je Unterpalette die Palettennummern
    (Unterpaletten × ``farben`` · (1 + Ableitungen)): erst die gemeinsamen, dann die
    eigenen Farben, danach ihre abgeleiteten. ``umriss`` (schon darstellbar) wird die
    gemeinsame Farbe oder, ohne gemeinsame, eine Farbe jeder Unterpalette. Gleiche
    Eingabe und gleicher ``seed`` ergeben immer dasselbe Ergebnis.
    """
    _pruefe_bild(bild)
    kacheln = modus.kacheln
    if kacheln is None:
        raise PixelkornFehler("Der Modus hat keine Kachelregel.", "The mode has no tile rule.")
    h, w = bild.shape[:2]
    sichtbar = bild[..., 3] > 0
    if not sichtbar.any():
        raise PixelkornFehler(
            "Das Bild hat keine sichtbaren Pixel.", "The image has no visible pixels."
        )
    rgb = bild[..., :3][sichtbar]
    farben, inverse = _rgb_eindeutig(rgb)
    lab = srgb_zu_oklab(farben).astype(np.float32)[inverse]
    gewicht = (bild[..., 3][sichtbar] / 255.0).astype(np.float32)
    nummern, zahl = _kachel_nummern(h, w, kacheln)
    nummer = nummern[sichtbar]

    fest_gemeinsam = np.zeros((0, 3), np.uint8)
    fest_je_satz = np.zeros((0, 3), np.uint8)
    if umriss is not None:
        farbe = np.asarray(umriss, np.uint8).reshape(1, 3)
        if kacheln.gemeinsam:
            fest_gemeinsam = farbe
        else:
            fest_je_satz = farbe
    platz = kacheln.farben - kacheln.gemeinsam - len(fest_je_satz)
    if platz < 1:
        raise PixelkornFehler(
            f"Jede Unterpalette hat nur {kacheln.farben} Farbe(n) – zu wenig für den Umriss.",
            f"Each subpalette has only {kacheln.farben} colour(s) – too few for the outline.",
        )
    rng = np.random.default_rng(seed)

    # Startgruppen: Kacheln mit ähnlicher mittlerer Farbe teilen eine Unterpalette.
    masse = np.bincount(nummer, weights=gewicht, minlength=zahl)
    mittel = np.stack(
        [np.bincount(nummer, weights=lab[:, c] * gewicht, minlength=zahl) for c in range(3)], 1
    )
    belegt = np.flatnonzero(masse > 0)
    mittel = mittel[belegt] / masse[belegt, None]
    einzig, zuordnung = np.unique(np.round(mittel, 6), axis=0, return_inverse=True)
    gruppe = np.zeros(zahl, np.intp)
    if len(einzig) <= kacheln.unterpaletten:
        gruppe[belegt] = zuordnung.ravel()
    else:
        einzig_masse = np.bincount(zuordnung.ravel(), weights=masse[belegt])
        zentren = _kmeans_plusplus(einzig, einzig_masse, kacheln.unterpaletten, rng)
        zentren = _kmeans_schleife(einzig, einzig_masse, zentren, 50)
        gruppe[belegt] = _abstand2(mittel, zentren).argmin(1)

    # Kandidaten für die gemeinsamen Farben: eine grobe Palette des ganzen Bildes.
    kandidaten = np.zeros((0, 3), np.uint8)
    offen = kacheln.gemeinsam - len(fest_gemeinsam)
    if offen:
        anzahl = min(max(_KACHEL_KANDIDATEN, 2 * kacheln.gemeinsam), kacheln.gesamt)
        grob = kmeans_palette(bild, anzahl, seed, 10)
        kandidaten = np.unique(farben_einrasten(grob, modus), axis=0)
    kand_lab = srgb_zu_oklab(kandidaten).astype(np.float32)

    def abgeleitet(grund: np.ndarray) -> np.ndarray:
        return _mit_ableitungen(grund, modus) if modus.ableitungen else grund

    def gemeinsame_waehlen(rest: np.ndarray, vorher: np.ndarray) -> np.ndarray:
        """Gierig die gemeinsamen Farben, die den Fehler am stärksten senken; bei
        Gleichstand bleiben die bisherigen (``vorher``), damit die Runden zur Ruhe kommen."""
        gewaehlt = list(fest_gemeinsam)
        for farbe in gewaehlt:
            rest = np.minimum(rest, ((lab - srgb_zu_oklab(farbe).astype(np.float32)) ** 2).sum(1))
        liste = np.vstack([vorher, kandidaten])
        liste_lab = np.vstack([srgb_zu_oklab(vorher).astype(np.float32), kand_lab])
        for _ in range(offen):
            bester, beste_summe, bester_rest = None, np.inf, rest
            schon = {tuple(f) for f in gewaehlt}
            for i, k in enumerate(liste_lab):
                if tuple(liste[i]) in schon:
                    continue
                neu = np.minimum(rest, ((lab - k) ** 2).sum(1))
                summe = float((neu * gewicht).sum())
                if summe < beste_summe:
                    bester, beste_summe, bester_rest = i, summe, neu
            if bester is None:
                # Das Bild hat weniger Farben als gemeinsame Plätze; alle sind schon gewählt.
                gewaehlt.append(gewaehlt[-1])
                continue
            gewaehlt.append(liste[bester])
            rest = bester_rest
        return np.array(gewaehlt, np.uint8).reshape(-1, 3)

    keine = np.zeros((0, 3), np.uint8)
    gemeinsam = gemeinsame_waehlen(np.full(len(lab), np.inf, np.float32), keine)
    eigene: list[np.ndarray | None] = [None] * kacheln.unterpaletten
    starts: list[np.ndarray | None] = [None] * kacheln.unterpaletten
    for _ in range(_KACHEL_RUNDEN):
        fest = np.vstack([gemeinsam, fest_je_satz])
        fest_lab = srgb_zu_oklab(fest)
        for s in range(kacheln.unterpaletten):
            maske = gruppe[nummer] == s
            if not maske.any():
                eigene[s] = None
                continue
            punkte_rgb, punkte_gewicht = _gewichtete_farben(rgb[maske], gewicht[maske])
            if len(punkte_rgb) <= platz:
                eigene[s] = np.unique(farben_einrasten(punkte_rgb, modus), axis=0)
                continue
            punkte = srgb_zu_oklab(punkte_rgb)
            start = starts[s]
            if start is None:
                start = _kmeans_plusplus(punkte, punkte_gewicht, platz, rng)
            zentren = _kmeans_schleife(
                punkte, punkte_gewicht, np.vstack([fest_lab, start]), _KACHEL_KMEANS, len(fest)
            )
            starts[s] = zentren[len(fest) :]
            eigene[s] = np.unique(farben_einrasten(oklab_zu_srgb(starts[s]), modus), axis=0)
        erste = next(e for e in eigene if e is not None)
        eigene = [erste if e is None else e for e in eigene]
        saetze = [abgeleitet(np.vstack([fest, e])) for e in eigene]
        if offen:
            # Fehler jedes Pixels ohne die gemeinsamen Farben, mit der Unterpalette seiner Kachel.
            rest = np.full(len(lab), np.inf, np.float32)
            for s, e in enumerate(eigene):
                maske = gruppe[nummer] == s
                if maske.any():
                    teil = abgeleitet(np.vstack([fest_je_satz, e]))
                    rest[maske] = _abstand_zum_satz(lab[maske], srgb_zu_oklab(teil))
            gemeinsam = gemeinsame_waehlen(rest, gemeinsam[len(fest_gemeinsam) :])
            saetze = [abgeleitet(np.vstack([gemeinsam, fest_je_satz, e])) for e in eigene]
        kosten = _kachel_kosten(lab, gewicht, nummer, zahl, [srgb_zu_oklab(x) for x in saetze])
        neu = kosten.argmin(1)
        neu[masse == 0] = 0
        # Eine Unterpalette ohne Kacheln übernimmt die am schlechtesten getroffene Kachel,
        # statt ungenutzt zu bleiben.
        fehler = kosten[np.arange(zahl), neu]
        frei = np.setdiff1d(np.arange(kacheln.unterpaletten), neu[masse > 0])
        for s, kachel in zip(frei, np.argsort(-fehler, kind="stable"), strict=False):
            if fehler[kachel] <= 0:
                break
            neu[kachel] = s
        if (neu == gruppe).all():
            break
        gruppe = neu

    grund = [_auffuellen(np.vstack([gemeinsam, fest_je_satz, e]), kacheln.farben) for e in eigene]
    voll = [np.vstack([g, *(t[g] for t in modus.ableitungen)]) for g in grund]
    palette = _nach_helligkeit(np.unique(np.vstack(voll), axis=0))
    schluessel = _gepackt(palette)
    ordnung = np.argsort(schluessel)
    unterpaletten = np.array(
        [ordnung[np.searchsorted(schluessel[ordnung], _gepackt(v))] for v in voll], np.intp
    )
    return palette, unterpaletten


def _gepackt(farben: np.ndarray) -> np.ndarray:
    b = farben.astype(np.uint32)
    return (b[:, 0] << 16) | (b[:, 1] << 8) | b[:, 2]


def kacheln_farben(
    bild: np.ndarray, palette: np.ndarray, unterpaletten: np.ndarray, kacheln: Kacheln
) -> np.ndarray:
    """Je Pixel die Palettennummern der Unterpalette seiner Kachel (H × W × Farben).

    Jede Kachel nimmt die Unterpalette mit der kleinsten Summe der quadrierten
    OKLab-Abstände; durchsichtige Pixel zählen nicht.
    """
    _pruefe_bild(bild)
    _pruefe_palette(palette)
    if (
        not isinstance(unterpaletten, np.ndarray)
        or unterpaletten.ndim != 2
        or not len(unterpaletten)
        or not unterpaletten.shape[1]
        or not np.issubdtype(unterpaletten.dtype, np.integer)
        or unterpaletten.min() < 0
        or unterpaletten.max() >= len(palette)
    ):
        raise PixelkornFehler(
            "Die Unterpaletten passen nicht zur Palette.",
            "The subpalettes do not match the palette.",
        )
    h, w = bild.shape[:2]
    nummern, zahl = _kachel_nummern(h, w, kacheln)
    sichtbar = bild[..., 3] > 0
    farben, inverse = _rgb_eindeutig(bild[..., :3][sichtbar])
    lab = srgb_zu_oklab(farben).astype(np.float32)[inverse]
    gewicht = (bild[..., 3][sichtbar] / 255.0).astype(np.float32)
    pal_lab = srgb_zu_oklab(palette)
    kosten = _kachel_kosten(
        lab, gewicht, nummern[sichtbar], zahl, [pal_lab[u] for u in unterpaletten]
    )
    return unterpaletten[kosten.argmin(1)][nummern]


def bildschirm_faktoren(pixelform: tuple[int, int], skalieren: int) -> tuple[int, int]:
    """Vergrößerung „wie auf dem Bildschirm“: jedes Pixel wird mindestens
    ``skalieren`` breit und hoch und behält die Pixelform."""
    # Gekürzt rechnen: Eine quadratische Form wie 2 : 2 ändert sonst die Größe, obwohl
    # nichts zu verzerren ist, und 10 : 12 würde unnötig groß.
    teiler = math.gcd(*pixelform)
    a, b = pixelform[0] // teiler, pixelform[1] // teiler
    k = max(1, math.ceil(skalieren / min(a, b)))
    return a * k, b * k


# ---------------------------------------------------------------------------
# CRT-Look
# ---------------------------------------------------------------------------

CRT_MASKEN = ("keine", "streifen", "lochmaske")
CRT_VORGABEN = {"scanlines": 50, "maske": "streifen", "leuchten": 30}
# Darunter hat eine Bildschirmzeile keinen Platz für Strahl und Lücke.
CRT_MIN_FAKTOR = 3
# 4096 × 4096: Der Look rechnet in Gleitkomma, ein größeres Bild bräuchte Gigabytes.
CRT_MAX_PIXEL = 1 << 24
# Hell- und Dunkelwert der Leuchtmaske; im Mittel dunkelt sie nur wenig ab.
_MASKE_HELL, _MASKE_DUNKEL, _MASKE_LUECKE = 1.25, 0.75, 0.6
# Pixel je Rechenstreifen: hält den Zwischenspeicher bei rund 50 MB.
_CRT_STREIFEN = 1 << 20


def _linear(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float32) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _srgb8(linear: np.ndarray) -> np.ndarray:
    c = np.clip(linear, 0, 1)
    c = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.round(c * 255).astype(np.uint8)


def _weichzeichnen(bild: np.ndarray, radius: int) -> np.ndarray:
    """Kastenfilter je Achse über kumulierte Summen; der Rand wird fortgesetzt."""
    for achse in (0, 1):
        n = bild.shape[achse]
        rand = [(0, 0)] * bild.ndim
        rand[achse] = (radius + 1, radius)
        summe = np.cumsum(np.pad(bild, rand, mode="edge"), axis=achse, dtype=np.float32)
        oben = np.take(summe, np.arange(2 * radius + 1, 2 * radius + 1 + n), axis=achse)
        unten = np.take(summe, np.arange(n), axis=achse)
        bild = (oben - unten) / (2 * radius + 1)
    return bild


def _zwischenwerte(klein: np.ndarray, faktor: int, ziel: np.ndarray, achse: int) -> np.ndarray:
    """Lineare Zwischenwerte von ``klein`` an den Zielpixeln ``ziel`` (vergrößert um ``faktor``)."""
    n = klein.shape[achse]
    lage = (ziel + 0.5) / faktor - 0.5
    links = np.clip(np.floor(lage).astype(np.intp), 0, n - 1)
    rechts = np.minimum(links + 1, n - 1)
    anteil = np.clip(lage - links, 0, 1).astype(np.float32)
    form = [1] * klein.ndim
    form[achse] = len(ziel)
    anteil = anteil.reshape(form)
    return (
        np.take(klein, links, axis=achse) * (1 - anteil)
        + np.take(klein, rechts, axis=achse) * anteil
    )


def _maske(maske: str, zeilen: np.ndarray, breite: int) -> np.ndarray:
    spalte = np.arange(breite)
    muster = np.where(
        spalte[:, None] % 3 == np.arange(3)[None, :], _MASKE_HELL, _MASKE_DUNKEL
    ).astype(np.float32)[None, :, :]
    if maske == "streifen":
        return muster
    # Lochmaske: Jedes Farbtripel hat unten eine dunkle Lücke, Nachbartripel versetzt.
    versatz = 2 * ((spalte // 3) % 2)
    luecke = (zeilen[:, None] + versatz[None, :]) % 4 == 3
    return muster * np.where(luecke, _MASKE_LUECKE, 1).astype(np.float32)[:, :, None]


def crt_faktoren(pixelform: tuple[int, int] | None, skalieren: int) -> tuple[int, int]:
    """Vergrößerung für den CRT-Look: mindestens ``CRT_MIN_FAKTOR``, wahlweise in der
    Pixelform des Systems."""
    skalieren = max(CRT_MIN_FAKTOR, skalieren)
    if pixelform is None:
        return skalieren, skalieren
    return bildschirm_faktoren(pixelform, skalieren)


def crt_groesse_pruefen(breite: int, hoehe: int) -> None:
    """Meldet ein CRT-Bild über ``CRT_MAX_PIXEL``, bevor gerechnet wird."""
    if hoehe * breite > CRT_MAX_PIXEL:
        raise PixelkornFehler(
            f"{breite} × {hoehe} Pixel sind zu groß für den CRT-Look – bitte kleiner vergrößern.",
            f"{breite} × {hoehe} pixels are too large for the CRT look – please use a smaller "
            "scale.",
        )


def crt_bild(
    bild: np.ndarray,
    faktor_x: int,
    faktor_y: int | None = None,
    scanlines: int = CRT_VORGABEN["scanlines"],
    maske: str = CRT_VORGABEN["maske"],
    leuchten: int = CRT_VORGABEN["leuchten"],
) -> np.ndarray:
    """Das Ergebnis wie auf einem Röhrenbildschirm: Scanlines, deren Strahl bei hellen
    Pixeln breiter wird, eine Leuchtmaske und ein weiches Leuchten. Gerechnet wird in
    linearem Licht; Durchsichtiges wird schwarz wie ein dunkler Bildschirm. Das Ergebnis
    ist ein deckendes RGBA-Bild, ``faktor_x`` × ``faktor_y`` so groß wie ``bild``."""
    _pruefe_bild(bild)
    faktor_y = faktor_x if faktor_y is None else faktor_y
    if min(faktor_x, faktor_y) < CRT_MIN_FAKTOR:
        raise PixelkornFehler(
            f"Der CRT-Look braucht mindestens {CRT_MIN_FAKTOR}-fache Vergrößerung.",
            f"The CRT look needs at least {CRT_MIN_FAKTOR}× scaling.",
        )
    for name, englisch, wert in (
        ("Scanlines", "Scanlines", scanlines),
        ("Leuchten", "Glow", leuchten),
    ):
        if not 0 <= wert <= 100:
            raise PixelkornFehler(
                f"{name} muss zwischen 0 und 100 % liegen: {wert}",
                f"{englisch} must be between 0 and 100 %: {wert}",
            )
    if maske not in CRT_MASKEN:
        raise PixelkornFehler(
            f"Unbekannte Maske {maske!r} – erlaubt: {', '.join(CRT_MASKEN)}",
            f"Unknown mask {maske!r} – allowed: {', '.join(CRT_MASKEN)}",
        )
    h, w = bild.shape[:2]
    hoehe, breite = h * faktor_y, w * faktor_x
    crt_groesse_pruefen(breite, hoehe)
    alpha = bild[..., 3:4].astype(np.float32) / 255
    licht = _linear(bild[..., :3]) * alpha
    hell = licht @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mitte = (np.arange(faktor_y, dtype=np.float32) + 0.5) / faktor_y * 2 - 1
    strahl = 0.45 + 0.55 * np.sqrt(hell)
    profil = np.exp(-2.5 * (mitte[None, :, None] / strahl[:, None, :]) ** 2)
    zeile = (1 - scanlines / 100 * (1 - profil)).astype(np.float32)
    schein = _weichzeichnen(licht, 1) if leuchten else None

    ergebnis = np.empty((hoehe, breite, 4), np.uint8)
    ergebnis[..., 3] = 255
    schritt = max(1, _CRT_STREIFEN // (faktor_y * breite))
    for oben in range(0, h, schritt):
        unten = min(h, oben + schritt)
        zeilen = np.arange(oben * faktor_y, unten * faktor_y)
        streifen = (licht[oben:unten, None] * zeile[oben:unten, :, :, None]).reshape(
            len(zeilen), w, 3
        )
        streifen = np.repeat(streifen, faktor_x, axis=1)
        if maske != "keine":
            streifen *= _maske(maske, zeilen, breite)
        if schein is not None:
            weich = _zwischenwerte(schein, faktor_y, zeilen, 0)
            weich = _zwischenwerte(weich, faktor_x, np.arange(breite), 1)
            streifen += leuchten / 100 * weich
        ergebnis[zeilen[0] : zeilen[-1] + 1, :, :3] = _srgb8(streifen)
    return ergebnis


# ---------------------------------------------------------------------------
# Gesamte Kette
# ---------------------------------------------------------------------------


@dataclass
class Einstellungen:
    """Alles, was eine Umwandlung bestimmt; eine Quelle für Oberfläche und Kommandozeile."""

    ziel_breite: int | None = None
    ziel_hoehe: int | None = None
    block: float | None = None
    automatisch: bool = False
    # None: Mehrheit bei erkanntem Raster (Pseudo-Pixel bleiben scharf), sonst Mittelwert.
    verkleinern: str | None = None
    farben: int = 16
    palette: np.ndarray | None = None
    seed: int = 0
    transparenz_schwelle: int | None = None
    einzelpixel: bool = False
    umriss_farbe: tuple[int, int, int] | None = None
    umriss_erweitern: bool = False
    # Sprite: eine Ergebnisfarbe (die nächstliegende zu dieser) oder die Eckfarbe wird
    # durchsichtig, wahlweise nur vom Rand aus; danach auf den Inhalt zuschneiden.
    hintergrund_farbe: tuple[int, int, int] | None = None
    hintergrund_auto: bool = False
    hintergrund_nur_rand: bool = True
    auf_inhalt_rand: int | None = None
    helligkeit: float = 1.0
    kontrast: float = 1.0
    saettigung: float = 1.0
    schaerfe: float = 1.0
    dithering: str = "aus"
    dither_staerke: float = 1.0
    # Systemprofil: begrenzt Auflösung und Farben, ersetzt farben und palette.
    modus: Modus | None = None


# --- Reglerwerte und Voreinstellungen ---------------------------------------
# Die Oberfläche hält jede Einstellung als einfachen Wert (Text, Zahl, Schalter).
# Voreinstellungen speichern genau diese Werte; Kommandozeile und Oberfläche
# rechnen sie hier gleich in Einstellungen um.

RASTER_MODI = ("breite", "hoehe", "block", "auto", "einpassen")
VERKLEINERN_MODI = ("auto", *VERKLEINERN)
FARBEN_MODI = ("anzahl", "palette")
PROZENT_MAX = round(FAKTOR_MAX * 100)

# Name → Vorgabe. Der Typ der Vorgabe bestimmt die Prüfung beim Laden.
HINTERGRUND_MODI = ("aus", "farbe", "auto")

WERTE_VORGABEN: dict[str, object] = {
    "profil": "",
    "profil_modus": 1,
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
    "dithering": "aus",
    "dither_staerke": 100,
    "transparenz_an": False,
    "transparenz": 128,
    "einzelpixel": False,
    "umriss_an": False,
    "umriss_farbe": "#000000",
    "umriss_erweitern": False,
    "hintergrund": "aus",
    "hintergrund_farbe": "#ffffff",
    "hintergrund_nur_rand": True,
    "auf_inhalt": False,
    "auf_inhalt_rand": 0,
    "skalieren": "4",
    "indiziert": False,
    "bildschirm": False,
}

WERTE_AUSWAHL = {
    "raster_modus": RASTER_MODI,
    "verkleinern": VERKLEINERN_MODI,
    "farben_modus": FARBEN_MODI,
    "dithering": DITHERING,
    "hintergrund": HINTERGRUND_MODI,
}
WERTE_BEREICHE = {
    "helligkeit": (0, PROZENT_MAX),
    "kontrast": (0, PROZENT_MAX),
    "saettigung": (0, PROZENT_MAX),
    "schaerfe": (0, PROZENT_MAX),
    "transparenz": (1, 255),
    "dither_staerke": (0, 100),
    "profil_modus": (1, MAX_PROFIL_MODI),
    "auf_inhalt_rand": (0, MAX_INHALT_RAND),
}
MAX_WERT_TEXT = 4096

# Feldnamen in Meldungen, so wie die Oberfläche sie beschriftet.
FELDNAMEN = {
    "helligkeit": ("Helligkeit", "Brightness"),
    "kontrast": ("Kontrast", "Contrast"),
    "saettigung": ("Sättigung", "Saturation"),
    "schaerfe": ("Schärfe", "Sharpness"),
    "dither_staerke": ("Stärke", "Strength"),
    "transparenz": ("Harte Transparenz ab Deckkraft", "Hard transparency from opacity"),
    "breite": ("Breite", "Width"),
    "hoehe": ("Höhe", "Height"),
    "farbanzahl": ("Anzahl Farben", "Number of colours"),
    "profil_modus": ("Modus", "Mode"),
    "skalieren": ("Vergrößern ×", "Scale ×"),
    "auf_inhalt_rand": ("Auf Inhalt zuschneiden, Rand", "Crop to content, margin"),
}


class WerteUnlesbar(PixelkornFehler):
    """Pflichtwerte fehlen; ``namen`` nennt sie fürs Protokoll."""

    def __init__(self, namen: Sequence[str]) -> None:
        super().__init__(
            "Eine Einstellung ließ sich nicht lesen – bitte neu wählen oder alles zurücksetzen.",
            "A setting could not be read – please choose it again or reset all.",
        )
        self.namen = list(namen)


def werte_pruefen(roh: object) -> tuple[dict[str, object], list[str]]:
    """Gespeicherte Reglerwerte prüfen. Fehlende Werte bekommen die Vorgabe; unbrauchbare
    auch, ihre Namen kommen aber in die zweite Liste. Unbekannte Namen fallen weg."""
    roh = roh if isinstance(roh, dict) else {}
    werte: dict[str, object] = {}
    falsch: list[str] = []
    for name, vorgabe in WERTE_VORGABEN.items():
        if name not in roh:
            werte[name] = vorgabe
            continue
        wert = roh[name]
        if type(wert) is not type(vorgabe):
            gut = False
        elif name in WERTE_AUSWAHL:
            gut = wert in WERTE_AUSWAHL[name]
        elif name in WERTE_BEREICHE:
            gut = WERTE_BEREICHE[name][0] <= wert <= WERTE_BEREICHE[name][1]
        elif name in ("umriss_farbe", "hintergrund_farbe"):
            gut = re.fullmatch(r"#[0-9a-fA-F]{6}", wert) is not None
        elif name == "profil":
            # Kennungen sind Dateinamen: kurz und ohne Steuerzeichen.
            gut = len(wert) <= MAX_KENNUNG and not hat_steuerzeichen(wert)
        elif isinstance(wert, str):
            gut = len(wert) <= MAX_WERT_TEXT and not hat_steuerzeichen(wert)
        else:
            gut = True
        if gut:
            werte[name] = wert
        else:
            werte[name] = vorgabe
            falsch.append(name)
    return werte, falsch


def werte_bereinigen(roh: object) -> dict[str, object]:
    """Wie ``werte_pruefen``, Unbrauchbares fällt still auf die Vorgabe zurück."""
    return werte_pruefen(roh)[0]


def werte_zahl(werte: dict, name: str, unten: int, oben: int, feld: str) -> int:
    """Ganze Zahl aus einem Reglerwert; ``feld`` benennt ihn in der Meldung."""
    try:
        zahl = int(str(werte[name]).strip())
    except ValueError:
        zahl = None
    if zahl is None or not unten <= zahl <= oben:
        de, en = FELDNAMEN[feld]
        raise PixelkornFehler(
            f"{de}: bitte eine ganze Zahl von {unten} bis {oben} eingeben.",
            f"{en}: please enter a whole number from {unten} to {oben}.",
        )
    return zahl


def einstellungen_aus_werte(
    werte: dict, palette: np.ndarray | None, profile: Sequence[Profil] = ()
) -> Einstellungen:
    """Reglerwerte in Einstellungen; ungültige Eingaben werden zu PixelkornFehler.

    ``palette`` gilt bei ``farben_modus`` „palette“, ``profile`` sind die wählbaren Profile.
    """
    # Auswahlen und Schalter, die immer gelten: None hieße sonst still „aus“ oder „auto“.
    pflicht = ["profil", "raster_modus", "verkleinern", "farben_modus", "transparenz_an"]
    pflicht += ["einzelpixel", "umriss_an", "umriss_erweitern", "auf_inhalt"]
    if werte.get("umriss_an"):
        pflicht.append("umriss_farbe")
    if werte.get("hintergrund") == "farbe":
        pflicht.append("hintergrund_farbe")
    if werte.get("hintergrund") != "aus":
        pflicht.append("hintergrund_nur_rand")
    if werte.get("auf_inhalt"):
        pflicht.append("auf_inhalt_rand")
    unlesbar = [name for name in pflicht if werte.get(name) is None]
    if werte.get("dithering") not in DITHERING:
        unlesbar.append("dithering")
    if werte.get("hintergrund") not in HINTERGRUND_MODI:
        unlesbar.append("hintergrund")
    if unlesbar:
        raise WerteUnlesbar(unlesbar)
    modus = werte["raster_modus"]

    def prozent(name: str) -> float:
        return werte_zahl(werte, name, *WERTE_BEREICHE[name], name) / 100

    e = Einstellungen(
        helligkeit=prozent("helligkeit"),
        kontrast=prozent("kontrast"),
        saettigung=prozent("saettigung"),
        schaerfe=prozent("schaerfe"),
        automatisch=modus == "auto",
        verkleinern=None if werte["verkleinern"] == "auto" else werte["verkleinern"],
        transparenz_schwelle=(
            werte_zahl(werte, "transparenz", *WERTE_BEREICHE["transparenz"], "transparenz")
            if werte["transparenz_an"]
            else None
        ),
        einzelpixel=werte["einzelpixel"],
        umriss_erweitern=werte["umriss_erweitern"],
        dithering=werte["dithering"],
    )
    if e.dithering != "aus":
        e.dither_staerke = prozent("dither_staerke")
    if werte["profil"]:
        profil = next((p for p in profile if p.kennung == werte["profil"]), None)
        if profil is None:
            name = lesbar(werte["profil"])
            raise PixelkornFehler(
                f"Systemprofil „{name}“ gibt es nicht – bitte neu wählen.",
                f"System profile “{name}” does not exist – please choose again.",
            )
        nummer = werte_zahl(werte, "profil_modus", 1, len(profil.modi), "profil_modus")
        e.modus = profil.modus(nummer)
    elif modus == "einpassen":
        raise PixelkornFehler(
            "Einpassen: bitte erst ein Systemprofil wählen.",
            "Fit: please choose a system profile first.",
        )
    if modus == "breite":
        e.ziel_breite = werte_zahl(werte, "breite", 1, 4096, "breite")
    elif modus == "hoehe":
        e.ziel_hoehe = werte_zahl(werte, "hoehe", 1, 4096, "hoehe")
    elif modus == "block":
        try:
            block = float(str(werte["block"]).strip().replace(",", "."))
        except ValueError:
            block = float("nan")
        if not (np.isfinite(block) and block >= 1):
            raise PixelkornFehler(
                "Blockgröße: bitte eine Zahl ab 1 eingeben.",
                "Block size: please enter a number of at least 1.",
            )
        e.block = block
    if e.modus is not None:
        pass  # Die Farben kommen aus dem Modus.
    elif werte["farben_modus"] == "palette":
        if palette is None:
            raise PixelkornFehler(
                "Feste Palette: bitte erst eine Palettendatei wählen.",
                "Fixed palette: please choose a palette file first.",
            )
        e.palette = palette
    else:
        e.farben = werte_zahl(werte, "farben", 2, 256, "farbanzahl")
    if werte["umriss_an"]:
        e.umriss_farbe = _hexwert(werte["umriss_farbe"])
    if werte["hintergrund"] != "aus":
        e.hintergrund_auto = werte["hintergrund"] == "auto"
        if not e.hintergrund_auto:
            e.hintergrund_farbe = _hexwert(werte["hintergrund_farbe"])
        e.hintergrund_nur_rand = werte["hintergrund_nur_rand"]
    if werte["auf_inhalt"]:
        e.auf_inhalt_rand = werte_zahl(
            werte, "auf_inhalt_rand", *WERTE_BEREICHE["auf_inhalt_rand"], "auf_inhalt_rand"
        )
    return e


def _hexwert(farbe: str) -> tuple[int, int, int]:
    return tuple(int(farbe[i : i + 2], 16) for i in (1, 3, 5))


VOREINSTELLUNG_FORMAT = 1
MAX_VOREINSTELLUNG = 64 * 1024
MAX_VOREINSTELLUNG_NAME = 100


@dataclass(frozen=True)
class Voreinstellung:
    """Benannte Reglerwerte; Aufbau in docs/stapel.md."""

    name: str
    werte: dict
    # Schlüssel, die diese Version nicht kennt (Tippfehler oder neuere Version).
    unbekannt: tuple[str, ...] = field(default=(), compare=False)


MAX_UNBEKANNT_GEMELDET = 10


def netzwerkpfad(angabe: str) -> bool:
    """UNC- und Gerätepfade (\\\\rechner\\…, \\\\?\\…, //rechner/…): Windows meldet sich beim
    Öffnen dort mit den Anmeldedaten des Anwenders an."""
    return angabe.replace("/", "\\").startswith("\\\\")


def _voreinstellungsfehler(pfad: Path, de: str, en: str) -> PixelkornFehler:
    name = lesbar(pfad.name)
    return PixelkornFehler(f"Voreinstellung {name}: {de}", f"Preset {name}: {en}")


def voreinstellung_aus_daten(daten: object) -> Voreinstellung:
    """Prüft den Inhalt einer Voreinstellungsdatei; unbrauchbare Werte sind ein Fehler."""
    if not isinstance(daten, dict):
        raise PixelkornFehler("kein JSON-Objekt.", "not a JSON object.")
    format_ = daten.get("format")
    if type(format_) is not int or format_ != VOREINSTELLUNG_FORMAT:
        raise PixelkornFehler(
            f"„format“ muss {VOREINSTELLUNG_FORMAT} sein.",
            f"“format” must be {VOREINSTELLUNG_FORMAT}.",
        )
    name = daten.get("name")
    if not isinstance(name, str) or not name.strip():
        raise PixelkornFehler("„name“ fehlt.", "“name” is missing.")
    if len(name) > MAX_VOREINSTELLUNG_NAME or hat_steuerzeichen(name):
        raise PixelkornFehler(
            f"„name“ ist länger als {MAX_VOREINSTELLUNG_NAME} Zeichen oder enthält Steuerzeichen.",
            f"“name” is longer than {MAX_VOREINSTELLUNG_NAME} characters or has control "
            "characters.",
        )
    roh = daten.get("werte")
    if not isinstance(roh, dict):
        raise PixelkornFehler("„werte“ fehlt.", "“werte” is missing.")
    werte, falsch = werte_pruefen(roh)
    if falsch:
        namen = ", ".join(falsch)
        raise PixelkornFehler(f"unbrauchbare Werte: {namen}.", f"unusable values: {namen}.")
    if netzwerkpfad(str(werte["palette_pfad"])):
        # Eine fremde Voreinstellung darf keinen Zugriff auf einen anderen Rechner auslösen.
        raise PixelkornFehler(
            "„palette_pfad“ darf kein Netzwerkpfad sein – die Palette bitte lokal ablegen.",
            "“palette_pfad” must not be a network path – please store the palette locally.",
        )
    unbekannt = tuple(lesbar(str(k)) for k in roh if k not in WERTE_VORGABEN)
    return Voreinstellung(name.strip(), werte, unbekannt)


def unbekannt_text(voreinstellung: Voreinstellung) -> tuple[str, str] | None:
    """Hinweis auf ignorierte Schlüssel, deutsch und englisch; None, wenn alle bekannt sind."""
    if not voreinstellung.unbekannt:
        return None
    namen = ", ".join(voreinstellung.unbekannt[:MAX_UNBEKANNT_GEMELDET])
    rest = len(voreinstellung.unbekannt) - MAX_UNBEKANNT_GEMELDET
    de, en = namen, namen
    if rest > 0:
        de, en = f"{namen} und {rest} weitere", f"{namen} and {rest} more"
    name = voreinstellung.name
    return (
        f"Voreinstellung „{name}“: unbekannte Werte ignoriert: {de}.",
        f"Preset “{name}”: unknown values ignored: {en}.",
    )


def voreinstellung_laden(pfad: str | Path) -> Voreinstellung:
    pfad = Path(pfad)
    try:
        roh = begrenzt_lesen(pfad, MAX_VOREINSTELLUNG)
        if roh is None:
            raise _voreinstellungsfehler(
                pfad,
                f"Datei zu groß (über {MAX_VOREINSTELLUNG} Bytes).",
                f"file too large (over {MAX_VOREINSTELLUNG} bytes).",
            )
        daten = json.loads(roh.decode("utf-8"))
    except FileNotFoundError as fehler:
        ort = lesbar(str(pfad))
        raise PixelkornFehler(f"Datei nicht gefunden: {ort}", f"File not found: {ort}") from fehler
    except OSError as fehler:
        grund = lesbar(str(fehler))
        raise _voreinstellungsfehler(
            pfad, f"nicht lesbar ({grund}).", f"not readable ({grund})."
        ) from fehler
    except (ValueError, UnicodeDecodeError, RecursionError) as fehler:
        grund = lesbar(str(fehler))
        raise _voreinstellungsfehler(
            pfad, f"kein gültiges JSON ({grund}).", f"no valid JSON ({grund})."
        ) from fehler
    try:
        return voreinstellung_aus_daten(daten)
    except PixelkornFehler as fehler:
        raise _voreinstellungsfehler(pfad, str(fehler), fehler.englisch) from fehler


def voreinstellung_speichern(voreinstellung: Voreinstellung, pfad: str | Path) -> None:
    """Schreibt so, dass ``voreinstellung_laden`` dieselben Werte wieder liest."""
    inhalt = {
        "format": VOREINSTELLUNG_FORMAT,
        "name": voreinstellung.name,
        "werte": {k: v for k, v in voreinstellung.werte.items() if k in WERTE_VORGABEN},
    }
    # Dieselbe Prüfung wie beim Laden: Eine gespeicherte Datei muss wieder lesbar sein.
    geprueft = voreinstellung_aus_daten(inhalt)
    inhalt["werte"] = geprueft.werte
    daten = (json.dumps(inhalt, ensure_ascii=False, indent=2) + "\n").encode()
    if len(daten) > MAX_VOREINSTELLUNG:
        raise PixelkornFehler(
            f"Die Voreinstellung wäre {len(daten)} Bytes groß, höchstens "
            f"{MAX_VOREINSTELLUNG} gehen.",
            f"The preset would be {len(daten)} bytes, at most {MAX_VOREINSTELLUNG} are allowed.",
        )
    sicher_schreiben(pfad, lambda ziel: ziel.write_bytes(daten))


def voreinstellung_palette(voreinstellung: Voreinstellung, datei: str | Path) -> Path | None:
    """Pfad der Palettendatei; ein relativer gilt ab dem Ordner der Voreinstellung."""
    angabe = str(voreinstellung.werte.get("palette_pfad") or "")
    if not angabe:
        return None
    pfad = Path(angabe)
    return pfad if pfad.is_absolute() else Path(datei).parent / pfad


def raster_waehlen(bild: np.ndarray, e: Einstellungen, erkannt: Raster | None = None) -> Raster:
    """Das Raster, mit dem ``verarbeiten`` die Vorlage zerlegt.

    ``erkannt`` gilt nur bei automatischer Erkennung und erspart sie dann.
    """
    _pruefe_bild(bild)
    h, w = bild.shape[:2]
    if e.automatisch and not (e.block is None and e.ziel_breite is None and e.ziel_hoehe is None):
        raise PixelkornFehler(
            "Automatische Rastererkennung und feste Größe (Breite, Höhe oder Block) "
            "schließen sich aus.",
            "Automatic grid detection and a fixed size (width, height or block) "
            "exclude each other.",
        )
    form = e.modus.pixelform if e.modus is not None else (1, 1)
    # Ein erweiterter Umriss setzt danach 1 px je Seite an; das fertige Bild muss
    # trotzdem in die Auflösung des Modus passen.
    rand = 2 if e.umriss_farbe is not None and e.umriss_erweitern else 0
    if e.modus is not None and rand and (e.modus.breite <= rand or e.modus.hoehe <= rand):
        raise PixelkornFehler(
            f"Der Modus zeigt nur {e.modus.breite} × {e.modus.hoehe} Pixel – zu klein, um das "
            "Bild für den Umriss zu erweitern.",
            f"The mode shows only {e.modus.breite} × {e.modus.hoehe} pixels – too small to grow "
            "the image for the outline.",
        )
    if e.automatisch:
        raster = erkannt if erkannt is not None else raster_erkennen(bild, e.seed)
    elif e.block is not None:
        raster = raster_aus_blockgroesse(w, h, e.block, form)
    elif e.ziel_breite is not None or e.ziel_hoehe is not None:
        raster = raster_aus_zielgroesse(w, h, e.ziel_breite, e.ziel_hoehe, form)
    elif e.modus is not None:
        return raster_einpassen(w, h, e.modus, rand)
    else:
        raise PixelkornFehler(
            "Zielbreite, Zielhöhe, Blockgröße, Erkennung oder ein Systemprofil angeben.",
            "Give a target width, target height, block size, detection or a system profile.",
        )
    if e.modus is not None and (
        raster.spalten + rand > e.modus.breite or raster.zeilen + rand > e.modus.hoehe
    ):
        mit_umriss = " mit erweitertem Umriss" if rand else ""
        with_outline = " with the grown outline" if rand else ""
        raise PixelkornFehler(
            f"Das Ergebnis wäre{mit_umriss} {raster.spalten + rand} × {raster.zeilen + rand} "
            f"Pixel, der Modus zeigt höchstens {e.modus.breite} × {e.modus.hoehe} – kleiner "
            "rechnen oder ins Profil einpassen.",
            f"The result would be {raster.spalten + rand} × {raster.zeilen + rand} pixels"
            f"{with_outline}, the mode shows at most {e.modus.breite} × {e.modus.hoehe} – "
            "compute smaller or fit into the profile.",
        )
    return raster


def raster_einpassen(breite: int, hoehe: int, modus: Modus, rand: int = 0) -> Raster:
    """Größtes Raster, das in die Auflösung des Modus passt und auf seinem Bildschirm
    das Seitenverhältnis der Vorlage behält; nie mehr Zellen als Vorlagenpixel.

    ``rand`` hält je Achse so viele Pixel frei, etwa für einen erweiterten Umriss."""
    a, b = modus.pixelform
    platz_b, platz_h = modus.breite - rand, modus.hoehe - rand
    if platz_b < 1 or platz_h < 1:
        raise PixelkornFehler(
            f"Der Modus zeigt nur {modus.breite} × {modus.hoehe} Pixel – kein Platz für einen "
            f"Rand von {rand} Pixeln.",
            f"The mode shows only {modus.breite} × {modus.hoehe} pixels – no room for a "
            f"margin of {rand} pixels.",
        )
    # Zeilen, wenn die volle Breite genutzt wird; passt das nicht, bestimmt die Höhe.
    zeilen = platz_b * a * hoehe / (breite * b)
    if zeilen <= platz_h:
        spalten = float(platz_b)
    else:
        zeilen = float(platz_h)
        spalten = platz_h * b * breite / (hoehe * a)
    teiler = max(1.0, spalten / breite, zeilen / hoehe)
    spalten = min(breite, max(1, round(spalten / teiler)))
    zeilen = min(hoehe, max(1, round(zeilen / teiler)))
    return Raster(_kanten(breite, spalten), _kanten(hoehe, zeilen))


def verkleinert(bild: np.ndarray, e: Einstellungen, erkannt: Raster | None = None) -> np.ndarray:
    """Die Vorlage im echten Raster vor der Farbwahl: vorbereitet, verkleinert, mit
    harter Transparenz. Grundlage einer gemeinsamen Palette für mehrere Bilder."""
    raster = raster_waehlen(bild, e, erkannt)
    # Das Raster kommt aus der unveränderten Vorlage: Die Vorbereitung ändert
    # keine Geometrie, und so bleibt die Erkennung bei jedem Regler gleich.
    bild = vorbereiten(bild, e.helligkeit, e.kontrast, e.saettigung, e.schaerfe)
    verfahren = e.verkleinern or ("mehrheit" if e.automatisch else "mittelwert")
    klein = verkleinern(bild, raster, verfahren)
    # Die harte Transparenz kommt vor die Farbwahl, damit halbdurchsichtige
    # Kantenpixel die Palette nicht mitbestimmen.
    if e.transparenz_schwelle is not None:
        klein = harte_transparenz(klein, e.transparenz_schwelle)
    if not (klein[..., 3] > 0).any():
        raise PixelkornFehler(
            "Das Ergebnis hat keine sichtbaren Pixel – Transparenz-Schwelle senken?",
            "The result has no visible pixels – lower the transparency threshold?",
        )
    return klein


HINWEIS_ECKEN_DURCHSICHTIG = (
    "Eckfarbe: Alle vier Ecken sind schon durchsichtig, nichts wurde geändert.",
    "Corner colour: all four corners are already transparent, nothing was changed.",
)
HINWEIS_NICHTS_DURCHSICHTIG = (
    "Hintergrund: Keine Fläche wurde durchsichtig – die Farbe berührt den Rand nicht.",
    "Background: no area became transparent – the colour does not touch the edge.",
)


def verarbeiten(
    bild: np.ndarray,
    e: Einstellungen,
    erkannt: Raster | None = None,
    hinweise: list[tuple[str, str]] | None = None,
    unterpaletten_aus: list[np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Vorlage → Pixel-Art im echten Raster; liefert Bild und genutzte Palette.

    ``erkannt`` ist ein schon erkanntes Raster derselben Vorlage: Die Oberfläche
    reicht es durch, damit ein Farbregler nicht die Erkennung neu anstößt.
    ``hinweise`` bekommt (deutsch, englisch) für Einstellungen, die nichts bewirkt
    haben, damit Oberfläche und Kommandozeile sie nennen können.
    ``unterpaletten_aus`` bekommt bei Modi mit Kachelregel die Unterpaletten (Zeilen mit
    Palettennummern, siehe ``kacheln_waehlen``); die Kachelformate brauchen sie.
    """
    if e.modus is not None and e.palette is not None:
        raise PixelkornFehler(
            "Systemprofil und feste Palette schließen sich aus.",
            "A system profile and a fixed palette exclude each other.",
        )
    klein = verkleinert(bild, e, erkannt)
    umrissfarbe = e.umriss_farbe
    kacheln = e.modus.kacheln if e.modus is not None else None
    # Ein erweiterter Umriss setzt später 1 px Rand an; Kachelwahl und Dithering rechnen
    # gleich im Raster des fertigen Bildes, sonst lägen die Kachelgrenzen 1 px daneben.
    rand = 1 if umrissfarbe is not None and e.umriss_erweitern else 0
    gepolstert = np.pad(klein, ((rand, rand), (rand, rand), (0, 0))) if kacheln else klein
    if e.modus is not None:
        if umrissfarbe is not None:
            # Auch der Umriss nimmt eine Farbe, die der Modus zeigen kann, und
            # belegt einen der gleichzeitigen Plätze.
            umrissfarbe = tuple(farben_einrasten(np.array([umrissfarbe], np.uint8), e.modus)[0])
        if kacheln is not None:
            palette, unterpaletten = kacheln_waehlen(gepolstert, e.modus, e.seed, umrissfarbe)
        else:
            frei = 1 if umrissfarbe is not None and e.modus.palette is None else 0
            palette = modus_palette(klein, e.modus, e.seed, frei)
    elif e.palette is not None:
        palette = e.palette
    else:
        palette = kmeans_palette(klein, e.farben, e.seed)
    zellen = e.modus.zellen if e.modus is not None else None
    ham = e.modus.ham if e.modus is not None else 0
    apple = e.modus is not None and e.modus.apple_hires
    if zellen is not None:
        klein = zellen_anwenden(klein, palette, zellen, e.dithering, e.dither_staerke)
    elif apple:
        klein = apple_anwenden(klein, palette, e.dithering, e.dither_staerke)
    elif ham:
        klein = ham_anwenden(klein, palette, ham, e.modus.bits[0], e.dithering, e.dither_staerke)
    elif kacheln is not None:
        erlaubt = kacheln_farben(gepolstert, palette, unterpaletten, kacheln)
        erlaubt = erlaubt[rand : rand + klein.shape[0], rand : rand + klein.shape[1]]
        klein = dithern(klein, palette, e.dithering, e.dither_staerke, erlaubt)
    else:
        klein = dithern(klein, palette, e.dithering, e.dither_staerke)
    if e.einzelpixel:
        klein = einzelpixel_entfernen(klein)
    # Vor dem Umriss, damit er das Sprite statt des Hintergrunds umschließt.
    hintergrund = (
        eckfarbe(klein)
        if e.hintergrund_auto
        else None
        if e.hintergrund_farbe is None
        else naechste_bildfarbe(klein, e.hintergrund_farbe)
    )
    if e.hintergrund_auto and hintergrund is None and hinweise is not None:
        hinweise.append(HINWEIS_ECKEN_DURCHSICHTIG)
    if hintergrund is not None:
        vorher = int((klein[..., 3] > 0).sum())
        klein = farbe_transparent(klein, hintergrund, e.hintergrund_nur_rand)
        if int((klein[..., 3] > 0).sum()) == vorher and hinweise is not None:
            hinweise.append(HINWEIS_NICHTS_DURCHSICHTIG)
        if not (klein[..., 3] > 0).any():
            raise PixelkornFehler(
                "Das Ergebnis hat keine sichtbaren Pixel – der Hintergrund war die einzige Farbe.",
                "The result has no visible pixels – the background was the only colour.",
            )
        uebrig = klein[..., :3][klein[..., 3] > 0]
        noch_da = (uebrig == np.asarray(hintergrund, np.uint8)).all(axis=1).any()
        # Mit Zellen, Kacheln, HAM und Apple II zeigen Nummern in die Palette; sie
        # bleibt ganz.
        if not noch_da and zellen is None and kacheln is None and not ham and not apple:
            palette = palette[~(palette == np.asarray(hintergrund, np.uint8)).all(axis=1)]
    if umrissfarbe is not None:
        klein = umriss(klein, umrissfarbe, e.umriss_erweitern)
        farbe = np.asarray(umrissfarbe, np.uint8)
        if not (palette == farbe).all(axis=1).any():
            palette = np.vstack([palette, farbe])
    nachgesetzt = e.einzelpixel or umrissfarbe is not None
    if zellen is not None and nachgesetzt:
        # Filter und Umriss setzen Farben ohne Blick auf die Zellen; ein zweiter Durchgang
        # stellt die Grenze wieder her und lässt Zellen, die sie einhalten, unverändert.
        klein = zellen_anwenden(klein, palette, zellen)
    if kacheln is not None and nachgesetzt:
        # Wie bei den Zellen: Jede Kachel bekommt wieder genau eine Unterpalette.
        erlaubt = kacheln_farben(klein, palette, unterpaletten, kacheln)
        klein = dithern(klein, palette, "aus", 1.0, erlaubt)
    if ham and (nachgesetzt or hintergrund is not None):
        # Wie bei den Zellen: Pixel, die die Regel schon erreicht, bleiben stehen. Auch
        # durchsichtige Pixel zählen hier mit, denn die Hardware zeigt sie.
        klein = ham_anwenden(klein, palette, ham, e.modus.bits[0])
    if apple and (nachgesetzt or hintergrund is not None):
        # Wie bei HAM; auch durchsichtige Pixel zeigt die Hardware.
        deckend = klein.copy()
        deckend[..., 3] = 255
        klein = np.concatenate([apple_anwenden(deckend, palette)[..., :3], klein[..., 3:4]], -1)
    if e.auf_inhalt_rand is not None:
        # Apple II: zwei Bytes, damit Bytegrenzen und Spaltenlage (Farbe) bleiben.
        raster = (
            (zellen.breite, zellen.hoehe)
            if zellen is not None
            else (kacheln.breite, kacheln.hoehe)
            if kacheln is not None
            else (2 * APPLE_PUNKTE, 1)
            if apple
            else (1, 1)
        )
        klein = auf_inhalt_zuschneiden(klein, e.auf_inhalt_rand, raster, nur_senkrecht=bool(ham))
    if kacheln is not None and unterpaletten_aus is not None:
        unterpaletten_aus.append(unterpaletten)
    return klein, palette


# ---------------------------------------------------------------------------
# Stapel: gemeinsame Palette und Sprite-Sheet
# ---------------------------------------------------------------------------

MAX_SHEET_SEITE = 8192
MAX_SHEET_SPALTEN = 1000
MAX_SHEET_ABSTAND = 256
MAX_STAPEL = 1000


def gemeinsame_palette(kleine: Sequence[np.ndarray], anzahl: int, seed: int = 0) -> np.ndarray:
    """Eine Palette für alle Bilder eines Stapels: k-means über die Pixel aller
    verkleinerten Bilder (siehe ``verkleinert``). Bei einem Bild dasselbe wie
    ``kmeans_palette``."""
    if not kleine:
        raise PixelkornFehler(
            "Für eine gemeinsame Palette fehlt ein Bild.",
            "A shared palette needs at least one image.",
        )
    if anzahl < 1:
        raise PixelkornFehler(
            "Die Palette braucht mindestens eine Farbe.", "The palette needs at least one colour."
        )
    teile = []
    for klein in kleine:
        _pruefe_bild(klein)
        teile.append(_sichtbare_farben(klein))
    farben = np.concatenate([f for f, _ in teile])
    if len(farben) == 0:
        raise PixelkornFehler(
            "Die Bilder haben keine sichtbaren Pixel.", "The images have no visible pixels."
        )
    farben, inverse = _rgb_eindeutig(farben)
    gewicht = np.bincount(inverse, weights=np.concatenate([g for _, g in teile]))
    if len(farben) <= anzahl:
        return _nach_helligkeit(farben)
    punkte = srgb_zu_oklab(farben)
    zentren = _kmeans_plusplus(punkte, gewicht, anzahl, np.random.default_rng(seed))
    zentren = _kmeans_schleife(punkte, gewicht, zentren, 50)
    return _nach_helligkeit(np.unique(oklab_zu_srgb(zentren), axis=0))


def sheet_anordnen(
    groessen: Sequence[tuple[int, int]], spalten: int, abstand: int = 0
) -> tuple[tuple[int, int], list[tuple[int, int]]]:
    """Größe des Sprite-Sheets und linke obere Ecke je Bild.

    ``groessen`` sind (Breite, Höhe); jede Zelle ist so groß wie das größte Bild.
    """
    if not groessen:
        raise PixelkornFehler(
            "Das Sprite-Sheet braucht mindestens ein Bild.",
            "The sprite sheet needs at least one image.",
        )
    if not 1 <= spalten <= MAX_SHEET_SPALTEN:
        raise PixelkornFehler(
            f"Spalten: bitte eine ganze Zahl von 1 bis {MAX_SHEET_SPALTEN}.",
            f"Columns: please a whole number from 1 to {MAX_SHEET_SPALTEN}.",
        )
    if not 0 <= abstand <= MAX_SHEET_ABSTAND:
        raise PixelkornFehler(
            f"Abstand: bitte eine ganze Zahl von 0 bis {MAX_SHEET_ABSTAND}.",
            f"Spacing: please a whole number from 0 to {MAX_SHEET_ABSTAND}.",
        )
    spalten = min(spalten, len(groessen))
    zeilen = -(-len(groessen) // spalten)
    zelle_b = max(b for b, _ in groessen)
    zelle_h = max(h for _, h in groessen)
    breite = spalten * zelle_b + (spalten - 1) * abstand
    hoehe = zeilen * zelle_h + (zeilen - 1) * abstand
    if max(breite, hoehe) > MAX_SHEET_SEITE:
        raise PixelkornFehler(
            f"Das Sprite-Sheet wäre {breite} × {hoehe} Pixel groß, höchstens {MAX_SHEET_SEITE} "
            "je Seite gehen – andere Spaltenzahl, weniger Vergrößerung oder weniger Bilder.",
            f"The sprite sheet would be {breite} × {hoehe} pixels, at most {MAX_SHEET_SEITE} "
            "per side are allowed – other column count, less scaling or fewer images.",
        )
    ecken = [
        ((i % spalten) * (zelle_b + abstand), (i // spalten) * (zelle_h + abstand))
        for i in range(len(groessen))
    ]
    return (breite, hoehe), ecken


def sheet_bauen(
    bilder: Sequence[np.ndarray],
    spalten: int,
    abstand: int = 0,
    faktoren: tuple[int, int] = (1, 1),
) -> tuple[np.ndarray, list[tuple[int, int, int, int]]]:
    """Legt die Bilder, um ``faktoren`` (x, y) vergrößert, zeilenweise in ein Sheet.

    Liefert das Sheet und je Bild (x, y, Breite, Höhe). Die Größe steht vor dem
    Vergrößern fest: Ein zu großes Sheet scheitert, bevor Speicher belegt wird.
    """
    fx, fy = faktoren
    for bild in bilder:
        _pruefe_bild(bild)
    groessen = [(b.shape[1] * fx, b.shape[0] * fy) for b in bilder]
    (breite, hoehe), ecken = sheet_anordnen(groessen, spalten, abstand)
    sheet = np.zeros((hoehe, breite, 4), np.uint8)
    rahmen = []
    for bild, (x, y), (w, h) in zip(bilder, ecken, groessen, strict=True):
        sheet[y : y + h, x : x + w] = vergroessern(bild, fx, fy)
        rahmen.append((x, y, w, h))
    return sheet, rahmen


def sheet_daten(
    bildname: str,
    groesse: tuple[int, int],
    namen: Sequence[str],
    rahmen: Sequence[tuple[int, int, int, int]],
) -> dict:
    """Koordinaten für Spiel-Engines; Aufbau in docs/stapel.md."""
    return {
        "bild": bildname,
        "breite": groesse[0],
        "hoehe": groesse[1],
        "bilder": [
            {"name": name, "x": x, "y": y, "breite": w, "hoehe": h}
            for name, (x, y, w, h) in zip(namen, rahmen, strict=True)
        ],
    }


def sheet_json_speichern(daten: dict, pfad: str | Path) -> None:
    # Einzelne Surrogate aus Dateinamen werden zu „?“ statt den Stapel abzubrechen.
    inhalt = json.dumps(daten, ensure_ascii=False, indent=2) + "\n"
    sicher_schreiben(pfad, lambda ziel: ziel.write_text(inhalt, encoding="utf-8", errors="replace"))


# ---------------------------------------------------------------------------
# Kommandozeile
# ---------------------------------------------------------------------------


def _hexfarbe(text: str) -> tuple[int, int, int]:
    inhalt = text.strip().removeprefix("#")
    if len(inhalt) != 6:
        raise argparse.ArgumentTypeError(f"keine Farbe im Format RRGGBB: {text!r}")
    try:
        return tuple(int(inhalt[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError as fehler:
        raise argparse.ArgumentTypeError(f"keine Farbe im Format RRGGBB: {text!r}") from fehler


def _hintergrund(text: str) -> tuple[int, int, int] | str:
    return "auto" if text.strip().lower() == "auto" else _hexfarbe(text)


def _inhalt_rand(text: str) -> int | None:
    if text.strip().lower() == "aus":
        return None
    try:
        return _zahl_im_bereich(0, MAX_INHALT_RAND)(text)
    except argparse.ArgumentTypeError as fehler:
        raise argparse.ArgumentTypeError(
            f"RAND muss 0 bis {MAX_INHALT_RAND} oder aus sein: {text!r}"
        ) from fehler


def _blockgroesse(text: str) -> float:
    try:
        block = float(text)
    except ValueError as fehler:
        raise argparse.ArgumentTypeError(f"keine Zahl: {text!r}") from fehler
    if not (math.isfinite(block) and block >= 1):
        raise argparse.ArgumentTypeError(
            f"die Blockgröße muss eine endliche Zahl ab 1 sein: {text}"
        )
    return block


def _zuschnitt(text: str) -> tuple[int, int, int, int]:
    teile = text.split(",")
    try:
        werte = tuple(int(t) for t in teile)
    except ValueError as fehler:
        raise argparse.ArgumentTypeError(f"kein Zuschnitt im Format X,Y,B,H: {text!r}") from fehler
    if len(werte) != 4:
        raise argparse.ArgumentTypeError(f"kein Zuschnitt im Format X,Y,B,H: {text!r}")
    return werte


def _faktor(text: str) -> float:
    try:
        faktor = float(text)
    except ValueError as fehler:
        raise argparse.ArgumentTypeError(f"keine Zahl: {text!r}") from fehler
    if not (math.isfinite(faktor) and FAKTOR_MIN <= faktor <= FAKTOR_MAX):
        raise argparse.ArgumentTypeError(
            f"{text} liegt nicht zwischen {FAKTOR_MIN:g} und {FAKTOR_MAX:g}"
        )
    return faktor


def _zahl_im_bereich(unten: int, oben: int):
    def pruefen(text: str) -> int:
        try:
            zahl = int(text)
        except ValueError as fehler:
            raise argparse.ArgumentTypeError(f"keine ganze Zahl: {text!r}") from fehler
        if not unten <= zahl <= oben:
            raise argparse.ArgumentTypeError(f"{zahl} liegt nicht zwischen {unten} und {oben}")
        return zahl

    return pruefen


class _ProfileZeigen(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, default=argparse.SUPPRESS, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        for profil in EINGEBAUTE_PROFILE:
            print(f"{profil.kennung}  {profil.name}")
            for nummer, modus in enumerate(profil.modi, 1):
                regel = modus.regel()
                zusatz = f"  ({regel})" if regel else ""
                print(f"    {profil.kennung}:{nummer}  {modus.name}{zusatz}")
        parser.exit()


def _kontrast_melden(palette: np.ndarray) -> None:
    paare = kontrast_paare(palette)
    print(f"  Kontrast: {len(paare)} Farbpaare unter {KONTRAST_GRENZE:g}:1")
    for a, b, wert in paare[:KONTRAST_LISTE]:
        print(f"    #{_hex6(a)} / #{_hex6(b)}  {wert:.2f}:1")
    if len(paare) > KONTRAST_LISTE:
        print(f"    … und {len(paare) - KONTRAST_LISTE} weitere")


def _farben_im_bild(bild: np.ndarray) -> int:
    return len(_sichtbare_farben(bild)[0])


def _hex6(rgb: Sequence[int]) -> str:
    return "".join(f"{int(k):02x}" for k in rgb)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pixelkern",
        description=f"{APP_NAME} {APP_VERSION} – verwandelt Bildvorlagen in echte Pixel-Art.",
    )
    p.add_argument("eingaben", nargs="+", type=Path, help="Bilddatei(en)")
    p.add_argument(
        "-o",
        "--ausgabe",
        type=Path,
        help="Zieldatei (bei einer Eingabe) oder Zielordner; Vorgabe: neben der Vorlage "
        "als <Name>_pixelkorn.png",
    )
    # Pflicht ist eine Rasterangabe nur ohne --profil; das prüft main.
    raster = p.add_mutually_exclusive_group()
    raster.add_argument("--breite", type=_zahl_im_bereich(1, 4096), help="Zielbreite in Pixeln")
    raster.add_argument("--hoehe", type=_zahl_im_bereich(1, 4096), help="Zielhöhe in Pixeln")
    raster.add_argument("--block", type=_blockgroesse, help="Blockgröße in Vorlagenpixeln")
    raster.add_argument(
        "--auto", action="store_true", help="Raster eines Bildes im Pixel-Look erkennen"
    )
    vorbereitung = p.add_argument_group(
        "Vorbereiten", f"Faktoren von {FAKTOR_MIN:g} bis {FAKTOR_MAX:g}; 1 lässt unverändert"
    )
    for name, hilfe in (
        ("helligkeit", "Helligkeit"),
        ("kontrast", "Kontrast"),
        ("saettigung", "Sättigung (0 = grau)"),
        ("schaerfe", "Schärfe (unter 1 weicher)"),
    ):
        vorbereitung.add_argument(f"--{name}", type=_faktor, default=1.0, help=hilfe)
    p.add_argument(
        "--verkleinern",
        choices=VERKLEINERN,
        help="Vorgabe: mehrheit bei --auto, sonst mittelwert",
    )
    farben = p.add_mutually_exclusive_group()
    farben.add_argument(
        "--farben", type=_zahl_im_bereich(2, 256), help="Farbzahl für k-means (Vorgabe 16)"
    )
    farben.add_argument("--palette", type=Path, help="feste Palette (.gpl/.hex/.pal/.ase)")
    farben.add_argument(
        "--profil",
        metavar="SYSTEM[:MODUS]",
        help="Systemprofil, z. B. cga:2 oder eigene.json:1; passt ohne Rasterangabe "
        "in die Auflösung ein",
    )
    p.add_argument("--profile", action=_ProfileZeigen, help="eingebaute Profile auflisten")
    p.add_argument("--seed", type=int, default=0, help="Startwert für k-means")
    p.add_argument("--dithering", choices=DITHERING, default="aus", help="Vorgabe: aus")
    p.add_argument(
        "--dither-staerke",
        type=_zahl_im_bereich(0, 100),
        default=100,
        metavar="PROZENT",
        help="Stärke des Ditherings in Prozent (Vorgabe 100)",
    )
    p.add_argument(
        "--transparenz",
        type=_zahl_im_bereich(1, 255),
        metavar="SCHWELLE",
        help="harte Transparenz ab dieser Deckkraft",
    )
    p.add_argument("--einzelpixel", action="store_true", help="Einzelpixel entfernen")
    p.add_argument(
        "--zuschnitt",
        type=_zuschnitt,
        metavar="X,Y,B,H",
        help="vor allem anderen auf dieses Rechteck zuschneiden (Pixel der Vorlage)",
    )
    p.add_argument(
        "--kontrast-pruefen",
        action="store_true",
        help=f"Farbpaare der Palette unter {KONTRAST_GRENZE:g}:1 Kontrast (WCAG) melden",
    )
    p.add_argument("--umriss", type=_hexfarbe, metavar="RRGGBB", help="1-px-Umriss")
    p.add_argument(
        "--umriss-erweitern", action="store_true", help="Bild für den Umriss um 1 px erweitern"
    )
    p.add_argument(
        "--transparent",
        type=_hintergrund,
        metavar="RRGGBB|auto",
        help="diese Ergebnisfarbe (die nächstliegende) durchsichtig machen; "
        "auto: die häufigste Eckfarbe",
    )
    rand = p.add_mutually_exclusive_group()
    rand.add_argument(
        "--nur-rand",
        dest="nur_rand",
        action="store_true",
        default=None,
        help="mit --transparent nur Flächen, die zusammenhängend den Bildrand berühren (Vorgabe)",
    )
    rand.add_argument(
        "--ueberall",
        dest="nur_rand",
        action="store_false",
        default=None,
        help="mit --transparent die Farbe überall durchsichtig machen, auch im Motiv",
    )
    p.add_argument(
        "--auf-inhalt",
        type=_inhalt_rand,
        metavar="RAND|aus",
        help=f"durchsichtigen Rand wegschneiden, RAND Pixel (0–{MAX_INHALT_RAND}) stehen "
        "lassen; aus: nicht zuschneiden",
    )
    p.add_argument(
        "--skalieren", type=_zahl_im_bereich(1, 64), default=1, help="ganzzahlig vergrößern"
    )
    p.add_argument(
        "--bildschirm",
        action="store_true",
        help="jedes Pixel in der Pixelform des Systems vergrößern statt quadratisch",
    )
    p.add_argument("--indiziert", action="store_true", help="als indiziertes PNG speichern")
    p.add_argument(
        "--format",
        type=str.lower,
        choices=("png", *SYSTEMFORMATE),
        help="im Format des Systems speichern (braucht --profil); ohne Angabe entscheidet "
        "die Endung von --ausgabe",
    )
    p.add_argument(
        "--palette-speichern",
        type=Path,
        metavar="DATEI",
        help="genutzte Palette speichern (.gpl/.hex/.pal/.ase)",
    )
    p.add_argument(
        "--voreinstellung",
        type=Path,
        metavar="DATEI",
        help="Werte aus einer Voreinstellung (.json); weitere Angaben haben Vorrang",
    )
    crt = p.add_argument_group("CRT")
    crt.add_argument(
        "--crt",
        action="store_true",
        help=f"Einzelbilder im Röhrenlook speichern, mindestens {CRT_MIN_FAKTOR}-fach vergrößert",
    )
    crt.add_argument(
        "--crt-scanlines",
        type=_zahl_im_bereich(0, 100),
        default=CRT_VORGABEN["scanlines"],
        metavar="PROZENT",
        help=f"Stärke der Scanlines (Vorgabe {CRT_VORGABEN['scanlines']})",
    )
    crt.add_argument(
        "--crt-maske",
        choices=CRT_MASKEN,
        default=CRT_VORGABEN["maske"],
        help=f"Leuchtmaske (Vorgabe {CRT_VORGABEN['maske']})",
    )
    crt.add_argument(
        "--crt-leuchten",
        type=_zahl_im_bereich(0, 100),
        default=CRT_VORGABEN["leuchten"],
        metavar="PROZENT",
        help=f"weiches Leuchten heller Stellen (Vorgabe {CRT_VORGABEN['leuchten']})",
    )
    stapel = p.add_argument_group("Stapel")
    stapel.add_argument(
        "--gemeinsame-palette",
        action="store_true",
        help="eine Palette für alle Eingaben (nur bei freier Farbzahl)",
    )
    stapel.add_argument(
        "--sheet",
        type=Path,
        metavar="DATEI",
        help="alle Ergebnisse als Sprite-Sheet (.png), Koordinaten als .json daneben",
    )
    stapel.add_argument(
        "--sheet-spalten",
        type=_zahl_im_bereich(1, MAX_SHEET_SPALTEN),
        default=8,
        metavar="N",
        help="Spalten im Sprite-Sheet (Vorgabe 8)",
    )
    stapel.add_argument(
        "--sheet-abstand",
        type=_zahl_im_bereich(0, MAX_SHEET_ABSTAND),
        default=0,
        metavar="PX",
        help="Abstand zwischen den Bildern im Sprite-Sheet (Vorgabe 0)",
    )
    stapel.add_argument(
        "--nur-sheet", action="store_true", help="nur das Sprite-Sheet, keine Einzelbilder"
    )
    p.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    return p


def _gegebene_angaben(argv: Sequence[str] | None) -> set[str]:
    """Die Angaben, die wirklich in der Befehlszeile stehen; Vorgaben zählen nicht."""
    parser = _parser()
    for aktion in parser._actions:
        aktion.default = argparse.SUPPRESS
    return set(vars(parser.parse_args(argv)))


PROFIL_ORDNER = "profile"
_RASTER_ANGABEN = {"breite", "hoehe", "block", "auto"}
_FARB_ANGABEN = {"farben", "palette", "profil"}


def _eigenes_profil(kennung: str) -> Profil:
    """Ein eigenes Profil aus dem Ordner „profile“ neben Pixelkorn, wie die Oberfläche
    es kennt. Gesucht wird unter den vorhandenen Dateien, nie über einen Pfad aus der
    Voreinstellung."""
    basis = Path(sys.executable if getattr(sys, "frozen", False) else __file__)
    ordner = basis.resolve().parent / PROFIL_ORDNER
    try:
        with os.scandir(ordner) as liste:
            treffer = next(
                (
                    Path(e.path)
                    for e in itertools.islice(liste, 1000)
                    if e.name.lower().endswith(".json") and e.name[:-5].lower() == kennung
                ),
                None,
            )
    except FileNotFoundError:
        treffer = None
    except OSError as fehler:
        grund = lesbar(str(fehler))
        raise PixelkornFehler(
            f"Der Ordner „{PROFIL_ORDNER}“ ist nicht lesbar ({grund}).",
            f"The folder “{PROFIL_ORDNER}” is not readable ({grund}).",
        ) from fehler
    if treffer is None:
        name = lesbar(kennung)
        raise PixelkornFehler(
            f"Systemprofil „{name}“ gibt es nicht – weder eingebaut noch im Ordner "
            f"„{PROFIL_ORDNER}“.",
            f"System profile “{name}” does not exist – neither built in nor in the folder "
            f"“{PROFIL_ORDNER}”.",
        )
    return profil_laden(treffer)


def _angaben_einstellungen(
    args: argparse.Namespace, gegeben: set[str]
) -> tuple[Einstellungen, dict | None, Palette | None, tuple[str, str] | None]:
    """Einstellungen aus Voreinstellung und Befehlszeile; Angaben der Befehlszeile
    haben Vorrang. Liefert dazu die Werte der Voreinstellung, die feste Palette und
    einen Hinweis auf unbekannte Werte."""
    werte = None
    feste = None
    hinweis = None
    e = Einstellungen()
    if args.voreinstellung is not None:
        vor = voreinstellung_laden(args.voreinstellung)
        werte = vor.werte
        hinweis = unbekannt_text(vor)
        basis = dict(werte)
        einpassen = basis["raster_modus"] == "einpassen"
        if gegeben & _FARB_ANGABEN:
            # Profil und Palette der Voreinstellung gelten nicht; sie müssen dann
            # weder vorhanden noch gültig sein.
            basis.update(profil="", farben_modus="anzahl", farben="16")
        if gegeben & _RASTER_ANGABEN or (einpassen and not basis["profil"]):
            basis.update(raster_modus="breite", breite="64")
        profile = list(EINGEBAUTE_PROFILE)
        kennung = basis["profil"]
        if kennung and not any(p.kennung == kennung for p in profile):
            profile.append(_eigenes_profil(kennung))
        if basis["farben_modus"] == "palette" and not kennung:
            datei = voreinstellung_palette(vor, args.voreinstellung)
            if datei is not None:
                feste = palette_laden(datei)
        e = einstellungen_aus_werte(basis, feste.farben if feste else None, profile)
        if basis["raster_modus"] != werte["raster_modus"]:
            e.ziel_breite = None  # Platzhalter oben; das Raster kommt aus der Befehlszeile.
    if gegeben & _RASTER_ANGABEN:
        e.ziel_breite, e.ziel_hoehe = args.breite, args.hoehe
        e.block, e.automatisch = args.block, args.auto
    if "farben" in gegeben:
        e.farben, e.palette, e.modus = args.farben, None, None
    if "palette" in gegeben:
        feste = palette_laden(args.palette)
        e.palette, e.modus = feste.farben, None
    if "profil" in gegeben:
        e.modus, e.palette = profil_finden(args.profil)[1], None
    for name in ("helligkeit", "kontrast", "saettigung", "schaerfe", "verkleinern", "seed"):
        if name in gegeben:
            setattr(e, name, getattr(args, name))
    for name in ("dithering", "einzelpixel", "umriss_erweitern"):
        if name in gegeben:
            setattr(e, name, getattr(args, name))
    if "dither_staerke" in gegeben:
        e.dither_staerke = args.dither_staerke / 100
    if "transparenz" in gegeben:
        e.transparenz_schwelle = args.transparenz
    if "umriss" in gegeben:
        e.umriss_farbe = args.umriss
    if "transparent" in gegeben:
        e.hintergrund_auto = args.transparent == "auto"
        e.hintergrund_farbe = None if e.hintergrund_auto else args.transparent
    if "nur_rand" in gegeben:
        if not e.hintergrund_auto and e.hintergrund_farbe is None:
            raise PixelkornFehler(
                "--nur-rand und --ueberall brauchen --transparent "
                "oder eine Voreinstellung mit Hintergrund.",
                "--nur-rand and --ueberall need --transparent or a preset with a background.",
            )
        e.hintergrund_nur_rand = args.nur_rand
    if "auf_inhalt" in gegeben:
        e.auf_inhalt_rand = args.auf_inhalt
    return e, werte, feste if e.palette is not None else None, hinweis


def _vorlage(eingabe: Path, zuschnitt: tuple[int, int, int, int] | None) -> np.ndarray:
    vorlage = bild_laden(eingabe)
    return vorlage if zuschnitt is None else zuschneiden(vorlage, *zuschnitt)


def zielname(eingabe: Path) -> str:
    return f"{eingabe.stem}_pixelkorn.png"


def _zielpfad(eingabe: Path, ausgabe: Path | None) -> Path:
    name = zielname(eingabe)
    if ausgabe is None:
        return eingabe.with_name(name)
    if ausgabe.is_dir():
        return ausgabe / name
    return ausgabe


def _reserviert_speichern(pfad: Path, speichern: Callable[[Path], None]) -> Path:
    """Reserviert einen freien Namen, speichert dorthin und gibt ihn bei Fehler frei."""
    ziel = pfad_reservieren(pfad)
    try:
        speichern(ziel)
    except BaseException:
        reservierung_freigeben(ziel)
        raise
    return ziel


def _konsole_vertraeglich() -> None:
    # Umgeleitete Ausgabe nutzt unter Windows oft cp1252; ein Dateiname mit
    # anderen Zeichen darf dann nicht den Stapel abbrechen.
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _konsole_vertraeglich()
    parser = _parser()
    args = parser.parse_args(argv)
    gegeben = _gegebene_angaben(argv)
    mehrere = len(args.eingaben) > 1
    if len(args.eingaben) > MAX_STAPEL:
        parser.error(f"höchstens {MAX_STAPEL} Eingaben je Stapel")
    if mehrere and args.ausgabe is not None and not args.ausgabe.is_dir() and not args.nur_sheet:
        parser.error("bei mehreren Eingaben muss --ausgabe ein vorhandener Ordner sein")
    if args.voreinstellung is None and not gegeben & (_RASTER_ANGABEN | {"profil"}):
        parser.error(
            "eine der Angaben --breite, --hoehe, --block, --auto, --profil oder "
            "--voreinstellung ist nötig"
        )
    if args.bildschirm and args.profil is None and args.voreinstellung is None:
        parser.error("--bildschirm braucht --profil")
    if args.palette_speichern is not None and (
        args.palette_speichern.suffix.lower() not in PALETTENFORMATE
    ):
        parser.error(f"--palette-speichern braucht eine der Endungen {', '.join(PALETTENFORMATE)}")
    if args.nur_sheet and args.sheet is None:
        parser.error("--nur-sheet braucht --sheet")
    if args.sheet is not None and args.sheet.suffix.lower() != ".png":
        parser.error("--sheet braucht die Endung .png")
    if gegeben & {"crt_scanlines", "crt_maske", "crt_leuchten"} and not args.crt:
        parser.error("--crt-scanlines, --crt-maske und --crt-leuchten brauchen --crt")
    if args.crt and args.nur_sheet:
        parser.error("--crt wirkt nur auf Einzelbilder, nicht mit --nur-sheet")
    if args.crt and args.indiziert:
        parser.error("--crt geht nicht mit --indiziert: Der Röhrenlook hat viele Farbstufen")
    format_angabe = args.format
    if (
        format_angabe is None
        and args.ausgabe is not None
        and not args.ausgabe.is_dir()
        and args.ausgabe.suffix.lower() in _SYSTEM_ENDUNGEN
    ):
        format_angabe = args.ausgabe.suffix.lower()
    if format_angabe == "png":
        format_angabe = None
        if (
            args.ausgabe is not None
            and not args.ausgabe.is_dir()
            and args.ausgabe.suffix.lower() in _SYSTEM_ENDUNGEN
        ):
            print(
                f"Hinweis: --format png speichert ein PNG, auch unter der Endung "
                f"{args.ausgabe.suffix}.",
                file=sys.stderr,
            )
    if format_angabe is not None:
        for angabe, name in (
            ("crt", "--crt"),
            ("indiziert", "--indiziert"),
            ("bildschirm", "--bildschirm"),
            ("nur_sheet", "--nur-sheet"),
        ):
            if getattr(args, angabe):
                parser.error(f"{name} geht nicht mit einem Systemformat")
        if "skalieren" in gegeben and args.skalieren != 1:
            parser.error("--skalieren geht nicht mit einem Systemformat: Es speichert 1 : 1")

    try:
        einstellungen, werte, feste, hinweis = _angaben_einstellungen(args, gegeben)
        skalieren = args.skalieren
        if werte is not None and "skalieren" not in gegeben:
            skalieren = werte_zahl(werte, "skalieren", 1, 64, "skalieren")
    except PixelkornFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1
    if hinweis is not None:
        print(f"Hinweis: {hinweis[0]}", file=sys.stderr)
    modus = einstellungen.modus
    indiziert = args.indiziert or bool(werte is not None and werte["indiziert"])
    if indiziert and args.crt:
        print(
            "Hinweis: Mit --crt wird nicht indiziert gespeichert, obwohl die Voreinstellung "
            "es vorsieht.",
            file=sys.stderr,
        )
        indiziert = False
    bildschirm = args.bildschirm or bool(werte is not None and werte["bildschirm"])
    if args.bildschirm and modus is None:
        parser.error("--bildschirm braucht --profil")
    if bildschirm and modus is None:
        print(
            "Hinweis: Die Pixelform des Systems aus der Voreinstellung gilt nur mit einem "
            "Systemprofil; gespeichert wird mit quadratischen Pixeln.",
            file=sys.stderr,
        )
    bildschirm = bildschirm and modus is not None
    systemformat = None
    if format_angabe is not None:
        try:
            systemformat = systemformat_finden(profil_zum_modus(modus), modus, format_angabe)
        except PixelkornFehler as fehler:
            print(f"Fehler: {fehler}", file=sys.stderr)
            return 1
        if (
            args.ausgabe is not None
            and not args.ausgabe.is_dir()
            and args.ausgabe.suffix.lower() != systemformat.endung
        ):
            print(
                f"Hinweis: Gespeichert wird mit der Endung {systemformat.endung} statt "
                f"„{args.ausgabe.suffix or '(keine)'}“.",
                file=sys.stderr,
            )
        if indiziert or bildschirm or skalieren != 1:
            print(
                "Hinweis: Ein Systemformat speichert 1 : 1 mit den Farbnummern des Systems; "
                "Vergrößerung, Pixelform und indiziertes PNG der Voreinstellung gelten nicht.",
                file=sys.stderr,
            )
            indiziert, bildschirm, skalieren = False, False, 1
    if args.gemeinsame_palette and (modus is not None or einstellungen.palette is not None):
        parser.error("--gemeinsame-palette geht nur mit freier Farbzahl")
    if (
        mehrere
        and args.palette_speichern is not None
        and einstellungen.palette is None
        and not args.gemeinsame_palette
    ):
        parser.error(
            "--palette-speichern geht bei mehreren Eingaben nur mit --palette oder "
            "--gemeinsame-palette"
        )

    # Vorhandene Dateien – auch die Vorlage selbst und gleichnamige Ergebnisse
    # aus anderen Ordnern im selben Stapel – bleiben stehen; belegte Namen
    # bekommen eine Nummer.
    fehlgeschlagen = 0
    eingaben = list(args.eingaben)
    if args.gemeinsame_palette:
        kleine, lesbare = [], []
        for eingabe in eingaben:
            try:
                kleine.append(verkleinert(_vorlage(eingabe, args.zuschnitt), einstellungen))
            except (PixelkornFehler, OSError) as fehler:
                print(f"Fehler bei {eingabe}: {fehler}", file=sys.stderr)
                fehlgeschlagen += 1
                continue
            lesbare.append(eingabe)
        if not kleine:
            return 1
        try:
            einstellungen.palette = gemeinsame_palette(
                kleine, einstellungen.farben, einstellungen.seed
            )
        except PixelkornFehler as fehler:
            print(f"Fehler: {fehler}", file=sys.stderr)
            return 1
        del kleine
        eingaben = lesbare
        print(f"Gemeinsame Palette: {len(einstellungen.palette)} Farben")
    faktoren = (
        bildschirm_faktoren(modus.pixelform, skalieren) if bildschirm else (skalieren, skalieren)
    )
    crt_faktor = faktoren
    if args.crt:
        crt_faktor = crt_faktoren(modus.pixelform if bildschirm else None, skalieren)
        if skalieren < CRT_MIN_FAKTOR:
            print(f"Hinweis: --crt vergrößert mindestens {CRT_MIN_FAKTOR}-fach.", file=sys.stderr)
    palette_offen = args.palette_speichern is not None
    fuer_sheet: list[tuple[str, np.ndarray]] = []
    for eingabe in eingaben:
        try:
            vorlage = _vorlage(eingabe, args.zuschnitt)
            hinweise: list[tuple[str, str]] = []
            unterpaletten: list[np.ndarray] = []
            ergebnis, palette = verarbeiten(
                vorlage, einstellungen, hinweise=hinweise, unterpaletten_aus=unterpaletten
            )
            for text, _englisch in hinweise:
                print(f"Hinweis zu {eingabe}: {text}", file=sys.stderr)
            ziel = None
            if not args.nur_sheet:
                if systemformat is not None:
                    gross = None
                elif args.crt:
                    gross = crt_bild(
                        ergebnis,
                        *crt_faktor,
                        scanlines=args.crt_scanlines,
                        maske=args.crt_maske,
                        leuchten=args.crt_leuchten,
                    )
                else:
                    gross = vergroessern(ergebnis, *faktoren)
                if systemformat is None:
                    ziel = _reserviert_speichern(
                        _zielpfad(eingabe, args.ausgabe),
                        lambda pfad, bild=gross: png_speichern(bild, pfad, indiziert),
                    )
                else:
                    format_hinweise: list[tuple[str, str]] = []
                    pfade = gruppe_reservieren(
                        _zielpfad(eingabe, args.ausgabe).with_suffix(systemformat.endung),
                        systemformat.begleitung,
                    )
                    try:
                        systemformat_speichern(
                            systemformat.kennung,
                            ergebnis,
                            palette,
                            modus,
                            pfade[0],
                            format_hinweise,
                            unterpaletten[0] if unterpaletten else None,
                        )
                    except BaseException:
                        for pfad in pfade:
                            reservierung_freigeben(pfad)
                        raise
                    ziel = pfade[0]
                    if len(pfade) > 1:
                        begleit_namen = ", ".join(pfad.name for pfad in pfade[1:])
                        format_hinweise.append(
                            (f"Begleitdatei: {begleit_namen}", f"Companion file: {begleit_namen}")
                        )
                    for text, _englisch in format_hinweise:
                        print(f"Hinweis zu {eingabe}: {text}", file=sys.stderr)
        except (PixelkornFehler, OSError) as fehler:
            print(f"Fehler bei {eingabe}: {fehler}", file=sys.stderr)
            fehlgeschlagen += 1
            continue
        if args.sheet is not None:
            fuer_sheet.append((eindeutig(eingabe.stem, {n for n, _ in fuer_sheet}), ergebnis))
        groesse = f"{ergebnis.shape[1]} x {ergebnis.shape[0]}"
        if einstellungen.automatisch:
            groesse += f", Raster ca. {vorlage.shape[1] / ergebnis.shape[1]:.1f} px"
        if modus is not None and modus.ham:
            groesse += f", {len(palette)} Grundfarben, {_farben_im_bild(ergebnis)} Farben im Bild"
        elif modus is not None:
            groesse += f", {len(palette)} von {modus.farbzahl} Farben"
        print(f"{eingabe} -> {ziel} ({groesse})" if ziel else f"{eingabe} ({groesse})")
        if args.kontrast_pruefen:
            _kontrast_melden(palette)
        if not palette_offen:
            continue
        neue = Palette(palette, feste.namen if feste else [], eingabe.stem)
        try:
            palettenziel = _reserviert_speichern(
                args.palette_speichern, lambda pfad, p=neue: palette_speichern(p, pfad)
            )
        except (PixelkornFehler, OSError, UnicodeError) as fehler:
            print(
                f"Palette nicht gespeichert ({args.palette_speichern}): {fehler}", file=sys.stderr
            )
            fehlgeschlagen += 1
            continue
        print(f"Palette -> {palettenziel}")
        palette_offen = False
    if fuer_sheet and not _sheet_speichern(args, fuer_sheet, faktoren, indiziert):
        fehlgeschlagen += 1
    return 1 if fehlgeschlagen else 0


def eindeutig(name: str, vergeben: set[str]) -> str:
    """Gleich benannte Vorlagen aus verschiedenen Ordnern werden x, x_2, x_3 …"""
    if name not in vergeben:
        return name
    nummer = 2
    while f"{name}_{nummer}" in vergeben:
        nummer += 1
    return f"{name}_{nummer}"


def gruppe_reservieren(pfad: str | Path, begleitung: Sequence[str]) -> list[Path]:
    """Reserviert ``pfad`` und daneben denselben Namen mit den Endungen ``begleitung``,
    alle mit derselben Nummer (``name_2.ext``, ``name_2.pal`` …), damit zusammengehörige
    Dateien erkennbar zusammenbleiben und keine vorhandene überschrieben wird."""
    pfad = Path(pfad)
    for nummer in range(1, MAX_NUMMER + 1):
        stamm = pfad.stem if nummer == 1 else f"{pfad.stem}_{nummer}"
        haupt = pfad.with_name(stamm + pfad.suffix)
        pfade = [haupt] + [haupt.with_suffix(endung) for endung in begleitung]
        angelegt: list[Path] = []
        try:
            for kandidat in pfade:
                with open(kandidat, "xb"):
                    angelegt.append(kandidat)
            return pfade
        except FileExistsError:
            for kandidat in angelegt:
                reservierung_freigeben(kandidat)
        except BaseException:
            for kandidat in angelegt:
                reservierung_freigeben(kandidat)
            raise
    raise PixelkornFehler(
        f"Keine freie Nummer bis {MAX_NUMMER} für {pfad}",
        f"No free number up to {MAX_NUMMER} for {pfad}",
    )


def paar_reservieren(pfad: Path) -> tuple[Path, Path]:
    """Reserviert ``name.png`` und ``name.json`` mit derselben Nummer, damit die
    Koordinaten erkennbar zum Sheet gehören."""
    bild, json_pfad = gruppe_reservieren(pfad, (".json",))
    return bild, json_pfad


def _sheet_speichern(
    args: argparse.Namespace,
    teile: Sequence[tuple[str, np.ndarray]],
    faktoren: tuple[int, int],
    indiziert: bool,
) -> bool:
    try:
        sheet, rahmen = sheet_bauen(
            [bild for _, bild in teile], args.sheet_spalten, args.sheet_abstand, faktoren
        )
        ziel, koordinaten = paar_reservieren(args.sheet)
    except (PixelkornFehler, OSError) as fehler:
        print(f"Sprite-Sheet nicht gespeichert ({args.sheet}): {fehler}", file=sys.stderr)
        return False
    try:
        png_speichern(sheet, ziel, indiziert)
    except BaseException as fehler:
        reservierung_freigeben(ziel)
        reservierung_freigeben(koordinaten)
        if not isinstance(fehler, (PixelkornFehler, OSError)):
            raise
        print(f"Sprite-Sheet nicht gespeichert ({ziel}): {fehler}", file=sys.stderr)
        return False
    print(f"Sprite-Sheet -> {ziel} ({len(teile)} Bilder)")
    daten = sheet_daten(ziel.name, (sheet.shape[1], sheet.shape[0]), [n for n, _ in teile], rahmen)
    try:
        sheet_json_speichern(daten, koordinaten)
    except BaseException as fehler:
        reservierung_freigeben(koordinaten)
        if not isinstance(fehler, (PixelkornFehler, OSError)):
            raise
        print(f"Koordinaten nicht gespeichert ({koordinaten}): {fehler}", file=sys.stderr)
        return False
    print(f"Koordinaten -> {koordinaten}")
    return True


if __name__ == "__main__":
    sys.exit(main())

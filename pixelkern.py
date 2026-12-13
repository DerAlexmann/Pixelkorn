"""Pixelkorn-Kern: reine Funktionen von der Bildvorlage zur Pixel-Art.

Bilder sind NumPy-Felder (Höhe × Breite × 4, uint8, RGBA), Paletten Felder
(N × 3, uint8). Keine Funktion verändert ihre Eingaben; Ein- und Ausgabe gibt es
nur in den ausdrücklichen Lade- und Speicherfunktionen. Die Oberfläche und die
Kommandozeile bauen darauf auf.

Verarbeitungskette (Schritte nach docs/konzept.md):
2 Raster → 3 Verkleinern → 4 Farben → 6 Aufräumen → 7 Export.
"""

from __future__ import annotations

import argparse
import contextlib
import math
import os
import re
import struct
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

APP_NAME = "Pixelkorn"
APP_VERSION = "0.0.1"

# Palettendateien sind klein; die Grenze schützt vor versehentlich gewählten
# Riesendateien, die sonst vollständig in den Speicher gelesen würden.
MAX_PALETTENDATEI = 1024 * 1024
MAX_INDIZIERT = 256
# Obergrenze für angehängte Nummern (bild_2.png …), damit die Suche endet.
MAX_NUMMER = 9999


class PixelkornFehler(Exception):
    """Fehler mit einer Meldung, die sich direkt dem Anwender zeigen lässt."""


# ---------------------------------------------------------------------------
# Grundlagen
# ---------------------------------------------------------------------------


def _pruefe_bild(bild: np.ndarray) -> None:
    if bild.ndim != 3 or bild.shape[2] != 4 or bild.dtype != np.uint8:
        raise PixelkornFehler(
            f"Erwartet wird ein RGBA-Bild (H × B × 4, uint8), nicht {bild.shape} {bild.dtype}."
        )
    if bild.shape[0] == 0 or bild.shape[1] == 0:
        raise PixelkornFehler("Das Bild ist leer.")


def _pruefe_palette(palette: np.ndarray) -> None:
    if palette.ndim != 2 or palette.shape[1] != 3 or palette.dtype != np.uint8:
        raise PixelkornFehler(
            f"Erwartet wird eine Palette (N × 3, uint8), nicht {palette.shape} {palette.dtype}."
        )
    if len(palette) == 0:
        raise PixelkornFehler("Die Palette ist leer.")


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
# Schritt 2: Raster
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Raster:
    """Zellgrenzen in Bildpixeln: ``kanten_x[i]`` bis ``kanten_x[i+1]`` ist Spalte i.

    Die Grenzen dürfen ungleichmäßig sein – so kann die spätere Rastererkennung
    (Etappe 2) gefundene Zellen direkt übergeben.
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
        raise PixelkornFehler("Das Raster braucht mindestens eine Zelle je Richtung.")
    if zellen > laenge:
        raise PixelkornFehler(
            f"{zellen} Zellen passen nicht in {laenge} Pixel – die Zielgröße ist "
            "größer als die Vorlage."
        )
    return np.round(np.linspace(0, laenge, zellen + 1)).astype(np.int64)


def raster_aus_zielgroesse(
    breite: int, hoehe: int, ziel_breite: int | None = None, ziel_hoehe: int | None = None
) -> Raster:
    """Raster für eine Zielgröße; fehlt eine Seite, folgt sie dem Seitenverhältnis."""
    if ziel_breite is None and ziel_hoehe is None:
        raise PixelkornFehler("Zielbreite oder Zielhöhe angeben.")
    if ziel_breite is None:
        ziel_breite = max(1, round(breite * ziel_hoehe / hoehe))
    if ziel_hoehe is None:
        ziel_hoehe = max(1, round(hoehe * ziel_breite / breite))
    return Raster(_kanten(breite, ziel_breite), _kanten(hoehe, ziel_hoehe))


def raster_aus_blockgroesse(breite: int, hoehe: int, block: float) -> Raster:
    """Raster aus etwa quadratischen Blöcken; Reste verteilen sich gleichmäßig."""
    # Blöcke unter einem Pixel ergäben mehr Zellen als Pixel; die Prüfung fängt
    # zugleich NaN und Unendlich ab, an denen round() sonst scheitert.
    if not (math.isfinite(block) and block >= 1):
        raise PixelkornFehler(f"Die Blockgröße muss eine endliche Zahl ab 1 sein, nicht {block}.")
    return Raster(
        _kanten(breite, max(1, round(breite / block))),
        _kanten(hoehe, max(1, round(hoehe / block))),
    )


def _pruefe_raster(bild: np.ndarray, raster: Raster) -> None:
    for kanten, laenge, achse in (
        (raster.kanten_x, bild.shape[1], "x"),
        (raster.kanten_y, bild.shape[0], "y"),
    ):
        if len(kanten) < 2 or kanten[0] != 0 or kanten[-1] != laenge:
            raise PixelkornFehler(f"Das Raster passt in Richtung {achse} nicht zum Bild.")
        if np.any(np.diff(kanten) <= 0):
            raise PixelkornFehler(f"Das Raster hat in Richtung {achse} leere Zellen.")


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
        f"Unbekanntes Verfahren {verfahren!r}; möglich: {', '.join(VERKLEINERN)}."
    )


def _verkleinern_mittelwert(bild: np.ndarray, raster: Raster) -> np.ndarray:
    # Farben werden mit der Deckkraft gewichtet, damit unsichtbare Pixel
    # (oft schwarz gespeichert) keine dunklen Säume erzeugen.
    alpha = bild[..., 3:4].astype(np.float64)
    werte = np.concatenate([bild[..., :3] * alpha, alpha], axis=-1)

    def summe(feld: np.ndarray) -> np.ndarray:
        feld = np.add.reduceat(feld, raster.kanten_y[:-1], axis=0)
        return np.add.reduceat(feld, raster.kanten_x[:-1], axis=1)

    summen = summe(werte)
    flaeche = np.outer(np.diff(raster.kanten_y), np.diff(raster.kanten_x))[..., None]
    alpha_summe = summen[..., 3:4]
    with np.errstate(invalid="ignore", divide="ignore"):
        rgb = np.where(alpha_summe > 0, summen[..., :3] / alpha_summe, 0.0)
    a = alpha_summe / flaeche
    return np.clip(np.round(np.concatenate([rgb, a], axis=-1)), 0, 255).astype(np.uint8)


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


def _sichtbare_farben(bild: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Eindeutige RGB-Farben sichtbarer Pixel und ihr Gewicht (Anzahl × Deckkraft)."""
    sichtbar = bild[..., 3] > 0
    rgb = bild[..., :3][sichtbar]
    if len(rgb) == 0:
        return np.zeros((0, 3), np.uint8), np.zeros(0)
    farben, inverse = np.unique(rgb, axis=0, return_inverse=True)
    gewicht = np.bincount(inverse.ravel(), weights=bild[..., 3][sichtbar] / 255.0)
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
        raise PixelkornFehler("Die Palette braucht mindestens eine Farbe.")
    farben, gewicht = _sichtbare_farben(bild)
    if len(farben) == 0:
        raise PixelkornFehler("Das Bild hat keine sichtbaren Pixel.")
    if len(farben) <= anzahl:
        return _nach_helligkeit(farben)

    punkte = srgb_zu_oklab(farben)
    zentren = _kmeans_plusplus(punkte, gewicht, anzahl, np.random.default_rng(seed))
    for _ in range(iterationen):
        zuordnung = _abstand2(punkte, zentren).argmin(1)
        summe = np.zeros_like(zentren)
        np.add.at(summe, zuordnung, punkte * gewicht[:, None])
        masse = np.bincount(zuordnung, weights=gewicht, minlength=anzahl)
        neu = zentren.copy()
        belegt = masse > 0
        neu[belegt] = summe[belegt] / masse[belegt, None]
        # Leere Cluster springen zum Punkt, der am schlechtesten vertreten ist.
        for k in np.flatnonzero(~belegt):
            naechster = _abstand2(punkte, neu).min(1)
            neu[k] = punkte[np.argmax(naechster * gewicht)]
        bewegung = np.abs(neu - zentren).max()
        zentren = neu
        if bewegung < 1e-7:
            break
    return _nach_helligkeit(np.unique(oklab_zu_srgb(zentren), axis=0))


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
    farben, inverse = np.unique(bild[..., :3].reshape(-1, 3), axis=0, return_inverse=True)
    naechste = _abstand2(srgb_zu_oklab(farben), srgb_zu_oklab(palette)).argmin(1)
    neu = palette[naechste][inverse.ravel()].reshape(bild.shape[:2] + (3,))
    return np.concatenate([neu, bild[..., 3:4]], axis=-1)


# ---------------------------------------------------------------------------
# Schritt 6: Aufräumen
# ---------------------------------------------------------------------------


def harte_transparenz(bild: np.ndarray, schwelle: int = 128) -> np.ndarray:
    """Deckkraft nur noch 0 oder 255; ab ``schwelle`` deckend."""
    _pruefe_bild(bild)
    if not 1 <= schwelle <= 255:
        raise PixelkornFehler("Die Transparenz-Schwelle muss zwischen 1 und 255 liegen.")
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
    if len(farbe) != 3 or not all(0 <= int(k) <= 255 for k in farbe):
        raise PixelkornFehler("Die Umrissfarbe braucht drei Werte von 0 bis 255.")
    if erweitern:
        bild = np.pad(bild, ((1, 1), (1, 1), (0, 0)))
    deckend = np.pad(bild[..., 3] > 0, 1)
    nachbar = deckend[:-2, 1:-1] | deckend[2:, 1:-1] | deckend[1:-1, :-2] | deckend[1:-1, 2:]
    rand = nachbar & (bild[..., 3] == 0)
    ergebnis = bild.copy()
    ergebnis[rand] = [*map(int, farbe), 255]
    return ergebnis


# ---------------------------------------------------------------------------
# Schritt 7: Export
# ---------------------------------------------------------------------------


def vergroessern(bild: np.ndarray, faktor_x: int, faktor_y: int | None = None) -> np.ndarray:
    """Ganzzahlig vergrößern (Pixelwiederholung); getrennte Faktoren für nicht
    quadratische Bildschirmpixel."""
    _pruefe_bild(bild)
    faktor_y = faktor_x if faktor_y is None else faktor_y
    if faktor_x < 1 or faktor_y < 1:
        raise PixelkornFehler("Der Vergrößerungsfaktor muss mindestens 1 sein.")
    return np.repeat(np.repeat(bild, faktor_y, axis=0), faktor_x, axis=1)


def bild_laden(pfad: str | Path) -> np.ndarray:
    """Bilddatei als RGBA-Feld; die EXIF-Ausrichtung wird angewandt.

    Von Animationen zählt das erste Bild; Farbprofile werden nicht ausgewertet.
    """
    try:
        with Image.open(pfad) as datei:
            datei.seek(0)
            return _nach_rgba(ImageOps.exif_transpose(datei))
    except FileNotFoundError as fehler:
        raise PixelkornFehler(f"Datei nicht gefunden: {pfad}") from fehler
    except Image.DecompressionBombError as fehler:
        raise PixelkornFehler(f"Bild zu groß zum sicheren Laden: {pfad}") from fehler
    except (UnidentifiedImageError, ValueError, SyntaxError) as fehler:
        raise PixelkornFehler(f"Kein lesbares Bild: {pfad}") from fehler


def _nach_rgba(bild: Image.Image) -> np.ndarray:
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
    raise PixelkornFehler(f"Keine freie Nummer bis {MAX_NUMMER} für {pfad}")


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
            f"das Bild hat {len(farben)}."
        )
    h, w = bild.shape[:2]
    rgba = _entpacken(farben)
    palettenbild = Image.frombytes("P", (w, h), inverse.astype(np.uint8).tobytes())
    palettenbild.putpalette(rgba[:, :3].tobytes(), rawmode="RGB")
    optionen = {"transparency": rgba[:, 3].tobytes()} if (rgba[:, 3] < 255).any() else {}
    sicher_schreiben(pfad, lambda ziel: palettenbild.save(ziel, format="PNG", **optionen))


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
            f"möglich: {', '.join(PALETTENFORMATE)}."
        )
    try:
        groesse = pfad.stat().st_size
        if groesse > MAX_PALETTENDATEI:
            raise PixelkornFehler(f"Palettendatei zu groß ({groesse} Bytes): {pfad}")
        daten = pfad.read_bytes()
    except FileNotFoundError as fehler:
        raise PixelkornFehler(f"Datei nicht gefunden: {pfad}") from fehler
    except OSError as fehler:
        raise PixelkornFehler(f"Palettendatei nicht lesbar: {pfad} ({fehler})") from fehler
    leser = {".gpl": _gpl_lesen, ".hex": _hex_lesen, ".pal": _pal_lesen, ".ase": _ase_lesen}
    try:
        palette = leser[endung](daten)
    except (ValueError, struct.error, UnicodeDecodeError) as fehler:
        raise PixelkornFehler(f"Palettendatei beschädigt: {pfad} ({fehler})") from fehler
    except PixelkornFehler as fehler:
        raise PixelkornFehler(f"{pfad}: {fehler}") from fehler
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
            f"möglich: {', '.join(PALETTENFORMATE)}."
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
# Gesamte Kette
# ---------------------------------------------------------------------------


@dataclass
class Einstellungen:
    """Alles, was eine Umwandlung bestimmt; eine Quelle für Oberfläche und Kommandozeile."""

    ziel_breite: int | None = None
    ziel_hoehe: int | None = None
    block: float | None = None
    verkleinern: str = "mittelwert"
    farben: int = 16
    palette: np.ndarray | None = None
    seed: int = 0
    transparenz_schwelle: int | None = None
    einzelpixel: bool = False
    umriss_farbe: tuple[int, int, int] | None = None
    umriss_erweitern: bool = False


def verarbeiten(bild: np.ndarray, e: Einstellungen) -> tuple[np.ndarray, np.ndarray]:
    """Vorlage → Pixel-Art im echten Raster; liefert Bild und genutzte Palette."""
    _pruefe_bild(bild)
    h, w = bild.shape[:2]
    if e.block is not None:
        raster = raster_aus_blockgroesse(w, h, e.block)
    else:
        raster = raster_aus_zielgroesse(w, h, e.ziel_breite, e.ziel_hoehe)
    klein = verkleinern(bild, raster, e.verkleinern)
    # Die harte Transparenz kommt vor die Farbwahl, damit halbdurchsichtige
    # Kantenpixel die Palette nicht mitbestimmen.
    if e.transparenz_schwelle is not None:
        klein = harte_transparenz(klein, e.transparenz_schwelle)
    if not (klein[..., 3] > 0).any():
        raise PixelkornFehler(
            "Das Ergebnis hat keine sichtbaren Pixel – Transparenz-Schwelle senken?"
        )
    palette = e.palette if e.palette is not None else kmeans_palette(klein, e.farben, e.seed)
    klein = palette_anwenden(klein, palette)
    if e.einzelpixel:
        klein = einzelpixel_entfernen(klein)
    if e.umriss_farbe is not None:
        klein = umriss(klein, e.umriss_farbe, e.umriss_erweitern)
        farbe = np.asarray(e.umriss_farbe, np.uint8)
        if not (palette == farbe).all(axis=1).any():
            palette = np.vstack([palette, farbe])
    return klein, palette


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
    raster = p.add_mutually_exclusive_group(required=True)
    raster.add_argument("--breite", type=_zahl_im_bereich(1, 4096), help="Zielbreite in Pixeln")
    raster.add_argument("--hoehe", type=_zahl_im_bereich(1, 4096), help="Zielhöhe in Pixeln")
    raster.add_argument("--block", type=_blockgroesse, help="Blockgröße in Vorlagenpixeln")
    p.add_argument("--verkleinern", choices=VERKLEINERN, default="mittelwert")
    farben = p.add_mutually_exclusive_group()
    farben.add_argument(
        "--farben", type=_zahl_im_bereich(2, 256), default=16, help="Farbzahl für k-means"
    )
    farben.add_argument("--palette", type=Path, help="feste Palette (.gpl/.hex/.pal/.ase)")
    p.add_argument("--seed", type=int, default=0, help="Startwert für k-means")
    p.add_argument(
        "--transparenz",
        type=_zahl_im_bereich(1, 255),
        metavar="SCHWELLE",
        help="harte Transparenz ab dieser Deckkraft",
    )
    p.add_argument("--einzelpixel", action="store_true", help="Einzelpixel entfernen")
    p.add_argument("--umriss", type=_hexfarbe, metavar="RRGGBB", help="1-px-Umriss")
    p.add_argument(
        "--umriss-erweitern", action="store_true", help="Bild für den Umriss um 1 px erweitern"
    )
    p.add_argument(
        "--skalieren", type=_zahl_im_bereich(1, 64), default=1, help="ganzzahlig vergrößern"
    )
    p.add_argument("--indiziert", action="store_true", help="als indiziertes PNG speichern")
    p.add_argument(
        "--palette-speichern",
        type=Path,
        metavar="DATEI",
        help="genutzte Palette speichern (.gpl/.hex/.pal/.ase)",
    )
    p.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    return p


def _zielpfad(eingabe: Path, ausgabe: Path | None) -> Path:
    name = f"{eingabe.stem}_pixelkorn.png"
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
    mehrere = len(args.eingaben) > 1
    if mehrere and args.ausgabe is not None and not args.ausgabe.is_dir():
        parser.error("bei mehreren Eingaben muss --ausgabe ein vorhandener Ordner sein")
    if mehrere and args.palette_speichern is not None and args.palette is None:
        parser.error("--palette-speichern geht bei mehreren Eingaben nur mit --palette")
    if args.palette_speichern is not None and (
        args.palette_speichern.suffix.lower() not in PALETTENFORMATE
    ):
        parser.error(f"--palette-speichern braucht eine der Endungen {', '.join(PALETTENFORMATE)}")

    try:
        feste = palette_laden(args.palette) if args.palette else None
        einstellungen = Einstellungen(
            ziel_breite=args.breite,
            ziel_hoehe=args.hoehe,
            block=args.block,
            verkleinern=args.verkleinern,
            farben=args.farben,
            palette=feste.farben if feste else None,
            seed=args.seed,
            transparenz_schwelle=args.transparenz,
            einzelpixel=args.einzelpixel,
            umriss_farbe=args.umriss,
            umriss_erweitern=args.umriss_erweitern,
        )
    except PixelkornFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    # Vorhandene Dateien – auch die Vorlage selbst und gleichnamige Ergebnisse
    # aus anderen Ordnern im selben Stapel – bleiben stehen; belegte Namen
    # bekommen eine Nummer.
    fehlgeschlagen = 0
    palette_offen = args.palette_speichern is not None
    for eingabe in args.eingaben:
        try:
            ergebnis, palette = verarbeiten(bild_laden(eingabe), einstellungen)
            gross = vergroessern(ergebnis, args.skalieren)
            ziel = _reserviert_speichern(
                _zielpfad(eingabe, args.ausgabe),
                lambda pfad, bild=gross: png_speichern(bild, pfad, args.indiziert),
            )
        except (PixelkornFehler, OSError) as fehler:
            print(f"Fehler bei {eingabe}: {fehler}", file=sys.stderr)
            fehlgeschlagen += 1
            continue
        print(f"{eingabe} -> {ziel} ({ergebnis.shape[1]} x {ergebnis.shape[0]})")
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
    return 1 if fehlgeschlagen else 0


if __name__ == "__main__":
    sys.exit(main())

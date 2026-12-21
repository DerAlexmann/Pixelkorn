"""Bildschirmfotos für die READMEs erzeugen – nur das Programmfenster.

Die Vorlage rechnet das Skript selbst, eine Seenlandschaft am Abend. So zeigen
die Bilder keine fremden oder privaten Fotos. Einstellungen, Profile und
Voreinstellungen des Anwenders werden weder gelesen noch geschrieben, und statt
echter Ordner stehen Beispielpfade im Bild. Die Fenster sind beim Aufnehmen
fast durchsichtig und liegen hinter allen anderen; der Lauf dauert rund zehn
Sekunden.

Aufruf (aus dem Projektordner, unter Windows):

    py -3 werkzeuge/bildschirmfotos.py

Ergebnis: docs/bilder/de/*.png, docs/bilder/en/*.png und docs/bilder/systeme.png

Vor einem Release erst die Version anheben, dann die Bilder neu erzeugen.

MIT License
Copyright 2026 Alexander Unverhau
Created with assistance of Claude AI
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import importlib.machinery
import importlib.util
import math
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
ZIEL = WURZEL / "docs" / "bilder"
FENSTER = (1180, 760)  # logische Größe des Hauptfensters
BREITE_PNG = 1400  # breiter wird kein Bild gespeichert
ECKE = "+20+20"  # ganz auf dem Bildschirm, sonst zeichnet Windows nicht alles
RAHMEN = 2
SCHWARZ_HOECHSTENS = 0.05
WARTEN_S = 60
BEISPIEL = Path("D:/Bilder/Bergsee")

# Eine Vorlage, vier Systeme: (Profil:Modus, Dithering)
SYSTEME = (
    ("cga:4", "bayer4"),
    ("c64:2", "bayer4"),
    ("nes:1", "bayer2"),
    ("amiga-ocs:7", "floyd-steinberg"),
)
SYSTEMBILD = (640, 480)
FUGE = 8


def landschaft(breite: int = 1280, hoehe: int = 960) -> np.ndarray:
    """Bergsee am Abend, RGBA: Verläufe, klare Kanten und kleine Formen in einem Bild."""
    y, x = np.mgrid[0:hoehe, 0:breite] / np.array([hoehe, breite])[:, None, None]
    horizont = 0.62
    seiten = breite / hoehe

    # Himmel: dunkelblau über Violett nach Orange
    t = np.clip(y / horizont, 0, 1)
    stufen = np.array([0.0, 0.45, 0.75, 1.0])
    farben = np.array([[36, 84, 176], [104, 158, 226], [250, 168, 128], [255, 220, 140]]) / 255
    bild = np.dstack([np.interp(t, stufen, farben[:, k]) for k in range(3)])

    sonne = np.hypot((x - 0.7) * seiten, y - 0.3)
    bild += (np.exp(-((sonne / 0.2) ** 2)) * 0.35)[..., None] * np.array([1.0, 0.75, 0.4])
    bild[sonne < 0.075] = (1.0, 0.95, 0.72)
    for wx, wy, laenge in ((0.2, 0.17, 0.14), (0.34, 0.24, 0.1), (0.88, 0.12, 0.1)):
        for versatz, dick in ((0.0, 0.016), (0.045, 0.022), (-0.05, 0.012)):
            wolke = ((x - wx - versatz) / laenge) ** 2 + ((y - wy + dick / 3) / dick) ** 2 < 1
            bild[wolke] = bild[wolke] * 0.35 + np.array([1.0, 0.95, 0.95]) * 0.65

    def grat(mitte: float, hub: float, wellen: tuple, phasen: tuple) -> np.ndarray:
        summe = sum(
            np.abs(np.sin(x[0] * math.pi * w + p)) / (i + 1)
            for i, (w, p) in enumerate(zip(wellen, phasen, strict=True))
        )
        return mitte - hub * summe

    fern = grat(0.6, 0.17, (2.3, 5.1, 11.7), (0.4, 1.1, 0.2))
    fern += 0.1 * np.exp(-(((x[0] - 0.72) / 0.16) ** 2))  # Senke unter der Sonne
    berg = (y > fern) & (y < horizont)
    bild[berg] = np.array([0.36, 0.33, 0.58])
    # Beschienene Hänge: die Steigung des Grats, schräg nach unten fortgesetzt
    spalte = np.clip(((x + (y - fern) * 0.5) * breite).astype(int), 0, breite - 1)
    bild[berg & (np.gradient(fern)[spalte] > 0)] = np.array([0.55, 0.45, 0.66])
    bild[berg & (y < fern + 0.035) & (fern < 0.42)] = (0.98, 0.9, 0.92)
    nah = grat(0.63, 0.06, (3.7, 9.3, 23.0), (1.3, 0.5, 0.9))
    bild[(y > nah) & (y < horizont)] = np.array([0.1, 0.32, 0.26])

    # See: Spiegelbild mit Wellen, davor das Ufer
    see = y >= horizont
    welle = np.sin(y * 520) * (y - horizont) * 0.035
    sy = np.clip(((2 * horizont - y) * hoehe).astype(int), 0, hoehe - 1)
    sx = np.clip(((x + welle) * breite).astype(int), 0, breite - 1)
    bild[see] = (bild[sy, sx] * np.array([0.72, 0.78, 0.95]))[see]
    ufer = y > 0.87 + 0.03 * np.sin(x * 7 + 0.6)
    bild[ufer] = np.array([0.36, 0.66, 0.24]) * (1 - (y[ufer] - 0.84) * 2.2)[:, None]

    # Haus mit Licht im Fenster
    hx, hy, hb, hh = 0.24, 0.77, 0.12, 0.12
    haus = (np.abs(x - hx) < hb / 2) & (y > hy) & (y < hy + hh)
    bild[haus] = (0.85, 0.7, 0.55)
    dach = (y > hy - 0.09) & (y <= hy) & (np.abs(x - hx) < (y - hy + 0.09) / 0.09 * hb * 0.62)
    bild[dach] = (0.7, 0.18, 0.16)
    for fx in (-0.03, 0.03):
        fenster = (np.abs(x - hx - fx) < 0.013) & (np.abs(y - hy - 0.045) < 0.02)
        bild[fenster] = (1.0, 0.88, 0.35)
    for bx, spitze in ((0.07, 0.6), (0.37, 0.68), (0.85, 0.56), (0.94, 0.63)):
        for k in range(3):
            oben = spitze + k * 0.08
            zweige = (y > oben) & (y < oben + 0.12) & (np.abs(x - bx) * seiten < (y - oben) * 0.55)
            bild[zweige] = np.array([0.07, 0.25, 0.17]) * (1 + 0.25 * k)
        bild[(np.abs(x - bx) < 0.007) & (y > spitze + 0.28) & (y < spitze + 0.32)] = (
            0.3,
            0.18,
            0.12,
        )

    rgb = Image.fromarray((np.clip(bild, 0, 1) * 255 + 0.5).astype(np.uint8))
    rgb = rgb.filter(ImageFilter.GaussianBlur(0.8))
    return np.asarray(rgb.convert("RGBA")).copy()


def oberflaeche_laden():
    lader = importlib.machinery.SourceFileLoader("pixelkorn_ui", str(WURZEL / "pixelkorn.pyw"))
    spec = importlib.util.spec_from_loader("pixelkorn_ui", lader)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul
    lader.exec_module(modul)
    return modul


class _Bitmapkopf(ctypes.Structure):
    _fields_ = [
        ("groesse", ctypes.c_uint32),
        ("breite", ctypes.c_int32),
        ("hoehe", ctypes.c_int32),
        ("ebenen", ctypes.c_uint16),
        ("bits", ctypes.c_uint16),
        ("rest", ctypes.c_uint32 * 6),
    ]


def _fenster_drucken(griff: int, breite: int, hoehe: int) -> Image.Image:
    """Lässt das Fenster sich selbst zeichnen – auch verdeckt und fast durchsichtig.

    ``ImageGrab`` kopiert dagegen vom Bildschirm, samt allem, was davor liegt.
    """
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    zeiger = ctypes.c_void_p
    user32.GetWindowDC.restype = zeiger
    user32.GetWindowDC.argtypes = [zeiger]
    user32.ReleaseDC.argtypes = [zeiger, zeiger]
    user32.PrintWindow.argtypes = [zeiger, zeiger, ctypes.c_uint]
    gdi32.CreateCompatibleDC.restype = zeiger
    gdi32.CreateCompatibleDC.argtypes = [zeiger]
    gdi32.CreateCompatibleBitmap.restype = zeiger
    gdi32.CreateCompatibleBitmap.argtypes = [zeiger, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = zeiger
    gdi32.SelectObject.argtypes = [zeiger, zeiger]
    gdi32.DeleteObject.argtypes = [zeiger]
    gdi32.DeleteDC.argtypes = [zeiger]
    gdi32.GetDIBits.argtypes = [
        zeiger,
        zeiger,
        ctypes.c_uint,
        ctypes.c_uint,
        zeiger,
        zeiger,
        ctypes.c_uint,
    ]
    fenster_dc = user32.GetWindowDC(griff)
    dc = gdi32.CreateCompatibleDC(fenster_dc)
    bitmap = gdi32.CreateCompatibleBitmap(fenster_dc, breite, hoehe)
    vorher = gdi32.SelectObject(dc, bitmap)
    try:
        if not user32.PrintWindow(griff, dc, 2):  # 2: samt Inhalt aus dem Fenstermanager
            raise ctypes.WinError(ctypes.get_last_error())
        gdi32.SelectObject(dc, vorher)
        kopf = _Bitmapkopf(ctypes.sizeof(_Bitmapkopf), breite, -hoehe, 1, 32)
        daten = ctypes.create_string_buffer(breite * hoehe * 4)
        if gdi32.GetDIBits(dc, bitmap, 0, hoehe, daten, ctypes.byref(kopf), 0) != hoehe:
            raise OSError("GetDIBits hat nicht alle Zeilen geliefert")
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(griff, fenster_dc)
    return Image.frombuffer("RGB", (breite, hoehe), daten.raw, "raw", "BGRX", 0, 1)


def verstecken(fenster: tk.Tk | tk.Toplevel) -> None:
    fenster.attributes("-alpha", 0.01)
    fenster.lower()


def schwarz_pruefen(bild: Image.Image) -> None:
    """Was Windows nicht zeichnet, bleibt rein schwarz; die Oberfläche selbst nutzt das kaum."""
    schwarz = np.mean(~np.asarray(bild).any(axis=2))
    if schwarz > SCHWARZ_HOECHSTENS:
        raise RuntimeError(f"Das Fensterbild ist zu {schwarz:.0%} schwarz.")


def fensterbild(fenster: tk.Misc) -> Image.Image:
    """Das Fenster samt Titelleiste, ohne den unsichtbaren Rand, den Windows mitzählt."""
    fenster.update()
    griff = int(fenster.wm_frame(), 16)
    aussen, sichtbar = ctypes.wintypes.RECT(), ctypes.wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(griff), ctypes.byref(aussen))
    fehler = ctypes.windll.dwmapi.DwmGetWindowAttribute(
        ctypes.c_void_p(griff), 9, ctypes.byref(sichtbar), ctypes.sizeof(sichtbar)
    )
    if fehler:
        raise OSError(f"DwmGetWindowAttribute meldet {fehler:#x}")
    bild = _fenster_drucken(griff, aussen.right - aussen.left, aussen.bottom - aussen.top)
    x, y = sichtbar.left - aussen.left, sichtbar.top - aussen.top
    breite, hoehe = sichtbar.right - sichtbar.left, sichtbar.bottom - sichtbar.top
    # Der Fensterrahmen selbst (RAHMEN Pixel) kommt schwarz an und fällt weg
    bild = bild.crop((x + RAHMEN, y + RAHMEN, x + breite - RAHMEN, y + hoehe - RAHMEN))
    schwarz_pruefen(bild)
    return bild


def aufnehmen(app, fenster: tk.Tk | tk.Toplevel, pfad: Path) -> None:
    ruhen(app)
    if app.status[0] == "fehler":  # stünde sonst mitsamt Pfaden im Bild
        raise RuntimeError(f"{pfad.name}: {app.status[1]}")
    rechts = fenster.winfo_rootx() + fenster.winfo_width()
    unten = fenster.winfo_rooty() + fenster.winfo_height()
    if rechts > fenster.winfo_screenwidth() or unten > fenster.winfo_screenheight():
        raise RuntimeError(f"{pfad.name}: Das Fenster passt nicht auf den Bildschirm.")
    speichern(fensterbild(fenster), pfad)


def speichern(bild: Image.Image, pfad: Path) -> None:
    if bild.width > BREITE_PNG:
        hoehe = round(bild.height * BREITE_PNG / bild.width)
        bild = bild.resize((BREITE_PNG, hoehe), Image.Resampling.LANCZOS)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    bild.save(pfad, optimize=True)
    print(
        f"{pfad.relative_to(WURZEL)}: {bild.width} × {bild.height}, {pfad.stat().st_size >> 10} KB"
    )


def warten(app, bedingung, wozu: str) -> None:
    ende = time.monotonic() + WARTEN_S
    while time.monotonic() < ende:
        app.root.update()
        if app.status[0] == "fehler":
            raise RuntimeError(f"{wozu}: {app.status[1]}")
        if bedingung():
            return
        time.sleep(0.02)
    raise TimeoutError(wozu)


def rechnen_lassen(app, wozu: str, werte: dict[str, object]) -> None:
    """Regler setzen und warten, bis das Ergebnis zu genau diesen Werten da ist."""
    for name, wert in werte.items():
        app.vars[name].set(wert)
    app.neu_rechnen()
    app.ergebnis = None
    warten(app, lambda: app.ergebnis is not None and app.status[0] == "fertig", wozu)


def ruhen(app, sekunden: float = 0.5) -> None:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        app.root.update()
        time.sleep(0.02)


def fenster_aufnehmen(ui, sprache: str, vorlage: np.ndarray) -> None:
    root = tk.Tk()
    verstecken(root)
    ui.fenstersymbol_setzen(root)
    try:
        app = ui.App(root, ablage_aktiv=False)
        root.geometry(f"{app._px(FENSTER[0])}x{app._px(FENSTER[1])}{ECKE}")
        app._sprache_setzen(sprache)
        app.vorlage_setzen(vorlage, "bergsee.png")

        # Die Auswahlfelder lesen ihre Variablen nur beim Aufbau
        app.ansicht.set("ueberblenden")
        app._aufbauen()
        werte = {"raster_modus": "breite", "breite": "160", "farben": "24"}
        rechnen_lassen(app, "Hauptfenster", werte)
        aufnehmen(app, root, ZIEL / sprache / "hauptfenster.png")

        app.stapel_dialog = stapel = ui.StapelDialog(app)
        verstecken(stapel.fenster)
        stapel.eingaben = [BEISPIEL / f"bergsee-{n:02}.png" for n in range(1, 7)]
        stapel.vars["ordner"].set(str(BEISPIEL / "Pixel-Art"))
        stapel.zeigen()
        aufnehmen(app, stapel.fenster, ZIEL / sprache / "stapel.png")
        stapel.fenster.destroy()

        app.ansicht.set("nebeneinander")
        app.crt.set(True)
        app._aufbauen()
        werte = {"profil": "nes", "profil_modus": 1, "raster_modus": "einpassen"}
        rechnen_lassen(app, "Systemprofil", werte | {"dithering": "bayer2"})
        app._zoom_setzen("4")
        aufnehmen(app, root, ZIEL / sprache / "systemprofil-crt.png")
    finally:
        for ablauf in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(ablauf)
        root.destroy()


def systeme_zeigen(vorlage: np.ndarray, ordner: Path) -> None:
    """Dieselbe Vorlage in vier Systemen, gerechnet über die Kommandozeile."""
    quelle = ordner / "bergsee.png"
    Image.fromarray(vorlage).save(quelle)
    laeufe = []
    for nummer, (profil, dithering) in enumerate(SYSTEME):
        ziel = ordner / f"system{nummer}.png"
        befehl = [sys.executable, str(WURZEL / "pixelkern.py"), str(quelle), "--profil", profil]
        befehl += ["--dithering", dithering, "--bildschirm", "-o", str(ziel)]
        laeufe.append((profil, ziel, subprocess.Popen(befehl, stdout=subprocess.DEVNULL)))
    b, h = SYSTEMBILD
    tafel = Image.new("RGB", (2 * b + FUGE, 2 * h + FUGE), (24, 26, 32))
    try:
        for nummer, (profil, ziel, lauf) in enumerate(laeufe):
            if lauf.wait(timeout=WARTEN_S * 2):
                raise RuntimeError(f"{profil}: pixelkern.py endet mit {lauf.returncode}")
            with Image.open(ziel) as bild:
                kachel = bild.convert("RGB").resize(SYSTEMBILD, Image.Resampling.BOX)
            tafel.paste(kachel, ((nummer % 2) * (b + FUGE), (nummer // 2) * (h + FUGE)))
    finally:
        for _profil, _ziel, lauf in laeufe:
            lauf.kill()  # ohne Wirkung, wenn der Lauf schon fertig ist
            lauf.wait()
    speichern(tafel, ZIEL / "systeme.png")


def main() -> None:
    if sys.platform != "win32":
        sys.exit("Die Bildschirmfotos entstehen nur unter Windows.")
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    ui = oberflaeche_laden()
    vorlage = landschaft()
    with tempfile.TemporaryDirectory(prefix="pixelkorn-fotos-") as temp:
        # Ein leerer Ordner statt des echten: keine eigenen Einstellungen, Profile oder Pfade
        ui._APP_ORDNER = Path(temp)
        systeme_zeigen(vorlage, Path(temp))
        for sprache in ("de", "en"):
            fenster_aufnehmen(ui, sprache, vorlage)


if __name__ == "__main__":
    main()

"""Gemeinsame Testvorbereitung: macht den Kern importierbar und baut Testbilder."""

import importlib.machinery
import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import pytest

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))


def _oberflaeche_laden():
    # pixelkorn.pyw ist ein Skript, kein Modul: über den Lader einbinden.
    lader = importlib.machinery.SourceFileLoader("pixelkorn_ui", str(PROJEKT / "pixelkorn.pyw"))
    spec = importlib.util.spec_from_loader("pixelkorn_ui", lader)
    modul = importlib.util.module_from_spec(spec)
    # Dataclasses lösen Annotationen über sys.modules auf.
    sys.modules[spec.name] = modul
    lader.exec_module(modul)
    return modul


@pytest.fixture(scope="session")
def ui_modul():
    return _oberflaeche_laden()


@pytest.fixture
def ui(ui_modul, tmp_path, monkeypatch):
    """Die Oberfläche mit Einstellungen in einem leeren Testordner."""
    monkeypatch.setattr(ui_modul, "_APP_ORDNER", tmp_path)
    return ui_modul


@pytest.fixture
def tk_wurzel():
    """Ein Tk-Hauptfenster. Ohne Bildschirm übersprungen – außer PIXELKORN_UI_PFLICHT=1."""
    import tkinter as tk

    try:
        wurzel = tk.Tk()
    except tk.TclError as fehler:
        if os.environ.get("PIXELKORN_UI_PFLICHT") == "1":
            pytest.fail(f"Kein Fenster möglich, aber PIXELKORN_UI_PFLICHT=1: {fehler}")
        pytest.skip(f"Kein Fenster möglich: {fehler}")
    yield wurzel
    try:
        wurzel.destroy()
    except tk.TclError:
        pass


def rgba(*farbe, alpha=255):
    """Ein Pixelwert als Liste, z. B. ``rgba(255, 0, 0)``."""
    return [*farbe, alpha]


def flaeche(hoehe, breite, farbe, alpha=255):
    """Einfarbiges RGBA-Bild."""
    bild = np.zeros((hoehe, breite, 4), np.uint8)
    bild[...] = [*farbe, alpha]
    return bild


@pytest.fixture
def vier_felder():
    """8 × 8 Bild aus vier einfarbigen 4 × 4-Feldern: rot, grün / blau, weiß."""
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[:4, :4] = rgba(255, 0, 0)
    bild[:4, 4:] = rgba(0, 255, 0)
    bild[4:, :4] = rgba(0, 0, 255)
    bild[4:, 4:] = rgba(255, 255, 255)
    return bild

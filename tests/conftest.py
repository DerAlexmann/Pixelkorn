"""Gemeinsame Testvorbereitung: macht den Kern importierbar und baut Testbilder."""

import importlib.machinery
import importlib.util
import os
import sys
import time
import warnings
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
    # Die Tests erwarten deutsche Texte, auch auf einem englischen Windows.
    monkeypatch.setattr(ui_modul, "system_sprache", lambda: "de")
    return ui_modul


def _unsichtbar(fenster) -> None:
    # Echte Fenster, aber durchsichtig: Windows kennt keinen Betrieb ohne Bildschirm,
    # und sichtbare Testfenster blockierten während des Laufs den Desktop.
    fenster.attributes("-alpha", 0.01)


def tk_starten():
    """tk.Tk(), bei einem Fehler bis zu dreimal.

    Auf GitHub ist unter Windows mit Tcl 8.6 mal die eine, mal die andere Datei der
    Tcl-Installation kurz nicht lesbar; die Meldung fällt jedes Mal anders aus.
    Die Pause verhindert, dass alle Versuche in denselben Aussetzer fallen.
    """
    import tkinter as tk

    for versuch in (1, 2):
        try:
            return tk.Tk()
        except tk.TclError as fehler:
            warnings.warn(f"Tk-Start {versuch} gescheitert: {fehler}", stacklevel=2)
            time.sleep(0.5)
    return tk.Tk()


@pytest.fixture
def tk_wurzel(monkeypatch):
    """Ein Tk-Hauptfenster. Ohne Bildschirm übersprungen – außer PIXELKORN_UI_PFLICHT=1.

    Mit PIXELKORN_FENSTER_ZEIGEN=1 bleiben die Fenster sichtbar, etwa zur Fehlersuche.
    """
    import tkinter as tk

    if os.environ.get("PIXELKORN_FENSTER_ZEIGEN") != "1":
        echt = tk.Toplevel.__init__

        def toplevel(self, *args, **kwargs):
            echt(self, *args, **kwargs)
            _unsichtbar(self)

        monkeypatch.setattr(tk.Toplevel, "__init__", toplevel)
    try:
        wurzel = tk_starten()
        if os.environ.get("PIXELKORN_FENSTER_ZEIGEN") != "1":
            _unsichtbar(wurzel)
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

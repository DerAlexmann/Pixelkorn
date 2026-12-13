"""Gemeinsame Testvorbereitung: macht den Kern importierbar und baut Testbilder."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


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

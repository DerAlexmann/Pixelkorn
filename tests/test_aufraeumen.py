import numpy as np
import pytest
from conftest import flaeche, rgba

import pixelkern as pk


def test_harte_transparenz_schwelle():
    bild = np.array([[rgba(9, 9, 9, alpha=127), rgba(9, 9, 9, alpha=128)]], np.uint8)
    assert pk.harte_transparenz(bild, 128).tolist() == [[[0, 0, 0, 0], rgba(9, 9, 9)]]


@pytest.mark.parametrize("schwelle", [0, 256])
def test_harte_transparenz_ungueltige_schwelle(schwelle):
    with pytest.raises(pk.PixelkornFehler):
        pk.harte_transparenz(flaeche(1, 1, (0, 0, 0)), schwelle)


def test_einzelpixel_wird_ersetzt():
    bild = flaeche(3, 3, (0, 0, 0))
    bild[1, 1] = rgba(255, 255, 255)
    assert np.array_equal(pk.einzelpixel_entfernen(bild), flaeche(3, 3, (0, 0, 0)))


def test_einzelpixel_nimmt_haeufigste_nachbarfarbe():
    bild = flaeche(3, 3, (0, 0, 200))
    bild[0, :] = rgba(200, 0, 0)  # 3 Nachbarn rot, 5 blau
    bild[1, 1] = rgba(0, 200, 0)
    assert pk.einzelpixel_entfernen(bild)[1, 1].tolist() == rgba(0, 0, 200)


def test_diagonale_linie_bleibt():
    bild = flaeche(4, 4, (0, 0, 0))
    for i in range(4):
        bild[i, i] = rgba(255, 255, 255)
    assert np.array_equal(pk.einzelpixel_entfernen(bild), bild)


def test_einzelpixel_in_der_ecke_ignoriert_den_rand():
    bild = flaeche(3, 3, (0, 0, 0))
    bild[0, 0] = rgba(255, 255, 255)
    assert pk.einzelpixel_entfernen(bild)[0, 0].tolist() == rgba(0, 0, 0)


def test_einzelpixel_eingabe_bleibt_unveraendert():
    bild = flaeche(3, 3, (0, 0, 0))
    bild[1, 1] = rgba(255, 255, 255)
    kopie = bild.copy()
    pk.einzelpixel_entfernen(bild)
    assert np.array_equal(bild, kopie)


def test_umriss_vier_nachbarn():
    bild = flaeche(3, 3, (0, 0, 0), alpha=0)
    bild[1, 1] = rgba(255, 0, 0)
    ergebnis = pk.umriss(bild, (0, 0, 0))
    deckend = (ergebnis[..., 3] > 0).astype(int).tolist()
    assert deckend == [[0, 1, 0], [1, 1, 1], [0, 1, 0]]
    assert ergebnis[0, 1].tolist() == rgba(0, 0, 0)
    assert ergebnis[1, 1].tolist() == rgba(255, 0, 0)


def test_umriss_erweitert_das_bild():
    ergebnis = pk.umriss(flaeche(2, 2, (255, 0, 0)), (1, 2, 3), erweitern=True)
    assert ergebnis.shape == (4, 4, 4)
    assert ergebnis[0, 1].tolist() == rgba(1, 2, 3)
    assert ergebnis[0, 0, 3] == 0


def test_umriss_ungueltige_farbe():
    with pytest.raises(pk.PixelkornFehler):
        pk.umriss(flaeche(1, 1, (0, 0, 0)), (0, 0, 300))


@pytest.mark.parametrize("palette", [None, np.array([[0, 0, 0]], np.uint8)], ids=["kmeans", "fest"])
def test_verarbeiten_meldet_leeres_ergebnis(palette):
    bild = flaeche(4, 4, (255, 0, 0), alpha=100)
    einstellungen = pk.Einstellungen(ziel_breite=2, transparenz_schwelle=128, palette=palette)
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren Pixel"):
        pk.verarbeiten(bild, einstellungen)


def test_verarbeiten_nimmt_umrissfarbe_in_palette_auf():
    bild = flaeche(8, 8, (0, 0, 0), alpha=0)
    bild[2:6, 2:6] = rgba(200, 30, 30)
    blau = pk.Einstellungen(ziel_breite=8, umriss_farbe=(0, 0, 255))
    _, palette = pk.verarbeiten(bild, blau)
    assert palette.tolist() == [[200, 30, 30], [0, 0, 255]]
    rot = pk.Einstellungen(ziel_breite=8, umriss_farbe=(200, 30, 30))
    _, palette = pk.verarbeiten(bild, rot)
    assert palette.tolist() == [[200, 30, 30]]

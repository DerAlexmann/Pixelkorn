import numpy as np
import pytest

import pixelkern as pk


def test_zielgroesse_beide_seiten():
    r = pk.raster_aus_zielgroesse(100, 50, 10, 5)
    assert r.kanten_x.tolist() == list(range(0, 101, 10))
    assert r.kanten_y.tolist() == list(range(0, 51, 10))


def test_zielgroesse_folgt_dem_seitenverhaeltnis():
    assert pk.raster_aus_zielgroesse(200, 100, ziel_breite=40).zeilen == 20
    assert pk.raster_aus_zielgroesse(200, 100, ziel_hoehe=10).spalten == 20


def test_zielgroesse_mindestens_eine_zelle():
    assert pk.raster_aus_zielgroesse(1000, 3, ziel_breite=10).zeilen == 1


def test_ungerade_teilung_ohne_leere_zellen():
    r = pk.raster_aus_zielgroesse(10, 10, 3, 3)
    breiten = np.diff(r.kanten_x)
    assert breiten.sum() == 10 and breiten.min() >= 3 and breiten.max() <= 4


def test_zielgroesse_groesser_als_vorlage_ist_fehler():
    with pytest.raises(pk.PixelkornFehler, match="größer als die Vorlage"):
        pk.raster_aus_zielgroesse(10, 10, 11, 5)


def test_zielgroesse_ohne_angabe_ist_fehler():
    with pytest.raises(pk.PixelkornFehler):
        pk.raster_aus_zielgroesse(10, 10)


def test_blockgroesse_exakt():
    r = pk.raster_aus_blockgroesse(256, 128, 4)
    assert (r.spalten, r.zeilen) == (64, 32)
    assert set(np.diff(r.kanten_x).tolist()) == {4}


def test_blockgroesse_rest_verteilt_sich():
    r = pk.raster_aus_blockgroesse(257, 8, 4)
    assert r.spalten == 64 and r.kanten_x[-1] == 257


def test_blockgroesse_rundet_zur_naechsten_zellzahl():
    assert pk.raster_aus_blockgroesse(11, 4, 4).spalten == 3


@pytest.mark.parametrize("block", [0, -2])
def test_blockgroesse_muss_positiv_sein(block):
    with pytest.raises(pk.PixelkornFehler):
        pk.raster_aus_blockgroesse(10, 10, block)


@pytest.mark.parametrize("block", [float("nan"), float("inf"), 0.5, 1e-320])
def test_blockgroesse_muss_endlich_und_mindestens_eins_sein(block):
    with pytest.raises(pk.PixelkornFehler, match="ab 1"):
        pk.raster_aus_blockgroesse(10, 10, block)


# ----------------------------------------------------------------- Rasterwahl


def test_raster_waehlen_nach_blockgroesse_und_zielbreite():
    bild = np.zeros((20, 30, 4), np.uint8)
    block = pk.raster_waehlen(bild, pk.Einstellungen(block=10))
    assert (block.spalten, block.zeilen) == (3, 2)
    ziel = pk.raster_waehlen(bild, pk.Einstellungen(ziel_breite=6))
    assert (ziel.spalten, ziel.kanten_x[-1], ziel.kanten_y[-1]) == (6, 30, 20)


def test_raster_waehlen_nutzt_erkanntes_nur_bei_automatik(monkeypatch):
    bild = np.zeros((20, 20, 4), np.uint8)
    gemerkt = pk.raster_aus_blockgroesse(20, 20, 5)
    monkeypatch.setattr(pk, "raster_erkennen", lambda *_a: pytest.fail("erneut erkannt"))
    assert pk.raster_waehlen(bild, pk.Einstellungen(automatisch=True), gemerkt) is gemerkt
    fest = pk.raster_waehlen(bild, pk.Einstellungen(block=10), gemerkt)
    assert fest.spalten == 2


def test_raster_waehlen_weist_automatik_mit_fester_groesse_ab():
    with pytest.raises(pk.PixelkornFehler, match="schließen sich aus"):
        pk.raster_waehlen(
            np.zeros((8, 8, 4), np.uint8), pk.Einstellungen(automatisch=True, block=2)
        )

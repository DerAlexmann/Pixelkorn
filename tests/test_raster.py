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

import numpy as np
import pytest
from conftest import flaeche, rgba

import pixelkern as pk


@pytest.mark.parametrize("verfahren", pk.VERKLEINERN)
def test_einfarbige_felder_bleiben_exakt(vier_felder, verfahren):
    klein = pk.verkleinern(vier_felder, pk.raster_aus_blockgroesse(8, 8, 4), verfahren)
    assert klein.tolist() == [
        [rgba(255, 0, 0), rgba(0, 255, 0)],
        [rgba(0, 0, 255), rgba(255, 255, 255)],
    ]


def test_mittelwert_mischt():
    bild = flaeche(1, 2, (0, 0, 0))
    bild[0, 1] = rgba(200, 100, 50)
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(2, 1, 1, 1))
    assert klein[0, 0].tolist() == rgba(100, 50, 25)


def test_mittelwert_ignoriert_farbe_unsichtbarer_pixel():
    bild = flaeche(1, 2, (0, 0, 0), alpha=0)
    bild[0, 1] = rgba(200, 100, 50)
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(2, 1, 1, 1))
    assert klein[0, 0].tolist() == rgba(200, 100, 50, alpha=128)


def test_mittelwert_ganz_transparent():
    bild = flaeche(2, 2, (9, 9, 9), alpha=0)
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(2, 2, 1, 1))
    assert klein[0, 0].tolist() == [0, 0, 0, 0]


@pytest.mark.parametrize("budget", [1, 7, 40, 41, 10**9])
def test_mittelwert_in_streifen_gleicht_ganzem_bild(budget):
    rng = np.random.default_rng(3)
    bild = rng.integers(0, 256, (23, 7, 4), dtype=np.uint8)
    raster = pk.Raster(np.array([0, 2, 7]), np.array([0, 1, 4, 5, 11, 12, 20, 23]))
    ganz = pk._verkleinern_mittelwert(bild, raster, 10**9)
    assert np.array_equal(pk._verkleinern_mittelwert(bild, raster, budget), ganz)


def test_mittelwert_haelt_streifen_klein(monkeypatch):
    # Budget 21 Pixel bei 7 px Breite: höchstens 3 Bildzeilen je Streifen,
    # außer eine einzelne Zellzeile ist selbst höher.
    hoehen = []
    original = pk._zellsummen

    def merken(streifen, starts_y, kanten_x):
        hoehen.append(len(streifen))
        return original(streifen, starts_y, kanten_x)

    monkeypatch.setattr(pk, "_zellsummen", merken)
    raster = pk.Raster(np.array([0, 7]), np.array([0, 1, 2, 3, 9, 10, 11, 12]))
    pk._verkleinern_mittelwert(np.zeros((12, 7, 4), np.uint8), raster, 21)
    assert hoehen == [3, 6, 3]


def test_mehrheit_waehlt_haeufigste_farbe():
    bild = flaeche(3, 3, (10, 20, 30))
    bild[0, 0] = rgba(250, 0, 0)
    bild[1, 1] = rgba(0, 250, 0)
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(3, 3, 1, 1), "mehrheit")
    assert klein[0, 0].tolist() == rgba(10, 20, 30)


def test_mehrheit_fasst_verrauschte_farben_zusammen():
    # Drei leicht unterschiedliche Rottöne schlagen zwei exakt gleiche Blautöne:
    # Gezählt wird zuerst der Farbbereich, dann die Farbe darin.
    bild = np.array(
        [[rgba(200, 0, 0), rgba(201, 0, 0), rgba(202, 0, 0), rgba(0, 0, 200), rgba(0, 0, 200)]],
        np.uint8,
    )
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(5, 1, 1, 1), "mehrheit")
    assert klein[0, 0, 0] in (200, 201, 202) and klein[0, 0, 2] == 0


def test_mehrheit_liefert_nur_farben_der_vorlage():
    rng = np.random.default_rng(1)
    bild = rng.integers(0, 256, (12, 12, 4), dtype=np.uint8)
    bild[..., 3] = 255
    klein = pk.verkleinern(bild, pk.raster_aus_blockgroesse(12, 12, 3), "mehrheit")
    vorlage = {tuple(p) for p in bild.reshape(-1, 4).tolist()}
    assert all(tuple(p) in vorlage for p in klein.reshape(-1, 4).tolist())


def test_mehrheit_zaehlt_unsichtbare_pixel_als_eine_farbe():
    # Drei unsichtbare Pixel mit verschiedener gespeicherter Farbe schlagen zwei
    # gleiche deckende: Unsichtbar ist unsichtbar, gleich welche Farbe darunter liegt.
    bild = np.array(
        [[[255, 0, 0, 0], [0, 255, 0, 0], [0, 0, 255, 0], rgba(9, 9, 9), rgba(9, 9, 9)]],
        np.uint8,
    )
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(5, 1, 1, 1), "mehrheit")
    assert klein[0, 0].tolist() == [0, 0, 0, 0]


def test_mehrheit_je_zelle_unabhaengig():
    bild = np.zeros((2, 4, 4), np.uint8)
    bild[:, :2] = rgba(1, 2, 3)
    bild[:, 2:] = rgba(200, 100, 0)
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(4, 2, 2, 1), "mehrheit")
    assert klein.tolist() == [[rgba(1, 2, 3), rgba(200, 100, 0)]]


def test_eingabe_bleibt_unveraendert(vier_felder):
    kopie = vier_felder.copy()
    pk.verkleinern(vier_felder, pk.raster_aus_blockgroesse(8, 8, 4), "mehrheit")
    assert np.array_equal(kopie, vier_felder)


def test_unbekanntes_verfahren(vier_felder):
    with pytest.raises(pk.PixelkornFehler, match="Unbekanntes Verfahren"):
        pk.verkleinern(vier_felder, pk.raster_aus_blockgroesse(8, 8, 4), "median")


def test_raster_muss_zum_bild_passen(vier_felder):
    with pytest.raises(pk.PixelkornFehler, match="passt"):
        pk.verkleinern(vier_felder, pk.raster_aus_blockgroesse(16, 8, 4))


def test_falsches_bildformat():
    with pytest.raises(pk.PixelkornFehler, match="RGBA"):
        pk.verkleinern(np.zeros((4, 4, 3), np.uint8), pk.raster_aus_blockgroesse(4, 4, 2))


def test_ungleichmaessiges_raster():
    # Zellen 1 px und 3 px breit: Mittelwert je Zelle, Mehrheit je Zelle.
    bild = np.zeros((1, 4, 4), np.uint8)
    bild[0, 0] = rgba(0, 0, 0)
    bild[0, 1:3] = rgba(240, 0, 0)
    bild[0, 3] = rgba(0, 0, 240)
    raster = pk.Raster(np.array([0, 1, 4]), np.array([0, 1]))
    assert pk.verkleinern(bild, raster).tolist() == [[rgba(0, 0, 0), rgba(160, 0, 80)]]
    assert pk.verkleinern(bild, raster, "mehrheit").tolist() == [[rgba(0, 0, 0), rgba(240, 0, 0)]]


@pytest.mark.parametrize(
    ("kanten_x", "grund"),
    [([0, 4], "passt"), ([1, 8], "passt"), ([0, 4, 4, 8], "leere"), ([0, 6, 4, 8], "leere")],
)
def test_raster_fehlerfaelle(vier_felder, kanten_x, grund):
    raster = pk.Raster(np.array(kanten_x), np.array([0, 8]))
    with pytest.raises(pk.PixelkornFehler, match=grund):
        pk.verkleinern(vier_felder, raster)

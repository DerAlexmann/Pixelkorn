import numpy as np
import pytest
from conftest import flaeche, rgba

import pixelkern as pk


def test_oklab_bekannte_werte():
    # Referenz: Ottosson, weiß → L = 1, a = b = 0; schwarz → 0.
    assert np.allclose(pk.srgb_zu_oklab([255, 255, 255]), [1, 0, 0], atol=1e-4)
    assert np.allclose(pk.srgb_zu_oklab([0, 0, 0]), [0, 0, 0], atol=1e-9)
    # Reines Rot nach Ottosson: L 0.6280, a 0.2249, b 0.1258.
    assert np.allclose(pk.srgb_zu_oklab([255, 0, 0]), [0.6280, 0.2249, 0.1258], atol=1e-3)


def test_oklab_hin_und_zurueck():
    farben = np.random.default_rng(3).integers(0, 256, (500, 3), dtype=np.uint8)
    assert np.array_equal(pk.oklab_zu_srgb(pk.srgb_zu_oklab(farben)), farben)


def test_kmeans_wenige_farben_unveraendert(vier_felder):
    palette = pk.kmeans_palette(vier_felder, 8)
    assert {tuple(f) for f in palette.tolist()} == {
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
        (255, 255, 255),
    }


def test_kmeans_findet_farbgruppen():
    rng = np.random.default_rng(5)
    bild = np.zeros((20, 20, 4), np.uint8)
    bild[..., 3] = 255
    bild[:10, :, :3] = np.clip(rng.normal(40, 4, (10, 20, 3)), 0, 255)
    bild[10:, :, :3] = np.clip(rng.normal([220, 60, 60], 4, (10, 20, 3)), 0, 255)
    palette = pk.kmeans_palette(bild, 2)
    assert len(palette) == 2
    dunkel, rot = palette.astype(int)
    assert np.abs(dunkel - 40).max() <= 4
    assert np.abs(rot - [220, 60, 60]).max() <= 4


def test_kmeans_ist_reproduzierbar():
    bild = np.random.default_rng(7).integers(0, 256, (16, 16, 4), dtype=np.uint8)
    bild[..., 3] = 255
    a = pk.kmeans_palette(bild, 6, seed=1)
    assert np.array_equal(a, pk.kmeans_palette(bild, 6, seed=1))
    assert len(a) == 6


def test_kmeans_nach_helligkeit_sortiert():
    bild = np.random.default_rng(8).integers(0, 256, (16, 16, 4), dtype=np.uint8)
    bild[..., 3] = 255
    hell = pk.srgb_zu_oklab(pk.kmeans_palette(bild, 8))[:, 0]
    assert np.all(np.diff(hell) >= 0)


def test_kmeans_ignoriert_unsichtbare_pixel():
    bild = flaeche(4, 4, (255, 0, 255), alpha=0)
    bild[0, 0] = rgba(10, 10, 10)
    assert pk.kmeans_palette(bild, 4).tolist() == [[10, 10, 10]]


def test_kmeans_ganz_transparent_ist_fehler():
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren Pixel"):
        pk.kmeans_palette(flaeche(2, 2, (1, 2, 3), alpha=0), 4)


def test_kmeans_mindestens_eine_farbe(vier_felder):
    with pytest.raises(pk.PixelkornFehler):
        pk.kmeans_palette(vier_felder, 0)


def test_palette_anwenden_naechste_farbe_und_deckkraft():
    bild = np.array([[rgba(250, 10, 10, alpha=77), rgba(20, 20, 20)]], np.uint8)
    palette = np.array([[0, 0, 0], [255, 0, 0], [255, 255, 255]], np.uint8)
    assert pk.palette_anwenden(bild, palette).tolist() == [
        [rgba(255, 0, 0, alpha=77), rgba(0, 0, 0)]
    ]


def test_palette_anwenden_misst_in_oklab():
    # In RGB liegt (0, 0, 120) näher an Schwarz (Abstand 120) als an Dunkelblau
    # (0, 0, 255), Abstand 135; wahrnehmungsgemäß ist es klar blau.
    bild = np.array([[rgba(0, 0, 120)]], np.uint8)
    palette = np.array([[0, 0, 0], [0, 0, 255]], np.uint8)
    assert pk.palette_anwenden(bild, palette)[0, 0].tolist() == rgba(0, 0, 255)


def test_leere_palette_ist_fehler(vier_felder):
    with pytest.raises(pk.PixelkornFehler, match="leer"):
        pk.palette_anwenden(vier_felder, np.zeros((0, 3), np.uint8))


def test_kmeans_gewichtet_nach_deckkraft():
    # 50 deckende rote und 50 fast unsichtbare blaue Pixel: Eine Farbe liegt bei Rot.
    bild = flaeche(10, 10, (250, 0, 0))
    bild[5:] = rgba(0, 0, 250, alpha=5)
    farbe = pk.kmeans_palette(bild, 1)[0].astype(int)
    assert farbe[0] > 200 and farbe[2] < 50


def test_kmeans_gewichtet_nach_haeufigkeit():
    bild = flaeche(10, 10, (250, 0, 0))
    bild[0, :2] = rgba(0, 0, 250)
    farbe = pk.kmeans_palette(bild, 1)[0].astype(int)
    assert farbe[0] > 200 and farbe[2] < 50


# --- Kontrast nach WCAG -------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "erwartet"),
    [
        ((0, 0, 0), (255, 255, 255), 21.0),
        ((119, 119, 119), (255, 255, 255), 4.478),  # WCAG-Beispiel #777 auf Weiß: 4,48
        ((255, 0, 0), (255, 255, 255), 3.998),
        ((0, 0, 255), (0, 0, 0), 2.444),
        ((40, 90, 160), (40, 90, 160), 1.0),
    ],
)
def test_kontrastverhaeltnis(a, b, erwartet):
    assert pk.kontrastverhaeltnis(a, b) == pytest.approx(erwartet, abs=1e-3)
    assert pk.kontrastverhaeltnis(b, a) == pytest.approx(erwartet, abs=1e-3)


def test_relative_luminanz_nach_kanal():
    werte = pk.relative_luminanz(np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255]]))
    assert werte.tolist() == pytest.approx([0.2126, 0.7152, 0.0722])


def test_kontrast_paare_schwaechste_zuerst():
    cga = pk.profil_finden("cga:4")[1].palette
    paare = pk.kontrast_paare(cga)
    assert [(a, b) for a, b, _ in paare] == [
        ((85, 255, 255), (255, 255, 255)),
        ((85, 255, 255), (255, 85, 255)),
        ((255, 85, 255), (255, 255, 255)),
    ]
    assert [round(w, 2) for _, _, w in paare] == [1.23, 2.14, 2.63]


def test_kontrast_paare_grenze_und_doppelte():
    farben = np.array([[0, 0, 0], [0, 0, 0], [255, 255, 255], [119, 119, 119]], np.uint8)
    assert pk.kontrast_paare(farben) == []
    assert [w for *_, w in pk.kontrast_paare(farben, grenze=5)] == pytest.approx(
        [4.478, 4.69], abs=1e-2
    )
    assert pk.kontrast_paare(farben[:1]) == []
    assert pk.kontrast_paare(farben, grenze=21.5)[-1][2] == pytest.approx(21.0)


def test_kontrast_paare_verlangt_rgb():
    with pytest.raises(pk.PixelkornFehler, match="drei Kanäle"):
        pk.kontrast_paare(np.zeros((4, 4), np.uint8))
    assert pk.kontrast_paare(np.zeros((0, 3), np.uint8)) == []

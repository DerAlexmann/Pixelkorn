import numpy as np
import pytest

import pixelkern as pk

SCHWARZ_WEISS = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
VERFAHREN = [v for v in pk.DITHERING if v != "aus"]


def _bild(farben, alpha=255):
    farben = np.asarray(farben, np.uint8)
    return np.concatenate([farben, np.full(farben.shape[:2] + (1,), alpha, np.uint8)], axis=-1)


def _zufall(h=13, w=17, seed=3):
    rng = np.random.default_rng(seed)
    bild = _bild(rng.integers(0, 256, (h, w, 3)))
    bild[..., 3] = rng.choice([0, 128, 255], (h, w), p=[0.15, 0.15, 0.7])
    return bild


VIER = np.array([[20, 20, 20], [230, 230, 220], [200, 40, 40], [40, 60, 200]], np.uint8)


def _referenz_fehler(bild, palette, kern, staerke):
    """Zeilenweiser Durchgang Pixel für Pixel – die Lehrbuchform zum Vergleich."""
    lab = pk.srgb_zu_oklab(bild[..., :3]).copy()
    pal = pk.srgb_zu_oklab(palette)
    unten = np.minimum(lab, pal.min(0))
    oben = np.maximum(lab, pal.max(0))
    h, w = bild.shape[:2]
    index = np.zeros((h, w), int)
    for y in range(h):
        for x in range(w):
            if bild[y, x, 3] == 0:
                continue
            farbe = np.clip(lab[y, x], unten[y, x], oben[y, x])
            k = int(((pal - farbe) ** 2).sum(1).argmin())
            index[y, x] = k
            for dy, dx, gewicht in kern:
                if y + dy < h and 0 <= x + dx < w:
                    lab[y + dy, x + dx] += (farbe - pal[k]) * staerke * gewicht
    return palette[index]


def test_bayer_matrix_nach_formel():
    assert (pk.bayer_matrix(2) * 4 - 0.5).tolist() == [[0, 2], [3, 1]]
    assert (pk.bayer_matrix(4) * 16 - 0.5).tolist() == [
        [0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]
    ]  # fmt: skip
    for n in (4, 8):
        raenge = pk.bayer_matrix(n) * n * n - 0.5
        assert sorted(raenge.ravel().tolist()) == list(range(n * n))
        # Rekursiver Aufbau: jeder 2×2-Block der Ränge folgt dem Grundmuster.
        assert (raenge[::2, ::2] < raenge[1::2, 1::2]).all()
        assert (raenge[1::2, 1::2] < raenge[::2, 1::2]).all()
        assert (raenge[::2, 1::2] < raenge[1::2, ::2]).all()


def test_fehlerkerne_nach_lehrbuch():
    assert pk._FEHLERKERNE["floyd-steinberg"] == (
        (0, 1, 7 / 16), (1, -1, 3 / 16), (1, 0, 5 / 16), (1, 1, 1 / 16)
    )  # fmt: skip
    assert pk._FEHLERKERNE["atkinson"] == tuple(
        (dy, dx, 1 / 8) for dy, dx in ((0, 1), (0, 2), (1, -1), (1, 0), (1, 1), (2, 0))
    )


@pytest.mark.parametrize("n", [0, 3, 6])
def test_bayer_matrix_nur_zweierpotenzen(n):
    with pytest.raises(pk.PixelkornFehler):
        pk.bayer_matrix(n)


ZWOELF = np.random.default_rng(9).integers(0, 256, (12, 3)).astype(np.uint8)


@pytest.mark.parametrize("palette", [VIER, ZWOELF], ids=["vier", "zwoelf"])
@pytest.mark.parametrize("verfahren", pk.DITHERING)
def test_staerke_null_gleicht_palette_anwenden(verfahren, palette):
    bild = _zufall()
    erwartet = pk.palette_anwenden(bild, palette)
    assert np.array_equal(pk.dithern(bild, palette, verfahren, 0.0), erwartet)


@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_durchsichtige_bekommen_die_naechste_farbe(verfahren):
    bild = _zufall()
    unsichtbar = bild[..., 3] == 0
    erwartet = pk.palette_anwenden(bild, ZWOELF)[unsichtbar]
    assert np.array_equal(pk.dithern(bild, ZWOELF, verfahren)[unsichtbar], erwartet)


@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_ganz_durchsichtig_und_ein_pixel(verfahren):
    leer = _zufall(5, 4)
    leer[..., 3] = 0
    assert np.array_equal(pk.dithern(leer, VIER, verfahren), pk.palette_anwenden(leer, VIER))
    eins = _bild([[[200, 50, 40]]])
    assert np.array_equal(pk.dithern(eins, VIER, verfahren), pk.palette_anwenden(eins, VIER))


def test_aus_gleicht_palette_anwenden():
    bild = _zufall()
    assert np.array_equal(pk.dithern(bild, VIER, "aus", 1.0), pk.palette_anwenden(bild, VIER))


@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_nur_palettenfarben_und_deckkraft_bleibt(verfahren):
    bild = _zufall()
    ergebnis = pk.dithern(bild, VIER, verfahren)
    assert ergebnis.dtype == np.uint8 and ergebnis.shape == bild.shape
    assert np.array_equal(ergebnis[..., 3], bild[..., 3])
    farben = {tuple(f) for f in ergebnis[..., :3].reshape(-1, 3).tolist()}
    assert farben <= {tuple(f) for f in VIER.tolist()}


def test_eingabe_bleibt_unveraendert():
    bild = _zufall()
    kopie = bild.copy()
    for verfahren in VERFAHREN:
        pk.dithern(bild, VIER, verfahren)
    assert np.array_equal(bild, kopie)


@pytest.mark.parametrize("verfahren", ["floyd-steinberg", "atkinson"])
@pytest.mark.parametrize("staerke", [1.0, 0.6])
@pytest.mark.parametrize(("h", "w"), [(13, 17), (1, 9), (9, 1), (2, 2)])
def test_fronten_gleichen_dem_zeilenweisen_durchgang(verfahren, staerke, h, w):
    bild = _zufall(h, w)
    erwartet = _referenz_fehler(bild, VIER, pk._FEHLERKERNE[verfahren], staerke)
    ergebnis = pk.dithern(bild, VIER, verfahren, staerke)
    sichtbar = bild[..., 3] > 0
    assert np.array_equal(ergebnis[..., :3][sichtbar], erwartet[sichtbar])


@pytest.mark.parametrize("verfahren", ["floyd-steinberg", "atkinson"])
def test_durchsichtige_pixel_nehmen_und_geben_keinen_fehler(verfahren):
    bild = _bild(np.full((6, 6, 3), 120))
    bild[2, 2, 3] = 0
    anders = bild.copy()
    anders[2, 2, :3] = 255
    a = pk.dithern(bild, SCHWARZ_WEISS, verfahren)
    b = pk.dithern(anders, SCHWARZ_WEISS, verfahren)
    assert np.array_equal(a, b)
    # Ohne Lücke verteilt sich der Fehler anders: Die Lücke wirkt also wirklich.
    voll = pk.dithern(_bild(np.full((6, 6, 3), 120)), SCHWARZ_WEISS, verfahren)
    assert not np.array_equal(a[..., :3], voll[..., :3])


def _mittelgrau():
    # Grau mit OKLab-L genau ½ zwischen Schwarz und Weiß.
    for wert in range(256):
        if pk.srgb_zu_oklab(np.array([wert] * 3))[0] >= 0.5:
            return wert
    raise AssertionError


def test_bayer2_macht_aus_mittelgrau_ein_schachbrett():
    grau = _mittelgrau()
    ergebnis = pk.dithern(_bild(np.full((4, 6, 3), grau)), SCHWARZ_WEISS, "bayer2")
    weiss = ergebnis[..., 0] == 255
    ys, xs = np.indices(weiss.shape)
    schach = (ys + xs) % 2 == 0
    assert np.array_equal(weiss, schach) or np.array_equal(weiss, ~schach)


def test_bayer_kachelt_auch_bei_krummen_groessen():
    # OKLab-L ≈ 0,19: Weiß kommt genau auf die drei kleinsten Ränge (0, 1, 2) jeder
    # 4×4-Kachel – ein unsymmetrisches Muster, das auch eine gespiegelte Matrix verrät.
    ergebnis = pk.dithern(_bild(np.full((7, 9, 3), 20)), SCHWARZ_WEISS, "bayer4")
    weiss = ergebnis[..., 0] == 255
    raenge = np.tile(pk.bayer_matrix(4) * 16 - 0.5, (2, 3))[:7, :9]
    assert np.array_equal(weiss, raenge < 3)


def test_leichter_farbstich_streut_keine_ferne_farbe_ein():
    palette = np.array([[0, 0, 0], [119, 119, 119], [255, 255, 255], [220, 30, 30]], np.uint8)
    ergebnis = pk.dithern(_bild(np.full((8, 8, 3), (125, 115, 115))), palette, "bayer8")
    assert (ergebnis[..., :3] == 119).all()


@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_anteil_folgt_der_helligkeit(verfahren):
    hell = pk.dithern(_bild(np.full((16, 16, 3), 200)), SCHWARZ_WEISS, verfahren)
    dunkel = pk.dithern(_bild(np.full((16, 16, 3), 70)), SCHWARZ_WEISS, verfahren)
    anteil_hell = (hell[..., 0] == 255).mean()
    anteil_dunkel = (dunkel[..., 0] == 255).mean()
    assert 0.0 < anteil_dunkel < anteil_hell < 1.0


@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_vorhandene_palettenfarbe_wird_nicht_gemischt(verfahren):
    palette = np.array([[0, 0, 0], [119, 119, 119], [255, 255, 255]], np.uint8)
    bild = _bild(np.full((8, 8, 3), 119))
    assert (pk.dithern(bild, palette, verfahren)[..., :3] == 119).all()


def test_geordnet_mischt_nahe_statt_ferne_farben():
    # Dunkelgrau zwischen Schwarz und Grau: Weiß darf nicht ins Muster.
    palette = np.array([[0, 0, 0], [119, 119, 119], [255, 255, 255]], np.uint8)
    ergebnis = pk.dithern(_bild(np.full((8, 8, 3), 60)), palette, "bayer8")
    assert set(np.unique(ergebnis[..., 0]).tolist()) == {0, 119}


def test_halbe_staerke_mischt_weniger():
    bild = _bild(np.full((8, 8, 3), 90))
    voll = (pk.dithern(bild, SCHWARZ_WEISS, "bayer8", 1.0)[..., 0] == 255).sum()
    halb = (pk.dithern(bild, SCHWARZ_WEISS, "bayer8", 0.5)[..., 0] == 255).sum()
    assert 0 < halb < voll


def test_staerke_wirkt_auch_bei_fehlerverteilung():
    bild = _bild(np.full((8, 8, 3), 90))
    voll = (pk.dithern(bild, SCHWARZ_WEISS, "floyd-steinberg", 1.0)[..., 0] == 255).sum()
    schwach = (pk.dithern(bild, SCHWARZ_WEISS, "floyd-steinberg", 0.3)[..., 0] == 255).sum()
    assert schwach < voll


@pytest.mark.parametrize("staerke", [-0.1, 1.1, float("nan"), float("inf")])
def test_ungueltige_staerke(staerke):
    with pytest.raises(pk.PixelkornFehler):
        pk.dithern(_zufall(), VIER, "bayer4", staerke)


def test_unbekanntes_verfahren():
    with pytest.raises(pk.PixelkornFehler):
        pk.dithern(_zufall(), VIER, "bayer16")


def test_einfarbige_palette():
    palette = np.array([[90, 10, 10]], np.uint8)
    for verfahren in VERFAHREN:
        ergebnis = pk.dithern(_zufall(), palette, verfahren)
        assert (ergebnis[..., :3] == palette[0]).all()


def test_verarbeiten_dithert_mit_der_palette():
    rng = np.random.default_rng(5)
    bild = _bild(np.clip(rng.normal(128, 50, (32, 32, 3)), 0, 255))
    ohne, palette = pk.verarbeiten(bild, pk.Einstellungen(ziel_breite=16, farben=4))
    mit, palette_mit = pk.verarbeiten(
        bild, pk.Einstellungen(ziel_breite=16, farben=4, dithering="atkinson")
    )
    assert np.array_equal(palette, palette_mit)
    assert not np.array_equal(ohne, mit)
    farben = {tuple(f) for f in mit[..., :3].reshape(-1, 3).tolist()}
    assert farben <= {tuple(f) for f in palette.tolist()}
    null = pk.verarbeiten(
        bild, pk.Einstellungen(ziel_breite=16, farben=4, dithering="atkinson", dither_staerke=0)
    )[0]
    assert np.array_equal(null, ohne)


def test_verarbeiten_dithert_vor_dem_aufraeumen_und_mit_fester_palette():
    rng = np.random.default_rng(6)
    bild = _bild(np.clip(rng.normal(128, 50, (32, 32, 3)), 0, 255))
    e = pk.Einstellungen(ziel_breite=16, palette=VIER, dithering="bayer2", einzelpixel=True)
    ergebnis, palette = pk.verarbeiten(bild, e)
    assert np.array_equal(palette, VIER)
    klein = pk.verkleinern(bild, pk.raster_aus_zielgroesse(32, 32, 16, None))
    erwartet = pk.einzelpixel_entfernen(pk.dithern(klein, VIER, "bayer2"))
    assert np.array_equal(ergebnis, erwartet)


def test_verarbeiten_meldet_unbekanntes_dithering():
    with pytest.raises(pk.PixelkornFehler):
        pk.verarbeiten(_zufall(8, 8), pk.Einstellungen(ziel_breite=4, dithering="bayer3"))


def test_einstellungen_ohne_dithering_als_vorgabe():
    e = pk.Einstellungen()
    assert e.dithering == "aus" and e.dither_staerke == 1.0


def test_grosse_palette_mischt_die_beiden_nachbarn():
    # 12 Grautöne: Der Partner kommt über die Vorauswahl der nächsten Farben.
    stufen = np.linspace(0, 255, 12).round().astype(np.uint8)
    palette = np.repeat(stufen[:, None], 3, axis=1)
    mitte = (int(stufen[4]) + int(stufen[5])) // 2
    ergebnis = pk.dithern(_bild(np.full((8, 8, 3), mitte)), palette, "bayer8")
    assert set(np.unique(ergebnis[..., 0]).tolist()) == {int(stufen[4]), int(stufen[5])}


@pytest.mark.parametrize("verfahren", ["floyd-steinberg", "atkinson"])
def test_fehlerverteilung_begrenzt_lange_ergebnisse(verfahren):
    grenze = pk.MAX_FRONTEN
    assert grenze >= 4096 + 2 * 4096 - 2  # 4096 × 4096 bleibt erlaubt
    gerade = _bild(np.full((1, grenze, 3), 90))
    assert pk.dithern(gerade, SCHWARZ_WEISS, verfahren).shape == gerade.shape
    zu_lang = _bild(np.full((1, grenze + 1, 3), 90))
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.dithern(zu_lang, SCHWARZ_WEISS, verfahren)
    assert "Bayer" in info.value.text("de") and "Bayer" in info.value.text("en")
    hoch = _bild(np.full((grenze // 2 + 1, 1, 3), 90))
    with pytest.raises(pk.PixelkornFehler):
        pk.dithern(hoch, SCHWARZ_WEISS, verfahren)
    # Bayer rechnet ohne Fronten und bleibt frei.
    assert pk.dithern(zu_lang, SCHWARZ_WEISS, "bayer4").shape == zu_lang.shape

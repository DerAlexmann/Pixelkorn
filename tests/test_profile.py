"""Systemprofile: Formeln, Modi, eigene Profile, Raster, Farben und Kommandozeile."""

import io
import json
from types import SimpleNamespace

import numpy as np
import pytest

import pixelkern as pk

SW = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)


def _modus(**angaben):
    werte = {"name": "Test", "name_en": "test", "breite": 320, "hoehe": 200}
    werte.update(angaben)
    return pk.Modus(**werte)


def _verlauf(hoehe=60, breite=80):
    """Farbverlauf mit vielen Farben, voll deckend."""
    y, x = np.mgrid[0:hoehe, 0:breite]
    bild = np.zeros((hoehe, breite, 4), np.uint8)
    bild[..., 0] = x * 255 // max(1, breite - 1)
    bild[..., 1] = y * 255 // max(1, hoehe - 1)
    bild[..., 2] = (x + y) * 255 // (breite + hoehe)
    bild[..., 3] = 255
    return bild


def _farben(bild):
    sichtbar = bild[..., 3] > 0
    return {tuple(f) for f in bild[..., :3][sichtbar].tolist()}


# --- Formeln ---------------------------------------------------------------


def test_rgbi_stufen_und_braun():
    rgbi = pk.rgbi_farben()
    assert len({tuple(f) for f in rgbi.tolist()}) == 16
    assert rgbi[0].tolist() == [0, 0, 0]
    assert rgbi[1].tolist() == [0, 0, 0xAA]
    assert rgbi[4].tolist() == [0xAA, 0, 0]
    assert rgbi[6].tolist() == [0xAA, 0x55, 0]
    assert rgbi[7].tolist() == [0xAA, 0xAA, 0xAA]
    assert rgbi[8].tolist() == [0x55, 0x55, 0x55]
    assert rgbi[14].tolist() == [0xFF, 0xFF, 0x55]
    assert rgbi[15].tolist() == [0xFF, 0xFF, 0xFF]
    assert pk.rgbi_farben(braun=False)[6].tolist() == [0xAA, 0xAA, 0]


def test_ega_standardpalette_ergibt_die_rgbi_farben():
    ega = pk.ega_farben()
    assert len({tuple(f) for f in ega.tolist()}) == 64
    # Standard-Palettenregister der EGA für die 16 Farben im 200-Zeilen-Modus.
    register = [0, 1, 2, 3, 4, 5, 0x14, 7, *range(0x38, 0x40)]
    assert ega[register].tolist() == pk.rgbi_farben().tolist()


def test_stufen_je_kanal():
    assert pk._stufen(3).tolist() == [0, 36, 73, 109, 146, 182, 219, 255]
    stufen6 = pk._stufen(6)
    assert len(stufen6) == 64 and stufen6[21] == 85 and stufen6[63] == 255
    assert pk._stufen(4).tolist() == [17 * i for i in range(16)]
    assert len(pk._alle_farben((3, 3, 3))) == 512
    cpc = pk.stufen_farben((0, 128, 255))
    assert len({tuple(f) for f in cpc.tolist()}) == 27


def _hex(farben):
    return " ".join("".join(f"{k:02x}" for k in f) for f in farben.tolist())


def test_colodore_mit_peptos_vorgaben():
    assert _hex(pk.colodore_farben()) == (
        "000000 ffffff 813338 75cec8 8e3c97 56ac4d 2e2c9b edf171 "
        "8e5029 553800 c46c71 4a4a4a 7b7b7b a9ff9f 706deb b2b2b2"
    )
    # Die Regler wirken: ohne Sättigung bleibt nur Grau.
    grau = pk.colodore_farben(saettigung=0)
    assert (grau.max(axis=1) == grau.min(axis=1)).all()


def test_pepto_2001_wie_veroeffentlicht():
    farben = pk.pepto_2001_farben()
    # Zeilenweise wie auf pepto.de/projects/colorvic/2001/ („palette in hex-format“).
    seite = """00 00 00\nFF FF FF\n68 37 2B\n70 A4 B2\n6F 3D 86\n58 8D 43\n35 28 79\nB8 C7 6F
6F 4F 25\n43 39 00\n9A 67 59\n44 44 44\n6C 6C 6C\n9A D2 84\n6C 5E B5\n95 95 95"""
    soll = [[int(k, 16) for k in zeile.split()] for zeile in seite.split("\n")]
    assert farben.dtype == np.uint8 and farben.tolist() == soll


def test_tms9918a_aus_dem_datenblatt():
    farben = pk.tms9918a_farben()
    assert farben.shape == (15, 3)
    # Gegenprobe: MAMEs Kommentar in tms9928a.cpp rechnet dieselbe Tabelle, gerundet je Schritt.
    mame = [
        (0, 0, 0), (33, 200, 66), (94, 220, 120), (84, 85, 237), (125, 118, 252),
        (212, 82, 77), (66, 235, 245), (252, 85, 84), (255, 121, 120), (212, 193, 84),
        (230, 206, 128), (33, 176, 59), (201, 91, 186), (204, 204, 204), (255, 255, 255),
    ]  # fmt: skip
    assert np.abs(farben.astype(int) - np.array(mame)).max() <= 1
    assert farben[8].tolist()[0] == 255  # Hellrot liegt über Weiß und wird begrenzt


def test_nes_aus_den_spannungen():
    farben = pk.nes_farben()
    assert farben.shape == (64, 3)
    # Gegenproben der Startsitzung, eigenständig gerechnet.
    proben = {0x02: "2404c6", 0x06: "730b00", 0x0A: "005c00", 0x16: "c13400", 0x21: "66a1ff",
              0x28: "a6d300"}  # fmt: skip
    for platz, soll in proben.items():
        assert _hex(farben[[platz]]) == soll, hex(platz)
    # Schnappschuss aller 64 Plätze, damit kein einzelner Farbton unbemerkt kippt.
    assert _hex(farben) == (
        "626262 001fb0 2404c6 5100b0 730075 7f0024 730b00 512800 "
        "244300 005600 005c00 005224 003c75 000000 000000 000000 "
        "ababab 1750ff 552bff 9311ff c109c4 d11655 c13400 935b00 "
        "558000 179a00 00a200 009555 0077c4 000000 000000 000000 "
        "ffffff 66a1ff a67aff e75fff ff57ff ff65a6 ff8434 e7ac00 "
        "a6d300 66ee00 37f534 26e8a6 37c9ff 4e4e4e 000000 000000 "
        "ffffff c2d9ff dbcaff f5bfff ffbcff ffc1db ffcead f5de8c "
        "dbed7f c2f88c affbad a8f6db afe9ff b8b8b8 000000 000000"
    )
    assert farben[0x20].tolist() == farben[0x30].tolist() == [255, 255, 255]
    for zeile in range(0, 64, 16):
        assert farben[zeile + 0x0E].tolist() == farben[zeile + 0x0F].tolist() == [0, 0, 0]
    assert len(np.unique(farben, axis=0)) == 54


def test_mega_drive_stufen():
    raum = pk.profil_finden("mega-drive")[1].farbraum
    assert pk.MEGA_DRIVE_STUFEN == (0, 52, 87, 116, 144, 172, 206, 255)
    assert len(raum) == 512
    assert sorted(set(raum.ravel().tolist())) == list(pk.MEGA_DRIVE_STUFEN)


@pytest.mark.parametrize(
    ("aufloesung", "form"),
    [((320, 200), (5, 6)), ((640, 200), (5, 12)), ((640, 480), (1, 1)), ((160, 200), (5, 3))],
)
def test_pixelform_aus_4_zu_3(aufloesung, form):
    assert pk.pixelform_4_3(*aufloesung) == form


def test_eingebaute_profile_sind_gueltig_und_eindeutig():
    kennungen = [p.kennung for p in pk.EINGEBAUTE_PROFILE]
    assert len(kennungen) == len(set(kennungen))
    for profil in pk.EINGEBAUTE_PROFILE:
        for modus in profil.modi:
            if modus.ham:
                # HAM zeigt jede Farbe des Raums; gewählt werden nur die Grundfarben.
                assert modus.farbzahl == modus.raumgroesse
                assert 2 <= modus.gleichzeitig <= 64
            else:
                assert 2 <= modus.farbzahl <= 256
            assert modus.name.strip() and modus.name_en.strip()
    cga = pk.profil_finden("cga:4")[1]
    assert cga.palette.tolist() == pk.rgbi_farben()[[0, 11, 13, 15]].tolist()
    assert pk.profil_finden("cga:5")[1].palette.tolist() == (
        pk.rgbi_farben()[[0, 3, 4, 7]].tolist()
    )


# --- Modus prüfen ----------------------------------------------------------


@pytest.mark.parametrize(
    "angaben",
    [
        {},
        {"palette": SW, "bits": (1, 1, 1), "gleichzeitig": 2},
        {"bits": (9, 4, 4), "gleichzeitig": 4},
        {"bits": (4, 4), "gleichzeitig": 4},
        {"bits": (4, 4, 4), "gleichzeitig": 0},
        {"bits": (4, 4, 4), "gleichzeitig": 257},
        {"palette": SW, "breite": 0},
        {"palette": SW, "hoehe": 4097},
        {"palette": SW, "pixelform": (65, 1)},
        {"palette": SW, "pixelform": (0, 1)},
        {"palette": np.zeros((257, 3), np.uint8)},
        {"farbraum": np.zeros((4097, 3), np.uint8), "gleichzeitig": 4},
    ],
)
def test_ungueltiger_modus(angaben):
    with pytest.raises(pk.PixelkornFehler) as info:
        _modus(**angaben)
    assert "Test" in str(info.value) and "test" in info.value.englisch


def test_farbzahl_und_raumgroesse():
    assert _modus(bits=(4, 4, 4), gleichzeitig=16).farbzahl == 16
    assert _modus(bits=(1, 1, 1), gleichzeitig=16).farbzahl == 8
    assert _modus(bits=(8, 8, 8), gleichzeitig=256).raumgroesse == 1 << 24
    assert _modus(palette=SW).farbzahl == 2


def test_modus_nummern():
    profil = pk.profil_finden("cga")[0]
    assert profil.modus(1) is profil.modi[0]
    for falsch in (0, len(profil.modi) + 1):
        with pytest.raises(pk.PixelkornFehler, match="Modi 1 bis"):
            profil.modus(falsch)


# --- Farben ----------------------------------------------------------------


def test_einrasten_auf_bits():
    farben = np.array([[0, 8, 9], [255, 120, 136], [30, 31, 200]], np.uint8)
    gerastert = pk.farben_einrasten(farben, _modus(bits=(4, 4, 4), gleichzeitig=16))
    assert gerastert.tolist() == [[0, 0, 17], [255, 119, 136], [34, 34, 204]]
    # Bei 3 Bit gehen die Stufen nicht auf: 2 · 255 / 7 = 72,86 → 73
    drei = pk.farben_einrasten(
        np.array([[80, 80, 80]], np.uint8), _modus(bits=(3, 3, 3), gleichzeitig=8)
    )
    assert drei.tolist() == [[73, 73, 73]]


def test_einrasten_auf_liste_in_oklab():
    raum = np.array([[0, 0, 0], [255, 255, 255], [255, 0, 0]], np.uint8)
    farben = np.array([[200, 30, 30], [240, 240, 240], [20, 10, 10]], np.uint8)
    modus = _modus(farbraum=raum, gleichzeitig=2)
    assert pk.farben_einrasten(farben, modus).tolist() == [[255, 0, 0], [255, 255, 255], [0, 0, 0]]


def test_modus_palette_fest_klein_und_gewaehlt():
    bild = _verlauf()
    assert pk.modus_palette(bild, _modus(palette=SW)) is not None
    assert pk.modus_palette(bild, _modus(palette=SW)).tolist() == SW.tolist()
    # Passt der ganze Farbraum, gilt er ganz.
    acht = pk.modus_palette(bild, _modus(bits=(1, 1, 1), gleichzeitig=8))
    assert len(acht) == 8
    gewaehlt = pk.modus_palette(bild, _modus(bits=(3, 3, 3), gleichzeitig=16))
    assert 2 <= len(gewaehlt) <= 16
    assert set(np.unique(gewaehlt).tolist()) <= set(pk._stufen(3).tolist())
    mit_umriss = pk.modus_palette(bild, _modus(bits=(3, 3, 3), gleichzeitig=16), frei=1)
    assert len(mit_umriss) <= 15


def test_modus_palette_ohne_platz_fuer_umriss():
    with pytest.raises(pk.PixelkornFehler, match="zu wenig für den Umriss"):
        pk.modus_palette(_verlauf(), _modus(bits=(4, 4, 4), gleichzeitig=1), frei=1)


# --- Raster ----------------------------------------------------------------


def _bildschirm_verhaeltnis(raster, modus):
    a, b = modus.pixelform
    return raster.spalten * a / (raster.zeilen * b)


@pytest.mark.parametrize(("breite", "hoehe"), [(1600, 900), (900, 1600), (1000, 1000)])
def test_einpassen_haelt_das_bild_auf_dem_bildschirm(breite, hoehe):
    modus = pk.profil_finden("cga:4")[1]
    raster = pk.raster_einpassen(breite, hoehe, modus)
    assert raster.spalten <= 320 and raster.zeilen <= 200
    assert raster.spalten == 320 or raster.zeilen == 200
    assert _bildschirm_verhaeltnis(raster, modus) == pytest.approx(breite / hoehe, rel=0.02)


def test_einpassen_nie_mehr_zellen_als_vorlagenpixel():
    modus = pk.profil_finden("cga:4")[1]
    raster = pk.raster_einpassen(100, 100, modus)
    assert raster.spalten <= 100 and raster.zeilen <= 100
    assert max(raster.spalten, raster.zeilen) == 100
    assert _bildschirm_verhaeltnis(raster, modus) == pytest.approx(1, rel=0.02)


@pytest.mark.parametrize(("breite", "hoehe"), [(1600, 900), (900, 1600)])
def test_erweiterter_umriss_bleibt_in_der_aufloesung_des_modus(breite, hoehe):
    modus = pk.profil_finden("cga:4")[1]
    bild = _verlauf(hoehe=hoehe, breite=breite)
    bild[:4, :4, 3] = 0
    e = pk.Einstellungen(modus=modus, umriss_farbe=(255, 255, 255), umriss_erweitern=True)
    ergebnis, _ = pk.verarbeiten(bild, e)
    h, w = ergebnis.shape[:2]
    assert w <= 320 and h <= 200
    assert w == 320 or h == 200


def test_einpassen_haelt_den_rand_frei():
    modus = pk.profil_finden("cga:4")[1]
    raster = pk.raster_einpassen(1600, 900, modus, rand=2)
    assert (raster.spalten, raster.zeilen) == (318, 149)
    raster = pk.raster_einpassen(900, 1600, modus, rand=2)
    assert (raster.spalten, raster.zeilen) == (134, 198)


def test_einpassen_meldet_zu_wenig_platz_fuer_den_rand():
    modus = _modus(breite=2, hoehe=200, bits=(1, 1, 1), gleichzeitig=8)
    with pytest.raises(pk.PixelkornFehler, match="kein Platz") as info:
        pk.raster_einpassen(100, 100, modus, rand=2)
    assert "no room" in info.value.englisch
    assert pk.raster_einpassen(100, 100, modus, rand=1).spalten == 1


def test_umriss_ohne_erweitern_nutzt_die_volle_aufloesung():
    modus = pk.profil_finden("cga:4")[1]
    e = pk.Einstellungen(modus=modus, umriss_farbe=(255, 255, 255))
    raster = pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e)
    assert raster.spalten == 320


def test_feste_breite_mit_erweitertem_umriss_zaehlt_den_rand_mit():
    modus = pk.profil_finden("cga:4")[1]
    bild = np.zeros((900, 1600, 4), np.uint8)
    e = pk.Einstellungen(
        ziel_breite=318, modus=modus, umriss_farbe=(0, 0, 0), umriss_erweitern=True
    )
    assert pk.raster_waehlen(bild, e).spalten == 318
    e = pk.Einstellungen(
        ziel_breite=319, modus=modus, umriss_farbe=(0, 0, 0), umriss_erweitern=True
    )
    with pytest.raises(pk.PixelkornFehler, match="mit erweitertem Umriss 321 ×") as info:
        pk.raster_waehlen(bild, e)
    assert "321 × " in info.value.englisch and "grown outline" in info.value.englisch


def _mit_umriss(**angaben):
    modus = pk.profil_finden("cga:4")[1]
    return pk.Einstellungen(modus=modus, umriss_farbe=(0, 0, 0), umriss_erweitern=True, **angaben)


def test_feste_hoehe_mit_erweitertem_umriss_zaehlt_den_rand_mit():
    bild = np.zeros((1600, 900, 4), np.uint8)
    assert pk.raster_waehlen(bild, _mit_umriss(ziel_hoehe=198)).zeilen == 198
    with pytest.raises(pk.PixelkornFehler, match="× 201 Pixel"):
        pk.raster_waehlen(bild, _mit_umriss(ziel_hoehe=199))


@pytest.mark.parametrize(("breite", "passt"), [(1590, True), (1600, False)])
def test_block_mit_erweitertem_umriss_zaehlt_den_rand_mit(breite, passt):
    # Block 5 ist bei Pixelform 5:6 fünf Pixel breit: 1590 → 318, 1600 → 320 Spalten.
    bild = np.zeros((600, breite, 4), np.uint8)
    if passt:
        assert pk.raster_waehlen(bild, _mit_umriss(block=5)).spalten == 318
    else:
        with pytest.raises(pk.PixelkornFehler, match="mit erweitertem Umriss 322 ×"):
            pk.raster_waehlen(bild, _mit_umriss(block=5))


@pytest.mark.parametrize(("spalten", "passt"), [(318, True), (320, False)])
def test_erkanntes_raster_mit_erweitertem_umriss_zaehlt_den_rand_mit(spalten, passt):
    bild = np.zeros((100, spalten, 4), np.uint8)
    erkannt = pk.Raster(np.arange(spalten + 1), np.arange(101))
    e = _mit_umriss(automatisch=True)
    if passt:
        assert pk.raster_waehlen(bild, e, erkannt).spalten == spalten
    else:
        with pytest.raises(pk.PixelkornFehler, match="mit erweitertem Umriss"):
            pk.raster_waehlen(bild, e, erkannt)


@pytest.mark.parametrize(("hoehe", "passt"), [(2, False), (3, True)])
def test_modushoehe_fuer_erweiterten_umriss(hoehe, passt):
    modus = _modus(breite=200, hoehe=hoehe, bits=(1, 1, 1), gleichzeitig=8)
    e = pk.Einstellungen(modus=modus, umriss_farbe=(0, 0, 0), umriss_erweitern=True)
    bild = np.zeros((10, 10, 4), np.uint8)
    if passt:
        assert pk.raster_waehlen(bild, e).zeilen == 1
    else:
        with pytest.raises(pk.PixelkornFehler, match="zu klein"):
            pk.raster_waehlen(bild, e)


def test_erweitern_ohne_umrissfarbe_aendert_nichts():
    modus = pk.profil_finden("cga:4")[1]
    e = pk.Einstellungen(ziel_breite=320, modus=modus, umriss_erweitern=True)
    assert pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e).spalten == 320


def test_zu_kleiner_modus_fuer_erweiterten_umriss_wird_gemeldet():
    modus = _modus(breite=2, hoehe=200, bits=(1, 1, 1), gleichzeitig=8)
    e = pk.Einstellungen(modus=modus, umriss_farbe=(0, 0, 0), umriss_erweitern=True)
    with pytest.raises(pk.PixelkornFehler, match="zu klein") as info:
        pk.raster_waehlen(np.zeros((10, 10, 4), np.uint8), e)
    assert "too small" in info.value.englisch


def test_zielbreite_folgt_der_pixelform():
    modus = pk.profil_finden("cga:4")[1]
    e = pk.Einstellungen(ziel_breite=160, modus=modus)
    raster = pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e)
    # 160 Spalten à 5/6 Pixelbreite: 160 · 900 · 5 / (1600 · 6) = 75 Zeilen
    assert (raster.spalten, raster.zeilen) == (160, 75)
    e = pk.Einstellungen(ziel_hoehe=75, modus=modus)
    raster = pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e)
    assert (raster.spalten, raster.zeilen) == (160, 75)


def test_block_folgt_der_pixelform():
    modus = pk.profil_finden("cga:4")[1]
    e = pk.Einstellungen(block=10, modus=modus)
    raster = pk.raster_waehlen(np.zeros((600, 1000, 4), np.uint8), e)
    # Block 10 breit, 12 hoch (Pixelform 5:6)
    assert (raster.spalten, raster.zeilen) == (100, 50)


def test_raster_groesser_als_der_modus_wird_gemeldet():
    modus = pk.profil_finden("cga:4")[1]
    e = pk.Einstellungen(ziel_breite=321, modus=modus)
    with pytest.raises(pk.PixelkornFehler, match="höchstens 320 × 200") as info:
        pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e)
    assert "at most 320 × 200" in info.value.englisch
    e = pk.Einstellungen(ziel_breite=320, modus=modus)
    assert pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e).spalten == 320


def test_erkanntes_raster_groesser_als_der_modus_wird_gemeldet():
    modus = _modus(palette=SW, breite=4, hoehe=4)
    erkannt = pk.raster_aus_zielgroesse(64, 64, 8, 8)
    e = pk.Einstellungen(automatisch=True, modus=modus)
    with pytest.raises(pk.PixelkornFehler, match="höchstens 4 × 4"):
        pk.raster_waehlen(np.zeros((64, 64, 4), np.uint8), e, erkannt)


def test_ohne_raster_und_profil_fehlt_eine_angabe():
    with pytest.raises(pk.PixelkornFehler, match="Systemprofil angeben"):
        pk.raster_waehlen(np.zeros((8, 8, 4), np.uint8), pk.Einstellungen())


# --- Gesamte Kette ---------------------------------------------------------


def test_verarbeiten_mit_fester_palette_des_profils():
    modus = pk.profil_finden("cga:4")[1]
    ergebnis, palette = pk.verarbeiten(_verlauf(300, 400), pk.Einstellungen(modus=modus))
    assert ergebnis.shape[:2] == (200, 320)
    assert _farben(ergebnis) <= {tuple(f) for f in modus.palette.tolist()}
    assert palette.tolist() == modus.palette.tolist()


def test_verarbeiten_waehlt_darstellbare_farben():
    modus = pk.profil_finden("atari-st:1")[1]
    ergebnis, palette = pk.verarbeiten(_verlauf(), pk.Einstellungen(modus=modus))
    assert 2 <= len(palette) <= 16
    stufen = set(pk._stufen(3).tolist())
    assert set(np.unique(palette).tolist()) <= stufen
    assert _farben(ergebnis) <= {tuple(f) for f in palette.tolist()}


def _quadrat_mit_rand():
    bild = np.zeros((40, 40, 4), np.uint8)
    bild[10:30, 10:30] = _verlauf(20, 20)
    return bild


def test_umriss_mit_profil_bleibt_in_der_farbzahl():
    modus = _modus(bits=(3, 3, 3), gleichzeitig=4)
    e = pk.Einstellungen(ziel_breite=40, modus=modus, umriss_farbe=(10, 250, 10))
    ergebnis, palette = pk.verarbeiten(_quadrat_mit_rand(), e)
    assert len(palette) == 4
    gruen = (0, 255, 0)  # eingerastet auf 3 Bit je Kanal
    assert gruen in {tuple(f) for f in palette.tolist()}
    assert ergebnis[9, 15, :3].tolist() == list(gruen)
    assert _farben(ergebnis) <= {tuple(f) for f in palette.tolist()}


def test_umriss_mit_fester_palette_nimmt_deren_naechste_farbe():
    modus = _modus(palette=pk.profil_finden("cga:4")[1].palette)
    e = pk.Einstellungen(ziel_breite=40, modus=modus, umriss_farbe=(250, 0, 250))
    ergebnis, palette = pk.verarbeiten(_quadrat_mit_rand(), e)
    assert palette.tolist() == modus.palette.tolist()
    assert ergebnis[9, 15, :3].tolist() == [0xFF, 0x55, 0xFF]


def test_profil_und_feste_palette_schliessen_sich_aus():
    e = pk.Einstellungen(modus=pk.profil_finden("cga")[1], palette=SW)
    with pytest.raises(pk.PixelkornFehler, match="schließen sich aus"):
        pk.verarbeiten(_verlauf(), e)


@pytest.mark.parametrize(
    ("form", "skalieren", "faktoren"),
    [
        ((5, 6), 4, (5, 6)),
        ((1, 1), 4, (4, 4)),
        ((5, 12), 1, (5, 12)),
        ((16, 15), 20, (32, 30)),
        ((2, 2), 3, (3, 3)),
        ((10, 12), 4, (5, 6)),
    ],
)
def test_bildschirm_faktoren(form, skalieren, faktoren):
    assert pk.bildschirm_faktoren(form, skalieren) == faktoren


# --- Eigene Profile --------------------------------------------------------


def _profil_schreiben(pfad, **daten):
    inhalt = {
        "format": 1,
        "name": "Mein System",
        "herkunft": {"de": "Ausgedacht.", "en": "Made up."},
        "modi": [
            {"name": "klein", "breite": 64, "hoehe": 48, "palette": ["#000000", "FFFFFF"]},
            {
                "name": {"de": "bunt", "en": "colourful"},
                "breite": 128,
                "hoehe": 96,
                "pixelform": [2, 1],
                "bits": [2, 2, 2],
                "gleichzeitig": 8,
            },
            {"breite": 32, "hoehe": 32, "farbraum": ["#ff0000", "#00ff00"], "gleichzeitig": 2},
        ],
    }
    inhalt.update(daten)
    pfad.write_text(json.dumps(inhalt), encoding="utf-8")
    return pfad


def test_eigenes_profil_laden(tmp_path):
    profil = pk.profil_laden(_profil_schreiben(tmp_path / "Mein.json"))
    assert profil.kennung == "mein" and profil.name == "Mein System"
    assert (profil.herkunft, profil.herkunft_en) == ("Ausgedacht.", "Made up.")
    klein, bunt, raum = profil.modi
    assert klein.palette.tolist() == SW.tolist() and klein.pixelform == (1, 1)
    assert (bunt.name, bunt.name_en, bunt.pixelform, bunt.bits) == (
        "bunt", "colourful", (2, 1), (2, 2, 2)
    )  # fmt: skip
    assert (raum.name, raum.name_en) == ("Modus 3", "Mode 3") and raum.farbraum.tolist() == [
        [255, 0, 0],
        [0, 255, 0],
    ]


def test_eigenes_profil_ueber_profil_finden(tmp_path):
    pfad = _profil_schreiben(tmp_path / "mein.json")
    profil, modus = pk.profil_finden(f"{pfad}:2")
    assert profil.name == "Mein System" and modus.name == "bunt"
    assert pk.profil_finden(str(pfad))[1].name == "klein"


@pytest.mark.parametrize(
    ("aenderung", "meldung"),
    [
        ({"format": 2}, "neuer als diese Fassung"),
        ({"format": "1"}, "format fehlt"),
        ({"format": 0}, "format fehlt"),
        ({"name": ""}, "name fehlt"),
        ({"name": "x" * 101}, "länger als 100"),
        ({"modi": []}, "modi fehlt"),
        ({"modi": [{"breite": 8, "hoehe": 8, "palette": ["#000000"]}] * 65}, "mehr als 64 Modi"),
        ({"modi": ["kein Objekt"]}, "kein Objekt"),
        ({"modi": [{"breite": 8, "hoehe": 8, "palette": ["#00000"]}]}, "#RRGGBB"),
        ({"modi": [{"breite": 8, "hoehe": 8, "palette": []}]}, "leer"),
        ({"modi": [{"breite": "8", "hoehe": 8, "palette": ["#000000"]}]}, "ganze Zahl"),
        ({"modi": [{"breite": 8, "hoehe": 8, "bits": [4, 4, 4]}]}, "ganze Zahl"),
        ({"modi": [{"breite": 8, "hoehe": 8, "pixelform": [1], "palette": ["#000000"]}]},
         "pixelform braucht 2"),
        ({"modi": [{"breite": 8, "hoehe": 8, "bits": [4, 4, 4], "gleichzeitig": 300}]},
         "gleichzeitig muss"),
    ],
)  # fmt: skip
def test_fehlerhaftes_profil(tmp_path, aenderung, meldung):
    pfad = _profil_schreiben(tmp_path / "kaputt.json", **aenderung)
    with pytest.raises(pk.PixelkornFehler, match=meldung) as info:
        pk.profil_laden(pfad)
    assert "kaputt.json" in str(info.value) and "kaputt.json" in info.value.englisch


@pytest.mark.parametrize(
    ("inhalt", "meldung"),
    [
        (b"{kaputt", "kein gültiges JSON"),
        (b"\xff\xfe", "kein gültiges JSON"),
        (b"[1]", "kein JSON-Objekt"),
    ],
)
def test_unlesbares_profil(tmp_path, inhalt, meldung):
    pfad = tmp_path / "kaputt.json"
    pfad.write_bytes(inhalt)
    with pytest.raises(pk.PixelkornFehler, match=meldung):
        pk.profil_laden(pfad)


def test_zu_grosses_profil(tmp_path, monkeypatch):
    pfad = _profil_schreiben(tmp_path / "gross.json")
    monkeypatch.setattr(pk, "MAX_PROFILDATEI", pfad.stat().st_size - 1)
    with pytest.raises(pk.PixelkornFehler, match="zu groß"):
        pk.profil_laden(pfad)
    monkeypatch.setattr(pk, "MAX_PROFILDATEI", pfad.stat().st_size)
    assert pk.profil_laden(pfad).name == "Mein System"


def test_fehlendes_profil(tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="nicht gefunden"):
        pk.profil_laden(tmp_path / "fehlt.json")


@pytest.mark.parametrize("angabe", ["gibtsnicht", "cga:x", "cga:0", "cga:99"])
def test_unbekanntes_profil_oder_modus(angabe):
    with pytest.raises(pk.PixelkornFehler):
        pk.profil_finden(angabe)


def test_kennung_ohne_gross_klein():
    assert pk.profil_finden("CGA:2")[0].kennung == "cga"


# --- Kommandozeile ---------------------------------------------------------


@pytest.fixture
def vorlage(tmp_path):
    pfad = tmp_path / "vorlage.png"
    pk.png_speichern(_verlauf(300, 400), pfad)
    return pfad


def test_cli_profil_passt_ein(vorlage, tmp_path, capsys):
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--profil", "cga:4", "-o", str(ziel)]) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape[:2] == (200, 320)
    assert _farben(ergebnis) <= {tuple(f) for f in pk.profil_finden("cga:4")[1].palette.tolist()}
    assert "320 x 200" in capsys.readouterr().out


def test_cli_bildschirm_vergroessert_mit_pixelform(vorlage, tmp_path):
    ziel = tmp_path / "aus.png"
    code = pk.main(
        [str(vorlage), "--profil", "cga:4", "--breite", "40", "--bildschirm", "-o", str(ziel)]
    )
    assert code == 0
    # 40 Spalten → 40 · 300 · 5 / (400 · 6) = 25 Zeilen; Faktoren 5 × 6
    assert pk.bild_laden(ziel).shape[:2] == (25 * 6, 40 * 5)


def test_cli_profil_zu_gross_meldet_fehler(vorlage, tmp_path, capsys):
    code = pk.main([str(vorlage), "--profil", "cga:4", "--breite", "321"])
    assert code == 1
    assert "höchstens 320 × 200" in capsys.readouterr().err


@pytest.mark.parametrize(
    "zusatz",
    [["--profil", "cga", "--farben", "4"], ["--profil", "cga", "--palette", "x.hex"]],
)
def test_cli_profil_schliesst_farben_und_palette_aus(vorlage, zusatz, capsys):
    with pytest.raises(SystemExit) as info:
        pk.main([str(vorlage), *zusatz])
    assert info.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


def test_cli_ohne_raster_und_profil(vorlage, capsys):
    with pytest.raises(SystemExit) as info:
        pk.main([str(vorlage)])
    assert info.value.code == 2
    assert "--profil oder --voreinstellung ist nötig" in capsys.readouterr().err


def test_cli_bildschirm_braucht_profil(vorlage, capsys):
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--breite", "8", "--bildschirm"])
    assert "--bildschirm braucht --profil" in capsys.readouterr().err


def test_cli_unbekanntes_profil(vorlage, capsys):
    assert pk.main([str(vorlage), "--profil", "gibtsnicht"]) == 1
    assert "Unbekanntes Profil" in capsys.readouterr().err


def test_cli_listet_profile(capsys):
    with pytest.raises(SystemExit) as info:
        pk.main(["--profile"])
    assert info.value.code == 0
    ausgabe = capsys.readouterr().out
    for profil in pk.EINGEBAUTE_PROFILE:
        assert f"{profil.kennung}:1" in ausgabe
    assert "cga:7" in ausgabe


# --- Nachträge nach der Prüfung ---------------------------------------------

SOLL = {
    "cga": [(320, 200, 4, 4)] * 6 + [(640, 200, 2, 2)],
    "tandy": [(160, 200, 16, 16), (320, 200, 16, 16), (640, 200, 4, 16)],
    "ega": [(320, 200, 16, 16), (640, 200, 16, 16), (640, 350, 16, 64)],
    "vga": [(320, 200, 256, 1 << 18), (640, 480, 16, 1 << 18)],
    "atari-st": [(320, 200, 16, 512), (640, 200, 4, 512)],
    "atari-st-mono": [(640, 400, 2, 2)],
    "atari-ste": [(320, 200, 16, 4096), (640, 200, 4, 4096)],
    "amiga-ocs": [(320, 256, 32, 4096), (320, 200, 32, 4096), (640, 256, 16, 4096),
                  (640, 200, 16, 4096), (320, 256, 64, 4096), (320, 200, 64, 4096),
                  (320, 256, 4096, 4096), (320, 200, 4096, 4096)],
    "amiga-aga": [(b, h, 256, 1 << 24) for b in (320, 640, 1280) for h in (256, 200)]
                 + [(b, h, 1 << 24, 1 << 24) for b in (320, 640, 1280) for h in (256, 200)],
    "cpc": [(160, 200, 16, 27), (320, 200, 4, 27), (640, 200, 2, 27)],
    "bbc": [
        (640, 256, 2, 8),
        (320, 256, 4, 8),
        (160, 256, 8, 8),
        (640, 256, 2, 2),
        (320, 256, 4, 4),
    ],
    "pc-98": [(640, 400, 16, 4096)],
    "lynx": [(160, 102, 16, 4096)],
    "hercules": [(720, 348, 2, 2)],
    "mac": [(512, 342, 2, 2)],
    "c64": [(320, 200, 16, 16), (160, 200, 16, 16)] * 2,
    "tms9918a": [(256, 192, 15, 15), (240, 192, 2, 15), (64, 48, 15, 15)],
    "nes": [(256, 240, 13, 54), (256, 224, 13, 54)],
    "master-system": [(256, 192, 32, 64)],
    "game-gear": [(160, 144, 32, 4096)],
    "mega-drive": [(320, 224, 61, 512), (320, 240, 61, 512), (256, 224, 61, 512),
                   (320, 224, 183, 512), (320, 240, 183, 512), (256, 224, 183, 512)],
    "snes": [(256, 224, 256, 1 << 15), (256, 239, 256, 1 << 15),
             (256, 224, 121, 1 << 15), (256, 239, 121, 1 << 15)],
    "game-boy-color": [(160, 144, 32, 1 << 15)],
    "game-boy-advance": [(240, 160, 256, 1 << 15), (240, 160, 241, 1 << 15)],
    "apple-ii": [(280, 192, 6, 6)],
    "atari-2600": [(40, 192, 128, 128)],
    "pc-engine": [(256, 224, 241, 512), (512, 240, 241, 512)],
    "neo-geo": [(320, 224, 256, 1 << 15)],
}  # fmt: skip
QUADRATISCH = {"lynx", "mac", "game-gear", "game-boy-color", "game-boy-advance", "tms9918a:2"}
# Aus dem Punkttakt gegen den NTSC-Takt quadratischer Pixel (6,136 MHz) hergeleitet.
AUS_DEM_TAKT = {"apple-ii": (6, 7), "atari-2600": (48, 7)}


def test_profiltabelle_stimmt_mit_der_doku():
    ist = {
        p.kennung: [(m.breite, m.hoehe, m.farbzahl, m.raumgroesse) for m in p.modi]
        for p in pk.EINGEBAUTE_PROFILE
    }
    assert ist == SOLL
    ordner = __import__("pathlib").Path(__file__).resolve().parent.parent / "docs"
    for datei in ("profile.md", "profile.en.md"):
        text = (ordner / datei).read_text(encoding="utf-8")
        for kennung in SOLL:
            assert f"| `{kennung}` |" in text, (datei, kennung)
    for profil in pk.EINGEBAUTE_PROFILE:
        for nummer, modus in enumerate(profil.modi, 1):
            if profil.kennung in AUS_DEM_TAKT:
                assert modus.pixelform == AUS_DEM_TAKT[profil.kennung]
            elif {profil.kennung, f"{profil.kennung}:{nummer}"} & QUADRATISCH:
                assert modus.pixelform == (1, 1), (profil.kennung, nummer)
            else:
                assert modus.pixelform == pk.pixelform_4_3(modus.breite, modus.hoehe)


def test_modusnamen_nennen_die_echte_farbzahl():
    for profil in pk.EINGEBAUTE_PROFILE:
        for modus in profil.modi:
            if modus.ham:
                assert f"HAM{modus.ham}, {modus.gleichzeitig} Grundfarben" in modus.name
                assert f"HAM{modus.ham}, {modus.gleichzeitig} base colours" in modus.name_en
            elif modus.palette is None and modus.gleichzeitig < modus.raumgroesse:
                assert f"{modus.gleichzeitig} aus {modus.raumgroesse} Farben" in modus.name, (
                    modus.name
                )
                assert f"{modus.gleichzeitig} of {modus.raumgroesse} colours" in modus.name_en


def test_herkunft_zweisprachig_und_readme_zaehlt_die_profile():
    for profil in pk.EINGEBAUTE_PROFILE:
        assert profil.herkunft and profil.herkunft_en, profil.kennung
        assert profil.herkunft != profil.herkunft_en, profil.kennung
        for wort in (" nicht ", " und ", " je ", " Farben"):
            assert wort not in profil.herkunft_en, (profil.kennung, wort)
        for wort in (" not ", " and ", " per ", " colours"):
            assert wort not in profil.herkunft, (profil.kennung, wort)
    wurzel = __import__("pathlib").Path(__file__).resolve().parent.parent
    zahl = len(pk.EINGEBAUTE_PROFILE)
    assert f"von {zahl} Systemen" in (wurzel / "README.md").read_text(encoding="utf-8")
    assert f"of {zahl} systems" in (wurzel / "README.en.md").read_text(encoding="utf-8")


def test_stichproben_der_formeln():
    vga = pk.profil_finden("vga:1")[1]
    assert vga.bits == (6, 6, 6)
    cpc = pk.profil_finden("cpc:2")[1]
    assert set(np.unique(cpc.farbraum).tolist()) == {0, 128, 255}
    bbc = pk.modus_palette(_verlauf(), pk.profil_finden("bbc:3")[1])
    assert len(bbc) == 8 and set(np.unique(bbc).tolist()) == {0, 255}
    assert pk.profil_finden("atari-ste")[1].bits == (4, 4, 4)
    assert pk.profil_finden("tandy:3")[1].farbraum.tolist() == (pk.rgbi_farben().tolist())
    colodore, pepto = pk.colodore_farben(), pk.pepto_2001_farben()
    for nummer, farben, breite in (
        (1, colodore, 320),
        (2, colodore, 160),
        (3, pepto, 320),
        (4, pepto, 160),
    ):
        modus = pk.profil_finden(f"c64:{nummer}")[1]
        assert modus.palette.tolist() == farben.tolist() and modus.breite == breite, nummer
    tms = pk.tms9918a_farben().tolist()
    assert pk.profil_finden("tms9918a:1")[1].palette.tolist() == tms
    assert pk.profil_finden("tms9918a:2")[1].farbraum.tolist() == tms
    assert pk.profil_finden("tms9918a:3")[1].palette.tolist() == tms
    bits = {"master-system": (2, 2, 2), "game-gear": (4, 4, 4), "snes": (5, 5, 5),
            "game-boy-color": (5, 5, 5), "game-boy-advance": (5, 5, 5),
            "neo-geo": (5, 5, 5)}  # fmt: skip
    for kennung, soll in bits.items():
        assert {m.bits for m in pk.profil_finden(kennung)[0].modi} == {soll}, kennung
    md = pk.profil_finden("mega-drive")[0].modi
    assert all(m.farbraum.tolist() == md[0].farbraum.tolist() for m in md)
    nes = pk.profil_finden("nes")[1].farbraum
    assert sorted(map(tuple, nes.tolist())) == sorted(set(map(tuple, pk.nes_farben().tolist())))


@pytest.mark.parametrize(("breite", "hoehe"), [(4000, 3000), (800, 600), (1024, 768), (640, 480)])
def test_einpassen_4_zu_3_fuellt_cga_genau(breite, hoehe):
    raster = pk.raster_einpassen(breite, hoehe, pk.profil_finden("cga:4")[1])
    assert (raster.spalten, raster.zeilen) == (320, 200)


@pytest.mark.parametrize(
    ("breite", "hoehe"),
    [(1, 1), (1, 500), (500, 1), (10000, 10), (100, 1000), (40, 30), (321, 201)],
)
@pytest.mark.parametrize("kennung", ["cga:4", "cga:7"])
def test_einpassen_kleine_und_extreme_vorlagen(breite, hoehe, kennung):
    modus = pk.profil_finden(kennung)[1]
    raster = pk.raster_einpassen(breite, hoehe, modus)
    assert 1 <= raster.spalten <= min(breite, modus.breite)
    assert 1 <= raster.zeilen <= min(hoehe, modus.hoehe)


def test_einpassen_haelt_das_verhaeltnis_auf_eine_zelle_genau():
    modus = pk.profil_finden("cga:7")[1]  # Pixelform 5 : 12
    raster = pk.raster_einpassen(1600, 900, modus)
    assert raster.spalten == 640
    # 640 · 5 · 900 / (1600 · 12) = 150 Zeilen
    assert raster.zeilen == 150


def test_extreme_vorlage_laeuft_durch_die_kette():
    bild = np.full((3, 900, 4), 200, np.uint8)
    ergebnis, _ = pk.verarbeiten(bild, pk.Einstellungen(modus=pk.profil_finden("cga:4")[1]))
    assert ergebnis.shape[0] <= 3 and ergebnis.shape[1] <= 320


def test_zielbreite_mit_anderer_pixelform():
    modus = pk.profil_finden("cga:7")[1]  # 5 : 12
    e = pk.Einstellungen(ziel_breite=320, modus=modus)
    raster = pk.raster_waehlen(np.zeros((900, 1600, 4), np.uint8), e)
    # 320 · 900 · 5 / (1600 · 12) = 75
    assert (raster.spalten, raster.zeilen) == (320, 75)


@pytest.mark.parametrize(
    "angaben", [{"ziel_hoehe": 201}, {"block": 2}, {"ziel_breite": 300, "ziel_hoehe": 201}]
)
def test_profil_raster_zu_gross(angaben):
    e = pk.Einstellungen(modus=pk.profil_finden("cga:4")[1], **angaben)
    with pytest.raises(pk.PixelkornFehler, match="höchstens 320 × 200"):
        pk.raster_waehlen(np.zeros((1000, 1000, 4), np.uint8), e)


def test_erkanntes_raster_im_modus_gilt():
    modus = _modus(palette=SW, breite=8, hoehe=8)
    erkannt = pk.raster_aus_zielgroesse(64, 64, 8, 8)
    e = pk.Einstellungen(automatisch=True, modus=modus)
    assert pk.raster_waehlen(np.zeros((64, 64, 4), np.uint8), e, erkannt) is erkannt


def test_profil_mit_dithering_und_transparenz():
    bild = _verlauf(120, 160)
    bild[:20, :20, 3] = 0
    modus = pk.profil_finden("atari-st:1")[1]
    e = pk.Einstellungen(
        modus=modus, dithering="floyd-steinberg", transparenz_schwelle=128, einzelpixel=True
    )
    ergebnis, palette = pk.verarbeiten(bild, e)
    assert ergebnis.shape[0] <= 200 and ergebnis.shape[1] <= 320
    assert len(palette) <= 16
    assert _farben(ergebnis) <= {tuple(f) for f in palette.tolist()}
    assert (ergebnis[0, 0, 3] == 0) and set(np.unique(ergebnis[..., 3]).tolist()) <= {0, 255}


def test_ganzer_raum_mit_umriss_waehlt_aus():
    modus = _modus(bits=(1, 1, 1), gleichzeitig=8)
    palette = pk.modus_palette(_verlauf(), modus, frei=1)
    assert len(palette) <= 7
    assert set(np.unique(palette).tolist()) <= {0, 255}


def test_einfarbiges_bild_und_gleicher_seed():
    einfarbig = np.full((10, 10, 4), 255, np.uint8)
    einfarbig[..., :3] = (100, 150, 200)
    modus = pk.profil_finden("atari-st:1")[1]
    assert pk.modus_palette(einfarbig, modus).tolist() == [[109, 146, 182]]
    eins = pk.modus_palette(_verlauf(), modus, seed=3)
    assert pk.modus_palette(_verlauf(), modus, seed=3).tolist() == eins.tolist()
    assert len(eins) >= 12


def test_einrasten_und_einpassen_veraendern_nichts():
    farben = np.array([[80, 80, 80], [1, 2, 3]], np.uint8)
    kopie = farben.copy()
    pk.farben_einrasten(farben, _modus(bits=(3, 3, 3), gleichzeitig=4))
    pk.farben_einrasten(farben, _modus(farbraum=SW, gleichzeitig=2))
    assert (farben == kopie).all()
    bild = _verlauf()
    vorher = bild.copy()
    pk.modus_palette(bild, pk.profil_finden("atari-st:1")[1])
    assert (bild == vorher).all()


def test_einrasten_mit_1_und_8_bit():
    farben = np.array([[100, 128, 200]], np.uint8)
    assert pk.farben_einrasten(farben, _modus(bits=(1, 1, 1), gleichzeitig=2)).tolist() == [
        [0, 255, 255]
    ]
    assert pk.farben_einrasten(farben, _modus(bits=(8, 8, 8), gleichzeitig=2)).tolist() == [
        [100, 128, 200]
    ]


def test_doppelte_farben_im_farbraum_zaehlen_einmal():
    raum = np.array([[0, 0, 0], [0, 0, 0], [255, 255, 255]], np.uint8)
    modus = _modus(farbraum=raum, gleichzeitig=4)
    assert modus.raumgroesse == 2
    assert pk.modus_palette(_verlauf(), modus).tolist() == SW.tolist()


@pytest.mark.parametrize(
    ("modus", "meldung"),
    [
        ({"breite": True, "hoehe": 8, "palette": ["#000000"]}, "ganze Zahl"),
        ({"breite": 8.0, "hoehe": 8, "palette": ["#000000"]}, "ganze Zahl"),
        ({"breite": 8, "hoehe": 8, "palette": ["#000000"], "bits": [1, 1, 1]}, "Genau eine"),
        ({"breite": 8, "hoehe": 8, "palette": ["#000000"], "gleichzeitig": 4}, "nur mit farbraum"),
        ({"breite": 8, "hoehe": 8, "pixelfrom": [5, 6], "palette": ["#000000"]}, "'pixelfrom'"),
        ({"breite": 8, "hoehe": 8, "pixelform": None, "palette": ["#000000"]}, "pixelform"),
        ({"name": {"en": "x"}, "breite": 8, "hoehe": 8, "palette": ["#000000"]}, "kein Text"),
        ({"name": {"de": "x", "en": 5}, "breite": 8, "hoehe": 8, "palette": ["#000000"]},
         "kein Text"),
    ],
)  # fmt: skip
def test_fehlerhafter_modus_im_json(tmp_path, modus, meldung):
    pfad = _profil_schreiben(tmp_path / "kaputt.json", modi=[modus])
    with pytest.raises(pk.PixelkornFehler, match=meldung):
        pk.profil_laden(pfad)


def test_unbekannter_schluessel_im_profil(tmp_path):
    pfad = _profil_schreiben(tmp_path / "kaputt.json", hekunft="Tippfehler")
    with pytest.raises(pk.PixelkornFehler, match="'hekunft'"):
        pk.profil_laden(pfad)


def test_name_nur_deutsch_und_ohne_herkunft(tmp_path):
    pfad = _profil_schreiben(tmp_path / "p.json", name={"de": "Nur deutsch"})
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    del daten["herkunft"]
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    profil = pk.profil_laden(pfad)
    assert (profil.name, profil.name_en) == ("Nur deutsch", "Nur deutsch")
    assert profil.anzeigename("en") == "Nur deutsch"
    assert profil.herkunft == "–"


def test_englischer_profilname(tmp_path):
    pfad = _profil_schreiben(tmp_path / "p.json", name={"de": "Mein", "en": "Mine"})
    assert pk.profil_laden(pfad).anzeigename("en") == "Mine"


def test_grenzwerte_gelten_genau(tmp_path):
    assert pk.MAX_PROFILDATEI == 256 * 1024
    modus = {"name": "x" * 100, "breite": 8, "hoehe": 8, "palette": ["#000000"]}
    pfad = _profil_schreiben(tmp_path / "p.json", modi=[modus] * 64)
    assert len(pk.profil_laden(pfad).modi) == 64


def test_profil_tief_verschachtelt(tmp_path):
    pfad = tmp_path / "tief.json"
    pfad.write_bytes(b"[" * 100000)
    with pytest.raises(pk.PixelkornFehler, match="kein gültiges JSON"):
        pk.profil_laden(pfad)


def test_profil_ist_ein_ordner(tmp_path):
    ordner = tmp_path / "ordner.json"
    ordner.mkdir()
    with pytest.raises(pk.PixelkornFehler, match="ordner.json"):
        pk.profil_laden(ordner)


@pytest.mark.parametrize("angabe", ["cga:²", "cga:٣"])
def test_nur_ascii_ziffern_als_modusnummer(angabe):
    with pytest.raises(pk.PixelkornFehler, match="Unbekanntes Profil"):
        pk.profil_finden(angabe)


def test_cli_eigenes_profil_und_block(vorlage, tmp_path, capsys):
    pfad = _profil_schreiben(tmp_path / "mein.json")
    ziel = tmp_path / "aus.png"
    code = pk.main([str(vorlage), "--profil", f"{pfad}:2", "--block", "10", "-o", str(ziel)])
    assert code == 0
    ergebnis = pk.bild_laden(ziel)
    # Block 10 breit, 5 hoch (Pixelform 2 : 1): 40 × 60 Zellen, höchstens 128 × 96
    assert ergebnis.shape[:2] == (60, 40)
    assert "von 8 Farben" in capsys.readouterr().out


def test_cli_leeres_profil(vorlage, capsys):
    assert pk.main([str(vorlage), "--profil", "", "--bildschirm"]) == 1
    assert "Unbekanntes Profil" in capsys.readouterr().err


def test_cli_bildschirm_mit_skalieren(vorlage, tmp_path):
    ziel = tmp_path / "aus.png"
    code = pk.main(
        [str(vorlage), "--profil", "cga:4", "--breite", "40", "--bildschirm",
         "--skalieren", "8", "-o", str(ziel)]
    )  # fmt: skip
    assert code == 0
    # Pixelform 5 : 6, mindestens 8 → Faktoren 10 × 12
    assert pk.bild_laden(ziel).shape[:2] == (25 * 12, 40 * 10)


def test_cli_profil_mit_auto(tmp_path):
    sprite = np.zeros((8, 8, 4), np.uint8)
    sprite[::2, ::2] = (255, 255, 255, 255)
    sprite[1::2, 1::2] = (0, 0, 0, 255)
    sprite[::2, 1::2] = (255, 0, 0, 255)
    sprite[1::2, ::2] = (0, 0, 255, 255)
    vorlage = tmp_path / "sprite.png"
    pk.png_speichern(pk.vergroessern(sprite, 8), vorlage)
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--profil", "mac", "--auto", "-o", str(ziel)]) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape[:2] == (8, 8)
    assert _farben(ergebnis) <= {(0, 0, 0), (255, 255, 255)}


def test_block_zu_schmal_fuer_breite_pixel():
    modus = pk.Modus("Breit", "Wide", 64, 64, pixelform=(16, 1), bits=(1, 1, 1), gleichzeitig=8)
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.raster_waehlen(np.zeros((64, 64, 4), np.uint8), pk.Einstellungen(block=1, modus=modus))
    assert str(info.value) == (
        "Bei der Pixelform 16 : 1 muss ein Block mindestens 16 Pixel breit sein, sonst wäre "
        "er weniger als ein Pixel hoch."
    )
    assert info.value.englisch.startswith("With the pixel shape 16 : 1 a block must be at least 16")
    # Genau an der Grenze ist ein Block ein Pixel hoch.
    raster = pk.raster_waehlen(
        np.zeros((64, 64, 4), np.uint8), pk.Einstellungen(block=16, modus=modus)
    )
    assert (raster.spalten, raster.zeilen) == (4, 64)


def test_begrenzt_lesen(tmp_path):
    datei = tmp_path / "d.bin"
    datei.write_bytes(b"12345")
    assert pk.begrenzt_lesen(datei, 5) == b"12345"
    assert pk.begrenzt_lesen(datei, 4) is None


def test_begrenzt_lesen_liest_nie_mehr_als_die_grenze(tmp_path, monkeypatch):
    # Eine riesige oder endlose Datei (Gerät, wachsende Datei) darf nicht ganz in den Speicher.
    angefragt = []

    class Endlos(io.RawIOBase):
        def readable(self):
            return True

        def read(self, n=-1):
            angefragt.append(n)
            return b"x" * (n if n >= 0 else 10_000_000)

    datei = tmp_path / "endlos"
    monkeypatch.setattr(type(datei), "open", lambda self, *a, **k: Endlos())
    assert pk.begrenzt_lesen(datei, 100) is None
    assert angefragt == [101]


def test_profil_waechst_nach_der_groessenpruefung(tmp_path, monkeypatch):
    # Die Größe laut Verzeichnis kann veraltet sein; gelesen wird trotzdem nur bis zur Grenze.
    datei = _profil_schreiben(tmp_path / "gross.json")
    monkeypatch.setattr(pk, "MAX_PROFILDATEI", 50)
    echt = type(datei).stat
    monkeypatch.setattr(
        type(datei),
        "stat",
        lambda self, **k: SimpleNamespace(st_size=1) if self == datei else echt(self, **k),
    )
    with pytest.raises(pk.PixelkornFehler, match="Datei zu groß \\(über 50 Bytes\\)"):
        pk.profil_laden(datei)


@pytest.mark.parametrize(
    "zeichen",
    ["\n", "\t", "\x1b", "\x85", "\u202e", "\u200f", "\u200d", "\u2028", "\u2029", "\ud800"],
)
def test_steuerzeichen_im_namen(tmp_path, zeichen):
    pfad = _profil_schreiben(tmp_path / "s.json", name=f"Mein{zeichen}System")
    with pytest.raises(pk.PixelkornFehler, match="name enthält Steuerzeichen"):
        pk.profil_laden(pfad)


def test_umlaute_und_zeichen_im_namen_bleiben_erlaubt(tmp_path):
    pfad = _profil_schreiben(tmp_path / "u.json", name="Größe – 8 Bit ★")
    assert pk.profil_laden(pfad).name == "Größe – 8 Bit ★"


def test_mindestblock_reicht_auch_wenn_man_ihn_genau_eingibt():
    modus = pk.Modus("Schief", "Skew", 64, 64, pixelform=(16, 3), bits=(1, 1, 1), gleichzeitig=8)
    bild = np.zeros((64, 64, 4), np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="mindestens 5.34 Pixel") as info:
        pk.raster_waehlen(bild, pk.Einstellungen(block=5, modus=modus))
    assert "at least 5.34 pixels" in info.value.englisch
    pk.raster_waehlen(bild, pk.Einstellungen(block=5.34, modus=modus))


@pytest.mark.parametrize("stamm", ["x\u202ey", "İ" * 200], ids=["richtungszeichen", "lang"])
def test_dateiname_den_die_oberflaeche_nicht_merken_koennte(tmp_path, stamm):
    # „İ“ wird klein zu zwei Zeichen: Die Kennung wäre länger als der Dateiname.
    pfad = _profil_schreiben(tmp_path / f"{stamm}.json")
    with pytest.raises(pk.PixelkornFehler, match="zu lang .*oder enthält Steuerzeichen") as info:
        pk.profil_laden(pfad)
    assert "\u202e" not in str(info.value)


def test_kennung_genau_an_der_grenze(tmp_path):
    pfad = _profil_schreiben(tmp_path / ("a" * 200 + ".json"))
    assert pk.profil_laden(pfad).kennung == "a" * 200


def test_fehlermeldungen_zeigen_dateinamen_ohne_steuerzeichen(tmp_path):
    fehlt = tmp_path / "f\u2028ehlt.json"
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.profil_laden(fehlt)
    assert "\u2028" not in str(info.value) and "f?ehlt.json" in str(info.value)
    modus_kaputt = _profil_schreiben(tmp_path / "m\u202eodus.json")
    daten = json.loads(modus_kaputt.read_text(encoding="utf-8"))
    daten["modi"][0]["breite"] = 99999
    modus_kaputt.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.profil_laden(modus_kaputt)
    assert str(info.value).startswith("Profil m?odus.json: ")


@pytest.mark.parametrize(
    "aenderung",
    [
        {"herkunft": {"de": "gut", "en": "b\nöse"}},
        {"name": {"de": "Mein", "en": "My\u2028system"}},
    ],
    ids=["herkunft_englisch", "name_nur_englisch"],
)
def test_steuerzeichen_auch_in_herkunft_und_englischem_namen(tmp_path, aenderung):
    pfad = _profil_schreiben(tmp_path / "s.json", **aenderung)
    with pytest.raises(pk.PixelkornFehler, match="enthält Steuerzeichen"):
        pk.profil_laden(pfad)


def test_steuerzeichen_im_modusnamen(tmp_path):
    pfad = _profil_schreiben(tmp_path / "s.json")
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    daten["modi"][0]["name"] = "kl\x1bein"
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match="enthält Steuerzeichen"):
        pk.profil_laden(pfad)


@pytest.mark.parametrize(
    ("roh", "gezeigt"),
    [("a\tb", "a?b"), ("x\u202ey\u2029", "x?y?"), ("Größe ★ – 8", "Größe ★ – 8"), ("", "")],
)
def test_lesbar(roh, gezeigt):
    assert pk.lesbar(roh) == gezeigt
    assert pk.hat_steuerzeichen(roh) is (roh != gezeigt)


def test_genannte_mindestbreite_reicht_fuer_jede_pixelform():
    bild = np.zeros((64, 64, 4), np.uint8)
    for a in range(1, 17):
        for b in range(1, 17):
            modus = pk.Modus("M", "M", 64, 64, pixelform=(a, b), bits=(1, 1, 1), gleichzeitig=8)
            try:
                pk.raster_waehlen(bild, pk.Einstellungen(block=1, modus=modus))
                assert a <= b, (a, b)  # hohe und quadratische Pixel: Block 1 geht immer
            except pk.PixelkornFehler as fehler:
                assert a > b, (a, b)
                genannt = float(str(fehler).split("mindestens ")[1].split(" Pixel")[0])
                pk.raster_waehlen(bild, pk.Einstellungen(block=genannt, modus=modus))


def test_block_knapp_unter_der_mindestbreite():
    modus = pk.Modus("Breit", "Wide", 64, 64, pixelform=(16, 1), bits=(1, 1, 1), gleichzeitig=8)
    with pytest.raises(pk.PixelkornFehler, match="mindestens 16 Pixel"):
        pk.raster_waehlen(
            np.zeros((64, 64, 4), np.uint8), pk.Einstellungen(block=15.99, modus=modus)
        )


# --- Abgeleitete Farben (Amiga EHB, Mega Drive Shadow/Highlight) -------------


def test_ehb_halbiert_jeden_4_bit_kanal_abgerundet():
    tabelle = pk.ehb_tabelle()
    assert tabelle.dtype == np.uint8 and tabelle.shape == (256,)
    stufen = np.arange(16) * 17
    assert tabelle[stufen].tolist() == [(n // 2) * 17 for n in range(16)]
    assert tabelle[255] == 119 and tabelle[17] == 0


def test_mega_drive_schatten_und_licht_nach_tmee():
    assert pk.MEGA_DRIVE_SCHATTEN == (0, 29, 52, 70, 87, 101, 116, 130)
    assert pk.MEGA_DRIVE_LICHT == (130, 144, 158, 172, 187, 206, 228, 255)
    modus = pk.profil_finden("mega-drive:4")[1]
    schatten, licht = modus.ableitungen
    stufen = list(pk.MEGA_DRIVE_STUFEN)
    assert schatten[stufen].tolist() == list(pk.MEGA_DRIVE_SCHATTEN)
    assert licht[stufen].tolist() == list(pk.MEGA_DRIVE_LICHT)


@pytest.mark.parametrize("name", ["amiga-ocs:5", "amiga-ocs:6", "mega-drive:4", "mega-drive:6"])
def test_abgeleitete_modi_waehlen_grundfarben_und_fuegen_ableitungen_an(name):
    modus = pk.profil_finden(name)[1]
    bild = _verlauf()
    palette = pk.modus_palette(bild, modus)
    grund = np.unique(
        pk.farben_einrasten(pk.kmeans_palette(bild, modus.gleichzeitig), modus), axis=0
    )
    erwartet = {tuple(g) for g in grund.tolist()}
    for tabelle in modus.ableitungen:
        erwartet |= {tuple(f) for f in tabelle[grund].tolist()}
    assert {tuple(f) for f in palette.tolist()} == erwartet
    assert len(grund) < len(palette) <= modus.farbzahl


def test_mega_drive_palette_hat_schatten_und_licht():
    palette = pk.modus_palette(_verlauf(), pk.profil_finden("mega-drive:4")[1])
    nur_schatten = {29, 70, 101, 130}
    nur_licht = {158, 187, 228}
    werte = set(palette.ravel().tolist())
    assert werte & nur_schatten and werte & nur_licht


def test_ehb_ergibt_halbhelle_fassung_jeder_grundfarbe():
    modus = pk.profil_finden("amiga-ocs:5")[1]
    palette = pk.modus_palette(_verlauf(), modus)
    farben = {tuple(f) for f in palette.tolist()}
    hell = [f for f in farben if max(f) > 119]
    assert hell
    for f in hell:
        assert tuple((v // 17 // 2) * 17 for v in f) in farben, f


def test_ableitungen_verbessern_das_ergebnis():
    bild = _verlauf()
    q = pk.srgb_zu_oklab(bild[..., :3].reshape(-1, 3))

    def fehler(palette):
        p = pk.srgb_zu_oklab(palette)
        return float(((q[:, None] - p[None]) ** 2).sum(2).min(1).mean())

    for ohne, mit in (("amiga-ocs:1", "amiga-ocs:5"), ("mega-drive:1", "mega-drive:4")):
        a = fehler(pk.modus_palette(bild, pk.profil_finden(ohne)[1]))
        b = fehler(pk.modus_palette(bild, pk.profil_finden(mit)[1]))
        assert b < a * 0.9, (mit, a, b)


def test_ableitung_wird_geprueft():
    with pytest.raises(pk.PixelkornFehler, match="256 Werten"):
        pk.Modus("x", "x", 8, 8, (1, 1), bits=(4, 4, 4), gleichzeitig=4,
                 ableitungen=(np.zeros(16, np.uint8),))  # fmt: skip
    with pytest.raises(pk.PixelkornFehler, match="256 Werten"):
        pk.Modus("x", "x", 8, 8, (1, 1), bits=(4, 4, 4), gleichzeitig=4,
                 ableitungen=(np.zeros(256, np.int64),))  # fmt: skip
    with pytest.raises(pk.PixelkornFehler, match="Ableitungen"):
        pk.Modus("x", "x", 8, 8, (1, 1), bits=(4, 4, 4), gleichzeitig=200,
                 ableitungen=(pk.ehb_tabelle(),))  # fmt: skip
    modus = pk.Modus("x", "x", 8, 8, (1, 1), bits=(4, 4, 4), gleichzeitig=128,
                     ableitungen=(pk.ehb_tabelle(),))  # fmt: skip
    assert modus.farbzahl == 256


def test_umriss_mit_ehb_haelt_einen_grundplatz_frei(monkeypatch):
    gefragt = []
    echt = pk.kmeans_palette

    def merken(bild, anzahl, seed=0, iterationen=50):
        gefragt.append(anzahl)
        return echt(bild, anzahl, seed, iterationen)

    monkeypatch.setattr(pk, "kmeans_palette", merken)
    modus = pk.profil_finden("amiga-ocs:5")[1]
    palette = pk.modus_palette(_verlauf(), modus, frei=1)
    assert gefragt == [31]
    assert len(palette) <= 62


@pytest.mark.parametrize("name", ["amiga-ocs:5", "mega-drive:4"])
@pytest.mark.parametrize("dithering", ["floyd-steinberg", "bayer4"])
def test_kette_mit_ableitungen_bleibt_in_der_palette(name, dithering):
    modus = pk.profil_finden(name)[1]
    e = pk.Einstellungen(ziel_breite=48, modus=modus, dithering=dithering)
    ergebnis, palette = pk.verarbeiten(_verlauf(), e)
    assert len(palette) <= modus.farbzahl
    assert _farben(ergebnis) <= {tuple(f) for f in palette.tolist()}


def test_umriss_mit_ehb_landet_in_palette_und_bild():
    modus = pk.profil_finden("amiga-ocs:5")[1]
    # Die Pixelform 5 : 6 macht das Raster höher; 30 Spalten passen in die Vorlage.
    e = pk.Einstellungen(ziel_breite=30, modus=modus, umriss_farbe=(10, 250, 10))
    ergebnis, palette = pk.verarbeiten(_quadrat_mit_rand(), e)
    gruen = (17, 255, 17)  # auf 4 Bit je Kanal eingerastet
    assert gruen in {tuple(f) for f in palette.tolist()}
    assert gruen in _farben(ergebnis)
    assert len(palette) <= modus.farbzahl
    assert _farben(ergebnis) <= {tuple(f) for f in palette.tolist()}


def test_kleiner_farbraum_bekommt_alle_ableitungen():
    raum = np.array([[0, 0, 0], [255, 255, 255], [255, 0, 0], [34, 68, 102]], np.uint8)
    modus = _modus(farbraum=raum, gleichzeitig=8, ableitungen=(pk.ehb_tabelle(),))
    palette = pk.modus_palette(_verlauf(), modus)
    erwartet = {tuple(f) for f in raum.tolist()} | {
        tuple(f) for f in pk.ehb_tabelle()[raum].tolist()
    }
    assert {tuple(f) for f in palette.tolist()} == erwartet


def test_cli_ehb_meldet_die_farbzahl_mit_ableitungen(vorlage, tmp_path, capsys):
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--profil", "amiga-ocs:5", "-o", str(ziel)]) == 0
    assert "von 64 Farben" in capsys.readouterr().out


# --- Eigene Profile schreiben ----------------------------------------------


def _ohne(profil):
    return pk.ohne_ableitungen(profil) if pk.hat_sonderregeln(profil) else profil


@pytest.mark.parametrize("profil", pk.EINGEBAUTE_PROFILE, ids=lambda p: p.kennung)
def test_jedes_eingebaute_profil_uebersteht_speichern_und_laden(tmp_path, profil):
    profil = _ohne(profil)
    pfad = tmp_path / f"{profil.kennung}.json"
    pk.profil_speichern(profil, pfad)
    zurueck = pk.profil_laden(pfad)
    assert (zurueck.name, zurueck.name_en, zurueck.herkunft, zurueck.herkunft_en) == (
        profil.name, profil.name_en, profil.herkunft, profil.herkunft_en
    )  # fmt: skip
    assert len(zurueck.modi) == len(profil.modi)
    for neu, alt in zip(zurueck.modi, profil.modi, strict=True):
        assert (neu.name, neu.name_en, neu.breite, neu.hoehe, neu.pixelform) == (
            alt.name, alt.name_en, alt.breite, alt.hoehe, alt.pixelform
        )  # fmt: skip
        assert (neu.bits, neu.gleichzeitig) == (alt.bits, alt.gleichzeitig)
        for feld in ("palette", "farbraum"):
            a, b = getattr(neu, feld), getattr(alt, feld)
            assert (a is None and b is None) or a.tolist() == b.tolist()


def test_eigenes_profil_uebersteht_speichern_und_laden(tmp_path):
    profil = pk.profil_laden(_profil_schreiben(tmp_path / "mein.json"))
    pk.profil_speichern(profil, tmp_path / "kopie.json")
    assert pk.profil_als_daten(pk.profil_laden(tmp_path / "kopie.json")) == pk.profil_als_daten(
        profil
    )
    daten = json.loads((tmp_path / "kopie.json").read_text(encoding="utf-8"))
    # Gleiche Namen in beiden Sprachen bleiben einfacher Text, verschiedene ein Paar.
    assert daten["modi"][0]["name"] == "klein"
    assert daten["modi"][1]["name"] == {"de": "bunt", "en": "colourful"}
    assert daten["herkunft"] == {"de": "Ausgedacht.", "en": "Made up."}
    assert "pixelform" not in daten["modi"][0] and daten["modi"][1]["pixelform"] == [2, 1]


def test_ohne_herkunft_wird_keine_geschrieben(tmp_path):
    profil = pk.profil_aus_daten({"format": 1, "name": "X", "modi": [{"breite": 8, "hoehe": 8,
                                  "palette": ["#000000"]}]}, "x")  # fmt: skip
    assert "herkunft" not in pk.profil_als_daten(profil)


def test_abgeleitete_farben_werden_nicht_still_weggelassen():
    amiga = next(p for p in pk.EINGEBAUTE_PROFILE if p.kennung == "amiga-ocs")
    with pytest.raises(pk.PixelkornFehler, match="abgeleitete Farben") as info:
        pk.profil_als_daten(amiga)
    assert "derived colours" in info.value.englisch
    ohne = pk.ohne_ableitungen(amiga)
    assert not any(m.ableitungen for m in ohne.modi)
    assert [m.name for m in ohne.modi] == [m.name for m in amiga.modi]
    assert any(m.ableitungen for m in amiga.modi)  # Die Vorlage bleibt unverändert.


def test_zu_grosses_profil_wird_nicht_geschrieben(tmp_path):
    raum = [f"#{i:06X}" for i in range(0, 4096 * 4096, 4096)]
    modi = [{"breite": 8, "hoehe": 8, "farbraum": raum, "gleichzeitig": 16}] * 8
    profil = pk.profil_aus_daten({"format": 1, "name": "Groß", "modi": modi}, "gross")
    ziel = tmp_path / "gross.json"
    with pytest.raises(pk.PixelkornFehler, match="höchstens 262144") as info:
        pk.profil_speichern(profil, ziel)
    assert "at most 262144" in info.value.englisch
    assert list(tmp_path.iterdir()) == []


def test_speichern_ohne_ordner_laesst_nichts_zurueck(tmp_path):
    profil = pk.profil_laden(_profil_schreiben(tmp_path / "mein.json"))
    with pytest.raises(OSError):
        pk.profil_speichern(profil, tmp_path / "fehlt" / "x.json")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["mein.json"]


def test_profil_aus_daten_meldet_ohne_dateinamen():
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.profil_aus_daten({"format": 1, "name": "X", "modi": []}, "x")
    assert str(info.value) == "modi fehlt oder ist leer."
    with pytest.raises(pk.PixelkornFehler, match="leer, zu lang"):
        pk.profil_aus_daten({"format": 1, "name": "X", "modi": [{"breite": 8, "hoehe": 8,
                             "palette": ["#000000"]}]}, "")  # fmt: skip


def test_herkunft_darf_laenger_sein_als_ein_name():
    def mit(herkunft):
        return {"format": 1, "name": "X", "herkunft": herkunft,
                "modi": [{"breite": 8, "hoehe": 8, "palette": ["#000000"]}]}  # fmt: skip

    assert len(pk.profil_aus_daten(mit("q" * pk.MAX_HERKUNFT), "x").herkunft) == pk.MAX_HERKUNFT
    with pytest.raises(pk.PixelkornFehler, match="herkunft ist länger als 600"):
        pk.profil_aus_daten(mit("q" * (pk.MAX_HERKUNFT + 1)), "x")
    with pytest.raises(pk.PixelkornFehler, match="name ist länger als 100"):
        pk.profil_aus_daten({**mit("q"), "name": "n" * 101}, "x")


@pytest.mark.parametrize(
    ("name", "kennung"),
    [
        ("Mein Rechner", "mein-rechner"),
        ("Ärger mit Öl & Süß", "aerger-mit-oel-suess"),
        ("Café 64", "cafe-64"),
        ("  --CGA--  ", "cga-2"),
        ("!!!", "profil"),
        ("日本", "profil"),
        ("CON", "con-profil"),
        ("lpt9", "lpt9-profil"),
        ("com10", "com10"),
        ("a" * 80, "a" * 60),
        ("a" * 59 + " b", "a" * 59),
    ],
)
def test_kennung_aus_name(name, kennung):
    assert pk.kennung_aus_name(name, {"cga"}) == kennung


def test_kennung_aus_name_zaehlt_weiter_bis_frei():
    assert pk.kennung_aus_name("Mein", {"mein", "mein-2", "mein-3"}) == "mein-4"
    assert pk.kennung_aus_name("Mein") == "mein"


def test_kennung_aus_name_beachtet_gross_klein_der_belegten():
    assert pk.kennung_aus_name("CGA", {"CGA"}) == "cga-2"
    assert pk.kennung_aus_name("Mein", {"Mein", "MEIN-2"}) == "mein-3"


def _klein(name="Klein", herkunft="–"):
    return pk.profil_aus_daten(
        {"format": 1, "name": name, "herkunft": herkunft,
         "modi": [{"breite": 8, "hoehe": 8, "palette": ["#000000"]}]},
        "klein",
    )  # fmt: skip


def test_speichern_ersetzt_eine_vorhandene_datei(tmp_path):
    ziel = tmp_path / "klein.json"
    pk.profil_speichern(_klein("Erst"), ziel)
    pk.profil_speichern(_klein("Dann"), ziel)
    assert pk.profil_laden(ziel).name == "Dann"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["klein.json"]


def test_groessengrenze_zaehlt_bytes_nicht_zeichen(tmp_path, monkeypatch):
    profil = _klein(herkunft="€" * 100)
    groesse = len((json.dumps(pk.profil_als_daten(profil), ensure_ascii=False, indent=2)
                   + "\n").encode())  # fmt: skip
    monkeypatch.setattr(pk, "MAX_PROFILDATEI", groesse)
    pk.profil_speichern(profil, tmp_path / "klein.json")
    assert pk.profil_laden(tmp_path / "klein.json").herkunft == "€" * 100
    monkeypatch.setattr(pk, "MAX_PROFILDATEI", groesse - 1)
    with pytest.raises(pk.PixelkornFehler, match=f"{groesse} Bytes groß"):
        pk.profil_speichern(profil, tmp_path / "zwei.json")
    assert not (tmp_path / "zwei.json").exists()


@pytest.mark.parametrize(
    ("wurzel", "meldung"),
    [(None, "kein JSON-Objekt"), ([], "kein JSON-Objekt"), ("x", "kein JSON-Objekt"),
     (3, "kein JSON-Objekt"), ({"format": True}, "format fehlt")],
    ids=repr,
)  # fmt: skip
def test_profil_aus_daten_lehnt_falsche_wurzel_ab(wurzel, meldung):
    with pytest.raises(pk.PixelkornFehler, match=meldung):
        pk.profil_aus_daten(wurzel, "x")


def test_zu_neues_format_ohne_und_mit_dateinamen(tmp_path):
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.profil_aus_daten({"format": 99}, "x")
    assert str(info.value).startswith("Formatversion 99 ist neuer")
    assert info.value.englisch.startswith("format version 99 is newer")
    pfad = tmp_path / "neu.json"
    pfad.write_text('{"format": 99}', encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.profil_laden(pfad)
    assert str(info.value).startswith("Profil neu.json: Formatversion 99")


@pytest.mark.parametrize(
    "aenderung",
    [
        {"name": "zwei\nZeilen"},
        {"name": "n" * 101},
        {"name": "  "},
        {"herkunft": "h" * 601},
        {"name": "\ud800"},
    ],
    ids=["steuerzeichen", "name_zu_lang", "name_leer", "herkunft_zu_lang", "surrogat"],
)
def test_ungueltiges_profil_wird_nicht_gespeichert(tmp_path, aenderung):
    gut = _klein()
    werte = {"name": gut.name, "herkunft": gut.herkunft} | aenderung
    kaputt = pk.Profil("klein", werte["name"], werte["name"], werte["herkunft"],
                       werte["herkunft"], gut.modi)  # fmt: skip
    with pytest.raises(pk.PixelkornFehler):
        pk.profil_speichern(kaputt, tmp_path / "klein.json")
    assert list(tmp_path.iterdir()) == []


def test_zu_viele_modi_werden_nicht_gespeichert(tmp_path):
    gut = _klein()
    kaputt = pk.Profil("klein", "K", "K", "–", "–", gut.modi * (pk.MAX_PROFIL_MODI + 1))
    with pytest.raises(pk.PixelkornFehler, match="mehr als 64 Modi"):
        pk.profil_speichern(kaputt, tmp_path / "klein.json")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("daten", "englisch"),
    [
        ({"format": 1, "name": "X", "modi": []}, "modi is missing or empty."),
        ({"format": 1, "name": "X", "modi": [{"breite": 8}], "farbe": 1},
         "unknown key 'farbe' in the file."),
        ({"format": 1, "name": "X", "modi": [{"breite": "8", "hoehe": 8}]},
         "breite needs a whole number."),
        ({"format": 1, "name": "X", "modi": [{"name": "a\tb", "breite": 8, "hoehe": 8}]},
         "name of mode 1 contains control characters."),
        ({"format": 1, "name": "X", "modi": [{"breite": 8, "hoehe": 8, "palette": ["rot"]}]},
         "not a colour in the format #RRGGBB: 'rot'."),
    ],
    ids=["modi", "schluessel", "zahl", "modusname", "farbe"],
)  # fmt: skip
def test_aufbaufehler_haben_eine_englische_fassung(daten, englisch):
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.profil_aus_daten(daten, "x")
    assert info.value.englisch == englisch
    assert str(info.value) != englisch

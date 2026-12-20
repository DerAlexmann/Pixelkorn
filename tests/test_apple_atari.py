"""Apple II Hi-Res und Atari 2600 (Etappe 7d): Regel, Löser, Prüfer, Paletten, Profile."""

import itertools

import numpy as np
import pytest

import pixelkern as pk

FARBEN = pk.apple_farben()
SCHWARZ, VIOLETT, GRUEN, BLAU, ORANGE, WEISS = range(6)


def _bild(rgb, alpha=255):
    rgb = np.asarray(rgb, np.uint8)
    a = np.full(rgb.shape[:2] + (1,), alpha, np.uint8)
    return np.concatenate([rgb, a], -1)


def _verlauf(hoehe=24, breite=70):
    y, x = np.mgrid[0:hoehe, 0:breite]
    rgb = np.stack([x * 255 // (breite - 1), y * 255 // (hoehe - 1), (x * 7 + y * 3) % 256], -1)
    return _bild(rgb)


def _profil(kennung):
    return next(p for p in pk.EINGEBAUTE_PROFILE if p.kennung == kennung)


def _gueltig(werte):
    """Ein Bild, das ein Apple II aus diesen Bytes zeigt."""
    return _bild(FARBEN[pk.apple_anzeige(np.asarray(werte))])


# --- Farben und Regel --------------------------------------------------------


def test_apple_farben_nach_technote_63():
    erwartet = [
        [0, 0, 0],
        [0xDD, 0x22, 0xDD],
        [0x11, 0xDD, 0x00],
        [0x22, 0x22, 0xFF],
        [0xFF, 0x66, 0x00],
        [255, 255, 255],
    ]
    assert FARBEN.tolist() == erwartet


@pytest.mark.parametrize(
    ("werte", "erwartet"),
    [
        ([[0x01, 0]], [VIOLETT] + [SCHWARZ] * 13),  # Spalte 0, gerade, Bit 7 aus
        ([[0x81, 0]], [BLAU] + [SCHWARZ] * 13),  # Bit 7 an
        ([[0x02, 0]], [SCHWARZ, GRUEN] + [SCHWARZ] * 12),  # Spalte 1, ungerade
        ([[0x82, 0]], [SCHWARZ, ORANGE] + [SCHWARZ] * 12),
        ([[0x03, 0]], [WEISS, WEISS] + [SCHWARZ] * 12),  # Nachbarn: weiß
        ([[0x05, 0]], [VIOLETT, SCHWARZ, VIOLETT] + [SCHWARZ] * 11),
        ([[0, 0x01]], [SCHWARZ] * 7 + [GRUEN] + [SCHWARZ] * 6),  # Byte 1: Spalte 7 ungerade
        ([[0x40, 0x01]], [SCHWARZ] * 6 + [WEISS, WEISS] + [SCHWARZ] * 6),  # über die Grenze
        ([[0x40, 0x81]], [SCHWARZ] * 6 + [WEISS, WEISS] + [SCHWARZ] * 6),  # Gruppe egal
        ([[0x40, 0]], [SCHWARZ] * 6 + [VIOLETT] + [SCHWARZ] * 7),
    ],
)
def test_anzeige_folgt_dem_handbuch(werte, erwartet):
    assert pk.apple_anzeige(werte).tolist() == [erwartet]


def test_loeser_findet_das_minimum_wie_eine_vollsuche():
    rng = np.random.default_rng(3)
    kosten = rng.random((4, 14, 6))
    alle = np.array(list(itertools.product(range(256), repeat=2)))
    anzeige = pk.apple_anzeige(alle)  # 65536 × 14
    for y in range(len(kosten)):
        summen = kosten[y, np.arange(14), anzeige].sum(1)
        werte = pk._apple_lauf(kosten[y : y + 1])[0]
        gefunden = kosten[y, np.arange(14), pk.apple_anzeige(werte[None])[0]].sum()
        assert gefunden == pytest.approx(summen.min())


def test_rechts_vom_letzten_byte_ist_kein_punkt():
    # Letzte Spalte will Weiß; allein wäre ein Punkt dort farbig, erst mit dem Nachbarn weiß.
    kosten = np.zeros((1, 14, 6))
    kosten[0, :, 1:] = 1.0
    kosten[0, 13, :] = 10.0
    kosten[0, 13, WEISS] = 0.0
    werte = pk._apple_lauf(kosten)
    assert pk.apple_anzeige(werte)[0, 12:].tolist() == [WEISS, WEISS]


def test_loeser_bei_gleichstand_der_kleinste_bytewert():
    werte = pk._apple_lauf(np.zeros((2, 21, 6)))
    assert werte.tolist() == [[0, 0, 0], [0, 0, 0]]


# --- Löser und Prüfer --------------------------------------------------------


def test_fertiges_bild_bleibt_gleich():
    werte = np.random.default_rng(7).integers(0, 256, (6, 5))
    bild = _gueltig(werte)
    assert np.array_equal(pk.apple_anwenden(bild, FARBEN), bild)
    assert pk.apple_verstoss(bild, FARBEN) is None


@pytest.mark.parametrize("verfahren", ["aus", "bayer4", "bayer8"])
def test_ergebnis_haelt_die_regel_ein(verfahren):
    ergebnis = pk.apple_anwenden(_verlauf(), FARBEN, verfahren)
    assert ergebnis.shape == (24, 70, 4)
    assert pk.apple_verstoss(ergebnis, FARBEN) is None


def test_bayer_aendert_das_ergebnis():
    flach = _bild(np.full((14, 28, 3), 120))
    assert not np.array_equal(
        pk.apple_anwenden(flach, FARBEN), pk.apple_anwenden(flach, FARBEN, "bayer4")
    )


@pytest.mark.parametrize("verfahren", ["floyd-steinberg", "atkinson"])
def test_fehlerverteilung_wird_abgelehnt(verfahren):
    with pytest.raises(pk.PixelkornFehler, match="nur Bayer"):
        pk.apple_anwenden(_verlauf(), FARBEN, verfahren)


def test_pruefer_meldet_die_erste_falsche_stelle():
    bild = _gueltig(np.zeros((3, 2), int))
    bild[1, 4, :3] = FARBEN[VIOLETT]  # Spalte 4 gerade, aber dahinter Grün an Spalte 5
    bild[1, 5, :3] = FARBEN[GRUEN]
    assert pk.apple_verstoss(bild, FARBEN) == (1, 4)
    bild2 = _gueltig(np.zeros((2, 1), int))
    bild2[0, 3, :3] = FARBEN[VIOLETT]  # Violett nur in geraden Spalten
    assert pk.apple_verstoss(bild2, FARBEN) == (0, 3)


def test_pruefer_zaehlt_durchsichtige_pixel_mit():
    bild = _gueltig(np.zeros((1, 1), int))
    bild[0, 1, :3] = FARBEN[VIOLETT]
    bild[..., 3] = 0
    assert pk.apple_verstoss(bild, FARBEN) == (0, 1)


def test_durchsichtige_pixel_zaehlen_beim_loesen_nicht():
    bild = _bild(np.zeros((1, 7, 3)))
    bild[0, 1, :3] = FARBEN[GRUEN]
    # Gezählt würden die weißen Nachbarn auch Spalte 1 weiß machen.
    bild[0, [0, 2], :3] = 255
    bild[0, 0, 3] = 0
    bild[0, 2, 3] = 0
    ergebnis = pk.apple_anwenden(bild, FARBEN)
    assert ergebnis[0, 1, :3].tolist() == FARBEN[GRUEN].tolist()
    assert ergebnis[..., 3].tolist() == bild[..., 3].tolist()


def test_breite_nicht_durch_sieben_teilbar():
    ergebnis = pk.apple_anwenden(_verlauf(4, 30), FARBEN)
    assert ergebnis.shape == (4, 30, 4)
    assert pk.apple_verstoss(ergebnis, FARBEN) is None


def test_falsche_farbzahl():
    with pytest.raises(pk.PixelkornFehler, match="genau 6"):
        pk.apple_anwenden(_verlauf(), FARBEN[:5])


@pytest.mark.parametrize("farben", [FARBEN[::-1], FARBEN[[0, 2, 1, 3, 4, 5]], FARBEN // 2])
def test_andere_farben_oder_folge_werden_abgelehnt(farben):
    with pytest.raises(pk.PixelkornFehler, match="Folge Schwarz"):
        pk.apple_anwenden(_verlauf(), np.ascontiguousarray(farben))
    with pytest.raises(pk.PixelkornFehler, match="Folge Schwarz"):
        pk.apple_verstoss(_verlauf(), np.ascontiguousarray(farben))


@pytest.mark.parametrize(("hoehe", "breite"), [(1, 4097), (300, 3500)])
def test_zu_grosse_bilder_werden_gemeldet(hoehe, breite):
    with pytest.raises(pk.PixelkornFehler, match="zu groß für Apple II"):
        pk.apple_anwenden(_bild(np.zeros((hoehe, breite, 3))), FARBEN)


def test_grenzgroesse_rechnet_in_bloecken(monkeypatch):
    aufrufe = []
    lauf = pk._apple_lauf
    monkeypatch.setattr(pk, "_apple_lauf", lambda k: aufrufe.append(len(k)) or lauf(k))
    monkeypatch.setattr(pk, "_APPLE_BLOCK", 20)  # 10 Bytes je Zeile → 2 Zeilen je Block
    bild = _verlauf(5, 70)
    ergebnis = pk.apple_anwenden(bild, FARBEN)
    assert aufrufe == [2, 2, 1]
    monkeypatch.setattr(pk, "_APPLE_BLOCK", 4096)
    assert np.array_equal(ergebnis, pk.apple_anwenden(bild, FARBEN))


@pytest.mark.parametrize(("hoehe", "breite"), [(1, 7), (1, 3), (5, 1)])
@pytest.mark.parametrize("verfahren", ["aus", "bayer2"])
def test_kleinstbilder(hoehe, breite, verfahren):
    bild = np.random.default_rng(hoehe * 10 + breite).integers(0, 256, (hoehe, breite, 4))
    bild = bild.astype(np.uint8)
    bild[..., 3] = 255
    ergebnis = pk.apple_anwenden(bild, FARBEN, verfahren)
    assert ergebnis.shape == bild.shape
    assert pk.apple_verstoss(ergebnis, FARBEN) is None


def test_ganz_durchsichtig_bleibt_durchsichtig():
    bild = _bild(np.full((3, 14, 3), 200), alpha=0)
    ergebnis = pk.apple_anwenden(bild, FARBEN)
    assert (ergebnis[..., 3] == 0).all()
    assert (ergebnis[..., :3] == 0).all()  # ohne Ziel bleibt jedes Byte 0


# --- Modus und Verarbeitung -------------------------------------------------


@pytest.mark.parametrize(
    ("angaben", "text"),
    [
        ({"breite": 281}, "durch 7"),
        ({"palette": FARBEN[:5]}, "genau 6"),
        ({"zellen": pk.Zellen(7, 8, 2)}, "keine Zellregel"),
        ({"palette": None, "bits": (4, 4, 4), "gleichzeitig": 6}, "festen Palette"),
    ],
)
def test_modus_prueft_die_apple_regel(angaben, text):
    werte = {"breite": 280, "palette": FARBEN} | angaben
    with pytest.raises(pk.PixelkornFehler, match=text):
        pk.Modus("A", "A", hoehe=192, apple_hires=True, **werte)


def test_apple_profil():
    modus = _profil("apple-ii").modi[0]
    assert (modus.breite, modus.hoehe, modus.pixelform) == (280, 192, (6, 7))
    assert modus.apple_hires and "Hi-Res" in modus.regel()
    assert "hi-res" in modus.regel("en")
    assert pk.hat_sonderregeln(_profil("apple-ii"))
    assert not pk.ohne_ableitungen(_profil("apple-ii")).modi[0].apple_hires


@pytest.mark.parametrize("verfahren", ["aus", "bayer4"])
def test_verarbeiten_haelt_die_regel_ein(verfahren):
    modus = _profil("apple-ii").modi[0]
    e = pk.Einstellungen(ziel_breite=70, modus=modus, dithering=verfahren)
    ergebnis, palette = pk.verarbeiten(_verlauf(48, 140), e)
    assert ergebnis.shape[1] == 70
    assert np.array_equal(palette, FARBEN)
    assert pk.apple_verstoss(ergebnis, FARBEN) is None


@pytest.mark.parametrize("erweitern", [False, True])
def test_umriss_und_hintergrund_halten_die_regel_ein(erweitern):
    modus = _profil("apple-ii").modi[0]
    bild = _bild(np.zeros((40, 80, 3)))
    bild[10:30, 20:60, :3] = (40, 200, 40)
    e = pk.Einstellungen(
        ziel_breite=56,
        modus=modus,
        umriss_farbe=tuple(FARBEN[VIOLETT]),  # violett nur in geraden Spalten
        umriss_erweitern=erweitern,
        hintergrund_farbe=(0, 0, 0),
    )
    ergebnis, palette = pk.verarbeiten(bild, e)
    assert len(palette) == 6
    assert ergebnis.shape[1] == 56 + 2 * erweitern
    assert pk.apple_verstoss(ergebnis, FARBEN) is None
    assert (ergebnis[..., 3] == 0).any() and (ergebnis[..., 3] == 255).any()


def test_zweiter_durchgang_haelt_die_deckkraft(monkeypatch):
    modus = _profil("apple-ii").modi[0]
    bild = _bild(np.zeros((40, 80, 3)))
    bild[10:30, 20:60, :3] = (40, 200, 40)
    e = pk.Einstellungen(ziel_breite=56, modus=modus, hintergrund_farbe=(0, 0, 0))
    gesehen = []
    anwenden = pk.apple_anwenden

    def merken(b, *rest):
        gesehen.append(b[..., 3].copy())
        return anwenden(b, *rest)

    monkeypatch.setattr(pk, "apple_anwenden", merken)
    ergebnis, _ = pk.verarbeiten(bild, e)
    assert len(gesehen) == 2
    assert (gesehen[1] == 255).all()  # der zweite Durchgang zählt auch Durchsichtiges
    assert set(np.unique(ergebnis[..., 3])) == {0, 255}
    innen = ergebnis[10:18, 18:38, 3]  # die grüne Fläche, auf 0,7 verkleinert
    assert (innen == 255).all()


def test_zweiter_durchgang_laesst_gueltige_bilder_stehen():
    modus = _profil("apple-ii").modi[0]
    werte = np.random.default_rng(11).integers(0, 256, (12, 4))
    werte[:, 0] = 0  # linker Rand schwarz, damit der Hintergrund dort greift
    bild = _gueltig(werte)
    e = pk.Einstellungen(ziel_breite=28, ziel_hoehe=12, modus=modus, hintergrund_farbe=(0, 0, 0))
    ergebnis, _ = pk.verarbeiten(bild, e)
    assert np.array_equal(ergebnis[..., :3], bild[..., :3])
    assert (ergebnis[:, :7, 3] == 0).all()


def test_auf_inhalt_schneidet_in_ganzen_bytepaaren():
    modus = _profil("apple-ii").modi[0]
    bild = _bild(np.zeros((40, 140, 3)))
    bild[10:20, 60:75, :3] = 255
    e = pk.Einstellungen(
        ziel_breite=140, modus=modus, hintergrund_farbe=(0, 0, 0), auf_inhalt_rand=0
    )
    ergebnis, _ = pk.verarbeiten(bild, e)
    # Inhalt in den Spalten 60–74: Bytepaare ab 56 bis 84.
    assert ergebnis.shape[1] == 28
    assert (ergebnis[:, 4:19, :3] == 255).any()
    voll, _ = pk.verarbeiten(bild, pk.Einstellungen(ziel_breite=140, modus=modus))
    sichtbar = ergebnis[..., 3] > 0
    zeilen = np.flatnonzero((voll[..., :3] != 0).any((1, 2)))
    oben = zeilen[0]
    teil = voll[oben : oben + ergebnis.shape[0], 56:84, :3]
    assert np.array_equal(ergebnis[..., :3][sichtbar], teil[sichtbar])


def test_kommandozeile_lehnt_fehlerverteilung_ab(tmp_path, capsys):
    from PIL import Image

    vorlage = tmp_path / "v.png"
    ziel = tmp_path / "z.png"
    Image.fromarray(_verlauf(96, 280)).save(vorlage)
    code = pk.main(
        [str(vorlage), "--profil", "apple-ii", "--dithering", "floyd-steinberg", "-o", str(ziel)]
    )
    assert code != 0
    assert not ziel.exists()
    assert "nur Bayer" in capsys.readouterr().err


def test_apple_profil_laesst_sich_nicht_als_datei_speichern(tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="Hi-Res-Regel des Apple II"):
        pk.profil_als_daten(_profil("apple-ii"))
    kopie = pk.ohne_ableitungen(_profil("apple-ii"))
    datei = tmp_path / "apple.json"
    import json

    datei.write_text(json.dumps(pk.profil_als_daten(kopie)), encoding="utf-8")
    geladen = pk.profil_laden(datei)
    assert not geladen.modi[0].apple_hires
    assert np.array_equal(geladen.modi[0].palette, FARBEN)


def test_profildatei_mit_apple_hires_wird_abgelehnt(tmp_path):
    import json

    daten = pk.profil_als_daten(pk.ohne_ableitungen(_profil("apple-ii")))
    daten["modi"][0]["apple_hires"] = True
    datei = tmp_path / "apple.json"
    datei.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match="apple_hires"):
        pk.profil_laden(datei)


def test_kommandozeile_mit_apple_profil(tmp_path):
    vorlage = tmp_path / "v.png"
    ziel = tmp_path / "z.png"
    from PIL import Image

    Image.fromarray(_verlauf(96, 280)).save(vorlage)
    assert pk.main([str(vorlage), "--profil", "apple-ii", "-o", str(ziel)]) == 0
    ergebnis = np.asarray(Image.open(ziel).convert("RGBA"))
    assert pk.apple_verstoss(ergebnis, FARBEN) is None


# --- Atari 2600 -------------------------------------------------------------


def test_atari_palette_hat_128_verschiedene_farben():
    farben = pk.atari_farben()
    assert farben.shape == (128, 3)
    assert len(np.unique(farben, axis=0)) == 128


def test_atari_farbton_null_ist_grau_in_gleichen_stufen():
    grau = pk.atari_farben()[:8].astype(int)
    assert (grau[:, 0] == grau[:, 1]).all() and (grau[:, 1] == grau[:, 2]).all()
    assert grau[:, 0].tolist() == [round(h * 255 / 7) for h in range(8)]


def test_atari_farbtoene_im_abstand_von_24_grad_ab_der_burstphase():
    farben = pk.atari_farben(0.2).astype(float) / 255
    hell = 3  # mittlere Stufe, keine Kanalgrenze erreicht
    winkel = []
    for ton in range(1, 16):
        r, g, b = farben[ton * 8 + hell]
        y = 0.299 * r + 0.587 * g + 0.114 * b
        winkel.append(np.degrees(np.arctan2((r - y) / 1.140, (b - y) / 2.032)) % 360)
    assert winkel[0] == pytest.approx(180, abs=1.5)
    gedreht = np.degrees(np.unwrap(np.radians(winkel)) - np.radians(winkel[0]))
    assert gedreht == pytest.approx(-24.0 * np.arange(15), abs=1.5)


def test_atari_profil():
    modus = _profil("atari-2600").modi[0]
    assert (modus.breite, modus.hoehe, modus.pixelform) == (40, 192, (48, 7))
    assert modus.zellen == pk.Zellen(40, 1, 2)
    assert len(modus.palette) == 128


def test_atari_verarbeiten_zwei_farben_je_zeile():
    modus = _profil("atari-2600").modi[0]
    e = pk.Einstellungen(modus=modus)
    ergebnis, _ = pk.verarbeiten(_verlauf(300, 400), e)
    assert ergebnis.shape[1] <= 40 and ergebnis.shape[0] <= 192
    for zeile in ergebnis[..., :3]:
        assert len(np.unique(zeile, axis=0)) <= 2
    assert len(np.unique(ergebnis[..., :3].reshape(-1, 3), axis=0)) > 8


# --- Pixelform --------------------------------------------------------------


def test_pixelform_bis_64():
    pk.Modus("P", "P", 40, 192, (64, 1), FARBEN)
    with pytest.raises(pk.PixelkornFehler, match="1 bis 64"):
        pk.Modus("P", "P", 40, 192, (65, 1), FARBEN)


@pytest.mark.parametrize(
    ("breite", "hoehe", "form"),
    [(320, 200, (5, 6)), (640, 200, (5, 12)), (640, 350, (8, 11)), (512, 342, (8, 9))],
)
def test_4_3_naeherung_bleibt_bei_kleinen_zahlen(breite, hoehe, form):
    assert pk.pixelform_4_3(breite, hoehe) == form


@pytest.mark.parametrize(("breite", "hoehe"), [(160, 102), (176, 184), (999, 701), (37, 61)])
def test_4_3_naeherung_hoechstens_16(breite, hoehe):
    assert max(pk.pixelform_4_3(breite, hoehe)) <= 16


def test_verfahren_fuer_apple_nur_aus_und_bayer():
    apple = _profil("apple-ii").modi[0]
    assert pk.verfahren_fuer(apple) == ("aus", "bayer2", "bayer4", "bayer8")
    assert pk.verfahren_fuer(None) == pk.DITHERING
    assert pk.verfahren_fuer(_profil("atari-2600").modi[0]) == pk.DITHERING
    bild = np.zeros((2, 7, 4), np.uint8)
    for verfahren in pk.APPLE_VERFAHREN:
        pk.apple_anwenden(bild, apple.palette, verfahren)

"""Hold-and-Modify (Etappe 7a): Regel, Prüfer, Löser, Dithering, Umriss, Profile."""

import numpy as np
import pytest

import pixelkern as pk

VERFAHREN = ["aus", "bayer4", "floyd-steinberg", "atkinson"]
SCHWARZ_WEISS = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)


def _bild(rgb, alpha=255):
    rgb = np.asarray(rgb, np.uint8)
    a = np.full(rgb.shape[:2] + (1,), alpha, np.uint8)
    return np.concatenate([rgb, a], -1)


def _verlauf(hoehe=24, breite=40):
    y, x = np.mgrid[0:hoehe, 0:breite]
    rgb = np.stack([x * 255 // (breite - 1), y * 255 // (hoehe - 1), (x * 7 + y * 3) % 256], -1)
    return _bild(rgb)


def _zufall(hoehe=24, breite=40, seed=5):
    return _bild(np.random.default_rng(seed).integers(0, 256, (hoehe, breite, 3)))


def _grund(bild, ham, bits, n, seed=0):
    modus = pk.Modus("H", "H", 320, 200, bits=(bits,) * 3, gleichzeitig=n, ham=ham)
    return pk.modus_palette(bild, modus, seed)


def _irrweg(ham, bits, hoehe=6, breite=30, seed=1):
    """Zeilen, in denen jeder Pixel genau einen Kanal des linken ändert – ab Schwarz."""
    rng = np.random.default_rng(seed)
    unten = bits - pk.ham_daten_bits(ham)
    stufen = pk._stufen(bits)
    zeilen = []
    for _ in range(hoehe):
        zustand = np.zeros(3, np.int64)
        zeile = []
        for _ in range(breite):
            zustand = zustand.copy()
            zustand[rng.integers(3)] = rng.integers(1 << pk.ham_daten_bits(ham)) << unten
            zeile.append(stufen[zustand])
        zeilen.append(zeile)
    return _bild(zeilen)


# --- Prüfer ------------------------------------------------------------------


def test_pruefer_erkennt_erlaubte_und_verbotene_pixel():
    zeile = [[0, 0, 0], [51, 0, 0], [51, 0, 34], [255, 255, 255], [255, 0, 0]]
    bild = _bild([zeile])
    assert pk.ham_verstoss(bild[:, :4], SCHWARZ_WEISS, 6, 4) is None
    # Weiß → Rot ändert zwei Kanäle und ist keine Grundfarbe.
    assert pk.ham_verstoss(bild, SCHWARZ_WEISS, 6, 4) == (0, 4)


def test_pruefer_beginnt_jede_zeile_mit_grundfarbe_null():
    bild = _bild([[[255, 255, 0]]])
    assert pk.ham_verstoss(bild, SCHWARZ_WEISS[::-1], 6, 4) is None
    assert pk.ham_verstoss(bild, SCHWARZ_WEISS, 6, 4) == (0, 0)


def test_pruefer_meldet_farben_neben_den_stufen():
    bild = _bild([[[0, 0, 0], [3, 0, 0]]])
    assert pk.ham_verstoss(bild, SCHWARZ_WEISS, 6, 4) == (0, 1)


def test_pruefer_ham8_laesst_die_unteren_zwei_bit_stehen():
    grund = np.array([[1, 0, 0]], np.uint8)
    erlaubt = _bild([[[1, 0, 0], [9, 0, 0], [9, 200, 0]]])
    assert pk.ham_verstoss(erlaubt, grund, 8, 8) is None
    # Aus 1 (unten 01) wird 8 (unten 00): Die Änderung erreicht die unteren Bit nicht.
    verboten = _bild([[[1, 0, 0], [8, 0, 0]]])
    assert pk.ham_verstoss(verboten, grund, 8, 8) == (0, 1)


def test_pruefer_meldet_die_erste_falsche_zeile():
    bild = _bild([[[0, 0, 0], [0, 0, 0]], [[0, 0, 0], [255, 17, 0]]])
    assert pk.ham_verstoss(bild, SCHWARZ_WEISS, 6, 4) == (1, 1)


# --- Löser -------------------------------------------------------------------


@pytest.mark.parametrize("ham, bits, n", [(6, 4, 16), (8, 8, 64)])
@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_loeser_haelt_die_regel_ein(ham, bits, n, verfahren):
    bild = _zufall()
    grund = _grund(bild, ham, bits, n)
    ergebnis = pk.ham_anwenden(bild, grund, ham, bits, verfahren)
    assert ergebnis.shape == bild.shape and ergebnis.dtype == np.uint8
    assert pk.ham_verstoss(ergebnis, grund, ham, bits) is None
    assert (ergebnis[..., 3] == bild[..., 3]).all()


@pytest.mark.parametrize("ham, bits", [(6, 4), (8, 8)])
def test_loeser_trifft_erreichbare_bilder_genau(ham, bits):
    bild = _irrweg(ham, bits)
    grund = np.zeros((1, 3), np.uint8)
    assert pk.ham_verstoss(bild, grund, ham, bits) is None
    assert (pk.ham_anwenden(bild, grund, ham, bits) == bild).all()


def test_loeser_aendert_nichts_an_einem_fertigen_bild():
    bild = _verlauf()
    grund = _grund(bild, 6, 4, 16)
    einmal = pk.ham_anwenden(bild, grund, 6, 4, "floyd-steinberg")
    assert (pk.ham_anwenden(einmal, grund, 6, 4) == einmal).all()


@pytest.mark.parametrize("ham, bits, n", [(6, 4, 16), (8, 8, 64)])
def test_loeser_nutzt_die_aenderung_statt_nur_der_grundfarben(ham, bits, n):
    bild = _verlauf()
    grund = _grund(bild, ham, bits, n)
    ergebnis = pk.ham_anwenden(bild, grund, ham, bits)
    lab = pk.srgb_zu_oklab(bild[..., :3]).reshape(-1, 3)
    nur_grund = pk._abstand2(lab, pk.srgb_zu_oklab(grund)).min(1).sum()
    mit_ham = ((pk.srgb_zu_oklab(ergebnis[..., :3]).reshape(-1, 3) - lab) ** 2).sum()
    assert mit_ham < 0.6 * nur_grund
    assert len(np.unique(ergebnis[..., :3].reshape(-1, 3), axis=0)) > len(grund)


def test_loeser_mit_einer_grundfarbe():
    bild = _verlauf()
    grund = np.zeros((1, 3), np.uint8)
    ergebnis = pk.ham_anwenden(bild, grund, 6, 4, "floyd-steinberg")
    assert pk.ham_verstoss(ergebnis, grund, 6, 4) is None
    assert len(np.unique(ergebnis[..., :3].reshape(-1, 3), axis=0)) > 16


@pytest.mark.parametrize("form", [(1, 30), (30, 1), (1, 1)])
@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_loeser_schmale_bilder(form, verfahren):
    bild = _zufall(*form)
    grund = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    ergebnis = pk.ham_anwenden(bild, grund, 6, 4, verfahren)
    assert ergebnis.shape == bild.shape
    assert pk.ham_verstoss(ergebnis, grund, 6, 4) is None


@pytest.mark.parametrize("ham, bits", [(6, 4), (8, 8)])
@pytest.mark.parametrize("farbe", [(0, 0, 0), (255, 255, 255), (255, 0, 255)])
def test_loeser_trifft_randfarben_in_hoechstens_drei_schritten(ham, bits, farbe):
    bild = _bild(np.broadcast_to(np.array(farbe, np.uint8), (3, 6, 3)))
    grund = np.array([[17, 17, 17]] if bits == 4 else [[1, 2, 3]], np.uint8)
    ergebnis = pk.ham_anwenden(bild, grund, ham, bits)
    assert pk.ham_verstoss(ergebnis, grund, ham, bits) is None
    # Bei HAM8 bleiben die unteren 2 Bit der Grundfarbe, das Ziel ist nur ungefähr
    # erreichbar; welche Nachbarstufe näher liegt, entscheidet OKLab, nicht RGB.
    abstand = np.abs(ergebnis[:, 3:, :3].astype(int) - farbe).max()
    assert abstand <= (0 if bits == 4 else 7)


def test_englische_texte_der_regel():
    with pytest.raises(pk.PixelkornFehler) as fehler:
        pk.ham_pruefen_regel(7, 4, 16)
    assert "bitplanes" in fehler.value.englisch
    with pytest.raises(pk.PixelkornFehler) as fehler:
        pk.Modus("H", "H", 320, 200, bits=(4, 4, 4), gleichzeitig=32, ham=6)
    assert "base colours" in fehler.value.englisch


def test_durchsichtige_pixel_halten_die_farbe_links():
    bild = _verlauf()
    bild[:, 10:20, 3] = 0
    grund = _grund(bild, 6, 4, 16)
    ergebnis = pk.ham_anwenden(bild, grund, 6, 4, "floyd-steinberg")
    assert (ergebnis[:, 10:20, :3] == ergebnis[:, 9:10, :3]).all()
    assert (ergebnis[:, 10:20, 3] == 0).all()
    assert pk.ham_verstoss(ergebnis, grund, 6, 4) is None


def test_bayer_mit_staerke_null_gleicht_ohne_dithering():
    bild = _verlauf()
    grund = _grund(bild, 6, 4, 16)
    ohne = pk.ham_anwenden(bild, grund, 6, 4)
    assert (pk.ham_anwenden(bild, grund, 6, 4, "bayer4", 0.0) == ohne).all()
    assert not (pk.ham_anwenden(bild, grund, 6, 4, "bayer4") == ohne).all()


def test_fehlerverteilung_aendert_das_ergebnis():
    bild = _verlauf()
    grund = _grund(bild, 6, 4, 16)
    ohne = pk.ham_anwenden(bild, grund, 6, 4)
    assert not (pk.ham_anwenden(bild, grund, 6, 4, "floyd-steinberg") == ohne).all()


def test_loeser_lehnt_zu_lange_bilder_fuer_fehlerverteilung_ab():
    bild = _bild(np.zeros((1, pk.MAX_FRONTEN + 3, 3)))
    with pytest.raises(pk.PixelkornFehler, match="zu lang"):
        pk.ham_anwenden(bild, SCHWARZ_WEISS, 6, 4, "atkinson")


@pytest.mark.parametrize(
    "grund, ham, bits, text",
    [
        (np.array([[3, 0, 0]], np.uint8), 6, 4, "nicht auf 4 Bit"),
        (np.zeros((17, 3), np.uint8), 6, 4, "1 bis 16 Grundfarben"),
        (SCHWARZ_WEISS, 7, 4, "6 oder 8"),
        (SCHWARZ_WEISS, 8, 4, "6 bis 8 Bit"),
    ],
)
def test_loeser_lehnt_falsche_angaben_ab(grund, ham, bits, text):
    with pytest.raises(pk.PixelkornFehler, match=text):
        pk.ham_anwenden(_verlauf(), grund, ham, bits)


def test_loeser_veraendert_die_eingaben_nicht():
    bild = _verlauf()
    grund = _grund(bild, 6, 4, 16)
    kopie, grund_kopie = bild.copy(), grund.copy()
    pk.ham_anwenden(bild, grund, 6, 4, "floyd-steinberg")
    assert (bild == kopie).all() and (grund == grund_kopie).all()


# --- Modus -------------------------------------------------------------------


@pytest.mark.parametrize(
    "angaben, text",
    [
        ({"bits": (4, 4, 4), "gleichzeitig": 16, "ham": 7}, "6 oder 8"),
        ({"bits": (4, 4, 4), "gleichzeitig": 16, "ham": 6.0}, "6 oder 8"),
        ({"bits": (4, 4, 3), "gleichzeitig": 16, "ham": 6}, "gleicher Tiefe"),
        ({"bits": (4, 4, 4), "gleichzeitig": 32, "ham": 6}, "1 bis 16 Grundfarben"),
        ({"bits": (4, 4, 4), "gleichzeitig": 16, "ham": 8}, "6 bis 8 Bit"),
        ({"palette": SCHWARZ_WEISS, "ham": 6}, "nur mit bits"),
        ({"farbraum": SCHWARZ_WEISS, "gleichzeitig": 2, "ham": 6}, "gleicher Tiefe"),
        (
            {"bits": (4, 4, 4), "gleichzeitig": 16, "ham": 6, "ableitungen": (pk.ehb_tabelle(),)},
            "keine Ableitungen",
        ),
        (
            {"bits": (4, 4, 4), "gleichzeitig": 16, "ham": 6, "kacheln": pk.Kacheln(8, 8, 1, 16)},
            "keine Kachelregel",
        ),
    ],
)
def test_modus_lehnt_falsche_ham_angaben_ab(angaben, text):
    with pytest.raises(pk.PixelkornFehler, match=text):
        pk.Modus("H", "H", 320, 200, **angaben)


def test_ham_modus_zeigt_alle_farben_des_raums():
    modus = pk.Modus("H", "H", 320, 200, bits=(4, 4, 4), gleichzeitig=16, ham=6)
    assert modus.farbzahl == 4096
    assert modus.regel() == (
        "Hold-and-Modify (HAM6): 16 Grundfarben, sonst die Farbe links mit einem geänderten Kanal"
    )
    assert modus.regel("en").startswith("hold-and-modify (HAM6): 16 base colours")


# --- Profile -----------------------------------------------------------------


def test_amiga_profile_haben_ham6_und_ham8():
    ocs = [m for m in pk.profil_finden("amiga-ocs:1")[0].modi if m.ham]
    aga = [m for m in pk.profil_finden("amiga-aga:1")[0].modi if m.ham]
    assert [(m.breite, m.hoehe, m.ham, m.gleichzeitig, m.bits) for m in ocs] == [
        (320, 256, 6, 16, (4, 4, 4)),
        (320, 200, 6, 16, (4, 4, 4)),
    ]
    assert [(m.breite, m.hoehe) for m in aga] == [
        (b, h) for b in (320, 640, 1280) for h in (256, 200)
    ]
    assert all(m.ham == 8 and m.gleichzeitig == 64 and m.bits == (8, 8, 8) for m in aga)


def test_profildatei_lehnt_ham_ab_und_die_kopie_verliert_es():
    aga = pk.profil_finden("amiga-aga:1")[0]
    assert pk.hat_sonderregeln(aga)
    with pytest.raises(pk.PixelkornFehler, match="Hold-and-Modify"):
        pk.profil_als_daten(aga)
    ohne = pk.ohne_ableitungen(aga)
    assert not pk.hat_sonderregeln(ohne)
    assert [m.gleichzeitig for m in ohne.modi] == [m.gleichzeitig for m in aga.modi]
    pk.profil_als_daten(ohne)


@pytest.mark.parametrize("name", ["amiga-ocs:7", "amiga-aga:7"])
@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_verarbeiten_haelt_die_regel_ein(name, verfahren):
    modus = pk.profil_finden(name)[1]
    e = pk.Einstellungen(ziel_breite=40, modus=modus, dithering=verfahren)
    ergebnis, palette = pk.verarbeiten(_verlauf(48, 80), e)
    assert len(palette) <= modus.gleichzeitig
    assert pk.ham_verstoss(ergebnis, palette, modus.ham, modus.bits[0]) is None
    assert len(np.unique(ergebnis[..., :3].reshape(-1, 3), axis=0)) > len(palette)


def test_ganz_durchsichtiges_bild_meldet_einen_fehler():
    modus = pk.profil_finden("amiga-ocs:7")[1]
    with pytest.raises(pk.PixelkornFehler, match="Ergebnis hat keine sichtbaren Pixel"):
        pk.verarbeiten(_bild(np.zeros((48, 80, 3)), alpha=0), pk.Einstellungen(40, modus=modus))


def test_zweiter_durchgang_laesst_den_umriss_stehen(monkeypatch):
    aufrufe = []
    echt = pk.ham_anwenden

    def ham_anwenden(bild, *a, **k):
        ergebnis = echt(bild, *a, **k)
        aufrufe.append((bild, ergebnis))
        return ergebnis

    monkeypatch.setattr(pk, "ham_anwenden", ham_anwenden)
    modus = pk.profil_finden("amiga-ocs:7")[1]
    bild = _zufall(48, 80)
    bild[:8, :, 3] = 0
    e = pk.Einstellungen(ziel_breite=40, modus=modus, umriss_farbe=(255, 0, 0))
    pk.verarbeiten(bild, e)
    assert len(aufrufe) == 2
    vorher, nachher = aufrufe[1]
    umriss = (vorher[..., :3] == (255, 0, 0)).all(-1) & (vorher[..., 3] > 0)
    assert umriss.any()
    assert (nachher[umriss] == vorher[umriss]).all()


@pytest.mark.parametrize("erweitern", [False, True])
def test_filter_und_umriss_halten_die_regel_ein(erweitern):
    modus = pk.profil_finden("amiga-ocs:7")[1]
    bild = _zufall(48, 80)
    bild[:8, :, 3] = 0
    e = pk.Einstellungen(
        ziel_breite=40,
        modus=modus,
        dithering="floyd-steinberg",
        einzelpixel=True,
        umriss_farbe=(255, 0, 0),
        umriss_erweitern=erweitern,
    )
    ergebnis, palette = pk.verarbeiten(bild, e)
    assert len(palette) <= 16
    assert ((palette == (255, 0, 0)).all(1)).any()
    assert pk.ham_verstoss(ergebnis, palette, 6, 4) is None
    sichtbar = ergebnis[..., 3] > 0
    assert ((ergebnis[..., :3] == (255, 0, 0)).all(-1) & sichtbar).any()


def test_verarbeiten_ist_wiederholbar():
    modus = pk.profil_finden("amiga-aga:7")[1]
    e = pk.Einstellungen(ziel_breite=40, modus=modus, dithering="atkinson")
    a = pk.verarbeiten(_zufall(48, 80), e)
    b = pk.verarbeiten(_zufall(48, 80), e)
    assert (a[0] == b[0]).all() and (a[1] == b[1]).all()


# --- Kommandozeile -----------------------------------------------------------


def test_kommandozeile_nennt_grundfarben_und_farben_im_bild(tmp_path, capsys):
    vorlage = tmp_path / "v.png"
    pk.png_speichern(_verlauf(48, 80), vorlage)
    ziel = tmp_path / "z.png"
    assert (
        pk.main([str(vorlage), "--profil", "amiga-ocs:7", "--breite", "40", "-o", str(ziel)]) == 0
    )
    ausgabe = capsys.readouterr().out
    ergebnis = pk.bild_laden(ziel)
    anzahl = len(np.unique(ergebnis[..., :3].reshape(-1, 3), axis=0))
    assert f"Grundfarben, {anzahl} Farben im Bild" in ausgabe


def test_profilliste_nennt_die_ham_regel(capsys):
    with pytest.raises(SystemExit):
        pk.main(["x.png", "--profile"])
    ausgabe = capsys.readouterr().out
    assert "amiga-ocs:7  320 × 256, HAM6, 16 Grundfarben  (Hold-and-Modify (HAM6)" in ausgabe
    assert "amiga-aga:12  1280 × 200, HAM8, 64 Grundfarben" in ausgabe

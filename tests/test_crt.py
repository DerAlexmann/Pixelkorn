"""CRT-Look (Etappe 7c): Scanlines, Leuchtmaske, Leuchten – im Kern und in der Kommandozeile."""

import json

import numpy as np
import pytest
from conftest import flaeche, rgba
from PIL import Image

import pixelkern as pk

AUS = {"scanlines": 0, "maske": "keine", "leuchten": 0}


def _grau(wert, hoehe=2, breite=2):
    return flaeche(hoehe, breite, (wert, wert, wert))


def test_crt_bild_groesse_und_deckend():
    bild = flaeche(4, 5, (10, 200, 30), alpha=0)
    bild[1:3, 1:4, 3] = 255
    crt = pk.crt_bild(bild, 3, 4)
    assert crt.shape == (16, 15, 4) and crt.dtype == np.uint8
    assert (crt[..., 3] == 255).all()


def test_crt_ohne_wirkung_ist_reine_vergroesserung():
    rng = np.random.default_rng(3)
    bild = rng.integers(0, 256, (6, 7, 4), dtype=np.uint8)
    bild[..., 3] = 255
    crt = pk.crt_bild(bild, 3, 5, **AUS)
    assert np.array_equal(crt, pk.vergroessern(bild, 3, 5))


def test_crt_durchsichtiges_wird_schwarz():
    bild = flaeche(3, 3, (255, 255, 255), alpha=0)
    assert (pk.crt_bild(bild, 3)[..., :3] == 0).all()
    halb = flaeche(1, 1, (255, 255, 255), alpha=128)
    mitte = pk.crt_bild(halb, 3, **AUS)[1, 1, 0]
    assert 150 < mitte < 255, "halb durchsichtig: halbes Licht, nicht halber sRGB-Wert"


def test_crt_scanlines_dunkeln_den_zeilenrand():
    # Fünf Zeilen je Bildzeile: Die mittlere liegt genau in der Strahlmitte.
    bild = _grau(120, 1, 1)
    ohne = pk.crt_bild(bild, 3, 5, scanlines=0, maske="keine", leuchten=0)
    mit = pk.crt_bild(bild, 3, 5, scanlines=80, maske="keine", leuchten=0)
    assert (ohne[:, 0, 0] == ohne[0, 0, 0]).all()
    assert mit[0, 0, 0] < mit[1, 0, 0] < mit[2, 0, 0] and mit[4, 0, 0] == mit[0, 0, 0]
    assert abs(int(mit[2, 0, 0]) - int(ohne[2, 0, 0])) <= 1, "Zeilenmitte bleibt hell"
    assert mit[0, 0, 0] < ohne[0, 0, 0] * 0.8


def test_crt_heller_strahl_ist_breiter():
    def rand_zu_mitte(wert):
        crt = pk.crt_bild(_grau(wert, 1, 1), 3, 6, scanlines=100, maske="keine", leuchten=0)
        return crt[0, 0, 0] / crt[2, 0, 0]

    assert rand_zu_mitte(255) > rand_zu_mitte(90) + 0.1


def test_crt_streifenmaske():
    crt = pk.crt_bild(_grau(200, 1, 2), 3, 3, scanlines=0, maske="streifen", leuchten=0)
    for kanal in range(3):
        spalte = crt[1, :, kanal]
        assert spalte[kanal] > spalte[(kanal + 1) % 3]
        assert spalte[kanal] == spalte[kanal + 3], "Muster wiederholt sich alle 3 Pixel"
    assert (crt[0] == crt[2]).all(), "Streifen: jede Zeile gleich"


def test_crt_lochmaske_hat_versetzte_luecken():
    crt = pk.crt_bild(_grau(200, 2, 2), 3, 3, scanlines=0, maske="lochmaske", leuchten=0)
    rot = crt[..., 0].astype(int)
    # Erstes Tripel (Spalten 0–2): Lücke in Zeile 3; zweites (3–5): in Zeile 1.
    assert rot[3, 0] < rot[0, 0] and rot[3, 0] < rot[2, 0]
    assert rot[1, 3] < rot[0, 3] and rot[3, 3] == rot[0, 3]
    streifen = pk.crt_bild(_grau(200, 2, 2), 3, 3, scanlines=0, maske="streifen", leuchten=0)
    assert rot[0, 0] == streifen[0, 0, 0]


def test_crt_leuchten_strahlt_in_die_nachbarschaft():
    bild = flaeche(1, 7, (0, 0, 0))
    bild[0, 3] = rgba(255, 255, 255)
    ohne = pk.crt_bild(bild, 3, **AUS)
    mit = pk.crt_bild(bild, 3, scanlines=0, maske="keine", leuchten=100)
    assert ohne[1, 8, 0] == 0 and 30 < mit[1, 8, 0] < 200, "Nachbar links leuchtet mit"
    assert mit[1, 0, 0] == 0, "weit weg bleibt es dunkel"
    assert mit[1, 10, 0] >= ohne[1, 10, 0]


def test_crt_uebersteuert_nicht():
    crt = pk.crt_bild(_grau(255), 3, scanlines=100, maske="lochmaske", leuchten=100)
    assert crt[..., :3].max() == 255 and crt[1, 0, 0] == 255


def test_crt_grenze_genau():
    bild = flaeche(1, 1, (0, 0, 0))
    seite = int(np.sqrt(pk.CRT_MAX_PIXEL))
    pk.crt_groesse_pruefen(seite, seite)
    with pytest.raises(pk.PixelkornFehler, match="zu groß"):
        pk.crt_groesse_pruefen(seite + 1, seite)
    with pytest.raises(pk.PixelkornFehler, match="zu groß"):
        pk.crt_bild(bild, seite + 1, seite)


def test_crt_streifen_rechnen_wie_ein_stueck(monkeypatch):
    rng = np.random.default_rng(5)
    bild = rng.integers(0, 256, (23, 9, 4), dtype=np.uint8)
    ganz = pk.crt_bild(bild, 3, 4, maske="lochmaske")
    monkeypatch.setattr(pk, "_CRT_STREIFEN", 1)
    assert np.array_equal(pk.crt_bild(bild, 3, 4, maske="lochmaske"), ganz)


def test_weichzeichnen_wie_mittelwert_mit_fortgesetztem_rand():
    rng = np.random.default_rng(7)
    bild = rng.random((5, 6, 3)).astype(np.float32)
    rand = np.pad(bild, ((1, 1), (1, 1), (0, 0)), mode="edge")
    erwartet = np.mean([rand[y : y + 5, x : x + 6] for y in range(3) for x in range(3)], axis=0)
    assert np.allclose(pk._weichzeichnen(bild, 1), erwartet, atol=1e-5)


@pytest.mark.parametrize(
    ("angaben", "text"),
    [
        ({"faktor_x": 2}, "mindestens 3"),
        ({"faktor_x": 3, "faktor_y": 2}, "mindestens 3"),
        ({"scanlines": 101}, "Scanlines muss"),
        ({"leuchten": -1}, "Leuchten muss"),
        ({"maske": "gitter"}, "Unbekannte Maske"),
        ({"faktor_x": 4097}, "zu groß für den CRT-Look"),
    ],
)
def test_crt_meldet_falsche_angaben(angaben, text):
    angaben = {"faktor_x": 3, **angaben}
    with pytest.raises(pk.PixelkornFehler, match=text):
        pk.crt_bild(flaeche(1, 1, (0, 0, 0)), **angaben)


def test_crt_veraendert_die_eingabe_nicht():
    bild = flaeche(2, 2, (90, 30, 200), alpha=100)
    kopie = bild.copy()
    pk.crt_bild(bild, 3)
    assert np.array_equal(bild, kopie)


@pytest.mark.parametrize(
    ("pixelform", "skalieren", "erwartet"),
    [(None, 1, (3, 3)), (None, 5, (5, 5)), ((5, 6), 1, (5, 6)), ((1, 2), 2, (3, 6))],
)
def test_crt_faktoren(pixelform, skalieren, erwartet):
    assert pk.crt_faktoren(pixelform, skalieren) == erwartet


# --- Kommandozeile -----------------------------------------------------------


@pytest.fixture
def vorlage(tmp_path, vier_felder):
    pfad = tmp_path / "v.png"
    pk.png_speichern(pk.vergroessern(vier_felder, 4), pfad)
    return pfad


def test_cli_crt_speichert_im_roehrenlook(vorlage, tmp_path):
    ziel, rein = tmp_path / "crt.png", tmp_path / "rein.png"
    assert pk.main([str(vorlage), "--breite", "2", "--crt", "-o", str(ziel)]) == 0
    crt = pk.bild_laden(ziel)
    assert crt.shape == (6, 6, 4), "mindestens 3-fach"
    assert pk.main([str(vorlage), "--breite", "2", "--skalieren", "3", "-o", str(rein)]) == 0
    assert not np.array_equal(crt, pk.bild_laden(rein))
    ziel.unlink()
    argv = [str(vorlage), "--breite", "2", "--skalieren", "3", "-o", str(ziel), "--crt"]
    aus = ["--crt-scanlines", "0", "--crt-maske", "keine", "--crt-leuchten", "0"]
    assert pk.main([*argv, *aus]) == 0
    assert np.array_equal(pk.bild_laden(ziel), pk.bild_laden(rein))


def test_cli_crt_mit_skalieren_und_pixelform(vorlage, tmp_path):
    ziel = tmp_path / "crt.png"
    assert (
        pk.main([str(vorlage), "--breite", "2", "--crt", "--skalieren", "4", "-o", str(ziel)]) == 0
    )
    assert pk.bild_laden(ziel).shape[:2] == (8, 8)
    ziel.unlink()
    rein = tmp_path / "rein.png"
    argv = [str(vorlage), "--profil", "cga:4", "--breite", "8", "--bildschirm"]
    assert pk.main([*argv, "-o", str(rein)]) == 0
    assert pk.main([*argv, "--crt", "-o", str(ziel)]) == 0
    klein = pk.bild_laden(rein).shape[:2]
    assert pk.bild_laden(ziel).shape[:2] == klein and klein[1] == 8 * 5, "Faktoren 5 × 6"


@pytest.mark.parametrize(
    ("angaben", "text"),
    [
        (["--crt-scanlines", "10"], "brauchen --crt"),
        (["--crt-maske", "keine"], "brauchen --crt"),
        (["--crt-leuchten", "10"], "brauchen --crt"),
        (["--crt", "--indiziert"], "nicht mit --indiziert"),
        (["--crt", "--sheet", "{tmp}/s.png", "--nur-sheet"], "nicht mit --nur-sheet"),
        (["--crt", "--crt-scanlines", "101"], "zwischen 0 und 100"),
        (["--crt", "--crt-maske", "gitter"], "invalid choice"),
    ],
)
def test_cli_crt_lehnt_ab(vorlage, tmp_path, angaben, text, capsys):
    angaben = [a.replace("{tmp}", str(tmp_path)) for a in angaben]
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--breite", "2", *angaben])
    assert list(tmp_path.iterdir()) == [vorlage]
    assert text in capsys.readouterr().err


def test_cli_crt_schlaegt_indiziert_der_voreinstellung(vorlage, tmp_path, capsys):
    werte = dict(pk.WERTE_VORGABEN, breite="2", indiziert=True)
    vor = tmp_path / "v.json"
    vor.write_text(json.dumps({"format": 1, "name": "v", "werte": werte}), encoding="utf-8")
    ziel = tmp_path / "crt.png"
    argv = [str(vorlage), "--voreinstellung", str(vor), "--crt", "-o", str(ziel)]
    assert pk.main(argv) == 0
    assert "nicht indiziert" in capsys.readouterr().err
    with Image.open(ziel) as datei:
        assert datei.mode == "RGBA"


def test_cli_crt_sheet_bleibt_pixelart_in_normaler_groesse(vorlage, tmp_path):
    ziel, sheet = tmp_path / "crt.png", tmp_path / "s.png"
    argv = [str(vorlage), "--breite", "2", "--crt", "-o", str(ziel), "--sheet", str(sheet)]
    assert pk.main(argv) == 0
    assert pk.bild_laden(ziel).shape[:2] == (6, 6)
    blatt = pk.bild_laden(sheet)
    assert blatt.shape[:2] == (2, 2), "Sheet ohne CRT-Vergrößerung"
    assert len({tuple(p) for p in blatt.reshape(-1, 4)}) <= 4


def test_cli_crt_meldet_mindestvergroesserung(vorlage, tmp_path, capsys):
    argv = [str(vorlage), "--breite", "2", "--crt", "-o", str(tmp_path / "a.png")]
    assert pk.main(argv) == 0
    assert "mindestens 3-fach" in capsys.readouterr().err
    argv = [
        str(vorlage),
        "--breite",
        "2",
        "--crt",
        "--skalieren",
        "3",
        "-o",
        str(tmp_path / "b.png"),
    ]
    assert pk.main(argv) == 0
    assert "mindestens" not in capsys.readouterr().err


def test_cli_crt_zu_gross_meldet_fehler(tmp_path, capsys):
    vorlage = tmp_path / "gross.png"
    pk.png_speichern(flaeche(128, 128, (10, 20, 30)), vorlage)
    argv = [
        str(vorlage),
        "--block",
        "1",
        "--crt",
        "--skalieren",
        "64",
        "-o",
        str(tmp_path / "a.png"),
    ]
    assert pk.main(argv) == 1
    assert "zu groß für den CRT-Look" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [vorlage]

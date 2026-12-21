import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from conftest import rgba
from PIL import Image

import pixelkern as pk


@pytest.fixture
def vorlage(tmp_path, vier_felder):
    """Die vier Felder 4fach vergrößert als PNG (32 × 32)."""
    pfad = tmp_path / "vorlage.png"
    pk.png_speichern(pk.vergroessern(vier_felder, 4), pfad)
    return pfad


def test_standardausgabe_neben_der_vorlage(vorlage, capsys):
    assert pk.main([str(vorlage), "--breite", "8"]) == 0
    ergebnis = pk.bild_laden(vorlage.with_name("vorlage_pixelkorn.png"))
    assert ergebnis.shape == (8, 8, 4)
    assert ergebnis[0, 0].tolist() == rgba(255, 0, 0)
    assert "8 x 8" in capsys.readouterr().out


def test_block_skalieren_indiziert(vorlage, tmp_path):
    ziel = tmp_path / "aus.png"
    code = pk.main(
        [str(vorlage), "--block", "16", "-o", str(ziel), "--skalieren", "3", "--indiziert"]
    )
    assert code == 0
    with Image.open(ziel) as datei:
        assert datei.size == (6, 6) and datei.mode == "P"


def test_farbzahl_begrenzt_die_palette(vorlage, tmp_path):
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--hoehe", "8", "--farben", "2", "-o", str(ziel)]) == 0
    assert len(np.unique(pk.bild_laden(ziel).reshape(-1, 4), axis=0)) == 2


def test_feste_palette_und_palette_speichern(vorlage, tmp_path):
    (tmp_path / "sw.hex").write_text("000000\nffffff\n")
    ziel, gespeichert = tmp_path / "aus.png", tmp_path / "genutzt.gpl"
    code = pk.main(
        [str(vorlage), "--breite", "2", "--palette", str(tmp_path / "sw.hex"), "-o", str(ziel),
         "--palette-speichern", str(gespeichert)]
    )  # fmt: skip
    assert code == 0
    farben = {tuple(p) for p in pk.bild_laden(ziel)[..., :3].reshape(-1, 3).tolist()}
    assert farben <= {(0, 0, 0), (255, 255, 255)}
    assert pk.palette_laden(gespeichert).farben.tolist() == [[0, 0, 0], [255, 255, 255]]


def test_aufraeumen_optionen(tmp_path):
    bild = np.zeros((4, 4, 4), np.uint8)
    bild[1:3, 1:3] = rgba(255, 0, 0, alpha=200)
    pk.png_speichern(bild, tmp_path / "s.png")
    ziel = tmp_path / "aus.png"
    code = pk.main(
        [str(tmp_path / "s.png"), "--breite", "4", "--transparenz", "128", "--umriss", "#000000",
         "--umriss-erweitern", "--einzelpixel", "-o", str(ziel)]
    )  # fmt: skip
    assert code == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape == (6, 6, 4)
    assert set(np.unique(ergebnis[..., 3]).tolist()) <= {0, 255}
    assert ergebnis[2, 2].tolist() == rgba(255, 0, 0)
    assert ergebnis[1, 2].tolist() == rgba(0, 0, 0)


def test_einzelpixel_option(tmp_path):
    bild = np.zeros((3, 3, 4), np.uint8)
    bild[...] = rgba(0, 0, 0)
    bild[1, 1] = rgba(255, 255, 255)
    pk.png_speichern(bild, tmp_path / "e.png")
    ziel = tmp_path / "aus.png"
    assert (
        pk.main([str(tmp_path / "e.png"), "--breite", "3", "--einzelpixel", "-o", str(ziel)]) == 0
    )
    assert pk.bild_laden(ziel)[1, 1].tolist() == rgba(0, 0, 0)


def test_stapel_palette_speichern_nur_mit_fester_palette(vorlage, tmp_path):
    with pytest.raises(SystemExit) as ende:
        pk.main(
            [str(vorlage), str(vorlage), "--breite", "4", "-o", str(tmp_path),
             "--palette-speichern", str(tmp_path / "p.gpl")]
        )  # fmt: skip
    assert ende.value.code == 2


def test_stapel_in_ordner(vorlage, tmp_path):
    zweite = tmp_path / "zweite.png"
    zweite.write_bytes(vorlage.read_bytes())
    ordner = tmp_path / "aus"
    ordner.mkdir()
    assert pk.main([str(vorlage), str(zweite), "--breite", "4", "-o", str(ordner)]) == 0
    assert {p.name for p in ordner.iterdir()} == {"vorlage_pixelkorn.png", "zweite_pixelkorn.png"}


def test_stapel_macht_nach_fehler_weiter(vorlage, tmp_path, capsys):
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_text("kein Bild")
    ordner = tmp_path / "aus"
    ordner.mkdir()
    assert pk.main([str(kaputt), str(vorlage), "--breite", "4", "-o", str(ordner)]) == 1
    assert (ordner / "vorlage_pixelkorn.png").is_file()
    assert "kaputt.png" in capsys.readouterr().err


def test_stapel_braucht_vorhandenen_ordner(vorlage, tmp_path):
    with pytest.raises(SystemExit) as ende:
        pk.main([str(vorlage), str(vorlage), "--breite", "4", "-o", str(tmp_path / "fehlt")])
    assert ende.value.code == 2


def test_vorlage_wird_nicht_ueberschrieben(vorlage):
    assert pk.main([str(vorlage), "--breite", "4", "-o", str(vorlage)]) == 0
    assert pk.bild_laden(vorlage).shape == (32, 32, 4)
    assert pk.bild_laden(vorlage.with_name("vorlage_2.png")).shape == (4, 4, 4)


def test_zielgroesse_zu_gross(vorlage, capsys):
    assert pk.main([str(vorlage), "--breite", "64"]) == 1
    assert "größer als die Vorlage" in capsys.readouterr().err


def test_fehlende_palettendatei(vorlage, tmp_path, capsys):
    assert pk.main([str(vorlage), "--breite", "4", "--palette", str(tmp_path / "x.gpl")]) == 1
    assert "nicht gefunden" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argumente",
    [
        [],  # kein Raster
        ["--breite", "4", "--block", "2"],  # zwei Raster
        ["--breite", "0"],
        ["--block", "0"],
        ["--block", "nan"],
        ["--block", "abc"],
        ["--breite", "4", "--seed", "abc"],
        ["--breite", "4", "--verkleinern", "median"],
        ["--breite", "4", "--farben", "1"],
        ["--breite", "4", "--umriss", "12345"],
        ["--breite", "4", "--umriss", "gggggg"],
        ["--breite", "4", "--transparenz", "0"],
        ["--breite", "4", "--dithering", "bayer16"],
        ["--breite", "4", "--dither-staerke", "101"],
        ["--breite", "4", "--dither-staerke", "-1"],
        ["--breite", "4", "--dither-staerke", "0.5"],
    ],
)
def test_ungueltige_argumente(vorlage, argumente):
    with pytest.raises(SystemExit) as ende:
        pk.main([str(vorlage), *argumente])
    assert ende.value.code == 2


def test_umgeleitete_ausgabe_ohne_unicode(vorlage, tmp_path):
    # Als eigener Prozess mit ASCII-Konsole, wie bei einer Umleitung in eine Datei:
    # Ein Dateiname mit Sonderzeichen darf den Lauf nicht abbrechen.
    eingabe = tmp_path / "bild_→ä.png"
    eingabe.write_bytes(vorlage.read_bytes())
    skript = Path(pk.__file__)
    umgebung = {**os.environ, "PYTHONIOENCODING": "ascii"}
    lauf = subprocess.run(
        [sys.executable, str(skript), str(eingabe), "--breite", "4"],
        capture_output=True,
        env=umgebung,
        timeout=120,
        check=False,
    )
    assert lauf.returncode == 0, lauf.stderr.decode("ascii", "replace")
    assert eingabe.with_name("bild_→ä_pixelkorn.png").is_file()


def _drei_rot_ein_weiss(tmp_path):
    bild = np.zeros((2, 2, 4), np.uint8)
    bild[...] = rgba(255, 0, 0)
    bild[1, 1] = rgba(255, 255, 255)
    pk.png_speichern(bild, tmp_path / "rw.png")
    return tmp_path / "rw.png"


@pytest.mark.parametrize(("verfahren", "erwartet"), [("mittelwert", 64), ("mehrheit", 0)])
def test_verkleinern_option(tmp_path, verfahren, erwartet):
    ziel = tmp_path / "aus.png"
    eingabe = _drei_rot_ein_weiss(tmp_path)
    assert (
        pk.main([str(eingabe), "--breite", "1", "--verkleinern", verfahren, "-o", str(ziel)]) == 0
    )
    assert pk.bild_laden(ziel)[0, 0, 1] == erwartet


def test_seed_wird_durchgereicht(vorlage, tmp_path, monkeypatch):
    gesehen = []
    echt = pk.kmeans_palette
    monkeypatch.setattr(
        pk,
        "kmeans_palette",
        lambda bild, anzahl, seed: gesehen.append(seed) or echt(bild, anzahl, seed),
    )
    assert (
        pk.main([str(vorlage), "--breite", "4", "--seed", "42", "-o", str(tmp_path / "a.png")]) == 0
    )
    assert gesehen == [42]


def test_ausgabe_in_fehlendem_ordner(vorlage, tmp_path, capsys):
    assert pk.main([str(vorlage), "--breite", "4", "-o", str(tmp_path / "fehlt" / "a.png")]) == 1
    assert "Fehler bei" in capsys.readouterr().err


def test_gleichnamige_vorlagen_ueberschreiben_sich_nicht(vorlage, tmp_path, capsys):
    (tmp_path / "u").mkdir()
    zweite = tmp_path / "u" / "vorlage.png"
    zweite.write_bytes(vorlage.read_bytes())
    ordner = tmp_path / "aus"
    ordner.mkdir()
    assert pk.main([str(vorlage), str(zweite), "--breite", "4", "-o", str(ordner)]) == 0
    assert {p.name for p in ordner.iterdir()} == {
        "vorlage_pixelkorn.png",
        "vorlage_pixelkorn_2.png",
    }


def test_palette_speichern_endung_wird_vorher_geprueft(vorlage, tmp_path):
    ziel = tmp_path / "aus.png"
    with pytest.raises(SystemExit) as ende:
        pk.main([str(vorlage), "--breite", "4", "-o", str(ziel), "--palette-speichern", "p.xyz"])
    assert ende.value.code == 2
    assert not ziel.exists()


def test_palettendatei_als_ordner(vorlage, tmp_path, capsys):
    (tmp_path / "o.gpl").mkdir()
    assert pk.main([str(vorlage), "--breite", "4", "--palette", str(tmp_path / "o.gpl")]) == 1
    assert "nicht lesbar" in capsys.readouterr().err


def test_zweiter_lauf_haengt_nummer_an(vorlage, tmp_path, capsys):
    ziel = tmp_path / "aus.png"
    for _ in range(3):
        assert pk.main([str(vorlage), "--breite", "4", "-o", str(ziel)]) == 0
    assert {p.name for p in tmp_path.glob("aus*.png")} == {"aus.png", "aus_2.png", "aus_3.png"}
    assert "aus_3.png" in capsys.readouterr().out


def test_palette_speichern_haengt_nummer_an(vorlage, tmp_path):
    palette = tmp_path / "p.gpl"
    palette.write_text("alt")
    assert pk.main([str(vorlage), "--breite", "4", "--palette-speichern", str(palette)]) == 0
    assert palette.read_text() == "alt"
    assert pk.palette_laden(tmp_path / "p_2.gpl").farben.shape == (4, 3)


def test_stapel_schreibt_feste_palette_nur_einmal(vorlage, tmp_path):
    (tmp_path / "sw.hex").write_text("000000\nffffff\n")
    zweite = tmp_path / "zweite.png"
    zweite.write_bytes(vorlage.read_bytes())
    ordner = tmp_path / "aus"
    ordner.mkdir()
    code = pk.main(
        [str(vorlage), str(zweite), "--breite", "4", "-o", str(ordner),
         "--palette", str(tmp_path / "sw.hex"), "--palette-speichern", str(ordner / "p.hex")]
    )  # fmt: skip
    assert code == 0
    assert sorted(p.name for p in ordner.glob("p*.hex")) == ["p.hex"]


def test_leeres_ergebnis_ist_fehler(tmp_path, capsys):
    bild = np.zeros((4, 4, 4), np.uint8)
    bild[...] = rgba(255, 0, 0, alpha=100)
    pk.png_speichern(bild, tmp_path / "blass.png")
    code = pk.main([str(tmp_path / "blass.png"), "--breite", "2", "--transparenz", "128"])
    assert code == 1
    assert "keine sichtbaren Pixel" in capsys.readouterr().err
    assert not (tmp_path / "blass_pixelkorn.png").exists()


def test_fehlgeschlagenes_speichern_gibt_reservierung_frei(vorlage, tmp_path, monkeypatch, capsys):
    def voll(bild, pfad, indiziert=False):
        raise OSError("Datenträger voll")

    monkeypatch.setattr(pk, "png_speichern", voll)
    assert pk.main([str(vorlage), "--breite", "4"]) == 1
    assert "voll" in capsys.readouterr().err
    assert not (tmp_path / "vorlage_pixelkorn.png").exists()


def test_palettenfehler_hat_eigene_meldung(vorlage, tmp_path, monkeypatch, capsys):
    def gesperrt(palette, pfad):
        raise PermissionError("gesperrt")

    monkeypatch.setattr(pk, "palette_speichern", gesperrt)
    code = pk.main([str(vorlage), "--breite", "4", "--palette-speichern", str(tmp_path / "p.gpl")])
    assert code == 1
    ausgabe = capsys.readouterr()
    assert "Palette nicht gespeichert" in ausgabe.err
    assert "Fehler bei" not in ausgabe.err
    assert (tmp_path / "vorlage_pixelkorn.png").exists()
    assert not (tmp_path / "p.gpl").exists()


def test_stapel_holt_palette_nach_fehler_nach(vorlage, tmp_path):
    blass = np.zeros((4, 4, 4), np.uint8)
    blass[...] = rgba(255, 0, 0, alpha=100)
    pk.png_speichern(blass, tmp_path / "blass.png")
    (tmp_path / "sw.hex").write_text("000000\nffffff\n")
    ordner = tmp_path / "aus"
    ordner.mkdir()
    code = pk.main(
        [str(tmp_path / "blass.png"), str(vorlage), "--breite", "4", "--transparenz", "128",
         "-o", str(ordner), "--palette", str(tmp_path / "sw.hex"),
         "--palette-speichern", str(ordner / "p.gpl")]
    )  # fmt: skip
    assert code == 1
    assert sorted(p.name for p in ordner.iterdir()) == ["p.gpl", "vorlage_pixelkorn.png"]
    assert pk.palette_laden(ordner / "p.gpl").titel == "vorlage"


def _pseudo_pixel(pfad):
    """16 × 12 Zellen zu je 5 px als PNG; gibt die Zellfarben zurück."""
    zellen = np.random.default_rng(5).integers(0, 256, (12, 16, 3), dtype=np.uint8)
    gross = np.repeat(np.repeat(zellen, 5, axis=0), 5, axis=1)
    pk.png_speichern(np.concatenate([gross, np.full((60, 80, 1), 255, np.uint8)], axis=-1), pfad)
    return zellen


def test_auto_erkennt_raster_und_meldet_es(tmp_path, capsys):
    zellen = _pseudo_pixel(tmp_path / "pseudo.png")
    assert pk.main([str(tmp_path / "pseudo.png"), "--auto", "--farben", "256"]) == 0
    assert "(16 x 12, Raster ca. 5.0 px)" in capsys.readouterr().out
    assert np.array_equal(pk.bild_laden(tmp_path / "pseudo_pixelkorn.png")[..., :3], zellen)


def test_auto_nicht_zusammen_mit_breite(vorlage):
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--auto", "--breite", "4"])


def test_ohne_auto_keine_rastermeldung(vorlage, capsys):
    assert pk.main([str(vorlage), "--breite", "4"]) == 0
    assert "Raster" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argumente", "erwartet"),
    [(["--auto"], None), (["--auto", "--verkleinern", "mittelwert"], "mittelwert")],
    ids=["vorgabe", "ausdruecklich"],
)
def test_auto_reicht_verkleinern_durch(tmp_path, monkeypatch, argumente, erwartet):
    _pseudo_pixel(tmp_path / "pseudo.png")
    gesehen = []
    echt = pk.verarbeiten

    def merken(bild, einstellungen, hinweise=None, **weitere):
        gesehen.append((einstellungen.automatisch, einstellungen.verkleinern))
        return echt(bild, einstellungen, hinweise=hinweise, **weitere)

    monkeypatch.setattr(pk, "verarbeiten", merken)
    assert pk.main([str(tmp_path / "pseudo.png"), *argumente]) == 0
    assert gesehen == [(True, erwartet)]


def test_auto_ohne_raster_meldet_fehler_und_speichert_nichts(tmp_path, capsys):
    rauschen = np.random.default_rng(4).integers(0, 256, (90, 90, 4), dtype=np.uint8)
    rauschen[..., 3] = 255
    pk.png_speichern(rauschen, tmp_path / "foto.png")
    assert pk.main([str(tmp_path / "foto.png"), "--auto"]) == 1
    assert "Kein Raster erkannt" in capsys.readouterr().err
    assert not (tmp_path / "foto_pixelkorn.png").exists()


@pytest.mark.parametrize(
    ("argumente", "erwartet"),
    [
        ([], ("aus", 1.0)),
        (["--dithering", "atkinson"], ("atkinson", 1.0)),
        (["--dithering", "bayer4", "--dither-staerke", "35"], ("bayer4", 0.35)),
        (["--dithering", "floyd-steinberg", "--dither-staerke", "0"], ("floyd-steinberg", 0.0)),
    ],
)
def test_dithering_wird_durchgereicht(vorlage, tmp_path, monkeypatch, argumente, erwartet):
    gesehen = []
    echt = pk.dithern
    monkeypatch.setattr(
        pk,
        "dithern",
        lambda bild, palette, verfahren, staerke: (
            gesehen.append((verfahren, staerke)) or echt(bild, palette, verfahren, staerke)
        ),
    )
    ziel = tmp_path / "a.png"
    assert pk.main([str(vorlage), "--breite", "4", "-o", str(ziel), *argumente]) == 0
    assert gesehen == [erwartet]
    assert ziel.exists()


def test_kontrast_meldet_schwache_paare(vorlage, capsys):
    assert pk.main([str(vorlage), "--breite", "8", "--kontrast-pruefen"]) == 0
    aus = capsys.readouterr().out
    assert "Kontrast: 3 Farbpaare unter 3:1" in aus
    assert "#00ff00 / #ff0000  2.91:1" in aus
    assert "weitere" not in aus


def test_kontrast_kuerzt_lange_listen(vorlage, tmp_path, capsys):
    grau = tmp_path / "grau.hex"
    grau.write_text("".join(f"{v:02x}" * 3 + "\n" for v in range(100, 160, 5)))
    assert (
        pk.main([str(vorlage), "--breite", "8", "--palette", str(grau), "--kontrast-pruefen"]) == 0
    )
    aus = capsys.readouterr().out
    assert "Kontrast: 66 Farbpaare unter 3:1" in aus
    assert aus.count("    #") == 10
    assert "… und 56 weitere" in aus


def test_ohne_kontrast_keine_meldung(vorlage, capsys):
    assert pk.main([str(vorlage), "--breite", "8"]) == 0
    assert "Kontrast" not in capsys.readouterr().out


def test_kontrast_je_eingabe_im_stapel(vorlage, tmp_path, capsys):
    zweite = tmp_path / "zweite.png"
    zweite.write_bytes(vorlage.read_bytes())
    fehlt = tmp_path / "fehlt.png"
    code = pk.main([str(vorlage), str(fehlt), str(zweite), "--breite", "8", "--kontrast-pruefen"])
    assert code == 1
    assert capsys.readouterr().out.count("Kontrast: 3 Farbpaare") == 2


def test_kontrast_mit_profil_prueft_dessen_palette(vorlage, capsys):
    assert pk.main([str(vorlage), "--profil", "cga:4", "--kontrast-pruefen"]) == 0
    aus = capsys.readouterr().out
    assert "Kontrast: 3 Farbpaare unter 3:1" in aus
    assert "#55ffff / #ffffff  1.23:1" in aus


def test_zuschnitt_vor_allen_schritten(vorlage, tmp_path):
    ziel = tmp_path / "aus.png"
    code = pk.main([str(vorlage), "--zuschnitt", "16,0,16,16", "--breite", "2", "-o", str(ziel)])
    assert code == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape == (2, 2, 4)
    assert {tuple(p) for p in ergebnis.reshape(-1, 4).tolist()} == {(0, 255, 0, 255)}


@pytest.mark.parametrize("wert", ["1,2,3", "1,2,3,4,5", "a,0,4,4", ""])
def test_zuschnitt_falsches_format(vorlage, wert, capsys):
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--zuschnitt", wert, "--breite", "2"])
    assert "X,Y,B,H" in capsys.readouterr().err


def test_zuschnitt_ausserhalb_ist_fehler_je_bild(vorlage, capsys):
    assert pk.main([str(vorlage), "--zuschnitt", "20,0,16,16", "--breite", "2"]) == 1
    assert "über das Bild" in capsys.readouterr().err


def test_zuschnitt_im_stapel_macht_nach_fehler_weiter(vorlage, tmp_path, vier_felder, capsys):
    klein = tmp_path / "klein.png"
    pk.png_speichern(vier_felder, klein)  # 8 × 8: zu klein für den Zuschnitt
    ordner = tmp_path / "aus"
    ordner.mkdir()
    code = pk.main(
        [str(klein), str(vorlage), "--zuschnitt", "16,0,16,16", "--breite", "2", "-o", str(ordner)]
    )
    assert code == 1
    assert "Fehler bei" in capsys.readouterr().err
    (ergebnis,) = ordner.iterdir()
    assert pk.bild_laden(ergebnis)[0, 0].tolist() == [0, 255, 0, 255]

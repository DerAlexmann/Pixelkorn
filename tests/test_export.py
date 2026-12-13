from pathlib import Path

import numpy as np
import pytest
from conftest import flaeche, rgba
from PIL import Image

import pixelkern as pk


def test_vergroessern_ganzzahlig(vier_felder):
    gross = pk.vergroessern(vier_felder[::4, ::4], 3)
    assert gross.shape == (6, 6, 4)
    assert gross[2, 2].tolist() == rgba(255, 0, 0)
    assert gross[3, 3].tolist() == rgba(255, 255, 255)


def test_vergroessern_getrennte_faktoren():
    assert pk.vergroessern(flaeche(2, 3, (1, 1, 1)), 2, 1).shape == (2, 6, 4)


def test_vergroessern_mindestens_eins():
    with pytest.raises(pk.PixelkornFehler):
        pk.vergroessern(flaeche(1, 1, (1, 1, 1)), 0)


def test_png_rgba_hin_und_zurueck(tmp_path, vier_felder):
    bild = vier_felder.copy()
    bild[0, 0] = rgba(5, 6, 7, alpha=99)
    pk.png_speichern(bild, tmp_path / "a.png")
    assert np.array_equal(pk.bild_laden(tmp_path / "a.png"), bild)


def test_png_indiziert_mit_transparenz(tmp_path, vier_felder):
    bild = vier_felder.copy()
    bild[0, 0] = [0, 0, 0, 0]
    bild[0, 1] = rgba(9, 9, 9, alpha=100)
    pfad = tmp_path / "i.png"
    pk.png_speichern(bild, pfad, indiziert=True)
    with Image.open(pfad) as datei:
        assert datei.mode == "P"
    assert np.array_equal(pk.bild_laden(pfad), bild)


def test_png_indiziert_ohne_transparenz(tmp_path, vier_felder):
    pk.png_speichern(vier_felder, tmp_path / "i.png", indiziert=True)
    with Image.open(tmp_path / "i.png") as datei:
        assert datei.mode == "P" and "transparency" not in datei.info


def test_png_indiziert_zu_viele_farben(tmp_path):
    bild = np.zeros((1, 300, 4), np.uint8)
    bild[0, :, 0] = np.arange(300) % 256
    bild[0, :, 1] = np.arange(300) // 256
    bild[..., 3] = 255
    with pytest.raises(pk.PixelkornFehler, match="256"):
        pk.png_speichern(bild, tmp_path / "x.png", indiziert=True)


def test_laden_fehlende_datei(tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="nicht gefunden"):
        pk.bild_laden(tmp_path / "fehlt.png")


def test_laden_kein_bild(tmp_path):
    (tmp_path / "x.png").write_text("kein Bild")
    with pytest.raises(pk.PixelkornFehler, match="Kein lesbares Bild"):
        pk.bild_laden(tmp_path / "x.png")


def test_laden_wandelt_nach_rgba(tmp_path):
    Image.new("RGB", (2, 1), (10, 20, 30)).save(tmp_path / "rgb.png")
    assert pk.bild_laden(tmp_path / "rgb.png").tolist() == [[rgba(10, 20, 30)] * 2]


def test_laden_beachtet_exif_ausrichtung(tmp_path):
    bild = Image.new("RGB", (4, 2), (0, 0, 0))
    exif = Image.Exif()
    exif[0x0112] = 6  # um 90° drehen
    bild.save(tmp_path / "e.jpg", exif=exif)
    assert pk.bild_laden(tmp_path / "e.jpg").shape[:2] == (4, 2)


@pytest.mark.parametrize(("farben", "geht"), [(256, True), (257, False)])
def test_png_indiziert_grenze(tmp_path, farben, geht):
    bild = np.zeros((1, farben, 4), np.uint8)
    bild[0, :, 0] = np.arange(farben) % 256
    bild[0, :, 1] = np.arange(farben) // 256
    bild[..., 3] = 255
    if geht:
        pk.png_speichern(bild, tmp_path / "x.png", indiziert=True)
        assert np.array_equal(pk.bild_laden(tmp_path / "x.png"), bild)
    else:
        with pytest.raises(pk.PixelkornFehler, match="256"):
            pk.png_speichern(bild, tmp_path / "x.png", indiziert=True)


def test_laden_16_bit_graustufen(tmp_path):
    Image.fromarray(np.array([[0, 40000, 65535]], np.uint16)).save(tmp_path / "g.png")
    with Image.open(tmp_path / "g.png") as datei:
        assert datei.mode.startswith("I")
    grau = pk.bild_laden(tmp_path / "g.png")[0, :, 0].tolist()
    assert grau == [0, 156, 255]


def test_laden_zu_grosses_bild(tmp_path, monkeypatch):
    Image.new("RGB", (40, 40)).save(tmp_path / "b.png")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(pk.PixelkornFehler, match="zu groß"):
        pk.bild_laden(tmp_path / "b.png")


def test_pfad_reservieren_legt_leer_und_exklusiv_an(tmp_path):
    pfad = tmp_path / "a.png"
    assert pk.pfad_reservieren(pfad) == pfad
    assert pfad.read_bytes() == b""
    # Ein zweiter Lauf, der gleichzeitig sucht, sieht die Reservierung schon.
    assert pk.pfad_reservieren(pfad) == tmp_path / "a_2.png"
    (tmp_path / "a_3.png").write_bytes(b"3")
    assert pk.pfad_reservieren(pfad) == tmp_path / "a_4.png"
    assert (tmp_path / "a_3.png").read_bytes() == b"3"


def test_pfad_reservieren_hat_eine_grenze(tmp_path, monkeypatch):
    monkeypatch.setattr(pk, "MAX_NUMMER", 2)
    (tmp_path / "a.png").write_bytes(b"1")
    (tmp_path / "a_2.png").write_bytes(b"2")
    with pytest.raises(pk.PixelkornFehler, match="Keine freie Nummer"):
        pk.pfad_reservieren(tmp_path / "a.png")


def test_reservierung_freigeben_laesst_gefuelltes_stehen(tmp_path):
    leer, voll = tmp_path / "leer.png", tmp_path / "voll.png"
    leer.write_bytes(b"")
    voll.write_bytes(b"x")
    pk.reservierung_freigeben(leer)
    pk.reservierung_freigeben(voll)
    pk.reservierung_freigeben(tmp_path / "fehlt.png")
    assert [p.name for p in tmp_path.iterdir()] == ["voll.png"]


def test_sicher_schreiben_erhaelt_alte_datei_bei_fehler(tmp_path, vier_felder, monkeypatch):
    pfad = tmp_path / "a.png"
    pfad.write_bytes(b"alt")

    def halb_und_abbruch(self, ziel, *args, **kwargs):
        Path(ziel).write_bytes(b"halb")
        raise OSError("Datenträger voll")

    monkeypatch.setattr(Image.Image, "save", halb_und_abbruch)
    with pytest.raises(OSError, match="voll"):
        pk.png_speichern(vier_felder, pfad)
    assert pfad.read_bytes() == b"alt"
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_sicher_schreiben_ersetzt_bei_erfolg(tmp_path, vier_felder):
    pfad = tmp_path / "a.png"
    pfad.write_bytes(b"alt")
    pk.png_speichern(vier_felder, pfad, indiziert=True)
    assert np.array_equal(pk.bild_laden(pfad), vier_felder)
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_sicher_schreiben_raeumt_auf_wenn_ersetzen_scheitert(tmp_path, monkeypatch):
    pfad = tmp_path / "a.bin"
    pfad.write_bytes(b"alt")

    def gesperrt(quelle, ziel):
        raise PermissionError("Ziel gesperrt")

    monkeypatch.setattr(pk.os, "replace", gesperrt)
    with pytest.raises(PermissionError, match="gesperrt"):
        pk.sicher_schreiben(pfad, lambda ziel: ziel.write_bytes(b"neu"))
    assert pfad.read_bytes() == b"alt"
    assert [p.name for p in tmp_path.iterdir()] == ["a.bin"]


def test_sicher_schreiben_raeumt_bei_abbruch_auf(tmp_path):
    def abbruch(ziel):
        ziel.write_bytes(b"halb")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        pk.sicher_schreiben(tmp_path / "a.bin", abbruch)
    assert list(tmp_path.iterdir()) == []


def test_sicher_schreiben_meldet_ursprungsfehler_wenn_aufraeumen_scheitert(tmp_path, monkeypatch):
    def voll(ziel):
        ziel.write_bytes(b"halb")
        raise OSError("Datenträger voll")

    def unloeschbar(self, missing_ok=False):
        raise PermissionError("Virenscanner")

    monkeypatch.setattr(Path, "unlink", unloeschbar)
    with pytest.raises(OSError, match="voll"):
        pk.sicher_schreiben(tmp_path / "a.bin", voll)

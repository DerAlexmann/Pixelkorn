"""Fehlerwege beim Laden und die Obergrenze beim Vergrößern."""

import io

import numpy as np
import pytest
from conftest import flaeche
from PIL import Image

import pixelkern as pk


def test_abgeschnittenes_bild_wird_zur_meldung(tmp_path):
    puffer = io.BytesIO()
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (64, 64, 3), np.uint8)).save(
        puffer, "PNG"
    )
    datei = tmp_path / "halb.png"
    datei.write_bytes(puffer.getvalue()[: len(puffer.getvalue()) // 2])
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.bild_laden(datei)
    assert str(info.value).startswith(f"Bild nicht lesbar: {datei} (")
    assert info.value.text("en").startswith(f"Image not readable: {datei} (")
    assert isinstance(info.value.__cause__, OSError)


def test_gesperrte_datei_wird_zur_meldung(tmp_path, monkeypatch):
    def gesperrt(*_a, **_k):
        raise PermissionError(13, "Zugriff verweigert")

    monkeypatch.setattr(pk.Image, "open", gesperrt)
    with pytest.raises(pk.PixelkornFehler, match="Bild nicht lesbar: .*Zugriff verweigert"):
        pk.bild_laden(tmp_path / "x.png")


def test_zu_wenig_speicher_wird_zur_meldung(tmp_path, monkeypatch):
    def voll(*_a, **_k):
        raise MemoryError

    monkeypatch.setattr(pk.Image, "open", voll)
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.bild_laden(tmp_path / "x.png")
    assert info.value.text("en") == f"Not enough memory for {tmp_path / 'x.png'}"


def test_fehlende_datei_bleibt_eigene_meldung(tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="^Datei nicht gefunden"):
        pk.bild_laden(tmp_path / "fehlt.png")


def test_vergroessern_bis_zur_grenze(monkeypatch):
    monkeypatch.setattr(pk, "MAX_AUSGABE_PIXEL", 64)
    assert pk.vergroessern(flaeche(2, 2, (1, 2, 3)), 4).shape == (8, 8, 4)
    assert pk.vergroessern(flaeche(2, 1, (1, 2, 3)), 8, 4).shape == (8, 8, 4)


def test_vergroessern_ueber_der_grenze(monkeypatch):
    monkeypatch.setattr(pk, "MAX_AUSGABE_PIXEL", 63)
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.vergroessern(flaeche(2, 2, (1, 2, 3)), 4)
    assert str(info.value) == "8 × 8 Pixel wären zu groß zum Speichern – bitte kleiner vergrößern."
    assert info.value.text("en").startswith("8 × 8 pixels would be too large")


def test_grenze_ist_ein_gibibyte_rgba():
    assert pk.MAX_AUSGABE_PIXEL * 4 == 1 << 30


def test_kommandozeile_meldet_zu_grosse_vergroesserung(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pk, "MAX_AUSGABE_PIXEL", 100)
    eingabe = tmp_path / "e.png"
    pk.png_speichern(flaeche(20, 20, (9, 9, 9)), eingabe)
    code = pk.main([str(eingabe), "--breite", "10", "--skalieren", "2"])
    assert code == 1
    assert "zu groß zum Speichern" in capsys.readouterr().err
    assert not list(tmp_path.glob("e_pixelkorn*"))


# --- Zuschnitt ---------------------------------------------------------------


def test_zuschneiden_liefert_kopie_des_rechtecks(vier_felder):
    teil = pk.zuschneiden(vier_felder, 4, 0, 4, 2)
    assert teil.shape == (2, 4, 4)
    assert (teil == vier_felder[0, 4]).all()  # nur Grün
    teil[:] = 0
    assert vier_felder[0, 4].tolist() == [0, 255, 0, 255]  # Vorlage unverändert
    assert pk.zuschneiden(vier_felder, 0, 0, 8, 8).tolist() == vier_felder.tolist()


@pytest.mark.parametrize(
    ("rechteck", "teil"),
    [
        ((0, 0, 0, 4), "mindestens 1 × 1"),
        ((0, 0, 4, -1), "mindestens 1 × 1"),
        ((-1, 0, 4, 4), "über das Bild"),
        ((0, -1, 4, 4), "über das Bild"),
        ((5, 0, 4, 4), "über das Bild"),
        ((0, 5, 4, 4), "über das Bild"),
    ],
)
def test_zuschneiden_lehnt_falsche_rechtecke_ab(vier_felder, rechteck, teil):
    with pytest.raises(pk.PixelkornFehler, match=teil):
        pk.zuschneiden(vier_felder, *rechteck)

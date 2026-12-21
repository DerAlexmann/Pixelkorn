import math

import numpy as np
import pytest
from conftest import flaeche, rgba

import pixelkern as pk


def _verlauf():
    """4 × 8 Bild mit Verlauf und gemischter Deckkraft."""
    bild = np.zeros((4, 8, 4), np.uint8)
    bild[..., 0] = np.arange(8) * 30
    bild[..., 1] = 200 - np.arange(8) * 20
    bild[..., 2] = 90
    # Ein heller Punkt, damit auch die Schärfe etwas ändert (Verlauf allein ist linear).
    bild[2, 4, :3] = 255
    bild[..., 3] = [[255, 128, 0, 255, 10, 255, 255, 1]] * 4
    return bild


def test_neutral_gibt_unveraenderte_kopie():
    bild = _verlauf()
    ergebnis = pk.vorbereiten(bild)
    assert np.array_equal(ergebnis, bild)
    assert ergebnis is not bild


@pytest.mark.parametrize(
    "faktoren",
    [{"helligkeit": 1.7}, {"kontrast": 0.2}, {"saettigung": 0}, {"schaerfe": 3}],
    ids=["helligkeit", "kontrast", "saettigung", "schaerfe"],
)
def test_deckkraft_und_eingabe_bleiben(faktoren):
    bild = _verlauf()
    vorher = bild.copy()
    ergebnis = pk.vorbereiten(bild, **faktoren)
    assert np.array_equal(bild, vorher)
    assert np.array_equal(ergebnis[..., 3], bild[..., 3])
    assert not np.array_equal(ergebnis[..., :3], bild[..., :3])


def test_helligkeit_skaliert_und_kappt():
    bild = flaeche(1, 2, (100, 20, 0))
    bild[0, 1] = rgba(200, 0, 0)
    ergebnis = pk.vorbereiten(bild, helligkeit=2)
    assert ergebnis.tolist() == [[rgba(200, 40, 0), rgba(255, 0, 0)]]


def test_saettigung_null_ist_grau():
    ergebnis = pk.vorbereiten(_verlauf(), saettigung=0)
    assert (ergebnis[..., 0] == ergebnis[..., 1]).all()
    assert (ergebnis[..., 1] == ergebnis[..., 2]).all()


def test_kontrast_mittelt_nur_sichtbare_pixel():
    # Links sichtbar Grau 200, rechts unsichtbar Schwarz: Bei Kontrast 0 wird
    # alles zum Mittel der sichtbaren Pixel, nicht zu 100.
    bild = flaeche(2, 4, (200, 200, 200))
    bild[:, 2:] = rgba(0, 0, 0, alpha=0)
    ergebnis = pk.vorbereiten(bild, kontrast=0)
    assert (ergebnis[:, :2, :3] == 200).all()


def test_kontrast_streckt_um_den_mittelwert():
    bild = flaeche(1, 2, (100, 100, 100))
    bild[0, 1] = rgba(140, 140, 140)
    ergebnis = pk.vorbereiten(bild, kontrast=2)
    assert ergebnis[0, :, 0].tolist() == [80, 160]


def test_kontrast_ohne_sichtbare_pixel():
    bild = flaeche(2, 2, (50, 60, 70), alpha=0)
    ergebnis = pk.vorbereiten(bild, kontrast=0.5)
    assert (ergebnis[..., :3] == [25, 30, 35]).all()


def test_schaerfe_unter_eins_macht_weicher():
    bild = flaeche(5, 5, (0, 0, 0))
    bild[2, 2] = rgba(255, 255, 255)
    weich = pk.vorbereiten(bild, schaerfe=0)
    assert 0 < weich[2, 2, 0] < 255
    assert weich[2, 1, 0] > 0


@pytest.mark.parametrize("wert", [-0.01, 3.01, math.nan, math.inf])
@pytest.mark.parametrize("name", ["helligkeit", "kontrast", "saettigung", "schaerfe"])
def test_ungueltige_faktoren(name, wert):
    with pytest.raises(pk.PixelkornFehler, match="zwischen 0 und 3"):
        pk.vorbereiten(_verlauf(), **{name: wert})


@pytest.mark.parametrize("wert", [0.0, 3.0])
def test_grenzen_sind_erlaubt(wert):
    pk.vorbereiten(_verlauf(), helligkeit=wert)


def test_verarbeiten_wendet_vorbereitung_an(vier_felder):
    ergebnis, _ = pk.verarbeiten(vier_felder, pk.Einstellungen(block=4, helligkeit=0))
    assert (ergebnis[..., :3] == 0).all()


def test_verarbeiten_reicht_jeden_faktor_an_seine_stelle(monkeypatch, vier_felder):
    aufrufe = []
    echt = pk.vorbereiten

    def merken(bild, *faktoren):
        aufrufe.append(faktoren)
        return echt(bild, *faktoren)

    monkeypatch.setattr(pk, "vorbereiten", merken)
    e = pk.Einstellungen(block=4, helligkeit=0.5, kontrast=1.5, saettigung=0.25, schaerfe=2.0)
    pk.verarbeiten(vier_felder, e)
    assert aufrufe == [(0.5, 1.5, 0.25, 2.0)]


@pytest.mark.parametrize(
    ("werte", "mittel"), [((10, 11), 11), ((10, 10, 11), 10), ((10, 11, 11), 11)]
)
def test_mittelhelligkeit_rundet_wie_pillow(werte, mittel):
    # Pillow rundet in ImageEnhance.Contrast mit int(mittel + 0.5).
    from PIL import Image

    grau = np.array([werte], np.uint8)
    rgb = Image.fromarray(np.dstack([grau] * 3), "RGB")
    assert pk._sichtbare_mittelhelligkeit(rgb, np.full(grau.shape, 255)) == mittel


def test_erkennung_sieht_die_unveraenderte_vorlage(monkeypatch, vier_felder):
    gesehen = []

    def merken(bild, seed=0):
        gesehen.append(bild.copy())
        return pk.raster_aus_blockgroesse(8, 8, 4)

    monkeypatch.setattr(pk, "raster_erkennen", merken)
    pk.verarbeiten(vier_felder, pk.Einstellungen(automatisch=True, helligkeit=0.5))
    assert len(gesehen) == 1 and np.array_equal(gesehen[0], vier_felder)


def test_erkanntes_raster_wird_durchgereicht(monkeypatch, vier_felder):
    def verboten(*_args, **_kwargs):
        raise AssertionError("Erkennung trotz mitgegebenem Raster")

    monkeypatch.setattr(pk, "raster_erkennen", verboten)
    raster = pk.raster_aus_blockgroesse(8, 8, 2)
    ergebnis, _ = pk.verarbeiten(
        vier_felder, pk.Einstellungen(automatisch=True, farben=8), erkannt=raster
    )
    assert ergebnis.shape == (4, 4, 4)


def test_erkanntes_raster_gilt_nur_bei_automatik(vier_felder):
    raster = pk.raster_aus_blockgroesse(8, 8, 2)
    ergebnis, _ = pk.verarbeiten(vier_felder, pk.Einstellungen(block=4), erkannt=raster)
    assert ergebnis.shape == (2, 2, 4)


def test_kommandozeile_vorbereiten(tmp_path, vier_felder):
    vorlage = tmp_path / "v.png"
    pk.png_speichern(vier_felder, vorlage)
    ziel = tmp_path / "aus.png"
    code = pk.main([str(vorlage), "--block", "4", "--helligkeit", "0", "-o", str(ziel)])
    assert code == 0
    assert (pk.bild_laden(ziel)[..., :3] == 0).all()


@pytest.mark.parametrize("schalter", ["--helligkeit", "--kontrast", "--saettigung", "--schaerfe"])
@pytest.mark.parametrize("wert", ["3.5", "-1", "nan", "abc"])
def test_kommandozeile_lehnt_ungueltige_faktoren_ab(tmp_path, schalter, wert, capsys):
    with pytest.raises(SystemExit) as ende:
        pk.main([str(tmp_path / "x.png"), "--block", "2", schalter, wert])
    assert ende.value.code == 2
    assert schalter in capsys.readouterr().err


@pytest.mark.parametrize(
    ("schalter", "feld"),
    [
        ("--helligkeit", "helligkeit"),
        ("--kontrast", "kontrast"),
        ("--saettigung", "saettigung"),
        ("--schaerfe", "schaerfe"),
    ],
)
def test_kommandozeile_reicht_faktoren_durch(monkeypatch, tmp_path, vier_felder, schalter, feld):
    vorlage = tmp_path / "v.png"
    pk.png_speichern(vier_felder, vorlage)
    gesehen = []
    echt = pk.verarbeiten

    def merken(bild, e, erkannt=None, hinweise=None, **weitere):
        gesehen.append(e)
        return echt(bild, e, erkannt, hinweise, **weitere)

    monkeypatch.setattr(pk, "verarbeiten", merken)
    assert pk.main([str(vorlage), "--block", "4", schalter, "0.25"]) == 0
    werte = {
        n: getattr(gesehen[0], n) for n in ("helligkeit", "kontrast", "saettigung", "schaerfe")
    }
    assert werte == {n: (0.25 if n == feld else 1.0) for n in werte}

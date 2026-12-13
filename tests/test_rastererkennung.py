import io
import time
import warnings

import numpy as np
import pytest
from conftest import flaeche
from PIL import Image, ImageFilter

import pixelkern as pk


def _zellbild(breiten, hoehen, seed=3):
    """Pixel-Art mit bekannten Zellgrenzen: jede Zelle eine eigene Zufallsfarbe."""
    rng = np.random.default_rng(seed)
    zellen = rng.integers(0, 256, (len(hoehen), len(breiten), 3), dtype=np.uint8)
    gross = np.repeat(np.repeat(zellen, hoehen, axis=0), breiten, axis=1)
    alpha = np.full(gross.shape[:2] + (1,), 255, np.uint8)
    return np.concatenate([gross, alpha], axis=-1)


def _kanten(breiten):
    return np.concatenate([[0], np.cumsum(breiten)]).tolist()


def test_ganzzahlig_vergroessert_trifft_jede_kante():
    breiten, hoehen = [5] * 40, [5] * 30
    r = pk.raster_erkennen(_zellbild(breiten, hoehen))
    assert r.kanten_x.tolist() == _kanten(breiten)
    assert r.kanten_y.tolist() == _kanten(hoehen)


def test_ungleiche_zellen_werden_einzeln_getroffen():
    # Krummer Faktor 6,5: Zellen abwechselnd 6 und 7 Pixel breit.
    breiten = [6, 7] * 20
    hoehen = [7, 6] * 15
    r = pk.raster_erkennen(_zellbild(breiten, hoehen))
    assert r.kanten_x.tolist() == _kanten(breiten)
    assert r.kanten_y.tolist() == _kanten(hoehen)


def test_versatz_am_rand():
    bild = _zellbild([6] * 40, [6] * 30)[2:, 4:]
    r = pk.raster_erkennen(bild)
    # Der 2-px-Rest links geht in der ersten Zelle auf.
    assert r.kanten_x.tolist() == [0, *range(8, 236, 6), 236]
    assert r.kanten_y.tolist() == [0, *range(4, 178, 6), 178]


def test_jpeg_und_unschaerfe_verschieben_hoechstens_einen_pixel():
    breiten, hoehen = [6, 7] * 20, [6] * 30
    puffer = io.BytesIO()
    vorlage = Image.fromarray(_zellbild(breiten, hoehen)[..., :3])
    vorlage.filter(ImageFilter.GaussianBlur(0.7)).save(puffer, "JPEG", quality=80)
    bild = np.array(Image.open(puffer).convert("RGBA"))
    r = pk.raster_erkennen(bild)
    assert r.spalten == len(breiten)
    assert r.zeilen == len(hoehen)
    assert np.abs(r.kanten_x - np.array(_kanten(breiten))).max() <= 1
    assert np.abs(r.kanten_y - np.array(_kanten(hoehen))).max() <= 1


def test_nur_eine_richtung_mit_kanten_uebernimmt_die_schrittweite():
    # Senkrechte Streifen: Zeilen haben kein Profil und bekommen die Spaltenbreite.
    streifen = _zellbild([8] * 32, [256])
    r = pk.raster_erkennen(streifen)
    assert r.spalten == 32
    assert r.zeilen == 32
    assert set(np.diff(r.kanten_y).tolist()) == {8}


def _rauschbild(groesse, seed):
    bild = np.random.default_rng(seed).integers(0, 256, (groesse, groesse, 4), dtype=np.uint8)
    bild[..., 3] = 255
    return bild


@pytest.mark.parametrize(
    "bild",
    [
        flaeche(256, 256, (40, 80, 120)),
        flaeche(128, 256, (40, 80, 120), alpha=0),
        *(_rauschbild(groesse, seed) for groesse, seed in [(60, 0), (120, 1), (300, 2)]),
    ],
    ids=["einfarbig", "transparent", "rauschen60", "rauschen120", "rauschen300"],
)
def test_ohne_raster_bricht_mit_hinweis_ab(bild):
    # Ein erfundenes Raster sähe aus wie ein Erfolg; der Anwender soll es wissen.
    with pytest.raises(pk.PixelkornFehler, match="Kein Raster erkannt.*--breite"):
        pk.raster_erkennen(bild)


def test_transparenter_hintergrund_stoert_nicht():
    # Unter Alpha 0 steht beliebiger Farbmüll; er darf keine Kanten liefern.
    bild = _zellbild([5] * 40, [5] * 30)
    bild[:, :50, :3] = np.random.default_rng(9).integers(0, 256, (150, 50, 3))
    bild[:, :50, 3] = 0
    r = pk.raster_erkennen(bild)
    assert r.kanten_x.tolist() == list(range(0, 201, 5))


def test_eingabe_bleibt_unveraendert():
    bild = _zellbild([5] * 10, [5] * 10)
    kopie = bild.copy()
    pk.raster_erkennen(bild)
    assert np.array_equal(bild, kopie)


@pytest.mark.parametrize("groesse", [(2, 10), (10, 2)])
def test_zu_kleines_bild(groesse):
    with pytest.raises(pk.PixelkornFehler, match="3 × 3"):
        pk.raster_erkennen(flaeche(*groesse, (1, 2, 3)))


def _spitzen(laenge, abstand):
    profil = np.zeros(laenge)
    profil[np.floor(np.arange(abstand, laenge - 1, abstand) + 0.5).astype(int)] = 1.0
    return profil


@pytest.mark.parametrize("staerke", [2, 5])
def test_periode_bevorzugt_die_kleinste_statt_eines_vielfachen(staerke):
    # Jede zehnte Zellgrenze ist härter: Die Korrelation ist bei 30 am stärksten.
    profil = _spitzen(900, 3)
    profil[::30] *= staerke
    assert pk._schrittweite_schaetzen(profil) == pytest.approx(3, abs=0.05)


@pytest.mark.parametrize("abstand", [2.5, 3.25, 4.5, 5.6, 6.3, 6.5, 7.4, 8.8])
def test_periode_mit_nachkommastellen(abstand):
    assert pk._schrittweite_schaetzen(_spitzen(600, abstand)) == pytest.approx(abstand, abs=0.05)


def test_periode_ohne_teiler_wird_zwischen_pixeln_verfeinert():
    # Bei 70,3 gibt es in der Reichweite kein genaues Vielfaches; die Parabel um den
    # Gipfel bei 70 schiebt den Wert zur echten Periode hin.
    assert pk._schrittweite_schaetzen(_spitzen(600, 70.3)) == pytest.approx(70.3, abs=0.2)


def test_ohne_wiederkehr_keine_periode():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert pk._schrittweite_schaetzen(np.zeros(100)) is None
        assert pk._schrittweite_schaetzen(np.ones(5)) is None


@pytest.mark.parametrize("seed", [1, 2])
def test_rauschen_hat_keine_periode(seed):
    rauschen = np.random.default_rng(seed).random(8000)
    assert pk._schrittweite_schaetzen(rauschen) is None


def test_einzelne_harte_kante_verdeckt_das_raster_nicht():
    # Wie ein Fensterrahmen im KI-Bild: eine Kante, viel stärker als alle anderen.
    profil = _spitzen(400, 4) * 0.1
    profil[200] = 50.0
    assert pk._schrittweite_schaetzen(profil) == pytest.approx(4, abs=0.05)


def test_verarbeiten_mit_erkennung_liefert_die_zellen():
    breiten, hoehen = [6, 7] * 5, [5] * 8
    bild = _zellbild(breiten, hoehen)
    ergebnis, _ = pk.verarbeiten(bild, pk.Einstellungen(automatisch=True, farben=256))
    erwartet = bild[np.cumsum(hoehen) - 1][:, np.cumsum(breiten) - 1]
    assert np.array_equal(ergebnis, erwartet)


@pytest.mark.parametrize(
    ("einstellungen", "erwartet"),
    [
        ({"automatisch": True}, "mehrheit"),
        ({"automatisch": True, "verkleinern": "mittelwert"}, "mittelwert"),
        ({"block": 5}, "mittelwert"),
    ],
    ids=["auto", "auto-mittelwert", "block"],
)
def test_verkleinern_vorgabe_haengt_vom_raster_ab(monkeypatch, einstellungen, erwartet):
    gesehen = []
    echt = pk.verkleinern

    def merken(bild, raster, verfahren="mittelwert"):
        gesehen.append(verfahren)
        return echt(bild, raster, verfahren)

    monkeypatch.setattr(pk, "verkleinern", merken)
    pk.verarbeiten(_zellbild([5] * 8, [5] * 8), pk.Einstellungen(**einstellungen))
    assert gesehen == [erwartet]


def test_weiches_profil_wird_nicht_ueberteilt():
    # JPEG und Weichzeichnung machen Nachbarspalten ähnlich: Die halbe Periode
    # korreliert dann auch, hat aber keinen eigenen Gipfel.
    profil = np.convolve(_spitzen(400, 8), [1, 2, 3, 2, 1], "same")
    assert pk._schrittweite_schaetzen(profil) == pytest.approx(8, abs=0.05)


@pytest.mark.parametrize(
    ("schritt_x", "schritt_y", "erwartet"),
    [
        (4.0, 5.0, 4.5),  # ähnlich: Mittel
        (4.0, 8.0, 4.0),  # zu verschieden: der feinere
        (8.0, 4.0, 4.0),
        (None, 6.0, 6.0),
        (6.0, None, 6.0),
    ],
)
def test_schritte_abgleichen(schritt_x, schritt_y, erwartet):
    assert pk._schritte_abgleichen(schritt_x, schritt_y) == erwartet


def test_schnitte_bereinigen_sortiert_kappt_und_schliesst_ab():
    assert pk._schnitte_bereinigen([5, 3, 3], 10) == [0, 3, 5, 10]
    assert pk._schnitte_bereinigen([4, 12], 10) == [0, 4, 10]


@pytest.mark.parametrize(("staerke", "erwartet"), [(0.15, 8), (0.5, 4)])
def test_schwache_zwischenkanten_teilen_die_zelle_nicht(staerke, erwartet):
    # Kanten alle 8 px, dazwischen bei 4 eine weitere: Ist sie schwach (Rauschen),
    # bleibt die Zelle 8 px breit; ist sie deutlich, ist die Zelle 4 px breit.
    profil = np.zeros(600)
    profil[8::8] = 1.0
    profil[4::8] = staerke
    assert pk._schrittweite_schaetzen(profil) == pytest.approx(erwartet, abs=0.05)


def test_gleichmaessig_einrasten_sucht_kanten_und_faellt_auf_das_raster_zurueck():
    profil = np.zeros(40)
    profil[[11, 29]] = 1.0
    # Bei 20 fehlt eine Kante: Dort bleibt die Linie auf dem gleichmäßigen Raster.
    assert pk._gleichmaessig_einrasten(profil, 40, 10.0, 4) == [0, 11, 20, 29, 40]


def test_zu_wenige_schnitte_uebernehmen_den_schritt_der_anderen_achse():
    schnitte = pk._schnitte_stabilisieren(_spitzen(40, 10), [0, 40], 40, [0, 10, 20, 30, 40], 40)
    assert schnitte == [0, 10, 20, 30, 40]


def test_verzerrte_schnitte_folgen_der_anderen_achse():
    nachbar = list(range(0, 41, 5))
    schnitte = pk._schnitte_stabilisieren(_spitzen(80, 5), [0, 20, 40, 60, 80], 80, nachbar, 40)
    assert schnitte == list(range(0, 81, 5))


def test_ohne_raster_auf_beiden_achsen_gilt_die_rueckfallteilung():
    schnitte = pk._schnitte_stabilisieren(_spitzen(128, 2), [0, 128], 128, [0, 10], 10)
    assert schnitte == list(range(0, 129, 2))


def test_achsen_stabilisieren_gleicht_nach_dem_ersten_durchgang_nach():
    # Beide Achsen werden erst nach der jeweils anderen neu gesetzt und liegen danach
    # wieder weit auseinander (33 gegen 10 px); die zweite Stufe gleicht das aus.
    spalten, zeilen = pk._achsen_stabilisieren(
        _spitzen(100, 10),
        _spitzen(120, 10),
        list(range(0, 101, 10)),
        list(range(0, 121, 30)),
        100,
        120,
    )
    assert spalten == list(range(0, 101, 10))
    assert zeilen == list(range(0, 121, 10))


@pytest.mark.parametrize(
    "fest", [{"block": 5.0}, {"ziel_breite": 20}, {"ziel_hoehe": 10}], ids=lambda f: next(iter(f))
)
def test_automatisch_und_feste_groesse_schliessen_sich_aus(fest):
    # Die Oberfläche füllt Einstellungen direkt; still ignorierte Werte wären ein Rätsel.
    bild = _zellbild([5] * 20, [5] * 10)
    with pytest.raises(pk.PixelkornFehler, match="schließen sich aus"):
        pk.verarbeiten(bild, pk.Einstellungen(automatisch=True, **fest))


def test_nicht_quadratische_zellen_werden_quadratisch_geteilt():
    # Bewusste Entscheidung: Pixel gelten als quadratisch. Eine Achse, die sich auf ein
    # Vielfaches verschätzt, wird so von der anderen korrigiert (bei KI-Bildern häufig).
    # Breite Pixel (z. B. C64 Multicolor) regeln später die Systemprofile.
    r = pk.raster_erkennen(_zellbild([8] * 30, [4] * 60))
    assert r.kanten_x.tolist() == list(range(0, 241, 4))
    assert r.kanten_y.tolist() == list(range(0, 241, 4))


def test_sehr_lange_bildkante_bleibt_schnell():
    # Pillow lässt Bilder bis etwa 179 Mio. Pixel zu, also auch 3 × 60 Mio. Eine
    # quadratisch wachsende Korrelation hinge dort stundenlang; die FFT braucht Sekunden.
    profil = _spitzen(400_000, 6.5)
    start = time.perf_counter()
    assert pk._schrittweite_schaetzen(profil) == pytest.approx(6.5, abs=0.05)
    assert time.perf_counter() - start < 5

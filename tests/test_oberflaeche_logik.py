"""Logik der Oberfläche, die ohne Fenster prüfbar ist."""

import dataclasses
import io
import json
import logging
import re
import string
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import flaeche, rgba

import pixelkern as pk

# ----------------------------------------------------------------- Texte


def test_texte_haben_zwei_sprachen_mit_gleichen_platzhaltern(ui_modul):
    for schluessel, (deutsch, englisch) in ui_modul.TEXTE.items():
        assert deutsch.strip() and englisch.strip(), schluessel
        felder = [
            {f for _t, f, _s, _k in string.Formatter().parse(x) if f} for x in (deutsch, englisch)
        ]
        assert felder[0] == felder[1], schluessel


def test_text_waehlt_sprache_und_setzt_werte(ui_modul):
    assert ui_modul.text("de", "status_leer").startswith("Bereit")
    assert ui_modul.text("en", "status_leer").startswith("Ready")
    assert ui_modul.text("en", "vorlage_info", name="a.png", breite=3, hoehe=4) == (
        "a.png\n3 × 4 pixels"
    )


@pytest.mark.parametrize(
    ("gebiet", "erwartet"),
    [("de_DE", "de"), ("German_Germany", "de"), ("en_US", "en"), (None, "de")],
)
def test_system_sprache(ui_modul, monkeypatch, gebiet, erwartet):
    monkeypatch.setattr(ui_modul.locale, "getlocale", lambda: (gebiet, None))
    assert ui_modul.system_sprache() == erwartet


# ----------------------------------------------------------------- Werte


def test_werte_bereinigen_ohne_daten_gibt_vorgaben(ui_modul):
    assert ui_modul.werte_bereinigen(None) == ui_modul.VORGABEN
    assert ui_modul.werte_bereinigen([1, 2]) == ui_modul.VORGABEN


def test_werte_bereinigen_behaelt_gueltiges(ui_modul):
    roh = {
        "helligkeit": 250,
        "raster_modus": "auto",
        "breite": "320",
        "verkleinern": "mehrheit",
        "transparenz_an": True,
        "umriss_farbe": "#A0b1C2",
    }
    werte = ui_modul.werte_bereinigen(roh)
    assert {k: werte[k] for k in roh} == roh


@pytest.mark.parametrize(
    ("name", "wert"),
    [
        ("helligkeit", 301),
        ("helligkeit", -1),
        ("helligkeit", "100"),
        ("helligkeit", True),
        ("transparenz", 0),
        ("transparenz", 256),
        ("raster_modus", "diagonal"),
        ("verkleinern", "zufall"),
        ("farben_modus", "bunt"),
        ("einzelpixel", 1),
        ("umriss_farbe", "rot"),
        ("umriss_farbe", "#12345"),
        ("breite", 64),
        ("dithering", "bayer16"),
        ("dithering", None),
        ("dither_staerke", 101),
        ("dither_staerke", -1),
        ("dither_staerke", "50"),
        ("dither_staerke", 50.0),
        ("dither_staerke", True),
    ],
)
def test_werte_bereinigen_ersetzt_ungueltiges(ui_modul, name, wert):
    assert ui_modul.werte_bereinigen({name: wert})[name] == ui_modul.VORGABEN[name]


def _werte(ui_modul, **aenderungen):
    return {**ui_modul.VORGABEN, **aenderungen}


def test_einstellungen_aus_vorgaben(ui_modul):
    e = ui_modul.einstellungen_aus(_werte(ui_modul), None)
    assert (e.ziel_breite, e.ziel_hoehe, e.block, e.automatisch) == (64, None, None, False)
    assert (e.verkleinern, e.farben, e.palette) == (None, 16, None)
    assert (e.helligkeit, e.kontrast, e.saettigung, e.schaerfe) == (1.0, 1.0, 1.0, 1.0)
    assert (e.transparenz_schwelle, e.einzelpixel, e.umriss_farbe) == (None, False, None)


def test_einstellungen_aus_allen_reglern(ui_modul):
    palette = pk.Palette(np.array([[1, 2, 3], [4, 5, 6]], np.uint8))
    werte = _werte(
        ui_modul,
        helligkeit=50,
        kontrast=150,
        saettigung=0,
        schaerfe=300,
        raster_modus="hoehe",
        hoehe=" 90 ",
        verkleinern="mehrheit",
        farben_modus="palette",
        transparenz_an=True,
        transparenz=77,
        einzelpixel=True,
        umriss_an=True,
        umriss_farbe="#ff8001",
        umriss_erweitern=True,
    )
    e = ui_modul.einstellungen_aus(werte, palette)
    assert (e.helligkeit, e.kontrast, e.saettigung, e.schaerfe) == (0.5, 1.5, 0.0, 3.0)
    assert (e.ziel_breite, e.ziel_hoehe, e.verkleinern) == (None, 90, "mehrheit")
    assert e.palette is palette.farben
    assert (e.transparenz_schwelle, e.einzelpixel) == (77, True)
    assert (e.umriss_farbe, e.umriss_erweitern) == ((255, 128, 1), True)


@pytest.mark.parametrize(("eingabe", "erwartet"), [("8", 8.0), ("2,5", 2.5), (" 1 ", 1.0)])
def test_einstellungen_aus_block(ui_modul, eingabe, erwartet):
    e = ui_modul.einstellungen_aus(_werte(ui_modul, raster_modus="block", block=eingabe), None)
    assert (e.block, e.ziel_breite) == (erwartet, None)


def test_einstellungen_aus_auto(ui_modul):
    e = ui_modul.einstellungen_aus(_werte(ui_modul, raster_modus="auto", breite="x"), None)
    assert e.automatisch and e.ziel_breite is None and e.block is None


@pytest.mark.parametrize(
    ("aenderungen", "deutsch", "englisch"),
    [
        ({"breite": "abc"}, "Breite: bitte eine ganze Zahl von 1 bis 4096", "Width: please"),
        ({"breite": "0"}, "Breite: bitte", "Width: please"),
        ({"breite": "4097"}, "Breite: bitte", "Width: please"),
        ({"breite": ""}, "Breite: bitte", "Width: please"),
        ({"raster_modus": "hoehe", "hoehe": "1.5"}, "Höhe: bitte", "Height: please"),
        ({"raster_modus": "block", "block": "0.9"}, "Blockgröße: bitte", "Block size: please"),
        ({"raster_modus": "block", "block": "nan"}, "Blockgröße: bitte", "Block size: please"),
        ({"raster_modus": "block", "block": "inf"}, "Blockgröße: bitte", "Block size: please"),
        ({"raster_modus": "block", "block": "acht"}, "Blockgröße: bitte", "Block size: please"),
        ({"farben": "1"}, "Anzahl Farben: bitte eine ganze Zahl von 2 bis 256", "Number of"),
        ({"farben": "257"}, "Anzahl Farben: bitte", "Number of colours: please"),
        ({"farben_modus": "palette"}, "Feste Palette: bitte erst", "Fixed palette: please"),
        # Unlesbare Regler kommen als None aus werte() und werden gemeldet.
        ({"helligkeit": None}, "Helligkeit: bitte eine ganze Zahl von 0 bis", "Brightness: please"),
        ({"schaerfe": None}, "Schärfe: bitte", "Sharpness: please"),
        ({"transparenz_an": True, "transparenz": None}, "Harte Transparenz", "Hard transparency"),
        ({"helligkeit": -1}, "Helligkeit: bitte", "Brightness: please"),
        ({"kontrast": 10_000}, "Kontrast: bitte", "Contrast: please"),
        ({"transparenz_an": True, "transparenz": 0}, "Harte Transparenz", "Hard transparency"),
        ({"transparenz_an": True, "transparenz": 256}, "Harte Transparenz", "Hard transparency"),
        # Auswahlen und Schalter: None würde sonst still „aus“ oder „auto“.
        ({"raster_modus": None}, "Eine Einstellung ließ sich nicht", "A setting could not"),
        ({"verkleinern": None}, "Eine Einstellung", "A setting"),
        ({"farben_modus": None}, "Eine Einstellung", "A setting"),
        ({"einzelpixel": None}, "Eine Einstellung", "A setting"),
        ({"umriss_an": True, "umriss_farbe": None}, "Eine Einstellung", "A setting"),
        ({"dithering": None}, "Eine Einstellung", "A setting"),
        ({"dithering": "bayer16"}, "Eine Einstellung", "A setting"),
        ({"dithering": "atkinson", "dither_staerke": None}, "Stärke: bitte eine", "Strength:"),
        ({"dithering": "bayer2", "dither_staerke": 101}, "Stärke: bitte", "Strength: please"),
        ({"dithering": "bayer2", "dither_staerke": -1}, "Stärke: bitte", "Strength: please"),
    ],
)
def test_einstellungen_aus_meldet_ungueltiges(ui_modul, aenderungen, deutsch, englisch):
    with pytest.raises(pk.PixelkornFehler) as info:
        ui_modul.einstellungen_aus(_werte(ui_modul, **aenderungen), None)
    assert info.value.text("de").startswith(deutsch)
    assert info.value.text("en").startswith(englisch)


def test_freier_name(ui_modul, tmp_path):
    pfad = tmp_path / "bild.png"
    assert ui_modul.freier_name(pfad) == pfad
    assert not pfad.exists()
    pfad.write_bytes(b"x")
    assert ui_modul.freier_name(pfad) == tmp_path / "bild_2.png"
    (tmp_path / "bild_2.png").write_bytes(b"x")
    assert ui_modul.freier_name(pfad) == tmp_path / "bild_3.png"


def test_freier_name_ohne_freie_nummer(ui_modul, tmp_path, monkeypatch):
    monkeypatch.setattr(pk, "MAX_NUMMER", 3)
    for name in ("b.png", "b_2.png", "b_3.png"):
        (tmp_path / name).write_bytes(b"x")
    # Der Speichern-Dialog fragt dann selbst nach dem Überschreiben.
    assert ui_modul.freier_name(tmp_path / "b.png") == tmp_path / "b.png"


# ----------------------------------------------------------------- Rechner


class Handstarter:
    """Startet Arbeit erst auf Zuruf – so lässt sich „läuft gerade“ nachstellen."""

    def __init__(self):
        self.offen = []

    def __call__(self, ziel):
        self.offen.append(ziel)

    def laufen(self):
        self.offen.pop(0)()


def test_rechner_meldet_ergebnis_mit_generation(ui_modul):
    meldungen = []
    rechner = ui_modul.Rechner(lambda d: d * 2, lambda *m: meldungen.append(m), lambda z: z())
    assert rechner.auftrag(3) == 1
    assert rechner.auftrag(5) == 2
    assert meldungen == [(1, True, 6), (2, True, 10)]
    assert rechner.aktuell == 2


def test_rechner_meldet_fehler(ui_modul):
    meldungen = []
    fehler = ValueError("kaputt")

    def arbeit(_d):
        raise fehler

    ui_modul.Rechner(arbeit, lambda *m: meldungen.append(m), lambda z: z()).auftrag(1)
    assert meldungen == [(1, False, fehler)]


def test_rechner_laesst_nur_den_neuesten_wartenden_rechnen(ui_modul):
    meldungen, gerechnet = [], []
    starter = Handstarter()

    def arbeit(d):
        gerechnet.append(d)
        return d

    rechner = ui_modul.Rechner(arbeit, lambda *m: meldungen.append(m), starter)
    rechner.auftrag("a")
    rechner.auftrag("b")
    rechner.auftrag("c")
    assert len(starter.offen) == 1  # nur ein Thread zugleich
    starter.laufen()
    assert gerechnet == ["a", "c"]
    assert meldungen == [(1, True, "a"), (3, True, "c")]
    rechner.auftrag("d")
    assert len(starter.offen) == 1  # nach dem Leerlauf startet wieder einer


def test_rechner_verwerfen(ui_modul):
    meldungen = []
    starter = Handstarter()
    rechner = ui_modul.Rechner(lambda d: d, lambda *m: meldungen.append(m), starter)
    rechner.auftrag("a")
    rechner.auftrag("b")
    rechner.verwerfen()
    assert rechner.aktuell == 3
    starter.laufen()
    assert meldungen == [(1, True, "a")]  # "b" wartete und ist verworfen


def test_rechner_mit_echtem_thread(ui_modul):
    import threading

    fertig = threading.Event()
    meldungen = []

    def melden(*m):
        meldungen.append(m)
        fertig.set()

    ui_modul.Rechner(lambda d: d + 1, melden).auftrag(41)
    assert fertig.wait(10)
    assert meldungen == [(1, True, 42)]


# ----------------------------------------------------------------- rechnen()


def _zellbild():
    bild = np.zeros((40, 40, 4), np.uint8)
    bild[..., 3] = 255
    for y in range(8):
        for x in range(8):
            bild[y * 5 : y * 5 + 5, x * 5 : x * 5 + 5, :3] = ((x * 37) % 256, (y * 53) % 256, 90)
    return bild


def test_rechnen_erkennt_und_liefert_raster(ui_modul):
    e = pk.Einstellungen(automatisch=True, farben=64)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(_zellbild(), e))
    assert ergebnis.bild.shape == (8, 8, 4)
    assert ergebnis.erkannt.spalten == 8


def test_rechnen_nutzt_gemerktes_raster(ui_modul, monkeypatch):
    monkeypatch.setattr(pk, "raster_erkennen", lambda *_a: pytest.fail("erneut erkannt"))
    raster = pk.raster_aus_blockgroesse(40, 40, 10)
    e = pk.Einstellungen(automatisch=True)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(_zellbild(), e, raster))
    assert ergebnis.bild.shape == (4, 4, 4) and ergebnis.erkannt is raster


def test_rechnen_meldet_gemerkten_fehlschlag(ui_modul, monkeypatch):
    monkeypatch.setattr(pk, "raster_erkennen", lambda *_a: pytest.fail("erneut erkannt"))
    fehlschlag = ui_modul.ErkennungsFehler("de", "en")
    with pytest.raises(ui_modul.ErkennungsFehler) as info:
        ui_modul.rechnen(
            ui_modul.Auftrag(_zellbild(), pk.Einstellungen(automatisch=True), fehlschlag)
        )
    assert info.value is fehlschlag


def test_rechnen_kennzeichnet_fehlschlag_der_erkennung(ui_modul):
    flach = flaeche(20, 20, (9, 9, 9))
    with pytest.raises(ui_modul.ErkennungsFehler) as info:
        ui_modul.rechnen(ui_modul.Auftrag(flach, pk.Einstellungen(automatisch=True)))
    assert str(info.value).startswith("Kein Raster erkannt")
    assert info.value.text("en").startswith("No grid detected")


def test_rechnen_andere_fehler_sind_keine_erkennungsfehler(ui_modul):
    e = pk.Einstellungen(automatisch=True, transparenz_schwelle=255)
    halb = _zellbild()
    halb[..., 3] = 100
    raster = pk.raster_aus_blockgroesse(40, 40, 5)
    with pytest.raises(pk.PixelkornFehler) as info:
        ui_modul.rechnen(ui_modul.Auftrag(halb, e, raster))
    assert not isinstance(info.value, ui_modul.ErkennungsFehler)


def test_rechnen_ohne_automatik_ignoriert_gemerktes(ui_modul):
    raster = pk.raster_aus_blockgroesse(40, 40, 10)
    e = pk.Einstellungen(block=5)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(_zellbild(), e, raster))
    assert ergebnis.bild.shape == (8, 8, 4) and ergebnis.erkannt is None


# ----------------------------------------------------------------- Vorschau


def test_schachbrett_deckend_unveraendert(ui_modul):
    bild = flaeche(3, 3, (10, 20, 30))
    assert (ui_modul.auf_schachbrett(bild) == [10, 20, 30]).all()


def test_schachbrett_zeigt_transparenz(ui_modul):
    bild = flaeche(16, 16, (0, 0, 0), alpha=0)
    ergebnis = ui_modul.auf_schachbrett(bild, zelle=8)
    assert ergebnis[0, 0].tolist() == [204] * 3
    assert ergebnis[0, 8].tolist() == [153] * 3
    assert ergebnis[8, 8].tolist() == [204] * 3


def test_schachbrett_mischt_halbtransparent(ui_modul):
    bild = np.array([[rgba(0, 100, 255, alpha=128)]], np.uint8)
    ergebnis = ui_modul.auf_schachbrett(bild)
    a = 128 / 255
    erwartet = [round(c * a + 204 * (1 - a)) for c in (0, 100, 255)]
    assert ergebnis[0, 0].tolist() == erwartet


@pytest.mark.parametrize(
    ("bild", "flaeche_", "erwartet"),
    [
        ((10, 10), (100, 100), 10),
        ((10, 20), (100, 100), 5),
        ((64, 48), (300, 500), 4),
        ((500, 500), (100, 100), 1),
    ],
)
def test_passender_zoom(ui_modul, bild, flaeche_, erwartet):
    assert ui_modul.passender_zoom(bild, flaeche_) == erwartet


# ----------------------------------------------------------------- Ablage


def test_app_ordner_neben_dem_skript(ui_modul, monkeypatch, tmp_path):
    monkeypatch.setattr(ui_modul, "_APP_ORDNER", None)
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert ui_modul.app_ordner() == Path(ui_modul.__file__).resolve().parent


def test_app_ordner_gepackt_neben_der_exe(ui_modul, monkeypatch, tmp_path):
    monkeypatch.setattr(ui_modul, "_APP_ORDNER", None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Pixelkorn.exe"))
    assert ui_modul.app_ordner() == tmp_path.resolve()


def test_app_ordner_schreibgeschuetzt_weicht_aus(ui_modul, monkeypatch):
    monkeypatch.setattr(ui_modul, "_APP_ORDNER", None)
    monkeypatch.setattr(ui_modul, "_beschreibbar", lambda _o: False)
    assert ui_modul.app_ordner() == Path.home()


def test_app_ordner_wird_gemerkt(ui_modul, monkeypatch):
    monkeypatch.setattr(ui_modul, "_APP_ORDNER", None)
    erster = ui_modul.app_ordner()
    monkeypatch.setattr(ui_modul, "_beschreibbar", lambda _o: pytest.fail("erneut geprüft"))
    assert ui_modul.app_ordner() == erster


def test_beschreibbar(ui_modul, tmp_path):
    assert ui_modul._beschreibbar(tmp_path)
    assert not ui_modul._beschreibbar(tmp_path / "fehlt")
    assert list(tmp_path.iterdir()) == []


def test_config_fehlend_kaputt_oder_falsch(ui):
    assert ui.config_laden() == {}
    datei = ui.app_ordner() / ui.CONFIG_NAME
    datei.write_text("{kaputt", encoding="utf-8")
    assert ui.config_laden() == {}
    datei.write_text("[1, 2]", encoding="utf-8")
    assert ui.config_laden() == {}


def test_config_hin_und_zurueck(ui):
    assert ui.config_speichern({"sprache": "en", "werte": {"breite": "99"}})
    assert ui.config_laden() == {"sprache": "en", "werte": {"breite": "99"}}
    assert json.loads((ui.app_ordner() / ui.CONFIG_NAME).read_text(encoding="utf-8"))


def test_config_nicht_speicherbar_wird_protokolliert(ui, monkeypatch, caplog):
    def scheitern(*_a):
        raise PermissionError("gesperrt")

    monkeypatch.setattr(pk, "sicher_schreiben", scheitern)
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        assert not ui.config_speichern({})
    assert "gesperrt" in caplog.text


def test_protokoll_erst_beim_fehler(ui):
    handler = ui.NurFehlerProtokoll()
    datei = ui.app_ordner() / ui.LOG_NAME
    try:
        assert not datei.exists()
        handler.handle(logging.LogRecord("pixelkorn", logging.ERROR, "", 0, "Testfehler", (), None))
        assert re.search("ERROR - Testfehler", datei.read_text(encoding="utf-8"))
    finally:
        handler.close()


def test_protokoll_ignoriert_unter_error(ui):
    handler = ui.NurFehlerProtokoll()
    handler.handle(logging.LogRecord("pixelkorn", logging.WARNING, "", 0, "nur Warnung", (), None))
    handler.close()
    assert not (ui.app_ordner() / ui.LOG_NAME).exists()


# ----------------------------------------------------------------- Vorschaukopie


def test_vorschau_quelle_laesst_kleine_bilder_unveraendert(ui_modul):
    bild = flaeche(10, 4096, (1, 2, 3))
    assert ui_modul.vorschau_quelle(bild) is bild


def test_vorschau_quelle_verkleinert_ganzzahlig_mit_mittel(ui_modul):
    bild = np.zeros((4, 4097, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, 0::2, 0] = 200
    klein = ui_modul.vorschau_quelle(bild)
    assert klein.shape == (2, 2049, 4)
    assert klein[0, 0].tolist() == [100, 0, 0, 255]
    assert bild[0, 0, 0] == 200


def test_vorschau_quelle_hohe_bilder(ui_modul):
    bild = flaeche(9000, 3, (5, 6, 7))
    assert ui_modul.vorschau_quelle(bild, kante=3000).shape == (3000, 1, 4)


# ----------------------------------------------------------------- Grenzen und Fehlerwege


@pytest.mark.parametrize(
    ("breite", "hoehe", "grenze", "faktor"),
    [
        (10, 10, 10_000, 10),
        (10, 10, 9_999, 9),
        (10, 10, 50, 1),
        (1374, 2064, 1 << 23, 1),
        (0, 5, 100, 10),
    ],
)
def test_vorschau_faktor_grenze(ui_modul, breite, hoehe, grenze, faktor):
    assert ui_modul.vorschau_faktor_grenze(breite, hoehe, grenze) == faktor


@pytest.mark.parametrize(
    ("grenze", "stufen"),
    [
        (1, [1]),
        (5, [1, 2, 3, 4, 5]),
        (16, [1, 2, 3, 4, 6, 8, 12, 16]),
        (17, [1, 2, 3, 4, 6, 8, 12, 16, 17]),
        (32, [1, 2, 3, 4, 6, 8, 12, 16, 24, 32]),
        (500, [1, 2, 3, 4, 6, 8, 12, 16, 24, 32]),
    ],
)
def test_zoom_stufen_enden_an_der_grenze(ui_modul, grenze, stufen):
    assert ui_modul.zoom_stufen(grenze) == stufen


def test_vorschau_grenze_im_rahmen(ui_modul):
    # 8 Mio. Pixel: als RGB-Vorschau gut 24 MB statt Gigabytes.
    assert ui_modul.VORSCHAU_MAX_PIXEL == 1 << 23
    assert ui_modul.vorschau_faktor_grenze(256, 256) == 11


def test_rechnen_ohne_automatik_ignoriert_gemerkten_fehlschlag(ui_modul):
    fehlschlag = ui_modul.ErkennungsFehler("kein Raster", "no grid")
    ergebnis = ui_modul.rechnen(
        ui_modul.Auftrag(_zellbild(), pk.Einstellungen(block=5), fehlschlag)
    )
    assert ergebnis.bild.shape == (8, 8, 4) and ergebnis.erkannt is None


def test_rechner_erholt_sich_wenn_der_start_scheitert(ui_modul):
    meldungen = []
    versuche = []

    def starter(ziel):
        versuche.append(ziel)
        if len(versuche) == 1:
            raise RuntimeError("can't start new thread")
        ziel()

    rechner = ui_modul.Rechner(lambda d: d + 1, lambda *m: meldungen.append(m), starter)
    with pytest.raises(RuntimeError):
        rechner.auftrag(1)
    assert rechner.auftrag(2) == 2
    assert meldungen == [(2, True, 3)]


def test_rechner_rechnet_weiter_wenn_melden_scheitert(ui_modul, caplog):
    starter = Handstarter()
    gemeldet = []

    def melden(generation, ok, ergebnis):
        gemeldet.append(generation)
        if generation == 1:
            raise RuntimeError("Fenster weg")

    rechner = ui_modul.Rechner(lambda d: d, melden, starter)
    rechner.auftrag(1)
    rechner.auftrag(2)
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        starter.laufen()
    assert gemeldet == [1, 2]
    assert "Ergebnis nicht zustellbar" in caplog.text


def test_protokoll_scheitert_nie_selbst(ui, monkeypatch):
    def gesperrt(*_a, **_k):
        raise PermissionError("Protokoll gesperrt")

    monkeypatch.setattr(ui.logging, "FileHandler", gesperrt)
    monkeypatch.setattr(ui.logging, "raiseExceptions", False)
    handler = ui.NurFehlerProtokoll()
    gemeldet = []
    monkeypatch.setattr(handler, "handleError", gemeldet.append)
    satz = logging.LogRecord("pixelkorn", logging.ERROR, "", 0, "Testfehler", (), None)
    handler.emit(satz)
    assert gemeldet == [satz]


def test_kaputte_config_wird_protokolliert(ui, caplog):
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        assert ui.config_laden() == {}
        assert caplog.text == ""
        datei = ui.app_ordner() / ui.CONFIG_NAME
        datei.write_text("{kaputt", encoding="utf-8")
        assert ui.config_laden() == {}
        assert "Einstellungen nicht lesbar" in caplog.text
        caplog.clear()
        datei.write_text("[1]", encoding="utf-8")
        assert ui.config_laden() == {}
        assert "falsches Format" in caplog.text


BILDSCHIRM = (0, 0, 1920, 1080)


@pytest.mark.parametrize(
    ("geometrie", "erwartet"),
    [
        ("1200x780+20+20", "1200x780+20+20"),
        ("1200x780+5000+20", "1200x780"),  # Zweitmonitor abgesteckt
        ("1200x780+-1150+20", "1200x780"),  # nur noch 50 px links sichtbar
        ("1200x780+-1100+20", "1200x780+-1100+20"),
        ("1200x780+1820+20", "1200x780+1820+20"),
        ("1200x780+1821+20", "1200x780"),
        ("1200x780+20+-1", "1200x780"),
        ("1200x780+20+0", "1200x780+20+0"),  # Titelleiste oben außerhalb
        ("1200x780+20+1040", "1200x780+20+1040"),
        ("1200x780+20+1041", "1200x780"),
        ("5000x3000+0+0", "1920x1080+0+0"),
        ("riesig", None),
        (5, None),
        (None, None),
    ],
)
def test_geometrie_pruefen(ui_modul, geometrie, erwartet):
    assert ui_modul.geometrie_pruefen(geometrie, BILDSCHIRM) == erwartet


def test_geometrie_auf_linkem_zweitmonitor(ui_modul):
    links = (-1920, 0, 3840, 1080)
    assert ui_modul.geometrie_pruefen("800x600+-1500+100", links) == "800x600+-1500+100"


# ----------------------------------------------------------------- Vorschau (Etappe 3b)


def test_rechnen_liefert_raster_und_haeufigkeit_ohne_automatik(ui_modul):
    e = pk.Einstellungen(block=10)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(_zellbild(), e))
    assert ergebnis.erkannt is None
    assert (ergebnis.raster.spalten, ergebnis.raster.zeilen) == (4, 4)
    assert sum(n for _f, n in ergebnis.haeufigkeit) == 16


def test_rechnen_liefert_bei_automatik_das_erkannte_raster(ui_modul):
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(_zellbild(), pk.Einstellungen(automatisch=True)))
    assert ergebnis.raster is ergebnis.erkannt


def test_farb_haeufigkeit_sortiert_und_ignoriert_durchsichtiges(ui_modul):
    bild = np.zeros((2, 4, 4), np.uint8)
    bild[0] = [rgba(9, 9, 9), rgba(1, 2, 3), rgba(1, 2, 3), rgba(200, 0, 0)]
    bild[1] = [rgba(1, 2, 3), rgba(9, 9, 9), rgba(7, 7, 7, alpha=0), rgba(0, 0, 255, alpha=1)]
    assert ui_modul.farb_haeufigkeit(bild) == [
        ((1, 2, 3), 3),
        ((9, 9, 9), 2),
        ((0, 0, 255), 1),
        ((200, 0, 0), 1),
    ]


def test_farb_haeufigkeit_eines_leeren_bildes(ui_modul):
    assert ui_modul.farb_haeufigkeit(np.zeros((3, 3, 4), np.uint8)) == []


def test_hex_farbe(ui_modul):
    assert ui_modul.hex_farbe((255, 10, 0)) == "#ff0a00"


@pytest.mark.parametrize(
    ("anzahl", "gesamt", "sprache", "erwartet"),
    [(1, 3, "de", "33,3"), (1, 3, "en", "33.3"), (2, 2, "de", "100,0"), (0, 0, "de", "0,0")],
)
def test_anteil_text(ui_modul, anzahl, gesamt, sprache, erwartet):
    assert ui_modul.anteil_text(anzahl, gesamt, sprache) == erwartet


@pytest.mark.parametrize(
    ("x", "y", "erwartet"),
    [
        (10, 20, (0, 0)),
        (17.9, 27.9, (0, 0)),
        (18, 28, (1, 1)),
        (9.9, 20, None),
        (10, 19.9, None),
        (33.9, 20, (2, 0)),
        (34, 20, None),
        (10, 36, None),
    ],
)
def test_pixel_unter(ui_modul, x, y, erwartet):
    # Ursprung (10, 20), Faktor 8, Bild 3 × 2 Pixel: reicht bis x 34, y 36.
    assert ui_modul.pixel_unter(x, y, (10, 20), 8, 3, 2) == erwartet


def test_linien_skaliert_und_verschiebt(ui_modul):
    assert ui_modul.linien([0, 5, 10], 2.5, 3) == [3, 16, 28]


# Bildschirm 0..1000 × 0..800; Element bei (100, 100), 80 × 20; Tipp 200 × 50, Abstand 6.
@pytest.mark.parametrize(
    ("anker", "erwartet"),
    [
        ((100, 100, 80, 20), (100, 126)),  # unter dem Element
        ((100, 760, 80, 20), (100, 704)),  # unten kein Platz: darüber
        ((900, 100, 80, 20), (800, 126)),  # rechts abgeschnitten: nach links geschoben
        ((-50, 100, 80, 20), (0, 126)),  # links über den Rand: an den Rand
        ((100, 20, 80, 760), (100, 0)),  # weder darunter noch darüber Platz: oben am Rand
    ],
)
def test_tipp_lage_bleibt_auf_dem_bildschirm(ui_modul, anker, erwartet):
    assert ui_modul.tipp_lage(anker, (200, 50), (0, 0, 1000, 800), 6) == erwartet


def test_tipp_lage_mit_bildschirm_links_vom_hauptschirm(ui_modul):
    # Zweiter Monitor links: der virtuelle Bildschirm beginnt bei negativen Koordinaten.
    assert ui_modul.tipp_lage((-1900, 100, 80, 20), (200, 50), (-1920, 0, 3840, 1080), 6) == (
        -1900,
        126,
    )


def test_jeder_tipp_ist_ein_satz_in_beiden_sprachen(ui_modul):
    tipps = {k: v for k, v in ui_modul.TEXTE.items() if k.startswith("tipp_")}
    assert len(tipps) > 30
    for schluessel, (deutsch, englisch) in tipps.items():
        for inhalt in (deutsch, englisch):
            assert inhalt.strip().endswith((".", ")")), schluessel


# ----------------------------------------------------------------- Pipetten-Zeiger


def _cur_eintraege(daten):
    _reserviert, typ, anzahl = struct.unpack_from("<HHH", daten, 0)
    return typ, [struct.unpack_from("<BBBBHHII", daten, 6 + 16 * i) for i in range(anzahl)]


def test_pipetten_zeiger_ist_eine_cur_datei_mit_messpunkt_an_der_spitze(ui_modul):
    daten = ui_modul.pipette_cur()
    typ, eintraege = _cur_eintraege(daten)
    assert typ == 2  # 1 wäre ein Symbol, kein Zeiger
    groessen = ui_modul.PIPETTE_GROESSEN
    assert [e[0] for e in eintraege] == list(groessen)
    for (w, h, _f, _r, hx, hy, laenge, versatz), groesse in zip(eintraege, groessen, strict=True):
        assert w == h == groesse
        assert versatz + laenge <= len(daten)
        bild = np.asarray(ui_modul.pipette_bild(groesse))
        # Gemessen wird an der Spitze: Dort ist die Pipette deckend, oben links frei.
        assert bild[hy, hx, 3] > 128
        assert hx < groesse // 4 and hy > groesse * 3 // 4
        assert bild[0, 0, 3] == 0
        # Schwarz mit weißem Saum: auf hellen wie dunklen Bildern zu sehen.
        deckend = bild[bild[..., 3] == 255, :3]
        assert (deckend.max(axis=1) < 40).any() and (deckend.min(axis=1) > 215).any()
        # Der Saum liegt außen: Was an Durchsichtiges grenzt, ist hell.
        frei = np.pad(bild[..., 3] == 0, 1, constant_values=True)
        am_rand = (bild[..., 3] > 0) & (
            frei[:-2, 1:-1] | frei[2:, 1:-1] | frei[1:-1, :-2] | frei[1:-1, 2:]
        )
        assert bild[am_rand, :3].mean() > 200


def test_pipetten_zeiger_liest_sich_zurueck_wie_gezeichnet(ui_modul):
    from PIL import Image

    daten = ui_modul.pipette_cur()
    _typ, eintraege = _cur_eintraege(daten)
    w, h, *_rest, versatz = eintraege[-1]
    soll = np.asarray(ui_modul.pipette_bild(w)).astype(int)
    sichtbar = soll[..., 3] > 0
    # Pillow liest Farben samt Byte- und Zeilenfolge, den Alphakanal aber nicht ...
    gelesen = Image.open(io.BytesIO(daten))
    assert gelesen.format == "CUR" and gelesen.size == (w, h)
    farben = np.asarray(gelesen.convert("RGB")).astype(int)
    assert np.array_equal(farben[sichtbar], soll[sichtbar, :3])
    # ... den holen wir selbst aus den BGRA-Zeilen (unten zuerst).
    roh = np.frombuffer(daten, np.uint8, w * h * 4, versatz + 40).reshape(h, w, 4)
    assert np.array_equal(roh[::-1, :, 3], soll[..., 3])


def test_pipetten_zeiger_maske_deckt_genau_das_durchsichtige(ui_modul):
    daten = ui_modul.pipette_cur()
    _typ, eintraege = _cur_eintraege(daten)
    w, h, *_rest, versatz = eintraege[0]
    maske_start = versatz + 40 + w * h * 4
    zeile = (w + 31) // 32 * 4
    maske = np.frombuffer(daten, np.uint8, zeile * h, maske_start).reshape(h, zeile)
    bits = np.unpackbits(maske, axis=1)[:, :w][::-1].astype(bool)
    alpha = np.asarray(ui_modul.pipette_bild(w))[..., 3]
    assert np.array_equal(bits, alpha == 0)


def test_pipetten_zeiger_datei_wird_einmal_und_heil_geschrieben(ui_modul, tmp_path):
    datei = ui_modul.pipette_zeiger_datei(tmp_path)
    assert datei.suffix == ".cur" and datei.read_bytes() == ui_modul.pipette_cur()
    zeit = datei.stat().st_mtime_ns
    assert ui_modul.pipette_zeiger_datei(tmp_path) == datei
    assert datei.stat().st_mtime_ns == zeit
    datei.write_bytes(b"kaputt")
    ui_modul.pipette_zeiger_datei(tmp_path)
    assert datei.read_bytes() == ui_modul.pipette_cur()


# ----------------------------------------------------------------- Einstellungs-Verlauf


def _stand(ui_modul, palette=None, **werte):
    return ui_modul.Stand({"helligkeit": 100, "skalieren": "4", **werte}, palette)


def test_stand_vergleicht_werte_und_dieselbe_palette(ui_modul):
    palette = object()
    a = _stand(ui_modul, palette)
    assert a.gleich(_stand(ui_modul, palette))
    assert not a.gleich(_stand(ui_modul, object()))  # gleiche Farben, andere Datei
    assert not a.gleich(_stand(ui_modul, palette, helligkeit=101))
    assert not a.gleich(_stand(ui_modul, palette, skalieren="8"))
    assert a.gleich(_stand(ui_modul, palette, skalieren="8"), ohne=("skalieren",))
    assert not a.gleich(ui_modul.Stand({"helligkeit": 100}, palette))  # Feld fehlt


def test_verlauf_geht_zurueck_und_vor_und_bleibt_an_den_enden(ui_modul):
    v = ui_modul.Verlauf(_stand(ui_modul))
    assert not v.kann_zurueck() and not v.kann_vor()
    assert v.zurueck() is None and v.vor() is None
    assert not v.merken(_stand(ui_modul))  # unverändert: kein Schritt
    assert v.merken(_stand(ui_modul, helligkeit=110))
    assert v.merken(_stand(ui_modul, helligkeit=120))
    assert v.zurueck().werte["helligkeit"] == 110
    assert v.zurueck().werte["helligkeit"] == 100
    assert v.zurueck() is None
    assert v.vor().werte["helligkeit"] == 110
    assert v.kann_vor()


def test_neuer_schritt_verwirft_das_wiederholbare(ui_modul):
    v = ui_modul.Verlauf(_stand(ui_modul))
    v.merken(_stand(ui_modul, helligkeit=110))
    v.merken(_stand(ui_modul, helligkeit=120))
    v.zurueck()
    assert v.merken(_stand(ui_modul, helligkeit=50))
    assert not v.kann_vor()
    assert [s.werte["helligkeit"] for s in v.staende] == [100, 110, 50]


def test_verlauf_haelt_hoechstens_die_grenze_und_vergisst_die_aeltesten(ui_modul):
    v = ui_modul.Verlauf(_stand(ui_modul, helligkeit=0), groesse=3)
    for wert in range(1, 6):
        v.merken(_stand(ui_modul, helligkeit=wert))
    assert [s.werte["helligkeit"] for s in v.staende] == [3, 4, 5]
    assert v.aktuell.werte["helligkeit"] == 5
    assert ui_modul.Verlauf(_stand(ui_modul)).groesse == ui_modul.VERLAUF_MAX == 200


def test_einstellungen_aus_grenzen_und_abgeschaltetes(ui_modul):
    hoch = ui_modul.PROZENT_MAX
    e = ui_modul.einstellungen_aus(
        _werte(ui_modul, helligkeit=0, kontrast=hoch, transparenz_an=True, transparenz=255), None
    )
    assert e.helligkeit == 0 and e.kontrast == hoch / 100 and e.transparenz_schwelle == 255
    e = ui_modul.einstellungen_aus(_werte(ui_modul, transparenz_an=True, transparenz=1), None)
    assert e.transparenz_schwelle == 1
    # Abgeschaltet wird nicht geprüft – auch nicht die Umrissfarbe.
    e = ui_modul.einstellungen_aus(
        _werte(ui_modul, transparenz_an=False, transparenz=None, umriss_farbe=None), None
    )
    assert e.transparenz_schwelle is None


@pytest.mark.parametrize("verfahren", ["bayer2", "bayer4", "bayer8", "floyd-steinberg", "atkinson"])
def test_einstellungen_aus_dithering(ui_modul, verfahren):
    e = ui_modul.einstellungen_aus(_werte(ui_modul, dithering=verfahren, dither_staerke=35), None)
    assert (e.dithering, e.dither_staerke) == (verfahren, 0.35)
    for grenze in (0, 100):
        e = ui_modul.einstellungen_aus(
            _werte(ui_modul, dithering=verfahren, dither_staerke=grenze), None
        )
        assert e.dither_staerke == grenze / 100


def test_dithering_vorgabe_aus_und_staerke_dann_ungeprueft(ui_modul):
    e = ui_modul.einstellungen_aus(_werte(ui_modul), None)
    assert (e.dithering, e.dither_staerke) == ("aus", 1.0)
    e = ui_modul.einstellungen_aus(_werte(ui_modul, dither_staerke=None), None)
    assert e.dithering == "aus"
    assert ui_modul.werte_bereinigen({"dithering": "atkinson", "dither_staerke": 0}) == {
        **ui_modul.VORGABEN,
        "dithering": "atkinson",
        "dither_staerke": 0,
    }


# ----------------------------------------------------------------- Systemprofile


def test_werte_bereinigen_mit_profil(ui_modul):
    roh = {"profil": "cga", "profil_modus": 7, "raster_modus": "einpassen", "bildschirm": True}
    werte = ui_modul.werte_bereinigen(roh)
    assert {k: werte[k] for k in roh} == roh


@pytest.mark.parametrize(
    ("name", "wert"),
    [
        ("profil", None),
        ("profil", 3),
        ("profil_modus", 0),
        ("profil_modus", pk.MAX_PROFIL_MODI + 1),
        ("profil_modus", "1"),
        ("profil_modus", True),
        ("bildschirm", 1),
    ],
)
def test_werte_bereinigen_ersetzt_ungueltiges_profil(ui_modul, name, wert):
    assert ui_modul.werte_bereinigen({name: wert})[name] == ui_modul.VORGABEN[name]


def test_einstellungen_aus_mit_profil(ui_modul):
    werte = _werte(
        ui_modul, profil="cga", profil_modus=4, raster_modus="einpassen", farben_modus="palette"
    )
    e = ui_modul.einstellungen_aus(werte, None, pk.EINGEBAUTE_PROFILE)
    assert e.modus is pk.profil_finden("cga:4")[1]
    # Ohne Rasterangabe passt der Kern ins Profil ein; die Farbwahl der Karte zählt nicht.
    assert (e.ziel_breite, e.ziel_hoehe, e.block, e.automatisch) == (None, None, None, False)
    assert e.palette is None


def test_einstellungen_aus_mit_abgeleitetem_modus(ui_modul):
    werte = _werte(ui_modul, profil="amiga-ocs", profil_modus=5, raster_modus="einpassen")
    e = ui_modul.einstellungen_aus(werte, None, pk.EINGEBAUTE_PROFILE)
    assert e.modus is pk.profil_finden("amiga-ocs:5")[1]
    assert len(e.modus.ableitungen) == 1


def test_einstellungen_aus_profil_mit_raster(ui_modul):
    werte = _werte(ui_modul, profil="ega", profil_modus=3, raster_modus="breite", breite="100")
    e = ui_modul.einstellungen_aus(werte, None, pk.EINGEBAUTE_PROFILE)
    assert (e.modus.breite, e.modus.hoehe, e.ziel_breite) == (640, 350, 100)


@pytest.mark.parametrize(
    ("aenderungen", "deutsch", "englisch"),
    [
        ({"profil": "zx81"}, "Systemprofil „zx81“ gibt es nicht", "System profile “zx81” does not"),
        ({"profil": "cga", "profil_modus": 8}, "Modus: bitte eine ganze Zahl von 1 bis 7", "Mode:"),
        ({"profil": "cga", "profil_modus": None}, "Modus: bitte", "Mode: please"),
        ({"raster_modus": "einpassen"}, "Einpassen: bitte erst ein", "Fit: please choose"),
        ({"profil": None}, "Eine Einstellung ließ sich nicht", "A setting could not"),
    ],
)
def test_einstellungen_aus_meldet_profilfehler(ui_modul, aenderungen, deutsch, englisch):
    with pytest.raises(pk.PixelkornFehler) as info:
        ui_modul.einstellungen_aus(_werte(ui_modul, **aenderungen), None, pk.EINGEBAUTE_PROFILE)
    assert info.value.text("de").startswith(deutsch)
    assert info.value.text("en").startswith(englisch)


def _profil_datei(pfad, **mehr):
    inhalt = {
        "format": 1,
        "name": "Eigen",
        "modi": [{"breite": 16, "hoehe": 16, "palette": ["#000000", "#ffffff"]}],
    }
    inhalt.update(mehr)
    pfad.write_text(json.dumps(inhalt), encoding="utf-8")
    return pfad


def test_profile_sammeln_ohne_ordner(ui_modul, tmp_path):
    profile, fehler = ui_modul.profile_sammeln(tmp_path / "fehlt")
    assert profile == list(pk.EINGEBAUTE_PROFILE) and fehler == []


def test_profile_sammeln_meldet_kaputte_und_doppelte(ui_modul, tmp_path, caplog):
    # Großbuchstaben zuerst wäre die reine Zeichenfolge: sortiert wird ohne Groß/klein.
    _profil_datei(tmp_path / "Zwei.json", name="Zwei")
    _profil_datei(tmp_path / "eins.json")
    _profil_datei(tmp_path / "cga.json")
    (tmp_path / "kaputt.json").write_text("{", encoding="utf-8")
    (tmp_path / "notiz.txt").write_text("kein Profil", encoding="utf-8")
    (tmp_path / "ordner.json").mkdir()
    with caplog.at_level(logging.ERROR):
        profile, fehler = ui_modul.profile_sammeln(tmp_path)
    eigene = profile[len(pk.EINGEBAUTE_PROFILE) :]
    assert [p.kennung for p in eigene] == ["eins", "zwei"]
    texte = [f.text("de") for f in fehler]
    assert len(texte) == 2
    assert texte[0].startswith("Profil cga.json: Den Namen „cga“ hat schon")
    assert "kaputt.json" in texte[1]
    assert "cga.json" in caplog.text and "kaputt.json" in caplog.text


def test_profile_sammeln_gleiche_kennung_unter_eigenen(ui_modul, tmp_path, monkeypatch):
    # Unter Windows können zwei Dateien nicht nur in Groß/klein abweichen; die Kennung
    # aus dem Dateinamen wird deshalb hier vorgegeben.
    echt = pk.profil_laden
    monkeypatch.setattr(
        pk, "profil_laden", lambda pfad: dataclasses.replace(echt(pfad), kennung="gleich")
    )
    _profil_datei(tmp_path / "a.json")
    _profil_datei(tmp_path / "b.json")
    profile, fehler = ui_modul.profile_sammeln(tmp_path)
    assert [p.kennung for p in profile[len(pk.EINGEBAUTE_PROFILE) :]] == ["gleich"]
    assert len(fehler) == 1 and "b.json" in fehler[0].text("de")


def test_profile_sammeln_begrenzt_die_zahl(ui_modul, tmp_path, monkeypatch):
    monkeypatch.setattr(ui_modul, "MAX_EIGENE_PROFILE", 2)
    for name in "abc":
        _profil_datei(tmp_path / f"{name}.json")
    profile, fehler = ui_modul.profile_sammeln(tmp_path)
    assert [p.kennung for p in profile[len(pk.EINGEBAUTE_PROFILE) :]] == ["a", "b"]
    assert [f.text("en") for f in fehler] == [
        "The “profile” folder holds more than 2 profiles; the rest are missing from the list."
    ]


def test_rechnen_merkt_die_pixelform(ui_modul):
    e = pk.Einstellungen(ziel_breite=8, modus=pk.profil_finden("cga:4")[1])
    bild = np.full((16, 16, 4), 255, np.uint8)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(bild, e))
    assert ergebnis.pixelform == (5, 6)
    ohne = ui_modul.rechnen(ui_modul.Auftrag(bild, pk.Einstellungen(ziel_breite=8)))
    assert ohne.pixelform is None


def test_rechnen_merkt_die_zellregel(ui_modul):
    modus = pk.profil_finden("c64:2")[1]
    bild = np.full((16, 16, 4), 255, np.uint8)
    ergebnis = ui_modul.rechnen(
        ui_modul.Auftrag(bild, pk.Einstellungen(ziel_breite=8, modus=modus))
    )
    assert ergebnis.zellen == pk.Zellen(4, 8, 4, gemeinsam=1)
    ohne = pk.Einstellungen(ziel_breite=8, modus=pk.profil_finden("cga:4")[1])
    assert ui_modul.rechnen(ui_modul.Auftrag(bild, ohne)).zellen is None
    frei = ui_modul.rechnen(ui_modul.Auftrag(bild, pk.Einstellungen(ziel_breite=8)))
    assert frei.zellen is None


def test_rechnen_merkt_die_kachelregel(ui_modul):
    modus = pk.profil_finden("nes:1")[1]
    bild = np.full((64, 64, 4), 255, np.uint8)
    ergebnis = ui_modul.rechnen(
        ui_modul.Auftrag(bild, pk.Einstellungen(ziel_breite=32, modus=modus))
    )
    assert ergebnis.zellen == pk.Kacheln(16, 16, 4, 4, 1)


@pytest.mark.parametrize(
    ("sprache", "zeile"),
    [
        ("de", "Kacheln 16 × 16, 4 Unterpaletten mit je 4 Farben, davon 1 für alle gemeinsam"),
        ("en", "tiles 16 × 16, 4 subpalettes of 4 colours each, 1 of them shared by all"),
    ],
)
def test_profiltext_nennt_die_kachelregel(ui_modul, sprache, zeile):
    app = SimpleNamespace(sprache=sprache)
    app.t = lambda schluessel, **werte: ui_modul.text(sprache, schluessel, **werte)
    profil, modus = pk.profil_finden("nes:1")
    assert zeile in ui_modul.App._profil_text(app, profil, modus)
    cga, cga_modus = pk.profil_finden("cga:4")
    assert "16 ×" not in ui_modul.App._profil_text(app, cga, cga_modus).splitlines()[1]


def test_kachelgitter_ab_vier_bildschirmpixeln(ui_modul):
    app = SimpleNamespace(
        _lage={"faktor": 1}, ergebnis=SimpleNamespace(zellen=pk.Kacheln(8, 8, 2, 16))
    )
    assert ui_modul.App._zellgitter_sichtbar(app) is True
    app.ergebnis.zellen = pk.Kacheln(2, 8, 2, 16)
    assert ui_modul.App._zellgitter_sichtbar(app) is False


@pytest.mark.parametrize(
    ("zellen", "faktor", "sichtbar"),
    [
        ((4, 8), 1, True),
        ((3, 8), 1, False),
        ((8, 3), 1, False),
        ((1, 1), 4, True),
        ((2, 2), 1, False),
    ],
)
def test_zellgitter_ab_vier_bildschirmpixeln(ui_modul, zellen, faktor, sichtbar):
    ergebnis = SimpleNamespace(zellen=pk.Zellen(*zellen, 2))
    app = SimpleNamespace(_lage={"faktor": faktor}, ergebnis=ergebnis)
    assert ui_modul.App._zellgitter_sichtbar(app) is sichtbar
    assert (
        ui_modul.App._zellgitter_sichtbar(SimpleNamespace(_lage=None, ergebnis=ergebnis)) is False
    )
    ohne = SimpleNamespace(_lage={"faktor": 8}, ergebnis=SimpleNamespace(zellen=None))
    assert ui_modul.App._zellgitter_sichtbar(ohne) is False


def test_profil_mit_auto_rechnet_hoechstens_den_modus(ui_modul):
    werte = _werte(ui_modul, profil="cga", profil_modus=1, raster_modus="auto")
    e = ui_modul.einstellungen_aus(werte, None, pk.EINGEBAUTE_PROFILE)
    assert e.automatisch and e.modus is not None
    # Ein erkanntes Raster größer als der Modus wird gemeldet, nicht still beschnitten.
    # Zufällige 3-px-Blöcke: deutlich erkennbar 400 × 300 Zellen.
    zellen = np.random.default_rng(5).integers(0, 256, (300, 400, 4), dtype=np.uint8)
    zellen[..., 3] = 255
    bild = np.repeat(np.repeat(zellen, 3, axis=0), 3, axis=1)
    with pytest.raises(pk.PixelkornFehler) as info:
        ui_modul.rechnen(ui_modul.Auftrag(bild, e))
    assert "der Modus zeigt höchstens 320 × 200" in info.value.text("de")


def test_profile_sammeln_ordner_ist_eine_datei(ui_modul, tmp_path, caplog):
    datei = tmp_path / "profile"
    datei.write_text("kein Ordner", encoding="utf-8")
    with caplog.at_level(logging.ERROR):
        profile, fehler = ui_modul.profile_sammeln(datei)
    assert profile == list(pk.EINGEBAUTE_PROFILE)
    assert len(fehler) == 1 and "Profilordner" in caplog.text
    assert fehler[0].text("de").startswith("Der Ordner „profile“ für eigene Profile ließ")
    assert fehler[0].text("en").startswith("The folder “profile” for custom profiles")


def test_profile_sammeln_nimmt_json_in_jeder_schreibweise(ui_modul, tmp_path):
    _profil_datei(tmp_path / "Gross.JSON")
    profile, fehler = ui_modul.profile_sammeln(tmp_path)
    assert [p.kennung for p in profile[len(pk.EINGEBAUTE_PROFILE) :]] == ["gross"]
    assert fehler == []


def test_config_tief_verschachtelt_oder_riesig(ui, caplog, monkeypatch):
    datei = ui.app_ordner() / ui.CONFIG_NAME
    datei.write_text("[" * 200_000, encoding="utf-8")
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        assert ui.config_laden() == {}
    assert "Einstellungen nicht lesbar" in caplog.text
    caplog.clear()
    monkeypatch.setattr(ui, "MAX_CONFIG", 10)
    datei.write_text('{"sprache": "en"}', encoding="utf-8")
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        assert ui.config_laden() == {}
    assert "größer als 10 Bytes" in caplog.text
    monkeypatch.setattr(ui, "MAX_CONFIG", 17)
    assert ui.config_laden() == {"sprache": "en"}


@pytest.mark.parametrize(
    "wert",
    ["x" * 256, "cga\n", "a\x00b", "\x7f", "a\x85b", "a\u2028b", "a\u2029b", "a\u202eb", "\ud800"],
)
def test_werte_bereinigen_verwirft_seltsame_profilnamen(ui_modul, wert):
    assert ui_modul.werte_bereinigen({"profil": wert})["profil"] == ""


def test_werte_bereinigen_laesst_lange_dateinamen(ui_modul):
    assert ui_modul.werte_bereinigen({"profil": "ä" * 255})["profil"] == "ä" * 255


def test_profile_sammeln_liest_den_ordner_nur_begrenzt(ui_modul, tmp_path, monkeypatch):
    monkeypatch.setattr(ui_modul, "MAX_ORDNER_EINTRAEGE", 3)
    for name in "abcd":
        (tmp_path / f"{name}.txt").write_text("", encoding="utf-8")
    _profile, fehler = ui_modul.profile_sammeln(tmp_path)
    assert [f.text("de") for f in fehler] == [
        "Im Ordner „profile“ liegen mehr als 3 Einträge; gelesen wurden nur 3."
    ]
    (tmp_path / "d.txt").unlink()
    assert ui_modul.profile_sammeln(tmp_path)[1] == []


def test_profile_sammeln_nennt_versteckte_txt_endung(ui_modul, tmp_path):
    for name in ("mein", "b", "C", "d"):
        _profil_datei(tmp_path / f"{name}.json.txt")
    (tmp_path / "A.JSON.TXT").write_text("", encoding="utf-8")
    (tmp_path / "notiz.txt").write_text("", encoding="utf-8")
    (tmp_path / "alt.json.bak").write_text("", encoding="utf-8")
    profile, fehler = ui_modul.profile_sammeln(tmp_path)
    assert profile == list(pk.EINGEBAUTE_PROFILE)
    assert [f.text("en") for f in fehler] == [
        "Profiles must end in .json, please rename: A.JSON.TXT, b.json.txt, C.json.txt …"
    ]
    for name in ("mein", "A"):
        next(tmp_path.glob(f"{name}.*")).unlink()
    assert [f.text("de") for f in ui_modul.profile_sammeln(tmp_path)[1]] == [
        "Profile müssen auf .json enden, bitte umbenennen: b.json.txt, C.json.txt, d.json.txt"
    ]


def test_profile_sammeln_zeigt_dateinamen_ohne_steuerzeichen(ui_modul, tmp_path):
    (tmp_path / "x\u202etxt.json").write_text("[", encoding="utf-8")
    _profil_datei(tmp_path / "ok\u2028.json.txt")
    _profile, fehler = ui_modul.profile_sammeln(tmp_path)
    texte = [f.text("de") for f in fehler]
    assert texte[0].endswith("ok?.json.txt")
    assert texte[1].startswith("Profil x?txt.json: kein gültiges JSON")


def test_profile_sammeln_kennungsmeldung_ohne_steuerzeichen(ui_modul, tmp_path, monkeypatch):
    echt = pk.profil_laden
    monkeypatch.setattr(
        # Die Datei b\u2028.json selbst lehnte profil_laden ab; geprüft wird nur die Meldung.
        pk,
        "profil_laden",
        lambda pfad: dataclasses.replace(echt(tmp_path / "a.json"), kennung="gl\u202eeich"),
    )
    _profil_datei(tmp_path / "a.json")
    _profil_datei(tmp_path / "b\u2028.json")
    _profile, fehler = ui_modul.profile_sammeln(tmp_path)
    for sprache in ("de", "en"):
        meldung = fehler[0].text(sprache)
        assert "b?.json" in meldung and "gl?eich" in meldung and not pk.hat_steuerzeichen(meldung)


def test_profile_sammeln_ordnermeldung_ohne_steuerzeichen(ui_modul, tmp_path):
    datei = tmp_path / "pro\u202efile"
    datei.write_text("kein Ordner", encoding="utf-8")
    _profile, fehler = ui_modul.profile_sammeln(datei)
    for sprache in ("de", "en"):
        meldung = fehler[0].text(sprache)
        # Den Grund (OSError) maskiert Python selbst; den Ordnernamen ersetzt lesbar().
        assert "pro?file" in meldung and not pk.hat_steuerzeichen(meldung)


def test_ordner_voll_laedt_trotzdem_die_gelesenen_profile(ui_modul, tmp_path, monkeypatch):
    monkeypatch.setattr(ui_modul, "MAX_ORDNER_EINTRAEGE", 3)
    for name in "ab":
        _profil_datei(tmp_path / f"{name}.json")
    for name in "xyz":
        (tmp_path / f"{name}.txt").write_text("", encoding="utf-8")
    profile, fehler = ui_modul.profile_sammeln(tmp_path)
    eigene = len(profile) - len(pk.EINGEBAUTE_PROFILE)
    assert 0 <= eigene <= 2 and len(fehler) == 1
    assert "mehr als 3 Einträge" in fehler[0].text("de")


@pytest.mark.parametrize(
    "inhalt",
    ["[" * 100_000 + "]" * 100_000, b"\xff\xfe{}"],
    ids=["tief_aber_gueltig", "kein_utf8"],
)
def test_config_tief_oder_falsch_kodiert(ui, caplog, inhalt):
    datei = ui.app_ordner() / ui.CONFIG_NAME
    if isinstance(inhalt, bytes):
        datei.write_bytes(inhalt)
    else:
        datei.write_text(inhalt, encoding="utf-8")
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        assert ui.config_laden() == {}
    assert "Einstellungen nicht lesbar" in caplog.text


@pytest.mark.parametrize(
    ("wert", "sprache", "erwartet"),
    [
        (21.0, "de", "21,0 : 1"),
        (4.478, "de", "4,4 : 1"),
        (4.478, "en", "4.4 : 1"),
        (2.96, "de", "2,9 : 1"),
        (3.0, "de", "3,0 : 1"),
        (1.0, "en", "1.0 : 1"),
    ],
)
def test_kontrast_text_rundet_ab(ui_modul, wert, sprache, erwartet):
    assert ui_modul.kontrast_text(wert, sprache) == erwartet


def test_kontrast_schwach_unter_drei(ui_modul):
    assert ui_modul.kontrast_schwach(2.999)
    assert not ui_modul.kontrast_schwach(3.0)


# Original 32 × 32 Leinwandpixel ab (10, 20): vier Ergebnispixel zu je 8 px.
_ORIGINAL = (10, 20, 4, 4)


@pytest.mark.parametrize(
    ("a", "b", "groesse", "erwartet"),
    [
        ((10, 20), (26, 36), (32, 32), (0, 0, 16, 16)),
        ((26, 36), (10, 20), (32, 32), (0, 0, 16, 16)),  # andersherum gezogen
        ((12.5, 22), (25.2, 30), (32, 32), (2, 2, 14, 8)),  # angeschnittene zählen mit
        ((0, 0), (100, 100), (32, 32), (0, 0, 32, 32)),  # auf das Bild begrenzt
        ((26, 36), (30, 40), (64, 64), (32, 32, 8, 8)),  # Vorlage doppelt so groß
        ((0, 0), (9, 19), (32, 32), None),  # ganz daneben
        ((20, 20), (20, 40), (32, 32), None),  # keine Breite
    ],
)
def test_zuschnitt_rechteck(ui_modul, a, b, groesse, erwartet):
    assert ui_modul.zuschnitt_rechteck(a, b, _ORIGINAL, 8, groesse) == erwartet


def test_zuschnitt_verketten(ui_modul):
    assert ui_modul.zuschnitt_verketten(None, (1, 2, 3, 4)) == (1, 2, 3, 4)
    assert ui_modul.zuschnitt_verketten((10, 20, 50, 50), (1, 2, 3, 4)) == (11, 22, 3, 4)


def test_stand_vergleicht_den_zuschnitt(ui_modul):
    a = ui_modul.Stand({"helligkeit": 100}, None, (0, 0, 4, 4))
    assert a.gleich(ui_modul.Stand({"helligkeit": 100}, None, (0, 0, 4, 4)))
    assert not a.gleich(ui_modul.Stand({"helligkeit": 100}, None))
    assert not a.gleich(ui_modul.Stand({"helligkeit": 100}, None, (0, 0, 4, 5)))


def test_profil_reihe_eigene_zuerst_dann_alphabetisch(ui_modul):
    eigen = [
        pk.Profil(k, n, n, "", "", pk.EINGEBAUTE_PROFILE[0].modi)
        for k, n in (("zx", "zx eigen"), ("abc", "Abc eigen"))
    ]
    reihe = ui_modul.profil_reihe([*pk.EINGEBAUTE_PROFILE, *eigen], "de")
    assert [p.kennung for p in reihe[:2]] == ["abc", "zx"]
    namen = [p.anzeigename("de") for p in reihe[2:]]
    assert namen == sorted(namen, key=str.casefold)
    assert len(reihe) == len(pk.EINGEBAUTE_PROFILE) + 2
    assert ui_modul.profil_listenname(reihe[0], "de") == "Abc eigen (eigen)"
    assert ui_modul.profil_listenname(reihe[0], "en") == "Abc eigen (custom)"
    assert ui_modul.profil_listenname(reihe[2], "de") == reihe[2].anzeigename("de")


def test_profil_reihe_folgt_der_sprache(ui_modul):
    for sprache in ("de", "en"):
        namen = [
            p.anzeigename(sprache) for p in ui_modul.profil_reihe(pk.EINGEBAUTE_PROFILE, sprache)
        ]
        assert namen == sorted(namen, key=str.casefold)


def test_oberflaeche_spricht_niemanden_persoenlich_an(ui_modul):
    # Wie bei Silberkorn beschreiben die Texte nur, was eine Funktion tut.
    anrede_de = re.compile(r"\b(du|dir|dich|dein\w*|Sie|Ihr\w*)\b")
    anrede_en = re.compile(r"\b(you|your\w*)\b", re.IGNORECASE)
    funde = [
        name
        for name, (de, en) in ui_modul.TEXTE.items()
        if anrede_de.search(de) or anrede_en.search(en)
    ]
    assert funde == []


# --- Hold-and-Modify ----------------------------------------------------------


def test_farbliste_zeigt_hoechstens_256_eintraege(ui_modul):
    viele = [((i % 256, i // 256, 0), 1) for i in range(300)]
    gezeigt, weitere = ui_modul.farbliste_eintraege(viele)
    assert list(gezeigt) == viele[:256] and weitere == 44
    assert ui_modul.farbliste_eintraege(viele[:256]) == (viele[:256], 0)
    assert ui_modul.text("de", "farbliste_weitere", anzahl=44) == "… und 44 weitere"
    assert ui_modul.text("en", "farbliste_weitere", anzahl=44) == "… and 44 more"


def test_rechnen_merkt_hold_and_modify(ui_modul):
    rng = np.random.default_rng(2)
    bild = np.concatenate(
        [rng.integers(0, 256, (48, 80, 3)), np.full((48, 80, 1), 255)], -1
    ).astype(np.uint8)
    modus = pk.profil_finden("amiga-ocs:7")[1]
    ham = ui_modul.rechnen(ui_modul.Auftrag(bild, pk.Einstellungen(ziel_breite=40, modus=modus)))
    assert ham.ham == 6 and ham.zellen is None
    assert len(ham.haeufigkeit) > len(ham.palette)
    frei = ui_modul.rechnen(ui_modul.Auftrag(bild, pk.Einstellungen(ziel_breite=40)))
    assert frei.ham == 0


@pytest.mark.parametrize(
    ("sprache", "ham", "erwartet"),
    [
        ("de", 6, "8 × 4 Pixel, 300 Farben aus 16 Grundfarben"),
        ("en", 8, "8 × 4 pixels, 300 colours from 16 base colours"),
        ("de", 0, "8 × 4 Pixel, 16 Farben"),
    ],
)
def test_status_nennt_farben_im_bild_und_grundfarben(ui_modul, sprache, ham, erwartet):
    ergebnis = SimpleNamespace(
        bild=np.zeros((4, 8, 4), np.uint8),
        palette=np.zeros((16, 3), np.uint8),
        haeufigkeit=tuple(((i, 0, 0), 1) for i in range(300)),
        ham=ham,
        erkannt=None,
        hinweise=(),
    )
    app = SimpleNamespace(sprache=sprache, ergebnis=ergebnis, vorlage=None)
    app.t = lambda schluessel, **werte: ui_modul.text(sprache, schluessel, **werte)
    ui_modul.App._status_fertig(app)
    assert app.status == ("fertig", erwartet)


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_status_nennt_hinweise_zum_hintergrund(ui_modul, sprache):
    ergebnis = SimpleNamespace(
        bild=np.zeros((4, 8, 4), np.uint8),
        palette=np.zeros((2, 3), np.uint8),
        haeufigkeit=(),
        ham=0,
        erkannt=None,
        hinweise=(pk.HINWEIS_ECKEN_DURCHSICHTIG,),
    )
    app = SimpleNamespace(sprache=sprache, ergebnis=ergebnis, vorlage=None)
    app.t = lambda schluessel, **werte: ui_modul.text(sprache, schluessel, **werte)
    ui_modul.App._status_fertig(app)
    text = pk.HINWEIS_ECKEN_DURCHSICHTIG[0 if sprache == "de" else 1]
    assert app.status[0] == "hinweis" and app.status[1].endswith(" · " + text)


def test_rechnen_reicht_hinweise_ins_ergebnis(ui_modul):
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[...] = (200, 0, 0, 255)
    bild[[0, 0, -1, -1], [0, -1, 0, -1], 3] = 0
    e = pk.Einstellungen(ziel_breite=8, farben=2, hintergrund_auto=True)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(bild, e))
    assert ergebnis.hinweise == (pk.HINWEIS_ECKEN_DURCHSICHTIG,)


@pytest.mark.parametrize(
    ("sprache", "zeile"),
    [
        ("de", "Hold-and-Modify (HAM8): 64 Grundfarben, sonst die Farbe links"),
        ("en", "hold-and-modify (HAM8): 64 base colours, otherwise the colour to the left"),
    ],
)
def test_profiltext_nennt_die_ham_regel(ui_modul, sprache, zeile):
    app = SimpleNamespace(sprache=sprache)
    app.t = lambda schluessel, **werte: ui_modul.text(sprache, schluessel, **werte)
    profil, modus = pk.profil_finden("amiga-aga:9")
    assert zeile in ui_modul.App._profil_text(app, profil, modus)


def test_hinweise_nennen_hold_and_modify(ui_modul):
    for sprache, wort in (("de", "Hold-and-Modify"), ("en", "hold-and-modify")):
        assert wort in ui_modul.text(sprache, "pd_abgeleitet")
        assert wort in ui_modul.text(sprache, "tipp_palette_speichern")
    for sprache, wort in (("de", "Hi-Res-Regel des Apple II"), ("en", "Apple II hi-res rule")):
        assert wort in ui_modul.text(sprache, "pd_abgeleitet")


def test_klick_unter_die_letzte_gezeigte_farbe_haelt_nichts_fest(ui_modul):
    zeile = ui_modul.FARBLISTE_ZEILE_PX
    neu_gezeichnet = []
    app = SimpleNamespace(
        ergebnis=SimpleNamespace(haeufigkeit=tuple(((i, 0, 0), 1) for i in range(300))),
        farbliste=SimpleNamespace(canvasy=lambda y: y),
        _px=lambda wert: wert,
        _festgehalten=None,
        _farbliste_zeichnen=lambda: neu_gezeichnet.append(1),
        _pipette_zeigen=lambda: None,
    )
    ui_modul.App._farbliste_klick(app, SimpleNamespace(y=255 * zeile + 1))
    assert app._festgehalten == (255, 0, 0) and neu_gezeichnet == [1]
    app._festgehalten = None
    ui_modul.App._farbliste_klick(app, SimpleNamespace(y=256 * zeile + 1))
    assert app._festgehalten is None and neu_gezeichnet == [1]


@pytest.mark.parametrize(
    ("daten", "erwartet"),
    [
        (None, {}),
        ("kaputt", {}),
        ({"scanlines": 0, "maske": "lochmaske", "leuchten": 100}, None),
        ({"scanlines": 101, "maske": "gitter", "leuchten": True}, {}),
        ({"scanlines": -1, "leuchten": "30", "maske": None}, {}),
        ({"scanlines": 70}, {"scanlines": 70}),
    ],
)
def test_crt_werte_aus_der_einstellungsdatei(ui_modul, daten, erwartet):
    erwartet = daten if erwartet is None else {**pk.CRT_VORGABEN, **erwartet}
    assert ui_modul.crt_werte_bereinigen(daten) == erwartet


def _crt_app(ui_modul, monkeypatch, tmp_path, bild, bildschirm=False, skalieren="1", ziel=""):
    app = SimpleNamespace(
        ergebnis=SimpleNamespace(bild=bild, pixelform=(5, 6)) if bild is not None else None,
        fehler=[],
        gespeichert=[],
        werte=lambda: {"skalieren": skalieren},
        vars={"bildschirm": SimpleNamespace(get=lambda: bildschirm)},
        _crt_werte=lambda: dict(pk.CRT_VORGABEN),
        _vorschlag=lambda endung: tmp_path / f"v{endung}",
        root=None,
        dialog=[],
    )
    app.fehler_zeigen = app.fehler.append
    app._speichern_im_hintergrund = lambda arbeit, stand=None: app.gespeichert.append(arbeit())

    def dialog(**_o):
        app.dialog.append(True)
        return ziel

    monkeypatch.setattr(ui_modul.filedialog, "asksaveasfilename", dialog)
    return app


def test_crt_speichern_mit_pixelform(ui_modul, monkeypatch, tmp_path):
    ziel = tmp_path / "crt.png"
    bild = flaeche(2, 3, (200, 40, 40))
    app = _crt_app(ui_modul, monkeypatch, tmp_path, bild, bildschirm=True, ziel=str(ziel))
    ui_modul.App.crt_bild_speichern(app)
    assert app.fehler == [] and app.gespeichert == [ziel]
    assert pk.bild_laden(ziel).shape[:2] == (2 * 6, 3 * 5)


@pytest.mark.parametrize(
    ("bild", "skalieren", "text"),
    [
        (None, "4", "Ergebnis"),
        (np.zeros((2, 2, 4), np.uint8), "65", "Vergrößern"),
        (np.zeros((1000, 1000, 4), np.uint8), "8", "zu groß für den CRT-Look"),
    ],
)
def test_crt_speichern_meldet_fehler_vor_dem_dialog(
    ui_modul, monkeypatch, tmp_path, bild, skalieren, text
):
    app = _crt_app(ui_modul, monkeypatch, tmp_path, bild, skalieren=skalieren, ziel="x.png")
    ui_modul.App.crt_bild_speichern(app)
    assert len(app.fehler) == 1 and text in app.fehler[0].text("de")
    assert app.dialog == [] and app.gespeichert == []


def test_crt_speichern_abgebrochen_schreibt_nichts(ui_modul, monkeypatch, tmp_path):
    app = _crt_app(ui_modul, monkeypatch, tmp_path, flaeche(2, 2, (9, 9, 9)))
    ui_modul.App.crt_bild_speichern(app)
    assert app.dialog == [True] and app.gespeichert == [] and app.fehler == []
    assert list(tmp_path.iterdir()) == []


def test_crt_vorschau_bleibt_unter_der_crt_grenze(ui_modul):
    assert ui_modul.VORSCHAU_MAX_PIXEL <= pk.CRT_MAX_PIXEL


# ----------------------------------------------------------------- Systemformat beim Speichern


def _formate(angabe):
    profil, modus = pk.profil_finden(angabe)
    return pk.systemformate(profil, modus)


@pytest.mark.parametrize(
    ("name", "typ", "erwartet"),
    [
        ("bild.png", "PCX (PC Paintbrush) – *.pcx", None),  # Endung geht vor
        ("bild.PCX", "PNG – *.png", "pcx"),
        ("bild.pcx", "PNG – *.png", "pcx"),
        ("bild", "PCX (PC Paintbrush) – *.pcx", "pcx"),
        ("bild", "PNG – *.png", None),
        ("bild.iff", "PNG – *.png", None),  # Endung eines anderen Systems
        ("bild.v2", "PCX (PC Paintbrush) – *.pcx", "pcx"),
    ],
)
def test_speicherformat(ui_modul, name, typ, erwartet):
    gewaehlt = ui_modul.speicherformat(Path(name), typ, _formate("ega"), "de")
    assert (gewaehlt.kennung if gewaehlt else None) == erwartet


@pytest.mark.parametrize(
    ("angabe", "endung"),
    [("atari-st:1", ".pi1"), ("atari-st:2", ".pi2"), ("atari-st-mono", ".pi3")],
)
def test_speicherformat_degas_je_aufloesung(ui_modul, angabe, endung):
    formate = _formate(angabe)
    typ = f"Degas (Atari ST) – *{endung}"
    assert ui_modul.speicherformat(Path("x"), typ, formate, "de").endung == endung
    assert (
        ui_modul.speicherformat(Path("x" + endung), "PNG – *.png", formate, "de").kennung == "degas"
    )


def test_speicherformat_englisch_und_degas(ui_modul):
    formate = _formate("atari-st:2")
    assert (
        ui_modul.speicherformat(Path("x"), "Degas (Atari ST) – *.pi2", formate, "en").endung
        == ".pi2"
    )
    assert ui_modul.speicherformat(Path("x.pi1"), "PNG – *.png", formate, "en") is None
    assert ui_modul.speicherformat(Path("x"), "Degas (Atari ST) – *.pi2", (), "de") is None


def test_speicherformat_mehrere_je_modus(ui_modul):
    formate = _formate("apple-ii")
    assert [f.kennung for f in formate] == ["hgr", "dos33"]
    assert ui_modul.speicherformat(Path("x.bin"), "PNG – *.png", formate, "de").kennung == "dos33"
    assert ui_modul.speicherformat(Path("x.hgr"), "PNG – *.png", formate, "de").kennung == "hgr"
    (cpc,) = _formate("cpc:1")
    assert ui_modul.speicherformat(Path("x"), cpc.dateityp("de"), (cpc,), "de") is cpc
    # Der bloße Formatname ist kein Dateityp des Dialogs.
    assert ui_modul.speicherformat(Path("x"), cpc.anzeigename("de"), (cpc,), "de") is None


def test_zu_ersetzen_nennt_alle_vorhandenen_dateien(ui_modul, tmp_path):
    (cpc,) = _formate("cpc:1")
    scr, pal = tmp_path / "x.scr", tmp_path / "x.pal"
    assert ui_modul.zu_ersetzen(scr, cpc) == []
    pal.write_bytes(b"alt")
    assert ui_modul.zu_ersetzen(scr, cpc) == [pal]
    scr.write_bytes(b"alt")
    assert ui_modul.zu_ersetzen(scr, cpc) == [scr, pal]
    (hgr, _dos33) = _formate("apple-ii")
    assert ui_modul.zu_ersetzen(tmp_path / "y.hgr", hgr) == []
    # PNG: nur die Datei selbst.
    png = tmp_path / "z.png"
    assert ui_modul.zu_ersetzen(png, None) == []
    png.write_bytes(b"alt")
    assert ui_modul.zu_ersetzen(png, None) == [png]
    # Ein Punkt im Namen: Die Begleitdatei ersetzt nur die letzte Endung.
    (tmp_path / "v1.2.pal").write_bytes(b"alt")
    (tmp_path / "v1.pal").write_bytes(b"fremd")
    assert ui_modul.zu_ersetzen(tmp_path / "v1.2.scr", cpc) == [tmp_path / "v1.2.pal"]


def test_dateityp_nennt_format_system_und_endungen():
    namen = {}
    for angabe in (
        "amiga-ocs",
        "ega",
        "atari-st:1",
        "mac",
        "c64:2",
        "c64:3",
        "tms9918a:1",
        "apple-ii",
        "cpc:1",
        "bbc:1",
    ):
        for f in _formate(angabe):
            namen[f.kennung] = (f.dateityp("de"), f.dateityp("en"))
    assert namen["cpc"][0] == "OCP Art Studio (Amstrad CPC) – *.scr + *.pal"
    assert namen["hgr"] == ("Hi-Res roh (Apple II) – *.hgr", "Hi-res raw (Apple II) – *.hgr")
    assert namen["dos33"][0] == "Hi-Res mit DOS-3.3-Kopf (Apple II) – *.bin"
    for de, en in namen.values():
        for name in (de, en):
            # Muster: Format (System) – *.endung
            assert re.fullmatch(r"[^()]+ \([^()]+\) – \*\.\w+( \+ \*\.\w+)*", name), name


@pytest.mark.parametrize(
    "schluessel", ["format_ersetzen_mehrere", "hinweis_begleitdatei", "format_ersetzen"]
)
def test_texte_zum_ersetzen_in_beiden_sprachen(ui_modul, schluessel):
    for sprache in ("de", "en"):
        werte = {"namen": "a.scr, a.pal", "name": "a.pal"}
        assert "a." in ui_modul.text(sprache, schluessel, **werte)


def test_rechnen_merkt_den_modus(ui_modul, vier_felder):
    _profil, modus = pk.profil_finden("ega")
    e = pk.Einstellungen(modus=modus)
    ergebnis = ui_modul.rechnen(ui_modul.Auftrag(vier_felder, e))
    assert ergebnis.modus is modus
    ohne = pk.Einstellungen(ziel_breite=2)
    assert ui_modul.rechnen(ui_modul.Auftrag(vier_felder, ohne)).modus is None


def _melder(ui_modul, sprache):
    status = []
    return status, SimpleNamespace(
        sprache=sprache,
        t=lambda schluessel, **werte: ui_modul.text(sprache, schluessel, **werte),
        _status_setzen=lambda art, inhalt: status.append((art, inhalt)),
    )


def test_gespeichert_melden(ui_modul):
    status, app = _melder(ui_modul, "de")
    ui_modul.App._gespeichert_melden(app, Path("a.pcx"), ())
    assert status[-1] == ("fertig", "Gespeichert: a.pcx")
    ui_modul.App._gespeichert_melden(app, Path("a.pcx"), [("Eins", "One"), ("Zwei", "Two")])
    assert status[-1] == ("hinweis", "Gespeichert: a.pcx · Eins · Zwei")
    status, app = _melder(ui_modul, "en")
    ui_modul.App._gespeichert_melden(app, Path("a.pcx"), [("Eins", "One")])
    assert status[-1] == ("hinweis", "Saved: a.pcx · One")


def test_systemformate_ohne_ergebnis_oder_modus(ui_modul, vier_felder):
    app = SimpleNamespace(ergebnis=None)
    assert ui_modul.App._systemformate(app) == ()
    ohne = ui_modul.rechnen(ui_modul.Auftrag(vier_felder, pk.Einstellungen(ziel_breite=2)))
    assert ui_modul.App._systemformate(SimpleNamespace(ergebnis=ohne)) == ()
    _profil, modus = pk.profil_finden("ega")
    mit = ui_modul.rechnen(ui_modul.Auftrag(vier_felder, pk.Einstellungen(modus=modus)))
    assert [f.kennung for f in ui_modul.App._systemformate(SimpleNamespace(ergebnis=mit))] == [
        "pcx"
    ]
    # Eine Kopie des Modus (etwa aus einem eigenen Profil) hat kein Format.
    kopie = dataclasses.replace(mit, modus=dataclasses.replace(modus))
    assert ui_modul.App._systemformate(SimpleNamespace(ergebnis=kopie)) == ()

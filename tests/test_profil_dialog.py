"""Logik des Dialogs für eigene Profile – ohne Fenster."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

import pixelkern as pk


@pytest.mark.parametrize("sprache", ["de", "en"])
@pytest.mark.parametrize("profil", pk.EINGEBAUTE_PROFILE, ids=lambda p: p.kennung)
def test_jedes_eingebaute_profil_uebersteht_den_entwurf(ui, profil, sprache):
    entwurf = ui.entwurf_aus_profil(profil, sprache)
    ergebnis, fehler = ui.entwurf_pruefen(entwurf, profil.kennung)
    assert fehler is None
    assert pk.profil_als_daten(ergebnis) == pk.profil_als_daten(pk.ohne_ableitungen(profil))


def test_abgeleitete_farben_werden_gemeldet(ui):
    assert ui.entwurf_aus_profil(pk.profil_finden("amiga-ocs")[0], "de").abgeleitet
    assert not ui.entwurf_aus_profil(pk.profil_finden("cga")[0], "de").abgeleitet
    # Amiga AGA hat keine abgeleiteten Farben, aber Hold-and-Modify.
    assert ui.entwurf_aus_profil(pk.profil_finden("amiga-aga")[0], "de").abgeleitet


def test_geaenderter_name_gilt_in_beiden_sprachen(ui):
    entwurf = ui.entwurf_aus_profil(pk.profil_finden("cga")[0], "en")
    entwurf.modi[0].name = "Eigener Modus"
    daten = ui.entwurf_als_daten(entwurf)
    assert daten["modi"][0]["name"] == "Eigener Modus"
    # Unverändert übernommene Modusnamen behalten ihre deutsche Fassung.
    assert isinstance(daten["modi"][1]["name"], dict)
    assert daten["modi"][1]["name"]["de"] == pk.profil_finden("cga")[0].modi[1].name


def _entwurf(ui, **modus):
    return ui.ProfilEntwurf("de", "Mein Rechner", modi=[ui.ModusEntwurf(**modus)])


@pytest.mark.parametrize(
    ("aenderung", "deutsch", "englisch"),
    [
        ({"breite": "x"}, "Modus 1: „Breite“ braucht", "Mode 1: “Width” needs"),
        ({"pixel_h": ""}, "Modus 1: „Pixelform", "Mode 1: “Pixel shape"),
        ({"art": "bits", "bits_g": "2,5"}, "„Bits Rot, Grün, Blau“", "“Bits red, green, blue”"),
        ({"art": "farbraum", "gleichzeitig": "-1"}, "„Farben gleichzeitig“", "“Colours at once”"),
    ],
    ids=["breite", "pixelform", "bits", "gleichzeitig"],
)
def test_zahlenfehler_nennen_das_feld_der_oberflaeche(ui, aenderung, deutsch, englisch):
    ergebnis, fehler = ui.entwurf_pruefen(_entwurf(ui, **aenderung))
    assert ergebnis is None
    assert deutsch in fehler.text("de") and englisch in fehler.text("en")


def test_ohne_namen_kein_profil(ui):
    entwurf = _entwurf(ui)
    entwurf.name = "   "
    assert ui.entwurf_pruefen(entwurf)[1].text("de") == "Das Profil braucht einen Namen."


def test_bereichsfehler_kommen_aus_dem_kern(ui):
    _profil, fehler = ui.entwurf_pruefen(_entwurf(ui, breite="0"))
    assert "liegt nicht zwischen 1 und 4096" in fehler.text("de")
    _profil, fehler = ui.entwurf_pruefen(_entwurf(ui, farben="#000000 rot"))
    assert "'rot'" in fehler.text("de")
    _profil, fehler = ui.entwurf_pruefen(_entwurf(ui, farben="  \n "))
    assert "Farbliste fehlt" in fehler.text("de")


def test_farben_duerfen_beliebig_getrennt_sein(ui):
    profil, fehler = ui.entwurf_pruefen(_entwurf(ui, farben="#000000,#ff0000;\n 00FF00\t#0000ff"))
    assert fehler is None
    assert profil.modi[0].palette.tolist() == [[0, 0, 0], [255, 0, 0], [0, 255, 0], [0, 0, 255]]


def test_farbart_bestimmt_die_angaben(ui):
    daten = ui.entwurf_als_daten(
        _entwurf(ui, art="bits", gleichzeitig="8", pixel_b="5", pixel_h="6")
    )
    modus = daten["modi"][0]
    assert modus["bits"] == [3, 3, 2] and modus["gleichzeitig"] == 8
    assert modus["pixelform"] == [5, 6] and "palette" not in modus
    modus = ui.entwurf_als_daten(_entwurf(ui))["modi"][0]
    assert "gleichzeitig" not in modus and "pixelform" not in modus
    modus = ui.entwurf_als_daten(_entwurf(ui, art="farbraum"))["modi"][0]
    assert modus["farbraum"] == ["#000000", "#FFFFFF"] and modus["gleichzeitig"] == 16


def test_farben_als_text_hat_acht_je_zeile(ui):
    farben = np.arange(30, dtype=np.uint8).reshape(10, 3)
    zeilen = ui.farben_als_text(farben).split("\n")
    assert [len(z.split()) for z in zeilen] == [8, 2]
    assert zeilen[0].startswith("#000102 #030405")


def test_neues_profil_bekommt_einen_freien_dateinamen(ui, tmp_path):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    (ordner / "Mein-Rechner.json").write_text("{}", encoding="utf-8")
    profil = ui.profil_ablegen(_entwurf(ui), ordner, list(pk.EINGEBAUTE_PROFILE), None)
    assert profil.kennung == "mein-rechner-2"
    assert pk.profil_laden(ordner / "mein-rechner-2.json").name == "Mein Rechner"
    assert (ordner / "Mein-Rechner.json").read_text(encoding="utf-8") == "{}"


def test_neues_profil_ueberschreibt_kein_eingebautes(ui, tmp_path):
    entwurf = _entwurf(ui)
    entwurf.name = "CGA"
    profil = ui.profil_ablegen(entwurf, tmp_path / "neu", list(pk.EINGEBAUTE_PROFILE), None)
    assert profil.kennung == "cga-2"
    assert (tmp_path / "neu" / "cga-2.json").is_file()


def test_bearbeiten_ersetzt_die_vorhandene_datei(ui, tmp_path):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    ui.profil_ablegen(_entwurf(ui), ordner, [], None)
    (ordner / "mein-rechner.json").rename(ordner / "Mein-Rechner.json")
    entwurf = _entwurf(ui, breite="640")
    ui.profil_ablegen(entwurf, ordner, [], "mein-rechner")
    assert [d.name for d in ordner.iterdir()] == ["Mein-Rechner.json"]
    daten = json.loads((ordner / "Mein-Rechner.json").read_text(encoding="utf-8"))
    assert daten["modi"][0]["breite"] == 640


def test_fehlerhafter_entwurf_schreibt_nichts(ui, tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="braucht eine ganze Zahl"):
        ui.profil_ablegen(_entwurf(ui, hoehe="?"), tmp_path / "profile", [], None)
    assert not (tmp_path / "profile").exists()


def test_grosse_zahl_meldet_den_bereich_nicht_die_form(ui):
    _, fehler = ui.entwurf_pruefen(_entwurf(ui, breite="1000000"))
    assert "ganze Zahl" not in fehler.text("de")
    # Nur ASCII-Ziffern: andere Schriften gelten nicht als Zahl.
    _, fehler = ui.entwurf_pruefen(_entwurf(ui, breite="\u0663\u0662\u0660"))
    assert fehler.text("de") == "Modus 1: „Breite“ braucht eine ganze Zahl."


def test_hundert_eigene_profile_sind_genug(ui, tmp_path):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    for i in range(ui.MAX_EIGENE_PROFILE):
        (ordner / f"p{i}.json").write_text("{}", encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match="100 eigene Profile"):
        ui.profil_ablegen(_entwurf(ui), ordner, [], None)
    assert not (ordner / "mein-rechner.json").exists()
    # Bearbeiten eines vorhandenen bleibt möglich.
    ui.profil_ablegen(_entwurf(ui), ordner, [], "p0")
    assert pk.profil_laden(ordner / "p0.json").name == "Mein Rechner"


def test_ueberfuellter_ordner_schreibt_nichts(ui, tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "MAX_ORDNER_EINTRAEGE", 3)
    ordner = tmp_path / "profile"
    ordner.mkdir()
    for name in ("a.txt", "b.txt", "c.txt", "mein-rechner.json"):
        (ordner / name).write_text("alt", encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match="mehr als 3 Einträge"):
        ui.profil_ablegen(_entwurf(ui), ordner, [], None)
    assert (ordner / "mein-rechner.json").read_text(encoding="utf-8") == "alt"


def test_schreibfehler_laesst_die_alte_datei_stehen(ui, tmp_path, monkeypatch):
    ordner = tmp_path / "profile"
    ui.profil_ablegen(_entwurf(ui), ordner, [], None)
    vorher = (ordner / "mein-rechner.json").read_bytes()

    def scheitern(*_a):
        raise OSError("Datenträger voll")

    monkeypatch.setattr(pk.os, "replace", scheitern)
    with pytest.raises(OSError, match="Datenträger voll"):
        ui.profil_ablegen(_entwurf(ui, breite="640"), ordner, [], "mein-rechner")
    assert (ordner / "mein-rechner.json").read_bytes() == vorher
    assert [d.name for d in ordner.iterdir()] == ["mein-rechner.json"]


@pytest.mark.parametrize("name", ["../../böse", "a/b\\c", "CON", "NUL.", "!!!", "x" * 300])
def test_profilname_wird_nie_zum_pfad(ui, tmp_path, name):
    ordner = tmp_path / "profile"
    entwurf = _entwurf(ui)
    entwurf.name = name[:100]
    profil = ui.profil_ablegen(entwurf, ordner, [], None)
    [datei] = ordner.iterdir()
    assert datei.name == f"{profil.kennung}.json"
    assert pk.profil_laden(datei).name == name[:100]


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_unveraenderte_texte_behalten_die_zweite_sprache(ui, sprache):
    profil = pk.profil_aus_daten(
        {
            "format": 1,
            "name": {"de": "Rechner", "en": "Computer"},
            "herkunft": {"de": "Handbuch", "en": "Manual"},
            "modi": [{"name": "A", "breite": 8, "hoehe": 8, "bits": [1, 1, 1], "gleichzeitig": 8}],
        },
        "rechner",
    )
    daten = ui.entwurf_als_daten(ui.entwurf_aus_profil(profil, sprache))
    assert daten["name"] == {"de": "Rechner", "en": "Computer"}
    assert daten["herkunft"] == {"de": "Handbuch", "en": "Manual"}


def _app_attrappe(ui, profile, gewaehlt="", modus=1):
    """Gerade so viel App, wie ``profil_uebernehmen`` braucht – ohne Fenster."""

    class Wert:
        def __init__(self, wert):
            self.wert = wert

        def get(self):
            return self.wert

        def set(self, wert):
            self.wert = wert

    app = SimpleNamespace(
        sprache="de",
        vars={"profil": Wert(gewaehlt), "profil_modus": Wert(modus)},
        meldungen=[],
        gewaehlt=[],
        aufrufe=[],
    )
    app.fehler_zeigen = app.meldungen.append
    app._profil_gewaehlt = app.gewaehlt.append
    app._profil_anwenden = lambda: app.aufrufe.append("anwenden")
    app.neu_rechnen = lambda: app.aufrufe.append("rechnen")
    app._ganz = lambda var: var.get()
    return app


def test_neues_profil_wird_gewaehlt(ui, tmp_path):
    profil = ui.profil_ablegen(_entwurf(ui), tmp_path / "profile", [], None)
    app = _app_attrappe(ui, [])
    ui.App.profil_uebernehmen(app, profil)
    reihe = ui.profil_reihe(app.profile, "de")
    assert app.gewaehlt == [[p.kennung for p in reihe].index("mein-rechner") + 1]
    assert app.meldungen == []


def test_bearbeiten_behaelt_den_modus(ui, tmp_path):
    entwurf = _entwurf(ui)
    entwurf.modi.append(ui.ModusEntwurf(name="Zwei"))
    profil = ui.profil_ablegen(entwurf, tmp_path / "profile", [], None)
    app = _app_attrappe(ui, [], gewaehlt="mein-rechner", modus=2)
    ui.App.profil_uebernehmen(app, profil)
    assert app.gewaehlt == []
    assert app.vars["profil_modus"].get() == 2
    assert app.aufrufe == ["anwenden", "rechnen"]
    # Fällt der gewählte Modus weg, gilt wieder der erste.
    profil = ui.profil_ablegen(_entwurf(ui), tmp_path / "profile", [], "mein-rechner")
    ui.App.profil_uebernehmen(app, profil)
    assert app.vars["profil_modus"].get() == 1


def test_nicht_geladenes_profil_wird_gemeldet(ui, tmp_path):
    profil = ui.profil_ablegen(_entwurf(ui), tmp_path / "profile", [], None)
    (tmp_path / "profile" / "mein-rechner.json").unlink()
    app = _app_attrappe(ui, [])
    ui.App.profil_uebernehmen(app, profil)
    assert app.gewaehlt == []
    [meldung] = app.meldungen
    assert meldung.text("de") == "Gespeichert als „mein-rechner“, aber nicht in die Liste geladen."


def test_zellregel_nur_mit_fester_palette_im_entwurf(ui):
    entwurf = ui.entwurf_aus_profil(pk.profil_finden("c64")[0], "de")
    assert ui.entwurf_als_daten(entwurf)["modi"][1]["zellen"]["gemeinsam"] == 1
    entwurf.modi[1].art = "bits"
    daten = ui.entwurf_als_daten(entwurf)
    assert "zellen" not in daten["modi"][1]
    assert ui.entwurf_pruefen(entwurf, "c64")[1] is None


def test_zellregel_der_vorlage_steht_in_den_feldern(ui):
    hires, multi = ui.entwurf_aus_profil(pk.profil_finden("c64")[0], "de").modi[:2]
    assert (hires.zellen_an, hires.zell_b, hires.zell_h, hires.zell_farben) == (True, "8", "8", "2")
    assert (multi.zell_b, multi.zell_farben, multi.zell_gemeinsam) == ("4", "4", "1")
    ohne = ui.entwurf_aus_profil(pk.profil_finden("cga")[0], "de").modi[0]
    assert not ohne.zellen_an and ohne.zell_gruppen is None


def _palettenentwurf(ui, **zellen):
    modus = ui.ModusEntwurf(farben="#000000 #FFFFFF #FF0000 #0000FF", **zellen)
    return ui.ProfilEntwurf(name="Zellen", modi=[modus])


def test_zellregel_im_entwurf_einschalten(ui):
    entwurf = _palettenentwurf(ui, zellen_an=True, zell_b="4", zell_h="2", zell_farben="3")
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert fehler is None
    assert profil.modi[0].zellen == pk.Zellen(4, 2, 3)
    # Voreinstellungen landen nicht in der Datei.
    assert ui.entwurf_als_daten(entwurf)["modi"][0]["zellen"] == {
        "breite": 4,
        "hoehe": 2,
        "farben": 3,
    }
    aus = _palettenentwurf(ui, zellen_an=False, zell_b="4")
    assert "zellen" not in ui.entwurf_als_daten(aus)["modi"][0]
    assert ui.entwurf_pruefen(aus)[0].modi[0].zellen is None


@pytest.mark.parametrize(
    ("feld", "name"),
    [("zell_b", "Zelle"), ("zell_h", "Zelle"), ("zell_farben", "Farben je Zelle")]
    + [("zell_gemeinsam", "davon für alle gemeinsam")],
)
def test_zellfelder_brauchen_ganze_zahlen(ui, feld, name):
    entwurf = _palettenentwurf(ui, zellen_an=True, **{feld: "x"})
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert profil is None
    assert str(fehler) == f"Modus 1: „{name}“ braucht eine ganze Zahl."
    # Ausgeschaltet zählen die Felder nicht.
    entwurf.modi[0].zellen_an = False
    assert ui.entwurf_pruefen(entwurf)[1] is None


def test_zellregel_meldet_zu_viele_gemeinsame_farben(ui):
    entwurf = _palettenentwurf(ui, zellen_an=True, zell_farben="2", zell_gemeinsam="3")
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert profil is None and fehler is not None


def test_zellgruppen_aus_der_datei_bleiben_erhalten(ui, tmp_path):
    daten = {
        "format": pk.PROFIL_FORMAT,
        "name": "Gruppen",
        "modi": [
            {
                "breite": 32,
                "hoehe": 16,
                "palette": ["#000000", "#0000C0", "#000000", "#0000FF"],
                "zellen": {"breite": 8, "hoehe": 8, "farben": 2, "gruppen": [[0, 1], [2, 3]]},
            }
        ],
    }
    profil = pk.profil_aus_daten(daten, "gruppen")
    entwurf = ui.entwurf_aus_profil(profil, "de")
    assert entwurf.modi[0].zell_gruppen == [[0, 1], [2, 3]]
    entwurf.modi[0].zell_h = "4"
    neu, fehler = ui.entwurf_pruefen(entwurf)
    assert fehler is None
    assert neu.modi[0].zellen == pk.Zellen(8, 4, 2, gruppen=((0, 1), (2, 3)))


def _gruppenentwurf(ui):
    daten = {
        "format": pk.PROFIL_FORMAT,
        "name": "Gruppen",
        "modi": [
            {
                "breite": 32,
                "hoehe": 16,
                "palette": ["#000000", "#0000C0", "#000000", "#0000FF"],
                "zellen": {
                    "breite": 8,
                    "hoehe": 8,
                    "farben": 3,
                    "gemeinsam": 1,
                    "gruppen": [[0, 1], [2, 3]],
                },
            }
        ],
    }
    return ui.entwurf_aus_profil(pk.profil_aus_daten(daten, "gruppen"), "de")


def test_zellregel_rundreise_mit_gemeinsam_und_gruppen(ui):
    entwurf = _gruppenentwurf(ui)
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert fehler is None
    assert profil.modi[0].zellen == pk.Zellen(8, 8, 3, gemeinsam=1, gruppen=((0, 1), (2, 3)))
    zurueck = ui.entwurf_aus_profil(profil, "de")
    assert ui.entwurf_als_daten(zurueck) == ui.entwurf_als_daten(entwurf)


def test_zellgruppen_mit_zu_kurzer_farbliste_melden_fehler(ui):
    entwurf = _gruppenentwurf(ui)
    # 3 Farben reichen für 3 je Zelle; nur die Gruppe [2, 3] zeigt ins Leere.
    entwurf.modi[0].farben = "#000000 #0000C0 #000000"
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert profil is None and isinstance(fehler, pk.PixelkornFehler)
    assert entwurf.modi[0].zell_gruppen == [[0, 1], [2, 3]]


@pytest.mark.parametrize(
    "felder",
    [{"zell_b": "0"}, {"zell_h": "0"}, {"zell_farben": "0"}, {"zell_farben": "5"}],
    ids=["breite0", "hoehe0", "farben0", "mehr_als_palette"],
)
def test_zellregel_ungueltige_werte_melden_fehler(ui, felder):
    profil, fehler = ui.entwurf_pruefen(_palettenentwurf(ui, zellen_an=True, **felder))
    assert profil is None and isinstance(fehler, pk.PixelkornFehler)


def test_zellregel_passt_nicht_mehr_zur_farbliste(ui):
    entwurf = ui.entwurf_aus_profil(pk.profil_finden("c64")[0], "en")
    entwurf.modi[0].farben = "#000000"
    profil, fehler = ui.entwurf_pruefen(entwurf, "c64")
    assert profil is None
    assert "1 to 1" in str(fehler.englisch) or "1 bis 1" in str(fehler)


def test_kachelregel_der_vorlage_steht_in_den_feldern(ui):
    md = ui.entwurf_aus_profil(pk.profil_finden("mega-drive")[0], "de").modi[0]
    felder = (md.kacheln_an, md.kachel_b, md.kachel_h, md.kachel_unter, md.kachel_farben)
    assert felder + (md.kachel_gemeinsam,) == (True, "8", "8", "4", "16", "1")
    assert ui.kachel_gesamt(md) == 61
    ohne = ui.entwurf_aus_profil(pk.profil_finden("atari-st")[0], "de").modi[0]
    assert not ohne.kacheln_an


def test_kachelregel_bestimmt_gleichzeitig_im_entwurf(ui):
    modus = ui.ModusEntwurf(art="bits", gleichzeitig="99", kacheln_an=True, kachel_unter="2",
                            kachel_farben="8", kachel_gemeinsam="0")  # fmt: skip
    entwurf = ui.ProfilEntwurf(name="Kacheln", modi=[modus])
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert fehler is None
    assert profil.modi[0].kacheln == pk.Kacheln(8, 8, 2, 8)
    assert profil.modi[0].gleichzeitig == 16
    daten = ui.entwurf_als_daten(entwurf)["modi"][0]
    assert "gleichzeitig" not in daten and "gemeinsam" not in daten["kacheln"]
    # Mit fester Palette gilt die Kachelregel nicht.
    modus.art = "palette"
    assert "kacheln" not in ui.entwurf_als_daten(entwurf)["modi"][0]


@pytest.mark.parametrize(
    ("feld", "name"),
    [("kachel_b", "Kachel"), ("kachel_unter", "Unterpaletten"),
     ("kachel_farben", "Farben je Unterpalette"), ("kachel_gemeinsam", "davon für alle gemeinsam")],
)  # fmt: skip
def test_kachelfelder_brauchen_ganze_zahlen(ui, feld, name):
    modus = ui.ModusEntwurf(art="bits", kacheln_an=True, **{feld: "x"})
    entwurf = ui.ProfilEntwurf(name="Kacheln", modi=[modus])
    profil, fehler = ui.entwurf_pruefen(entwurf)
    assert profil is None
    assert str(fehler) == f"Modus 1: „{name}“ braucht eine ganze Zahl."
    assert ui.kachel_gesamt(modus) == (61 if feld == "kachel_b" else None)
    modus.kacheln_an = False
    assert ui.entwurf_pruefen(entwurf)[1] is None


@pytest.mark.parametrize(
    ("unter", "farben", "gemeinsam"), [("0", "16", "1"), ("4", "4", "4"), ("4", "4", "5")]
)
def test_kachel_gesamt_ohne_zahl_bei_unpassenden_feldern(ui, unter, farben, gemeinsam):
    modus = ui.ModusEntwurf(
        art="bits",
        kacheln_an=True,
        kachel_unter=unter,
        kachel_farben=farben,
        kachel_gemeinsam=gemeinsam,
    )
    assert ui.kachel_gesamt(modus) is None
    assert (
        ui.kachel_gesamt(ui.ModusEntwurf(art="bits", kacheln_an=True, kachel_gemeinsam="0")) == 64
    )


# --- Profil löschen -------------------------------------------------------------


def _abgelegt(ui, ordner):
    ordner.mkdir(exist_ok=True)
    return ui.profil_ablegen(_entwurf(ui), ordner, [], None)


def test_profil_loeschen_entfernt_nur_seine_datei(ui, tmp_path):
    ordner = tmp_path / "profile"
    profil = _abgelegt(ui, ordner)
    (ordner / "mein-rechner.json").rename(ordner / "Mein-Rechner.json")
    (ordner / "andere.json").write_text("{}", encoding="utf-8")
    ui.profil_loeschen(ordner, profil.kennung)
    assert [d.name for d in ordner.iterdir()] == ["andere.json"]


@pytest.mark.parametrize(
    ("kennung", "anlegen", "meldung"),
    [
        ("cga", "cga.json", "Eingebaute Profile lassen sich nicht löschen"),
        ("fehlt", "andere.json", "keine Datei"),
        ("ordner", "ordner.json/", "keine Datei"),
    ],
)
def test_profil_loeschen_verweigert_und_laesst_alles_stehen(
    ui, tmp_path, kennung, anlegen, meldung
):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    ziel = ordner / anlegen.rstrip("/")
    if anlegen.endswith("/"):
        ziel.mkdir()
    else:
        ziel.write_text("{}", encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match=meldung) as info:
        ui.profil_loeschen(ordner, kennung)
    assert info.value.englisch
    assert ziel.exists()


def test_profil_loeschen_ohne_ordner(ui, tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="keine Datei"):
        ui.profil_loeschen(tmp_path / "gibt-es-nicht", "mein-rechner")


def _dialog_attrappe(ui, kennung, antwort):
    fragen, fehler = [], []
    zu = []
    dialog = SimpleNamespace(
        app=SimpleNamespace(sprache="de", t=lambda k, **w: ui.text("de", k, **w)),
        kennung=kennung,
        _anfang=SimpleNamespace(name="Mein Rechner"),
        geloescht=False,
        fenster=SimpleNamespace(destroy=lambda: zu.append(1)),
        _fehler_zeigen=fehler.append,
    )
    dialog._fragen = lambda titel, inhalt, antworten: (
        fragen.append((titel, inhalt, antworten)) or antwort
    )
    return dialog, fragen, fehler, zu


@pytest.mark.parametrize("antwort", [None, "loeschen"])
def test_dialog_loescht_erst_nach_der_rueckfrage(ui, tmp_path, antwort):
    profil = _abgelegt(ui, tmp_path / "profile")
    dialog, fragen, fehler, zu = _dialog_attrappe(ui, profil.kennung, antwort)
    dialog._loeschfehler = lambda f: ui.ProfilDialog._loeschfehler(dialog, f)
    ui.ProfilDialog.loeschen(dialog)
    titel, inhalt, antworten = fragen[0]
    assert titel == "Profil löschen?"
    assert "„Mein Rechner“" in inhalt and "„mein-rechner.json“" in inhalt
    assert "nicht rückgängig" in inhalt and antworten == [("loeschen", "antwort_loeschen")]
    geloescht = antwort == "loeschen"
    assert (tmp_path / "profile" / "mein-rechner.json").exists() is not geloescht
    assert dialog.geloescht is geloescht and zu == ([1] if geloescht else [])
    assert fehler == []


def test_dialog_zeigt_fehler_beim_loeschen(ui, tmp_path, monkeypatch):
    profil = _abgelegt(ui, tmp_path / "profile")
    dialog, fragen, fehler, zu = _dialog_attrappe(ui, profil.kennung, "loeschen")
    dialog._loeschfehler = lambda f: ui.ProfilDialog._loeschfehler(dialog, f)

    def scheitern(*_a):
        raise PermissionError("Zugriff verweigert")

    monkeypatch.setattr(ui, "profil_loeschen", scheitern)
    ui.ProfilDialog.loeschen(dialog)
    assert fehler == ["Nicht gelöscht: Zugriff verweigert"]
    assert dialog.geloescht is False and zu == []
    # Fehlt die Datei schon, fragt der Dialog gar nicht erst.
    (tmp_path / "profile" / "mein-rechner.json").unlink()
    fragen.clear()
    ui.ProfilDialog.loeschen(dialog)
    assert fragen == [] and fehler[-1].startswith("Nicht gelöscht: Zum Profil „mein-rechner“")


def test_nach_dem_loeschen_faellt_die_wahl_auf_keins(ui, tmp_path, monkeypatch):
    schritte = []
    app = SimpleNamespace(
        profile=None,
        fehler_zeigen=lambda f: schritte.append(("fehler", f)),
        _profil_gewaehlt=lambda i: schritte.append(("wahl", i)),
        _profil_anwenden=lambda: schritte.append(("anwenden",)),
        neu_rechnen=lambda: schritte.append(("rechnen",)),
    )

    class Attrappe:
        def __init__(self, _app, _entwurf, _kennung):
            self.geloescht = True

        def zeigen(self):
            return None

    monkeypatch.setattr(ui, "ProfilDialog", Attrappe)
    app.profil_entfernt = lambda: ui.App.profil_entfernt(app)
    ui.App._profil_dialog(app, ui.ProfilEntwurf("de"), "mein-rechner")
    assert schritte == [("wahl", 0), ("anwenden",), ("rechnen",)]
    assert [p.kennung for p in app.profile] == [p.kennung for p in pk.EINGEBAUTE_PROFILE]


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_modus_knoepfe_haben_tooltips(ui, sprache):
    for knopf in ("neu", "kopieren", "entfernen", "hoch", "runter", "loeschen"):
        schluessel = f"tipp_pd_modus_{knopf}" if knopf != "loeschen" else "tipp_pd_loeschen"
        assert ui.text(sprache, schluessel)
    wort = "mindestens einen Modus" if sprache == "de" else "at least one mode"
    assert wort in ui.text(sprache, "tipp_pd_modus_entfernen")


def test_nach_dem_loeschen_meldet_kaputte_andere_profile(ui, tmp_path):
    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "kaputt.json").write_text("{", encoding="utf-8")
    schritte = []
    app = SimpleNamespace(
        profile=None,
        fehler_zeigen=lambda f: schritte.append("fehler"),
        _profil_gewaehlt=lambda i: schritte.append(f"wahl {i}"),
        _profil_anwenden=lambda: schritte.append("anwenden"),
        neu_rechnen=lambda: schritte.append("rechnen"),
    )
    ui.App.profil_entfernt(app)
    assert schritte == ["fehler", "wahl 0", "anwenden", "rechnen"]


@pytest.mark.parametrize("offen", [True, False])
def test_frage_ueber_dem_dialog(ui, offen):
    gesperrt = []
    fenster = SimpleNamespace(
        winfo_exists=lambda: offen,
        winfo_viewable=lambda: True,
        grab_set=lambda: gesperrt.append(1),
    )
    app = SimpleNamespace(_fragen=lambda *_a: "loeschen", _frage_fenster=None)
    dialog = SimpleNamespace(app=app, fenster=fenster)
    antwort = ui.ProfilDialog._fragen(dialog, "Titel", "Inhalt", [])
    # Ging der Dialog während der Frage zu, zählt die Antwort nicht.
    assert antwort == ("loeschen" if offen else None)
    assert (app._frage_fenster is fenster) is offen and gesperrt == ([1] if offen else [])


def test_unlesbarer_ordner_wird_im_dialog_gemeldet(ui, tmp_path, monkeypatch):
    dialog, fragen, fehler, zu = _dialog_attrappe(ui, "mein-rechner", "loeschen")
    dialog._loeschfehler = lambda f: ui.ProfilDialog._loeschfehler(dialog, f)

    def verweigert(_ordner):
        raise PermissionError("Zugriff verweigert")

    monkeypatch.setattr(ui, "_profildateien", verweigert)
    ui.ProfilDialog.loeschen(dialog)
    assert fragen == [] and fehler == ["Nicht gelöscht: Zugriff verweigert"]
    assert dialog.geloescht is False and zu == []


def test_schon_verschwundene_datei_gilt_als_geloescht(ui, tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "profil_datei", lambda o, k: tmp_path / "schon-weg.json")
    ui.profil_loeschen(tmp_path, "schon-weg")

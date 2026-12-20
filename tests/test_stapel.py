"""Reglerwerte, Voreinstellungen, gemeinsame Palette und Sprite-Sheet (Etappe 7b)."""

import json
import logging
from pathlib import Path

import numpy as np
import pytest
from conftest import flaeche, rgba
from PIL import Image

import pixelkern as pk

# ----------------------------------------------------------------- Reglerwerte


def test_fehlende_werte_bekommen_die_vorgabe_ohne_fehler():
    werte, falsch = pk.werte_pruefen({"breite": "32"})
    assert werte["breite"] == "32" and werte["farben"] == pk.WERTE_VORGABEN["farben"]
    assert falsch == []


@pytest.mark.parametrize(
    ("name", "wert"),
    [
        ("breite", 32),  # falscher Typ
        ("profil_modus", True),  # bool ist kein int
        ("helligkeit", pk.PROZENT_MAX + 1),
        ("transparenz", 0),
        ("dithering", "verwackelt"),
        ("raster_modus", "rund"),
        ("umriss_farbe", "#12345"),
        ("profil", "a\x00b"),
        ("profil", "x" * (pk.MAX_KENNUNG + 1)),
        ("palette_pfad", "a\nb"),
        ("block", "1" * (pk.MAX_WERT_TEXT + 1)),
    ],
)
def test_unbrauchbare_werte_werden_genannt(name, wert):
    werte, falsch = pk.werte_pruefen({name: wert})
    assert falsch == [name]
    assert werte[name] == pk.WERTE_VORGABEN[name]
    assert pk.werte_bereinigen({name: wert})[name] == pk.WERTE_VORGABEN[name]


def test_unbekannte_werte_fallen_weg():
    assert "neu" not in pk.werte_pruefen({"neu": 1})[0]
    assert pk.werte_pruefen("kein dict") == (dict(pk.WERTE_VORGABEN), [])


def test_feldnamen_gleichen_den_beschriftungen_der_oberflaeche(ui_modul):
    for feld, paar in pk.FELDNAMEN.items():
        assert ui_modul.TEXTE[feld] == paar, feld


def test_unlesbare_pflichtwerte_nennen_ihre_namen():
    werte = dict(pk.WERTE_VORGABEN, verkleinern=None, dithering="kaputt")
    with pytest.raises(pk.WerteUnlesbar) as info:
        pk.einstellungen_aus_werte(werte, None)
    assert info.value.namen == ["verkleinern", "dithering"]
    assert "nicht lesen" in str(info.value) and "could not be read" in info.value.englisch


def test_oberflaeche_protokolliert_unlesbare_werte(ui_modul, caplog):
    werte = dict(pk.WERTE_VORGABEN, verkleinern=None)
    with caplog.at_level(logging.ERROR, logger="pixelkorn"), pytest.raises(pk.WerteUnlesbar):
        ui_modul.einstellungen_aus(werte, None)
    assert "Einstellung nicht lesbar: verkleinern" in caplog.text


def test_zahlfehler_nennt_das_feld_in_beiden_sprachen():
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.einstellungen_aus_werte(dict(pk.WERTE_VORGABEN, farben="1"), None)
    assert str(info.value).startswith("Anzahl Farben:")
    assert info.value.englisch.startswith("Number of colours:")


def test_profil_aus_den_wählbaren_profilen():
    werte = dict(pk.WERTE_VORGABEN, profil="cga", profil_modus=2, raster_modus="einpassen")
    e = pk.einstellungen_aus_werte(werte, None, pk.EINGEBAUTE_PROFILE)
    assert e.modus is pk.profil_finden("cga:2")[1]
    with pytest.raises(pk.PixelkornFehler, match="gibt es nicht"):
        pk.einstellungen_aus_werte(werte, None, ())


# -------------------------------------------------------------- Voreinstellungen


def _vor(**werte):
    return pk.Voreinstellung("Test", dict(pk.WERTE_VORGABEN, **werte))


def test_voreinstellung_speichern_und_laden(tmp_path):
    pfad = tmp_path / "test.json"
    pk.voreinstellung_speichern(_vor(breite="12", dithering="atkinson"), pfad)
    geladen = pk.voreinstellung_laden(pfad)
    assert geladen.name == "Test"
    assert geladen.werte == dict(pk.WERTE_VORGABEN, breite="12", dithering="atkinson")
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    assert daten["format"] == pk.VOREINSTELLUNG_FORMAT


@pytest.mark.parametrize(
    ("daten", "teil"),
    [
        ([], "kein JSON-Objekt"),
        ({"format": 2, "name": "a", "werte": {}}, "format"),
        ({"format": True, "name": "a", "werte": {}}, "format"),
        ({"format": 1, "name": " ", "werte": {}}, "name"),
        ({"format": 1, "name": "a" * 101, "werte": {}}, "name"),
        ({"format": 1, "name": "a\u202eb", "werte": {}}, "name"),
        ({"format": 1, "name": "a", "werte": []}, "werte"),
        ({"format": 1, "name": "a", "werte": {"farben": 16, "breite": 3}}, "breite, farben"),
    ],
)
def test_fehlerhafte_voreinstellungen(tmp_path, daten, teil):
    pfad = tmp_path / "v.json"
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.voreinstellung_laden(pfad)
    assert str(info.value).startswith("Voreinstellung v.json:")
    assert info.value.englisch.startswith("Preset v.json:")
    assert teil in str(info.value)


def test_voreinstellung_zu_gross_kaputt_oder_fehlend(tmp_path):
    gross = tmp_path / "gross.json"
    gross.write_bytes(b" " * (pk.MAX_VOREINSTELLUNG + 1))
    with pytest.raises(pk.PixelkornFehler, match="zu groß"):
        pk.voreinstellung_laden(gross)
    kaputt = tmp_path / "kaputt.json"
    kaputt.write_text("{", encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match="kein gültiges JSON"):
        pk.voreinstellung_laden(kaputt)
    with pytest.raises(pk.PixelkornFehler, match="nicht gefunden"):
        pk.voreinstellung_laden(tmp_path / "fehlt.json")
    with pytest.raises(pk.PixelkornFehler, match="nicht lesbar"):
        pk.voreinstellung_laden(tmp_path)


def test_unbrauchbare_werte_werden_nicht_gespeichert(tmp_path):
    pfad = tmp_path / "v.json"
    with pytest.raises(pk.PixelkornFehler, match="unbrauchbare Werte: farben"):
        pk.voreinstellung_speichern(pk.Voreinstellung("a", {"farben": 7, "breite": "9"}), pfad)
    assert not pfad.exists()
    pk.voreinstellung_speichern(pk.Voreinstellung("a", {"breite": "9", "neu": 1}), pfad)
    werte = pk.voreinstellung_laden(pfad).werte
    assert werte["breite"] == "9" and "neu" not in json.loads(pfad.read_text("utf-8"))["werte"]
    with pytest.raises(pk.PixelkornFehler, match="name"):
        pk.voreinstellung_speichern(pk.Voreinstellung("", {}), pfad)


def test_palettenpfad_relativ_zur_voreinstellung(tmp_path):
    datei = tmp_path / "sub" / "v.json"
    assert pk.voreinstellung_palette(_vor(), datei) is None
    assert (
        pk.voreinstellung_palette(_vor(palette_pfad="p.hex"), datei) == tmp_path / "sub" / "p.hex"
    )
    absolut = tmp_path / "x.gpl"
    assert pk.voreinstellung_palette(_vor(palette_pfad=str(absolut)), datei) == absolut


# ------------------------------------------------------------ gemeinsame Palette


def test_gemeinsame_palette_eines_bildes_wie_kmeans():
    rng = np.random.default_rng(3)
    bild = rng.integers(0, 256, (12, 12, 4), dtype=np.uint8)
    bild[..., 3] = rng.choice([0, 128, 255], (12, 12))
    erwartet = pk.kmeans_palette(bild, 5, seed=2)
    np.testing.assert_array_equal(pk.gemeinsame_palette([bild], 5, seed=2), erwartet)


def test_gemeinsame_palette_umfasst_alle_bilder():
    rot = flaeche(4, 4, (255, 0, 0))
    blau = flaeche(2, 6, (0, 0, 255))
    palette = pk.gemeinsame_palette([rot, blau], 4)
    assert {tuple(f) for f in palette.tolist()} == {(255, 0, 0), (0, 0, 255)}
    gruen = flaeche(3, 3, (0, 255, 0))
    assert len(pk.gemeinsame_palette([rot, blau, gruen], 2)) == 2


def test_gemeinsame_palette_fehlerfaelle():
    with pytest.raises(pk.PixelkornFehler, match="fehlt ein Bild"):
        pk.gemeinsame_palette([], 4)
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren"):
        pk.gemeinsame_palette([flaeche(2, 2, (1, 2, 3), alpha=0)], 4)
    with pytest.raises(pk.PixelkornFehler, match="mindestens eine Farbe"):
        pk.gemeinsame_palette([flaeche(2, 2, (1, 2, 3))], 0)


def test_verkleinert_ist_der_anfang_von_verarbeiten(vier_felder):
    e = pk.Einstellungen(ziel_breite=2, farben=8)
    klein = pk.verkleinert(pk.vergroessern(vier_felder, 2), e)
    assert klein.shape == (2, 2, 4)
    assert klein[0, 0].tolist() == rgba(255, 0, 0)
    e.transparenz_schwelle = 255
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren"):
        pk.verkleinert(flaeche(4, 4, (9, 9, 9), alpha=100), e)


# --------------------------------------------------------------- Sprite-Sheet


def test_sheet_anordnung_mit_abstand():
    groesse, ecken = pk.sheet_anordnen([(4, 2), (3, 5), (2, 2)], 2, 1)
    assert groesse == (2 * 4 + 1, 2 * 5 + 1)
    assert ecken == [(0, 0), (5, 0), (0, 6)]
    assert pk.sheet_anordnen([(4, 2)], 8)[0] == (4, 2)  # nicht breiter als nötig


@pytest.mark.parametrize(
    ("groessen", "spalten", "abstand", "teil"),
    [
        ([], 1, 0, "mindestens ein Bild"),
        ([(1, 1)], 0, 0, "Spalten"),
        ([(1, 1)], pk.MAX_SHEET_SPALTEN + 1, 0, "Spalten"),
        ([(1, 1)], 1, -1, "Abstand"),
        ([(1, 1)], 1, pk.MAX_SHEET_ABSTAND + 1, "Abstand"),
        ([(pk.MAX_SHEET_SEITE + 1, 1)], 1, 0, "Sprite-Sheet wäre"),
        ([(pk.MAX_SHEET_SEITE // 2, 1)] * 2, 2, 1, "Sprite-Sheet wäre"),
    ],
)
def test_sheet_grenzen(groessen, spalten, abstand, teil):
    with pytest.raises(pk.PixelkornFehler, match=teil):
        pk.sheet_anordnen(groessen, spalten, abstand)


def test_sheet_bauen_vergroessert_und_liefert_rahmen():
    rot = flaeche(1, 2, (255, 0, 0))
    blau = flaeche(2, 1, (0, 0, 255))
    sheet, rahmen = pk.sheet_bauen([rot, blau], 2, 1, (2, 3))
    assert sheet.shape == (6, 4 + 1 + 4, 4)
    assert rahmen == [(0, 0, 4, 3), (5, 0, 2, 6)]
    assert sheet[2, 3].tolist() == rgba(255, 0, 0) and sheet[3, 0, 3] == 0
    assert sheet[5, 6].tolist() == rgba(0, 0, 255) and sheet[0, 7, 3] == 0
    daten = pk.sheet_daten("s.png", (9, 6), ["rot", "blau"], rahmen)
    assert daten["bilder"][1] == {"name": "blau", "x": 5, "y": 0, "breite": 2, "hoehe": 6}
    assert (daten["bild"], daten["breite"], daten["hoehe"]) == ("s.png", 9, 6)


def test_sheet_json_ersetzt_einzelne_surrogate(tmp_path):
    pfad = tmp_path / "s.json"
    pk.sheet_json_speichern({"bilder": [{"name": "a\udcffä"}]}, pfad)
    assert json.loads(pfad.read_text(encoding="utf-8"))["bilder"][0]["name"] == "a?ä"


# ---------------------------------------------------------------- Kommandozeile


@pytest.fixture
def vorlage(tmp_path, vier_felder):
    pfad = tmp_path / "vorlage.png"
    pk.png_speichern(pk.vergroessern(vier_felder, 4), pfad)
    return pfad


def _voreinstellung(tmp_path, **werte):
    pfad = tmp_path / "vor.json"
    pk.voreinstellung_speichern(_vor(**werte), pfad)
    return pfad


def test_cli_voreinstellung_gilt(vorlage, tmp_path):
    vor = _voreinstellung(tmp_path, breite="4", farben="2", skalieren="3", indiziert=True)
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--voreinstellung", str(vor), "-o", str(ziel)]) == 0
    bild = pk.bild_laden(ziel)
    assert bild.shape == (12, 12, 4)
    with Image.open(ziel) as datei:
        assert datei.mode == "P"
    assert len(np.unique(bild.reshape(-1, 4), axis=0)) == 2


def test_cli_angaben_haben_vorrang(vorlage, tmp_path):
    vor = _voreinstellung(tmp_path, breite="4", skalieren="3")
    ziel = tmp_path / "aus.png"
    code = pk.main(
        [str(vorlage), "--voreinstellung", str(vor), "--hoehe", "2", "--skalieren", "1",
         "-o", str(ziel)]
    )  # fmt: skip
    assert code == 0
    assert pk.bild_laden(ziel).shape == (2, 2, 4)


def test_cli_voreinstellung_mit_palette_relativ(vorlage, tmp_path):
    (tmp_path / "sw.hex").write_text("000000\nffffff\n")
    vor = _voreinstellung(tmp_path, breite="2", farben_modus="palette", palette_pfad="sw.hex")
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--voreinstellung", str(vor), "-o", str(ziel)]) == 0
    farben = {tuple(p) for p in pk.bild_laden(ziel)[..., :3].reshape(-1, 3).tolist()}
    assert farben <= {(0, 0, 0), (255, 255, 255)}


def test_cli_farbangabe_ersetzt_profil_und_fehlende_palette(vorlage, tmp_path, capsys):
    fehlend = _voreinstellung(tmp_path, breite="4", farben_modus="palette", palette_pfad="weg.hex")
    assert pk.main([str(vorlage), "--voreinstellung", str(fehlend)]) == 1
    assert "nicht gefunden" in capsys.readouterr().err
    ziel = tmp_path / "aus.png"
    code = pk.main(
        [str(vorlage), "--voreinstellung", str(fehlend), "--farben", "3", "-o", str(ziel)]
    )
    assert code == 0
    profil = _voreinstellung(
        tmp_path, profil="gibts-nicht", raster_modus="einpassen", skalieren="1"
    )
    ziel2 = tmp_path / "aus2.png"
    code = pk.main(
        [str(vorlage), "--voreinstellung", str(profil), "--profil", "cga:1", "-o", str(ziel2)]
    )
    assert code == 0
    bild = pk.bild_laden(ziel2)
    assert bild.shape[0] <= 200 and bild.shape[1] <= 320  # in CGA eingepasst
    assert len(np.unique(bild.reshape(-1, 4), axis=0)) <= 4


def test_cli_eigenes_profil_aus_dem_profilordner(vorlage, tmp_path, monkeypatch, capsys):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    eigen = pk.profil_aus_daten(
        {"format": 1, "name": "Mini", "modi": [{"name": "m", "breite": 4, "hoehe": 4,
                                   "palette": ["000000", "ffffff"]}]},
        "mini",
    )  # fmt: skip
    pk.profil_speichern(eigen, ordner / "Mini.json")
    monkeypatch.setattr(pk, "PROFIL_ORDNER", str(ordner))
    vor = _voreinstellung(tmp_path, profil="mini", raster_modus="einpassen", skalieren="1")
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--voreinstellung", str(vor), "-o", str(ziel)]) == 0
    assert pk.bild_laden(ziel).shape == (4, 4, 4)
    vor2 = _voreinstellung(tmp_path, profil="anderes", raster_modus="einpassen")
    assert pk.main([str(vorlage), "--voreinstellung", str(vor2)]) == 1
    assert "weder eingebaut noch im Ordner" in capsys.readouterr().err


def test_cli_kaputte_voreinstellung(vorlage, tmp_path, capsys):
    vor = tmp_path / "vor.json"
    vor.write_text("[]", encoding="utf-8")
    assert pk.main([str(vorlage), "--voreinstellung", str(vor)]) == 1
    assert "Voreinstellung vor.json" in capsys.readouterr().err


def _zwei_bilder(tmp_path):
    rot = tmp_path / "rot.png"
    pk.png_speichern(flaeche(4, 4, (250, 10, 10)), rot)
    gruen = tmp_path / "gruen.png"
    pk.png_speichern(flaeche(4, 2, (10, 240, 10)), gruen)
    return rot, gruen


def test_cli_gemeinsame_palette(tmp_path, capsys):
    rot, gruen = _zwei_bilder(tmp_path)
    palette = tmp_path / "gemeinsam.hex"
    code = pk.main(
        [str(rot), str(gruen), "--block", "1", "--farben", "4", "--gemeinsame-palette",
         "-o", str(tmp_path), "--palette-speichern", str(palette)]
    )  # fmt: skip
    assert code == 0
    assert "Gemeinsame Palette: 2 Farben" in capsys.readouterr().out
    assert len(pk.palette_laden(palette).farben) == 2


def test_cli_gemeinsame_palette_ueberspringt_kaputte(tmp_path, capsys):
    rot, _ = _zwei_bilder(tmp_path)
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"kein Bild")
    code = pk.main([str(rot), str(kaputt), "--block", "1", "--gemeinsame-palette", "-o",
                    str(tmp_path)])  # fmt: skip
    assert code == 1
    ausgabe = capsys.readouterr()
    assert "Fehler bei" in ausgabe.err and "rot_pixelkorn.png" in ausgabe.out
    assert pk.main([str(kaputt), "--block", "1", "--gemeinsame-palette"]) == 1


@pytest.mark.parametrize(
    ("zusatz", "teil"),
    [
        (["--profil", "cga"], "--gemeinsame-palette geht nur"),
        (["--nur-sheet"], "--nur-sheet braucht --sheet"),
        (["--sheet", "{tmp}/s.gif"], "--sheet braucht die Endung .png"),
    ],
)
def test_cli_stapel_fehlbedienung(vorlage, tmp_path, capsys, zusatz, teil):
    zusatz = [z.format(tmp=tmp_path) for z in zusatz]
    with pytest.raises(SystemExit) as info:
        pk.main([str(vorlage), "--breite", "4", "--gemeinsame-palette", *zusatz])
    assert info.value.code == 2
    assert teil in capsys.readouterr().err


def test_cli_palette_speichern_bei_mehreren_ohne_gemeinsame(tmp_path, capsys):
    rot, gruen = _zwei_bilder(tmp_path)
    with pytest.raises(SystemExit):
        pk.main([str(rot), str(gruen), "--block", "1", "-o", str(tmp_path),
                 "--palette-speichern", str(tmp_path / "p.hex")])  # fmt: skip
    assert "--gemeinsame-palette" in capsys.readouterr().err


def test_cli_sprite_sheet(tmp_path, capsys):
    rot, gruen = _zwei_bilder(tmp_path)
    sheet = tmp_path / "sheet.png"
    code = pk.main(
        [str(rot), str(gruen), "--block", "1", "--skalieren", "2", "--sheet", str(sheet),
         "--sheet-abstand", "1", "--nur-sheet"]
    )  # fmt: skip
    assert code == 0
    assert not (tmp_path / "rot_pixelkorn.png").exists()
    assert pk.bild_laden(sheet).shape == (8, 8 + 1 + 8, 4)
    daten = json.loads((tmp_path / "sheet.json").read_text(encoding="utf-8"))
    assert daten["bild"] == "sheet.png"
    assert daten["bilder"] == [
        {"name": "rot", "x": 0, "y": 0, "breite": 8, "hoehe": 8},
        {"name": "gruen", "x": 9, "y": 0, "breite": 4, "hoehe": 8},
    ]
    assert "Koordinaten ->" in capsys.readouterr().out


def test_cli_sheet_zu_gross(tmp_path, capsys):
    rot, gruen = _zwei_bilder(tmp_path)
    code = pk.main(
        [str(rot), str(gruen), "--block", "1", "--skalieren", "64", "--sheet",
         str(tmp_path / "s.png"), "--sheet-spalten", "1", "--sheet-abstand", "256",
         "-o", str(tmp_path)]
    )  # fmt: skip
    assert code == 0  # 2 × 256 + 256 = 768 px passt
    code = pk.main(
        [str(rot)] * 40 + ["--block", "1", "--skalieren", "64", "--sheet",
         str(tmp_path / "t.png"), "--sheet-spalten", "1", "--nur-sheet"]
    )  # fmt: skip
    assert code == 1
    assert "Sprite-Sheet nicht gespeichert" in capsys.readouterr().err
    assert not (tmp_path / "t.png").exists()


def test_cli_stapelgrenze(vorlage, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(pk, "MAX_STAPEL", 2)
    assert pk.main([str(vorlage)] * 2 + ["--block", "1", "-o", str(tmp_path)]) == 0
    with pytest.raises(SystemExit) as info:
        pk.main([str(vorlage)] * 3 + ["--block", "1"])
    assert info.value.code == 2
    assert "höchstens 2 Eingaben" in capsys.readouterr().err


# ----------------------------------------------------------- Funde der Prüfung


@pytest.mark.parametrize(
    ("angabe", "netz"),
    [
        ("\\\\rechner\\freigabe\\p.gpl", True),
        ("//rechner/freigabe/p.gpl", True),
        ("\\\\?\\C:\\p.gpl", True),
        ("\\/rechner/p.gpl", True),
        ("C:\\paletten\\p.gpl", False),
        ("paletten/p.gpl", False),
        ("\\paletten\\p.gpl", False),
        ("", False),
    ],
)
def test_netzwerkpfade_erkennen(angabe, netz):
    assert pk.netzwerkpfad(angabe) is netz


def test_voreinstellung_mit_netzwerkpfad_wird_abgelehnt(tmp_path):
    pfad = tmp_path / "v.json"
    daten = {"format": 1, "name": "a", "werte": {"palette_pfad": "\\\\rechner\\x.gpl"}}
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler, match="kein Netzwerkpfad"):
        pk.voreinstellung_laden(pfad)
    with pytest.raises(pk.PixelkornFehler, match="kein Netzwerkpfad"):
        pk.voreinstellung_speichern(_vor(palette_pfad="//rechner/x.gpl"), tmp_path / "w.json")


def test_unbekannte_werte_werden_gemeldet(tmp_path):
    pfad = tmp_path / "v.json"
    werte = {"saetigung": 50, **{f"x{i}": 1 for i in range(11)}}
    pfad.write_text(json.dumps({"format": 1, "name": "Neu", "werte": werte}), encoding="utf-8")
    vor = pk.voreinstellung_laden(pfad)
    assert vor.unbekannt[0] == "saetigung" and len(vor.unbekannt) == 12
    de, en = pk.unbekannt_text(vor)
    assert de.startswith("Voreinstellung „Neu“: unbekannte Werte ignoriert: saetigung, x0")
    assert de.endswith("x8 und 2 weitere.") and en.endswith("x8 and 2 more.")
    assert pk.unbekannt_text(_vor()) is None


def test_cli_meldet_unbekannte_werte_und_rechnet(vorlage, tmp_path, capsys):
    pfad = tmp_path / "v.json"
    daten = {"format": 1, "name": "N", "werte": {"breite": "4", "saetigung": 50}}
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    assert pk.main([str(vorlage), "--voreinstellung", str(pfad), "-o", str(tmp_path)]) == 0
    assert "Hinweis: Voreinstellung „N“: unbekannte Werte ignoriert: saetigung" in (
        capsys.readouterr().err
    )


def test_cli_profilordner_nicht_lesbar(vorlage, tmp_path, monkeypatch, capsys):
    def verweigert(_pfad):
        raise PermissionError("Zugriff verweigert")

    monkeypatch.setattr(pk.os, "scandir", verweigert)
    vor = _voreinstellung(tmp_path, profil="mini", raster_modus="einpassen")
    assert pk.main([str(vorlage), "--voreinstellung", str(vor)]) == 1
    assert "nicht lesbar (Zugriff verweigert)" in capsys.readouterr().err


def test_cli_fehlender_profilordner(vorlage, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pk, "PROFIL_ORDNER", str(tmp_path / "gibts-nicht"))
    vor = _voreinstellung(tmp_path, profil="mini", raster_modus="einpassen")
    assert pk.main([str(vorlage), "--voreinstellung", str(vor)]) == 1
    assert "weder eingebaut noch im Ordner" in capsys.readouterr().err


def test_cli_profilkennung_mit_pfadanteil(vorlage, tmp_path, monkeypatch, capsys):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    eigen = pk.profil_aus_daten(
        {"format": 1, "name": "Mini", "modi": [{"name": "m", "breite": 4, "hoehe": 4,
                                                "palette": ["000000", "ffffff"]}]},
        "mini",
    )  # fmt: skip
    pk.profil_speichern(eigen, tmp_path / "mini.json")  # außerhalb des Ordners
    monkeypatch.setattr(pk, "PROFIL_ORDNER", str(ordner))
    vor = _voreinstellung(tmp_path, profil="../mini", raster_modus="einpassen")
    assert pk.main([str(vorlage), "--voreinstellung", str(vor)]) == 1
    assert "weder eingebaut noch im Ordner" in capsys.readouterr().err


def test_cli_gemeinsame_palette_scheitert_sauber(tmp_path, monkeypatch, capsys):
    rot, _ = _zwei_bilder(tmp_path)

    def scheitert(*_a, **_k):
        raise pk.PixelkornFehler("geht nicht", "fails")

    monkeypatch.setattr(pk, "gemeinsame_palette", scheitert)
    assert pk.main([str(rot), "--block", "1", "--gemeinsame-palette"]) == 1
    assert "Fehler: geht nicht" in capsys.readouterr().err


def test_cli_gemeinsame_palette_wirkt_auf_alle_bilder(tmp_path):
    eins = np.zeros((2, 2, 4), np.uint8)
    eins[...] = rgba(250, 10, 10)
    eins[1] = rgba(120, 0, 0)
    zwei = np.zeros((2, 2, 4), np.uint8)
    zwei[...] = rgba(10, 10, 250)
    zwei[1] = rgba(0, 0, 120)
    pfade = []
    for name, bild in (("eins", eins), ("zwei", zwei)):
        pfade.append(tmp_path / f"{name}.png")
        pk.png_speichern(bild, pfade[-1])

    def farben(argv, ordner):
        ordner.mkdir()
        assert pk.main([*map(str, pfade), "--block", "1", "--farben", "2", "-o", str(ordner),
                        *argv]) == 0  # fmt: skip
        return {
            tuple(f)
            for datei in ordner.iterdir()
            for f in pk.bild_laden(datei)[..., :3].reshape(-1, 3).tolist()
        }

    assert len(farben([], tmp_path / "einzeln")) == 4
    assert len(farben(["--gemeinsame-palette"], tmp_path / "gemeinsam")) == 2


@pytest.mark.parametrize("belegt", ["sheet.png", "sheet.json"])
def test_cli_sheet_und_koordinaten_behalten_denselben_namen(tmp_path, belegt):
    rot, gruen = _zwei_bilder(tmp_path)
    (tmp_path / belegt).write_bytes(b"alt")
    sheet = tmp_path / "sheet.png"
    assert (
        pk.main([str(rot), str(gruen), "--block", "1", "--sheet", str(sheet), "--nur-sheet"]) == 0
    )
    assert (tmp_path / belegt).read_bytes() == b"alt"
    assert (tmp_path / "sheet_2.png").exists()
    daten = json.loads((tmp_path / "sheet_2.json").read_text(encoding="utf-8"))
    assert daten["bild"] == "sheet_2.png"
    assert not (tmp_path / ("sheet.json" if belegt == "sheet.png" else "sheet.png")).exists()


def test_cli_sheet_namen_eindeutig(tmp_path):
    for ordner in ("a", "b"):
        (tmp_path / ordner).mkdir()
        pk.png_speichern(flaeche(2, 2, (200, 0, 0)), tmp_path / ordner / "x.png")
    sheet = tmp_path / "s.png"
    argv = [str(tmp_path / "a" / "x.png"), str(tmp_path / "b" / "x.png"), "--block", "1"]
    assert pk.main([*argv, "--sheet", str(sheet), "--nur-sheet"]) == 0
    daten = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    assert [b["name"] for b in daten["bilder"]] == ["x", "x_2"]


def test_cli_sheet_mit_einzelbildern_und_kaputter_datei(tmp_path, capsys):
    rot, _ = _zwei_bilder(tmp_path)
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"kein Bild")
    ziel = tmp_path / "aus"
    ziel.mkdir()
    sheet = tmp_path / "s.png"
    code = pk.main([str(rot), str(kaputt), "--block", "1", "-o", str(ziel), "--sheet",
                    str(sheet), "--indiziert"])  # fmt: skip
    assert code == 1
    assert (ziel / "rot_pixelkorn.png").exists()
    with Image.open(sheet) as datei:
        assert datei.mode == "P" and datei.size == (4, 4)
    daten = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    assert [b["name"] for b in daten["bilder"]] == ["rot"]
    assert "Fehler bei" in capsys.readouterr().err


def test_cli_koordinaten_nicht_speicherbar(tmp_path, monkeypatch, capsys):
    rot, _ = _zwei_bilder(tmp_path)

    def scheitert(_daten, _pfad):
        raise OSError("Platte voll")

    monkeypatch.setattr(pk, "sheet_json_speichern", scheitert)
    sheet = tmp_path / "s.png"
    assert pk.main([str(rot), "--block", "1", "--sheet", str(sheet), "--nur-sheet"]) == 1
    assert "Koordinaten nicht gespeichert" in capsys.readouterr().err
    assert sheet.exists() and not (tmp_path / "s.json").exists()


def test_cli_nur_sheet_erlaubt_ausgabedatei_bei_mehreren(tmp_path, capsys):
    rot, gruen = _zwei_bilder(tmp_path)
    datei = str(tmp_path / "egal.png")
    argv = [str(rot), str(gruen), "--block", "1", "-o", datei]
    assert pk.main([*argv, "--sheet", str(tmp_path / "s.png"), "--nur-sheet"]) == 0
    with pytest.raises(SystemExit):
        pk.main(argv)
    assert "muss --ausgabe ein vorhandener Ordner sein" in capsys.readouterr().err


def test_cli_pixelform_aus_voreinstellung(vorlage, tmp_path, capsys):
    modus = pk.profil_finden("cga:1")[1]
    vor = _voreinstellung(
        tmp_path, profil="cga", profil_modus=1, raster_modus="einpassen", skalieren="1",
        bildschirm=True,
    )  # fmt: skip
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--voreinstellung", str(vor), "-o", str(ziel)]) == 0
    roh = tmp_path / "roh.png"
    assert pk.main([str(vorlage), "--profil", "cga:1", "--skalieren", "1", "-o", str(roh)]) == 0
    fx, fy = pk.bildschirm_faktoren(modus.pixelform, 1)
    h, w = pk.bild_laden(roh).shape[:2]
    assert pk.bild_laden(ziel).shape[:2] == (h * fy, w * fx)
    capsys.readouterr()
    ohne = _voreinstellung(tmp_path, breite="4", skalieren="1", bildschirm=True)
    ziel2 = tmp_path / "aus2.png"
    assert pk.main([str(vorlage), "--voreinstellung", str(ohne), "-o", str(ziel2)]) == 0
    assert pk.bild_laden(ziel2).shape[:2] == (4, 4)
    assert "Hinweis: Die Pixelform des Systems aus der Voreinstellung gilt nur" in (
        capsys.readouterr().err
    )


def _angaben(argv):
    args = pk._parser().parse_args(argv)
    return pk._angaben_einstellungen(args, pk._gegebene_angaben(argv))[0]


GEGENWERTE = {
    "helligkeit": 150, "kontrast": 60, "saettigung": 30, "schaerfe": 180,
    "verkleinern": "mehrheit", "dithering": "atkinson", "dither_staerke": 40,
    "transparenz_an": True, "transparenz": 50, "einzelpixel": True, "umriss_an": True,
    "umriss_farbe": "#ff0000", "umriss_erweitern": True,
}  # fmt: skip


@pytest.mark.parametrize(
    ("angabe", "feld"),
    [
        (["--helligkeit", "0.8"], "helligkeit"),
        (["--kontrast", "1.2"], "kontrast"),
        (["--saettigung", "0.7"], "saettigung"),
        (["--schaerfe", "0.9"], "schaerfe"),
        (["--verkleinern", "mittelwert"], "verkleinern"),
        (["--seed", "7"], "seed"),
        (["--dithering", "bayer2"], "dithering"),
        (["--dither-staerke", "50"], "dither_staerke"),
        (["--transparenz", "200"], "transparenz_schwelle"),
        (["--umriss", "#00ff00"], "umriss_farbe"),
    ],
)
def test_cli_angabe_ueberschreibt_voreinstellung(tmp_path, angabe, feld):
    vor = str(_voreinstellung(tmp_path, **GEGENWERTE))
    mit = _angaben(["x.png", "--voreinstellung", vor, *angabe])
    nur_vor = _angaben(["x.png", "--voreinstellung", vor])
    nur_cli = _angaben(["x.png", "--breite", "64", *angabe])
    assert getattr(mit, feld) == getattr(nur_cli, feld) != getattr(nur_vor, feld)


def test_cli_schalter_ueberschreiben_nicht_still(tmp_path):
    vor = str(_voreinstellung(tmp_path, **GEGENWERTE))
    e = _angaben(["x.png", "--voreinstellung", vor, "--breite", "8"])
    assert (e.dithering, e.dither_staerke, e.verkleinern) == ("atkinson", 0.4, "mehrheit")
    assert e.einzelpixel and e.umriss_erweitern and e.transparenz_schwelle == 50
    assert (
        e.umriss_farbe == _angaben(["x.png", "--breite", "8", "--umriss", "#ff0000"]).umriss_farbe
    )
    assert e.ziel_breite == 8
    aus = _angaben(["x.png", "--breite", "8"])
    assert not aus.einzelpixel and aus.dithering == "aus"
    an = _angaben(["x.png", "--voreinstellung", vor, "--einzelpixel", "--umriss-erweitern"])
    assert an.einzelpixel and an.umriss_erweitern


@pytest.mark.parametrize(
    ("werte", "erwartet"),
    [
        ({"raster_modus": "hoehe", "hoehe": "2"}, (2, 2)),
        ({"raster_modus": "block", "block": "8"}, (4, 4)),
        ({"raster_modus": "auto", "farben": "256"}, (12, 16)),
    ],
)
def test_cli_raster_modi_aus_voreinstellung(vorlage, tmp_path, werte, erwartet):
    if werte["raster_modus"] == "auto":
        # Pseudo-Pixel-Art aus 5 × 5 großen Zellen, wie in test_kommandozeile.
        zellen = np.random.default_rng(5).integers(0, 256, (12, 16, 3), dtype=np.uint8)
        gross = np.repeat(np.repeat(zellen, 5, axis=0), 5, axis=1)
        alpha = np.full((60, 80, 1), 255, np.uint8)
        pk.png_speichern(np.concatenate([gross, alpha], axis=-1), vorlage)
    vor = _voreinstellung(tmp_path, skalieren="1", **werte)
    ziel = tmp_path / "aus.png"
    assert pk.main([str(vorlage), "--voreinstellung", str(vor), "-o", str(ziel)]) == 0
    assert pk.bild_laden(ziel).shape[:2] == erwartet


def test_cli_raster_angabe_behaelt_profil_der_voreinstellung(tmp_path):
    vor = str(_voreinstellung(tmp_path, profil="cga", profil_modus=1, raster_modus="einpassen"))
    e = _angaben(["x.png", "--voreinstellung", vor, "--breite", "16"])
    assert e.modus is pk.profil_finden("cga:1")[1] and e.ziel_breite == 16


# ----------------------------------------------------- Oberfläche: Voreinstellungen


def _ablegen(ui_modul, ordner, name, **werte):
    return ui_modul.voreinstellung_ablegen(name, _vor(**werte).werte, ordner, [])


def test_voreinstellungen_sammeln_sortiert_und_meldet(ui_modul, tmp_path):
    ordner = tmp_path / "voreinstellungen"
    assert ui_modul.voreinstellungen_sammeln(ordner) == ([], [])
    _ablegen(ui_modul, ordner, "beta").rename(ordner / "0.json")  # Dateiname ≠ Reihenfolge
    _ablegen(ui_modul, ordner, "Alpha")
    (ordner / "kaputt.json").write_text("{", encoding="utf-8")
    (ordner / "notiz.txt").write_text("x", encoding="utf-8")
    (ordner / "ordner.json").mkdir()
    liste, fehler = ui_modul.voreinstellungen_sammeln(ordner)
    assert [v.name for _d, v in liste] == ["Alpha", "beta"]
    assert [d.name for d, _v in liste] == ["alpha.json", "0.json"]
    assert len(fehler) == 1 and "kaputt.json" in fehler[0].text("de")


def test_voreinstellungen_ordner_nicht_lesbar(ui_modul, tmp_path, monkeypatch):
    def verweigert(_pfad):
        raise PermissionError("Zugriff verweigert")

    monkeypatch.setattr(ui_modul.os, "scandir", verweigert)
    liste, fehler = ui_modul.voreinstellungen_sammeln(tmp_path)
    assert liste == [] and "Zugriff verweigert" in fehler[0].text("de")


def test_voreinstellungen_ordner_voll(ui_modul, tmp_path, monkeypatch):
    ordner = tmp_path / "v"
    _ablegen(ui_modul, ordner, "a")
    _ablegen(ui_modul, ordner, "b")
    monkeypatch.setattr(ui_modul, "MAX_ORDNER_EINTRAEGE", 1)
    liste, fehler = ui_modul.voreinstellungen_sammeln(ordner)
    assert len(liste) == 1 and "mehr als 1 Einträge" in fehler[0].text("de")
    with pytest.raises(pk.PixelkornFehler, match="mehr als 1"):
        ui_modul.voreinstellung_ablegen("c", {}, ordner, liste)


def test_voreinstellung_ablegen_waehlt_freien_namen(ui_modul, tmp_path):
    ordner = tmp_path / "v"
    erste = _ablegen(ui_modul, ordner, "  Mein Stil  ", farben="8")
    assert erste.name == "mein-stil.json"
    assert pk.voreinstellung_laden(erste).name == "Mein Stil"
    vorhanden = ui_modul.voreinstellungen_sammeln(ordner)[0]
    (ordner / "anderer.json").write_bytes(erste.read_bytes())
    zweite = ui_modul.voreinstellung_ablegen("Mein-Stil!", {}, ordner, vorhanden)
    assert zweite.name == "mein-stil-2.json"


def test_voreinstellung_ablegen_ueberschreibt_keine_fremde_datei(ui_modul, tmp_path):
    ordner = tmp_path / "v"
    ordner.mkdir()
    (ordner / "probe.json").write_text("{", encoding="utf-8")  # kaputt, also nicht gelesen
    (ordner / "probe-2.JSON").write_text("{}", encoding="utf-8")
    vorhanden = ui_modul.voreinstellungen_sammeln(ordner)[0]
    assert ui_modul.voreinstellung_ablegen("Probe", {}, ordner, vorhanden).name == "probe-3.json"
    assert (ordner / "probe.json").read_text(encoding="utf-8") == "{"


def test_voreinstellung_ablegen_ersetzt_gleichen_namen(ui_modul, tmp_path):
    ordner = tmp_path / "v"
    pfad = _ablegen(ui_modul, ordner, "Stil", farben="8")
    vorhanden = ui_modul.voreinstellungen_sammeln(ordner)[0]
    assert ui_modul.voreinstellung_datei(" stil ", vorhanden) == pfad
    assert ui_modul.voreinstellung_datei("anders", vorhanden) is None
    neu = ui_modul.voreinstellung_ablegen("STIL", {"farben": "32"}, ordner, vorhanden)
    assert neu == pfad and len(list(ordner.iterdir())) == 1
    gelesen = pk.voreinstellung_laden(pfad)
    assert (gelesen.name, gelesen.werte["farben"]) == ("STIL", "32")


def test_voreinstellung_ablegen_fehler(ui_modul, tmp_path, monkeypatch):
    ordner = tmp_path / "v"
    with pytest.raises(pk.PixelkornFehler, match="Name der Voreinstellung fehlt"):
        ui_modul.voreinstellung_ablegen("   ", {}, ordner, [])
    with pytest.raises(pk.PixelkornFehler, match="farben"):
        ui_modul.voreinstellung_ablegen("a", {"farben": 7}, ordner, [])
    assert not ordner.exists()
    _ablegen(ui_modul, ordner, "a")
    monkeypatch.setattr(ui_modul, "MAX_VOREINSTELLUNGEN", 1)
    vorhanden = ui_modul.voreinstellungen_sammeln(ordner)[0]
    with pytest.raises(pk.PixelkornFehler, match="schon 1 Voreinstellungen"):
        ui_modul.voreinstellung_ablegen("b", {}, ordner, vorhanden)
    ui_modul.voreinstellung_ablegen("A", {}, ordner, vorhanden)  # Ersetzen geht weiter


def test_voreinstellung_auspacken_laedt_palette_relativ(ui_modul, tmp_path):
    palette = pk.Palette(np.array([[1, 2, 3], [4, 5, 6]]), [], "Probe")
    pk.palette_speichern(palette, tmp_path / "probe.gpl")
    vor = _vor(farben_modus="palette", palette_pfad="probe.gpl")
    werte, geladen, hinweis = ui_modul.voreinstellung_auspacken(vor, tmp_path / "v.json")
    assert hinweis is None
    assert np.array_equal(geladen.farben, palette.farben)
    assert werte["palette_pfad"] == str(tmp_path / "probe.gpl")
    assert vor.werte["palette_pfad"] == "probe.gpl"  # die Voreinstellung bleibt unverändert
    ohne = ui_modul.voreinstellung_auspacken(_vor(), tmp_path / "v.json")
    assert ohne == (_vor().werte, None, None)


@pytest.mark.parametrize(
    ("werte", "fehler"),
    [
        ({"farben_modus": "palette"}, True),
        ({"farben_modus": "anzahl"}, False),
        ({"farben_modus": "palette", "profil": "cga"}, False),
    ],
)
def test_voreinstellung_auspacken_fehlende_palette(ui_modul, tmp_path, werte, fehler):
    vor = _vor(palette_pfad="fehlt.gpl", **werte)
    if fehler:
        with pytest.raises(pk.PixelkornFehler, match="„Test“: Die Palette ließ sich nicht laden"):
            ui_modul.voreinstellung_auspacken(vor, tmp_path / "v.json")
        return
    ausgepackt, palette, hinweis = ui_modul.voreinstellung_auspacken(vor, tmp_path / "v.json")
    assert palette is None and ausgepackt["palette_pfad"] == ""
    assert "Palette der Voreinstellung ließ sich nicht laden" in hinweis.text("de")
    assert "fehlt.gpl" in hinweis.text("de") and "could not be loaded" in hinweis.text("en")


# ----------------------------------------------------------------- Stapel in der Oberfläche


def _auftrag(ui_modul, eingaben, ordner, **felder):
    felder.setdefault("einstellungen", pk.Einstellungen(block=1))
    return ui_modul.StapelAuftrag(list(eingaben), ordner, **felder)


def test_stapel_speichert_jedes_bild_und_meldet(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    schritte = []
    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot, gruen], ziel), lambda *s: schritte.append(s)
    )
    assert [p.name for p in bericht.gespeichert] == ["rot_pixelkorn.png", "gruen_pixelkorn.png"]
    assert bericht.fehler == [] and bericht.sheet is None and not bericht.abgebrochen
    assert schritte == [("bild", 1, 2), ("bild", 2, 2)]
    assert pk.bild_laden(ziel / "gruen_pixelkorn.png").shape == (4, 2, 4)


def test_stapel_laesst_vorhandene_dateien_stehen(ui_modul, tmp_path):
    rot, _ = _zwei_bilder(tmp_path)
    vorhanden = tmp_path / "rot_pixelkorn.png"
    vorhanden.write_bytes(b"alt")
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot], tmp_path))
    assert vorhanden.read_bytes() == b"alt"
    assert [p.name for p in bericht.gespeichert] == ["rot_pixelkorn_2.png"]


def test_stapel_kaputte_datei_betrifft_nur_sich(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"kein Bild")
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot, kaputt, gruen], tmp_path))
    assert len(bericht.gespeichert) == 2
    assert [name for name, _ in bericht.fehler] == ["kaputt.png"]
    assert isinstance(bericht.fehler[0][1], pk.PixelkornFehler)


def test_stapel_unerwarteter_fehler_wird_protokolliert(ui_modul, tmp_path, monkeypatch, caplog):
    rot, gruen = _zwei_bilder(tmp_path)
    echt = pk.verarbeiten

    def verarbeiten(bild, e, erkannt=None):
        if bild[0, 0, 0] > 200:  # das rote Bild
            raise RuntimeError("Fehler im Kern")
        return echt(bild, e, erkannt)

    monkeypatch.setattr(pk, "verarbeiten", verarbeiten)
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot, gruen], tmp_path))
    assert [p.name for p in bericht.gespeichert] == ["gruen_pixelkorn.png"]
    assert [name for name, _ in bericht.fehler] == ["rot.png"]
    assert "rot.png" in caplog.text
    assert "pixelkorn_fehler.log" in ui_modul.fehler_meldung(bericht.fehler[0][1], "de")


def test_stapel_abbrechen_vor_dem_naechsten_bild(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    signal = ui_modul.threading.Event()
    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot, gruen], tmp_path, ausgabe="beides"),
        lambda *_s: signal.set(),
        signal,
    )
    assert bericht.abgebrochen and len(bericht.gespeichert) == 1 and bericht.sheet is None
    assert not (tmp_path / ui_modul.STAPEL_SHEET_NAME).exists()


def test_stapel_abbrechen_waehrend_der_palette(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    signal = ui_modul.threading.Event()
    schritte = []

    def melden(*schritt):
        schritte.append(schritt)
        signal.set()

    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot, gruen], tmp_path, gemeinsam=True), melden, signal
    )
    assert bericht.abgebrochen and bericht.gespeichert == []
    assert schritte == [("palette", 1, 2)]


def test_stapel_gemeinsame_palette(ui_modul, tmp_path):
    pfade = []
    for name, hell, dunkel in (
        ("eins", (250, 10, 10), (120, 0, 0)),
        ("zwei", (10, 10, 250), (0, 0, 120)),
    ):
        bild = np.zeros((2, 2, 4), np.uint8)
        bild[...] = rgba(*hell)
        bild[1] = rgba(*dunkel)
        pfade.append(tmp_path / f"{name}.png")
        pk.png_speichern(bild, pfade[-1])
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"x")

    def farben(gemeinsam, ordner):
        ordner.mkdir()
        schritte = []
        auftrag = _auftrag(
            ui_modul,
            [*pfade, kaputt],
            ordner,
            einstellungen=pk.Einstellungen(block=1, farben=2),
            gemeinsam=gemeinsam,
        )
        bericht = ui_modul.stapel_ausfuehren(auftrag, lambda *s: schritte.append(s))
        assert [name for name, _ in bericht.fehler] == ["kaputt.png"]
        alle = {
            tuple(f)
            for p in bericht.gespeichert
            for f in pk.bild_laden(p)[..., :3].reshape(-1, 3).tolist()
        }
        return alle, schritte

    einzeln, _ = farben(False, tmp_path / "einzeln")
    gemeinsam, schritte = farben(True, tmp_path / "gemeinsam")
    assert len(einzeln) == 4 and len(gemeinsam) == 2
    # Die kaputte Datei fällt schon bei der Palette heraus und wird nur einmal gemeldet.
    assert schritte[:3] == [("palette", 1, 3), ("palette", 2, 3), ("palette", 3, 3)]
    assert schritte[3:] == [("bild", 1, 2), ("bild", 2, 2)]


def test_stapel_gemeinsame_palette_scheitert_sauber(ui_modul, tmp_path, monkeypatch):
    rot, _ = _zwei_bilder(tmp_path)

    def scheitert(*_a):
        raise pk.PixelkornFehler("kaputt", "broken")

    monkeypatch.setattr(pk, "gemeinsame_palette", scheitert)
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot], tmp_path, gemeinsam=True))
    assert bericht.gespeichert == [] and [name for name, _ in bericht.fehler] == [""]


def test_stapel_sprite_sheet_mit_einzelbildern(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    (tmp_path / "b").mkdir()
    zweites_rot = tmp_path / "b" / "rot.png"
    pk.png_speichern(flaeche(2, 2, (250, 10, 10)), zweites_rot)
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    auftrag = _auftrag(
        ui_modul, [rot, gruen, zweites_rot], ziel, ausgabe="beides", spalten=2, abstand=1
    )
    schritte = []
    bericht = ui_modul.stapel_ausfuehren(auftrag, lambda *s: schritte.append(s))
    assert bericht.sheet == ziel / "sprite-sheet.png" and schritte[-1] == ("sheet", 3, 3)
    assert len(bericht.gespeichert) == 3
    daten = json.loads((ziel / "sprite-sheet.json").read_text(encoding="utf-8"))
    assert [b["name"] for b in daten["bilder"]] == ["rot", "gruen", "rot_2"]
    assert pk.bild_laden(bericht.sheet).shape[:2] == (4 + 1 + 4, 4 + 1 + 4)


def test_stapel_nur_sprite_sheet(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    (ziel / "sprite-sheet.json").write_text("fremd", encoding="utf-8")
    auftrag = _auftrag(
        ui_modul, [rot, gruen], ziel, ausgabe="sheet", faktoren=(2, 3), indiziert=True
    )
    bericht = ui_modul.stapel_ausfuehren(auftrag)
    assert bericht.gespeichert == [] and bericht.sheet == ziel / "sprite-sheet_2.png"
    assert (ziel / "sprite-sheet_2.json").exists()
    assert (ziel / "sprite-sheet.json").read_text(encoding="utf-8") == "fremd"
    with Image.open(bericht.sheet) as bild:
        assert bild.mode == "P" and bild.size == (2 * 4 * 2, 4 * 3)


def test_stapel_einzelbilder_vergroessert_und_indiziert(ui_modul, tmp_path):
    rot, _ = _zwei_bilder(tmp_path)
    auftrag = _auftrag(ui_modul, [rot], tmp_path, faktoren=(2, 3), indiziert=True)
    bericht = ui_modul.stapel_ausfuehren(auftrag)
    with Image.open(bericht.gespeichert[0]) as bild:
        assert bild.mode == "P" and bild.size == (8, 12)


def test_stapel_sheet_zu_gross_behaelt_einzelbilder(ui_modul, tmp_path, monkeypatch):
    rot, gruen = _zwei_bilder(tmp_path)
    monkeypatch.setattr(pk, "MAX_SHEET_SEITE", 5)
    auftrag = _auftrag(ui_modul, [rot, gruen], tmp_path, ausgabe="beides")
    bericht = ui_modul.stapel_ausfuehren(auftrag)
    assert len(bericht.gespeichert) == 2 and bericht.sheet is None
    assert [name for name, _ in bericht.fehler] == [ui_modul.STAPEL_SHEET_NAME]
    assert not (tmp_path / "sprite-sheet.png").exists()


def test_stapel_koordinaten_nicht_speicherbar(ui_modul, tmp_path, monkeypatch):
    rot, _ = _zwei_bilder(tmp_path)

    def scheitert(_daten, _pfad):
        raise OSError("Platte voll")

    monkeypatch.setattr(pk, "sheet_json_speichern", scheitert)
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot], tmp_path, ausgabe="sheet"))
    assert bericht.sheet is None
    fehler = bericht.fehler[0][1]
    assert isinstance(fehler, pk.PixelkornFehler) and isinstance(fehler.__cause__, OSError)
    # Die Meldung nennt das stehen gebliebene Sheet und den Grund.
    assert "sprite-sheet.png" in fehler.text("de") and "Platte voll" in fehler.text("de")
    # Das geschriebene Sheet bleibt, die leere Reservierung der Koordinaten nicht.
    assert (tmp_path / "sprite-sheet.png").exists()
    assert not (tmp_path / "sprite-sheet.json").exists()


def test_stapel_aufnehmen(ui_modul, tmp_path, monkeypatch):
    rot, gruen = _zwei_bilder(tmp_path)
    text = tmp_path / "notiz.txt"
    text.write_text("x", encoding="utf-8")
    ordner = tmp_path / "ordner.png"
    ordner.mkdir()
    gross = tmp_path / "ROT.PNG"
    liste, keine, zu_viele = ui_modul.stapel_aufnehmen([rot], [gross, gruen, text, ordner, rot])
    # Windows unterscheidet Groß- und Kleinschreibung nicht: ROT.PNG ist rot.png.
    assert liste == [rot, gruen] and keine == 2 and zu_viele == 0
    monkeypatch.setattr(pk, "MAX_STAPEL", 1)
    liste, keine, zu_viele = ui_modul.stapel_aufnehmen([], [rot, gruen])
    assert liste == [rot] and zu_viele == 1


def test_fehler_meldung(ui_modul):
    assert ui_modul.fehler_meldung(pk.PixelkornFehler("de", "en"), "en") == "en"
    assert ui_modul.fehler_meldung(OSError("Platte voll"), "de") == "Platte voll"
    assert "pixelkorn_fehler.log" in ui_modul.fehler_meldung(ValueError("x"), "de")


def _vier_farben(tmp_path):
    """Zwei Bilder mit je zwei Farben: frei gerechnet vier Farben, gemeinsam zwei."""
    pfade = []
    for name, hell, dunkel in (
        ("eins", (250, 10, 10), (120, 0, 0)),
        ("zwei", (10, 10, 250), (0, 0, 120)),
    ):
        bild = np.zeros((2, 2, 4), np.uint8)
        bild[...] = rgba(*hell)
        bild[1] = rgba(*dunkel)
        pfade.append(tmp_path / f"{name}.png")
        pk.png_speichern(bild, pfade[-1])
    return pfade


def test_stapel_zielordner_fehlt_je_bild_ein_fehler(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot, gruen], tmp_path / "weg"))
    assert bericht.gespeichert == [] and not bericht.abgebrochen
    assert [name for name, _ in bericht.fehler] == ["rot.png", "gruen.png"]
    assert all(isinstance(f, OSError) for _, f in bericht.fehler)


def test_stapel_einzelbild_nicht_speicherbar_raeumt_auf(ui_modul, tmp_path, monkeypatch):
    rot, _ = _zwei_bilder(tmp_path)
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    platzhalter = ui_modul.Platzhalter()
    gemerkt = []

    def scheitert(_bild, pfad, _indiziert=False):
        gemerkt.append(platzhalter.alle())
        raise OSError("Platte voll")

    monkeypatch.setattr(pk, "png_speichern", scheitert)
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [rot], ziel), platzhalter=platzhalter)
    assert [name for name, _ in bericht.fehler] == ["rot.png"]
    # Während des Speicherns ist der Platzhalter vermerkt, danach nicht mehr – und weg.
    assert gemerkt == [[ziel / "rot_pixelkorn.png"]]
    assert platzhalter.alle() == [] and list(ziel.iterdir()) == []


def test_stapel_platzhalter_nach_erfolg_leer(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    platzhalter = ui_modul.Platzhalter()
    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot, gruen], tmp_path, ausgabe="beides"), platzhalter=platzhalter
    )
    assert len(bericht.gespeichert) == 2 and bericht.sheet is not None
    assert platzhalter.alle() == []


def test_platzhalter_merken_und_vergessen(ui_modul, tmp_path):
    p = ui_modul.Platzhalter()
    a, b = tmp_path / "a", tmp_path / "b"
    p.merken(b, a)
    assert p.alle() == [a, b]
    p.vergessen(a)
    assert p.alle() == [b]


def test_stapel_sheet_png_nicht_speicherbar(ui_modul, tmp_path, monkeypatch):
    rot, _ = _zwei_bilder(tmp_path)
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    echt = pk.png_speichern

    def scheitert(bild, pfad, indiziert=False):
        if pfad.name.startswith("sprite-sheet"):
            raise OSError("Platte voll")
        echt(bild, pfad, indiziert)

    monkeypatch.setattr(pk, "png_speichern", scheitert)
    platzhalter = ui_modul.Platzhalter()
    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot], ziel, ausgabe="beides"), platzhalter=platzhalter
    )
    assert bericht.sheet is None and isinstance(bericht.fehler[0][1], OSError)
    assert [p.name for p in ziel.iterdir()] == ["rot_pixelkorn.png"]
    assert platzhalter.alle() == []


def test_stapel_gemeinsam_alle_unlesbar(ui_modul, tmp_path, monkeypatch):
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"x")
    aufrufe = []
    monkeypatch.setattr(pk, "gemeinsame_palette", lambda *a, **k: aufrufe.append(a))
    auftrag = _auftrag(
        ui_modul, [kaputt], tmp_path, einstellungen=pk.Einstellungen(block=1, farben=2),
        gemeinsam=True,
    )  # fmt: skip
    bericht = ui_modul.stapel_ausfuehren(auftrag)
    assert [name for name, _ in bericht.fehler] == ["kaputt.png"]
    assert bericht.gespeichert == [] and aufrufe == []


def test_stapel_gemeinsame_palette_im_sheet(ui_modul, tmp_path):
    pfade = _vier_farben(tmp_path)
    einstellungen = pk.Einstellungen(block=1, farben=2)

    def farben(gemeinsam, ordner):
        ordner.mkdir()
        auftrag = _auftrag(
            ui_modul, pfade, ordner, einstellungen=einstellungen, gemeinsam=gemeinsam,
            ausgabe="sheet",
        )  # fmt: skip
        bericht = ui_modul.stapel_ausfuehren(auftrag)
        sheet = pk.bild_laden(bericht.sheet)
        sichtbar = sheet[..., 3] > 0
        return {tuple(f) for f in sheet[sichtbar][:, :3].tolist()}

    assert len(farben(False, tmp_path / "frei")) == 4
    assert len(farben(True, tmp_path / "gemeinsam")) == 2
    # Die Palette gilt nur für diesen Lauf; der Auftrag bleibt unverändert.
    assert einstellungen.palette is None


def test_stapel_sheet_ohne_gueltige_bilder(ui_modul, tmp_path):
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"x")
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    bericht = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [kaputt], ziel, ausgabe="sheet"))
    assert bericht.sheet is None and [name for name, _ in bericht.fehler] == ["kaputt.png"]
    assert list(ziel.iterdir()) == []
    leer = ui_modul.stapel_ausfuehren(_auftrag(ui_modul, [], ziel, ausgabe="beides"))
    assert leer == ui_modul.StapelBericht()


def test_stapel_abbruch_nach_dem_letzten_bild_baut_das_sheet(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    signal = ui_modul.threading.Event()

    def melden(art, nr, n):
        if art == "bild" and nr == n:
            signal.set()

    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot, gruen], tmp_path, ausgabe="sheet"), melden, signal
    )
    assert bericht.sheet is not None and not bericht.abgebrochen


def test_stapel_abbruch_vor_dem_start(ui_modul, tmp_path):
    rot, gruen = _zwei_bilder(tmp_path)
    signal = ui_modul.threading.Event()
    signal.set()
    schritte = []
    bericht = ui_modul.stapel_ausfuehren(
        _auftrag(ui_modul, [rot, gruen], tmp_path, ausgabe="beides"),
        lambda *s: schritte.append(s),
        signal,
    )
    assert bericht.abgebrochen and bericht.gespeichert == [] and bericht.sheet is None
    assert schritte == []


def test_stapel_aufnehmen_grenzfaelle(ui_modul, tmp_path, monkeypatch):
    rot, gruen = _zwei_bilder(tmp_path)
    foto = tmp_path / "FOTO.JPG"
    Image.fromarray(flaeche(2, 2, (1, 2, 3))[..., :3]).save(foto, "JPEG")
    assert ui_modul.stapel_aufnehmen([], [rot, rot]) == ([rot], 0, 0)
    assert ui_modul.stapel_aufnehmen([], [tmp_path / "fehlt.png"]) == ([], 1, 0)
    assert ui_modul.stapel_aufnehmen([rot], [foto]) == ([rot, foto], 0, 0)
    monkeypatch.setattr(pk, "MAX_STAPEL", 2)
    # Genau am Limit; ein Doppelter bei vollem Stapel zählt nicht als „zu viele“.
    assert ui_modul.stapel_aufnehmen([], [rot, gruen]) == ([rot, gruen], 0, 0)
    assert ui_modul.stapel_aufnehmen([rot, gruen], [rot]) == ([rot, gruen], 0, 0)


def test_stapel_aufnehmen_unerreichbarer_pfad(ui_modul, tmp_path, monkeypatch):
    rot, gruen = _zwei_bilder(tmp_path)
    echt = Path.is_file

    def is_file(self):
        if self.name == "rot.png":
            raise OSError("Netzlaufwerk weg")
        return echt(self)

    monkeypatch.setattr(Path, "is_file", is_file)
    assert ui_modul.stapel_aufnehmen([], [rot, gruen]) == ([gruen], 1, 0)

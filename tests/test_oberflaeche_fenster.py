"""Das Fenster selbst: Laden, Rechnen im Hintergrund, Umschalten, Speichern.

Ohne Bildschirm werden diese Tests übersprungen; mit PIXELKORN_UI_PFLICHT=1
(z. B. in CI) wird daraus ein Fehler.
"""

import dataclasses
import itertools
import json
import logging
import sys
import time
import tkinter as tk
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import tk_starten
from PIL import Image

import pixelkern as pk


def warten(wurzel, bedingung, sekunden=30.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        wurzel.update()
        if bedingung():
            return
        time.sleep(0.01)
    pytest.fail("Zeitüberschreitung beim Warten auf das Fenster")


def ruhen(wurzel, sekunden):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        wurzel.update()
        time.sleep(0.01)


@pytest.fixture(autouse=True)
def nachfragen(ui, monkeypatch):
    """Modale Fragen würden die Tests anhalten: Stattdessen wird jede Frage notiert und
    ohne Speichern weitergemacht. Tests der Nachfrage setzen ``antwort`` selbst
    (None heißt Abbrechen)."""
    protokoll = {"fragen": [], "antwort": "weiter"}

    def fragen(_app, titel, inhalt, antworten):
        protokoll["fragen"].append((titel, inhalt, [w for w, _s in antworten]))
        if protokoll["antwort"] != "weiter":
            return protokoll["antwort"]
        return next(w for w, _s in antworten if w in ("verwerfen", "leeren", "ersetzen"))

    monkeypatch.setattr(ui.App, "_fragen", fragen)
    return protokoll


@pytest.fixture
def vorlage_pfad(tmp_path, vier_felder):
    pfad = tmp_path / "felder.png"
    pk.png_speichern(pk.vergroessern(vier_felder, 4), pfad)
    return pfad


@pytest.fixture
def zaehler(ui, monkeypatch):
    """Zählt Rechnungen; muss vor dem Anlegen der App gesetzt sein."""
    aufrufe = []
    echt = ui.rechnen

    def zaehlen(auftrag):
        aufrufe.append(auftrag)
        return echt(auftrag)

    monkeypatch.setattr(ui, "rechnen", zaehlen)
    return aufrufe


@pytest.fixture
def app(ui, tk_wurzel, zaehler):
    tk_wurzel.geometry("1100x760+20+20")
    anwendung = ui.App(tk_wurzel, ablage_aktiv=False)
    anwendung.sprache = "de"
    anwendung._aufbauen()
    # Die Testvorlage ist 32 Pixel breit; die Vorgabe 64 wäre größer.
    anwendung.vars["breite"].set("4")
    tk_wurzel.update()
    return anwendung


def fertig(app):
    return app.status[0] in ("fertig", "fehler")


def laden_und_warten(app, pfad):
    app.laden(pfad)
    warten(app.root, lambda: fertig(app))
    assert app.status[0] == "fertig", app.status


# ----------------------------------------------------------------- Laden


def test_leerer_zustand(app):
    assert app.status == ("leer", "Bereit – bitte ein Bild laden.")
    assert app.statuszeile.cget("text") == app.status[1]
    assert app.vorlage_label.cget("text") == "Noch keine Vorlage geladen."
    texte = [
        app.ansichten["original"].itemcget(i, "text") for i in app.ansichten["original"].find_all()
    ]
    assert any("hierher ziehen" in t for t in texte)


def test_laden_rechnet_im_hintergrund(app, vorlage_pfad):
    app.vars["breite"].set("2")
    laden_und_warten(app, vorlage_pfad)
    assert app.ergebnis.bild.shape == (2, 2, 4)
    assert app.statuszeile.cget("text") == "2 × 2 Pixel, 4 Farben"
    assert app.vorlage_label.cget("text") == "felder.png\n32 × 32 Pixel"
    assert app.ansichten["ergebnis"].find_all()


def test_laden_einer_kaputten_datei_zeigt_fehler(app, tmp_path):
    kaputt = tmp_path / "kaputt.png"
    kaputt.write_bytes(b"kein Bild")
    app.laden(kaputt)
    assert app.status[0] == "fehler"
    assert app.statuszeile.cget("text") == f"Kein lesbares Bild: {kaputt}"
    assert app.vorlage is None


def test_ordner_wird_gemerkt(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    assert app.config["ordner"] == str(vorlage_pfad.parent)


# ----------------------------------------------------------------- Rechnen


def test_entprellung_rechnet_nach_reglerfahrt_einmal(app, vorlage_pfad, zaehler):
    laden_und_warten(app, vorlage_pfad)
    assert len(zaehler) == 1
    for wert in (90, 80, 70, 60, 50):
        app.vars["helligkeit"].set(wert)
    warten(app.root, lambda: len(zaehler) == 2 and app.status[0] == "fertig")
    ruhen(app.root, 0.6)
    assert len(zaehler) == 2
    assert zaehler[-1].einstellungen.helligkeit == 0.5


def test_speicheroptionen_loesen_keine_rechnung_aus(app, vorlage_pfad, zaehler):
    laden_und_warten(app, vorlage_pfad)
    app.vars["skalieren"].set("8")
    app.vars["indiziert"].set(True)
    ruhen(app.root, 0.6)
    assert len(zaehler) == 1


def test_veraltetes_ergebnis_wird_verworfen(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    vorher = app.ergebnis
    altes = app.rechner.aktuell - 1
    falsch = np.zeros((1, 1, 4), np.uint8)
    app._ereignisse.put(("ergebnis", altes, True, type(vorher)(falsch, falsch[0, :, :3], None)))
    ruhen(app.root, 0.2)
    assert app.ergebnis is vorher


def test_neue_vorlage_verwirft_laufende_rechnung(app, vorlage_pfad):
    app.laden(vorlage_pfad)
    warten(app.root, lambda: app.status[0] == "rechnet")
    generation = app.rechner.aktuell
    app.vorlage_setzen(np.full((6, 6, 4), 255, np.uint8), "weiss")
    assert app.rechner.aktuell > generation


def test_ungueltige_eingabe_meldet_ohne_rechnung(app, vorlage_pfad, zaehler):
    laden_und_warten(app, vorlage_pfad)
    app.vars["breite"].set("abc")
    warten(app.root, lambda: app.status[0] == "fehler")
    assert app.statuszeile.cget("text").startswith("Breite: bitte eine ganze Zahl")
    assert len(zaehler) == 1
    assert app.statuszeile.cget("fg") == app.farben["DANGER"]


def test_erkennung_wird_je_vorlage_einmal_gerechnet(app, ui, monkeypatch):
    aufrufe = []
    echt = pk.raster_erkennen

    def merken(bild, seed=0):
        aufrufe.append(seed)
        return echt(bild, seed)

    monkeypatch.setattr(pk, "raster_erkennen", merken)
    bild = np.zeros((40, 40, 4), np.uint8)
    bild[..., 3] = 255
    for y in range(8):
        for x in range(8):
            bild[y * 5 : y * 5 + 5, x * 5 : x * 5 + 5, :3] = ((x * 37) % 256, (y * 53) % 256, 90)
    app.vars["raster_modus"].set("auto")
    app.vorlage_setzen(bild, "zellen")
    warten(app.root, lambda: app.status[0] == "fertig")
    assert "Raster ca. 5,0 px" in app.statuszeile.cget("text")
    app.vars["farben"].set("4")
    warten(app.root, lambda: app.status[0] == "fertig" and len(app.ergebnis.palette) == 4)
    assert aufrufe == [0]
    app.vorlage_setzen(bild.copy(), "nochmal")
    warten(app.root, lambda: len(aufrufe) == 2 and fertig(app))
    assert aufrufe == [0, 0]


def test_fehlschlag_der_erkennung_wird_gemerkt(app, ui, monkeypatch):
    aufrufe = []
    echt = pk.raster_erkennen

    def merken(bild, seed=0):
        aufrufe.append(seed)
        return echt(bild, seed)

    monkeypatch.setattr(pk, "raster_erkennen", merken)
    app.vars["raster_modus"].set("auto")
    app.vorlage_setzen(np.full((30, 30, 4), 200, np.uint8), "flach")
    warten(app.root, lambda: app.status[0] == "fehler")
    assert app.statuszeile.cget("text").startswith("Kein Raster erkannt")
    app.vars["farben"].set("8")
    ruhen(app.root, 0.6)
    warten(app.root, lambda: fertig(app))
    assert aufrufe == [0]
    assert app.ergebnis is None


# ----------------------------------------------------------------- Umschalten


def test_sprache_baut_um_und_behaelt_werte(app, vorlage_pfad):
    app.vars["breite"].set("2")
    laden_und_warten(app, vorlage_pfad)
    app._sprache_setzen("en")
    assert app.reiter.tab(0, "text") == "Edit"
    assert app.statuszeile.cget("text") == "2 × 2 pixels, 4 colours"
    assert app.vars["breite"].get() == "2"
    assert app.vorlage_label.cget("text") == "felder.png\n32 × 32 pixels"


def test_fehlermeldung_folgt_der_sprache(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["farben"].set("1")
    warten(app.root, lambda: app.status[0] == "fehler")
    app._sprache_setzen("en")
    assert app.statuszeile.cget("text").startswith("Number of colours: please")


def test_farbschema_wechselt(app, ui):
    app._thema_setzen("dark")
    assert app.statuszeile.cget("bg") == ui.THEMES["dark"]["STATUS_BG"]
    app._thema_setzen("light")
    assert app.statuszeile.cget("bg") == ui.THEMES["light"]["STATUS_BG"]


def test_umbau_hinterlaesst_keine_verknuepfungen(app):
    vorher = len(app.vars["helligkeit"].trace_info())
    for _ in range(3):
        app._thema_setzen("dark")
        app._thema_setzen("light")
    assert len(app.vars["helligkeit"].trace_info()) == vorher


def test_schieber_zeigt_ganze_prozent(app):
    app.vars["kontrast"].set(123.6)
    app.root.update()
    anzeigen = [
        w.cget("text")
        for w in _alle(app.root)
        if w.winfo_class() == "Label" and w.cget("text").endswith("%")
    ]
    assert "124 %" in anzeigen
    assert app.werte()["kontrast"] == 124


def _alle(widget):
    yield widget
    for kind in widget.winfo_children():
        yield from _alle(kind)


def _drehen(app, widget, ziel, delta=-120):
    """Mausrad über ``ziel``, zugestellt an ``widget`` – wie Windows es tut."""
    # winfo_containing fragt den echten Bildschirm: Ein fremdes Fenster über dem
    # Testfenster würde den Treffer verfälschen.
    app.root.attributes("-topmost", True)
    app.root.lift()
    app.root.update()
    x = ziel.winfo_rootx() + ziel.winfo_width() // 2
    y = ziel.winfo_rooty() + ziel.winfo_height() // 2
    widget.event_generate("<MouseWheel>", delta=delta, rootx=x, rooty=y, x=1, y=1)
    app.root.update()


def _zum_regler(app):
    """Rollt, bis ein Regler ganz im Bild ist – unabhängig von der Bildschirmhöhe."""
    app.root.update()
    for _ in range(50):
        if regler := _sichtbar(app, "TScale", None):
            return regler
        app._rollspalte.yview_scroll(1, "units")
        app.root.update()
    raise AssertionError("Kein Regler kommt ganz ins Bild")


def _sichtbar(app, klasse, *vorgabe):
    spalte = app._rollspalte
    oben, unten = spalte.winfo_rooty(), spalte.winfo_rooty() + spalte.winfo_height()
    treffer = (
        w
        for w in _alle(spalte)
        if w.winfo_class() == klasse
        and oben < w.winfo_rooty()
        and w.winfo_rooty() + w.winfo_height() < unten
    )
    return next(treffer, *vorgabe)


def test_mausrad_rollt_auch_ueber_reglern_und_feldern(app):
    regler = _zum_regler(app)
    spalte = app._rollspalte
    anfang = spalte.yview()[0]
    _drehen(app, regler, regler)
    assert spalte.yview()[0] > anfang
    feld = next(w for w in _alle(spalte) if w.winfo_class() == "TSpinbox")
    vorher = feld.get()
    regler = _zum_regler(app)
    anfang = spalte.yview()[0]
    _drehen(app, feld, regler)
    assert spalte.yview()[0] > anfang
    assert feld.get() == vorher
    assert app.vars["helligkeit"].get() == 100


@pytest.mark.parametrize("klasse", ["Label", "Frame"])
def test_mausrad_rollt_ueber_beschriftung_und_kartenflaeche(app, klasse):
    app.root.update()
    ziel = _sichtbar(app, klasse)
    _drehen(app, ziel, ziel)
    assert app._rollspalte.yview()[0] > 0.0


def test_mausrad_ausserhalb_der_spalte_rollt_sie_nicht(app):
    app.root.update()
    _drehen(app, app.ansichten["original"], app.ansichten["original"])
    assert app._rollspalte.yview()[0] == 0.0


def test_mausrad_verstellt_keine_auswahlliste(app):
    app.root.update()
    liste = next(w for w in _alle(app.root) if w.winfo_class() == "TCombobox")
    vorher = liste.get()
    _drehen(app, liste, liste)
    _drehen(app, liste, liste, delta=120)
    assert liste.get() == vorher


def test_mausrad_nach_dem_umbau(app):
    app._thema_setzen("dark")
    regler = _zum_regler(app)
    anfang = app._rollspalte.yview()[0]
    _drehen(app, regler, regler)
    assert app._rollspalte.yview()[0] > anfang


@pytest.mark.parametrize("skalierung", [None, 2.0])
@pytest.mark.parametrize("sprache", ["de", "en"])
def test_knoepfe_der_spalte_passen_ganz(ui, tk_wurzel, sprache, skalierung):
    if skalierung:
        # Wie Windows-Skalierung 150 % und mehr: Die Schrift wächst.
        tk_wurzel.tk.call("tk", "scaling", skalierung * 96 / 72)
    ui.config_speichern({"sprache": sprache})
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    tk_wurzel.geometry("1400x900+0+0")
    tk_wurzel.update()
    knoepfe = [w for w in _alle(app._rollspalte) if w.winfo_class() == "Button"]
    assert len(knoepfe) >= 6
    rechts = app._rollspalte.winfo_rootx() + app._rollspalte.winfo_width()
    for knopf in knoepfe:
        text = knopf.cget("text")
        assert knopf.winfo_width() >= knopf.winfo_reqwidth(), text
        assert knopf.winfo_rootx() + knopf.winfo_width() <= rechts, text


def test_spalte_waechst_mit_langer_beschriftung(ui, tk_wurzel, monkeypatch):
    # Längere Übersetzungen dürfen nicht abgeschnitten werden – unabhängig von der Skalierung.
    lang = "Palette speichern unter einem sehr, sehr langen Namen …"
    monkeypatch.setitem(ui.TEXTE, "palette_speichern", (lang, lang))
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    tk_wurzel.geometry("1400x900+0+0")
    tk_wurzel.update()
    knopf = next(
        w for w in _alle(app._rollspalte) if w.winfo_class() == "Button" and w.cget("text") == lang
    )
    assert knopf.winfo_reqwidth() > app._px(320)
    assert knopf.winfo_width() >= knopf.winfo_reqwidth()
    assert knopf.winfo_rootx() + knopf.winfo_width() <= (
        app._rollspalte.winfo_rootx() + app._rollspalte.winfo_width()
    )


def test_zuruecksetzen(app):
    app.vars["saettigung"].set(0)
    app._vorbereiten_zuruecksetzen()
    assert all(
        app.vars[n].get() == 100 for n in ("helligkeit", "kontrast", "saettigung", "schaerfe")
    )


def test_zoom_tasten(app, vorlage_pfad):
    app.vars["breite"].set("2")
    laden_und_warten(app, vorlage_pfad)
    app.zoom.set("4")
    app.zoomen(1)
    assert app.zoom.get() == "6"
    app.zoomen(-1)
    app.zoomen(-1)
    assert app.zoom.get() == "3"
    app.zoom.set("1")
    app.zoomen(-1)
    assert app.zoom.get() == "1"
    app.zoom.set("32")
    app.zoomen(1)
    assert app.zoom.get() == "32"


def test_info_reiter(app):
    texte = " ".join(
        w.cget("text")
        for w in _alle(app.reiter.nametowidget(app.reiter.tabs()[1]))
        if w.winfo_class() == "Label"
    )
    assert "MIT License" in texte and "Claude AI" in texte and "Hugo Duprez" in texte


# ----------------------------------------------------------------- Zwischenablage


def test_einfuegen_eines_bildes(app, ui, monkeypatch):
    monkeypatch.setattr(ui.ImageGrab, "grabclipboard", lambda: Image.new("RGB", (8, 8), "red"))
    app.vars["breite"].set("4")
    app.einfuegen()
    warten(app.root, lambda: app.status[0] == "fertig")
    assert app.vorlage_name == "Zwischenablage"
    assert app.ergebnis.bild[0, 0].tolist() == [255, 0, 0, 255]


def test_einfuegen_einer_kopierten_datei(app, ui, monkeypatch, vorlage_pfad):
    monkeypatch.setattr(ui.ImageGrab, "grabclipboard", lambda: [str(vorlage_pfad)])
    app.einfuegen()
    assert app.vorlage_name == "felder.png"


def test_einfuegen_ohne_bild(app, ui, monkeypatch):
    monkeypatch.setattr(ui.ImageGrab, "grabclipboard", lambda: None)
    app.einfuegen()
    assert app.statuszeile.cget("text") == "In der Zwischenablage ist kein Bild."


def test_strg_v_im_eingabefeld_bleibt_texteinfuegen(app, ui, monkeypatch):
    monkeypatch.setattr(ui.ImageGrab, "grabclipboard", lambda: pytest.fail("Bild eingefügt"))

    class Ereignis:
        widget = next(w for w in _alle(app.root) if w.winfo_class() == "TSpinbox")

    assert app._einfuegen_taste(Ereignis()) is None


# ----------------------------------------------------------------- Speichern


def test_bild_speichern(app, ui, monkeypatch, vorlage_pfad, tmp_path, nachfragen):
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("3")
    laden_und_warten(app, vorlage_pfad)
    (tmp_path / "felder_pixelkorn.png").write_bytes(b"belegt")
    anderswo = tmp_path / "anderswo"
    anderswo.mkdir()
    ziel = anderswo / "aus.png"
    gefragt = {}

    def dialog(**optionen):
        gefragt.update(optionen)
        return str(ziel)

    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", dialog)
    app.bild_speichern()
    warten(app.root, lambda: app.status[0] == "fertig" and "Gespeichert" in app.status[1])
    assert gefragt["initialfile"] == "felder_pixelkorn_2.png"
    assert gefragt["initialdir"] == str(tmp_path)
    assert pk.bild_laden(ziel).shape == (6, 6, 4)
    assert app.statuszeile.cget("text") == f"Gespeichert: {ziel}"
    # Der gewählte Ordner gilt weiter, auch nach einem Systemwechsel und für CRT und Palette.
    app.vars["profil"].set("ega")
    app.vars["profil_modus"].set(1)
    warten(app.root, lambda: fertig(app) and app.ergebnis.modus is not None)
    for speichern, name in (
        (app.bild_speichern, "aus2.png"),
        (app.crt_bild_speichern, "aus_crt.png"),
        (app.palette_speichern, "aus.gpl"),
    ):
        gefragt.clear()
        ziel = anderswo / name
        speichern()
        warten(app.root, lambda z=ziel: z.exists() and app.status[0] != "arbeitet")
        assert gefragt["initialdir"] == str(anderswo), name
    # Abgebrochen ändert nichts; eine neue Vorlage beginnt wieder bei ihrem Ordner.
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: "")
    app.bild_speichern()
    assert app._speicherordner == anderswo
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", dialog)
    app.laden(vorlage_pfad)
    warten(app.root, lambda: fertig(app) and app.ergebnis is not None)
    gefragt.clear()
    ziel = tmp_path / "neu.png"
    assert app.bild_speichern(warten=True)
    assert gefragt["initialdir"] == str(tmp_path)
    # Auch CRT-Bild und Palette merken sich ihren Ordner für das nächste Speichern.
    for speichern, ordner, name in (
        (app.crt_bild_speichern, "crt", "x.png"),
        (app.palette_speichern, "farben", "x.gpl"),
    ):
        (tmp_path / ordner).mkdir()
        ziel = tmp_path / ordner / name
        speichern()
        warten(app.root, lambda z=ziel: z.exists() and app.status[0] != "arbeitet")
        gefragt.clear()
        ziel = tmp_path / ordner / "danach.png"
        assert app.bild_speichern(warten=True)
        assert gefragt["initialdir"] == str(tmp_path / ordner), ordner
    farben = tmp_path / "farben"
    # Abbruch bei CRT-Bild und Palette ändert den Ordner nicht.
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: "")
    app.crt_bild_speichern()
    app.palette_speichern()
    assert app._speicherordner == farben
    # Bleibt die alte Vorlage (Verwerfen abgelehnt), bleibt auch ihr Ordner.
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)
    nachfragen["antwort"] = None
    app.laden(vorlage_pfad)
    assert app._speicherordner == farben
    nachfragen["antwort"] = "weiter"
    # Fehlt der Ordner inzwischen, gilt der Ordner der Vorlage.
    for datei in farben.iterdir():
        datei.unlink()
    farben.rmdir()
    assert app._vorschlag(".png").parent == tmp_path
    # Leeren beginnt ebenfalls neu.
    (tmp_path / "wieder").mkdir()
    app._speicherordner = tmp_path / "wieder"
    app.leeren()
    assert app._speicherordner is None and app._vorschlag(".png").parent == tmp_path


def test_bild_speichern_ersetzt_ausdruecklich_gewaehlte_datei(
    app, ui, monkeypatch, vorlage_pfad, tmp_path, nachfragen
):
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("1")
    laden_und_warten(app, vorlage_pfad)
    ziel = tmp_path / "alt.png"
    ziel.write_bytes(b"alt")
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    # Pixelkorn fragt selbst, auch bei PNG; abgelehnt bleibt die Datei.
    nachfragen["antwort"] = None
    assert not app.bild_speichern(warten=True)
    assert "„alt.png“" in nachfragen["fragen"][-1][1]
    assert ziel.read_bytes() == b"alt"
    nachfragen["antwort"] = "ersetzen"
    app.bild_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    assert pk.bild_laden(ziel).shape == (2, 2, 4)


def test_bild_speichern_im_systemformat(app, ui, monkeypatch, vorlage_pfad, tmp_path, nachfragen):
    gefragt = {}
    ziele = []
    typen = []
    umschalten = []

    def dialog(**optionen):
        gefragt.update(optionen)
        optionen["typevariable"].set(typen[0] if typen else "PCX (PC Paintbrush) – *.pcx")
        if umschalten:  # Sprachwechsel, während der Dialog offen ist
            app._sprache_setzen(umschalten.pop())
        return str(ziele.pop(0))

    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", dialog)
    # Ohne Profil gibt es nur PNG.
    laden_und_warten(app, vorlage_pfad)
    ohne_frage = len(nachfragen["fragen"])
    ziele.append(tmp_path / "ohne.png")
    app.bild_speichern(warten=True)
    assert gefragt["filetypes"] == [("PNG – *.png", "*.png")]
    assert gefragt["confirmoverwrite"] is False  # Pixelkorn fragt selbst, für alle Dateien
    assert app.status[0] == "fertig"
    # Mit EGA: PCX im Dialog, die Endung kommt aus dem gewählten Dateityp.
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("3")
    app.vars["profil"].set("ega")
    app.vars["profil_modus"].set(1)
    warten(app.root, lambda: fertig(app) and app.ergebnis.modus is not None)
    ziele.append(tmp_path / "bild")
    assert app.bild_speichern(warten=True)
    assert gefragt["filetypes"] == [
        ("PNG – *.png", "*.png"),
        ("PCX (PC Paintbrush) – *.pcx", "*.pcx"),
    ]
    ziel = tmp_path / "bild.pcx"
    e = app.ergebnis
    assert ziel.read_bytes() == pk.systemformat_daten("pcx", e.bild, e.palette, e.modus)
    assert app.status[0] == "hinweis" and "1 : 1" in app.status[1]
    assert len(nachfragen["fragen"]) == ohne_frage  # neue Namen: keine Frage
    # Gibt es die Datei mit der angehängten Endung schon, wird gefragt.
    nachfragen["antwort"] = None
    ziele.append(tmp_path / "bild")
    assert not app.bild_speichern(warten=True)
    assert nachfragen["fragen"][-1][2] == ["ersetzen"]
    assert ziel.read_bytes() == pk.systemformat_daten("pcx", e.bild, e.palette, e.modus)
    ziel.write_bytes(b"alt")
    nachfragen["antwort"] = "ersetzen"
    ziele.append(tmp_path / "bild")
    assert app.bild_speichern(warten=True)
    assert ziel.read_bytes() == pk.systemformat_daten("pcx", e.bild, e.palette, e.modus)
    # Mit Endung im Namen ebenso.
    zahl = len(nachfragen["fragen"])
    ziele.append(ziel)
    assert app.bild_speichern(warten=True)
    assert len(nachfragen["fragen"]) == zahl + 1
    nachfragen["antwort"] = "weiter"
    # Der Hinweis „1 : 1“ je Auslöser einzeln, und keiner ohne sie.
    for skalieren, indiziert, bildschirm, erwartet in (
        ("1", False, False, False),
        ("1", True, False, True),
        ("1", False, True, True),
        ("3", False, False, True),
    ):
        app.vars["skalieren"].set(skalieren)
        app.vars["indiziert"].set(indiziert)
        app.vars["bildschirm"].set(bildschirm)
        ziele.append(tmp_path / "eins.pcx")
        assert app.bild_speichern(warten=True)
        assert ("1 : 1" in app.status[1]) is erwartet, (skalieren, indiziert, bildschirm)
    app.vars["indiziert"].set(False)
    app.vars["bildschirm"].set(False)
    # Als PNG trotz gewähltem PCX oder mit fremder Endung: mit Hinweis.
    for name, typ in (("bild.png", "PCX (PC Paintbrush) – *.pcx"), ("bild.jpg", "PNG – *.png")):
        typen[:] = [typ]
        ziele.append(tmp_path / name)
        assert app.bild_speichern(warten=True)
        assert (tmp_path / name).read_bytes()[:4] == b"\x89PNG"
        assert app.status[0] == "hinweis" and "Als PNG gespeichert" in app.status[1]
        assert "1 : 1" not in app.status[1]
    typen.clear()

    # Scheitert das Schreiben, gibt es kein „Gespeichert“.
    def scheitern(*_a, **_o):
        raise pk.PixelkornFehler("Kaputt beim Schreiben.", "Broken while writing.")

    schreiben = pk.systemformat_speichern
    monkeypatch.setattr(pk, "systemformat_speichern", scheitern)
    gespeichert = app._gespeichert
    app._gespeichert = None
    ziele.append(tmp_path / "kaputt.pcx")
    assert not app.bild_speichern(warten=True)
    assert app.status[0] == "fehler" and "Kaputt" in app.status[1]
    ziele.append(tmp_path / "kaputt.pcx")
    app.bild_speichern()
    warten(app.root, lambda: app.status[0] == "fehler" and "Kaputt" in app.status[1])
    assert app._gespeichert is None and not (tmp_path / "kaputt.pcx").exists()
    app._gespeichert = gespeichert
    monkeypatch.setattr(pk, "systemformat_speichern", schreiben)
    # Im Hintergrund: Hinweise des Formats kommen in der Statuszeile an.
    app.vars["skalieren"].set("1")
    durchsichtig = e.bild.copy()
    durchsichtig[0, 0, 3] = 0
    app.ergebnis = dataclasses.replace(e, bild=durchsichtig)
    ziele.append(tmp_path / "hinten.pcx")
    app.bild_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    assert app.status[0] == "hinweis" and "Durchsichtigkeit" in app.statuszeile.cget("text")
    assert "Begleitdatei" not in app.status[1]
    # CPC: Bild und Palette gehören zusammen; gefragt wird auch nach der .pal.
    app.vars["profil"].set("cpc")
    app.vars["profil_modus"].set(1)
    warten(app.root, lambda: fertig(app) and app.ergebnis.modus.name.startswith("Modus 0"))
    (cpc,) = app._systemformate()
    typen[:] = [cpc.dateityp("de")]
    ziele.append(tmp_path / "cpc")
    assert app.bild_speichern(warten=True)
    assert gefragt["filetypes"][-1] == (
        "OCP Art Studio (Amstrad CPC) – *.scr + *.pal",
        "*.scr",
    )
    e = app.ergebnis
    scr, pal = tmp_path / "cpc.scr", tmp_path / "cpc.pal"
    dateien = pk.systemformat_dateien("cpc", e.bild, e.palette, e.modus, stamm="cpc")
    assert [scr.read_bytes(), pal.read_bytes()] == [d for _endung, d in dateien]
    assert "Begleitdatei: cpc.pal" in app.status[1]
    zahl = len(nachfragen["fragen"])
    nachfragen["antwort"] = None
    scr.write_bytes(b"alt")
    pal.write_bytes(b"alt")
    for name in ("cpc.scr", "cpc"):
        ziele.append(tmp_path / name)
        assert not app.bild_speichern(warten=True)
        assert "cpc.scr, cpc.pal" in nachfragen["fragen"][-1][1]
    assert scr.read_bytes() == pal.read_bytes() == b"alt"
    pal.unlink()
    ziele.append(tmp_path / "cpc")
    assert not app.bild_speichern(warten=True)
    assert "„cpc.scr“" in nachfragen["fragen"][-1][1]
    assert len(nachfragen["fragen"]) == zahl + 3
    pal.write_bytes(b"alt")
    nachfragen["antwort"] = "ersetzen"
    ziele.append(tmp_path / "cpc.scr")
    assert app.bild_speichern(warten=True)
    assert pal.read_bytes() == dateien[1][1]
    # Nur die Begleitdatei gibt es schon: gefragt wird nach ihr allein.
    scr.unlink()
    nachfragen["antwort"] = None
    ziele.append(tmp_path / "cpc")
    assert not app.bild_speichern(warten=True)
    assert (
        "„cpc.pal“" in nachfragen["fragen"][-1][1] and "cpc.scr" not in nachfragen["fragen"][-1][1]
    )
    assert not scr.exists()
    # Apple II: zwei Dateitypen; die Frage gilt auch Formaten ohne Begleitdatei.
    app.vars["profil"].set("apple-ii")
    app.vars["profil_modus"].set(1)
    warten(app.root, lambda: fertig(app) and app.ergebnis.modus.name.endswith("Hi-Res"))
    hgr, dos33 = app._systemformate()
    e = app.ergebnis
    nachfragen["antwort"] = "ersetzen"
    typen[:] = [dos33.dateityp("de")]
    ziele.append(tmp_path / "apfel")
    assert app.bild_speichern(warten=True)
    apfel = tmp_path / "apfel.bin"
    assert apfel.read_bytes() == pk.systemformat_daten("dos33", e.bild, e.palette, e.modus)
    nachfragen["antwort"] = None
    ziele.append(tmp_path / "apfel")
    assert not app.bild_speichern(warten=True)
    assert "„apfel.bin“" in nachfragen["fragen"][-1][1]
    # Die Sprache wechselt bei offenem Dialog: Der gewählte Dateityp gilt trotzdem.
    typen[:] = [hgr.dateityp("de")]
    umschalten.append("en")
    ziele.append(tmp_path / "wechsel")
    assert app.bild_speichern(warten=True)
    assert (tmp_path / "wechsel.hgr").read_bytes() == pk.systemformat_daten(
        "hgr", e.bild, e.palette, e.modus
    )
    app._sprache_setzen("de")
    # SNES: Kacheln, Palette und Kachelkarte; die Karte braucht die Unterpaletten der Rechnung.
    app.vars["profil"].set("snes")
    app.vars["profil_modus"].set(3)
    warten(app.root, lambda: fertig(app) and app.ergebnis.modus.kacheln is not None)
    e = app.ergebnis
    assert e.unterpaletten is not None
    (snes,) = app._systemformate()
    typen[:] = [snes.dateityp("de")]
    nachfragen["antwort"] = "ersetzen"
    ziele.append(tmp_path / "konsole")
    assert app.bild_speichern(warten=True)
    erwartet = pk.systemformat_dateien(
        "snes", e.bild, e.palette, e.modus, stamm="konsole", unterpaletten=e.unterpaletten
    )
    for endung, daten in erwartet:
        assert (tmp_path / f"konsole{endung or '.chr'}").read_bytes() == daten
    assert "konsole.pal, konsole.map" in app.status[1]
    # Game Boy Advance mit 256 Farben: ohne Kachelregel keine Unterpaletten, Bitmap ohne Karte.
    app.vars["profil"].set("game-boy-advance")
    app.vars["profil_modus"].set(1)
    warten(app.root, lambda: fertig(app) and app.ergebnis.modus.name.startswith("240"))
    e = app.ergebnis
    assert e.unterpaletten is None
    kacheln8, bitmap = app._systemformate()
    assert (kacheln8.kennung, bitmap.kennung) == ("gba8", "gba-bitmap")
    typen[:] = [bitmap.dateityp("de")]
    ziele.append(tmp_path / "gba")
    assert app.bild_speichern(warten=True)
    erwartet = pk.systemformat_dateien("gba-bitmap", e.bild, e.palette, e.modus, stamm="gba")
    for endung, daten in erwartet:
        assert (tmp_path / f"gba{endung or '.bin'}").read_bytes() == daten
    assert not (tmp_path / "gba.map").exists()
    typen.clear()


def test_bild_speichern_indiziert(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app.vars["breite"].set("2")
    app.vars["indiziert"].set(True)
    laden_und_warten(app, vorlage_pfad)
    ziel = tmp_path / "p.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    app.bild_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    with Image.open(ziel) as datei:
        assert datei.mode == "P"


def test_bild_speichern_abgebrochen(app, ui, monkeypatch, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    status = app.status
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: "")
    app.bild_speichern()
    ruhen(app.root, 0.2)
    assert app.status == status


def test_bild_speichern_fehler_wird_gemeldet(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    laden_und_warten(app, vorlage_pfad)
    monkeypatch.setattr(
        ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "fehlt" / "x.png")
    )
    app.bild_speichern()
    warten(app.root, lambda: app.status[0] == "fehler")
    assert "x.png" in app.statuszeile.cget("text")


def test_bild_speichern_ungueltiger_faktor(app, ui, monkeypatch, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["skalieren"].set("0")
    monkeypatch.setattr(
        ui.filedialog, "asksaveasfilename", lambda **_o: pytest.fail("Dialog geöffnet")
    )
    app.bild_speichern()
    assert app.statuszeile.cget("text").startswith(
        "Vergrößern ×: bitte eine ganze Zahl von 1 bis 64"
    )


@pytest.mark.parametrize("methode", ["bild_speichern", "palette_speichern"])
def test_speichern_ohne_ergebnis(app, ui, monkeypatch, methode):
    monkeypatch.setattr(
        ui.filedialog, "asksaveasfilename", lambda **_o: pytest.fail("Dialog geöffnet")
    )
    getattr(app, methode)()
    assert app.statuszeile.cget("text") == "Noch kein Ergebnis zum Speichern."


def test_palette_speichern(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    laden_und_warten(app, vorlage_pfad)
    ziel = tmp_path / "farben.hex"
    gefragt = {}

    def dialog(**optionen):
        gefragt.update(optionen)
        return str(ziel)

    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", dialog)
    app.palette_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    assert gefragt["initialfile"] == "felder_pixelkorn.gpl"
    assert len(pk.palette_laden(ziel).farben) == 4


def test_feste_palette_waehlen(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    palettendatei = tmp_path / "zwei.hex"
    palettendatei.write_text("000000\nffffff\n", encoding="utf-8")
    monkeypatch.setattr(ui.filedialog, "askopenfilename", lambda **_o: str(palettendatei))
    laden_und_warten(app, vorlage_pfad)
    app.palette_waehlen()
    assert app.vars["farben_modus"].get() == "palette"
    assert app.palette_label.cget("text") == "zwei (2 Farben)"
    warten(app.root, lambda: app.status[0] == "fertig" and len(app.ergebnis.palette) == 2)


def test_kaputte_palette_wird_gemeldet(app, ui, monkeypatch, tmp_path):
    kaputt = tmp_path / "kaputt.hex"
    kaputt.write_text("xyz\n", encoding="utf-8")
    monkeypatch.setattr(ui.filedialog, "askopenfilename", lambda **_o: str(kaputt))
    app.palette_waehlen()
    assert app.status[0] == "fehler" and app.palette is None
    assert app.vars["farben_modus"].get() == "anzahl"


# ----------------------------------------------------------------- Einstellungsdatei


def test_einstellungen_ueberleben_den_neustart(ui, tk_wurzel, tmp_path):
    palettendatei = tmp_path / "p.hex"
    palettendatei.write_text("102030\n", encoding="utf-8")
    erste = ui.App(tk_wurzel, ablage_aktiv=False)
    erste._sprache_setzen("en")
    erste._thema_setzen("dark")
    erste.vars["block"].set("12")
    erste.vars["raster_modus"].set("block")
    erste.vars["palette_pfad"].set(str(palettendatei))
    erste.schliessen()

    wurzel = tk_starten()
    try:
        zweite = ui.App(wurzel, ablage_aktiv=False)
        assert (zweite.sprache, zweite.thema) == ("en", "dark")
        assert zweite.vars["block"].get() == "12"
        assert zweite.vars["raster_modus"].get() == "block"
        assert zweite.palette.farben.tolist() == [[16, 32, 48]]
        assert ui.config_laden()["geometrie"]
    finally:
        wurzel.destroy()


def test_verschwundene_palette_wird_vergessen(ui, tk_wurzel, tmp_path):
    ui.config_speichern({"werte": {"palette_pfad": str(tmp_path / "weg.gpl")}})
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    assert app.palette is None and app.vars["palette_pfad"].get() == ""


def test_kaputte_einstellungen_fallen_auf_vorgaben(ui, tk_wurzel):
    ui.config_speichern(
        {"sprache": "klingonisch", "thema": "neon", "geometrie": "riesig", "werte": 5}
    )
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    assert app.sprache in ui.SPRACHEN and app.thema == "light"
    assert app.werte() == ui.VORGABEN


# ----------------------------------------------------------------- Drag & Drop


@pytest.mark.skipif(sys.platform != "win32", reason="Drag & Drop nur unter Windows")
def test_datei_ablegen_laedt_das_bild(ui, tk_wurzel, vorlage_pfad, tmp_path):
    app = ui.App(tk_wurzel)
    try:
        assert app.ablage is not None
        notiz = tmp_path / "notiz.txt"
        notiz.write_text("x", encoding="utf-8")
        _ablegen(app.ablage.hwnd, [str(notiz), str(vorlage_pfad)])
        warten(tk_wurzel, lambda: app.vorlage_name == "felder.png")
    finally:
        app.schliessen()


def _ablegen(hwnd, pfade):
    """Baut eine HDROP-Struktur wie der Explorer und schickt WM_DROPFILES."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    kopf = 20  # DROPFILES: pFiles, pt.x, pt.y, fNC, fWide
    namen = ("\0".join(pfade) + "\0\0").encode("utf-16-le")
    speicher = kernel32.GlobalAlloc(0x0042, kopf + len(namen))
    zeiger = kernel32.GlobalLock(speicher)
    kopfdaten = (ctypes.c_uint32 * 5)(kopf, 0, 0, 0, 1)
    ctypes.memmove(zeiger, kopfdaten, kopf)
    ctypes.memmove(zeiger + kopf, namen, len(namen))
    kernel32.GlobalUnlock(speicher)
    assert user32.PostMessageW(hwnd, 0x0233, speicher, 0)


@pytest.mark.skipif(sys.platform != "win32", reason="Drag & Drop nur unter Windows")
def test_ablage_wird_beim_schliessen_geloest(ui, tk_wurzel):
    app = ui.App(tk_wurzel)
    ablage = app.ablage
    app.schliessen()
    assert ablage._alt is None


def test_original_wird_aus_der_vorschaukopie_gezeichnet(app, monkeypatch):
    gezeigt = {}
    echt = app._foto

    def merken(name, bild, groesse, verfahren):
        gezeigt[name] = bild
        return echt(name, bild, groesse, verfahren)

    monkeypatch.setattr(app, "_foto", merken)
    gross = np.full((4100, 8, 4), 255, np.uint8)
    app.vorlage_setzen(gross, "hoch")
    assert gezeigt["original"].shape == (2050, 4, 4)
    assert app.vorlage is gross
    assert app.vorlage_label.cget("text") == "hoch\n8 × 4100 Pixel"


# ----------------------------------------------------------------- Grenzen und Fehlerwege


def test_zoom_bietet_bei_grossem_ergebnis_nur_moegliches_an(app, ui, monkeypatch, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)  # Ergebnis 4 × 4
    app.zoom.set("32")
    monkeypatch.setattr(ui, "VORSCHAU_MAX_PIXEL", 20 * 20)  # erlaubt höchstens 5×
    app._vorschau_zeichnen()
    # Die Wahl rückt auf das Mögliche, und angezeigt wird, was man sieht.
    assert app.zoom.get() == "5"
    assert app.zoom_wahl.get() == "5×"
    assert app._fotos["ergebnis"].width() == 20
    assert list(app.zoom_wahl.cget("values")) == ["Einpassen", "1×", "2×", "3×", "4×", "5×"]
    assert app.zoom_hinweis.cget("text") == ""
    app.zoomen(1)  # Strg+Plus und Mausrad stoßen an dieselbe Grenze
    assert app.zoom.get() == "5"
    app.zoomen(-1)
    assert app.zoom.get() == "4"
    app._zoom_setzen("fit")
    ansicht = app.ansichten["ergebnis"]
    _doppelt(ansicht, ansicht.winfo_width() // 2, ansicht.winfo_height() // 2)
    assert app.zoom.get() == "5"
    # Ohne Grenze steht wieder alles zur Wahl.
    monkeypatch.setattr(ui, "VORSCHAU_MAX_PIXEL", 10**9)
    app._vorschau_zeichnen()
    assert app.zoom_wahl.cget("values")[-1] == f"{ui.ZOOM_STUFEN[-1]}×"
    assert app.zoom.get() == "5"


def test_zoom_aus_der_liste_waehlen(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    for name, wert in (("8×", "8"), ("Einpassen", "fit")):
        app.zoom_wahl.set(name)
        app.zoom_wahl.event_generate("<<ComboboxSelected>>")
        app.root.update()
        assert app.zoom.get() == wert


def test_ungueltige_eingabe_verwirft_das_alte_ergebnis(app, ui, monkeypatch, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["breite"].set("abc")
    app._rechnen_starten()
    assert app.ergebnis is None and "ergebnis" not in app._fotos
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_k: pytest.fail("Dialog"))
    app.bild_speichern()
    assert app.statuszeile.cget("text") == "Noch kein Ergebnis zum Speichern."


def test_pumpe_uebersteht_eine_ausnahme(app, monkeypatch, vorlage_pfad, caplog):
    echt = app._ereignis

    def einmal_kaputt(ereignis):
        if ereignis[0] == "kaputt":
            raise RuntimeError("Absicht")
        echt(ereignis)

    monkeypatch.setattr(app, "_ereignis", einmal_kaputt)
    app._ereignisse.put(("kaputt",))
    app._ereignisse.put(("ablage", [str(vorlage_pfad)]))
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        warten(app.root, lambda: app.vorlage_name == "felder.png")
    assert "Absicht" in caplog.text


def test_fehler_in_rueckrufen_werden_gezeigt(app, caplog):
    def kaputt():
        raise ZeroDivisionError("Rückruf")

    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        app.root.after(0, kaputt)
        warten(app.root, lambda: app.status[0] == "fehler")
    assert app.statuszeile.cget("text").startswith("Unerwarteter Fehler – Einzelheiten in ")
    assert "Rückruf" in caplog.text


def test_abgeschnittenes_bild_per_ablage(app, tmp_path, vorlage_pfad):
    halb = tmp_path / "halb.png"
    daten = vorlage_pfad.read_bytes()
    halb.write_bytes(daten[: len(daten) // 2])
    app._ereignisse.put(("ablage", [str(halb)]))
    warten(app.root, lambda: app.status[0] == "fehler")
    assert app.statuszeile.cget("text").startswith(f"Bild nicht lesbar: {halb}")
    app._ereignisse.put(("ablage", [str(vorlage_pfad)]))
    warten(app.root, lambda: app.vorlage_name == "felder.png")


def test_leere_ablage_wird_gemeldet(app):
    app._ereignisse.put(("ablage", []))
    warten(app.root, lambda: app.status[0] == "fehler")
    assert app.statuszeile.cget("text") == "Die abgelegten Dateien ließen sich nicht lesen."


def test_unlesbares_bild_in_der_zwischenablage(app, ui, monkeypatch):
    monkeypatch.setattr(ui.ImageGrab, "grabclipboard", lambda: Image.new("RGB", (8, 8)))

    def kaputt(_bild):
        raise OSError("Modus unbekannt")

    monkeypatch.setattr(ui.pk, "bild_aus_pillow", kaputt)
    app.einfuegen()
    assert app.statuszeile.cget("text") == "Das Bild in der Zwischenablage ist nicht lesbar."
    assert app.vorlage is None


def test_fehler_der_rechnung_wird_vor_dem_zeichnen_gemeldet(app, monkeypatch):
    def kaputt():
        raise MemoryError

    monkeypatch.setattr(app, "_vorschau_zeichnen", kaputt)
    with pytest.raises(MemoryError):
        app._ergebnis_uebernehmen(False, pk.PixelkornFehler("Rechnung schief", "went wrong"))
    assert app.statuszeile.cget("text") == "Rechnung schief"


def test_unlesbarer_regler_wird_gemeldet_statt_still_ersetzt(
    app, ui, monkeypatch, nachfragen, vorlage_pfad
):
    laden_und_warten(app, vorlage_pfad)
    app.root.setvar(str(app.vars["helligkeit"]), "kaputt")
    assert app._ganz(app.vars["helligkeit"]) is None
    assert app.werte()["helligkeit"] is None
    warten(app.root, lambda: app.status[0] == "fehler")
    assert app.status[1].startswith("Helligkeit: bitte eine ganze Zahl von 0 bis")
    assert app.ergebnis is None  # nichts mit falschem Wert zu speichern
    # In der Einstellungsdatei landet die Vorgabe.
    gespeichert = {}
    monkeypatch.setattr(ui, "config_speichern", gespeichert.update)
    monkeypatch.setattr(app.root, "destroy", lambda: None)
    app.schliessen()
    assert gespeichert["werte"]["helligkeit"] == ui.VORGABEN["helligkeit"]


def test_erkanntes_raster_gilt_fuer_den_seed_des_auftrags(app, ui, monkeypatch, vorlage_pfad):
    original = ui.einstellungen_aus

    def mit_seed(werte, palette, profile=()):
        e = original(werte, palette, profile)
        e.seed = 7
        return e

    monkeypatch.setattr(ui, "einstellungen_aus", mit_seed)
    app.vars["raster_modus"].set("auto")
    app.laden(vorlage_pfad)
    warten(app.root, lambda: fertig(app))
    # Auch ein Fehlschlag der Erkennung wird gemerkt – unter dem Seed des Auftrags.
    assert list(app.erkannt_cache) == [7]


def test_unlesbarer_regler_laesst_sich_wieder_einstellen(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.root.setvar(str(app.vars["helligkeit"]), "kaputt")
    warten(app.root, lambda: app.status[0] == "fehler")
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: app.status[0] == "fertig" and app.ergebnis is not None)


def test_erkanntes_raster_wird_beim_naechsten_auftrag_wiederverwendet(
    app, ui, monkeypatch, tmp_path
):
    erkannt = []
    original = ui.pk.raster_erkennen

    def zaehlen(*a, **k):
        erkannt.append(1)
        return original(*a, **k)

    monkeypatch.setattr(ui.pk, "raster_erkennen", zaehlen)
    app.vars["raster_modus"].set("auto")
    laden_und_warten(app, _bunt_pfad(tmp_path, kante=4))  # klare 4er-Blöcke
    vorher = app.ergebnis
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: app.ergebnis is not vorher and fertig(app))
    assert erkannt == [1]  # nur einmal erkannt, beim zweiten Mal aus dem Cache


def test_verschwundene_palette_wird_gemeldet(ui, tk_wurzel, tmp_path):
    weg = tmp_path / "weg.gpl"
    ui.config_speichern({"werte": {"palette_pfad": str(weg), "farben_modus": "palette"}})
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    assert app.vars["farben_modus"].get() == "anzahl"
    assert app.status[0] == "fehler"
    assert app.status[1].startswith("Die zuletzt gewählte Palette ließ sich nicht laden: ")
    assert str(weg) in app.status[1]


def test_schliessen_wartet_auf_das_speichern(app, monkeypatch, vorlage_pfad, tmp_path):
    laden_und_warten(app, vorlage_pfad)
    ziel = tmp_path / "langsam.png"
    echt = pk.png_speichern

    def langsam(*args, **kwargs):
        time.sleep(0.5)
        echt(*args, **kwargs)

    monkeypatch.setattr(pk, "png_speichern", langsam)
    monkeypatch.setattr(app.root, "destroy", lambda: None)
    app._speichern_im_hintergrund(lambda: (pk.png_speichern(app.ergebnis.bild, ziel), ziel)[1])
    app.schliessen()
    assert ziel.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Drag & Drop nur unter Windows")
def test_ablage_nicht_verfuegbar(ui, tk_wurzel, monkeypatch, caplog):
    def kaputt(*_a, **_k):
        raise ValueError("kein Fenstergriff")

    monkeypatch.setattr(ui, "DateiAblage", kaputt)
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        app = ui.App(tk_wurzel)
    tk_wurzel.update()
    assert app.ablage is None and app._ablage_gescheitert
    texte = [
        app.ansichten["original"].itemcget(k, "text")
        for k in app.ansichten["original"].find_all()
        if app.ansichten["original"].type(k) == "text"
    ]
    assert texte == [
        "Mit Strg+O öffnen oder mit Strg+V einfügen\n(Ziehen und Ablegen ist nicht verfügbar)"
    ]
    assert "Drag & Drop nicht verfügbar" in caplog.text


@pytest.mark.skipif(sys.platform != "win32", reason="Drag & Drop nur unter Windows")
def test_unlesbare_ablage_wird_gemeldet(ui, tk_wurzel, monkeypatch, vorlage_pfad):
    app = ui.App(tk_wurzel)
    try:
        monkeypatch.setattr(app.ablage, "_pfade", lambda _h: 1 / 0)
        _ablegen(app.ablage.hwnd, [str(vorlage_pfad)])
        warten(tk_wurzel, lambda: app.status[0] == "fehler")
        assert app.statuszeile.cget("text") == "Die abgelegten Dateien ließen sich nicht lesen."
    finally:
        app.schliessen()


# ----------------------------------------------------------------- Vorschau (Etappe 3b)


def _zoom(app, faktor):
    app.zoom.set(str(faktor))
    app._vorschau_zeichnen()
    app.root.update()


def _mitte_von(app, spalte, zeile):
    """Leinwandpunkt in der Mitte eines Ergebnispixels."""
    lage = app._lage
    return (
        lage["x"] + spalte * lage["faktor"] + lage["faktor"] // 2,
        lage["y"] + zeile * lage["faktor"] + lage["faktor"] // 2,
    )


def _fenster(ansicht, punkt):
    """Leinwandpunkt → Fensterkoordinaten, wie ein Mausereignis sie liefert."""
    return round(punkt[0] - ansicht.canvasx(0)), round(punkt[1] - ansicht.canvasy(0))


# Tk erkennt Doppelklicks an den Zeitstempeln; ohne eigene hätten alle Ereignisse
# dieselbe Zeit, und jeder zweite Klick wäre ein Doppelklick.
_uhr = itertools.count(1_000_000, 1_000)


def _klick(ansicht, punkt, bis=None):
    """Drücken, wahlweise Ziehen, Loslassen – Punkte in Leinwandkoordinaten."""
    zeit = next(_uhr)
    x, y = _fenster(ansicht, punkt)
    ansicht.event_generate("<ButtonPress-1>", x=x, y=y, time=zeit)
    if bis is not None:
        x, y = _fenster(ansicht, bis)
        ansicht.event_generate("<B1-Motion>", x=x, y=y, state=0x100, time=zeit + 10)
    ansicht.event_generate("<ButtonRelease-1>", x=x, y=y, time=zeit + 20)
    ansicht.update()


def _linien(ansicht):
    return [ansicht.coords(i) for i in ansicht.find_withtag("raster")]


def _bunt_pfad(tmp_path, zellen=16, kante=2):
    """Lauter verschiedene Farben: eine je Zelle."""
    bild = np.zeros((zellen * kante, zellen * kante, 4), np.uint8)
    bild[..., 3] = 255
    for y in range(zellen):
        for x in range(zellen):
            bild[y * kante : (y + 1) * kante, x * kante : (x + 1) * kante, :3] = (
                x * 16,
                y * 16,
                77,
            )
    pfad = tmp_path / "bunt.png"
    pk.png_speichern(bild, pfad)
    return pfad


def _ungleich_pfad(tmp_path):
    """10 Pixel breit: Bei 3 Spalten werden die Zellen ungleich (3/4 Pixel)."""
    bild = np.zeros((10, 10, 4), np.uint8)
    bild[..., 3] = 255
    bild[..., 0] = np.arange(10, dtype=np.uint8)[None, :] * 25
    pfad = tmp_path / "ungleich.png"
    pk.png_speichern(bild, pfad)
    return pfad


def test_farbliste_zeigt_farben_mit_anteil(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    liste = app.farbliste
    texte = [liste.itemcget(i, "text") for i in liste.find_all() if liste.type(i) == "text"]
    assert sorted(t for t in texte if t.startswith("#")) == [
        "#0000ff",
        "#00ff00",
        "#ff0000",
        "#ffffff",
    ]
    assert texte.count("25,0 %") == 4
    assert app.farbliste_titel.cget("text") == "4 Farben"


def test_zeiger_zeigt_position_farbe_und_anteil(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._pipette_umschalten(True)
    _zoom(app, 8)
    ansicht = app.ansichten["ergebnis"]
    x, y = _fenster(ansicht, _mitte_von(app, 3, 0))
    ansicht.event_generate("<Motion>", x=x, y=y)
    ansicht.update()
    assert app.pipette_info.cget("text") == "x 3, y 0 · #00ff00 · RGB 0, 255, 0 · 25,0 %"
    ansicht.event_generate("<Leave>")
    ansicht.update()
    assert app.pipette_info.cget("text").startswith("Zeiger über das Bild")


def test_klick_haelt_farbe_fest_und_markiert_sie(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._pipette_umschalten(True)
    _zoom(app, 8)
    ansicht = app.ansichten["original"]  # auch links: beide liegen deckungsgleich
    _klick(ansicht, _mitte_von(app, 0, 3))
    assert app._festgehalten == (0, 0, 255)
    assert app.pipette_info.cget("text") == "Festgehalten: #0000ff · RGB 0, 0, 255 · 25,0 %"
    assert app.farbliste.find_withtag("markierung")
    _klick(ansicht, (2, 2))  # neben dem Bild: aufheben
    assert app._festgehalten is None and not app.farbliste.find_withtag("markierung")


def test_ziehen_verschiebt_beide_flaechen_ohne_festzuhalten(app, vorlage_pfad):
    app.vars["breite"].set("32")
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 32)  # 1024 Pixel: größer als die Fläche
    app._pipette_umschalten(True)  # auch mit Pipette hält Ziehen nichts fest
    links, rechts = app.ansichten["original"], app.ansichten["ergebnis"]
    _klick(rechts, (200, 200), bis=(100, 120))
    assert app._festgehalten is None
    assert rechts.xview()[0] > 0 and rechts.yview()[0] > 0
    # Gleiche Stelle oben links; die Flächen können 1 px verschieden breit sein.
    assert links.xview()[0] == rechts.xview()[0] and links.yview()[0] == rechts.yview()[0]


def test_kleine_bewegung_gilt_noch_als_klick(app, ui, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._pipette_umschalten(True)
    _zoom(app, 8)
    x, y = _mitte_von(app, 0, 0)
    _klick(app.ansichten["ergebnis"], (x, y), bis=(x + ui.KLICK_TOLERANZ_PX, y))
    assert app._festgehalten == (255, 0, 0)


def test_klick_in_die_farbliste_markiert_und_hebt_wieder_auf(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    liste = app.farbliste
    erste = app.ergebnis.haeufigkeit[0][0]
    for erwartet in (erste, None):
        liste.event_generate("<ButtonRelease-1>", x=20, y=5)
        liste.update()
        assert app._festgehalten == erwartet


def test_neue_vorlage_vergisst_die_festgehaltene_farbe(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._festhalten((0, 0))
    assert app._festgehalten == (255, 0, 0)
    # Dieselbe Vorlage noch einmal: Rot gibt es weiter, gemerkt bleibt es trotzdem nicht.
    laden_und_warten(app, vorlage_pfad)
    assert app._festgehalten is None


def test_festgehaltene_farbe_verschwindet_mit_ihr_aus_dem_ergebnis(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._pipette_umschalten(True)
    app._festhalten((0, 0))
    erstes = app.ergebnis
    app.vars["helligkeit"].set(50)
    warten(
        app.root, lambda: fertig(app) and app.ergebnis is not None and app.ergebnis is not erstes
    )
    assert (255, 0, 0) not in dict(app.ergebnis.haeufigkeit)
    assert app._festgehalten is None
    assert app.pipette_info.cget("text").startswith("Zeiger über das Bild")


# ----------------------------------------------------------------- Pipette als Werkzeug


def _ueber(ansicht, punkt):
    x, y = _fenster(ansicht, punkt)
    ansicht.event_generate("<Motion>", x=x, y=y)
    ansicht.update()


def test_ohne_pipette_kein_messen_und_kein_festhalten(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    assert not app.pipette.get()
    ansicht = app.ansichten["ergebnis"]
    _ueber(ansicht, _mitte_von(app, 3, 0))
    assert app.pipette_info.cget("text") == ""
    assert str(ansicht.cget("cursor")) == ""
    _klick(ansicht, _mitte_von(app, 3, 0))
    assert app._festgehalten is None
    # Der Doppelklick zum Zoomen hält ohne Pipette auch nichts fest.
    _doppelt(ansicht, *_fenster(ansicht, _mitte_von(app, 3, 0)))
    assert app.zoom.get() != "8"
    assert app._festgehalten is None


def test_ohne_pipette_bleibt_die_markierung_aus_der_farbliste_lesbar(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.farbliste.event_generate("<ButtonRelease-1>", x=20, y=5)
    app.farbliste.update()
    assert app.pipette_info.cget("text").startswith("Festgehalten: ")


def test_knopf_schaltet_die_pipette_mit_eigenem_zeiger(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    knopf, ansicht = app.pipette_knopf, app.ansichten["ergebnis"]
    assert knopf.cget("bg") == app.farben["BTN_BG"]
    knopf.invoke()
    assert app.pipette.get()
    assert knopf.cget("bg") == app.farben["ACCENT"]
    _ueber(ansicht, _mitte_von(app, 3, 0))
    assert ".cur" in str(ansicht.cget("cursor"))
    assert app.pipette_info.cget("text").startswith("x 3, y 0 · #00ff00")
    _ueber(ansicht, (2, 2))  # neben dem Bild: gewöhnlicher Zeiger
    assert str(ansicht.cget("cursor")) == ""
    _ueber(ansicht, _mitte_von(app, 3, 0))
    knopf.invoke()
    assert not app.pipette.get()
    assert knopf.cget("bg") == app.farben["BTN_BG"]
    assert app.pipette_info.cget("text") == ""


def test_pipetten_zeiger_auch_aus_ordner_mit_leerzeichen(app, ui, tmp_path, monkeypatch):
    ordner = tmp_path / "mit Leer zeichen"
    ordner.mkdir()
    monkeypatch.setattr(ui.tempfile, "gettempdir", lambda: str(ordner))
    app._pipette_zeiger_spec = None
    spec = app._pipette_zeiger()
    assert "mit Leer zeichen" in spec and ".cur" in spec
    app.ansichten["ergebnis"].configure(cursor=spec)  # ohne TclError


def test_pipetten_zeiger_faellt_hoerbar_aufs_fadenkreuz_zurueck(
    app, ui, tmp_path, monkeypatch, caplog
):
    monkeypatch.setattr(ui.tempfile, "gettempdir", lambda: str(tmp_path / "fehlt" / "auch"))
    app._pipette_zeiger_spec = None
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        assert app._pipette_zeiger() == "tcross"
    assert "Pipetten-Zeiger" in caplog.text


def _taste(app, widget, taste):
    widget.focus_force()
    app.root.update()
    widget.event_generate(taste)
    app.root.update()


def test_taste_i_schaltet_und_esc_beendet(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    for taste, an in (
        ("<KeyPress-i>", True),
        ("<KeyPress-I>", False),
        ("<KeyPress-i>", True),
        ("<Escape>", False),
        ("<Escape>", False),
        ("<Control-KeyPress-i>", False),  # Strg+I bleibt frei
    ):
        _taste(app, app.root, taste)
        assert app.pipette.get() is an, taste
    # Eine feste Auswahlliste nimmt keine Buchstaben an: Dort schaltet I auch.
    _taste(app, app.zoom_wahl, "<KeyPress-i>")
    assert app.pipette.get()


def _einblenden(app, klasse):
    """Rollt die Spalte zum ersten Feld der Klasse; die Karten oben können es verdecken."""
    spalte = app._rollspalte
    app.root.update()
    feld = next(w for w in _alle(spalte) if w.winfo_class() == klasse)
    karten = spalte.winfo_children()[0]
    spalte.yview_moveto((feld.winfo_rooty() - karten.winfo_rooty()) / karten.winfo_height())
    app.root.update()
    return _sichtbar(app, klasse)


def test_i_im_zahlfeld_bleibt_ein_buchstabe(app):
    feld = _einblenden(app, "TSpinbox")
    _taste(app, feld, "<KeyPress-i>")
    assert not app.pipette.get()


def test_pipette_ueberdauert_den_neuaufbau(app):
    app._pipette_umschalten(True)
    app._thema_setzen("dark")
    app.root.update()
    assert app.pipette.get()
    assert app.pipette_knopf.cget("bg") == app.farben["ACCENT"]
    assert str(app.pipette_knopf) in app._tipps


def test_pipettenknopf_zeigt_beim_ueberfahren_tipp_und_farbe(app):
    knopf = app.pipette_knopf
    app._pipette_umschalten(True)
    knopf.event_generate("<Enter>")
    app.root.update()
    assert knopf.cget("bg") == app.farben["ACCENT_DARK"]
    tipp = _tipp_von(app, knopf)
    warten(app.root, lambda: tipp.fenster is not None, 3)
    knopf.event_generate("<Leave>")
    app.root.update()
    assert knopf.cget("bg") == app.farben["ACCENT"]


def test_farbliste_laesst_sich_ausblenden(app):
    assert app.farbliste_rahmen.winfo_ismapped()
    app.farbliste_zeigen.set(False)
    app._farbliste_umschalten()
    app.root.update()
    assert not app.farbliste_rahmen.winfo_ismapped()


def test_mausrad_rollt_die_farbliste(app, vorlage_pfad, tmp_path):
    app.vars["breite"].set("16")
    app.vars["farben"].set("256")
    laden_und_warten(app, _bunt_pfad(tmp_path))
    assert len(app.ergebnis.haeufigkeit) == 256
    vorher = app.farbliste.yview()[0]
    _drehen(app, app.farbliste, app.farbliste)
    assert app.farbliste.yview()[0] > vorher


def test_rasterlinien_auf_beiden_flaechen_deckungsgleich(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.rasterlinien.set(True)
    _zoom(app, 8)
    links, rechts = _linien(app.ansichten["original"]), _linien(app.ansichten["ergebnis"])
    assert len(rechts) == 2 * (4 + 1)
    assert links == rechts
    lage = app._lage
    senkrecht = sorted(c[0] for c in rechts if c[0] == c[2])
    assert senkrecht == [lage["x"] + 8 * i for i in range(5)]


def test_rasterlinien_zeigen_das_raster_der_vorlage(app, tmp_path):
    app.vars["breite"].set("3")
    laden_und_warten(app, _ungleich_pfad(tmp_path))
    app.rasterlinien.set(True)
    _zoom(app, 32)
    raster = app.ergebnis.raster
    lage = app._lage
    senkrecht = sorted({c[0] for c in _linien(app.ansichten["original"]) if c[0] == c[2]})
    erwartet = [round(lage["x"] + k * 3 * 32 / 10) for k in raster.kanten_x]
    assert senkrecht == erwartet
    # Die Zellen der Vorlage sind ungleich breit – sonst prüfte der Test nichts.
    assert erwartet != [lage["x"] + 32 * i for i in range(4)]


def test_rasterlinien_erst_ab_mindestzoom_und_nur_eingeschaltet(app, ui, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, ui.RASTER_MIN_PX)
    assert not _linien(app.ansichten["ergebnis"])  # ausgeschaltet
    app.rasterlinien.set(True)
    _zoom(app, ui.RASTER_MIN_PX)
    assert _linien(app.ansichten["ergebnis"])
    _zoom(app, ui.RASTER_MIN_PX - 1)
    assert not _linien(app.ansichten["ergebnis"])
    assert app.zoom_hinweis.cget("text") == f"Rasterlinien ab {ui.RASTER_MIN_PX}×"


def test_ueberblenden_zeigt_eine_flaeche_mit_trennlinie(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    _zoom(app, 8)
    assert not app.ansichten["original"].winfo_ismapped()
    ansicht = app.ansichten["ergebnis"]
    lage = app._lage
    (linie,) = ansicht.find_withtag("trennlinie")
    assert ansicht.coords(linie)[0] == lage["x"] + 16
    # Rechts der Linie liegt der Ausschnitt des Ergebnisses, links nur das Original.
    rechts = app._fotos["ergebnis_rechts"]
    assert (rechts.width(), rechts.height()) == (16, 32)
    assert rechts.get(0, 0) == (0, 255, 0)


def test_trennlinie_laesst_sich_ziehen(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    _zoom(app, 8)
    app._pipette_umschalten(True)  # sonst hielte ein Klick ohnehin nichts fest
    ansicht = app.ansichten["ergebnis"]
    lage = app._lage
    start = (lage["x"] + 16, lage["y"] + 5)
    _klick(ansicht, start, bis=(lage["x"] + 8, lage["y"] + 5))
    assert app._trenner == 0.25
    assert app._festgehalten is None
    assert ansicht.coords(ansicht.find_withtag("trennlinie")[0])[0] == lage["x"] + 8
    # Fern von Linie und Griff verschiebt Ziehen das Bild und lässt die Linie stehen.
    weit = (lage["x"] + lage["groesse"][0] + 40, lage["y"] + 5)
    _klick(ansicht, weit, bis=(lage["x"] - 50, lage["y"] + 5))
    assert app._trenner == 0.25
    _klick(ansicht, (lage["x"] + 8, lage["y"] + 5), bis=(lage["x"] + 500, lage["y"] + 5))
    assert app._trenner == 1.0
    # Ganz rechts bleibt nur die Linie mit Griff, kein Ergebnisausschnitt.
    teile = ansicht.find_withtag("trenner")
    assert "image" not in {ansicht.type(i) for i in teile}


def test_ueberblenden_zeichnet_rasterlinien_je_seite(app, tmp_path):
    app.vars["breite"].set("3")
    laden_und_warten(app, _ungleich_pfad(tmp_path))
    app.rasterlinien.set(True)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    _zoom(app, 32)
    lage = app._lage
    trenner = app._trenner_x()
    senkrecht = sorted({c[0] for c in _linien(app.ansichten["ergebnis"]) if c[0] == c[2]})
    vorlage = [round(lage["x"] + k * 3 * 32 / 10) for k in app.ergebnis.raster.kanten_x]
    ergebnis = [lage["x"] + 32 * i for i in range(4)]
    links = {k for k in vorlage if k <= trenner}
    rechts = {k for k in ergebnis if k >= trenner}
    assert senkrecht == sorted(links | rechts)
    assert links != {k for k in ergebnis if k <= trenner}


def test_umriss_erweitern_haelt_original_und_ergebnis_deckungsgleich(app, vorlage_pfad):
    app.vars["umriss_an"].set(True)
    app.vars["umriss_erweitern"].set(True)
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    lage = app._lage
    assert app.ergebnis.bild.shape[:2] == (6, 6)
    assert lage["original"] == (lage["x"] + 8, lage["y"] + 8, 4, 4)
    assert app._fotos["original"].width() == 32


def test_ansicht_raster_und_farbliste_ueberleben_den_neustart(ui, tk_wurzel):
    erste = ui.App(tk_wurzel, ablage_aktiv=False)
    erste.ansicht.set("ueberblenden")
    erste.rasterlinien.set(True)
    erste.farbliste_zeigen.set(False)
    erste.schliessen()
    gespeichert = ui.config_laden()
    assert (gespeichert["ansicht"], gespeichert["rasterlinien"], gespeichert["farbliste"]) == (
        "ueberblenden",
        True,
        False,
    )

    wurzel = tk_starten()
    try:
        zweite = ui.App(wurzel, ablage_aktiv=False)
        assert zweite.ansicht.get() == "ueberblenden"
        assert zweite.rasterlinien.get() is True
        assert zweite.farbliste_zeigen.get() is False
        assert zweite.ansicht_wahl.get() == "Überblenden"
    finally:
        wurzel.destroy()


@pytest.mark.parametrize("ansicht", ["kaputt", 3, None])
def test_unbekannte_ansicht_faellt_auf_nebeneinander(ui, tk_wurzel, ansicht):
    ui.config_speichern({"ansicht": ansicht, "rasterlinien": "ja", "farbliste": 0})
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    assert app.ansicht.get() == "nebeneinander"
    assert app.rasterlinien.get() is False
    assert app.farbliste_zeigen.get() is True


# --------------------------------------------------------------- Tooltips

_BEDIENELEMENTE = {"Button", "TCheckbutton", "TRadiobutton", "TCombobox", "TSpinbox", "TScale"}


def _alle(widget):
    yield widget
    for kind in widget.winfo_children():
        yield from _alle(kind)


def _tipp_von(app, widget):
    return app._tipps[str(widget)]


def _tipp_text(tipp):
    return tipp.fenster.winfo_children()[0].cget("text")


def _oeffnen_knopf(app, ui):
    # Über den Tipp gesucht, nicht als erster Knopf: Davor stehen die Voreinstellungen.
    return next(
        w
        for w in _alle(app.root)
        if w.winfo_class() == "Button" and app._tipps[str(w)].inhalt in ui.TEXTE["tipp_oeffnen"]
    )


def test_jedes_bedienelement_hat_einen_tipp(app):
    ohne = [
        f"{w.winfo_class()} {w}"
        for w in _alle(app.root)
        if w.winfo_class() in _BEDIENELEMENTE and str(w) not in app._tipps
    ]
    assert ohne == []
    # Auch Beschriftungen neben Reglern erklären, was der Regler tut.
    assert len(app._tipps) > 40


def test_tipp_erscheint_nach_kurzer_ruhe_und_geht_beim_verlassen(app, ui):
    knopf = _oeffnen_knopf(app, ui)
    tipp = _tipp_von(app, knopf)
    knopf.event_generate("<Enter>")
    app.root.update()
    assert tipp.fenster is None
    warten(app.root, lambda: tipp.fenster is not None, 3)
    assert _tipp_text(tipp) == ui.TEXTE["tipp_oeffnen"][0]
    # Unter dem Element, nicht darauf: Sonst verdeckt er, worauf man zeigt.
    assert tipp.fenster.winfo_rooty() >= knopf.winfo_rooty() + knopf.winfo_height()
    knopf.event_generate("<Leave>")
    app.root.update()
    assert tipp.fenster is None


def test_tipp_bricht_lange_texte_um(app, ui):
    tipp = next(t for t in app._tipps.values() if t.inhalt == ui.TEXTE["tipp_indiziert"][0])
    tipp.zeigen()
    app.root.update()
    assert tipp.fenster.winfo_width() <= app._px(ui.TIPP_BREITE_PX) + app._px(40)
    assert tipp.fenster.winfo_height() > 3 * app._px(16)
    tipp.verbergen()


def test_klick_verbirgt_den_tipp_und_der_fokus_danach_ruft_ihn_nicht(app):
    feld = next(w for w in _alle(app.root) if w.winfo_class() == "TSpinbox")
    tipp = _tipp_von(app, feld)
    tipp.zeigen()
    feld.event_generate("<ButtonPress-1>")
    app.root.update()
    assert tipp.fenster is None
    feld.event_generate("<FocusIn>")
    ruhen(app.root, 0.8)
    assert tipp.fenster is None


def test_tab_taste_zeigt_den_tipp_esc_verbirgt_ihn(app):
    feld = next(w for w in _alle(app.root) if w.winfo_class() == "TSpinbox")
    tipp = _tipp_von(app, feld)
    # Tasten gehen an das Element mit dem Fokus – wie nach der Tab-Taste. Den Fokus
    # meldet der Test selbst: Den echten kann ein anderes Programm gerade halten.
    feld.focus_force()
    feld.event_generate("<KeyPress>", keysym="Shift_L")
    feld.event_generate("<FocusIn>")
    warten(app.root, lambda: tipp.fenster is not None, 3)
    feld.event_generate("<Escape>")
    app.root.update()
    assert tipp.fenster is None


def test_fokus_nach_mausklick_zeigt_keinen_tipp_nach_taste_schon(app):
    # Nach der Wahl aus einer Aufklappliste kehrt der Fokus ins Feld zurück; die
    # letzte Eingabe war ein Mausklick. Simuliert wird er neben dem Feld, damit sich
    # die Liste hier nicht öffnet.
    feld = app.zoom_wahl
    tipp = _tipp_von(app, feld)
    app.ansichten["ergebnis"].event_generate("<ButtonPress-1>", x=5, y=5)
    feld.event_generate("<FocusIn>")
    ruhen(app.root, 0.8)
    assert tipp.fenster is None
    feld.focus_force()
    feld.event_generate("<KeyPress>", keysym="Shift_L")
    feld.event_generate("<FocusIn>")
    warten(app.root, lambda: tipp.fenster is not None, 3)
    tipp.verbergen()


def test_klick_in_die_vorschau_schliesst_jeden_tipp(app):
    tipp = _tipp_von(app, app.zoom_wahl)
    tipp.zeigen()
    assert tipp.fenster is not None
    app.ansichten["ergebnis"].event_generate("<ButtonPress-1>", x=5, y=5)
    app.root.update()
    assert tipp.fenster is None


def test_tipp_verschwindet_nach_einer_weile_von_selbst(app, ui, monkeypatch):
    monkeypatch.setattr(ui, "TIPP_DAUER_MS", 200)
    tipp = _tipp_von(app, app.zoom_wahl)
    tipp.zeigen()
    assert tipp.fenster is not None
    warten(app.root, lambda: tipp.fenster is None, 3)


def test_mit_gedrueckter_maustaste_erscheint_kein_tipp(app):
    schieber = next(w for w in _alle(app.root) if w.winfo_class() == "TScale")
    tipp = _tipp_von(app, schieber)
    schieber.event_generate("<Enter>", state=0x100)
    ruhen(app.root, 0.8)
    assert tipp.fenster is None


def test_tipp_folgt_sprache_und_farbschema(app, ui):
    app._thema_setzen("dark")
    app._sprache_setzen("en")
    knopf = _oeffnen_knopf(app, ui)
    tipp = _tipp_von(app, knopf)
    tipp.zeigen()
    beschriftung = tipp.fenster.winfo_children()[0]
    assert beschriftung.cget("text") == ui.TEXTE["tipp_oeffnen"][1]
    assert beschriftung.cget("bg") == ui.THEMES["dark"]["CARD"]
    tipp.verbergen()


def test_offener_tipp_verschwindet_beim_neuaufbau(app):
    knopf = next(w for w in _alle(app.root) if w.winfo_class() == "Button")
    tipp = _tipp_von(app, knopf)
    tipp.zeigen()
    fenster = tipp.fenster
    app._thema_setzen("dark")
    app.root.update()
    assert not fenster.winfo_exists()
    assert tipp.fenster is None
    # Nur die neuen Elemente haben Tipps; die alten sind mit dem Abbau vergessen.
    assert all(t.widget.winfo_exists() for t in app._tipps.values())


# ----------------------------------------------------------------- Rollbalken


def _balken_von(app, leinwand):
    return next(b for b in app._rollbalken_liste if b.leinwand is leinwand)


def _volle_farbliste(app, tmp_path):
    app.vars["breite"].set("16")
    app.vars["farben"].set("256")
    laden_und_warten(app, _bunt_pfad(tmp_path))
    app.root.update()
    return _balken_von(app, app.farbliste)


def test_keine_ttk_rollbalken_mehr(app):
    assert not [w for w in _alle(app.root) if w.winfo_class() == "TScrollbar"]
    assert {b.leinwand for b in app._rollbalken_liste} == {app._rollspalte, app.farbliste}


def test_rollbalken_zeigt_griff_nur_bei_ueberlauf(app, tmp_path):
    balken = _balken_von(app, app.farbliste)
    app.root.update()
    assert balken.griff() is None
    assert not balken.find_withtag("griff")
    balken = _volle_farbliste(app, tmp_path)
    oben, unten = balken.griff()
    assert oben == 0
    assert 0 < unten < balken.winfo_height()
    (griff,) = balken.find_withtag("griff")
    assert balken.itemcget(griff, "fill") == app.farben["MUTED"]


def test_rollbalken_folgt_der_leinwand(app, tmp_path):
    balken = _volle_farbliste(app, tmp_path)
    app.farbliste.yview_moveto(1.0)
    app.root.update()
    oben, unten = balken.griff()
    assert unten == pytest.approx(balken.winfo_height())
    assert oben > 0
    (griff,) = balken.find_withtag("griff")
    assert balken.coords(griff)[1::2] == pytest.approx([oben, unten])


def test_klick_neben_den_griff_blaettert(app, tmp_path):
    balken = _volle_farbliste(app, tmp_path)
    oben, unten = balken.griff()
    hoehe_sichtbar = app.farbliste.yview()[1] - app.farbliste.yview()[0]
    balken.event_generate("<ButtonPress-1>", x=2, y=balken.winfo_height() - 2)
    balken.event_generate("<ButtonRelease-1>", x=2, y=balken.winfo_height() - 2)
    app.root.update()
    assert app.farbliste.yview()[0] == pytest.approx(hoehe_sichtbar, abs=0.02)
    neu = balken.griff()
    balken.event_generate("<ButtonPress-1>", x=2, y=1)
    app.root.update()
    assert app.farbliste.yview()[0] == 0
    assert balken.griff()[0] < neu[0]


def test_griff_ziehen_rollt_und_leuchtet(app, tmp_path):
    balken = _volle_farbliste(app, tmp_path)
    oben, unten = balken.griff()
    mitte = round((oben + unten) / 2)
    balken.event_generate("<ButtonPress-1>", x=2, y=mitte)
    app.root.update()
    (griff,) = balken.find_withtag("griff")
    assert balken.itemcget(griff, "fill") == app.farben["ACCENT"]
    balken.event_generate("<B1-Motion>", x=2, y=balken.winfo_height() + 50, state=0x100)
    app.root.update()
    assert app.farbliste.yview()[1] == pytest.approx(1.0)
    balken.event_generate("<ButtonRelease-1>", x=2, y=balken.winfo_height())
    app.root.update()
    (griff,) = balken.find_withtag("griff")
    assert balken.itemcget(griff, "fill") == app.farben["MUTED"]


def test_mausrad_ueber_dem_rollbalken_rollt(app, tmp_path):
    balken = _volle_farbliste(app, tmp_path)
    _drehen(app, balken, balken)
    assert app.farbliste.yview()[0] > 0


def test_rollbalken_folgt_dem_farbschema(app, tmp_path):
    _volle_farbliste(app, tmp_path)
    app._thema_setzen("dark")
    app.root.update()
    balken = _balken_von(app, app.farbliste)
    assert balken.cget("bg") == app.farben["BG"]
    (griff,) = balken.find_withtag("griff")
    assert balken.itemcget(griff, "fill") == app.farben["MUTED"]


def test_farbliste_zeichnet_nur_bei_neuer_breite_neu(app, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(app, "_farbliste_zeichnen", lambda: aufrufe.append(1))

    class Groesse:
        def __init__(self, breite, hoehe):
            self.width, self.height = breite, hoehe

    app._liste_breite = None
    app._farbliste_breite(Groesse(200, 300))
    app._farbliste_breite(Groesse(200, 500))
    assert len(aufrufe) == 1
    app._farbliste_breite(Groesse(220, 500))
    assert len(aufrufe) == 2


# ----------------------------------------------------------------- Trennlinie und Zoom


def _gross_ueberblendet(app, vorlage_pfad):
    """Ergebnis 32 × 32 bei Zoom 32: viel breiter als die Ansicht."""
    app.vars["breite"].set("32")
    laden_und_warten(app, vorlage_pfad)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    ruhen(app.root, 0.3)  # die Fläche wird breiter; ihr Neuzeichnen abwarten
    _zoom(app, 32)
    return app.ansichten["ergebnis"]


def _sichtbar_x(ansicht):
    return ansicht.canvasx(0), ansicht.canvasx(ansicht.winfo_width())


def test_trennlinie_bleibt_beim_verschieben_im_blick(app, vorlage_pfad):
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    for anteil in (0.0, 0.4, 1.0):
        ansicht.xview_moveto(anteil)
        app._gleichlauf(ansicht)
        app._trenner_zeichnen()
        app.root.update()
        links, rechts = _sichtbar_x(ansicht)
        (linie,) = ansicht.find_withtag("trennlinie")
        assert ansicht.coords(linie)[0] == pytest.approx((links + rechts) / 2, abs=1)


def test_trennlinie_beim_ziehen_des_bildes_mitgefuehrt(app, vorlage_pfad):
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    lage = app._lage
    start = (lage["x"] + 40, lage["y"] + 40)
    _klick(ansicht, start, bis=(lage["x"] + 400, lage["y"] + 40))
    links, rechts = _sichtbar_x(ansicht)
    (linie,) = ansicht.find_withtag("trennlinie")
    assert ansicht.coords(linie)[0] == pytest.approx((links + rechts) / 2, abs=1)


def test_trennlinie_hat_runden_griff_in_der_sichtbaren_mitte(app, vorlage_pfad):
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    teile = ansicht.find_withtag("griff")
    kreis = [i for i in teile if ansicht.type(i) == "oval"][-1]  # der innere, obenauf
    assert sum(ansicht.type(i) == "polygon" for i in teile) == 2
    x0, y0, x1, y1 = ansicht.coords(kreis)
    assert (x0 + x1) / 2 == pytest.approx(app._trenner_x())
    oben, unten = ansicht.canvasy(0), ansicht.canvasy(ansicht.winfo_height())
    assert (y0 + y1) / 2 == pytest.approx((oben + unten) / 2, abs=1)
    assert x1 - x0 == 2 * app._px(ui_konstante(app, "TRENNER_GRIFF_PX"))


def ui_konstante(app, name):
    return getattr(sys.modules[type(app).__module__], name)


def test_griff_laesst_sich_neben_der_linie_greifen(app, vorlage_pfad):
    app.vars["breite"].set("4")
    laden_und_warten(app, vorlage_pfad)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    ruhen(app.root, 0.3)  # die Fläche wird breiter; ihr Neuzeichnen abwarten
    _zoom(app, 16)
    app._pipette_umschalten(True)  # sonst hielte ein Klick ohnehin nichts fest
    ansicht = app.ansichten["ergebnis"]
    r = app._px(ui_konstante(app, "TRENNER_GRIFF_PX"))
    fang = app._px(ui_konstante(app, "TRENNER_FANG_PX"))
    x, y = app._trenner_x(), app._griff_y()
    seitlich = x + (fang + r) / 2  # außerhalb des Fangs der Linie, im Kreis
    assert fang < seitlich - x < r
    _klick(ansicht, (seitlich, y))  # nur greifen, nicht ziehen: hält keine Farbe fest
    assert app._festgehalten is None
    assert app._trenner == 0.5
    _klick(ansicht, (seitlich, y), bis=(app._lage["x"] - 20, y))
    assert app._trenner == 0.0
    assert app._festgehalten is None


def test_doppelklick_auf_die_linie_setzt_sie_in_die_mitte(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    _zoom(app, 8)
    ansicht = app.ansichten["ergebnis"]
    lage = app._lage
    _klick(ansicht, (lage["x"] + 16, lage["y"] + 5), bis=(lage["x"] + 8, lage["y"] + 5))
    assert app._trenner == 0.25
    _doppelt(ansicht, *_fenster(ansicht, (lage["x"] + 8, lage["y"] + 5)))
    assert app._trenner == 0.5
    assert app.zoom.get() == "8"


def _doppelt(ansicht, x, y):
    """Zwei schnelle Klicks; Tk meldet den zweiten als Doppelklick."""
    zeit = next(_uhr)
    for schritt in (0, 40):
        ansicht.event_generate("<ButtonPress-1>", x=x, y=y, time=zeit + schritt)
        ansicht.event_generate("<ButtonRelease-1>", x=x, y=y, time=zeit + schritt + 10)
    ansicht.update()


def _bildstelle(app, ansicht, x, y):
    lage = app._lage
    return (
        (ansicht.canvasx(x) - lage["x"]) / lage["groesse"][0],
        (ansicht.canvasy(y) - lage["y"]) / lage["groesse"][1],
    )


def test_doppelklick_wechselt_zwischen_einpassen_und_nahansicht(app, vorlage_pfad):
    app.vars["breite"].set("32")
    laden_und_warten(app, vorlage_pfad)
    ansicht = app.ansichten["ergebnis"]
    assert app.zoom.get() == "fit"
    lage = app._lage
    x, y = _fenster(
        ansicht, (lage["x"] + lage["groesse"][0] // 3, lage["y"] + lage["groesse"][1] // 2)
    )
    vorher = _bildstelle(app, ansicht, x, y)
    _doppelt(ansicht, x, y)
    stufe = int(app.zoom.get())
    assert stufe >= ui_konstante(app, "DETAIL_ZOOM")
    assert app.zoom_wahl.get() == f"{stufe}×"
    assert app._festgehalten is None  # Pipette aus: der erste Klick misst nicht
    # Die angeklickte Stelle bleibt unter dem Zeiger.
    assert _bildstelle(app, ansicht, x, y) == pytest.approx(vorher, abs=1 / 32)
    _doppelt(ansicht, x, y)
    assert app.zoom.get() == "fit"
    assert app.zoom_wahl.get() == app.t("einpassen")


def test_mausrad_ueber_der_vorschau_zoomt_um_den_zeiger(app, tmp_path):
    app.vars["breite"].set("64")
    laden_und_warten(app, _bunt_pfad(tmp_path, kante=4))
    _zoom(app, 24)  # schon bei 24× ragt das Bild in beide Richtungen hinaus
    ansicht = app.ansichten["ergebnis"]
    lage = app._lage
    assert lage["groesse"][1] > ansicht.winfo_height()
    x, y = ansicht.winfo_width() * 3 // 4, ansicht.winfo_height() // 3
    vorher = _bildstelle(app, ansicht, x, y)
    app.root.attributes("-topmost", True)
    app.root.update()
    rx, ry = ansicht.winfo_rootx() + x, ansicht.winfo_rooty() + y
    ansicht.event_generate("<MouseWheel>", delta=120, rootx=rx, rooty=ry, x=x, y=y)
    app.root.update()
    assert app.zoom.get() == "32"
    assert _bildstelle(app, ansicht, x, y) == pytest.approx(vorher, abs=1 / 32)
    ansicht.event_generate("<MouseWheel>", delta=-120, rootx=rx, rooty=ry, x=x, y=y)
    app.root.update()
    assert app.zoom.get() == "24"


def test_neuzeichnen_haelt_die_mitte_der_ansicht(app, vorlage_pfad):
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    ansicht.xview_moveto(0.3)
    ansicht.yview_moveto(0.6)
    app._gleichlauf(ansicht)
    app.root.update()
    vorher = (ansicht.xview()[0], ansicht.yview()[0])
    app._vorschau_zeichnen()
    app.root.update()
    assert (ansicht.xview()[0], ansicht.yview()[0]) == pytest.approx(vorher, abs=0.01)


def test_strg_0_passt_ein(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    app.root.focus_force()
    app.root.update()
    app.root.event_generate("<Control-Key-0>")
    app.root.update()
    assert app.zoom.get() == "fit"
    assert app.zoom_wahl.get() == app.t("einpassen")


def test_neues_bild_setzt_die_ansicht_zurueck_und_behaelt_regler(app, vorlage_pfad):
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    app.vars["umriss_an"].set(True)  # ein Regler, der das Ergebnis nicht umfärbt
    app._trenner = 0.2
    app._festgehalten = next(iter(app._anteile))
    ansicht.xview_moveto(0.5)
    # Dieselbe Datei noch einmal: Grün kommt wieder vor und bliebe sonst festgehalten.
    laden_und_warten(app, vorlage_pfad)
    app.root.update()
    assert app.zoom.get() == "fit"
    assert app.zoom_wahl.get() == app.t("einpassen")
    assert app._trenner == 0.5
    assert app._festgehalten is None
    assert ansicht.xview()[0] == 0
    assert app.vars["umriss_an"].get()
    assert app.vars["breite"].get() == "32"


def test_neues_ergebnis_behaelt_zoom_stelle_und_trennlinie(app, vorlage_pfad, zaehler):
    # Gegenprobe zum neuen Bild: Ein Regler rechnet neu, die Ansicht bleibt.
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    app._trenner = 0.2
    ansicht.xview_moveto(0.5)
    ansicht.yview_moveto(0.3)
    app._gleichlauf(ansicht)
    app.root.update()
    vorher = (ansicht.xview()[0], ansicht.yview()[0])
    zahl = len(zaehler)
    app.vars["helligkeit"].set(30)
    warten(app.root, lambda: len(zaehler) > zahl)
    warten(app.root, lambda: fertig(app))
    ruhen(app.root, 0.2)
    assert app.zoom.get() == "32"
    assert app._trenner == 0.2
    assert (ansicht.xview()[0], ansicht.yview()[0]) == pytest.approx(vorher, abs=0.01)


def test_trennlinie_folgt_beim_ziehen_dem_sichtbaren_teil(app, vorlage_pfad):
    ansicht = _gross_ueberblendet(app, vorlage_pfad)
    ansicht.xview_moveto(0.4)
    app._gleichlauf(ansicht)
    app._trenner_zeichnen()
    app.root.update()
    links, rechts = _sichtbar_x(ansicht)
    y = app._griff_y()
    ziel = links + (rechts - links) / 4
    _klick(ansicht, (app._trenner_x(), y), bis=(ziel, y))
    assert app._trenner == pytest.approx(0.25, abs=0.01)
    (linie,) = ansicht.find_withtag("trennlinie")
    assert ansicht.coords(linie)[0] == pytest.approx(ziel, abs=1)


def _hoher_balken(app, hoehe_inhalt):
    """Ein Rollbalken an einer Leinwand, deren Inhalt viel höher ist als sie."""
    fenster = tk.Toplevel(app.root)
    leinwand = tk.Canvas(fenster, width=100, height=200, highlightthickness=0, bd=0)
    balken = ui_konstante(app, "Rollbalken")(fenster, leinwand, app.farben, 10)
    balken.pack(side="right", fill="y")
    leinwand.pack(side="left", fill="both", expand=True)
    leinwand.configure(scrollregion=(0, 0, 100, hoehe_inhalt))
    fenster.update()
    return fenster, leinwand, balken


def test_mindestgriff_laesst_sich_ueber_die_ganze_strecke_ziehen(app):
    fenster, leinwand, balken = _hoher_balken(app, 200_000)
    try:
        hoehe = balken.winfo_height()
        mindest = ui_konstante(app, "ROLLGRIFF_MIN_PX")
        oben, unten = balken.griff()
        assert (oben, unten - oben) == (0, mindest)
        strecke = hoehe - mindest
        balken.event_generate("<ButtonPress-1>", x=2, y=5)
        balken.event_generate("<B1-Motion>", x=2, y=5 + strecke // 2, state=0x100)
        fenster.update()
        # Der Griff bleibt unter dem Zeiger, die Leinwand steht in der Mitte.
        assert balken.griff()[0] == pytest.approx(strecke // 2, abs=1)
        assert leinwand.yview()[0] == pytest.approx(0.5, abs=0.01)
        balken.event_generate("<B1-Motion>", x=2, y=hoehe + 50, state=0x100)
        fenster.update()
        assert leinwand.yview()[1] == pytest.approx(1.0)
        assert balken.griff()[1] == pytest.approx(hoehe)
        balken.event_generate("<B1-Motion>", x=2, y=-50, state=0x100)
        fenster.update()
        assert leinwand.yview()[0] == 0
        assert balken.griff()[0] == 0
        balken.event_generate("<ButtonRelease-1>", x=2, y=0)
    finally:
        fenster.destroy()


# ----------------------------------------------------------------- Verlauf, Leeren, Nachfrage


@pytest.fixture
def schnell(ui, monkeypatch):
    monkeypatch.setattr(ui, "VERLAUF_RUHE_MS", 50)


def _gemerkt(app):
    ruhen(app.root, 0.2)


def _knopf_an(knopf):
    return str(knopf.cget("state")) == "normal"


def test_gezogener_regler_ist_ein_schritt(app, schnell):
    hell = app.vars["helligkeit"]
    assert not _knopf_an(app.rueckgaengig_knopf)
    schieber = next(w for w in _alle(app.root) if w.winfo_class() == "TScale")
    app._klick_irgendwo(SimpleNamespace(widget=schieber))  # der Regler wird gezogen
    for wert in (110.4, 120.7, 130.2):
        hell.set(wert)
        _gemerkt(app)  # länger als die Ruhe – trotzdem kein Schritt
    assert not app._verlauf.kann_zurueck()
    app._loslassen_irgendwo()
    _gemerkt(app)
    assert app._verlauf.kann_zurueck() and len(app._verlauf.staende) == 2
    assert _knopf_an(app.rueckgaengig_knopf) and not _knopf_an(app.wiederholen_knopf)
    app.rueckgaengig()
    assert app._ganz(hell) == 100
    assert not _knopf_an(app.rueckgaengig_knopf) and _knopf_an(app.wiederholen_knopf)
    app.wiederholen()
    assert app._ganz(hell) == 130


def test_maustaste_im_fenster_haelt_den_schritt_auf(app, schnell):
    schieber = next(w for w in _alle(app.root) if w.winfo_class() == "TScale")
    schieber.event_generate("<ButtonPress-1>", x=1, y=1)
    app.vars["helligkeit"].set(140)
    _gemerkt(app)
    assert not app._verlauf.kann_zurueck()
    schieber.event_generate("<ButtonRelease-1>", x=1, y=1)
    app.vars["helligkeit"].set(140)  # der Regler meldet beim Loslassen seinen Wert
    _gemerkt(app)
    assert app._verlauf.kann_zurueck()


def test_ruhe_trennt_schritte_und_strg_z_nimmt_auch_das_eben_geaenderte(app, schnell):
    app.vars["kontrast"].set(80)
    _gemerkt(app)
    app.vars["kontrast"].set(60)  # sofort danach, noch nicht festgehalten
    _taste(app, app.leeren_knopf, "<Control-z>")
    assert app._ganz(app.vars["kontrast"]) == 80
    _taste(app, app.leeren_knopf, "<Control-z>")
    assert app._ganz(app.vars["kontrast"]) == 100
    _taste(app, app.leeren_knopf, "<Control-y>")
    assert app._ganz(app.vars["kontrast"]) == 80
    # Nach dem Zurückgehen entsteht durch die Wiederherstellung kein neuer Schritt.
    _gemerkt(app)
    assert app._verlauf.kann_vor()


def test_alles_zuruecksetzen_ist_ein_schritt_mit_palette(app, ui, schnell):
    palette = pk.Palette(np.array([[1, 2, 3], [4, 5, 6]]), [], "Probe")
    app.palette = palette
    werte = {
        "palette_pfad": "probe.gpl",
        "farben_modus": "palette",
        "helligkeit": 70,
        "umriss_farbe": "#ff0000",
        "skalieren": "8",
    }
    for name, wert in werte.items():
        app.vars[name].set(wert)
    _gemerkt(app)
    app.vars["helligkeit"].set(60)
    _gemerkt(app)
    app.rueckgaengig()  # jetzt gäbe es etwas zu wiederholen – bis zum Zurücksetzen
    app.alles_zuruecksetzen()
    # Sofort ein eigener Schritt: Das Wiederholbare verfällt, ohne auf die Ruhe zu warten.
    assert app._verlauf.aktuell.palette is None
    assert not _knopf_an(app.wiederholen_knopf)
    assert app.werte() == ui.VORGABEN
    assert app.palette is None
    assert app.palette_label.cget("text") == app.t("keine_palette")
    assert app.umriss_muster.cget("bg") == "#000000"
    app.rueckgaengig()
    assert {n: app.werte()[n] for n in werte} == werte
    assert app.palette is palette
    assert app.umriss_muster.cget("bg") == "#ff0000"


def test_neues_bild_beginnt_einen_neuen_verlauf(app, schnell, vorlage_pfad):
    app.vars["helligkeit"].set(90)
    _gemerkt(app)
    assert _knopf_an(app.rueckgaengig_knopf)
    laden_und_warten(app, vorlage_pfad)
    assert not app._verlauf.kann_zurueck()
    assert not _knopf_an(app.rueckgaengig_knopf)
    assert app._ganz(app.vars["helligkeit"]) == 90  # die Regler bleiben


def test_neuaufbau_behaelt_verlauf_und_knopfzustand(app, schnell):
    app.vars["helligkeit"].set(90)
    _gemerkt(app)
    app._sprache_setzen("en")
    assert _knopf_an(app.rueckgaengig_knopf) and not _knopf_an(app.wiederholen_knopf)
    app.rueckgaengig()
    assert app._ganz(app.vars["helligkeit"]) == 100


def test_ohne_aenderung_wird_nicht_gefragt(app, nachfragen, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["skalieren"].set("8")  # ändert nur das Speichern, nicht das Ergebnis
    laden_und_warten(app, vorlage_pfad)
    assert nachfragen["fragen"] == []


def test_geaendertes_ergebnis_fragt_vor_neuem_bild(app, nachfragen, vorlage_pfad, vier_felder):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    nachfragen["antwort"] = None  # Abbrechen
    app.vorlage_setzen(vier_felder, "andere.png")
    titel, inhalt, antworten = nachfragen["fragen"][-1]
    assert titel == "Ergebnis speichern?"
    assert "felder.png" in inhalt
    assert antworten == ["speichern", "verwerfen"]
    assert app.vorlage_name == "felder.png"
    nachfragen["antwort"] = "verwerfen"
    app.vorlage_setzen(vier_felder, "andere.png")
    assert app.vorlage_name == "andere.png"
    assert not app._ungespeichert()


def test_nach_dem_speichern_wird_nicht_mehr_gefragt(
    app, ui, monkeypatch, nachfragen, vorlage_pfad, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "a.png"))
    app.bild_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    assert not app._ungespeichert()
    app.vars["helligkeit"].set(110)
    assert app._ungespeichert()
    app.vars["helligkeit"].set(120)  # zurück auf den gespeicherten Stand
    assert not app._ungespeichert()


def test_palette_speichern_gilt_nicht_als_ergebnis_gespeichert(
    app, ui, monkeypatch, vorlage_pfad, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "a.gpl"))
    app.palette_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    assert app._ungespeichert()


def test_antwort_speichern_speichert_erst_und_macht_dann_weiter(
    app, ui, monkeypatch, nachfragen, vorlage_pfad, vier_felder, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)
    nachfragen["antwort"] = "speichern"
    ziel = tmp_path / "gerettet.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    app.vorlage_setzen(vier_felder, "andere.png")
    assert ziel.is_file()  # gespeichert, bevor das neue Bild kam
    assert app.vorlage_name == "andere.png"


def test_abgebrochenes_oder_gescheitertes_speichern_haelt_das_bild(
    app, ui, monkeypatch, nachfragen, vorlage_pfad, vier_felder, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)
    nachfragen["antwort"] = "speichern"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: "")
    app.vorlage_setzen(vier_felder, "andere.png")
    assert app.vorlage_name == "felder.png"

    def scheitern(*_a, **_k):
        raise OSError("Datenträger voll")

    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "x.png"))
    monkeypatch.setattr(ui.pk, "png_speichern", scheitern)
    app.vorlage_setzen(vier_felder, "andere.png")
    assert app.vorlage_name == "felder.png"
    assert app.status == ("fehler", "Datenträger voll")
    assert app._ungespeichert()


def test_schliessen_fragt_und_abbrechen_laesst_offen(app, nachfragen, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    nachfragen["antwort"] = None
    app.schliessen()
    assert not app._geschlossen
    assert app.root.winfo_exists()
    assert len(nachfragen["fragen"]) == 1


def test_leeren_fragt_und_entfernt_vorlage_und_ergebnis(app, ui, nachfragen, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._festgehalten = (0, 0, 0)
    app._zoom_setzen("2")
    nachfragen["antwort"] = None
    app.leeren()
    assert nachfragen["fragen"][-1][0] == "Leeren?"
    assert app.vorlage is not None
    nachfragen["antwort"] = "leeren"
    app.leeren()
    assert app.vorlage is None and app.ergebnis is None and app._festgehalten is None
    assert app.status == ("leer", ui.TEXTE["status_leer"][0])
    assert app.vorlage_label.cget("text") == app.t("keine_vorlage")
    assert app.zoom.get() == "fit"
    assert app._lage is None and app._anteile == {}
    assert app.farbliste_titel.cget("text") == app.t("farbliste")
    app.leeren()  # ohne Vorlage: nichts zu fragen
    assert len(nachfragen["fragen"]) == 2


def test_leeren_mit_geaendertem_ergebnis_fragt_nach_dem_speichern(app, nachfragen, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    app.leeren()
    assert nachfragen["fragen"][-1][2] == ["speichern", "verwerfen"]
    assert app.vorlage is None


def test_leeren_verwirft_eine_laufende_rechnung(app, zaehler, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    rechnungen = len(zaehler)
    app.vars["helligkeit"].set(120)
    app._rechnen_starten()  # die Rechnung läuft schon
    app.leeren()
    warten(app.root, lambda: len(zaehler) > rechnungen, 5)
    ruhen(app.root, 0.6)
    assert app.ergebnis is None
    assert app.status[0] == "leer"


def test_nachfrage_im_hausstil_mit_tasten(app):
    ergebnisse, gebremst = [], []
    for aktion in ("zweite", "esc", "schliessen", "enter"):

        def antworten(aktion=aktion):
            fenster = app._frage_fenster
            knoepfe = [w for w in _alle(fenster) if w.winfo_class() == "Button"]
            assert [k.cget("text") for k in knoepfe] == ["Speichern", "Verwerfen", "Abbrechen"]
            assert fenster.focus_get() is knoepfe[0]
            assert knoepfe[0].cget("bg") == app.farben["ACCENT"]
            if aktion == "zweite":
                knoepfe[1].invoke()
            elif aktion == "esc":
                fenster.event_generate("<Escape>")
            elif aktion == "schliessen":
                fenster.tk.call(fenster.protocol("WM_DELETE_WINDOW"))
            else:
                knoepfe[0].event_generate("<Return>")

        app.root.after(300, antworten)
        # Notbremse: Reagiert der Dialog nicht, schließt sie ihn, und der Test wird rot
        # statt zu hängen.
        notbremse = app.root.after(
            5000, lambda a=aktion: (gebremst.append(a), app._frage_fenster.destroy())
        )
        ergebnisse.append(
            app._nachfrage(
                "Titel",
                "Frage?",
                [("speichern", "antwort_speichern"), ("verwerfen", "antwort_verwerfen")],
            )
        )
        app.root.after_cancel(notbremse)
    assert gebremst == []
    assert ergebnisse == ["verwerfen", None, None, "speichern"]
    assert app._frage_fenster is None


# ----------------------------------------------------------------- Funde der Prüfung


def test_speichern_vor_dem_neuen_ergebnis_gilt_nur_fuer_das_gezeigte_bild(
    app, ui, monkeypatch, vorlage_pfad, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)  # das neue Ergebnis ist noch nicht da
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "a.png"))
    assert app.bild_speichern(warten=True)
    assert app._ungespeichert()  # gespeichert ist das alte Bild, nicht die neuen Regler
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)
    assert app._ungespeichert()


def test_ergebnis_das_nach_weiteren_aenderungen_kommt_gilt_fuer_seinen_auftrag(
    app, ui, monkeypatch, vorlage_pfad, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    vorher = app.ergebnis
    app.vars["helligkeit"].set(120)
    app.root.after_cancel(app._entprellen_id)
    app._rechnen_starten()  # rechnet für 120 …
    app.vars["helligkeit"].set(130)  # … während der Regler schon weiter ist
    app.root.after_cancel(app._entprellen_id)
    app._entprellen_id = None
    warten(app.root, lambda: app.ergebnis is not vorher and fertig(app))
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "a.png"))
    assert app.bild_speichern(warten=True)
    assert app._ungespeichert()  # gespeichert ist das Bild zu 120
    app.vars["helligkeit"].set(120)
    assert not app._ungespeichert()


def test_kuerzel_ruhen_bei_offener_nachfrage(app, vorlage_pfad, monkeypatch):
    laden_und_warten(app, vorlage_pfad)
    geoeffnet = []
    monkeypatch.setattr(app, "oeffnen", lambda: geoeffnet.append(1))
    app.vars["helligkeit"].set(120)
    app._verlauf_festhalten(sofort=True)
    gebremst = []

    def tasten():
        fokus = app._frage_fenster.focus_get()
        for taste in ("<Control-o>", "<Control-z>"):
            fokus.event_generate(taste)
        app.root.update()
        fokus.event_generate("<Escape>")

    app.root.after(300, tasten)
    notbremse = app.root.after(5000, lambda: (gebremst.append(1), app._frage_fenster.destroy()))
    antwort = app._nachfrage("Titel", "Frage?", [("speichern", "antwort_speichern")])
    app.root.after_cancel(notbremse)
    assert gebremst == [] and antwort is None
    assert geoeffnet == [] and app._ganz(app.vars["helligkeit"]) == 120
    assert app._frage_fenster is None
    _taste(app, app.leeren_knopf, "<Control-o>")  # danach wirken sie wieder
    assert geoeffnet == [1]


def test_klick_auf_eine_auswahlliste_haelt_keinen_schritt_auf(app, schnell):
    # Die aufgeklappte Liste meldet ihr Loslassen nicht ans Hauptfenster.
    app._klick_irgendwo(SimpleNamespace(widget=app.zoom_wahl))
    assert not app._maus_unten
    app.vars["helligkeit"].set(120)
    _gemerkt(app)
    assert app._verlauf.kann_zurueck() and _knopf_an(app.rueckgaengig_knopf)


def test_ohne_ergebnis_wird_nicht_gefragt(app, nachfragen, vorlage_pfad, vier_felder):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    app.ergebnis = None  # etwa nach einer gescheiterten Rechnung
    app.vorlage_setzen(vier_felder, "andere.png")
    assert nachfragen["fragen"] == []
    assert app.vorlage_name == "andere.png"


def test_verlorene_zeigerdatei_faellt_aufs_fadenkreuz(app, vorlage_pfad, monkeypatch, caplog):
    laden_und_warten(app, vorlage_pfad)
    ansicht = app.ansichten["ergebnis"]
    app.pipette.set(True)
    app._pipette_zeiger_spec = "@C:/gibt/es/nicht.cur"  # von der Bereinigung gelöscht
    monkeypatch.setattr(app, "_pixel_bei", lambda _a, _e: (0, 0))
    with caplog.at_level(logging.ERROR):
        app._zeiger(ansicht, SimpleNamespace(x=1, y=1))
    assert str(ansicht.cget("cursor")) == "tcross"
    assert app._pipette_zeiger_spec == "tcross"
    assert "Pipetten-Zeiger verloren" in caplog.text


def test_schliessen_klappt_auch_wenn_die_nachfrage_scheitert(app, monkeypatch, caplog):
    def kaputt():
        raise RuntimeError("Nachfrage kaputt")

    monkeypatch.setattr(app, "_verwerfen_ok", kaputt)
    monkeypatch.setattr(app.root, "destroy", lambda: None)
    with caplog.at_level(logging.ERROR):
        app.schliessen()
    assert app._geschlossen
    assert "Nachfrage vor dem Schließen gescheitert" in caplog.text


def test_verspaetetes_gespeichert_gilt_nicht_fuer_das_neue_bild(
    app, nachfragen, vorlage_pfad, vier_felder
):
    laden_und_warten(app, vorlage_pfad)
    alte_vorlage = app.vorlage
    app.vorlage_setzen(vier_felder, "andere.png")
    warten(app.root, lambda: fertig(app))
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)
    # Das Speichern des alten Bildes meldet sich erst jetzt.
    app._ereignis(("gespeichert", "alt.png", app._stand(), alte_vorlage, ()))
    assert app._ungespeichert()
    assert "alt.png" in app.status[1]


def test_gescheitertes_speichern_im_hintergrund_bleibt_ungespeichert(
    app, ui, monkeypatch, vorlage_pfad, tmp_path
):
    laden_und_warten(app, vorlage_pfad)
    app.vars["helligkeit"].set(120)
    warten(app.root, lambda: fertig(app) and app._entprellen_id is None)

    def scheitern(*_a, **_k):
        raise OSError("Datenträger voll")

    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(tmp_path / "a.png"))
    monkeypatch.setattr(ui.pk, "png_speichern", scheitern)
    app.bild_speichern()
    warten(app.root, lambda: app.status[0] == "fehler")
    assert app.status == ("fehler", "Datenträger voll")
    assert app._ungespeichert()


def test_strg_z_nach_palettenwahl_und_strg_y(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    palettendatei = tmp_path / "zwei.hex"
    palettendatei.write_text("000000\nffffff\n", encoding="utf-8")
    monkeypatch.setattr(ui.filedialog, "askopenfilename", lambda **_o: str(palettendatei))
    laden_und_warten(app, vorlage_pfad)
    app.palette_waehlen()
    gewaehlt = app.palette
    app.rueckgaengig()
    assert app.palette is None
    assert app.vars["farben_modus"].get() == "anzahl"
    assert app.palette_label.cget("text") == app.t("keine_palette")
    app.wiederholen()
    assert app.palette is gewaehlt
    assert app.vars["farben_modus"].get() == "palette"
    assert app.palette_label.cget("text") == "zwei (2 Farben)"


def test_leeren_ohne_vorlage_tut_nichts(app, nachfragen):
    vorher = app.status
    app.leeren()
    assert nachfragen["fragen"] == []
    assert app.status == vorher


# ----------------------------------------------------------------- Dithering


def test_dithering_auswahl_setzt_verfahren_und_schaltet_staerke(app):
    wahl, schieber = app.dither_wahl, app.dither_schieber
    assert list(app.root.tk.splitlist(wahl.cget("values"))) == [
        "Aus", "Bayer 2 × 2", "Bayer 4 × 4", "Bayer 8 × 8", "Floyd-Steinberg", "Atkinson"
    ]  # fmt: skip
    assert wahl.get() == "Aus" and schieber.instate(["disabled"])
    wahl.set("Atkinson")
    wahl.event_generate("<<ComboboxSelected>>")
    assert app.vars["dithering"].get() == "atkinson"
    assert not schieber.instate(["disabled"])
    # Von außen gesetzt (Rückgängig, Zurücksetzen): Anzeige und Schieber folgen.
    app.vars["dithering"].set("bayer4")
    assert wahl.get() == "Bayer 4 × 4"
    app.vars["dithering"].set("aus")
    assert wahl.get() == "Aus" and schieber.instate(["disabled"])


def test_dithering_geht_in_die_rechnung(app, zaehler, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.vars["dithering"].set("bayer2")
    app.vars["dither_staerke"].set(40)
    warten(app.root, lambda: zaehler[-1].einstellungen.dithering == "bayer2" and fertig(app))
    e = zaehler[-1].einstellungen
    assert (e.dithering, e.dither_staerke) == ("bayer2", 0.4)
    assert app.status[0] == "fertig"


def test_dithering_ist_rueckgaengig_zu_machen(app, schnell):
    app.vars["dithering"].set("floyd-steinberg")
    _gemerkt(app)
    app.rueckgaengig()
    assert app.vars["dithering"].get() == "aus"
    assert app.dither_wahl.get() == "Aus" and app.dither_schieber.instate(["disabled"])
    app.wiederholen()
    assert app.dither_wahl.get() == "Floyd-Steinberg"


def test_dithering_nach_neuaufbau_englisch_ohne_alte_verknuepfung(app):
    var = app.vars["dithering"]
    var.set("atkinson")
    vorher = len(var.trace_info())
    app._sprache_setzen("en")
    app.root.update()
    assert len(var.trace_info()) == vorher
    assert app.dither_wahl.get() == "Atkinson"
    var.set("aus")
    assert app.dither_wahl.get() == "Off" and app.dither_schieber.instate(["disabled"])


def test_alles_zuruecksetzen_stellt_dithering_ab(app, schnell):
    app.vars["dithering"].set("bayer8")
    app.vars["dither_staerke"].set(30)
    _gemerkt(app)
    app.alles_zuruecksetzen()
    assert (app.vars["dithering"].get(), app._ganz(app.vars["dither_staerke"])) == ("aus", 100)
    assert app.dither_wahl.get() == "Aus" and app.dither_schieber.instate(["disabled"])


def test_apple_ii_bietet_nur_bayer_an(app):
    def werte():
        return list(app.root.tk.splitlist(app.dither_wahl.cget("values")))

    alle = len(pk.DITHERING)
    app.vars["dithering"].set("atkinson")
    app.vars["profil"].set("apple-ii")
    app.vars["profil_modus"].set(1)
    assert werte() == ["Aus", "Bayer 2 × 2", "Bayer 4 × 4", "Bayer 8 × 8"]
    # Nicht still umgestellt: Die Rechnung meldet das Verfahren.
    assert app.vars["dithering"].get() == "atkinson" and app.dither_wahl.get() == "Atkinson"
    app.vars["profil"].set("")
    assert len(werte()) == alle
    # Direkter Wechsel zu einem Profil ohne die Regel.
    app.vars["profil"].set("apple-ii")
    app.vars["profil"].set("atari-2600")
    assert len(werte()) == alle
    # Ungültiger oder fehlender Modus: kein Modus, alle Verfahren.
    app.vars["profil"].set("apple-ii")
    for nummer in (0, 99, ""):
        app.vars["profil_modus"].set(nummer)
        assert len(werte()) == alle
    # Neuaufbau beim Sprachwechsel behält die Sperre.
    app.vars["profil_modus"].set(1)
    app._sprache_setzen("en")
    app.root.update()
    assert werte() == ["Off", "Bayer 2 × 2", "Bayer 4 × 4", "Bayer 8 × 8"]
    app._sprache_setzen("de")
    app.root.update()
    app.alles_zuruecksetzen()
    assert len(werte()) == alle


def test_apple_ii_meldet_fehlerverteilung(app, vorlage_pfad):
    app.vars["dithering"].set("atkinson")
    app._profil_gewaehlt(_profil_index(app, "apple-ii"))
    app.laden(vorlage_pfad)
    warten(app.root, lambda: fertig(app))
    assert app.status[0] == "fehler" and "nur Bayer" in app.status[1]
    app.vars["dithering"].set("bayer4")
    warten(app.root, lambda: fertig(app) and app.status[0] != "fehler")
    assert app.ergebnis is not None and app.ergebnis.pixelform == (6, 7)


# ----------------------------------------------------------------- Systemprofile


def _profil_index(app, kennung):
    # Die Liste zeigt die Profile sortiert; die Nummer folgt dieser Reihenfolge.
    reihe = sys.modules[type(app).__module__].profil_reihe(app.profile, app.sprache)
    return next(i for i, p in enumerate(reihe) if p.kennung == kennung) + 1


def _gesperrt(widget):
    if isinstance(widget, tk.Button):
        return str(widget.cget("state")) == "disabled"
    return widget.instate(["disabled"])


def test_ohne_profil_ist_die_karte_neutral(app):
    assert app.profil_wahl.get() == "Keins – freie Wahl"
    assert app.modus_wahl.get() == "" and _gesperrt(app.modus_wahl)
    assert app.profil_label.cget("text").startswith("Ohne Profil gelten")
    assert not any(_gesperrt(w) for w in app._farben_steuer)
    assert _gesperrt(app.einpassen_wahl) and _gesperrt(app.bildschirm_haken)


def test_profil_waehlen_passt_ein_und_sperrt_die_farben(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._profil_gewaehlt(_profil_index(app, "ega"))
    app._modus_gewaehlt(2)
    app._profil_gewaehlt(_profil_index(app, "cga"))
    assert (app.vars["profil"].get(), app.vars["profil_modus"].get()) == ("cga", 1)
    assert app.vars["raster_modus"].get() == "einpassen"
    assert app.profil_wahl.get() == "IBM CGA"
    assert len(app.modus_wahl.cget("values")) == 7
    assert app.modus_wahl.get() == "320 × 200, Palette 0 dunkel, 4 Farben"
    assert app.profil_label.cget("text").startswith(
        "Pixelform 5 : 6 (Breite : Höhe eines Bildschirmpixels)\nRGBI"
    )
    assert all(_gesperrt(w) for w in app._farben_steuer)
    assert app.palette_label.cget("text") == "Die Farben kommen aus dem Systemprofil."
    assert not _gesperrt(app.einpassen_wahl) and not _gesperrt(app.bildschirm_haken)
    warten(app.root, lambda: fertig(app) and app.ergebnis.pixelform == (5, 6))
    farben = {tuple(f) for f in app.ergebnis.palette.tolist()}
    assert farben <= {tuple(f) for f in pk.profil_finden("cga:1")[1].palette.tolist()}

    app._modus_gewaehlt(6)
    assert app.vars["profil_modus"].get() == 7
    assert app.modus_wahl.get() == "640 × 200, 2 Farben"
    assert app.profil_label.cget("text").startswith("Pixelform 5 : 12 ")

    app._profil_gewaehlt(0)
    assert app.vars["profil"].get() == "" and app.vars["raster_modus"].get() == "breite"
    assert not any(_gesperrt(w) for w in app._farben_steuer)
    assert app.palette_label.cget("text") == app.t("keine_palette")


def test_profilkarte_folgt_der_sprache(app):
    app._profil_gewaehlt(_profil_index(app, "atari-st"))
    app._sprache_setzen("en")
    assert app.profil_wahl.get() == "Atari ST"
    assert app.modus_wahl.get() == "320 × 200, 16 of 512 colours"
    assert app.profil_label.cget("text").startswith("Pixel shape 5 : 6 (width : height")
    assert app.palette_label.cget("text") == "The colours come from the system profile."


def test_lange_modusnamen_verbreitern_die_spalte_nicht(app):
    # Die Spalte misst beim Aufbau ihren breitesten Inhalt; ein gewähltes Profil mit
    # langen Modusnamen darf sie dabei nicht aufziehen.
    app._profil_gewaehlt(_profil_index(app, "amiga-aga"))
    app._thema_setzen("dark")
    assert app.modus_wahl.get().startswith("320 × 256, 256 aus 16777216")
    karten = app._rollspalte.winfo_children()[0]
    karte = app.modus_wahl
    while karte.master is not karten:
        karte = karte.master
    andere = max(k.winfo_reqwidth() for k in karten.winfo_children() if k is not karte)
    assert karte.winfo_reqwidth() <= max(app._px(320), andere)


def test_profil_lasst_sich_zuruecknehmen(app, schnell):
    app._profil_gewaehlt(_profil_index(app, "ega"))
    _gemerkt(app)
    app.rueckgaengig()
    assert app.vars["profil"].get() == "" and app.vars["raster_modus"].get() == "breite"
    assert app.profil_wahl.get() == "Keins – freie Wahl"
    assert not any(_gesperrt(w) for w in app._farben_steuer)
    app.wiederholen()
    assert app.profil_wahl.get() == "IBM EGA" and app.vars["raster_modus"].get() == "einpassen"


def test_unbekanntes_profil_aus_den_einstellungen(app, vorlage_pfad):
    app.vars["profil"].set("verschwunden")
    assert app.profil_wahl.get() == "verschwunden (nicht gefunden)"
    # Gerechnet wird damit nicht; die Farbkarte sagt, warum.
    assert app.palette_label.cget("text").startswith("Systemprofil „verschwunden“ gibt es nicht")
    app.laden(vorlage_pfad)
    warten(app.root, lambda: fertig(app))
    assert app.status == ("fehler", "Systemprofil „verschwunden“ gibt es nicht – bitte neu wählen.")


def test_bild_speichern_wie_auf_dem_bildschirm(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app._profil_gewaehlt(_profil_index(app, "cga"))
    app.vars["raster_modus"].set("breite")
    app.vars["breite"].set("4")
    app.vars["skalieren"].set("1")
    laden_und_warten(app, vorlage_pfad)
    # 4 Spalten; Höhe 4 · 32 · 5 / (32 · 6) ≈ 3 Zeilen
    assert app.ergebnis.bild.shape[:2] == (3, 4)
    ziel = tmp_path / "schirm.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    for schirm, form in ((False, (3, 4)), (True, (18, 20))):
        app.vars["bildschirm"].set(schirm)
        assert app.bild_speichern(warten=True)
        assert pk.bild_laden(ziel).shape[:2] == form


def test_bildschirm_ohne_profil_bleibt_quadratisch(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app.vars["bildschirm"].set(True)
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("3")
    laden_und_warten(app, vorlage_pfad)
    ziel = tmp_path / "aus.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    assert app.bild_speichern(warten=True)
    assert pk.bild_laden(ziel).shape[:2] == (6, 6)


def test_eigene_profile_erscheinen_und_fehler_werden_gezeigt(ui, tk_wurzel, tmp_path):
    ordner = tmp_path / "profile"
    ordner.mkdir()
    (ordner / "mein.json").write_text(
        '{"format": 1, "name": {"de": "Mein Rechner", "en": "My computer"},'
        ' "modi": [{"breite": 8, "hoehe": 8, "bits": [1, 1, 1], "gleichzeitig": 4}]}',
        encoding="utf-8",
    )
    (ordner / "kaputt.json").write_text("[", encoding="utf-8")
    (ordner / "cga.json").write_text(
        '{"format": 1, "name": "Doppelt", "modi": [{"breite": 8, "hoehe": 8, "bits": [1, 1, 1]}]}',
        encoding="utf-8",
    )
    anwendung = ui.App(tk_wurzel, ablage_aktiv=False)
    anwendung.sprache = "de"
    anwendung._aufbauen()
    assert anwendung.profile[-1].kennung == "mein"
    # Eigene Profile stehen gleich nach „Keins“, dann die eingebauten alphabetisch.
    werte = list(anwendung.profil_wahl.cget("values"))
    assert werte[:3] == ["Keins – freie Wahl", "Mein Rechner (eigen)", "Amiga AGA"]
    eingebaute = werte[2:]
    assert eingebaute == sorted(eingebaute, key=str.casefold)
    # Beide Fehler stehen in der einen Statuszeile, keiner verdeckt den anderen.
    assert anwendung.status[0] == "fehler"
    assert "cga.json" in anwendung.status[1] and "kaputt.json" in anwendung.status[1]
    anwendung._profil_gewaehlt(1)
    assert anwendung.vars["profil"].get() == "mein"
    assert anwendung.modus_wahl.get() == "Modus 1"
    # Quadratische Pixel: „Pixelform des Systems“ würde nichts ändern.
    assert anwendung.bildschirm_haken.instate(["disabled"])
    anwendung._sprache_setzen("en")
    assert anwendung.profil_wahl.get() == "My computer (custom)"
    assert anwendung.modus_wahl.get() == "Mode 1"
    anwendung._sprache_setzen("de")
    assert anwendung.profil_label.cget("text") == (
        "Pixelform 1 : 1 (Breite : Höhe eines Bildschirmpixels)\n–"
    )


def test_modus_ausserhalb_des_profils_bittet_um_wahl(app, vorlage_pfad):
    # Etwa ein gespeicherter Modus 5 bei einem eigenen Profil, das nur noch 2 Modi hat.
    app.vars["profil"].set("cga")
    app.vars["profil_modus"].set(9)
    assert app.modus_wahl.get() == ""
    assert app.profil_label.cget("text") == (
        "Bitte einen Modus wählen – bis dahin rechnet Pixelkorn nicht."
    )
    assert all(_gesperrt(w) for w in app._farben_steuer)
    app.laden(vorlage_pfad)
    warten(app.root, lambda: fertig(app))
    assert app.status[0] == "fehler" and app.status[1].startswith("Modus: bitte")


def test_profil_zu_grosses_raster_wird_gemeldet(app, tmp_path):
    gross = tmp_path / "gross.png"
    Image.new("RGB", (400, 300), "teal").save(gross)
    laden_und_warten(app, gross)
    app._profil_gewaehlt(_profil_index(app, "cga"))
    warten(app.root, lambda: fertig(app) and app.ergebnis.pixelform == (5, 6))
    app.vars["raster_modus"].set("breite")
    app.vars["breite"].set("400")
    warten(app.root, lambda: app.status[0] == "fehler")
    assert "der Modus zeigt höchstens 320 × 200" in app.status[1]


def test_zuruecksetzen_hebt_das_profil_auf(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._profil_gewaehlt(_profil_index(app, "ega"))
    app.vars["bildschirm"].set(True)
    app.alles_zuruecksetzen()
    assert app.vars["profil"].get() == "" and app.vars["raster_modus"].get() == "breite"
    assert not app.vars["bildschirm"].get()
    assert not any(_gesperrt(w) for w in app._farben_steuer)
    assert _gesperrt(app.einpassen_wahl) and _gesperrt(app.bildschirm_haken)
    warten(app.root, lambda: fertig(app) and app.ergebnis.pixelform is None)
    assert app.status[0] != "fehler"


def test_bildschirm_schalter_rechnet_nicht_neu(app, vorlage_pfad, zaehler):
    laden_und_warten(app, vorlage_pfad)
    app.vars["bildschirm"].set(True)
    ruhen(app.root, 0.6)
    assert len(zaehler) == 1


def test_zu_grosser_bildschirm_export_wird_gemeldet(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app._profil_gewaehlt(_profil_index(app, "cga"))
    app.vars["skalieren"].set("4")
    app.vars["bildschirm"].set(True)
    laden_und_warten(app, vorlage_pfad)
    # Quadratisch gingen 4-fach noch durch, mit Pixelform 5 : 6 (5 × 6 je Pixel) nicht.
    zeilen, spalten = app.ergebnis.bild.shape[:2]
    monkeypatch.setattr(pk, "MAX_AUSGABE_PIXEL", zeilen * spalten * 16)
    ziel = tmp_path / "riesig.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    assert not app.bild_speichern(warten=True)
    assert not ziel.exists()
    assert app.status[0] == "fehler" and "zu groß zum Speichern" in app.status[1]


def test_festgehaltene_farbe_zeigt_kontrast_der_anderen(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._festhalten((0, 0))
    assert app._festgehalten == (255, 0, 0)
    liste = app.farbliste
    rechts = sorted(liste.itemcget(i, "text") for i in liste.find_withtag("rechts"))
    # Weiß 4,0 : 1, Grün 2,9 : 1, Blau 2,1 : 1; die festgehaltene Farbe behält ihren Anteil.
    assert rechts == ["2,1 : 1", "2,9 : 1", "25,0 %", "3,9 : 1"]
    assert len(liste.find_withtag("schwach")) == 2
    app._festhalten(None)
    rechts = [liste.itemcget(i, "text") for i in liste.find_withtag("rechts")]
    assert rechts == ["25,0 %"] * 4
    assert not liste.find_withtag("schwach")


def test_klick_in_die_farbliste_zeigt_und_loest_den_kontrast(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    liste = app.farbliste
    liste.event_generate("<ButtonRelease-1>", x=20, y=5)
    liste.update()
    rechts = [liste.itemcget(i, "text") for i in liste.find_withtag("rechts")]
    assert sum(t.endswith(" : 1") for t in rechts) == 3 and rechts.count("25,0 %") == 1
    liste.event_generate("<ButtonRelease-1>", x=20, y=5)
    liste.update()
    rechts = [liste.itemcget(i, "text") for i in liste.find_withtag("rechts")]
    assert rechts == ["25,0 %"] * 4 and not liste.find_withtag("schwach")


# ----------------------------------------------------------------- Zuschnitt


def _zuschnitt_ziehen(app, von, bis):
    """Rechteck in Pixeln der 32 × 32-Vorlage ziehen (Zoom 8: 1 Vorlagepixel = 1 px)."""
    ox, oy = app._lage["original"][:2]
    app._zuschnitt_umschalten(True)
    _klick(app.ansichten["ergebnis"], (ox + von[0], oy + von[1]), bis=(ox + bis[0], oy + bis[1]))


def _zuschnitt_fertig(app):
    warten(app.root, lambda: app.ergebnis is not None and fertig(app))
    assert app.status[0] == "fertig", app.status


def test_zuschnitt_per_maus_mit_rueckgaengig(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    assert app.zuschnitt_weg_knopf.cget("state") == "disabled"
    _zuschnitt_ziehen(app, (0, 0), (16, 16))
    _zuschnitt_fertig(app)
    assert app.zuschnitt == (0, 0, 16, 16) and app.vorlage.shape == (16, 16, 4)
    assert not app._zuschnitt_werkzeug  # ein Rechteck je Einschalten
    assert app.quelle.shape == (32, 32, 4)
    assert {tuple(p) for p in app.ergebnis.bild.reshape(-1, 4).tolist()} == {(255, 0, 0, 255)}
    assert app.vorlage_label.cget("text").endswith("16 × 16 Pixel, zugeschnitten")
    assert app.zuschnitt_weg_knopf.cget("state") == "normal"
    assert not app.ansichten["ergebnis"].find_withtag("zuschnitt")
    app.rueckgaengig()
    assert app.zuschnitt is None and app.vorlage.shape == (32, 32, 4)
    assert app.zuschnitt_weg_knopf.cget("state") == "disabled"
    app.wiederholen()
    assert app.zuschnitt == (0, 0, 16, 16)
    app.zuschnitt_weg_knopf.invoke()
    assert app.zuschnitt is None and app.vorlage is app.quelle
    app.rueckgaengig()
    assert app.zuschnitt == (0, 0, 16, 16)


def test_zuschnitt_im_zuschnitt_rechnet_auf_das_ganze_bild(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    _zuschnitt_ziehen(app, (0, 0), (32, 16))  # obere Hälfte
    _zuschnitt_fertig(app)
    _zoom(app, 8)
    ox, oy, spalten, zeilen = app._lage["original"]
    # Rechte Hälfte des Ausschnitts: in Leinwandpunkten des neuen, halb so hohen Bildes.
    breite = spalten * app._lage["faktor"]
    app._zuschnitt_umschalten(True)
    _klick(
        app.ansichten["ergebnis"],
        (ox + breite / 2, oy),
        bis=(ox + breite, oy + zeilen * app._lage["faktor"]),
    )
    _zuschnitt_fertig(app)
    assert app.zuschnitt == (16, 0, 16, 16)
    assert {tuple(p) for p in app.ergebnis.bild.reshape(-1, 4).tolist()} == {(0, 255, 0, 255)}


def test_zuschnitt_neben_das_bild_aendert_nichts(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    ox, oy = app._lage["original"][:2]
    app._zuschnitt_umschalten(True)
    _klick(app.ansichten["ergebnis"], (ox - 20, oy - 20), bis=(ox - 5, oy + 30))
    assert app.zuschnitt is None and app._zuschnitt_werkzeug
    _klick(app.ansichten["ergebnis"], (ox + 4, oy + 4))  # Klick ohne Ziehen
    assert app.zuschnitt is None


def test_neue_vorlage_vergisst_den_zuschnitt(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    _zuschnitt_ziehen(app, (0, 0), (16, 16))
    warten(app.root, lambda: fertig(app))
    app.erkannt_cache[99] = "alt"
    laden_und_warten(app, vorlage_pfad)
    assert app.zuschnitt is None and app.vorlage.shape == (32, 32, 4)
    assert 99 not in app.erkannt_cache
    assert not app._verlauf.kann_zurueck()


def test_zuschnitt_leert_das_erkannte_raster(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    app.erkannt_cache[99] = "alt"
    _zuschnitt_ziehen(app, (0, 0), (16, 16))
    assert 99 not in app.erkannt_cache


def test_zuschnitt_und_pipette_schliessen_sich_aus(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._pipette_umschalten(True)
    app._zuschnitt_umschalten(True)
    assert app._zuschnitt_werkzeug and not app.pipette.get()
    app._pipette_umschalten(True)
    assert app.pipette.get() and not app._zuschnitt_werkzeug


def test_esc_bricht_rechteck_und_werkzeug_ab(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    ansicht = app.ansichten["ergebnis"]
    ox, oy = app._lage["original"][:2]
    app._zuschnitt_umschalten(True)
    x, y = _fenster(ansicht, (ox + 2, oy + 2))
    ansicht.event_generate("<ButtonPress-1>", x=x, y=y)
    x, y = _fenster(ansicht, (ox + 20, oy + 20))
    ansicht.event_generate("<B1-Motion>", x=x, y=y, state=0x100)
    assert ansicht.find_withtag("zuschnitt")
    assert app._pipette_beenden_taste(None) == "break"
    assert not ansicht.find_withtag("zuschnitt") and app._zuschnitt_werkzeug
    ansicht.event_generate("<ButtonRelease-1>", x=x, y=y)
    assert app.zuschnitt is None
    assert app._pipette_beenden_taste(None) == "break"
    assert not app._zuschnitt_werkzeug
    assert app._pipette_beenden_taste(None) is None


def test_taste_c_schaltet_den_zuschnitt(app, vorlage_pfad):
    ereignis = type("E", (), {"widget": app.root, "state": 0})()
    assert app._zuschnitt_taste(ereignis) is None  # ohne Bild nichts zuzuschneiden
    laden_und_warten(app, vorlage_pfad)
    assert app._zuschnitt_taste(ereignis) == "break" and app._zuschnitt_werkzeug
    ereignis.state = 0x4  # Strg+C bleibt Kopieren
    assert app._zuschnitt_taste(ereignis) is None and app._zuschnitt_werkzeug


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_zuschnitt_knoepfe_passen_in_die_karte(ui, tk_wurzel, sprache):
    ui.config_speichern({"sprache": sprache})
    app = ui.App(tk_wurzel, ablage_aktiv=False)
    tk_wurzel.geometry(f"{app._px(900)}x{app._px(600)}+0+0")
    tk_wurzel.update()
    leiste = app.zuschnitt_knopf.master
    rechts = leiste.winfo_rootx() + leiste.winfo_width()
    for kind in leiste.winfo_children():
        assert kind.winfo_width() >= kind.winfo_reqwidth(), kind
        assert kind.winfo_rootx() + kind.winfo_width() <= rechts, kind


def test_bild_speichern_nach_zuschnitt(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app.vars["skalieren"].set("1")
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    _zuschnitt_ziehen(app, (0, 0), (16, 16))
    _zuschnitt_fertig(app)
    ziel = tmp_path / "aus.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    app.bild_speichern()
    warten(app.root, lambda: app.status[0] == "fertig" and "Gespeichert" in app.status[1])
    gespeichert = pk.bild_laden(ziel)
    assert gespeichert.shape == (4, 4, 4)
    assert {tuple(p) for p in gespeichert.reshape(-1, 4).tolist()} == {(255, 0, 0, 255)}


def test_zuschnitt_fragt_vor_neuem_bild_auch_ohne_ergebnis(
    app, nachfragen, vorlage_pfad, vier_felder
):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    _zuschnitt_ziehen(app, (0, 0), (16, 16))
    assert app.ergebnis is None  # die neue Rechnung läuft noch
    nachfragen["antwort"] = None
    app.vorlage_setzen(vier_felder, "andere.png")
    assert nachfragen["fragen"] and app.vorlage_name == "felder.png"


def test_zuschnitt_in_der_ueberblend_ansicht(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    _zoom(app, 8)
    _zuschnitt_ziehen(app, (16, 16), (32, 32))
    _zuschnitt_fertig(app)
    assert app.zuschnitt == (16, 16, 16, 16) and app._trenner == 0.5
    assert {tuple(p) for p in app.ergebnis.bild.reshape(-1, 4).tolist()} == {(255, 255, 255, 255)}


def test_neu_gezeichnete_vorschau_bricht_das_rechteck_ab(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    ansicht = app.ansichten["ergebnis"]
    ox, oy = app._lage["original"][:2]
    app._zuschnitt_umschalten(True)
    x, y = _fenster(ansicht, (ox + 2, oy + 2))
    ansicht.event_generate("<ButtonPress-1>", x=x, y=y)
    x, y = _fenster(ansicht, (ox + 20, oy + 20))
    ansicht.event_generate("<B1-Motion>", x=x, y=y, state=0x100)
    app._vorschau_zeichnen()  # etwa ein neues Ergebnis oder eine neue Fenstergröße
    ansicht.event_generate("<ButtonRelease-1>", x=x, y=y)
    assert app.zuschnitt is None and app._zuschnitt_werkzeug


def test_zuschnitt_werkzeug_ohne_lage_schiebt_nicht(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._zuschnitt_umschalten(True)
    app._lage = None
    app._druecken(app.ansichten["ergebnis"], SimpleNamespace(x=10, y=10))
    assert app._ziehen == {}


def test_zuschnitt_hinweis_auf_englisch(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    _zoom(app, 8)
    _zuschnitt_ziehen(app, (0, 0), (16, 16))
    app.sprache = "en"
    app._vorlage_zeigen()
    assert app.vorlage_label.cget("text").endswith("16 × 16 pixels, cropped")


@pytest.mark.parametrize(("kennung", "modus", "gesperrt"), [("cga", 1, False), ("mac", 1, True)])
def test_pixelform_des_systems_nur_bei_eckigen_pixeln(app, kennung, modus, gesperrt):
    app._profil_gewaehlt(_profil_index(app, kennung))
    app._modus_gewaehlt(modus - 1)
    assert _gesperrt(app.bildschirm_haken) is gesperrt


def test_profilwahl_bleibt_beim_sprachwechsel(ui, tk_wurzel, tmp_path):
    # Zwei eigene Profile, die auf Deutsch und Englisch verschieden sortiert werden.
    ordner = tmp_path / "profile"
    ordner.mkdir()
    for kennung, de, en in (("mein", "Mein Rechner", "My computer"), ("zeta", "Zeta", "Alpha")):
        (ordner / f"{kennung}.json").write_text(
            f'{{"format": 1, "name": {{"de": "{de}", "en": "{en}"}},'
            ' "modi": [{"breite": 8, "hoehe": 8, "bits": [1, 1, 1], "gleichzeitig": 4}]}',
            encoding="utf-8",
        )
    anwendung = ui.App(tk_wurzel, ablage_aktiv=False)
    anwendung.sprache = "de"
    anwendung._aufbauen()
    anwendung._profil_gewaehlt(_profil_index(anwendung, "zeta"))
    assert anwendung.profil_wahl.current() == 2
    anwendung._sprache_setzen("en")
    assert anwendung.vars["profil"].get() == "zeta"
    assert anwendung.profil_wahl.current() == 1
    assert anwendung.profil_wahl.get() == "Alpha (custom)"
    anwendung._profil_gewaehlt(2)  # in der englischen Liste: „My computer“
    assert anwendung.vars["profil"].get() == "mein"


def test_rueckgaengig_stellt_die_sperre_wieder_her(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._profil_gewaehlt(_profil_index(app, "cga"))
    app._verlauf_festhalten(sofort=True)
    app._profil_gewaehlt(_profil_index(app, "mac"))
    app._verlauf_festhalten(sofort=True)
    assert _gesperrt(app.bildschirm_haken)
    app.rueckgaengig()
    assert app.vars["profil"].get() == "cga" and not _gesperrt(app.bildschirm_haken)


# ----------------------------------------------------------------- Eigene Profile


def _dialog_bedienen(ui, monkeypatch, bedienen):
    """Ersetzt das modale Warten: ``bedienen`` füllt den Dialog aus, danach geht es weiter
    wie nach einem Klick auf „Speichern“ oder „Abbrechen“."""
    dialoge = []

    def zeigen(dialog):
        dialoge.append(dialog)
        bedienen(dialog)
        if dialog.fenster.winfo_exists():
            dialog.fenster.destroy()
        return dialog.ergebnis

    monkeypatch.setattr(ui.ProfilDialog, "zeigen", zeigen)
    return dialoge


def test_neues_profil_erst_gueltig_dann_gewaehlt(app, ui, monkeypatch, tmp_path):
    assert _gesperrt(app.profil_bearbeiten_knopf)

    def bedienen(dialog):
        assert str(dialog.speichern_knopf.cget("state")) == "disabled"
        assert dialog.fehler_zeichen.cget("text") == "▲"
        assert dialog.fehler_label.cget("text") == "Das Profil braucht einen Namen."
        dialog.vars["name"].set("Mein Rechner")
        assert str(dialog.speichern_knopf.cget("state")) == "normal"
        assert dialog.fehler_zeichen.cget("text") == ""
        dialog.vars["breite"].set("abc")
        assert "„Breite“" in dialog.fehler_label.cget("text")
        dialog.vars["breite"].set("160")
        dialog.speichern()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_neu()
    assert (tmp_path / "profile" / "mein-rechner.json").is_file()
    assert app.vars["profil"].get() == "mein-rechner"
    assert app.profil_wahl.get() == "Mein Rechner (eigen)"
    assert not _gesperrt(app.profil_bearbeiten_knopf)


def _c64_multicolor(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._profil_gewaehlt(_profil_index(app, "c64"))
    app._modus_gewaehlt(1)
    warten(app.root, lambda: fertig(app) and app.ergebnis.zellen is not None)


def test_zellgitter_zeigt_die_zellgrenzen_des_profils(app, ui, vorlage_pfad):
    _c64_multicolor(app, vorlage_pfad)
    assert "Zellen 4 × 8, 4 Farben je Zelle, davon 1 für alle gemeinsam" in (
        app.profil_label.cget("text")
    )
    ansicht = app.ansichten["ergebnis"]
    _zoom(app, 1)
    assert not ansicht.find_withtag("zellen")  # Rasterlinien aus
    app.rasterlinien.set(True)
    _zoom(app, 1)
    lage = app._lage
    zellen = ansicht.find_withtag("zellen")
    # Ab 4 Bildschirmpixeln je Zelle: nur Zellgrenzen, kein Hinweis auf den Mindestzoom.
    assert set(ansicht.find_withtag("raster")) == set(zellen)
    assert app.zoom_hinweis.cget("text") == ""
    senkrecht = sorted(
        {ansicht.coords(i)[0] for i in zellen if ansicht.coords(i)[0] == ansicht.coords(i)[2]}
    )
    assert senkrecht == [lage["x"] + k for k in range(0, lage["breite"] + 1, 4)]
    assert {ansicht.itemcget(i, "fill") for i in zellen} == set(ui.ZELL_LINIE)
    # Mit Pixellinien liegen die Zellgrenzen obenauf.
    _zoom(app, ui.RASTER_MIN_PX)
    alle = ansicht.find_withtag("raster")
    assert len(alle) > len(ansicht.find_withtag("zellen"))
    assert "zellen" in ansicht.gettags(alle[-1])
    # Überblendet nur rechts der Trennlinie.
    app.ansicht.set("ueberblenden")
    app._ansicht_anwenden()
    _zoom(app, 1)
    trenner = app._trenner_x()
    linien_rechts = [ansicht.coords(i) for i in ansicht.find_withtag("zellen")]
    assert linien_rechts and all(min(c[0], c[2]) >= trenner for c in linien_rechts)
    # Ohne Zellregel gibt es keine Zellgrenzen.
    app._profil_gewaehlt(0)
    warten(app.root, lambda: fertig(app) and app.ergebnis.zellen is None)
    app._vorschau_zeichnen()
    assert not ansicht.find_withtag("zellen")


def test_zellgitter_verschwindet_wenn_zellen_zu_klein(app, vorlage_pfad, monkeypatch):
    _c64_multicolor(app, vorlage_pfad)
    app.rasterlinien.set(True)
    # Unter 4 Bildschirmpixeln je Zelle lassen sich die Grenzen nicht mehr trennen.
    app.ergebnis.zellen = pk.Zellen(2, 8, 2)
    _zoom(app, 1)
    assert not app.ansichten["ergebnis"].find_withtag("zellen")
    assert app.zoom_hinweis.cget("text").startswith("Rasterlinien ab")


def test_zellregel_im_dialog(app, ui, monkeypatch, tmp_path):
    app._profil_gewaehlt(_profil_index(app, "c64"))

    def bedienen(dialog):
        assert dialog.zell_rahmen.winfo_manager()
        assert dialog.vars["zellen_an"].get() == "1" and dialog.vars["zell_b"].get() == "8"
        assert not any(_gesperrt(f) for f in dialog.zell_felder)
        assert not dialog.zell_gruppen_label.winfo_manager()
        dialog.vars["zellen_an"].set("0")
        assert all(_gesperrt(f) for f in dialog.zell_felder)
        assert not dialog.entwurf.modi[0].zellen_an
        dialog.vars["art"].set("bits")
        assert not dialog.zell_rahmen.winfo_manager()
        dialog.vars["art"].set("palette")
        dialog.vars["zellen_an"].set("1")
        dialog.vars["zell_b"].set("x")
        assert dialog.fehler_label.cget("text") == "Modus 1: „Zelle“ braucht eine ganze Zahl."
        assert str(dialog.speichern_knopf.cget("state")) == "disabled"
        dialog.vars["zell_b"].set("16")
        # Je Modus eigene Werte: ein neuer Modus beginnt ohne Regel, der erste behält seine.
        dialog.modus_neu()
        assert dialog.vars["zellen_an"].get() == "0"
        assert all(_gesperrt(f) for f in dialog.zell_felder)
        dialog.liste.selection_clear(0, "end")
        dialog.liste.selection_set(0)
        dialog._liste_gewaehlt()
        assert dialog.vars["zellen_an"].get() == "1" and dialog.vars["zell_b"].get() == "16"
        assert dialog.entwurf.modi[0].zell_farben == "2"
        assert not dialog.entwurf.modi[-1].zellen_an
        dialog.speichern()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_neu()
    assert app._aktuelles_profil().modi[0].zellen == pk.Zellen(16, 8, 2)
    # Farbgruppen aus einer Datei zeigt der Dialog als Hinweis.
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
    entwurf = ui.entwurf_aus_profil(pk.profil_aus_daten(daten, "gruppen"), "de")
    dialog = ui.ProfilDialog(app, entwurf, None)
    try:
        assert dialog.zell_gruppen_label.winfo_manager()
        assert dialog.zell_gruppen_label.cget("text").startswith("Die 2 Farbgruppen")
    finally:
        dialog.fenster.destroy()


def test_vorlage_aus_eingebautem_profil(app, ui, monkeypatch):
    app._profil_gewaehlt(_profil_index(app, "amiga-ocs"))
    gesehen = {}

    def bedienen(dialog):
        gesehen["name"] = dialog.vars["name"].get()
        gesehen["hinweis"] = [
            w.cget("text") for w in dialog.fenster.winfo_children() if isinstance(w, tk.Label)
        ]
        gesehen["modi"] = dialog.liste.size()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_neu()
    assert gesehen["name"] == "Amiga OCS/ECS – Kopie"
    assert any(h.startswith("Die Vorlage bildet") for h in gesehen["hinweis"])
    assert gesehen["modi"] == len(pk.profil_finden("amiga-ocs")[0].modi)
    # Abgebrochen: nichts gespeichert, das eingebaute Profil bleibt gewählt.
    assert app.vars["profil"].get() == "amiga-ocs"


def test_modi_bearbeiten_im_dialog(app, ui, monkeypatch):
    def bedienen(dialog):
        dialog.vars["name"].set("Liste")
        dialog.vars["modus_name"].set("Erster")
        dialog.modus_kopieren()
        dialog.vars["modus_name"].set("Zweiter")
        dialog.vars["art"].set("bits")
        assert not dialog.farben_rahmen.winfo_manager()
        assert dialog.bits_rahmen.winfo_manager() and dialog.gleich_rahmen.winfo_manager()
        dialog.modus_verschieben(-1)
        assert list(dialog.liste.get(0, "end")) == ["Zweiter", "Erster"]
        assert _gesperrt(dialog.modus_knoepfe["pd_modus_hoch"])
        dialog.modus_neu()
        assert dialog.liste.get(2) == "Modus 3"
        dialog.modus_entfernen()
        dialog.liste.selection_clear(0, "end")
        dialog.liste.selection_set(1)
        dialog._liste_gewaehlt()
        assert dialog.vars["modus_name"].get() == "Erster"
        assert dialog.farben_rahmen.winfo_manager() and not dialog.gleich_rahmen.winfo_manager()
        assert not dialog.bits_rahmen.winfo_manager()
        dialog.speichern()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_neu()
    modi = app._aktuelles_profil().modi
    assert [m.name for m in modi] == ["Zweiter", "Erster"]
    assert modi[0].bits == (3, 3, 2) and modi[1].palette is not None


def test_bearbeiten_aendert_das_eigene_profil(app, ui, monkeypatch, tmp_path):
    _dialog_bedienen(ui, monkeypatch, lambda d: (d.vars["name"].set("Alt"), d.speichern()))
    app.profil_neu()

    def bedienen(dialog):
        assert dialog.fenster.title() == "Systemprofil bearbeiten"
        dialog.vars["name"].set("Neu")
        dialog.speichern()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_bearbeiten()
    assert [d.name for d in (tmp_path / "profile").iterdir()] == ["alt.json"]
    assert app.vars["profil"].get() == "alt"
    assert app.profil_wahl.get() == "Neu (eigen)"


def test_eigenes_profil_loeschen(app, ui, monkeypatch, nachfragen, tmp_path):
    _dialog_bedienen(ui, monkeypatch, lambda d: (d.vars["name"].set("Weg"), d.speichern()))
    app.profil_neu()
    assert app.vars["profil"].get() == "weg"
    gesehen = {}

    def bedienen(dialog):
        gesehen["knopf"] = dialog.loeschen_knopf.cget("text")
        nachfragen["antwort"] = "loeschen"
        dialog.loeschen()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_bearbeiten()
    assert gesehen["knopf"] == "Profil löschen …"
    assert nachfragen["fragen"][-1][0] == "Profil löschen?"
    assert list((tmp_path / "profile").iterdir()) == []
    assert app.vars["profil"].get() == "" and app.profil_wahl.get() == "Keins – freie Wahl"
    # Ein neues Profil hat noch keine Datei und damit keinen Knopf zum Löschen.
    dialog = ui.ProfilDialog(app, ui.ProfilEntwurf("de"), None)
    try:
        assert dialog.loeschen_knopf is None
    finally:
        dialog.fenster.destroy()


def test_dialog_fragt_vor_dem_verwerfen_und_zeigt_schreibfehler(app, ui, monkeypatch, nachfragen):
    dialog = ui.ProfilDialog(app, ui.ProfilEntwurf("de"), None)
    dialog.abbrechen()  # unverändert: ohne Frage zu
    assert not dialog.fenster.winfo_exists() and nachfragen["fragen"] == []

    dialog = ui.ProfilDialog(app, ui.ProfilEntwurf("de"), None)
    dialog.vars["name"].set("Rechner")
    nachfragen["antwort"] = None
    dialog.abbrechen()
    assert dialog.fenster.winfo_exists()
    assert nachfragen["fragen"][-1][0] == "Änderungen verwerfen?"

    def scheitern(*_a):
        raise OSError("Datenträger voll")

    monkeypatch.setattr(ui, "profil_ablegen", scheitern)
    dialog.speichern()
    assert dialog.fenster.winfo_exists() and dialog.ergebnis is None
    assert dialog.fehler_label.cget("text") == "Nicht gespeichert: Datenträger voll"

    nachfragen["antwort"] = "verwerfen"
    dialog.abbrechen()
    assert not dialog.fenster.winfo_exists()


def test_kachelgitter_und_profiltext(app, ui, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    app._profil_gewaehlt(_profil_index(app, "nes"))
    app._modus_gewaehlt(0)
    warten(app.root, lambda: fertig(app) and app.ergebnis.zellen is not None)
    assert (
        "Kacheln 16 × 16, 4 Unterpaletten mit je 4 Farben, davon 1 für alle gemeinsam"
        in app.profil_label.cget("text")
    )
    app.rasterlinien.set(True)
    _zoom(app, 1)
    ansicht = app.ansichten["ergebnis"]
    lage = app._lage
    linien = ansicht.find_withtag("zellen")
    senkrecht = sorted(
        {ansicht.coords(i)[0] for i in linien if ansicht.coords(i)[0] == ansicht.coords(i)[2]}
    )
    assert senkrecht == [lage["x"] + k for k in range(0, lage["breite"] + 1, 16)]


def test_kachelregel_im_dialog(app, ui, monkeypatch, tmp_path):
    app._profil_gewaehlt(_profil_index(app, "nes"))

    def bedienen(dialog):
        assert dialog.kachel_rahmen.winfo_manager()
        assert not dialog.gleich_rahmen.winfo_manager()
        assert dialog.vars["kacheln_an"].get() == "1" and dialog.vars["kachel_b"].get() == "16"
        assert not any(_gesperrt(f) for f in dialog.kachel_felder)
        assert dialog.kachel_gesamt_label.cget("text") == "ergibt 13 Farben gleichzeitig"
        dialog.vars["kachel_unter"].set("x")
        assert (
            dialog.kachel_gesamt_label.cget("text") == "Farben gleichzeitig folgen aus den Feldern"
        )
        assert (
            dialog.fehler_label.cget("text") == "Modus 1: „Unterpaletten“ braucht eine ganze Zahl."
        )
        assert str(dialog.speichern_knopf.cget("state")) == "disabled"
        dialog.vars["kachel_unter"].set("4")
        dialog.vars["kacheln_an"].set("0")
        assert not dialog.entwurf.modi[0].kacheln_an
        assert all(_gesperrt(f) for f in dialog.kachel_felder)
        assert dialog.gleich_rahmen.winfo_manager()
        assert not dialog.kachel_gesamt_label.winfo_manager()
        dialog.vars["art"].set("palette")
        assert not dialog.kachel_rahmen.winfo_manager()
        dialog.vars["art"].set("farbraum")
        dialog.vars["kacheln_an"].set("1")
        dialog.vars["kachel_farben"].set("5")
        assert dialog.kachel_gesamt_label.cget("text") == "ergibt 17 Farben gleichzeitig"
        # Je Modus eigene Werte: ein neuer Modus beginnt ohne Regel, der erste behält seine.
        dialog.modus_neu()
        assert dialog.vars["kacheln_an"].get() == "0"
        dialog.liste.selection_clear(0, "end")
        dialog.liste.selection_set(0)
        dialog._liste_gewaehlt()
        assert dialog.vars["kacheln_an"].get() == "1" and dialog.vars["kachel_farben"].get() == "5"
        dialog.liste.selection_clear(0, "end")
        dialog.liste.selection_set("end")
        dialog._liste_gewaehlt()
        dialog.modus_entfernen()
        dialog.speichern()

    _dialog_bedienen(ui, monkeypatch, bedienen)
    app.profil_neu()
    assert app._aktuelles_profil().modi[0].kacheln == pk.Kacheln(16, 16, 4, 5, 1)


def test_voreinstellung_speichern_anwenden_loeschen(
    app, ui, schnell, nachfragen, tmp_path, monkeypatch, vorlage_pfad
):
    namen = ["Probe", "probe", "Probe", None, "Neu", "Neu"]
    monkeypatch.setattr(ui.App, "_name_fragen", lambda *_a: namen.pop(0))
    app._voreinstellung_gewaehlt(0)  # leere Liste: ohne Wirkung
    assert app.vor_label.cget("text") == app.t("vor_ohne")
    assert not _knopf_an(app.vor_loeschen_knopf)
    app.vars["farben"].set("8")
    app.voreinstellung_speichern()
    ordner = tmp_path / ui.VOREINSTELLUNG_ORDNER
    datei = ordner / "probe.json"
    assert pk.voreinstellung_laden(datei).werte["farben"] == "8"
    assert app.vor_wahl.get() == "Probe" and _knopf_an(app.vor_loeschen_knopf)
    assert app.vor_label.cget("text") == "„Probe“ gespeichert."

    # Gleicher Name in anderer Schreibweise: erst fragen; Abbrechen speichert nichts.
    app.vars["farben"].set("32")
    nachfragen["antwort"] = None
    app.voreinstellung_speichern()
    assert nachfragen["fragen"][-1][2] == ["ersetzen"]
    assert pk.voreinstellung_laden(datei).werte["farben"] == "8"
    nachfragen["antwort"] = "ersetzen"
    app.vars["farben"].set("16")
    app.voreinstellung_speichern()
    assert pk.voreinstellung_laden(datei).werte["farben"] == "16"
    assert [d.name for d in (tmp_path / ui.VOREINSTELLUNG_ORDNER).iterdir()] == ["probe.json"]
    app.vars["farben"].set("32")

    def waehlen(name):
        app._voreinstellungen_neu()
        app._voreinstellung_gewaehlt([v.name for _d, v in app.voreinstellungen].index(name))

    laden_und_warten(app, vorlage_pfad)
    app._zuschnitt_aendern((0, 0, 16, 16))
    _gemerkt(app)
    waehlen("Probe")
    assert app.vars["farben"].get() == "16" and app.zuschnitt == (0, 0, 16, 16)
    assert app.vor_label.cget("text") == "„Probe“ angewendet."
    app._voreinstellung_gewaehlt(len(app.voreinstellungen))  # außerhalb: ohne Wirkung
    assert app.vor_wahl.get() == "Probe"
    _gemerkt(app)
    app.rueckgaengig()
    assert app.vars["farben"].get() == "32" and app.zuschnitt == (0, 0, 16, 16)

    daten = {"format": 1, "name": "Tippfehler", "werte": {"farben": "4", "saetigung": 5}}
    (ordner / "tipp.json").write_text(json.dumps(daten), encoding="utf-8")
    waehlen("Tippfehler")
    assert app.vars["farben"].get() == "4"
    assert "unbekannte Werte ignoriert: saetigung" in app.vor_label.cget("text")

    ohne = {"farben_modus": "palette", "palette_pfad": "fehlt.gpl", "farben": "2"}
    daten = {"format": 1, "name": "Ohne Palette", "werte": ohne}
    (ordner / "ohne.json").write_text(json.dumps(daten), encoding="utf-8")
    waehlen("Ohne Palette")
    assert app.vars["farben"].get() == "4" and app.vor_wahl.get() == "Tippfehler"
    assert "Die Palette ließ sich nicht laden" in app.statuszeile.cget("text")

    # Bestimmt ein Profil die Farben, fehlt die Palette nur mit Hinweis.
    mit_profil = dict(ohne, profil="cga")
    daten = {"format": 1, "name": "Mit Profil", "werte": mit_profil}
    (ordner / "profil.json").write_text(json.dumps(daten), encoding="utf-8")
    waehlen("Mit Profil")
    assert app.vars["profil"].get() == "cga" and app.vars["palette_pfad"].get() == ""
    meldung = app.vor_label.cget("text")
    assert meldung.startswith("„Mit Profil“ angewendet. Die Palette der Voreinstellung")
    assert "fehlt.gpl" in meldung

    farben = pk.Palette(np.array([[1, 2, 3], [200, 100, 50]]), [], "Zwei")
    pk.palette_speichern(farben, ordner / "zwei.gpl")
    zwei = {"farben_modus": "palette", "palette_pfad": "zwei.gpl"}
    daten = {"format": 1, "name": "Zwei", "werte": zwei}
    (ordner / "zwei.json").write_text(json.dumps(daten), encoding="utf-8")
    waehlen("Zwei")
    assert np.array_equal(app.palette.farben, farben.farben)
    assert app.vars["palette_pfad"].get() == str(ordner / "zwei.gpl")
    (ordner / "zwei.gpl").unlink()

    app.voreinstellung_speichern()  # Abbrechen in der Namensfrage
    assert len(list(ordner.glob("*.json"))) == 5

    # Schreibfehler: Meldung, nichts gespeichert, Auswahl und Meldung bleiben.
    def scheitert(*_a, **_k):
        raise PermissionError("gesperrt")

    with monkeypatch.context() as m:
        m.setattr(ui, "voreinstellung_ablegen", scheitert)
        app.voreinstellung_speichern()
    assert "gesperrt" in app.statuszeile.cget("text")
    assert app.vor_wahl.get() == "Zwei" and "Neu" not in [v.name for _d, v in app.voreinstellungen]

    # Scheitert das Neueinlesen, gibt es keine Erfolgsmeldung.
    with monkeypatch.context() as m:
        kaputt = pk.PixelkornFehler("Ordner weg", "folder gone")
        m.setattr(ui, "voreinstellungen_sammeln", lambda _o: ([], [kaputt]))
        app.voreinstellung_speichern()
    assert (ordner / "neu.json").exists()
    assert app.vor_label.cget("text") == app.t("vor_ohne")
    assert "Ordner weg" in app.statuszeile.cget("text")

    waehlen("Probe")
    nachfragen["antwort"] = None
    app.voreinstellung_loeschen()
    assert datei.exists() and app.vor_wahl.get() == "Probe"
    with monkeypatch.context() as m:
        m.setattr(type(datei), "unlink", scheitert)
        nachfragen["antwort"] = "loeschen"
        app.voreinstellung_loeschen()
    assert datei.exists() and "gesperrt" in app.statuszeile.cget("text")
    assert app.vor_wahl.get() == "Probe"
    nachfragen["antwort"] = "loeschen"
    app.voreinstellung_loeschen()
    assert not datei.exists() and "Probe" not in [v.name for _d, v in app.voreinstellungen]
    assert app.vor_wahl.get() == "" and not _knopf_an(app.vor_loeschen_knopf)
    assert app.vor_label.cget("text") == "„Probe“ gelöscht."
    app.sprache = "en"
    app._voreinstellungen_zeigen()
    assert app.vor_label.cget("text") == "“Probe” deleted."


@pytest.fixture
def kaputte_voreinstellung(ui, tmp_path):
    ordner = tmp_path / ui.VOREINSTELLUNG_ORDNER
    ordner.mkdir()
    (ordner / "kaputt.json").write_text("{", encoding="utf-8")


def test_kaputte_voreinstellung_beim_start(kaputte_voreinstellung, app):
    assert "kaputt.json" in app.statuszeile.cget("text")
    assert app.voreinstellungen == [] and app.vor_wahl.instate(["disabled"])


# ----------------------------------------------------------------- Stapel


def test_stapel_dialog(app, ui, tmp_path, monkeypatch):
    # Der Dialog bleibt unsichtbar; gerechnet wird ohne eigenen Faden.
    monkeypatch.setattr(ui.StapelDialog, "zeigen", lambda _d: None)
    app.stapel_oeffnen()
    d = app.stapel_dialog
    d.fenster.deiconify = lambda: None
    app.stapel_oeffnen()
    assert app.stapel_dialog is d
    status = lambda: d.status_label.cget("text")  # noqa: E731

    assert d.liste_label.cget("text") == "Noch keine Bilder – „Hinzufügen …“ wählen."
    assert not _knopf_an(d.entfernen_knopf) and not _knopf_an(d.leeren_knopf)
    d.start()
    assert status() == "Bitte erst Bilder hinzufügen." and not d.laeuft

    quelle = tmp_path / "quelle"
    quelle.mkdir()
    namen = ("rot.png", "gruen.png", "kaputt.png", "notiz.txt")
    rot, gruen, kaputt, notiz = (quelle / n for n in namen)
    pk.png_speichern(np.full((4, 4, 4), 255, np.uint8), rot)
    pk.png_speichern(np.full((2, 4, 4), 200, np.uint8), gruen)
    kaputt.write_bytes(b"kein Bild")
    notiz.write_text("x", encoding="utf-8")
    d.hinzufuegen([notiz])
    assert status() == "Keine Bilddatei dabei." and d.eingaben == []
    d.hinzufuegen([rot, kaputt, gruen])
    assert d.liste.get(0, "end") == (str(rot), str(kaputt), str(gruen))
    assert d.liste_label.cget("text") == "3 Bilder" and _knopf_an(d.leeren_knopf)
    d.liste.selection_set(1)
    d.entfernen()
    assert d.eingaben == [rot, gruen]
    app._ereignisse.put(("stapel_ablage", d, [str(kaputt)]))
    warten(app.root, lambda: len(d.eingaben) == 3)
    blau = quelle / "blau.png"
    pk.png_speichern(np.full((2, 2, 4), 100, np.uint8), blau)
    grenze = pk.MAX_STAPEL
    monkeypatch.setattr(pk, "MAX_STAPEL", 3)
    d.hinzufuegen([blau])
    assert status() == "Höchstens 3 Bilder je Stapel; 1 wurden nicht aufgenommen."
    assert len(d.eingaben) == 3
    monkeypatch.setattr(pk, "MAX_STAPEL", grenze)
    # Bilder neben Nicht-Bildern: keine Meldung über fehlende Bilddateien.
    d._melden("")
    d.hinzufuegen([notiz, rot])
    assert status() == "" and len(d.eingaben) == 3

    d.vars["ordner"].set(str(tmp_path / "fehlt"))
    d.start()
    assert status().startswith("Der Zielordner fehlt") and not d.laeuft
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    d.vars["ordner"].set(str(ziel))

    assert all(f.instate(["disabled"]) for f in d.sheet_felder)
    d.vars["ausgabe"].set("beides")
    assert not any(f.instate(["disabled"]) for f in d.sheet_felder)
    d.vars["spalten"].set("0")
    d.start()
    assert status() == f"Spalten: bitte eine ganze Zahl von 1 bis {pk.MAX_SHEET_SPALTEN}."
    for falsch in ("abc", str(pk.MAX_SHEET_SPALTEN + 1)):
        d.vars["spalten"].set(falsch)
        d._melden("")
        d.start()
        assert status().startswith("Spalten: bitte eine ganze Zahl") and not d.laeuft
    # Nur Einzelbilder: Die Sheet-Felder zählen nicht und blockieren den Start nicht.
    d.vars["ausgabe"].set("einzeln")
    assert d.auftrag().ausgabe == "einzeln"
    d.vars["ausgabe"].set("beides")
    d.vars["spalten"].set("2")
    d.vars["abstand"].set(str(pk.MAX_SHEET_ABSTAND + 1))
    d.start()
    assert status() == f"Abstand (px): bitte eine ganze Zahl von 0 bis {pk.MAX_SHEET_ABSTAND}."
    d.vars["abstand"].set("0")

    assert not d.gemeinsam_haken.instate(["disabled"])
    d.vars["gemeinsam"].set("1")
    app.vars["farben_modus"].set("palette")
    d._zustand()
    assert d.gemeinsam_haken.instate(["disabled"]) and d.vars["gemeinsam"].get() == "0"
    app.vars["farben_modus"].set("anzahl")
    d._zustand()

    # Vergrößerung, Pixelform des Systems und indiziertes PNG wie beim Speichern.
    app.vars["skalieren"].set("3")
    app.vars["indiziert"].set(True)
    auftrag = d.auftrag()
    assert auftrag.faktoren == (3, 3) and auftrag.indiziert and auftrag.ausgabe == "beides"
    assert (auftrag.spalten, auftrag.abstand, auftrag.gemeinsam) == (2, 0, False)
    app._profil_gewaehlt(_profil_index(app, "cga"))
    app.vars["bildschirm"].set(True)
    assert d.auftrag().faktoren == pk.bildschirm_faktoren((5, 6), 3) != (3, 3)
    app._profil_gewaehlt(0)
    assert d.auftrag().faktoren == (3, 3)
    app.vars["bildschirm"].set(False)
    app.vars["skalieren"].set("1")
    app.vars["indiziert"].set(False)

    # Läuft der Stapel, sperrt der Dialog die Eingaben; Schließen bricht ab.
    arbeiten = []
    d.starten = arbeiten.append
    d.start()
    assert d.laeuft and not _knopf_an(d.start_knopf) and not _knopf_an(d.hinzufuegen_knopf)
    assert d.schliessen_knopf.cget("text") == "Abbrechen"
    # Entf, Leeren und abgelegte Dateien ändern die laufende Liste nicht.
    d.liste.selection_set(0)
    d.entfernen()
    d.leeren()
    app._ereignis(("stapel_ablage", d, [str(blau)]))
    assert len(d.eingaben) == 3 and d.liste.size() == 3
    d.schliessen()
    assert d.fenster.winfo_exists() and status() == "Bricht nach dem laufenden Bild ab …"
    d.ereignis("schritt", ("bild", 1, 3))
    assert status() == "Bricht nach dem laufenden Bild ab …"
    arbeiten[0]()
    warten(app.root, lambda: not d.laeuft)
    assert status() == "Abgebrochen: 0 gespeichert, 0 gescheitert, der Rest nicht bearbeitet."
    assert list(ziel.iterdir()) == [] and d.schliessen_knopf.cget("text") == "Schließen"

    d.starten = lambda arbeit: arbeit()
    d.start()
    warten(app.root, lambda: not d.laeuft)
    assert status() == "Fertig: 2 gespeichert, 1 gescheitert. Sprite-Sheet: sprite-sheet.png."
    assert sorted(p.name for p in ziel.iterdir()) == [
        "gruen_pixelkorn.png",
        "rot_pixelkorn.png",
        "sprite-sheet.json",
        "sprite-sheet.png",
    ]
    fehler = d.fehler_liste.get("1.0", "end")
    assert fehler.startswith("Gescheitert:\nkaputt.png: ") and d.fehler_liste.winfo_manager()
    assert app.config["stapel_ordner"] == str(ziel)
    d._fehler_zeigen([("", OSError("ohne Namen")), ("a.png", OSError("mit Namen"))])
    assert d.fehler_liste.get("1.0", "end") == "Gescheitert:\nohne Namen\na.png: mit Namen\n"

    def kein_faden(_arbeit):
        raise RuntimeError("kein Faden")

    d.starten = kein_faden
    d.start()
    assert not d.laeuft and "pixelkorn_fehler.log" in status()

    d.schliessen()
    assert not d.fenster.winfo_exists() and app.stapel_dialog is None
    d.ereignis("fertig", ui.StapelBericht())  # nach dem Schließen ohne Wirkung

    # Hauptfenster schließen, während ein Stapel läuft: erst fragen, dann aufräumen.
    app.stapel_oeffnen()
    d = app.stapel_dialog
    d.laeuft = True
    platzhalter = ziel / "halb_pixelkorn.png"
    platzhalter.write_bytes(b"")
    d.platzhalter.merken(platzhalter)
    fragen = []
    monkeypatch.setattr(app, "_fragen", lambda *a: fragen.append(a) or None)
    app.schliessen()
    assert len(fragen) == 1 and fragen[0][0] == "Stapel abbrechen?"
    assert app.root.winfo_exists() and not d.abbrechen_signal.is_set()
    monkeypatch.setattr(app, "_fragen", lambda *a: "stapel_abbrechen")
    app.schliessen()
    assert d.abbrechen_signal.is_set() and not platzhalter.exists()


def test_sprite_karte(app, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
    assert app.hintergrund_wahl.get() == app.t("hintergrund_aus")
    assert "disabled" in app.inhalt_rand_feld.state()
    assert app.hintergrund_fest_knopf.cget("state") == "disabled"
    app.hintergrund_festgehalten()
    assert app.status == ("hinweis", app.t("hintergrund_kein_fest"))
    assert app.vars["hintergrund"].get() == "aus"
    app._festhalten((0, 0))
    assert app.hintergrund_fest_knopf.cget("state") == "normal"
    app.hintergrund_festgehalten()
    assert app.vars["hintergrund"].get() == "farbe"
    assert app.vars["hintergrund_farbe"].get() == "#ff0000"
    assert app.hintergrund_muster.cget("bg") == "#ff0000"
    assert app.hintergrund_wahl.get() == app.t("hintergrund_farbe")
    app.vars["auf_inhalt"].set(True)
    assert "disabled" not in app.inhalt_rand_feld.state()
    warten(app.root, lambda: fertig(app) and app.ergebnis.bild[0, 0, 3] == 0)
    assert app.status[0] == "fertig", app.status
    _gemerkt(app)
    app.rueckgaengig()
    app.rueckgaengig()
    assert app.vars["hintergrund"].get() == "aus"
    assert app.hintergrund_muster.cget("bg") == "#ffffff"
    assert app.hintergrund_wahl.get() == app.t("hintergrund_aus")


def test_crt_vorschau_und_speichern(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("1")
    laden_und_warten(app, vorlage_pfad)

    def crt_schluessel():
        return app._fotos["ergebnis"].pixelkorn_schluessel[3]

    app.zoom.set("2")
    app.crt.set(True)
    app._vorschau_zeichnen()
    assert app.zoom_hinweis.cget("text") == app.t("crt_ab", zoom=pk.CRT_MIN_FAKTOR)
    assert crt_schluessel() is None
    app.zoom.set("8")
    app._vorschau_zeichnen()
    assert crt_schluessel() == tuple(sorted(pk.CRT_VORGABEN.items()))
    app.crt_vars["crt_maske"].set("keine")
    warten(app.root, lambda: dict(crt_schluessel())["maske"] == "keine")
    app.crt_vars["crt_scanlines"].set(10)
    warten(app.root, lambda: dict(crt_schluessel())["scanlines"] == 10)
    # Scheitert der Röhrenlook, zeigt die Vorschau die Pixel-Art und nennt den Grund.
    echt = pk.crt_bild

    def kein_speicher(*_a, **_k):
        raise MemoryError

    monkeypatch.setattr(pk, "crt_bild", kein_speicher)
    app.zoom.set("6")
    app._vorschau_zeichnen()
    assert crt_schluessel() is None
    assert app.t("crt_speicher") in app.zoom_hinweis.cget("text")
    monkeypatch.setattr(pk, "crt_bild", echt)
    app.crt.set(False)
    app._vorschau_zeichnen()
    assert crt_schluessel() is None
    gespeichert = app._gespeichert
    ziel = tmp_path / "crt.png"
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    app.crt_bild_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    crt = pk.bild_laden(ziel)
    assert crt.shape == (6, 6, 4) and (crt[..., 3] == 255).all()
    assert not np.array_equal(crt, pk.vergroessern(app.ergebnis.bild, 3))
    assert app._gespeichert is gespeichert, "das CRT-Bild ersetzt nicht die Pixel-Art"
    sicher = {}
    monkeypatch.setattr(ui, "config_speichern", sicher.update)
    monkeypatch.setattr(app.root, "destroy", lambda: None)
    app.schliessen()
    assert sicher["crt"] is False and sicher["crt_werte"]["maske"] == "keine"

"""Das Fenster selbst: Laden, Rechnen im Hintergrund, Umschalten, Speichern.

Ohne Bildschirm werden diese Tests übersprungen; mit PIXELKORN_UI_PFLICHT=1
(z. B. in CI) wird daraus ein Fehler.
"""

import itertools
import logging
import sys
import time
import tkinter as tk

import numpy as np
import pytest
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


def _sichtbar(app, klasse):
    spalte = app._rollspalte
    oben, unten = spalte.winfo_rooty(), spalte.winfo_rooty() + spalte.winfo_height()
    return next(
        w
        for w in _alle(spalte)
        if w.winfo_class() == klasse
        and oben < w.winfo_rooty()
        and w.winfo_rooty() + w.winfo_height() < unten
    )


def test_mausrad_rollt_auch_ueber_reglern_und_feldern(app):
    app.root.update()
    regler = _sichtbar(app, "TScale")
    spalte = app._rollspalte
    assert spalte.yview()[0] == 0.0
    _drehen(app, regler, regler)
    nach_regler = spalte.yview()[0]
    assert nach_regler > 0.0
    feld = next(w for w in _alle(spalte) if w.winfo_class() == "TSpinbox")
    vorher = feld.get()
    _drehen(app, feld, _sichtbar(app, "TScale"))
    assert spalte.yview()[0] > nach_regler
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
    app.root.update()
    regler = _sichtbar(app, "TScale")
    _drehen(app, regler, regler)
    assert app._rollspalte.yview()[0] > 0.0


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


def test_bild_speichern(app, ui, monkeypatch, vorlage_pfad, tmp_path):
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("3")
    laden_und_warten(app, vorlage_pfad)
    (tmp_path / "felder_pixelkorn.png").write_bytes(b"belegt")
    ziel = tmp_path / "aus.png"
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


def test_bild_speichern_ersetzt_ausdruecklich_gewaehlte_datei(
    app, ui, monkeypatch, vorlage_pfad, tmp_path
):
    app.vars["breite"].set("2")
    app.vars["skalieren"].set("1")
    laden_und_warten(app, vorlage_pfad)
    ziel = tmp_path / "alt.png"
    ziel.write_bytes(b"alt")
    monkeypatch.setattr(ui.filedialog, "asksaveasfilename", lambda **_o: str(ziel))
    app.bild_speichern()
    warten(app.root, lambda: "Gespeichert" in app.status[1])
    assert pk.bild_laden(ziel).shape == (2, 2, 4)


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

    import tkinter as tk

    wurzel = tk.Tk()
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


def test_zoom_wird_bei_grossem_ergebnis_begrenzt(app, ui, monkeypatch, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)  # Ergebnis 4 × 4
    monkeypatch.setattr(ui, "VORSCHAU_MAX_PIXEL", 64 * 64)
    app.zoom.set("32")
    app._vorschau_zeichnen()
    assert (app._fotos["ergebnis"].width(), app._fotos["ergebnis"].height()) == (64, 64)
    assert app.zoom_hinweis.cget("text") == "auf 16× begrenzt"
    app.zoom.set("8")
    app._vorschau_zeichnen()
    assert app._fotos["ergebnis"].width() == 32
    assert app.zoom_hinweis.cget("text") == ""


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


def test_unlesbarer_regler_faellt_auf_die_vorgabe(app, ui):
    app.root.setvar(str(app.vars["helligkeit"]), "kaputt")
    assert app._ganz(app.vars["helligkeit"]) is None
    assert app.werte()["helligkeit"] == ui.VORGABEN["helligkeit"]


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
    links, rechts = app.ansichten["original"], app.ansichten["ergebnis"]
    _klick(rechts, (200, 200), bis=(100, 120))
    assert app._festgehalten is None
    assert rechts.xview()[0] > 0 and rechts.yview()[0] > 0
    # Gleiche Stelle oben links; die Flächen können 1 px verschieden breit sein.
    assert links.xview()[0] == rechts.xview()[0] and links.yview()[0] == rechts.yview()[0]


def test_kleine_bewegung_gilt_noch_als_klick(app, ui, vorlage_pfad):
    laden_und_warten(app, vorlage_pfad)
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
    app._festhalten((0, 0))
    erstes = app.ergebnis
    app.vars["helligkeit"].set(50)
    warten(
        app.root, lambda: fertig(app) and app.ergebnis is not None and app.ergebnis is not erstes
    )
    assert (255, 0, 0) not in dict(app.ergebnis.haeufigkeit)
    assert app._festgehalten is None
    assert app.pipette_info.cget("text").startswith("Zeiger über das Bild")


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

    import tkinter as tk

    wurzel = tk.Tk()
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
    knopf = next(w for w in _alle(app.root) if w.winfo_class() == "Button")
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
    # Tasten gehen an das Element mit dem Fokus – wie nach der Tab-Taste.
    feld.focus_force()
    warten(app.root, lambda: tipp.fenster is not None, 3)
    feld.event_generate("<Escape>")
    app.root.update()
    assert tipp.fenster is None


def test_mit_gedrueckter_maustaste_erscheint_kein_tipp(app):
    schieber = next(w for w in _alle(app.root) if w.winfo_class() == "TScale")
    tipp = _tipp_von(app, schieber)
    schieber.event_generate("<Enter>", state=0x100)
    ruhen(app.root, 0.8)
    assert tipp.fenster is None


def test_tipp_folgt_sprache_und_farbschema(app, ui):
    app._thema_setzen("dark")
    app._sprache_setzen("en")
    knopf = next(w for w in _alle(app.root) if w.winfo_class() == "Button")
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

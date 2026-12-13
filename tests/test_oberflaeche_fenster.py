"""Das Fenster selbst: Laden, Rechnen im Hintergrund, Umschalten, Speichern.

Ohne Bildschirm werden diese Tests übersprungen; mit PIXELKORN_UI_PFLICHT=1
(z. B. in CI) wird daraus ein Fehler.
"""

import logging
import sys
import time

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
    echt = app._bild_zeigen

    def merken(name, bild, groesse, verfahren):
        gezeigt[name] = bild
        echt(name, bild, groesse, verfahren)

    monkeypatch.setattr(app, "_bild_zeigen", merken)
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

"""Die Projektdokumente: Links, Sprachpaare, Versionsangaben, Lizenzübersicht, Bilder."""

import importlib.util
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from PIL import Image

import pixelkern as pk

WURZEL = Path(__file__).resolve().parent.parent
SEITEN = sorted([*WURZEL.glob("*.md"), *(WURZEL / "docs").glob("*.md")])
TEXTE = [*SEITEN, WURZEL / "NOTICE"]
_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def _laden(name):
    spec = importlib.util.spec_from_file_location(name, WURZEL / "werkzeuge" / f"{name}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture(scope="module")
def bau():
    return _laden("exe_bauen")


def _lesen(name):
    return (WURZEL / name).read_text(encoding="utf-8")


def _ohne_code(text):
    return re.sub(r"```.*?```", "", text, flags=re.S)


def _anker(text):
    """Überschriften in GitHubs Schreibweise: klein, ohne Satzzeichen, Leerzeichen als Strich."""
    titel = re.findall(r"^#+ (.+)$", _ohne_code(text), flags=re.M)
    return {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titel}


@pytest.mark.parametrize("seite", SEITEN, ids=lambda p: p.relative_to(WURZEL).as_posix())
def test_links_bilder_und_anker_gibt_es(bau, seite):
    fehlend = []
    for ziel in _LINK.findall(_ohne_code(seite.read_text(encoding="utf-8"))):
        if re.match(r"[a-z]+:", ziel) or ziel == "../../issues":  # Letzteres gibt es auf GitHub
            continue
        pfad, _, anker = ziel.partition("#")
        # Nicht resolve(): das gliche unter Windows die Schreibweise an und verdeckte tote Links.
        datei = Path(os.path.normpath(seite.parent / pfad)) if pfad else seite
        if not bau.genau_vorhanden(WURZEL, datei.relative_to(WURZEL).as_posix()):
            fehlend.append(ziel)
        elif anker and anker not in _anker(datei.read_text(encoding="utf-8")):
            fehlend.append(ziel)
    assert fehlend == []


def test_jede_seite_hat_ihre_englische_fassung():
    nur_deutsch = {"konzept"}
    deutsch = {p.stem for p in (WURZEL / "docs").glob("*.md") if not p.stem.endswith(".en")}
    englisch = {p.name[: -len(".en.md")] for p in (WURZEL / "docs").glob("*.en.md")}
    assert deutsch - nur_deutsch == englisch
    for name in ("bedienung", "kommandozeile"):
        assert f"({name}.en.md)" in _lesen(f"docs/{name}.md")
        assert f"({name}.md)" in _lesen(f"docs/{name}.en.md")


@pytest.mark.parametrize("paar", [("README.md", "README.en.md")])
def test_readmes_haben_dieselbe_gliederung(paar):
    ebenen = [re.findall(r"^(#+) ", _ohne_code(_lesen(n)), flags=re.M) for n in paar]
    assert ebenen[0] == ebenen[1]


def test_kommandozeile_zeigt_nur_schalter_die_es_gibt():
    kern = _lesen("pixelkern.py")
    for name in ("README.md", "README.en.md", "docs/kommandozeile.md", "docs/kommandozeile.en.md"):
        aufrufe = [z for z in _lesen(name).splitlines() if "pixelkern." in z or z.startswith("`--")]
        schalter = set(re.findall(r"--[a-z][a-z-]+", "\n".join(aufrufe)))
        assert schalter
        assert [s for s in schalter if f'"{s}"' not in kern and s != "--help"] == []


@pytest.mark.parametrize("name", ["README.md", "README.en.md"])
def test_readme_nennt_die_aktuelle_version(name):
    text = _lesen(name)
    assert re.findall(r"Pixelkorn-([\d.]+)-win64\.zip", text) == [pk.APP_VERSION]
    assert "0.0.1" not in text


def test_security_nennt_die_aktuelle_versionsreihe():
    reihe = pk.APP_VERSION.rsplit(".", 1)[0]
    assert re.findall(r"^\| ([\d.]+)\.x \| ja \|$", _lesen("SECURITY.md"), re.M) == [reihe]


@pytest.mark.parametrize("seite", TEXTE, ids=lambda p: p.relative_to(WURZEL).as_posix())
def test_keine_lokalen_pfade_in_der_doku(seite):
    text = seite.read_text(encoding="utf-8")
    assert re.findall(r"[A-Za-z]:[\\/](?:Users|ClaudeWorkspace|AI Tools)[^\s`]*", text) == []


# ----------------------------------------------------------------- Lizenzen


def _tabellen():
    text = _lesen("DRITTANBIETER-LIZENZEN.md")
    deutsch, englisch = text.split("\n## Third-party licences\n")
    return [[z for z in teil.splitlines() if z.startswith("| **")] for teil in (deutsch, englisch)]


def test_lizenztabellen_stimmen_in_beiden_sprachen_ueberein():
    deutsch, englisch = _tabellen()

    def kern(zeile):  # Link und Ordner sind in beiden Sprachen gleich
        return re.search(r"\]\((\S+)\) \| (.+) \|$", zeile).groups()

    assert len(deutsch) > 10
    assert [kern(z) for z in deutsch] == [kern(z) for z in englisch]


def test_lizenztabelle_nennt_alles_was_der_bau_beilegt(bau):
    ordner = {o for z in _tabellen()[0] for o in re.findall(r"`([^`]+)`", z.rsplit("|", 2)[1])}
    beigelegt = {*bau.ZUSATZTEILE, *bau.PFLICHT_PAKETE, "Python", "Tcl", "Tk", "PyInstaller"}
    assert ordner == beigelegt


@pytest.mark.parametrize(
    "name", ["OpenSSL", "libffi", "bzip2", "Zstandard", "liblzma", "Expat", "mpdecimal"]
)
def test_notice_nennt_die_teile_von_python(name):
    assert name in _lesen("NOTICE").split("Tcl/Tk\n")[0]


def test_notice_und_changelog_kommen_ins_zip(bau, tmp_path):
    bau.projekt_dateien(WURZEL, tmp_path)
    for name in ("NOTICE", "CHANGELOG.md", "DRITTANBIETER-LIZENZEN.md"):
        assert (tmp_path / name).read_bytes() == (WURZEL / name).read_bytes()
    assert {"NOTICE", "DRITTANBIETER-LIZENZEN.md"} <= set(bau.PFLICHT_IM_ZIP)


def test_tote_links_der_lizenzuebersicht_werden_gefunden(bau, tmp_path):
    (tmp_path / "DRITTANBIETER-LIZENZEN.md").write_text("[weg](FEHLT.md)", encoding="utf-8")
    assert bau.tote_links(tmp_path) == ["DRITTANBIETER-LIZENZEN.md -> FEHLT.md"]


# ----------------------------------------------------------------- Bilder


def test_jedes_bild_wird_gezeigt_und_ist_nicht_zu_gross():
    gezeigt = {
        (seite.parent / ziel).resolve()
        for seite in SEITEN
        for ziel in _LINK.findall(seite.read_text(encoding="utf-8"))
        if ziel.endswith(".png")
    }
    vorhanden = set((WURZEL / "docs" / "bilder").rglob("*.png"))
    assert vorhanden == gezeigt
    assert [p.name for p in vorhanden if p.stat().st_size > 1024 * 1024] == []


def test_bilder_haben_einen_alternativtext():
    for seite in SEITEN:
        for alt in re.findall(r"^!\[([^\]]*)\]", seite.read_text(encoding="utf-8"), re.M):
            assert len(alt) > 40, seite.name


def test_vorlage_der_bildschirmfotos_ist_gerechnet_und_immer_gleich():
    fotos = _laden("bildschirmfotos")
    bild = fotos.landschaft(320, 240)
    assert bild.shape == (240, 320, 4) and bild.dtype == np.uint8
    assert (bild[..., 3] == 255).all()
    assert np.array_equal(bild, fotos.landschaft(320, 240))
    assert len(np.unique(bild.reshape(-1, 4), axis=0)) > 500


def test_systeme_der_bildtafel_gibt_es():
    for profil, dithering in _laden("bildschirmfotos").SYSTEME:
        pk.profil_finden(profil)
        assert dithering in pk.DITHERING


def test_bildschirmfotos_nutzen_einen_leeren_datenordner(ui, monkeypatch):
    """Sonst landeten eigene Einstellungen, Profile und Pfade in veröffentlichten Bildern."""
    fotos = _laden("bildschirmfotos")
    ordner = []
    monkeypatch.setattr(fotos.sys, "platform", "win32")
    monkeypatch.setattr(fotos, "ctypes", MagicMock())
    monkeypatch.setattr(fotos, "oberflaeche_laden", lambda: ui)
    monkeypatch.setattr(fotos, "systeme_zeigen", lambda *_a: None)
    monkeypatch.setattr(
        fotos,
        "fenster_aufnehmen",
        lambda modul, *_a: ordner.append(
            (modul.app_ordner().name, [*modul.app_ordner().iterdir()])
        ),
    )
    fotos.main()
    assert len(ordner) == 2
    assert all(name.startswith("pixelkorn-fotos-") and not inhalt for name, inhalt in ordner)


@pytest.mark.parametrize(
    ("status", "breite", "meldung"),
    [
        (("fertig", ""), 800, None),
        (("fehler", "kaputt"), 800, "kaputt"),
        (("fertig", ""), 1910, "passt nicht"),
    ],
)
def test_fotos_nur_ohne_fehler_und_ganz_auf_dem_schirm(monkeypatch, status, breite, meldung):
    fotos = _laden("bildschirmfotos")
    gespeichert = []
    monkeypatch.setattr(fotos, "ruhen", lambda _app: None)
    monkeypatch.setattr(fotos, "fensterbild", lambda _f: "bild")
    monkeypatch.setattr(fotos, "speichern", lambda bild, pfad: gespeichert.append(pfad.name))
    masse = {"rootx": 20, "rooty": 50, "width": breite, "height": 700}
    masse |= {"screenwidth": 1920, "screenheight": 1080}
    fenster = SimpleNamespace(**{f"winfo_{n}": lambda w=w: w for n, w in masse.items()})
    app = SimpleNamespace(status=status)
    if meldung is None:
        fotos.aufnehmen(app, fenster, Path("x.png"))
        assert gespeichert == ["x.png"]
    else:
        with pytest.raises(RuntimeError, match=meldung):
            fotos.aufnehmen(app, fenster, Path("x.png"))
        assert gespeichert == []


def test_halb_gezeichnetes_fenster_wird_abgelehnt():
    fotos = _laden("bildschirmfotos")
    bild = Image.new("RGB", (100, 100), (240, 240, 240))
    fotos.schwarz_pruefen(bild)
    bild.paste((0, 0, 0), (0, 80, 100, 100))
    with pytest.raises(RuntimeError, match="20% schwarz"):
        fotos.schwarz_pruefen(bild)

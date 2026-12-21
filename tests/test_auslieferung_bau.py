"""Bauskript: Lizenzsammlung, Rauchtest, Packen und Ablauf – ohne echten PyInstaller-Lauf."""

import hashlib
import importlib.metadata as md
import importlib.util
import json
import re
import subprocess
import sys
import zipfile
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

PROJEKT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def bau():
    spec = importlib.util.spec_from_file_location(
        "exe_bauen", PROJEKT / "werkzeuge" / "exe_bauen.py"
    )
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _ordner(tmp_path, *dateien):
    ordner = tmp_path / "Pixelkorn"
    (ordner / "_internal").mkdir(parents=True)
    for name in dateien:
        pfad = ordner / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(b"x")
    return ordner


# --- lizenz_von und Lizenzdateien ---------------------------------------------


def _dist(**felder):
    meta = Message()
    for name, wert in felder.items():
        for einzel in wert if isinstance(wert, list) else [wert]:
            meta[name.replace("_", "-")] = einzel
    return SimpleNamespace(metadata=meta)


@pytest.mark.parametrize(
    ("felder", "erwartet"),
    [
        ({"License_Expression": "MIT", "License": "BSD"}, "MIT"),
        ({"License": "BSD-3-Clause"}, "BSD-3-Clause"),
        (
            {
                "License": "Copyright …\n\nlanger Text",
                "Classifier": ["License :: OSI Approved :: MIT License"],
            },
            "MIT License",
        ),
        ({"License": "x" * 80, "Classifier": ["Topic :: X"]}, "siehe lizenzen/"),
        ({}, "siehe lizenzen/"),
    ],
)
def test_lizenz_von_in_dieser_reihenfolge(bau, felder, erwartet):
    assert bau.lizenz_von(_dist(**felder)) == erwartet


@pytest.mark.parametrize("name", ["numpy", "pillow"])
def test_lizenzdateien_der_pakete_werden_kopiert(bau, tmp_path, name):
    anzahl = bau.lizenzdateien_kopieren(md.distribution(name), tmp_path)
    assert anzahl > 0
    assert any(p.name.upper().startswith("LICENSE") for p in tmp_path.rglob("*"))


# --- pakete_ermitteln / pakete_beilegen ---------------------------------------


ZUORDNUNG = {"numpy": ["numpy"], "PIL": ["pillow"], "fremd": ["fremdpaket"]}


def test_pakete_aus_echter_modulliste(bau, tmp_path):
    ordner = _ordner(tmp_path, "_internal/tcl90.dll", "_internal/VCRUNTIME140.dll")
    module = [
        "PIL",
        "numpy",
        "numpy-2",
        "tkinter",
        "json",
        "pixelkern",
        "base_library",
        "tcl90",
        "VCRUNTIME140",
    ]
    assert bau.pakete_ermitteln(module, ZUORDNUNG, ordner) == ["numpy", "pillow"]


@pytest.mark.parametrize("modul", ["unbekannt", "tcl91", "fremdpaket-2"])
def test_unbekanntes_modul_bricht_ab(bau, tmp_path, modul):
    ordner = _ordner(tmp_path)
    with pytest.raises(SystemExit, match=modul):
        bau.pakete_ermitteln(["PIL", "numpy", modul], ZUORDNUNG, ordner)


@pytest.mark.parametrize(
    ("module", "fehlt"), [(["numpy"], "pillow"), (["PIL"], "numpy"), ([], "numpy, pillow")]
)
def test_pflichtpakete_muessen_dabei_sein(bau, tmp_path, module, fehlt):
    with pytest.raises(SystemExit, match=fehlt):
        bau.pakete_ermitteln(module, ZUORDNUNG, _ordner(tmp_path))


def test_pakete_beilegen_mit_echten_paketen(bau, tmp_path, monkeypatch):
    monkeypatch.setattr(bau, "ORDNER", _ordner(tmp_path))
    datei = tmp_path / "module.json"
    datei.write_text(json.dumps(["PIL", "numpy", "pixelkern", "json"]), encoding="utf-8")
    ziel = tmp_path / "lizenzen"
    liste = bau.pakete_beilegen(ziel, datei)
    assert [n.lower() for n, *_ in liste] == ["numpy", "pillow"]
    assert all(v for _n, v, _l in liste)
    assert {p.name.lower() for p in ziel.iterdir()} == {"numpy", "pillow"}


def test_paket_ohne_lizenzdatei_bricht_ab(bau, tmp_path, monkeypatch):
    monkeypatch.setattr(bau, "ORDNER", _ordner(tmp_path))
    monkeypatch.setattr(bau, "lizenzdateien_kopieren", lambda dist, ziel: 0)
    datei = tmp_path / "module.json"
    datei.write_text(json.dumps(["PIL", "numpy"]), encoding="utf-8")
    with pytest.raises(SystemExit, match="Keine Lizenzdatei"):
        bau.pakete_beilegen(tmp_path / "lizenzen", datei)


def test_pyinstaller_selbst_wird_nicht_als_paket_gefuehrt(bau, tmp_path, monkeypatch):
    monkeypatch.setattr(bau, "pakete_ermitteln", lambda *a: ["numpy", "pyinstaller"])
    datei = tmp_path / "module.json"
    datei.write_text("[]", encoding="utf-8")
    assert [n.lower() for n, *_ in bau.pakete_beilegen(tmp_path / "l", datei)] == ["numpy"]


def test_pyinstaller_lizenz_liegt_bei(bau, tmp_path):
    bau.pyinstaller_beilegen(tmp_path)
    assert list((tmp_path / "PyInstaller").iterdir())


def test_pyinstaller_ohne_lizenzdatei_bricht_ab(bau, tmp_path, monkeypatch):
    monkeypatch.setattr(bau.md, "distribution", lambda name: SimpleNamespace(files=[]))
    with pytest.raises(SystemExit, match="PyInstaller"):
        bau.pyinstaller_beilegen(tmp_path)


# --- Interpreterteile und .pyd -------------------------------------------------


# Ein Satz, der nur im richtigen Lizenztext steht – unabhängig von ZUSATZTEILE
KENNZEICHEN = {
    "OpenSSL": "Apache License",
    "zlib-ng": "Jean-loup Gailly and Mark Adler",
    "libtommath": "The LibTom license",
    "liblzma": "XZ Utils Licensing",
    "expat": "Expat maintainers",
    "mpdecimal": "Stefan Krah",
    "aom": "Alliance for Open Media Patent License 1.0",
    "Raqm": "Khaled Hosny",
}


@pytest.mark.parametrize(
    ("datei", "teil"),
    [
        ("libssl-3-x64.dll", "OpenSSL"),
        ("libcrypto-3.dll", "OpenSSL"),
        ("zlib1.dll", "zlib-ng"),
        ("libtommath.dll", "libtommath"),
        ("_lzma.pyd", "liblzma"),
        ("pyexpat.pyd", "expat"),
        ("_decimal.pyd", "mpdecimal"),
        ("PIL/_avif.cp314-win_amd64.pyd", "aom"),
        ("PIL/_imagingft.cp314-win_amd64.pyd", "Raqm"),
    ],
)
def test_jede_interpreterdatei_bekommt_ihren_lizenztext(bau, tmp_path, datei, teil):
    liste = bau.interpreter_beilegen(tmp_path, [datei], PROJEKT)
    assert [n for n, *_ in liste] == [teil]
    text = (tmp_path / teil / "LICENSE.txt").read_text(encoding="utf-8")
    assert KENNZEICHEN[teil] in text


def test_ohne_fremdteile_nur_python(bau, tmp_path):
    assert bau.interpreter_beilegen(tmp_path, ["python314.dll", "_ssl.pyd"], PROJEKT) == []
    assert [p.name for p in tmp_path.iterdir()] == ["Python"]


def test_jedes_interpreterteil_hat_eine_erlaubte_dll_oder_ist_pyd(bau):
    for name, (muster, _l, _t) in bau.ZUSATZTEILE.items():
        assert muster.endswith((r"\.dll$", r"\.pyd$")), name


@pytest.mark.parametrize("name", ["OpenSSL", "expat", "mpdecimal", "aom"])
def test_fassungen_kommen_aus_dem_interpreter(bau, name):
    assert re.fullmatch(r"\d+\.\d+\.\d+", bau._fassung(name))


@pytest.mark.parametrize("name", ["zlib-ng", "libtommath", "liblzma", "Raqm"])
def test_ohne_lesbare_fassung_bleibt_das_feld_leer(bau, name):
    assert bau._fassung(name) == ""


def test_pyd_aus_stdlib_numpy_und_pillow_sind_bekannt(bau, tmp_path):
    ordner = _ordner(
        tmp_path,
        "_internal/_lzma.pyd",
        "_internal/select.pyd",
        "_internal/numpy/_core/_multiarray_umath.cp314-win_amd64.pyd",
        "_internal/PIL/_imaging.cp314-win_amd64.pyd",
    )
    assert bau.pyd_ohne_herkunft(ordner) == []


@pytest.mark.parametrize("pfad", ["_cffi_backend.pyd", "fremd/_x.pyd", "numpyx.pyd"])
def test_fremdes_pyd_wird_gemeldet(bau, tmp_path, pfad):
    assert bau.pyd_ohne_herkunft(_ordner(tmp_path, f"_internal/{pfad}")) == [pfad]


def test_tk_fassung_kommt_aus_tk(bau, tmp_path, monkeypatch):
    import tkinter

    monkeypatch.setattr(tkinter, "TkVersion", 8.6)
    liste = {n: v for n, v, _l in bau.tcl_tk_beilegen(tmp_path)}
    assert liste["Tk"] == "8.6" and liste["Tcl"] == str(tkinter.TclVersion)


# --- Links mit exakter Schreibweise ---------------------------------------------


def test_links_aus_docs_relativ_zu_docs(bau, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    (tmp_path / "docs" / "a.md").write_text(
        "[hoch](../README.md) [anker](#teil) [mit anker](a.md#x) [weg](fehlt.md)\n"
        "[ref]: <../README.md>\n[tot]: ../FEHLT.md\n",
        encoding="utf-8",
    )
    assert bau.tote_links(tmp_path) == ["docs/a.md -> fehlt.md", "docs/a.md -> ../FEHLT.md"]


def test_link_mit_falscher_schreibweise_ist_tot(bau, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "formate.md").write_text("x", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "[a](docs/Formate.md) [b](docs/formate.md)", encoding="utf-8"
    )
    assert bau.tote_links(tmp_path) == ["README.md -> docs/Formate.md"]


# --- Prüfsumme und Packen ---------------------------------------------------------


def test_pruefsumme_ueber_mehrere_bloecke(bau, tmp_path):
    datei = tmp_path / "gross.zip"
    inhalt = bytes(range(256)) * (9 * 4096)  # 9 MiB, mehrere Leseblöcke
    datei.write_bytes(inhalt)
    assert bau.pruefsumme_schreiben(datei) == hashlib.sha256(inhalt).hexdigest()


def _fertiger_ordner(tmp_path):
    return _ordner(
        tmp_path,
        "Pixelkorn.exe",
        "pixelkern.exe",
        "DRITTANBIETER.txt",
        "DRITTANBIETER-LIZENZEN.md",
        "LICENSE",
        "NOTICE",
        "lizenzen/Python/LICENSE.txt",
        "_internal/python314.dll",
    )


def test_packen_legt_den_ordner_oben_ab_und_ersetzt_alte_dateien(bau, tmp_path):
    ordner = _fertiger_ordner(tmp_path)
    alt = tmp_path / f"Pixelkorn-{bau.version()}-win64.zip"
    alt.write_bytes(b"alt")
    Path(f"{alt}.sha256").write_text("alt", encoding="ascii")
    (tmp_path / "fremd.txt").write_text("nicht ins ZIP", encoding="utf-8")
    zip_pfad = bau.packen(tmp_path, ordner)
    assert zip_pfad == alt
    with zipfile.ZipFile(zip_pfad) as archiv:
        namen = {n for n in archiv.namelist() if not n.endswith("/")}
    assert "Pixelkorn/Pixelkorn.exe" in namen
    assert all(n.startswith("Pixelkorn/") for n in namen)
    summe = Path(f"{zip_pfad}.sha256").read_text(encoding="ascii").split()[0]
    assert summe == hashlib.sha256(zip_pfad.read_bytes()).hexdigest()


def test_zip_fehler_findet_abweichungen(bau, tmp_path):
    ordner = _fertiger_ordner(tmp_path)
    zip_pfad = tmp_path / "x.zip"
    with zipfile.ZipFile(zip_pfad, "w") as archiv:
        for p in ordner.rglob("*"):
            if p.is_file() and p.name != "LICENSE":
                archiv.write(p, f"Pixelkorn/{p.relative_to(ordner).as_posix()}")
        archiv.writestr("Pixelkorn/extra.log", "x")
    assert bau.zip_fehler(zip_pfad, ordner) == [
        "fehlt im ZIP: Pixelkorn/LICENSE",
        "zusätzlich im ZIP: Pixelkorn/extra.log",
        "Pflichtdatei fehlt: LICENSE",
    ]


def test_zip_ohne_pflichtdatei_im_ordner(bau, tmp_path):
    ordner = _ordner(tmp_path, "Pixelkorn.exe")
    with pytest.raises(SystemExit, match="Pflichtdatei fehlt: pixelkern.exe"):
        bau.packen(tmp_path, ordner)


# --- Rauchtest ----------------------------------------------------------------------


class _Lauf:
    """Ersetzt subprocess.run; ``verhalten`` je EXE-Name."""

    def __init__(self, **verhalten):
        self.verhalten = verhalten
        self.aufrufe = []

    def __call__(self, befehl, **_):
        name = Path(befehl[0]).name
        self.aufrufe.append(name)
        art = self.verhalten.get(name, "gut")
        if art == "fehlt":
            raise FileNotFoundError(befehl[0])
        if art == "haengt":
            raise subprocess.TimeoutExpired(befehl, 120)
        if name == "pixelkern.exe":
            ziel = Path(befehl[befehl.index("-o") + 1])
            if art == "gut":
                Image.new("RGB", (8, 4)).save(ziel)
            elif art == "breit":
                Image.new("RGB", (9, 4)).save(ziel)
            elif art == "kaputt":
                ziel.write_bytes(b"kein bild")
            return SimpleNamespace(returncode=3 if art == "code" else 0, stderr="Fehlertext")
        bericht = Path(befehl[2])
        if art == "gut":
            bericht.write_text("ok", encoding="utf-8")
        elif art == "fehlerbericht":
            bericht.write_text("Traceback: kaputt", encoding="utf-8")
        elif art == "spur":
            bericht.write_text("ok", encoding="utf-8")
            (bericht.parent.parent / "Pixelkorn" / "pixelkorn.json").write_text(
                "{}", encoding="utf-8"
            )
        return SimpleNamespace(returncode=1 if art == "fehlerbericht" else 0, stderr="")


@pytest.mark.parametrize(
    ("verhalten", "meldung"),
    [
        ({}, None),
        ({"pixelkern.exe": "fehlt"}, "pixelkern.exe startet nicht"),
        ({"pixelkern.exe": "haengt"}, "pixelkern.exe startet nicht"),
        ({"pixelkern.exe": "code"}, "endet mit 3: Fehlertext"),
        ({"pixelkern.exe": "leer"}, "keine Datei"),
        ({"pixelkern.exe": "breit"}, "9 Pixel breit"),
        ({"pixelkern.exe": "kaputt"}, "kein Bild"),
        ({"Pixelkorn.exe": "fehlt"}, "Pixelkorn.exe startet nicht"),
        ({"Pixelkorn.exe": "haengt"}, "Pixelkorn.exe startet nicht"),
        ({"Pixelkorn.exe": "fehlerbericht"}, "Traceback: kaputt"),
        ({"Pixelkorn.exe": "stumm"}, "kein Bericht"),
        ({"Pixelkorn.exe": "spur"}, "pixelkorn.json"),
    ],
)
def test_rauchtest(bau, tmp_path, monkeypatch, verhalten, meldung):
    ordner = _ordner(tmp_path)
    lauf = _Lauf(**verhalten)
    monkeypatch.setattr(bau.subprocess, "run", lauf)
    ergebnis = bau.rauchtest(ordner, tmp_path / "probe")
    if meldung is None:
        assert ergebnis is None
        assert lauf.aufrufe == ["pixelkern.exe", "Pixelkorn.exe"]
    else:
        assert meldung in ergebnis


# --- Ablauf von main --------------------------------------------------------------------


def _ablauf(bau, monkeypatch, **fehler):
    schritte = []

    def schritt(name, wert=None):
        def aufruf(*_a, **_k):
            schritte.append(name)
            return fehler.get(name, wert)

        return aufruf

    for name in (
        "umgebung_pruefen",
        "pfad_saeubern",
        "pyinstaller",
        "lizenzen_beilegen",
        "projekt_dateien",
    ):
        monkeypatch.setattr(bau, name, schritt(name))
    for name in ("dlls_ohne_lizenz", "pyd_ohne_herkunft", "tote_links"):
        monkeypatch.setattr(bau, name, schritt(name, []))
    monkeypatch.setattr(bau, "versionsangaben", schritt("versionsangaben", {}))
    monkeypatch.setattr(bau, "versionsfehler", schritt("versionsfehler", []))
    monkeypatch.setattr(bau, "rauchtest", schritt("rauchtest"))

    def packen():
        schritte.append("packen")
        raise SystemExit("gepackt")

    monkeypatch.setattr(bau, "packen", packen)
    with pytest.raises(SystemExit) as abbruch:
        bau.main()
    return schritte, str(abbruch.value)


def test_main_laeuft_in_dieser_reihenfolge(bau, monkeypatch):
    schritte, grund = _ablauf(bau, monkeypatch)
    assert grund == "gepackt"
    assert schritte == [
        "umgebung_pruefen", "pfad_saeubern", "pyinstaller", "dlls_ohne_lizenz",
        "pyd_ohne_herkunft", "versionsangaben", "versionsfehler", "versionsangaben",
        "versionsfehler", "rauchtest", "lizenzen_beilegen", "projekt_dateien", "tote_links",
        "packen",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("schritt", "fund"),
    [
        ("dlls_ohne_lizenz", ["fremd.dll"]),
        ("pyd_ohne_herkunft", ["_x.pyd"]),
        ("versionsfehler", ["ProductVersion falsch"]),
        ("rauchtest", "Pixelkorn.exe startet nicht"),
        ("tote_links", ["README.md -> x.md"]),
    ],
)
def test_main_bricht_vor_dem_packen_ab(bau, monkeypatch, schritt, fund):
    schritte, grund = _ablauf(bau, monkeypatch, **{schritt: fund})
    assert "packen" not in schritte
    assert (fund if isinstance(fund, str) else fund[0]) in grund
    if schritt != "tote_links":
        assert "lizenzen_beilegen" not in schritte


# --- Umgebung -------------------------------------------------------------------------


def test_ohne_venv_bricht_ab(bau, monkeypatch):
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    with pytest.raises(SystemExit, match="build.cmd"):
        bau.umgebung_pruefen()


def test_leerer_pfad_nach_saeubern_bricht_ab(bau, monkeypatch):
    monkeypatch.setenv("PATH", r"D:\nur\fremdes")
    monkeypatch.setenv("SystemRoot", r"Q:\gibtsnicht")
    monkeypatch.setattr(sys, "prefix", r"Q:\py")
    monkeypatch.setattr(sys, "base_prefix", r"Q:\py")
    with pytest.raises(SystemExit, match="PATH"):
        bau.pfad_saeubern()


def test_sauberer_pfad_ohne_gross_klein(bau):
    assert bau.sauberer_pfad(r"c:\windows\system32", [r"C:\Windows"]) == r"c:\windows\system32"


def test_bauordner_sind_ignoriert():
    lauf = subprocess.run(
        ["git", "check-ignore", ".venv-build/", "dist/", "build/"],
        cwd=PROJEKT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert lauf.stdout.split() == [".venv-build/", "dist/", "build/"]


# --- Selbsttest der Oberfläche ------------------------------------------------------


class _Wurzel:
    def __init__(self):
        self.zerstoert = False

    def withdraw(self):
        pass

    def update_idletasks(self):
        pass

    def destroy(self):
        self.zerstoert = True

    def iconbitmap(self, default):
        pass


def test_selbsttest_gut(ui, tmp_path, monkeypatch):
    wurzel = _Wurzel()
    gesehen = {}
    monkeypatch.setattr(ui.tk, "Tk", lambda: wurzel)
    monkeypatch.setattr(ui, "App", lambda root: gesehen.setdefault("ordner", ui.app_ordner()))
    vorher = ui._APP_ORDNER
    bericht = tmp_path / "bericht.txt"
    assert ui.selbsttest(bericht) == 0
    assert bericht.read_text(encoding="utf-8") == "ok"
    assert wurzel.zerstoert
    assert gesehen["ordner"] != vorher and not gesehen["ordner"].exists()
    assert ui._APP_ORDNER == vorher


def test_selbsttest_meldet_ausnahme(ui, tmp_path, monkeypatch):
    def kaputt(root):
        raise RuntimeError("Aufbau gescheitert")

    monkeypatch.setattr(ui.tk, "Tk", _Wurzel)
    monkeypatch.setattr(ui, "App", kaputt)
    bericht = tmp_path / "bericht.txt"
    assert ui.selbsttest(bericht) == 1
    assert "Aufbau gescheitert" in bericht.read_text(encoding="utf-8")


def test_selbsttest_meldet_protokollierten_fehler(ui, tmp_path, monkeypatch):
    monkeypatch.setattr(ui.tk, "Tk", _Wurzel)
    monkeypatch.setattr(ui, "App", lambda root: ui.log.error("Einstellungen kaputt"))
    bericht = tmp_path / "bericht.txt"
    assert ui.selbsttest(bericht) == 1
    assert "Einstellungen kaputt" in bericht.read_text(encoding="utf-8")
    assert not any(type(h).__name__ == "Sammler" for h in ui.log.handlers)


def test_main_mit_selbsttest_schalter(ui, tmp_path, monkeypatch):
    def kein_fenster():
        raise AssertionError("main hat ein echtes Fenster geöffnet")

    monkeypatch.setattr(ui.tk, "Tk", kein_fenster)
    aufrufe = []
    monkeypatch.setattr(ui, "selbsttest", lambda pfad: aufrufe.append(pfad) or 7)
    monkeypatch.setattr(sys, "argv", ["Pixelkorn.exe", "--selbsttest", str(tmp_path / "b.txt")])
    with pytest.raises(SystemExit) as ende:
        ui.main()
    assert ende.value.code == 7 and aufrufe == [tmp_path / "b.txt"]

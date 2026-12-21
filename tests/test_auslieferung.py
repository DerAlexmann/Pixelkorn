"""Bau der EXE: Versionsquelle, Symbol, Bauskript und Projektdateien."""

import importlib.util
import re
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import pixelkern

PROJEKT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def bau():
    spec = importlib.util.spec_from_file_location(
        "exe_bauen", PROJEKT / "werkzeuge" / "exe_bauen.py"
    )
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


# --- Version ------------------------------------------------------------------


def test_bauskript_liest_die_version_des_kerns(bau):
    assert bau.version() == pixelkern.APP_VERSION


def test_spec_liest_dieselbe_versionszeile():
    spec = (PROJEKT / "pixelkorn.spec").read_text(encoding="utf-8")
    muster = re.search(r"re\.search\(r'(.+?)'", spec).group(1)
    kern = (PROJEKT / "pixelkern.py").read_text(encoding="utf-8")
    assert re.search(muster, kern, re.M).group(1) == pixelkern.APP_VERSION


def test_version_ohne_treffer_bricht_ab(bau, tmp_path):
    (tmp_path / "pixelkern.py").write_text('APP_VERSION = "1.0"\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="APP_VERSION"):
        bau.version(tmp_path)


def test_versionsfehler_leer_bei_passenden_angaben(bau):
    angaben = {
        "ProductVersion": "1.0.0",
        "FileVersion": "1.0.0",
        "ProductName": "Pixelkorn",
        "LegalCopyright": "Copyright 2026 Alexander Unverhau, MIT License. "
        "Created with assistance of Claude AI",
    }
    assert bau.versionsfehler(angaben, "1.0.0") == []


@pytest.mark.parametrize(
    ("feld", "wert", "teil"),
    [
        ("ProductVersion", "0.9.0", "ProductVersion"),
        ("FileVersion", "0.9.0", "FileVersion"),
        ("ProductName", "Silberkorn", "ProductName"),
        ("LegalCopyright", "Copyright 2026", "Claude AI"),
    ],
)
def test_versionsfehler_meldet_jedes_feld(bau, feld, wert, teil):
    angaben = {
        "ProductVersion": "1.0.0",
        "FileVersion": "1.0.0",
        "ProductName": "Pixelkorn",
        "LegalCopyright": "… Created with assistance of Claude AI",
        feld: wert,
    }
    fehler = bau.versionsfehler(angaben, "1.0.0")
    assert len(fehler) == 1 and teil in fehler[0]


def test_versionsfehler_ohne_versionsressource(bau):
    assert len(bau.versionsfehler({}, "1.0.0")) == 4


# --- DLLs und Lizenzen --------------------------------------------------------


def _ordner_mit(tmp_path, *dateien):
    for name in dateien:
        pfad = tmp_path / "_internal" / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(b"")
    return tmp_path


@pytest.mark.parametrize(
    "dll",
    [
        "api-ms-win-crt-runtime-l1-1-0.dll",
        "ucrtbase.dll",
        "VCRUNTIME140.dll",
        "VCRUNTIME140_1.dll",
        "MSVCP140.dll",
        "python314.dll",
        "python3.dll",
        "libffi-8.dll",
        "libcrypto-3.dll",
        "libssl-3-x64.dll",
        "tcl90.dll",
        "tcl9tk90.dll",
        "zlib1.dll",
        "libtommath.dll",
        "numpy.libs/libscipy_openblas64_-abc.dll",
    ],
)
def test_bekannte_dlls_haben_eine_lizenz(bau, tmp_path, dll):
    assert bau.dlls_ohne_lizenz(_ordner_mit(tmp_path, dll)) == []


@pytest.mark.parametrize(
    "dll", ["sqlite3.dll", "fremd.dll", "PIL/libheif.dll", "tcl86t.dll.bak.dll"]
)
def test_unbekannte_dll_wird_gemeldet(bau, tmp_path, dll):
    assert bau.dlls_ohne_lizenz(_ordner_mit(tmp_path, dll)) == [dll]


def test_pyd_ist_keine_dll(bau, tmp_path):
    assert bau.dlls_ohne_lizenz(_ordner_mit(tmp_path, "_fremd.pyd")) == []


def test_fehlender_internal_ordner_bricht_ab(bau, tmp_path):
    with pytest.raises(SystemExit, match="_internal"):
        bau.dlls_ohne_lizenz(tmp_path)


@pytest.mark.parametrize("name", ["Apache-2.0.txt", "Zlib.txt", "Unlicense-libtommath.txt"])
def test_lizenztexte_der_interpreterteile_liegen_bei(bau, name):
    assert name in {t for _m, _l, t in bau.INTERPRETER_TEILE.values()}
    assert (PROJEKT / "LICENSES" / name).stat().st_size > 500


def test_interpreter_teile_nur_wenn_ihre_dll_dabei_ist(bau, tmp_path, monkeypatch):
    monkeypatch.setattr(bau, "WURZEL", PROJEKT)
    liste = bau.interpreter_beilegen(tmp_path, ["libcrypto-3.dll", "python314.dll"])
    assert [n for n, *_ in liste] == ["OpenSSL"]
    assert (tmp_path / "OpenSSL" / "LICENSE.txt").is_file()
    assert (tmp_path / "Python" / "LICENSE.txt").is_file()
    assert not (tmp_path / "zlib-ng").exists()


def test_tcl_und_tk_lizenz_kommt_aus_dem_interpreter(bau, tmp_path):
    liste = bau.tcl_tk_beilegen(tmp_path)
    assert [n for n, *_ in liste] == ["Tcl", "Tk"]
    for art in ("Tcl", "Tk"):
        text = (tmp_path / art / "license.terms").read_text(encoding="utf-8", errors="replace")
        assert "Regents of the University of" in text


def test_drittanbieter_text_nennt_alle_teile(bau):
    text = bau.drittanbieter_text(
        [("numpy", "2.5.2", "BSD-3-Clause")], [("Tcl", "9.0", "Tcl/Tk License")]
    )
    assert re.search(r"^  numpy +2\.5\.2 +BSD-3-Clause$", text, re.M)
    assert re.search(r"^  Tcl +9\.0 +Tcl/Tk License$", text, re.M)
    assert re.search(r"^  Python +\d+\.\d+\.\d+ +PSF License \(lizenzen/Python/\)$", text, re.M)
    assert "Pixelkorn " + pixelkern.APP_VERSION in text


# --- PATH ---------------------------------------------------------------------


def test_sauberer_pfad_behaelt_nur_erlaubte_ordner(bau):
    pfad = ";".join([r"C:\Windows\System32", r"C:\Programme\Git\bin", r'"C:\Py\Scripts"', ""])
    assert bau.sauberer_pfad(pfad, [r"C:\Windows", r"C:\Py"]).split(";") == [
        r"C:\Windows\System32",
        r"C:\Py\Scripts",
    ]


def test_sauberer_pfad_nimmt_keine_namensvettern(bau):
    assert bau.sauberer_pfad(r"C:\Python314-alt\bin", [r"C:\Python314"]) == ""


# --- Projektdateien, Links, Prüfsumme -------------------------------------------


def test_projektdateien_kommen_mit(bau, tmp_path):
    bau.projekt_dateien(PROJEKT, tmp_path)
    for name in bau.PROJEKT_DATEIEN:
        assert (tmp_path / name).read_bytes() == (PROJEKT / name).read_bytes()
    assert {p.name for p in (tmp_path / "docs").glob("*.md")} == {
        p.name for p in (PROJEKT / "docs").glob("*.md")
    }


def test_links_der_doku_laufen_im_zip_nicht_ins_leere(bau, tmp_path):
    bau.projekt_dateien(PROJEKT, tmp_path)
    assert bau.tote_links(tmp_path) == []


def test_toter_link_wird_gefunden(bau, tmp_path):
    (tmp_path / "README.md").write_text(
        "[da](README.md) [weg](docs/fehlt.md) [web](https://x.y) ![bild](b.png)\n"
        "[raus](../anderes.md) [repo](CONTRIBUTING.md)\n```\n[code](nicht.md)\n```\n",
        encoding="utf-8",
    )
    assert bau.tote_links(tmp_path) == ["README.md -> docs/fehlt.md", "README.md -> ../anderes.md"]


def test_pruefsumme_im_sha256sum_format(bau, tmp_path):
    datei = tmp_path / "Pixelkorn-1.0.0-win64.zip"
    datei.write_bytes(b"pixelkorn")
    summe = bau.pruefsumme_schreiben(datei)
    roh = Path(f"{datei}.sha256").read_bytes()
    assert roh == f"{summe}  {datei.name}\n".encode("ascii")


def test_pruefsumme_stimmt(bau, tmp_path):
    import hashlib

    datei = tmp_path / "a.zip"
    datei.write_bytes(b"pixelkorn")
    assert bau.pruefsumme_schreiben(datei) == hashlib.sha256(b"pixelkorn").hexdigest()


# --- Symbol -------------------------------------------------------------------


def test_symbol_hat_alle_groessen():
    with Image.open(PROJEKT / "pixelkorn.ico") as ico:
        assert ico.info["sizes"] == {(n, n) for n in (16, 24, 32, 48, 64, 128, 256)}


def test_symbol_ist_aus_dem_skript_erzeugt(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("icon_erzeugen", PROJEKT / "icon_erzeugen.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    monkeypatch.setattr(modul, "ZIEL", tmp_path / "neu.ico")
    modul.main()
    with Image.open(tmp_path / "neu.ico") as neu, Image.open(PROJEKT / "pixelkorn.ico") as alt:
        for n in (16, 256):
            neu.size = alt.size = (n, n)
            assert neu.convert("RGBA").tobytes() == alt.convert("RGBA").tobytes()


def test_symbol_in_16_pixeln_blau_mit_weissem_zeichen():
    with Image.open(PROJEKT / "pixelkorn.ico") as ico:
        ico.size = (16, 16)
        farben = {
            tuple(int(k) for k in p)
            for p in np.asarray(ico.convert("RGBA")).reshape(-1, 4)
            if p[3] == 255
        }
    assert (255, 255, 255, 255) in farben or any(min(p[:3]) > 230 for p in farben)
    assert any(abs(p[0] - 47) < 8 and abs(p[2] - 225) < 8 for p in farben)


def test_symbolquelle_im_skript_und_in_der_exe(ui, monkeypatch):
    assert ui.symbol_quelle() == PROJEKT / "pixelkorn.ico"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Programme\Pixelkorn\Pixelkorn.exe")
    assert ui.symbol_quelle() == Path(r"C:\Programme\Pixelkorn\Pixelkorn.exe")


class _Wurzel:
    def __init__(self, fehler=None):
        self.fehler, self.gesetzt = fehler, None

    def iconbitmap(self, default):
        if self.fehler:
            raise self.fehler
        self.gesetzt = default


@pytest.mark.skipif(sys.platform != "win32", reason="Symbol nur unter Windows")
def test_fenstersymbol_wird_gesetzt(ui):
    wurzel = _Wurzel()
    ui.fenstersymbol_setzen(wurzel)
    assert wurzel.gesetzt == str(PROJEKT / "pixelkorn.ico")


def test_fehlendes_symbol_bricht_nicht_ab(ui, monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "symbol_quelle", lambda: tmp_path / "fehlt.ico")
    wurzel = _Wurzel()
    ui.fenstersymbol_setzen(wurzel)
    assert wurzel.gesetzt is None


@pytest.mark.skipif(sys.platform != "win32", reason="Symbol nur unter Windows")
def test_kaputtes_symbol_wird_protokolliert(ui, caplog):
    import logging
    import tkinter as tk

    wurzel = _Wurzel(tk.TclError("bitmap nicht lesbar"))
    with caplog.at_level(logging.ERROR, logger="pixelkorn"):
        ui.fenstersymbol_setzen(wurzel)
    assert "Programmsymbol" in caplog.text


# --- Repository ---------------------------------------------------------------


def test_bauplan_und_bauskripte_sind_nicht_ignoriert():
    import subprocess

    lauf = subprocess.run(
        ["git", "check-ignore", "pixelkorn.spec", "build.cmd", "requirements-build.txt"],
        cwd=PROJEKT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert lauf.stdout.strip() == ""


def test_build_cmd_hat_crlf():
    roh = (PROJEKT / "build.cmd").read_bytes()
    assert roh.count(b"\r\n") == roh.count(b"\n") > 0


def test_bauversionen_sind_fest():
    zeilen = [
        z.strip()
        for z in (PROJEKT / "requirements-build.txt").read_text(encoding="utf-8").splitlines()
        if z.strip() and not z.startswith("#")
    ]
    assert zeilen and all(re.fullmatch(r"[A-Za-z0-9_.-]+==[\w.]+", z) for z in zeilen)
    namen = {z.split("==")[0].lower() for z in zeilen}
    assert {"numpy", "pillow", "pyinstaller"} <= namen

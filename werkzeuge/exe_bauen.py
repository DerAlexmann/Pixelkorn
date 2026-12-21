"""EXE bauen: PyInstaller, Lizenzen beilegen, prüfen, als ZIP packen.

Aufruf über build.cmd, das die saubere Umgebung .venv-build anlegt. Ergebnis:

    dist/Pixelkorn/                      der Programmordner (onedir)
    dist/Pixelkorn-<Version>-win64.zip   derselbe Ordner zum Verteilen, mit .sha256

Neben die EXE kommen die Projektdateien (Lizenz, READMEs, docs/*.md) und der
Ordner lizenzen/ mit den Lizenztexten von allem, was PyInstaller tatsächlich
eingepackt hat, dazu DRITTANBIETER.txt mit Komponente, Fassung und Lizenz.
Der Bau bricht ab, sobald eine DLL ohne zugeordnete Lizenz im Ordner liegt,
die Versionsangaben der EXE nicht stimmen oder ein Link der Doku ins Leere
liefe.

MIT License
Copyright 2026 Alexander Unverhau
Created with assistance of Claude AI
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
DIST = WURZEL / "dist"
BUILD = WURZEL / "build"
ORDNER = DIST / "Pixelkorn"
PROGRAMME = ("Pixelkorn.exe", "pixelkern.exe")
CLAUDE_HINWEIS = "Created with assistance of Claude AI"

# Wo die Lizenz jeder DLL im Bündel steht (Pfad klein, relativ zu _internal).
# Eine neue DLL muss hier erst zugeordnet werden – sonst ginge sie ohne
# Lizenztext an die Anwender.
DLL_HERKUNFT = re.compile(
    r"^api-ms-win-|^ucrtbase\.dll$|(^|/)(msvcp140|vcruntime140)(_\d+)?\.dll$"  # Microsoft
    r"|^python\d*\.dll$|^libffi-\d+\.dll$"  # Python (LICENSE.txt)
    r"|^lib(ssl|crypto)-\d+(-x64)?\.dll$"  # OpenSSL
    r"|^tcl\d+\.dll$|^tcl\d+tk\d+\.dll$|^zlib1\.dll$|^libtommath\.dll$"  # Tcl/Tk
    r"|^numpy\.libs/"  # NumPy (OpenBLAS u. a., in NumPys Lizenztext)
)

# Was Python und Pillow mitbringen, ohne es in ihrer eigenen Lizenzdatei zu nennen:
# Komponente -> (Muster für die Datei im Bündel, Lizenzname, Text aus LICENSES/).
# Die Fassungen stehen in PCbuild/get_externals.bat der jeweiligen CPython-Fassung;
# aom ist der AVIF-Encoder in Pillow, sein Text enthält auch die Patentlizenz.
ZUSATZTEILE = {
    "OpenSSL": (r"^lib(ssl|crypto)-[^/]*\.dll$", "Apache-2.0", "Apache-2.0.txt"),
    "zlib-ng": (r"^zlib1\.dll$", "Zlib", "Zlib.txt"),
    "libtommath": (r"^libtommath\.dll$", "Unlicense", "Unlicense-libtommath.txt"),
    "liblzma": (r"^_lzma\.pyd$", "public domain", "PublicDomain-xz.txt"),
    "expat": (r"^pyexpat\.pyd$", "MIT", "MIT-expat.txt"),
    "mpdecimal": (r"^_decimal\.pyd$", "BSD-2-Clause", "BSD-2-Clause-mpdecimal.txt"),
    "aom": (r"^pil/_avif(\.[^/]+)?\.pyd$", "BSD-2-Clause", "BSD-2-Clause-aom.txt"),
    "Raqm": (r"^pil/_imagingft(\.[^/]+)?\.pyd$", "MIT", "MIT-raqm.txt"),
}

# Pakete, deren Lizenz im Bündel liegen muss – fehlen sie, stimmt module.json nicht
PFLICHT_PAKETE = {"numpy", "pillow"}
EIGENE_MODULE = {"pixelkern"}

LIZENZDATEI = re.compile(r"(licen[cs]e|copying|notice|authors)", re.I)


def version(wurzel: Path = WURZEL) -> str:
    text = (wurzel / "pixelkern.py").read_text(encoding="utf-8")
    treffer = re.search(r'^APP_VERSION = "(\d+\.\d+\.\d+)"$', text, re.M)
    if treffer is None:
        sys.exit("APP_VERSION in pixelkern.py nicht gefunden.")
    return treffer.group(1)


def umgebung_pruefen() -> None:
    if sys.prefix == sys.base_prefix:
        sys.exit("Bitte über build.cmd bauen (saubere Umgebung .venv-build).")


def sauberer_pfad(pfad: str, erlaubt: list[str]) -> str:
    """Nur PATH-Einträge unterhalb der erlaubten Ordner behalten.

    PyInstaller nimmt DLLs aus jedem Ordner im PATH – so könnte etwa das
    OpenSSL von Git for Windows ins Bündel geraten. Gebaut wird darum nur
    mit Windows und Python.
    """
    erlaubt = [os.path.normcase(os.path.normpath(e)) for e in erlaubt if e]

    def unterhalb(eintrag: str) -> bool:
        eintrag = os.path.normcase(os.path.normpath(eintrag))
        return any(eintrag == e or eintrag.startswith(e.rstrip(os.sep) + os.sep) for e in erlaubt)

    eintraege = (e.strip().strip('"') for e in pfad.split(os.pathsep))
    return os.pathsep.join(e for e in eintraege if e and unterhalb(e))


def pfad_saeubern() -> None:
    windows = os.environ.get("SystemRoot") or r"C:\Windows"
    neu = sauberer_pfad(os.environ.get("PATH", ""), [windows, sys.prefix, sys.base_prefix])
    if not neu:
        sys.exit("PATH ist nach dem Säubern leer – Windows- und Python-Ordner fehlen darin.")
    os.environ["PATH"] = neu


def pyinstaller() -> None:
    import PyInstaller.__main__

    PyInstaller.__main__.run(
        [
            str(WURZEL / "pixelkorn.spec"),
            "--noconfirm",
            "--clean",
            "--distpath",
            str(DIST),
            "--workpath",
            str(BUILD),
        ]
    )


def intern(ordner: Path = ORDNER) -> Path:
    pfad = ordner / "_internal"
    if not pfad.is_dir():  # os.walk meldete sonst still „nichts gefunden“
        sys.exit(f"Ordner fehlt: {pfad}")
    return pfad


def dateien(ordner: Path = ORDNER, endung: str = ".dll") -> list[str]:
    basis = intern(ordner)
    return sorted(
        p.relative_to(basis).as_posix() for p in basis.rglob("*") if p.suffix.lower() == endung
    )


def dlls(ordner: Path = ORDNER) -> list[str]:
    return dateien(ordner, ".dll")


def dlls_ohne_lizenz(ordner: Path = ORDNER) -> list[str]:
    return [d for d in dlls(ordner) if not DLL_HERKUNFT.search(d.lower())]


def pyd_ohne_herkunft(ordner: Path = ORDNER) -> list[str]:
    """Erweiterungsmodule, die weder zur Standardbibliothek noch zu NumPy/Pillow gehören.

    Ein .pyd kann eine fremde Bibliothek fest eingebaut tragen; ein neues
    soll darum auffallen, statt still mitzureisen.
    """
    fremd = []
    for pfad in dateien(ordner, ".pyd"):
        oben = pfad.split("/")[0]
        stamm = pfad.split(".")[0]
        if "/" in pfad and oben in ("numpy", "PIL"):
            continue
        if "/" not in pfad and stamm in sys.stdlib_module_names:
            continue
        fremd.append(pfad)
    return fremd


def versionsangaben(exe: Path) -> dict[str, str]:
    from PyInstaller.utils.win32.versioninfo import read_version_info_from_executable

    info = read_version_info_from_executable(str(exe))
    if info is None:
        return {}
    return {eintrag.name: eintrag.val for eintrag in info.kids[0].kids[0].kids}


def versionsfehler(angaben: dict[str, str], soll: str) -> list[str]:
    """Was an den Versionsangaben der fertigen EXE nicht stimmt."""
    fehler = [
        f"{feld} ist {angaben.get(feld)!r}, nicht {soll!r}"
        for feld in ("ProductVersion", "FileVersion")
        if angaben.get(feld) != soll
    ]
    if angaben.get("ProductName") != "Pixelkorn":
        fehler.append(f"ProductName ist {angaben.get('ProductName')!r}")
    if not angaben.get("LegalCopyright", "").endswith(CLAUDE_HINWEIS):
        fehler.append("LegalCopyright ohne den Hinweis auf Claude AI")
    return fehler


def _starten(befehl: list[str], name: str) -> subprocess.CompletedProcess | str:
    try:
        return subprocess.run(befehl, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as fehler:
        return f"{name} startet nicht: {fehler}"


def rauchtest(ordner: Path = ORDNER, probe: Path | None = None) -> str | None:
    """Beide EXEs einmal laufen lassen; None, wenn alles stimmt.

    pixelkern.exe rechnet ein kleines Bild, Pixelkorn.exe baut die Oberfläche
    unsichtbar auf und schließt sie wieder. Danach darf im Programmordner keine
    neue Datei liegen – sie käme sonst ins ZIP.
    """
    from PIL import Image, UnidentifiedImageError

    probe = probe or BUILD / "rauchtest"
    shutil.rmtree(probe, ignore_errors=True)
    probe.mkdir(parents=True)
    vorher = {p.relative_to(ordner) for p in ordner.rglob("*")}
    vorlage, ziel, bericht = probe / "vorlage.png", probe / "ergebnis.png", probe / "bericht.txt"
    Image.new("RGB", (32, 32), (200, 40, 40)).save(vorlage)

    lauf = _starten(
        [str(ordner / "pixelkern.exe"), str(vorlage), "--breite", "8", "-o", str(ziel)],
        "pixelkern.exe",
    )
    if isinstance(lauf, str):
        return lauf
    if lauf.returncode != 0:
        return f"pixelkern.exe endet mit {lauf.returncode}: {lauf.stderr.strip()}"
    if not ziel.is_file():
        return "pixelkern.exe hat keine Datei geschrieben"
    try:
        with Image.open(ziel) as bild:
            if bild.width != 8:
                return f"Ergebnis ist {bild.width} Pixel breit statt 8"
    except (OSError, UnidentifiedImageError) as fehler:
        return f"Ergebnis von pixelkern.exe ist kein Bild: {fehler}"

    lauf = _starten([str(ordner / "Pixelkorn.exe"), "--selbsttest", str(bericht)], "Pixelkorn.exe")
    if isinstance(lauf, str):
        return lauf
    text = bericht.read_text(encoding="utf-8").strip() if bericht.is_file() else ""
    if lauf.returncode != 0 or text != "ok":
        return f"Pixelkorn.exe endet mit {lauf.returncode}: {text or 'kein Bericht'}"

    neu = sorted(str(p) for p in {p.relative_to(ordner) for p in ordner.rglob("*")} - vorher)
    if neu:
        return "neue Dateien im Programmordner: " + ", ".join(neu)
    return None


def lizenz_von(dist: md.Distribution) -> str:
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    lizenz = (meta.get("License") or "").strip()
    if lizenz and "\n" not in lizenz and len(lizenz) < 80:
        return lizenz
    klassen = [
        k.split("::")[-1].strip()
        for k in meta.get_all("Classifier") or []
        if k.startswith("License ::")
    ]
    return ", ".join(klassen) or "siehe lizenzen/"


def lizenzdateien_kopieren(dist: md.Distribution, ziel: Path) -> int:
    kopiert = 0
    for datei in dist.files or []:
        teile = datei.parts
        if teile[0].endswith(".dist-info") and (
            LIZENZDATEI.search(teile[-1]) or "licenses" in teile[1:-1]
        ):
            unter = ziel.joinpath(*teile[1:])
            unter.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(datei.locate(), unter)
            kopiert += 1
    return kopiert


def pakete_ermitteln(
    module: list[str], zuordnung: dict[str, list[str]], ordner: Path = ORDNER
) -> list[str]:
    """Distributionen zu den eingepackten Modulen; bricht bei Unbekanntem ab.

    Was weder zur Standardbibliothek noch zu Pixelkorn gehört, keine DLL des
    Bündels ist und keiner Distribution zugeordnet werden kann, ginge sonst
    ohne Lizenztext an die Anwender.
    """
    basis = intern(ordner)
    namen, unbekannt = set(), []
    for modul in module:
        if modul in sys.stdlib_module_names or modul in EIGENE_MODULE or modul == "base_library":
            continue
        if modul in zuordnung:
            namen.update(zuordnung[modul])
        elif (basis / f"{modul}.dll").is_file():
            continue  # DLL – prüft dlls_ohne_lizenz
        elif re.fullmatch(r"(.+)-\d+", modul) and modul.rsplit("-", 1)[0] in zuordnung:
            continue  # Ordner <paket>-<fassung>.dist-info
        else:
            unbekannt.append(modul)
    if unbekannt:
        sys.exit("Diese Module lassen sich keinem Paket zuordnen: " + ", ".join(unbekannt))
    fehlend = PFLICHT_PAKETE - {n.lower() for n in namen}
    if fehlend:
        sys.exit("Diese Pakete fehlen in module.json: " + ", ".join(sorted(fehlend)))
    return sorted(namen, key=str.lower)


def pakete_beilegen(
    ziel: Path, module_datei: Path | None = None, ordner: Path = ORDNER
) -> list[tuple[str, str, str]]:
    """Lizenztexte aller eingepackten Python-Pakete nach lizenzen/<Paket>/."""
    module_datei = module_datei or BUILD / "pixelkorn" / "module.json"
    module = json.loads(module_datei.read_text(encoding="utf-8"))
    liste = []
    for name in pakete_ermitteln(module, md.packages_distributions(), ordner):
        dist = md.distribution(name)
        if dist.metadata["Name"].lower() in ("pyinstaller", "pyinstaller-hooks-contrib"):
            continue  # nur der Startcode – eigener Abschnitt
        if not lizenzdateien_kopieren(dist, ziel / dist.metadata["Name"]):
            sys.exit(f"Keine Lizenzdatei gefunden: {name}")
        liste.append((dist.metadata["Name"], dist.version, lizenz_von(dist)))
    return liste


def tcl_tk_beilegen(ziel: Path) -> list[tuple[str, str, str]]:
    """license.terms von Tcl und Tk aus den Bibliotheken des Interpreters."""
    import tkinter

    liste = []
    tcl = Path(sys.base_prefix) / "tcl"
    for art in ("tcl", "tk"):
        archive = sorted(tcl.glob(f"lib{art}*.zip"))
        if archive:
            with zipfile.ZipFile(archive[-1]) as archiv:
                text = archiv.read(f"{art}_library/license.terms")
        else:
            text = (next(tcl.glob(f"{art}[0-9]*.[0-9]*")) / "license.terms").read_bytes()
        unter = ziel / art.capitalize() / "license.terms"
        unter.parent.mkdir(parents=True, exist_ok=True)
        unter.write_bytes(text)
        liste.append(
            (
                art.capitalize(),
                str(tkinter.TclVersion if art == "tcl" else tkinter.TkVersion),
                f"Tcl/Tk License (lizenzen/{unter.parent.name}/)",
            )
        )
    return liste


def _fassung_aom() -> str:
    from PIL import _avif

    treffer = re.search(r"\baom\b[^,]*?:v?([\d.]+)", _avif.codec_versions())
    return treffer.group(1) if treffer else ""


def _fassung(name: str) -> str:
    import decimal
    import pyexpat
    import ssl

    # zlib-ng nennt zur Laufzeit nur die Fassung seiner zlib-Schnittstelle (1.3.1),
    # nicht die eigene; ein leeres Feld ist ehrlicher als eine falsche Zahl.
    if name == "aom":
        return _fassung_aom()
    return {
        "OpenSSL": ssl.OPENSSL_VERSION.split()[1] if "OpenSSL" in ssl.OPENSSL_VERSION else "",
        "expat": pyexpat.EXPAT_VERSION.removeprefix("expat_"),
        "mpdecimal": decimal.__libmpdec_version__,
    }.get(name, "")


def interpreter_beilegen(
    ziel: Path, vorhanden: list[str], wurzel: Path | None = None
) -> list[tuple[str, str, str]]:
    wurzel = wurzel or WURZEL
    (ziel / "Python").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", ziel / "Python" / "LICENSE.txt")
    liste = []
    for name, (muster, lizenz, text) in ZUSATZTEILE.items():
        if not any(re.search(muster, d.lower()) for d in vorhanden):
            continue
        unter = ziel / name / "LICENSE.txt"
        unter.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wurzel / "LICENSES" / text, unter)
        liste.append((name, _fassung(name), f"{lizenz} (lizenzen/{name}/)"))
    return liste


def pyinstaller_beilegen(ziel: Path) -> None:
    kopiert = 0
    for datei in md.distribution("pyinstaller").files or []:
        if datei.parts[0].endswith(".dist-info") and LIZENZDATEI.search(datei.parts[-1]):
            unter = ziel / "PyInstaller" / datei.parts[-1]
            unter.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(datei.locate(), unter)
            kopiert += 1
    if not kopiert:
        sys.exit("Keine Lizenzdatei von PyInstaller gefunden")


def drittanbieter_text(
    pakete: list[tuple[str, str, str]], weitere: list[tuple[str, str, str]]
) -> str:
    import PyInstaller

    zeilen = [f"  {'Python':<20} {sys.version.split()[0]:<12} PSF License (lizenzen/Python/)"]
    zeilen += [f"  {n:<20} {v:<12} {lz}" for n, v, lz in weitere + pakete]
    reihe = "\n".join(zeilen)
    return f"""Pixelkorn {version()} - Drittanbieter-Komponenten / third-party components
=============================================================================

Pixelkorn selbst steht unter der MIT-Lizenz (LICENSE); Einzelheiten zu fremden
Bestandteilen stehen in DRITTANBIETER-LIZENZEN.md. Dieser Ordner enthaelt
ausserdem die folgenden Komponenten. Ihre Lizenztexte liegen im Ordner lizenzen/.

Pixelkorn itself is licensed under the MIT License (LICENSE); details on
third-party parts are in DRITTANBIETER-LIZENZEN.md. This folder also contains
the following components. Their licence texts are in the folder lizenzen/.

{reihe}

Microsoft
---------
vcruntime140, msvcp140, ucrtbase und api-ms-win-* sind die Laufzeit von
Visual C++ und Windows. Sie stehen unter Microsofts Lizenzbedingungen, nicht
unter der MIT-Lizenz, und duerfen mit Anwendungen weitergegeben werden:
  https://learn.microsoft.com/en-us/cpp/windows/determining-which-dlls-to-redistribute

vcruntime140, msvcp140, ucrtbase and api-ms-win-* are the Visual C++ and
Windows runtime. They are under Microsoft's licence terms, not under the MIT
License, and may be redistributed with applications (see the address above).

PyInstaller
-----------
Gebaut mit PyInstaller {PyInstaller.__version__}; der Startcode (Bootloader)
steht unter der GPL-2.0 mit einer Ausnahme, die die Weitergabe ohne
Einschraenkung erlaubt (lizenzen/PyInstaller/).
Built with PyInstaller; its bootloader is GPL-2.0 with an exception that
allows distribution without restriction.
"""


def lizenzen_beilegen(ordner: Path = ORDNER) -> None:
    ziel = ordner / "lizenzen"
    shutil.rmtree(ziel, ignore_errors=True)
    pakete = pakete_beilegen(ziel)
    vorhanden = dlls(ordner) + dateien(ordner, ".pyd")
    weitere = interpreter_beilegen(ziel, vorhanden) + tcl_tk_beilegen(ziel)
    pyinstaller_beilegen(ziel)
    (ordner / "DRITTANBIETER.txt").write_text(
        drittanbieter_text(pakete, weitere), encoding="utf-8", newline="\n"
    )


# Dateien aus dem Repository, die neben die EXE gehören
PROJEKT_DATEIEN = (
    "LICENSE",
    "NOTICE",
    "README.md",
    "README.en.md",
    "CHANGELOG.md",
    "DRITTANBIETER-LIZENZEN.md",
)


def projekt_dateien(wurzel: Path = WURZEL, ordner: Path = ORDNER) -> None:
    for name in PROJEKT_DATEIEN:
        shutil.copyfile(wurzel / name, ordner / name)
    # Die READMEs verweisen auf docs/*.md; ohne sie liefen die Links im ZIP ins
    # Leere. Bilder bleiben draußen – sie nützen im entpackten Ordner wenig.
    docs = ordner / "docs"
    docs.mkdir(exist_ok=True)
    for datei in sorted((wurzel / "docs").glob("*.md")):
        shutil.copyfile(datei, docs / datei.name)


# Linkziele, die bewusst nicht ins ZIP kommen: auf GitHub gelesene Entwicklerdokumente
NUR_IM_REPOSITORY = {"CONTRIBUTING.md", "SECURITY.md", "CLAUDE.md"}
_LINK = re.compile(
    r"(!?)\[[^\]]*\]\(<?([^)>\s]+)>?(?:\s+\"[^\"]*\")?\)"  # [text](ziel)
    r"|^\[[^\]]+\]:\s*<?([^>\s]+)",  # [ref]: ziel
    re.M,
)


def genau_vorhanden(ordner: Path, pfad: str) -> bool:
    """Wie ``exists()``, aber mit exakter Schreibweise.

    Windows findet ``docs/Formate.md`` auch, wenn die Datei ``formate.md`` heißt –
    auf GitHub und unter Linux wäre der Link tot.
    """
    ort = ordner
    for teil in Path(pfad).parts:
        if not ort.is_dir() or teil not in os.listdir(ort):
            return False
        ort = ort / teil
    return True


def tote_links(ordner: Path = ORDNER) -> list[str]:
    """Relative Links der beigelegten *.md, deren Ziel im Programmordner fehlt."""
    dateien = [n for n in PROJEKT_DATEIEN if n.endswith(".md") and (ordner / n).is_file()]
    if (ordner / "docs").is_dir():
        dateien += [f"docs/{p.name}" for p in sorted((ordner / "docs").glob("*.md"))]
    tot = []
    for name in dateien:
        text = re.sub(r"```.*?```", "", (ordner / name).read_text(encoding="utf-8"), flags=re.S)
        for bild, inline, referenz in _LINK.findall(text):
            ziel = (inline or referenz).split("#", 1)[0]
            if bild or not ziel or re.match(r"[a-z][a-z0-9+.-]*:", ziel, re.I):
                continue
            pfad = os.path.normpath(os.path.join(os.path.dirname(name), ziel))
            if pfad.replace(os.sep, "/") in NUR_IM_REPOSITORY:
                continue
            if pfad.split(os.sep)[0] == ".." or not genau_vorhanden(ordner, pfad):
                tot.append(f"{name} -> {ziel}")
    return tot


def pruefsumme_schreiben(zip_pfad: Path) -> str:
    h = hashlib.sha256()
    with open(zip_pfad, "rb") as datei:
        for block in iter(lambda: datei.read(1 << 20), b""):
            h.update(block)
    # Mit CRLF läse sha256sum -c das Wagenrücklaufzeichen als Teil des Dateinamens.
    Path(f"{zip_pfad}.sha256").write_text(
        f"{h.hexdigest()}  {zip_pfad.name}\n", encoding="ascii", newline="\n"
    )
    return h.hexdigest()


def packen(dist: Path = DIST, ordner: Path = ORDNER) -> Path:
    basis = dist / f"Pixelkorn-{version()}-win64"  # make_archive und die Prüfsumme überschreiben
    zip_pfad = Path(shutil.make_archive(str(basis), "zip", dist, ordner.name))
    abbrechen_wenn(zip_fehler(zip_pfad, ordner), "Das ZIP stimmt nicht mit dem Ordner überein")
    pruefsumme_schreiben(zip_pfad)
    return zip_pfad


PFLICHT_IM_ZIP = (
    *PROGRAMME,
    "DRITTANBIETER.txt",
    "DRITTANBIETER-LIZENZEN.md",
    "LICENSE",
    "NOTICE",
    "lizenzen/Python/LICENSE.txt",
)


def zip_fehler(zip_pfad: Path, ordner: Path = ORDNER) -> list[str]:
    """Abweichungen zwischen ZIP und Programmordner, fehlende Pflichtdateien, Lesefehler."""
    oben = ordner.name
    soll = {f"{oben}/{p.relative_to(ordner).as_posix()}" for p in ordner.rglob("*") if p.is_file()}
    with zipfile.ZipFile(zip_pfad) as archiv:
        kaputt = archiv.testzip()
        ist = {n for n in archiv.namelist() if not n.endswith("/")}
    fehler = [f"beschädigt: {kaputt}"] if kaputt else []
    fehler += [f"fehlt im ZIP: {n}" for n in sorted(soll - ist)]
    fehler += [f"zusätzlich im ZIP: {n}" for n in sorted(ist - soll)]
    fehler += [f"Pflichtdatei fehlt: {n}" for n in PFLICHT_IM_ZIP if f"{oben}/{n}" not in ist]
    return fehler


def abbrechen_wenn(funde: list[str], text: str) -> None:
    if funde:
        sys.exit(f"{text}:\n  " + "\n  ".join(funde))


def main() -> None:
    umgebung_pruefen()
    pfad_saeubern()
    soll = version()
    pyinstaller()
    abbrechen_wenn(
        dlls_ohne_lizenz(),
        "Diese DLLs haben keine Lizenz im Bündel (in DLL_HERKUNFT zuordnen und den "
        "Lizenztext beilegen)",
    )
    abbrechen_wenn(
        pyd_ohne_herkunft(),
        "Diese Erweiterungsmodule sind keinem Paket zugeordnet (Herkunft und Lizenz klären)",
    )
    for exe in PROGRAMME:
        abbrechen_wenn(
            versionsfehler(versionsangaben(ORDNER / exe), soll),
            f"Versionsangaben von {exe} stimmen nicht",
        )
    fehler = rauchtest()
    if fehler:
        sys.exit(f"Rauchtest fehlgeschlagen: {fehler}")
    lizenzen_beilegen()
    projekt_dateien()
    abbrechen_wenn(tote_links(), "Diese Links liefen im ZIP ins Leere")
    zip_pfad = packen()
    summe = Path(f"{zip_pfad}.sha256").read_text(encoding="ascii").split()[0]
    print(f"\nOrdner:  {ORDNER}")
    print(f"ZIP:     {zip_pfad} ({zip_pfad.stat().st_size / 2**20:.1f} MB)")
    print(f"SHA-256: {summe}")


if __name__ == "__main__":
    main()

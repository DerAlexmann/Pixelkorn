# PyInstaller-Bauplan fuer Pixelkorn - Aufruf ueber build.cmd (werkzeuge/exe_bauen.py)
#
# Ein Ordner (onedir) statt einer einzelnen EXE: startet schneller, und
# Virenscanner beanstanden ihn seltener als eine sich selbst entpackende Datei.
# Ohne UPX aus demselben Grund.
#
# Zwei Programme teilen sich den Ordner _internal:
#   Pixelkorn.exe  die Oberflaeche (ohne Konsolenfenster)
#   pixelkern.exe  die Kommandozeile, dieselben Optionen wie "python pixelkern.py"
#
# MIT License
# Copyright 2026 Alexander Unverhau
# Created with assistance of Claude AI

import json
import os
import re

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

WURZEL = os.path.abspath(SPECPATH)
with open(os.path.join(WURZEL, "pixelkern.py"), encoding="utf-8") as datei:
    _treffer = re.search(r'^APP_VERSION = "(\d+\.\d+\.\d+)"$', datei.read(), re.M)
if _treffer is None:
    raise SystemExit('pixelkern.py: Zeile APP_VERSION = "X.Y.Z" nicht gefunden.')
VERSION = _treffer.group(1)
SYMBOL = os.path.join(WURZEL, "pixelkorn.ico")

# Nur zum Entwickeln gebraucht oder von Pillow/NumPy optional angefasst
AUSGESCHLOSSEN = ["pytest", "_pytest", "ruff", "IPython", "matplotlib", "scipy", "pandas"]


def analyse(skript):
    return Analysis([os.path.join(WURZEL, skript)], pathex=[WURZEL], excludes=AUSGESCHLOSSEN)


def versionsinfo(name, beschreibung):
    zahlen = tuple(int(z) for z in VERSION.split(".")) + (0,)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=zahlen, prodvers=zahlen),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040704B0",
                        [
                            StringStruct("CompanyName", "Alexander Unverhau"),
                            StringStruct("FileDescription", beschreibung),
                            StringStruct("FileVersion", VERSION),
                            StringStruct("InternalName", name),
                            StringStruct(
                                "LegalCopyright",
                                "Copyright 2026 Alexander Unverhau, MIT License. "
                                "Created with assistance of Claude AI",
                            ),
                            StringStruct("OriginalFilename", name + ".exe"),
                            StringStruct("ProductName", "Pixelkorn"),
                            StringStruct("ProductVersion", VERSION),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [0x0407, 1200])]),
        ],
    )


def programm(a, name, beschreibung, konsole):
    return EXE(
        PYZ(a.pure),
        a.scripts,
        [],
        exclude_binaries=True,
        name=name,
        icon=SYMBOL,
        version=versionsinfo(name, beschreibung),
        console=konsole,
        upx=False,
    )


oberflaeche = analyse("pixelkorn.pyw")
kommandozeile = analyse("pixelkern.py")

# Fuer die Lizenzsammlung: welche Pakete tatsaechlich im Ordner stecken
module = set()
for a in (oberflaeche, kommandozeile):
    module |= {n.split(".")[0] for n, *_ in a.pure}
    module |= {e[0].replace("\\", "/").split("/")[0].split(".")[0] for e in a.binaries + a.datas}
with open(os.path.join(workpath, "module.json"), "w", encoding="utf-8") as datei:
    json.dump(sorted(module), datei, indent=1)

coll = COLLECT(
    programm(oberflaeche, "Pixelkorn", "Pixelkorn", konsole=False),
    oberflaeche.binaries,
    oberflaeche.datas,
    programm(kommandozeile, "pixelkern", "Pixelkorn - Kommandozeile", konsole=True),
    kommandozeile.binaries,
    kommandozeile.datas,
    name="Pixelkorn",
    upx=False,
)

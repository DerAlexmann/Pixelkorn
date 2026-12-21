# Drittanbieter-Lizenzen

Pixelkorn steht unter der [MIT-Lizenz](LICENSE). Diese Datei nennt fremden Code im Quelltext
und die Bestandteile anderer Projekte, die in der fertigen Windows-Version mitgeliefert werden.

*English version below – [Third-party licences](#third-party-licences).*

## Das Wichtigste

- **Der Quellcode bleibt MIT.** Ein Verfahren ist nach fremdem MIT-Code gebaut, siehe
  [Code im Quelltext](#code-im-quelltext).
- **Als Skript** liefert Pixelkorn nichts mit; NumPy und Pillow installierst du selbst.
- **Die Windows-Version** enthält zusätzlich Python, Tcl/Tk, NumPy und Pillow samt ihren
  Bibliotheken, alle mit freizügigen Lizenzen. Auch sie darf deshalb weitergegeben werden,
  solange die Lizenztexte dabeibleiben. Pixelkorn selbst bleibt darin MIT; jeder Bestandteil
  behält seine eigene Lizenz, auch die Laufzeit von Microsoft.
- **GPL steht nur an zwei Stellen, beide mit Ausnahme:** beim Bootloader von PyInstaller und bei
  der GCC-Laufzeit in OpenBLAS. Beide Ausnahmen erlauben die Weitergabe eines damit gebauten
  Programms unter eigener Lizenz. LGPL-Teile sind nicht enthalten:
  FriBiDi lädt Pillow nur, wenn es schon auf dem Rechner liegt.

## Code im Quelltext

### spritefusion-pixel-snapper

- **Quelle:** [github.com/Hugo-Dz/spritefusion-pixel-snapper](https://github.com/Hugo-Dz/spritefusion-pixel-snapper) (`src/lib.rs`)
- **Lizenz:** MIT, Copyright (c) 2025 Hugo Duprez
- **Verwendung:** Die Rastererkennung in `pixelkern.py` (`raster_erkennen` und die
  Hilfsfunktionen danach) ist ein Python-Nachbau des Verfahrens. Abweichungen:
  Kantenprofil mit Vorwärtsdifferenz, Schrittweite aus der Autokorrelation des
  Profils, Suchfenster mit rechtem Rand, kein eigener Rand-Splitter, Farbvereinfachung
  über Pixelkorns k-means in OKLab.

```text
MIT License

Copyright (c) 2025 Hugo Duprez

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the “Software”), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## Was in der Windows-Version steckt

Die vollständigen Lizenztexte liegen im Ordner `lizenzen/` neben der EXE, die genauen Fassungen
stehen in `DRITTANBIETER.txt`. Beides entsteht beim Bau aus dem, was wirklich eingepackt wurde;
eine Bibliothek ohne zugeordnete Lizenz bricht den Bau ab.

| Bestandteil | Dateien | Lizenz | Text in `lizenzen/` |
|---|---|---|---|
| **Python 3.14** – Laufzeit und Standardbibliothek | `python314.dll`, `*.pyd` | [PSF License 2.0](https://docs.python.org/3/license.html) | `Python` |
| **OpenSSL** – Teil von Python | `libssl-3.dll`, `libcrypto-3.dll` | [Apache License 2.0](https://openssl-library.org/source/license/) | `OpenSSL` |
| **libffi** – Teil von Python | `libffi-8.dll` | [MIT](https://github.com/libffi/libffi/blob/master/LICENSE) | `Python` |
| **bzip2** – Teil von Python | `_bz2.pyd` | [BSD-artig](https://sourceware.org/bzip2/) | `Python` |
| **Zstandard** – Teil von Python | `_zstd.pyd` | [BSD 3-Clause](https://github.com/facebook/zstd/blob/dev/LICENSE) | `Python` |
| **liblzma** (XZ Utils) – Teil von Python | `_lzma.pyd` | [gemeinfrei](https://github.com/tukaani-project/xz) | `liblzma` |
| **Expat** – Teil von Python | `pyexpat.pyd` | [MIT](https://github.com/libexpat/libexpat/blob/master/expat/COPYING) | `expat` |
| **mpdecimal** – Teil von Python | `_decimal.pyd` | [BSD 2-Clause](https://www.bytereef.org/mpdecimal/) | `mpdecimal` |
| **Tcl/Tk 9.0** – die Oberfläche | `tcl90.dll`, `tcl9tk90.dll` | [Tcl/Tk-Lizenz (BSD-artig)](https://www.tcl-lang.org/software/tcltk/license.html) | `Tcl`, `Tk` |
| **zlib-ng** – kommt mit Tcl/Tk | `zlib1.dll` | [zlib-Lizenz](https://github.com/zlib-ng/zlib-ng/blob/develop/LICENSE.md) | `zlib-ng` |
| **libtommath** – kommt mit Tcl/Tk | `libtommath.dll` | [Unlicense](https://github.com/libtom/libtommath/blob/develop/LICENSE) | `libtommath` |
| **NumPy** – rechnet mit den Bildfeldern | `numpy/` | [BSD 3-Clause, Teile unter 0BSD, MIT, Zlib und CC0](https://github.com/numpy/numpy/blob/main/LICENSE.txt) | `numpy` |
| **OpenBLAS** mit **LAPACK** – Teil von NumPy | `numpy.libs/libscipy_openblas*.dll` | [BSD 3-Clause](https://github.com/OpenMathLib/OpenBLAS/blob/develop/LICENSE) | `numpy` |
| **GCC-Laufzeit** – fest in OpenBLAS | wie OpenBLAS | [GPL-3.0 mit GCC Runtime Library Exception](https://www.gnu.org/licenses/gcc-exception-3.1.html) | `numpy` |
| **Pillow** – lädt und speichert die Bilder | `PIL/` | [MIT-CMU](https://github.com/python-pillow/Pillow/blob/main/LICENSE) | `pillow` |
| **aom** – AVIF-Encoder, fest in Pillow | `PIL/_avif*.pyd` | [BSD 2-Clause](https://aomedia.googlesource.com/aom/+/refs/heads/main/LICENSE) mit [Patentlizenz](https://aomedia.googlesource.com/aom/+/refs/heads/main/PATENTS) | `aom` |
| **Raqm** – Textsatz, fest in Pillow | `PIL/_imagingft*.pyd` | [MIT](https://github.com/HOST-Oman/libraqm/blob/main/COPYING) | `Raqm` |
| **PyInstaller** – der Bootloader startet die EXE | `Pixelkorn.exe`, `pixelkern.exe` | [GPL-2.0 oder neuer mit Ausnahme für damit erzeugte Programme](https://pyinstaller.org/en/stable/license.html) | `PyInstaller` |
| **Visual-C++- und Windows-Laufzeit** | `vcruntime140*.dll`, `msvcp140*.dll` | [Microsofts Lizenzbedingungen](https://learn.microsoft.com/en-us/cpp/windows/determining-which-dlls-to-redistribute) | – |

OpenSSL, bzip2, Zstandard, liblzma, Expat und mpdecimal braucht Pixelkorn selbst nicht. Sie kommen
mit der Standardbibliothek von Python und sind deshalb hier aufgeführt. Eine Netzverbindung baut
Pixelkorn nicht auf.

**Innerhalb von Pillow** stecken fest eingebaut:
brotli, FreeType, HarfBuzz, Little CMS, libavif (mit dav1d und dem oben genannten aom), libjpeg-turbo, libpng,
libtiff, libwebp, OpenJPEG, liblzma (XZ Utils) und zlib-ng.
Ihre Texte stehen gesammelt in `lizenzen/pillow/licenses/LICENSE`.
Für FreeType gilt die FreeType-Lizenz (FTL), nicht die ebenfalls mögliche GPLv2:
Teile dieser Software sind Copyright The FreeType Project (www.freetype.org), alle Rechte
vorbehalten. Diese Software beruht zum Teil auf der Arbeit der Independent JPEG Group.

## Third-party licences

Pixelkorn is licensed under the [MIT Licence](LICENSE). This file names third-party code in the
source and the components of other projects that ship with the ready-made Windows version.

### In short

- **The source code stays MIT.** One method is ported from third-party MIT code, see
  [Code in the source](#code-in-the-source).
- **As a script** Pixelkorn ships nothing else; you install NumPy and Pillow yourself.
- **The Windows version** also contains Python, Tcl/Tk, NumPy and Pillow with their libraries, all
  under permissive licences. It may therefore be passed on too, as long as
  the licence texts stay with it. Pixelkorn itself remains MIT in it; every component keeps its
  own licence, including Microsoft's runtime.
- **GPL appears in only two places, both with an exception:** PyInstaller's bootloader and the
  GCC runtime in OpenBLAS. Both exceptions allow a program built with them to be distributed
  under its own licence. There are no LGPL parts:
  Pillow loads FriBiDi only if it is already on the computer.

### Code in the source

The grid detection in `pixelkern.py` (`raster_erkennen` and the helper functions after it) is a
Python port of [spritefusion-pixel-snapper](https://github.com/Hugo-Dz/spritefusion-pixel-snapper)
(`src/lib.rs`), MIT, Copyright (c) 2025 Hugo Duprez; the full licence text is
[above](#spritefusion-pixel-snapper). Differences: edge profile with forward differences, step
size from the autocorrelation of the profile, search window including the right edge, no separate
edge splitter, colour simplification with Pixelkorn's k-means in OKLab.

### What the Windows version contains

The full licence texts are in the folder `lizenzen/` next to the executable, the exact versions in
`DRITTANBIETER.txt`. Both are created during the build from what was really packed; a library
without an assigned licence stops the build.

| Component | Files | Licence | Text in `lizenzen/` |
|---|---|---|---|
| **Python 3.14** – runtime and standard library | `python314.dll`, `*.pyd` | [PSF License 2.0](https://docs.python.org/3/license.html) | `Python` |
| **OpenSSL** – part of Python | `libssl-3.dll`, `libcrypto-3.dll` | [Apache License 2.0](https://openssl-library.org/source/license/) | `OpenSSL` |
| **libffi** – part of Python | `libffi-8.dll` | [MIT](https://github.com/libffi/libffi/blob/master/LICENSE) | `Python` |
| **bzip2** – part of Python | `_bz2.pyd` | [BSD-style](https://sourceware.org/bzip2/) | `Python` |
| **Zstandard** – part of Python | `_zstd.pyd` | [BSD 3-Clause](https://github.com/facebook/zstd/blob/dev/LICENSE) | `Python` |
| **liblzma** (XZ Utils) – part of Python | `_lzma.pyd` | [public domain](https://github.com/tukaani-project/xz) | `liblzma` |
| **Expat** – part of Python | `pyexpat.pyd` | [MIT](https://github.com/libexpat/libexpat/blob/master/expat/COPYING) | `expat` |
| **mpdecimal** – part of Python | `_decimal.pyd` | [BSD 2-Clause](https://www.bytereef.org/mpdecimal/) | `mpdecimal` |
| **Tcl/Tk 9.0** – the interface | `tcl90.dll`, `tcl9tk90.dll` | [Tcl/Tk License (BSD-style)](https://www.tcl-lang.org/software/tcltk/license.html) | `Tcl`, `Tk` |
| **zlib-ng** – comes with Tcl/Tk | `zlib1.dll` | [zlib License](https://github.com/zlib-ng/zlib-ng/blob/develop/LICENSE.md) | `zlib-ng` |
| **libtommath** – comes with Tcl/Tk | `libtommath.dll` | [Unlicense](https://github.com/libtom/libtommath/blob/develop/LICENSE) | `libtommath` |
| **NumPy** – computes on the image arrays | `numpy/` | [BSD 3-Clause, parts under 0BSD, MIT, Zlib and CC0](https://github.com/numpy/numpy/blob/main/LICENSE.txt) | `numpy` |
| **OpenBLAS** with **LAPACK** – part of NumPy | `numpy.libs/libscipy_openblas*.dll` | [BSD 3-Clause](https://github.com/OpenMathLib/OpenBLAS/blob/develop/LICENSE) | `numpy` |
| **GCC runtime** – built into OpenBLAS | same as OpenBLAS | [GPL-3.0 with the GCC Runtime Library Exception](https://www.gnu.org/licenses/gcc-exception-3.1.html) | `numpy` |
| **Pillow** – loads and saves the images | `PIL/` | [MIT-CMU](https://github.com/python-pillow/Pillow/blob/main/LICENSE) | `pillow` |
| **aom** – AVIF encoder, built into Pillow | `PIL/_avif*.pyd` | [BSD 2-Clause](https://aomedia.googlesource.com/aom/+/refs/heads/main/LICENSE) with [patent licence](https://aomedia.googlesource.com/aom/+/refs/heads/main/PATENTS) | `aom` |
| **Raqm** – text layout, built into Pillow | `PIL/_imagingft*.pyd` | [MIT](https://github.com/HOST-Oman/libraqm/blob/main/COPYING) | `Raqm` |
| **PyInstaller** – its bootloader starts the executable | `Pixelkorn.exe`, `pixelkern.exe` | [GPL-2.0 or later with an exception for programs built with it](https://pyinstaller.org/en/stable/license.html) | `PyInstaller` |
| **Visual C++ and Windows runtime** | `vcruntime140*.dll`, `msvcp140*.dll` | [Microsoft's licence terms](https://learn.microsoft.com/en-us/cpp/windows/determining-which-dlls-to-redistribute) | – |

Pixelkorn itself does not need OpenSSL, bzip2, Zstandard, liblzma, Expat and mpdecimal. They come
with Python's standard library and are therefore listed here. Pixelkorn makes no network
connections.

**Built into Pillow** are:
brotli, FreeType, HarfBuzz, Little CMS, libavif (with dav1d and aom, listed above), libjpeg-turbo, libpng,
libtiff, libwebp, OpenJPEG, liblzma (XZ Utils) and zlib-ng.
Their texts are collected in `lizenzen/pillow/licenses/LICENSE`.
FreeType is used under the FreeType License (FTL), not under the alternative GPLv2: portions of
this software are copyright The FreeType Project (www.freetype.org), all rights reserved. This
software is based in part on the work of the Independent JPEG Group.

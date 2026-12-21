Pixelkorn {version} – verwandelt Bilder in echte Pixel-Art mit den Paletten, Grenzen und Dateiformaten der Systeme der 80er und 90er.

*Pixelkorn {version} – turns images into true pixel art with the palettes, limits and file formats of 80s and 90s systems.*

Alle Änderungen im [CHANGELOG](https://github.com/DerAlexmann/Pixelkorn/blob/v{version}/CHANGELOG.md).

*All changes in the [CHANGELOG](https://github.com/DerAlexmann/Pixelkorn/blob/v{version}/CHANGELOG.md) (in German).*

## Download

| Datei / File | Größe / Size | SHA-256 |
|---|---|---|
| `{zip}` | {groesse} MB | `{sha256}` |

ZIP entpacken und `Pixelkorn.exe` starten – ohne Installation und ohne Adminrechte. `pixelkern.exe` ist dasselbe für die Kommandozeile. Prüfsumme in PowerShell:

*Unzip and start `Pixelkorn.exe` – no installation, no admin rights. `pixelkern.exe` is the same for the command line. Checksum in PowerShell:*

```powershell
Get-FileHash .\{zip} -Algorithm SHA256
```

## Windows SmartScreen

Die EXE ist nicht digital signiert. Windows zeigt deshalb beim ersten Start „Der Computer wurde durch Windows geschützt“. Über **Weitere Informationen → Trotzdem ausführen** startet das Programm. Wer sichergehen will, vergleicht vorher die Prüfsumme oben oder baut die EXE mit `build.cmd` selbst.

*The EXE is not digitally signed, so Windows shows "Windows protected your PC" on first start. Click **More info → Run anyway**. To be sure, compare the checksum above first or build the EXE yourself with `build.cmd`.*

## Systemvoraussetzungen / Requirements

- Windows 10 oder 11, 64 Bit / *Windows 10 or 11, 64-bit*

## Funktionen / Features

- Echtes Pixelraster aus Zielgröße, Blockgröße oder automatischer Erkennung / *True pixel grid from target size, block size or automatic detection*
- 28 Systemprofile mit Auflösung, Pixelform und Farbgrenzen, eigene Profile dazu / *28 system profiles with resolution, pixel shape and colour limits, plus your own*
- Freie oder feste Paletten, Dithering / *Free or fixed palettes, dithering*
- Speichern im Dateiformat des Systems, von Amiga IFF bis SNES-Kacheln / *Saving in the system's own file format, from Amiga IFF to SNES tiles*
- CRT-Look, Stapel, Sprite-Sheets, Voreinstellungen, Kommandozeile / *CRT look, batches, sprite sheets, presets, command line*

Vollständige Liste im [README](https://github.com/DerAlexmann/Pixelkorn#readme).

*Full list in the [README](https://github.com/DerAlexmann/Pixelkorn/blob/main/README.en.md).*

## Lizenz / Licence

Pixelkorn steht unter der MIT-Lizenz. Die Lizenztexte aller mitgelieferten Bestandteile liegen im ZIP unter `lizenzen/`, die Übersicht in `DRITTANBIETER-LIZENZEN.md`.

*Pixelkorn is licensed under the MIT License. The licence texts of all bundled components are in the ZIP under `lizenzen/`, the overview is in `DRITTANBIETER-LIZENZEN.md`.*

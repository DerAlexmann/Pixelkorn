# Drittanbieter-Lizenzen

Pixelkorn steht unter der MIT-Lizenz. Die folgenden Teile beruhen auf fremdem
Code; ihre Lizenztexte stehen hier vollständig.

## spritefusion-pixel-snapper

- **Quelle:** https://github.com/Hugo-Dz/spritefusion-pixel-snapper (`src/lib.rs`)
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

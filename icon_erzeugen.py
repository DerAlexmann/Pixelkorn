"""Erzeugt das Programmsymbol pixelkorn.ico.

Ein Kreis in Weiß auf der abgerundeten Fläche im Akzentblau: links glatt,
rechts in grobe Pixelquadrate zerlegt – genau das, was Pixelkorn mit einer
Vorlage macht. Die .ico enthält alle üblichen Größen, vom Reiter der
Taskleiste bis zur großen Kachel im Explorer.

Aufruf:  python icon_erzeugen.py

MIT License
Copyright 2026 Alexander Unverhau
Created with assistance of Claude AI
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ZIEL = Path(__file__).resolve().parent / "pixelkorn.ico"
KANTE = 1024  # Vorlage, wird heruntergerechnet
GROESSEN = [16, 24, 32, 48, 64, 128, 256]

BLAU = (47, 125, 225, 255)  # ACCENT des hellen Schemas
WEISS = (255, 255, 255, 255)

RADIUS = KANTE * 0.30
ZELLE = RADIUS / 3  # drei Pixel je Radius: grob genug für 16 px
FUGE = ZELLE * 0.08


def zeichnen() -> Image.Image:
    rand = KANTE // 16
    kachel = (rand, rand, KANTE - rand, KANTE - rand)
    bild = Image.new("RGBA", (KANTE, KANTE), (0, 0, 0, 0))
    stift = ImageDraw.Draw(bild)
    stift.rounded_rectangle(kachel, radius=KANTE // 5, fill=BLAU)

    mitte = KANTE / 2
    # Glatte linke Hälfte; die Fuge trennt sie von der ersten Pixelspalte.
    stift.ellipse((mitte - RADIUS, mitte - RADIUS, mitte + RADIUS, mitte + RADIUS), fill=WEISS)
    stift.rectangle(
        (mitte - 2 * FUGE, mitte - RADIUS - 1, mitte + RADIUS + 1, mitte + RADIUS + 1), fill=BLAU
    )

    # Rechte Hälfte: ein Quadrat je Rasterzelle, deren Mitte im Kreis liegt.
    stufen = int(RADIUS / ZELLE) + 1
    for spalte in range(stufen):
        x = mitte + spalte * ZELLE
        for zeile in range(-stufen, stufen):
            y = mitte + zeile * ZELLE
            mx, my = x + ZELLE / 2, y + ZELLE / 2
            if (mx - mitte) ** 2 + (my - mitte) ** 2 <= RADIUS**2:
                stift.rectangle(
                    (x + FUGE, y + FUGE, x + ZELLE - 1 - FUGE, y + ZELLE - 1 - FUGE), fill=WEISS
                )
    return bild


def main() -> None:
    zeichnen().save(ZIEL, sizes=[(n, n) for n in GROESSEN])
    print("geschrieben:", ZIEL)


if __name__ == "__main__":
    main()

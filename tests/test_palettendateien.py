import struct
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import pixelkern as pk

FARBEN = np.array([[0, 0, 0], [255, 128, 7], [18, 52, 86]], np.uint8)


@pytest.mark.parametrize("endung", pk.PALETTENFORMATE)
def test_hin_und_zurueck(tmp_path, endung):
    pfad = tmp_path / f"p{endung}"
    pk.palette_speichern(pk.Palette(FARBEN, ["Schwarz", "Orange", "Blau"], "Test"), pfad)
    geladen = pk.palette_laden(pfad)
    assert np.array_equal(geladen.farben, FARBEN)
    assert len(geladen.namen) == 3


@pytest.mark.parametrize("endung", [".gpl", ".ase"])
def test_namen_bleiben_erhalten(tmp_path, endung):
    pfad = tmp_path / f"p{endung}"
    pk.palette_speichern(pk.Palette(FARBEN, ["Schwarz", "Orange äöü", "Blau"]), pfad)
    assert pk.palette_laden(pfad).namen == ["Schwarz", "Orange äöü", "Blau"]


def test_titel_aus_gpl_sonst_dateiname(tmp_path):
    pk.palette_speichern(pk.Palette(FARBEN, titel="Meine"), tmp_path / "a.gpl")
    pk.palette_speichern(pk.Palette(FARBEN), tmp_path / "datei.hex")
    assert pk.palette_laden(tmp_path / "a.gpl").titel == "Meine"
    assert pk.palette_laden(tmp_path / "datei.hex").titel == "datei"


def test_gpl_fremde_datei(tmp_path):
    (tmp_path / "g.gpl").write_text(
        "GIMP Palette\nName: Fremd\nColumns: 4\n# Kommentar\n\n  0   0   0\tSchwarz\n255 255 255\n",
        encoding="utf-8",
    )
    p = pk.palette_laden(tmp_path / "g.gpl")
    assert p.farben.tolist() == [[0, 0, 0], [255, 255, 255]]
    assert p.namen == ["Schwarz", ""] and p.titel == "Fremd"


def test_hex_mit_raute_und_leerzeilen(tmp_path):
    (tmp_path / "h.hex").write_text("#FF0000\n\n00ff00\r\n", encoding="utf-8")
    assert pk.palette_laden(tmp_path / "h.hex").farben.tolist() == [[255, 0, 0], [0, 255, 0]]


def test_jasc_pal_fremde_datei(tmp_path):
    (tmp_path / "j.pal").write_bytes(b"JASC-PAL\r\n0100\r\n2\r\n1 2 3\r\n4 5 6\r\n")
    assert pk.palette_laden(tmp_path / "j.pal").farben.tolist() == [[1, 2, 3], [4, 5, 6]]


def _ase_block(modell, werte, laenge_zusatz=0):
    name = "X\0"
    inhalt = (
        struct.pack(">H", len(name))
        + name.encode("utf-16-be")
        + modell
        + struct.pack(f">{len(werte)}f", *werte)
        + struct.pack(">H", 2)
    )
    return struct.pack(">HI", 1, len(inhalt) + laenge_zusatz) + inhalt


def _riff_data(anzahl):
    eintraege = bytes([10, 20, 30, 0, 40, 50, 60, 0][: 4 * anzahl])
    return struct.pack("<HH", 0x0300, anzahl) + eintraege


def _riff(art, *abschnitte):
    inhalt = art
    for kennung, daten in zip(abschnitte[::2], abschnitte[1::2], strict=True):
        inhalt += kennung + struct.pack("<I", len(daten)) + daten + b"\0" * (len(daten) & 1)
    return b"RIFF" + struct.pack("<I", len(inhalt)) + inhalt


def test_riff_pal_lesen(tmp_path):
    (tmp_path / "r.pal").write_bytes(_riff(b"PAL ", b"data", _riff_data(2)))
    assert pk.palette_laden(tmp_path / "r.pal").farben.tolist() == [[10, 20, 30], [40, 50, 60]]


def test_riff_pal_ueberspringt_fremde_abschnitte(tmp_path):
    # Ein Abschnitt ungerader Länge wird im RIFF-Format auf gerade Länge aufgefüllt.
    (tmp_path / "r.pal").write_bytes(_riff(b"PAL ", b"LIST", b"abc", b"data", _riff_data(1)))
    assert pk.palette_laden(tmp_path / "r.pal").farben.tolist() == [[10, 20, 30]]


def test_ase_mit_gruppe_grau_und_cmyk(tmp_path):
    gruppe_an = struct.pack(">HI", 0xC001, 4) + struct.pack(">H", 1) + b"\0\0"
    gruppe_aus = struct.pack(">HI", 0xC002, 0)
    bloecke = [gruppe_an, _ase_block(b"Gray", [0.5]), _ase_block(b"CMYK", [0, 1, 1, 0]), gruppe_aus]
    daten = b"ASEF" + struct.pack(">HHI", 1, 0, len(bloecke)) + b"".join(bloecke)
    (tmp_path / "a.ase").write_bytes(daten)
    assert pk.palette_laden(tmp_path / "a.ase").farben.tolist() == [[128, 128, 128], [255, 0, 0]]


def test_ase_lab_wird_abgelehnt(tmp_path):
    daten = b"ASEF" + struct.pack(">HHI", 1, 0, 1) + _ase_block(b"LAB ", [0.5, 0, 0])
    (tmp_path / "l.ase").write_bytes(daten)
    with pytest.raises(pk.PixelkornFehler, match="nicht unterstützt"):
        pk.palette_laden(tmp_path / "l.ase")


@pytest.mark.parametrize(
    ("name", "inhalt"),
    [
        ("kopf.gpl", b"\n1 2 3\n"),
        ("wert.gpl", b"GIMP Palette\n300 0 0\n"),
        ("leer.gpl", b"GIMP Palette\n# nur Kommentar\n"),
        ("laenge.hex", b"1234567\n"),
        ("anzahl.pal", b"JASC-PAL\n0100\n5\n1 2 3\n"),
        ("riff.pal", _riff(b"WAVE", b"data", _riff_data(1))),
        ("text.pal", b"FOO\n0100\n1\n1 2 3\n"),
        ("kopf.ase", b"ASEX" + struct.pack(">HHI", 1, 0, 1) + _ase_block(b"RGB ", [0, 0, 0])),
        (
            "abgeschnitten.ase",
            b"ASEF" + struct.pack(">HHI", 1, 0, 1) + _ase_block(b"RGB ", [0, 0, 0], 4),
        ),
        ("utf.gpl", b"GIMP Palette\n1 2 3 \xff\xfe\n"),
    ],
    ids=lambda wert: wert if isinstance(wert, str) else "",
)
def test_beschaedigte_dateien(tmp_path, name, inhalt):
    (tmp_path / name).write_bytes(inhalt)
    with pytest.raises(pk.PixelkornFehler):
        pk.palette_laden(tmp_path / name)


def test_unbekannte_endung(tmp_path):
    (tmp_path / "p.txt").write_text("00ff00")
    with pytest.raises(pk.PixelkornFehler, match="Unbekanntes Palettenformat"):
        pk.palette_laden(tmp_path / "p.txt")
    with pytest.raises(pk.PixelkornFehler, match="Unbekanntes Palettenformat"):
        pk.palette_speichern(pk.Palette(FARBEN), tmp_path / "p.act")


def test_fehlende_datei(tmp_path):
    with pytest.raises(pk.PixelkornFehler, match="nicht gefunden"):
        pk.palette_laden(tmp_path / "fehlt.gpl")


def test_zu_grosse_datei(tmp_path, monkeypatch):
    monkeypatch.setattr(pk, "MAX_PALETTENDATEI", 10)
    (tmp_path / "g.hex").write_text("000000\n111111\n")
    with pytest.raises(pk.PixelkornFehler, match="zu groß"):
        pk.palette_laden(tmp_path / "g.hex")


@pytest.mark.parametrize(
    "zeile", ["-1-1-1", "a b cd", "+1+1+1"], ids=["minus", "leerzeichen", "plus"]
)
def test_hex_nur_echte_hexziffern(tmp_path, zeile):
    (tmp_path / "h.hex").write_text(zeile + "\n")
    with pytest.raises(pk.PixelkornFehler, match="beschädigt"):
        pk.palette_laden(tmp_path / "h.hex")


def test_leere_palette_nennt_die_datei(tmp_path):
    (tmp_path / "leer.hex").write_text("\n")
    with pytest.raises(pk.PixelkornFehler, match=r"leer\.hex.*leer"):
        pk.palette_laden(tmp_path / "leer.hex")


def test_palette_als_ordner(tmp_path):
    (tmp_path / "ordner.gpl").mkdir()
    with pytest.raises(pk.PixelkornFehler, match="nicht lesbar"):
        pk.palette_laden(tmp_path / "ordner.gpl")


def test_palette_speichern_erhaelt_alte_datei_bei_fehler(tmp_path, monkeypatch):
    pfad = tmp_path / "p.hex"
    pfad.write_text("alt")
    echt = Path.write_bytes

    def halb_und_abbruch(self, daten):
        echt(self, daten[:3])
        raise OSError("Datenträger voll")

    monkeypatch.setattr(Path, "write_bytes", halb_und_abbruch)
    with pytest.raises(OSError, match="voll"):
        pk.palette_speichern(pk.Palette(FARBEN), pfad)
    assert pfad.read_text() == "alt"
    assert [p.name for p in tmp_path.iterdir()] == ["p.hex"]


def _farben(anzahl):
    return pk.Palette(np.array([[i % 256, i // 256, 7] for i in range(anzahl)], np.uint8))


@pytest.mark.parametrize("endung", pk.PALETTENFORMATE)
def test_palette_hoechstens_256_farben(tmp_path, endung, monkeypatch):
    gerade = tmp_path / f"p256{endung}"
    pk.palette_speichern(_farben(256), gerade)
    assert len(pk.palette_laden(gerade).farben) == 256
    # Eine fremde Datei mit 257 Farben: Das Speichern lässt sie nur ohne Grenze entstehen.
    monkeypatch.setattr(pk, "MAX_PALETTENFARBEN", 1000)
    zu_viel = tmp_path / f"p257{endung}"
    pk.palette_speichern(_farben(257), zu_viel)
    monkeypatch.setattr(pk, "MAX_PALETTENFARBEN", 256)
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.palette_laden(zu_viel)
    assert "257 Farben, höchstens 256" in info.value.text("de")
    assert "257 colours, at most 256" in info.value.text("en")


def test_riff_pal_mit_vielen_farben_wird_abgelehnt(tmp_path):
    farben = 300
    eintraege = b"".join(bytes((i % 256, i // 256, 7, 0)) for i in range(farben))
    daten = struct.pack("<HH", 0x300, farben) + eintraege
    riff = (
        b"RIFF"
        + struct.pack("<I", 12 + len(daten))
        + b"PAL data"
        + struct.pack("<I", len(daten))
        + daten
    )
    (tmp_path / "riff.pal").write_bytes(riff)
    with pytest.raises(pk.PixelkornFehler, match="300 Farben"):
        pk.palette_laden(tmp_path / "riff.pal")


@pytest.mark.parametrize("endung", pk.PALETTENFORMATE)
def test_palette_mit_257_farben_wird_nicht_gespeichert(tmp_path, endung):
    pfad = tmp_path / f"p{endung}"
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.palette_speichern(_farben(257), pfad)
    assert "257 Farben" in info.value.text("de") and "257 colours" in info.value.text("en")
    assert list(tmp_path.iterdir()) == []


def test_256_farben_plus_umriss_meldet_sich_beim_speichern(tmp_path):
    # 256 verschiedene Farben in der Mitte, ringsum durchsichtig: Raum für den Umriss.
    bild = np.zeros((20, 20, 4), np.uint8)
    bild[2:18, 2:18, 0] = np.arange(256).reshape(16, 16)
    bild[2:18, 2:18, 1] = 9
    bild[2:18, 2:18, 3] = 255
    e = pk.Einstellungen(ziel_breite=20, farben=256, umriss_farbe=(0, 255, 0))
    _, palette = pk.verarbeiten(bild, e)
    assert len(palette) == 257
    with pytest.raises(pk.PixelkornFehler, match="Farbzahl senken"):
        pk.palette_speichern(pk.Palette(palette), tmp_path / "p.gpl")
    assert list(tmp_path.iterdir()) == []


def test_palette_waechst_nach_der_groessenpruefung(tmp_path, monkeypatch):
    datei = tmp_path / "g.hex"
    datei.write_text("000000\n111111\n")
    monkeypatch.setattr(pk, "MAX_PALETTENDATEI", 10)
    echt = type(datei).stat
    monkeypatch.setattr(
        type(datei),
        "stat",
        lambda self, **k: SimpleNamespace(st_size=1) if self == datei else echt(self, **k),
    )
    with pytest.raises(pk.PixelkornFehler, match="zu groß \\(über 10 Bytes\\)"):
        pk.palette_laden(datei)

"""Systemformate (Etappe 8a): IFF/ILBM, PCX, Degas, MacPaint und --format.

Die Lesefunktionen hier sind unabhängig vom Kern nach den Spezifikationen geschrieben,
damit ein Fehler im Schreiber nicht im Leser wiederkehrt."""

import dataclasses
import io
import struct

import numpy as np
import pytest
from PIL import Image

import pixelkern as pk


def _modus(angabe):
    return pk.profil_finden(angabe)


def _vorlage(hoehe=120, breite=160, seed=1):
    rng = np.random.default_rng(seed)
    rgb = rng.integers(0, 256, (hoehe, breite, 3), dtype=np.uint8)
    y, x = np.mgrid[0:hoehe, 0:breite]
    rgb[: hoehe // 2] = np.stack([x * 255 // breite, y * 4 % 256, 255 - x * 255 // breite], -1)[
        : hoehe // 2
    ]
    return np.dstack([rgb, np.full((hoehe, breite, 1), 255, np.uint8)])


def _ergebnis(angabe, **werte):
    profil, modus = _modus(angabe)
    bild, palette = pk.verarbeiten(_vorlage(), pk.Einstellungen(modus=modus, **werte))
    return profil, modus, bild, palette


# --- Leser nach Spezifikation ------------------------------------------------


def _byterun1_lesen(daten, laenge, lage):
    """ByteRun1/PackBits: Liefert ``laenge`` Bytes ab ``lage`` und die neue Lage."""
    aus = bytearray()
    while len(aus) < laenge:
        n = struct.unpack("b", daten[lage : lage + 1])[0]
        lage += 1
        if n >= 0:
            aus += daten[lage : lage + n + 1]
            lage += n + 1
        elif n != -128:
            aus += daten[lage : lage + 1] * (1 - n)
            lage += 1
    assert len(aus) == laenge, "Lauf über das Zeilenende"
    return bytes(aus), lage


def _iff_lesen(daten):
    assert daten[:4] == b"FORM"
    assert struct.unpack(">I", daten[4:8])[0] == len(daten) - 8
    assert daten[8:12] == b"ILBM"
    chunks, lage = {}, 12
    while lage < len(daten):
        kennung = daten[lage : lage + 4]
        laenge = struct.unpack(">I", daten[lage + 4 : lage + 8])[0]
        chunks[kennung] = daten[lage + 8 : lage + 8 + laenge]
        lage += 8 + laenge + laenge % 2
    assert lage == len(daten)
    w, h, _x, _y, ebenen, maske, packung, _pad, _tr, xa, ya, pw, ph = struct.unpack(
        ">HHhhBBBBHBBhh", chunks[b"BMHD"]
    )
    assert (maske, packung) == (0, 1)
    pro_zeile = -(-w // 16) * 2
    werte = np.zeros((h, w), np.int64)
    lage = 0
    for y in range(h):
        for e in range(ebenen):
            zeile, lage = _byterun1_lesen(chunks[b"BODY"], pro_zeile, lage)
            bits = np.unpackbits(np.frombuffer(zeile, np.uint8))[:w]
            werte[y] |= bits.astype(np.int64) << e
    assert lage == len(chunks[b"BODY"])
    cmap = np.frombuffer(chunks[b"CMAP"], np.uint8).reshape(-1, 3)
    camg = struct.unpack(">I", chunks[b"CAMG"])[0]
    return {
        "werte": werte,
        "ebenen": ebenen,
        "cmap": cmap,
        "camg": camg,
        "aspekt": (xa, ya),
        "seite": (pw, ph),
    }


def _iff_farben(iff, modus):
    """Die angezeigten Farben nach Hardware Reference Manual (HAM6, EHB); HAM8 mit den
    Steuerbits ebenso in den obersten zwei Ebenen (Gegenprobe mit RECOIL)."""
    werte, cmap = iff["werte"], iff["cmap"]
    h, w = werte.shape
    if iff["camg"] & 0x800:
        bits = modus.bits[0]
        daten = iff["ebenen"] - 2
        unten = bits - daten
        stufen = pk._auf_stufen(cmap, bits)
        aus = np.zeros((h, w, 3), np.int64)
        for y in range(h):
            farbe = stufen[0].astype(np.int64).copy()
            for x in range(w):
                v = int(werte[y, x])
                steuer, wert = v >> daten, v & ((1 << daten) - 1)
                if steuer == 0:
                    farbe = stufen[wert].astype(np.int64).copy()
                else:
                    kanal = {1: 2, 2: 0, 3: 1}[steuer]
                    farbe[kanal] = (wert << unten) | (farbe[kanal] & ((1 << unten) - 1))
                aus[y, x] = farbe
        voll = np.asarray(pk._stufen(bits))
        return voll[aus].astype(np.uint8)
    if iff["camg"] & 0x80:
        halb = modus.ableitungen[0][cmap[:32]]
        return np.concatenate([cmap[:32], halb])[werte]
    return cmap[werte]


def _pcx_lesen(daten):
    kopf = daten[:128]
    assert kopf[:3] == bytes((10, 5, 1))
    tiefe = kopf[3]
    x0, y0, x1, y1 = struct.unpack("<HHHH", kopf[4:12])
    ebenen, pro_zeile, palinfo = kopf[65], *struct.unpack("<HH", kopf[66:70])
    assert palinfo == 1 and pro_zeile % 2 == 0
    w, h = x1 - x0 + 1, y1 - y0 + 1
    werte = np.zeros((h, w), np.int64)
    lage = 128
    for y in range(h):
        for e in range(ebenen):
            zeile = bytearray()
            while len(zeile) < pro_zeile:
                b = daten[lage]
                lage += 1
                if b >= 0xC0:
                    zeile += daten[lage : lage + 1] * (b & 0x3F)
                    lage += 1
                else:
                    zeile.append(b)
            assert len(zeile) == pro_zeile, "Lauf über das Zeilenende"
            bits = np.unpackbits(np.frombuffer(bytes(zeile), np.uint8))
            if tiefe == 8:
                werte[y] = np.frombuffer(bytes(zeile), np.uint8)[:w]
            elif tiefe == 2:
                paare = bits.reshape(-1, 2)
                werte[y] = (paare[:, 0] * 2 + paare[:, 1])[:w]
            else:
                werte[y] |= bits[:w].astype(np.int64) << e
    if tiefe == 8:
        assert daten[lage] == 0x0C and len(daten) == lage + 769
        palette = np.frombuffer(daten[lage + 1 :], np.uint8).reshape(256, 3)
    else:
        assert len(daten) == lage
        palette = np.frombuffer(kopf[16:64], np.uint8).reshape(16, 3)
    return werte, palette


def _degas_lesen(daten):
    assert len(daten) == pk.DEGAS_GROESSE
    aufloesung, *woerter = struct.unpack(">H16H", daten[:34])
    breite, hoehe, ebenen = {0: (320, 200, 4), 1: (640, 200, 2), 2: (640, 400, 1)}[aufloesung]
    roh = np.frombuffer(daten[34:], ">u2").reshape(hoehe, breite // 16, ebenen)
    werte = np.zeros((hoehe, breite), np.int64)
    for e in range(ebenen):
        bits = (roh[..., e, None] >> np.arange(15, -1, -1)) & 1
        werte |= bits.reshape(hoehe, breite).astype(np.int64) << e
    return aufloesung, woerter, werte


def _macpaint_lesen(daten):
    assert daten[:512] == bytes(512)
    zeilen, lage = [], 512
    for _ in range(720):
        zeile, lage = _byterun1_lesen(daten, 72, lage)
        zeilen.append(np.unpackbits(np.frombuffer(zeile, np.uint8)))
    assert lage == len(daten)
    return np.array(zeilen)


# --- Packverfahren -----------------------------------------------------------


def test_packbits_wie_im_beispiel_von_apple():
    # Apple Technical Note TN1023 (PackBits), Beispiel aus dem Text.
    roh = bytes.fromhex("AAAAAA80002AAAAAAAAA80002A22AAAAAAAAAAAAAAAAAAAA")
    assert pk._packbits(roh) == bytes.fromhex("FEAA0280002AFDAA0380002A22F7AA")


@pytest.mark.parametrize(
    "roh",
    [
        b"",
        b"\x01",
        b"\x05" * 300,
        bytes(range(256)) * 2,
        b"ab" * 100 + b"\0" * 129,
        *(b"\x09" * n for n in (2, 63, 64, 127, 128, 129)),
        bytes(range(127)) + b"\xc0" + bytes(range(129)),
    ],
)
def test_packbits_hin_und_zurueck(roh):
    gepackt = pk._packbits(roh)
    assert _byterun1_lesen(gepackt, len(roh), 0) == (roh, len(gepackt))


def test_packbits_laeufe_hoechstens_128():
    gepackt = pk._packbits(b"\x07" * 129)
    assert gepackt == bytes((0x81, 7, 0, 7))


def test_pcx_rle_zaehler_und_hohe_bytes():
    assert pk._pcx_rle(b"\x41") == b"\x41"
    assert pk._pcx_rle(b"\xc5") == b"\xc1\xc5"
    assert pk._pcx_rle(b"\x09" * 70) == b"\xff\x09\xc7\x09"


# --- Formatwahl --------------------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "kennung", "endung"),
    [
        ("amiga-ocs:7", "iff", ".iff"),
        ("amiga-aga:1", "iff", ".iff"),
        ("cga", "pcx", ".pcx"),
        ("tandy:3", "pcx", ".pcx"),
        ("ega:3", "pcx", ".pcx"),
        ("vga", "pcx", ".pcx"),
        ("hercules", "pcx", ".pcx"),
        ("atari-st", "degas", ".pi1"),
        ("atari-st:2", "degas", ".pi2"),
        ("atari-st-mono", "degas", ".pi3"),
        ("atari-ste", "degas", ".pi1"),
        ("mac", "macpaint", ".mac"),
    ],
)
def test_systemformate_je_profil(angabe, kennung, endung):
    profil, modus = _modus(angabe)
    (format_,) = pk.systemformate(profil, modus)
    assert (format_.kennung, format_.endung) == (kennung, endung)
    assert pk.systemformat_finden(profil, modus, endung) is not None
    assert pk.systemformat_finden(profil, modus, kennung.upper()).kennung == kennung


@pytest.mark.parametrize("angabe", ["lynx", "tms9918a:2", "pc-98", "atari-2600", "neo-geo"])
def test_ohne_systemformat(angabe):
    profil, modus = _modus(angabe)
    assert pk.systemformate(profil, modus) == ()
    with pytest.raises(pk.PixelkornFehler, match="kein Systemformat"):
        pk.systemformat_finden(profil, modus, "iff")


def test_ohne_profil_kein_format():
    assert pk.systemformate(None, None) == ()


def test_falsches_format_nennt_die_moeglichen():
    profil, modus = _modus("amiga-ocs")
    with pytest.raises(pk.PixelkornFehler, match="möglich: iff"):
        pk.systemformat_finden(profil, modus, "pcx")


def test_profil_zum_modus():
    profil, modus = _modus("ega:3")
    assert pk.profil_zum_modus(modus) is profil
    kopie = pk.Modus(**{**modus.__dict__})
    assert pk.profil_zum_modus(kopie) is None
    assert pk.profil_zum_modus(None) is None


# --- IFF/ILBM ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "camg", "ebenen"),
    [
        ("amiga-ocs:1", 0, 5),
        ("amiga-ocs:3", 0x8000, 4),
        ("amiga-ocs:5", 0x80, 6),
        ("amiga-ocs:7", 0x800, 6),
        ("amiga-aga:1", 0, 8),
        ("amiga-aga:3", 0x8000, 8),
        ("amiga-aga:5", 0x8020, 8),
        ("amiga-aga:7", 0x800, 8),
        ("amiga-aga:11", 0x8820, 8),
    ],
)
def test_iff_zeigt_genau_das_ergebnis(angabe, camg, ebenen):
    _profil, modus, bild, palette = _ergebnis(angabe)
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, palette, modus))
    assert iff["camg"] == camg
    assert iff["ebenen"] == ebenen
    assert iff["aspekt"] == modus.pixelform
    assert iff["seite"] == (modus.breite, modus.hoehe)
    np.testing.assert_array_equal(_iff_farben(iff, modus), bild[..., :3])


def test_iff_cmap_nach_nibble_verdopplung():
    _profil, modus, bild, palette = _ergebnis("amiga-ocs:1")
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, palette, modus))
    assert len(iff["cmap"]) == 32
    assert ((iff["cmap"] >> 4) == (iff["cmap"] & 15)).all()


def test_iff_ehb_grundfarben_hoechstens_32():
    _profil, modus = _modus("amiga-ocs:5")
    stufen = pk._stufen(4)
    farben = np.array([[r, g, b] for r in stufen for g in stufen[::5] for b in stufen[::5]])
    bild = np.dstack([farben[None, :, :].astype(np.uint8), np.full((1, len(farben), 1), 255)])
    bild = bild.astype(np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="Grundfarben"):
        pk.systemformat_daten("iff", bild, farben, modus)


def test_iff_ehb_halbe_farbe_ohne_eigene_grundfarbe():
    _profil, modus = _modus("amiga-ocs:5")
    hell = np.array([255, 136, 68], np.uint8)
    halb = modus.ableitungen[0][hell]
    bild = np.array([[[*hell, 255], [*halb, 255]]], np.uint8)
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, np.array([hell, halb]), modus))
    assert iff["werte"].tolist() == [[0, 32]]


def test_iff_meldet_ham_verstoss():
    _profil, modus = _modus("amiga-ocs:7")
    grund = np.array([[0, 0, 0]], np.uint8)
    bild = np.array([[[0, 0, 0, 255], [255, 255, 0, 255]]], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match=r"HAM-Regel bei \(1, 0\)"):
        pk.systemformat_daten("iff", bild, grund, modus)


def test_iff_ham_ohne_aenderung_setzt_blau_neu():
    _profil, modus = _modus("amiga-ocs:7")
    grund = np.array([[0, 0, 0]], np.uint8)
    blau = [0, 0, 17, 255]
    bild = np.array([[[0, 0, 0, 255], blau, blau]], np.uint8)
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, grund, modus))
    # Steuerbits 01 (Blau) in Ebene 4/5, Wert 1 in Ebene 0-3.
    assert iff["werte"].tolist() == [[0, 0x11, 0x11]]


@pytest.mark.parametrize("angabe", ["amiga-ocs:7", "amiga-aga:7"])
def test_iff_ham_durchsichtig_zeigt_gehaltene_farbe(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    bild = bild.copy()
    # Nur dort, wo rechts eine Grundfarbe folgt; sonst hinge der Nachbar von der Farbe ab.
    grund = (bild[..., None, :3] == palette[None, None]).all(-1).any(-1)
    durch = np.zeros(bild.shape[:2], bool)
    durch[:, :-1] = grund[:, 1:]
    durch[1::2] = False
    assert durch.sum() > 20 and durch[:, 0].any()
    bild[durch] = [255, 1, 77, 0]  # Farbe außerhalb der Stufen und der HAM-Regel
    hinweise = []
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, palette, modus, hinweise))
    farben = _iff_farben(iff, modus)
    np.testing.assert_array_equal(farben[~durch], bild[..., :3][~durch])
    # Am Zeilenanfang die Grundfarbe 0, sonst die Farbe links daneben.
    links = np.concatenate(
        [np.repeat(farben[:1, :1] * 0 + palette[0], len(farben), 0), farben[:, :-1]], 1
    )
    np.testing.assert_array_equal(farben[durch], links[durch])
    assert hinweise == [pk.HINWEIS_FORMAT_DURCHSICHTIG_HAM]


def test_iff_ham8_bytes_von_hand():
    # Steuerbits in Ebene 6 und 7 (01 Blau), die oberen 6 Bit Blau in Ebene 0-5.
    _profil, modus = _modus("amiga-aga:7")
    grund = np.zeros((64, 3), np.uint8)
    bild = np.array([[[0, 0, 0, 255], [0, 0, 4, 255]]], np.uint8)
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, grund, modus))
    assert iff["werte"].tolist() == [[0, 0x41]]
    assert len(iff["cmap"]) == 64


@pytest.mark.parametrize(("angabe", "laenge"), [("amiga-ocs:7", 16), ("amiga-ocs:5", 32)])
def test_iff_cmap_laenge(angabe, laenge):
    _profil, modus, bild, palette = _ergebnis(angabe)
    assert len(_iff_lesen(pk.systemformat_daten("iff", bild, palette, modus))["cmap"]) == laenge


@pytest.mark.parametrize(
    ("anzahl", "ebenen"),
    [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (17, 5), (33, 6), (129, 8), (256, 8)],
)
def test_iff_ebenen_nach_farbzahl(anzahl, ebenen):
    _profil, modus = _modus("amiga-aga:1")
    palette = np.stack([np.arange(anzahl), np.zeros(anzahl), np.zeros(anzahl)], 1).astype(np.uint8)
    bild = np.dstack([palette[None], np.full((1, anzahl, 1), 255, np.uint8)]).astype(np.uint8)
    iff = _iff_lesen(pk.systemformat_daten("iff", bild, palette, modus))
    assert iff["ebenen"] == ebenen
    assert len(iff["cmap"]) == 1 << ebenen
    assert iff["werte"].tolist() == [list(range(anzahl))]


def test_iff_mehr_als_256_farben():
    _profil, modus = _modus("amiga-aga:1")
    palette = np.zeros((257, 3), np.uint8)
    bild = np.zeros((1, 1, 4), np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="1 bis 256"):
        pk.systemformat_daten("iff", bild, palette, modus)


def test_iff_ungerade_blocklaenge_wird_aufgefuellt():
    _profil, modus = _modus("amiga-ocs:1")
    bild = np.array([[[255, 255, 255, 255]]], np.uint8)
    palette = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    daten = pk.systemformat_daten("iff", bild, palette, modus)
    lage = daten.index(b"BODY")
    # Zeile 0x80 0x00 wörtlich: 01 80 00, dann ein Füllbyte.
    assert struct.unpack(">I", daten[lage + 4 : lage + 8])[0] == 3
    assert daten[lage + 8 :] == bytes((1, 0x80, 0, 0))
    assert len(daten) % 2 == 0
    _iff_lesen(daten)


def test_iff_falsche_modi():
    _profil, mac = _modus("mac")
    bild = np.array([[[0, 0, 0, 255]]], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="gleicher Tiefe"):
        pk.ilbm_daten(bild, np.zeros((1, 3), np.uint8), mac)
    _profil, ocs = _modus("amiga-ocs:1")
    with pytest.raises(pk.PixelkornFehler, match="gleicher Tiefe"):
        pk.ilbm_daten(bild, np.zeros((1, 3), np.uint8), dataclasses.replace(ocs, bits=(4, 4, 3)))
    _profil, ehb = _modus("amiga-ocs:5")
    with pytest.raises(pk.PixelkornFehler, match="Extra Half-Brite gibt es nur"):
        pk.ilbm_daten(bild, np.zeros((1, 3), np.uint8), dataclasses.replace(ehb, bits=(8, 8, 8)))


def test_stufenwerte_woertlich():
    _profil, ocs = _modus("amiga-ocs:1")
    bild = np.array([[[136, 0, 255, 255]]], np.uint8)
    cmap = _iff_lesen(pk.systemformat_daten("iff", bild, bild[0, :, :3], ocs))["cmap"]
    assert cmap[0].tolist() == [0x88, 0x00, 0xFF]
    _profil, ehb = _modus("amiga-ocs:5")
    assert ehb.ableitungen[0][np.array([255, 136, 68])].tolist() == [119, 68, 34]
    _profil, vga = _modus("vga:1")
    weiss = np.array([[[255, 255, 255, 255]]], np.uint8)
    _werte, pal = _pcx_lesen(pk.systemformat_daten("pcx", weiss, weiss[0, :, :3], vga))
    assert pal[0].tolist() == [255, 255, 255]
    assert pk._st_farbwort(np.array([255, 255, 255], np.uint8), 3) == 0x777


def _randbild(farben, hoehe, breite, seed=5):
    rng = np.random.default_rng(seed)
    nummern = rng.integers(0, len(farben), (hoehe, breite))
    rgb = np.asarray(farben, np.uint8)[nummern]
    return np.dstack([rgb, np.full((hoehe, breite, 1), 255, np.uint8)])


def _randpalette(modus):
    if modus.palette is not None:
        return modus.palette
    stufen = np.asarray(pk._stufen(modus.bits[0]))
    zahl = 16 if modus.ham or modus.farbzahl > 16 else modus.farbzahl
    return np.stack(
        [
            stufen[np.arange(zahl) % len(stufen)],
            stufen[::-1][np.arange(zahl) % len(stufen)],
            stufen[(np.arange(zahl) * 3) % len(stufen)],
        ],
        1,
    ).astype(np.uint8)


@pytest.mark.parametrize("breite", [1, 5, 9, 17, 33])
@pytest.mark.parametrize(
    ("angabe", "kennung"),
    [
        ("hercules", "pcx"),
        ("cga:1", "pcx"),
        ("ega:1", "pcx"),
        ("vga:1", "pcx"),
        ("amiga-ocs:1", "iff"),
        ("amiga-ocs:7", "iff"),
        ("atari-st", "degas"),
        ("mac", "macpaint"),
    ],
)
def test_randbreiten(angabe, kennung, breite):
    _profil, modus = _modus(angabe)
    palette = _randpalette(modus)
    if kennung == "macpaint":
        palette = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    palette = np.unique(palette, axis=0)
    bild = _randbild(palette, 3, breite)
    daten = pk.systemformat_daten(kennung, bild, palette, modus)
    if kennung == "pcx":
        werte, pcx_palette = _pcx_lesen(daten)
        np.testing.assert_array_equal(pcx_palette[werte], bild[..., :3])
        if modus.farbzahl != 4:
            gelesen = np.asarray(Image.open(io.BytesIO(daten)).convert("RGB"))
            np.testing.assert_array_equal(gelesen, bild[..., :3])
    elif kennung == "iff":
        np.testing.assert_array_equal(_iff_farben(_iff_lesen(daten), modus), bild[..., :3])
    elif kennung == "degas":
        _a, woerter, werte = _degas_lesen(daten)
        farben = np.asarray(pk._stufen(3))[
            np.array([[(w >> 8) & 7, (w >> 4) & 7, w & 7] for w in woerter])
        ]
        np.testing.assert_array_equal(farben[werte[:3, :breite]], bild[..., :3])
    else:
        punkte = _macpaint_lesen(daten)
        np.testing.assert_array_equal(punkte[:3, :breite] == 1, (bild[..., :3] == 0).all(-1))


@pytest.mark.parametrize(
    ("angabe", "kennung"),
    [
        ("amiga-ocs:1", "iff"),
        ("amiga-ocs:5", "iff"),
        ("ega", "pcx"),
        ("atari-st", "degas"),
        ("mac", "macpaint"),
    ],
)
def test_ganz_durchsichtig(angabe, kennung):
    _profil, modus = _modus(angabe)
    bild = np.zeros((2, 3, 4), np.uint8)
    hinweise = []
    pk.systemformat_daten(kennung, bild, _randpalette(modus)[:2], modus, hinweise)
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG in hinweise


def test_halbdurchsichtig_wird_deckend_mit_hinweis():
    _profil, modus = _modus("ega")
    bild = np.array([[[*modus.palette[3], 128]]], np.uint8)
    hinweise = []
    werte, _ = _pcx_lesen(pk.systemformat_daten("pcx", bild, modus.palette, modus, hinweise))
    assert werte.tolist() == [[3]]
    assert hinweise == [pk.HINWEIS_FORMAT_DURCHSICHTIG]


# --- PCX ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "angabe",
    ["cga:1", "cga:7", "tandy:1", "tandy:3", "ega:1", "ega:3", "vga:1", "vga:2", "hercules"],
)
def test_pcx_zeigt_genau_das_ergebnis(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    daten = pk.systemformat_daten("pcx", bild, palette, modus)
    werte, pcx_palette = _pcx_lesen(daten)
    np.testing.assert_array_equal(pcx_palette[werte], bild[..., :3])
    if modus.palette is not None:
        np.testing.assert_array_equal(pcx_palette[: len(modus.palette)], modus.palette)


@pytest.mark.parametrize("angabe", ["cga:7", "ega:3", "vga:1", "vga:2", "hercules"])
def test_pcx_liest_pillow(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    daten = pk.systemformat_daten("pcx", bild, palette, modus)
    gelesen = np.asarray(Image.open(io.BytesIO(daten)).convert("RGB"))
    np.testing.assert_array_equal(gelesen, bild[..., :3])


def test_pcx_vga_palette_ergibt_die_6_bit_stufen():
    _profil, modus, bild, palette = _ergebnis("vga:1")
    _werte, pcx_palette = _pcx_lesen(pk.systemformat_daten("pcx", bild, palette, modus))
    stufen = np.asarray(pk._stufen(6))
    assert (stufen[pcx_palette[: len(palette)] // 4] == pcx_palette[: len(palette)]).all()


def test_pcx_ungerade_breite():
    _profil, modus = _modus("vga:1")
    palette = np.array([[0, 0, 0], [255, 255, 255]] + [[i, i, i] for i in range(4, 200, 4)])
    bild = np.zeros((3, 5, 4), np.uint8)
    bild[..., 3] = 255
    bild[1, 2, :3] = 255
    werte, _ = _pcx_lesen(pk.systemformat_daten("pcx", bild, palette.astype(np.uint8), modus))
    assert werte.shape == (3, 5) and werte[1, 2] == 1 and werte.sum() == 1


def test_fremde_farbe_wird_gemeldet():
    _profil, modus = _modus("cga:1")
    bild = np.array([[[1, 2, 3, 255]]], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match=r"\(0, 0\) fehlt"):
        pk.systemformat_daten("pcx", bild, modus.palette, modus)


def test_durchsichtig_wird_farbe_0_mit_hinweis():
    _profil, modus, bild, palette = _ergebnis("ega:3")
    bild = bild.copy()
    bild[0, 0] = [9, 9, 9, 0]
    hinweise = []
    werte, _ = _pcx_lesen(pk.systemformat_daten("pcx", bild, palette, modus, hinweise))
    assert werte[0, 0] == 0
    assert hinweise == [pk.HINWEIS_FORMAT_DURCHSICHTIG]


# --- Degas -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "aufloesung"),
    [("atari-st", 0), ("atari-st:2", 1), ("atari-st-mono", 2), ("atari-ste", 0)],
)
def test_degas_zeigt_das_ergebnis_oben_links(angabe, aufloesung):
    _profil, modus, bild, palette = _ergebnis(angabe)
    hinweise = []
    daten = pk.systemformat_daten("degas", bild, palette, modus, hinweise)
    gelesen_aufl, woerter, werte = _degas_lesen(daten)
    assert gelesen_aufl == aufloesung
    h, w = bild.shape[:2]
    assert hinweise == [pk.HINWEIS_FORMAT_KLEINER]
    assert not werte[h:].any() and not werte[:, w:].any()
    if aufloesung == 2:
        assert woerter[:2] == [0x777, 0]
        schwarz = (bild[..., :3] == 0).all(-1)
        np.testing.assert_array_equal(werte[:h, :w] == 1, schwarz)
        return
    bits = modus.bits[0]
    farben = []
    for wort in woerter:
        kanal = np.array([(wort >> 8) & 15, (wort >> 4) & 15, wort & 15])
        if bits == 4:
            kanal = ((kanal & 7) << 1) | (kanal >> 3)
        farben.append(np.asarray(pk._stufen(bits))[kanal])
    np.testing.assert_array_equal(np.array(farben)[werte[:h, :w]], bild[..., :3])


def test_degas_ste_bit_reihenfolge():
    # STE: Bit 3 des Nibbles ist das neue niedrigste Bit (0321).
    assert pk._st_farbwort(np.array([17, 0, 255], np.uint8), 4) == 0x80F
    assert pk._st_farbwort(np.array([255, 0, 146], np.uint8), 3) == 0x704


def test_degas_zu_gross_ist_fehler():
    _profil, modus = _modus("atari-st")
    bild = np.zeros((201, 10, 4), np.uint8)
    bild[..., 3] = 255
    with pytest.raises(pk.PixelkornFehler, match="größer als der Bildschirm"):
        pk.systemformat_daten("degas", bild, np.zeros((1, 3), np.uint8), modus)


def test_degas_volle_groesse_ohne_hinweis():
    _profil, modus = _modus("atari-st:2")
    bild = np.zeros((200, 640, 4), np.uint8)
    bild[..., 3] = 255
    hinweise = []
    pk.systemformat_daten("degas", bild, np.zeros((1, 3), np.uint8), modus, hinweise)
    assert hinweise == []


# --- MacPaint ----------------------------------------------------------------


def test_macpaint_schwarz_ist_gesetzt():
    _profil, modus, bild, palette = _ergebnis("mac")
    daten = pk.systemformat_daten("macpaint", bild, palette, modus)
    assert len(daten) <= 512 + 720 * 73
    punkte = _macpaint_lesen(daten)
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(punkte[:h, :w] == 1, (bild[..., :3] == 0).all(-1))
    assert not punkte[h:].any() and not punkte[:, w:].any()


# --- Speichern und Kommandozeile ----------------------------------------------


def test_speichern_schreibt_die_daten(tmp_path):
    _profil, modus, bild, palette = _ergebnis("ega:3")
    ziel = tmp_path / "b.pcx"
    pk.systemformat_speichern("pcx", bild, palette, modus, ziel)
    assert ziel.read_bytes() == pk.systemformat_daten("pcx", bild, palette, modus)


def test_unbekanntes_format():
    _profil, modus, bild, palette = _ergebnis("ega:3")
    with pytest.raises(pk.PixelkornFehler, match="Unbekanntes"):
        pk.systemformat_daten("gif", bild, palette, modus)


@pytest.fixture
def vorlage(tmp_path):
    pfad = tmp_path / "v.png"
    Image.fromarray(_vorlage(200, 320)).save(pfad)
    return pfad


def test_cli_format_iff(vorlage, capsys):
    assert pk.main([str(vorlage), "--profil", "amiga-ocs:7", "--format", "iff"]) == 0
    ziel = vorlage.with_name("v_pixelkorn.iff")
    assert ziel.read_bytes()[:4] == b"FORM"
    assert "v_pixelkorn.iff" in capsys.readouterr().out


def test_cli_endung_waehlt_das_format(vorlage, tmp_path, capsys):
    ziel = tmp_path / "bild.pi1"
    assert pk.main([str(vorlage), "--profil", "atari-st", "-o", str(ziel)]) == 0
    assert len(ziel.read_bytes()) == pk.DEGAS_GROESSE
    assert "oben links" in capsys.readouterr().err


def test_cli_format_png_bleibt_png(vorlage, tmp_path):
    ziel = tmp_path / "bild.png"
    assert pk.main([str(vorlage), "--profil", "ega", "--format", "png", "-o", str(ziel)]) == 0
    assert ziel.read_bytes()[:4] == b"\x89PNG"


def test_cli_format_ohne_profil(vorlage, capsys):
    assert pk.main([str(vorlage), "--breite", "40", "--format", "pcx"]) == 1
    assert "kein Systemformat" in capsys.readouterr().err


def test_cli_format_passt_nicht(vorlage, capsys):
    assert pk.main([str(vorlage), "--profil", "atari-st", "--format", "pcx"]) == 1
    assert "möglich: degas" in capsys.readouterr().err


@pytest.mark.parametrize(
    "zusatz",
    [
        ["--crt"],
        ["--indiziert"],
        ["--bildschirm"],
        ["--skalieren", "2"],
        ["--sheet", "s.png", "--nur-sheet"],
    ],
)
def test_cli_format_schliesst_aus(vorlage, zusatz, capsys):
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--profil", "ega", "--format", "pcx", *zusatz])
    assert "Systemformat" in capsys.readouterr().err


@pytest.mark.parametrize(
    "zusatz", [["--crt"], ["--indiziert"], ["--bildschirm"], ["--skalieren", "2"]]
)
def test_cli_endung_schliesst_aus(vorlage, tmp_path, zusatz, capsys):
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--profil", "ega", "-o", str(tmp_path / "x.pcx"), *zusatz])
    assert "Systemformat" in capsys.readouterr().err


def test_cli_format_skalieren_1_erlaubt(vorlage):
    assert pk.main([str(vorlage), "--profil", "ega", "--format", "pcx", "--skalieren", "1"]) == 0


@pytest.mark.parametrize("packen", [pk._pcx_rle])
@pytest.mark.parametrize("n", [62, 63, 64, 126, 127, 128])
def test_pcx_rle_laufgrenzen(packen, n):
    gepackt = packen(b"\xc3" * n)
    zeile, lage = bytearray(), 0
    while lage < len(gepackt):
        assert gepackt[lage] >= 0xC1
        zeile += gepackt[lage + 1 : lage + 2] * (gepackt[lage] & 0x3F)
        lage += 2
    assert bytes(zeile) == b"\xc3" * n


def test_degas_zu_viele_farben():
    _profil, modus = _modus("atari-st:2")
    palette = np.array([[0, 0, 0], [36, 0, 0], [73, 0, 0], [109, 0, 0], [146, 0, 0]], np.uint8)
    bild = np.dstack([palette[None], np.full((1, 5, 1), 255, np.uint8)]).astype(np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="höchstens 4 Farben"):
        pk.systemformat_daten("degas", bild, palette, modus)


@pytest.mark.parametrize(("angabe", "kennung"), [("atari-st-mono", "degas"), ("mac", "macpaint")])
def test_schwarzweiss_mit_grau(angabe, kennung):
    _profil, modus = _modus(angabe)
    bild = np.array([[[128, 128, 128, 255]]], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="fehlt in der Palette"):
        pk.systemformat_daten(kennung, bild, bild[0, :, :3], modus)


def test_macpaint_zu_gross_und_voll():
    _profil, modus = _modus("mac")
    gross = np.zeros((721, 8, 4), np.uint8)
    gross[..., 3] = 255
    with pytest.raises(pk.PixelkornFehler, match="größer als der Bildschirm"):
        pk.systemformat_daten("macpaint", gross, np.zeros((1, 3), np.uint8), modus)
    voll = np.zeros((720, 576, 4), np.uint8)
    voll[..., 3] = 255
    hinweise = []
    daten = pk.systemformat_daten("macpaint", voll, np.zeros((1, 3), np.uint8), modus, hinweise)
    assert hinweise == [] and _macpaint_lesen(daten).all()
    klein = voll[:10, :10]
    pk.systemformat_daten("macpaint", klein, np.zeros((1, 3), np.uint8), modus, hinweise)
    assert hinweise == [pk.HINWEIS_FORMAT_KLEINER]


def test_degas_durchsichtig_und_kleiner_beide_hinweise():
    _profil, modus, bild, palette = _ergebnis("atari-st")
    bild = bild.copy()
    bild[0, 0, 3] = 0
    hinweise = []
    pk.systemformat_daten("degas", bild, palette, modus, hinweise)
    assert hinweise == [pk.HINWEIS_FORMAT_DURCHSICHTIG, pk.HINWEIS_FORMAT_KLEINER]


def test_cli_schreibt_das_unvergroesserte_ergebnis(vorlage, tmp_path):
    ziel = tmp_path / "b.iff"
    assert pk.main([str(vorlage), "--profil", "amiga-ocs:7", "-o", str(ziel)]) == 0
    _profil, modus = _modus("amiga-ocs:7")
    bild, palette = pk.verarbeiten(pk.bild_laden(vorlage), pk.Einstellungen(modus=modus))
    assert ziel.read_bytes() == pk.systemformat_daten("iff", bild, palette, modus)
    np.testing.assert_array_equal(_iff_farben(_iff_lesen(ziel.read_bytes()), modus), bild[..., :3])


def test_cli_endung_gross_geschrieben(vorlage, tmp_path):
    ziel = tmp_path / "BILD.PI1"
    assert pk.main([str(vorlage), "--profil", "atari-st", "-o", str(ziel)]) == 0
    assert len(next(tmp_path.glob("BILD.*")).read_bytes()) == pk.DEGAS_GROESSE


def test_cli_falsche_degas_endung_nennt_die_richtige(vorlage, tmp_path, capsys):
    assert pk.main([str(vorlage), "--profil", "atari-st", "-o", str(tmp_path / "x.pi2")]) == 1
    assert "degas (.pi1)" in capsys.readouterr().err


def test_cli_hinweis_bei_anderer_endung(vorlage, tmp_path, capsys):
    assert (
        pk.main([str(vorlage), "--profil", "ega", "--format", "pcx", "-o", str(tmp_path / "b.png")])
        == 0
    )
    assert (tmp_path / "b.pcx").exists() and not (tmp_path / "b.png").exists()
    assert "Endung .pcx" in capsys.readouterr().err


def test_cli_hinweis_bei_png_unter_systemendung(vorlage, tmp_path, capsys):
    ziel = tmp_path / "b.iff"
    assert pk.main([str(vorlage), "--profil", "amiga-ocs", "--format", "png", "-o", str(ziel)]) == 0
    assert ziel.read_bytes()[:4] == b"\x89PNG"
    assert "speichert ein PNG" in capsys.readouterr().err


def test_cli_voreinstellung_mit_vergroesserung(vorlage, tmp_path, capsys):
    vor = tmp_path / "vor.json"
    werte = dict(pk.WERTE_VORGABEN, profil="ega", profil_modus=3, raster_modus="einpassen")
    werte.update(skalieren="3", indiziert=True)
    pk.voreinstellung_speichern(pk.Voreinstellung("Test", werte), vor)
    ziel = tmp_path / "b.pcx"
    assert pk.main([str(vorlage), "--voreinstellung", str(vor), "-o", str(ziel)]) == 0
    assert "speichert 1 : 1" in capsys.readouterr().err
    werte_pcx, _ = _pcx_lesen(ziel.read_bytes())
    assert werte_pcx.shape[1] <= 640

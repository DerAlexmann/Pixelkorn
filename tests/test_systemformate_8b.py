"""Systemformate aus Etappe 8b: C64, MSX, Apple II, Amstrad CPC, BBC Micro.

Die Leser hier folgen den Belegen (Programmer's Reference Guide, TMS9918A Data Manual,
Apple II Reference Manual, cpcwiki/Pasmo, BBC-Speicherbelegung), nicht dem Schreiber;
jedes Format wurde zusätzlich mit RECOIL gegengeprüft.
"""

import dataclasses
import struct
import threading

import numpy as np
import pytest
from PIL import Image

import pixelkern as pk


def _modus(angabe):
    return pk.profil_finden(angabe)


def _deckend(rgb):
    return np.dstack([rgb, np.full(rgb.shape[:2] + (1,), 255, np.uint8)]).astype(np.uint8)


def _zufall(farben, hoehe, breite, seed=3):
    rng = np.random.default_rng(seed)
    return _deckend(np.asarray(farben, np.uint8)[rng.integers(0, len(farben), (hoehe, breite))])


def _vorlage(hoehe, breite, seed=1):
    rng = np.random.default_rng(seed)
    rgb = rng.integers(0, 256, (hoehe, breite, 3), dtype=np.uint8)
    y, x = np.mgrid[0:hoehe, 0:breite]
    rgb[: hoehe // 2] = np.stack([x * 255 // breite, y * 4 % 256, 255 - x * 255 // breite], -1)[
        : hoehe // 2
    ]
    return _deckend(rgb)


def _ergebnis(angabe, vorlage=None):
    profil, modus = _modus(angabe)
    if vorlage is None:
        vorlage = _vorlage(modus.hoehe, modus.breite)
    bild, palette = pk.verarbeiten(vorlage, pk.Einstellungen(modus=modus))
    return profil, modus, bild, palette


def _bit(wert, stelle):
    return (wert >> stelle) & 1


# --- Leser nach den Belegen ---------------------------------------------------------


def _koala_lesen(daten):
    assert len(daten) == 10003 and daten[:2] == b"\x00\x60"
    bitmap, bildschirm, farb_ram = daten[2:8002], daten[8002:9002], daten[9002:10002]
    hintergrund = daten[10002]
    nummern = np.zeros((200, 160), np.int64)
    for y in range(200):
        for x in range(160):
            zelle = (y // 8) * 40 + x // 4
            code = (bitmap[zelle * 8 + y % 8] >> (6 - 2 * (x % 4))) & 3
            nummern[y, x] = (
                hintergrund,
                bildschirm[zelle] >> 4,
                bildschirm[zelle] & 15,
                farb_ram[zelle] & 15,
            )[code]
    return nummern


def _artstudio_lesen(daten):
    assert len(daten) == 9002 and daten[:2] == b"\x00\x20"
    bitmap, bildschirm = daten[2:8002], daten[8002:9002]
    nummern = np.zeros((200, 320), np.int64)
    for y in range(200):
        for x in range(320):
            zelle = (y // 8) * 40 + x // 8
            gesetzt = _bit(bitmap[zelle * 8 + y % 8], 7 - x % 8)
            nummern[y, x] = bildschirm[zelle] >> 4 if gesetzt else bildschirm[zelle] & 15
    return nummern


def _bsave_lesen(daten):
    assert len(daten) == 7 + 0x4000
    assert struct.unpack("<BHHH", daten[:7]) == (0xFE, 0, 0x3FFF, 0)
    return daten[7:]


def _sc2_lesen(daten):
    vram = _bsave_lesen(daten)
    nummern = np.zeros((192, 256), np.int64)
    for y in range(192):
        for x in range(256):
            name = vram[0x1800 + (y // 8) * 32 + x // 8]
            stelle = (y // 64) * 0x800 + name * 8 + y % 8
            farbe = vram[0x2000 + stelle]
            gesetzt = _bit(vram[stelle], 7 - x % 8)
            nummern[y, x] = farbe >> 4 if gesetzt else farbe & 15
    return nummern


def _sc3_lesen(daten):
    vram = _bsave_lesen(daten)
    bloecke = np.zeros((48, 64), np.int64)
    for by in range(48):
        for bx in range(64):
            r, c = by // 2, bx // 2
            name = vram[0x800 + r * 32 + c]
            wert = vram[name * 8 + (r % 4) * 2 + by % 2]
            bloecke[by, bx] = wert >> 4 if bx % 2 == 0 else wert & 15
    return bloecke


def _hgr_lesen(seite):
    assert len(seite) == 8192
    werte = np.zeros((192, 40), np.int64)
    for y in range(192):
        start = (y % 8) * 0x400 + ((y // 8) % 8) * 0x80 + (y // 64) * 0x28
        werte[y] = list(seite[start : start + 40])
    return pk.apple_farben()[pk.apple_anzeige(werte)]


def _amsdos_pruefen(datei, laenge, laden):
    kopf = datei[:128]
    assert len(datei) == 128 + laenge
    assert kopf[18] == 2
    assert struct.unpack("<HH", kopf[19:23]) == (laenge, laden)
    assert struct.unpack("<H", kopf[24:26])[0] == laenge
    assert int.from_bytes(kopf[64:67], "little") == laenge
    assert struct.unpack("<H", kopf[67:69])[0] == sum(kopf[:67])
    return datei[128:]


def _cpc_lesen(scr, pal):
    speicher = _amsdos_pruefen(scr, 0x4000, 0xC000)
    palette = _amsdos_pruefen(pal, 239, 0x8809)
    modus = palette[0]
    hardware = [palette[3 + 12 * i] for i in range(16)]
    assert all(0x40 <= h <= 0x5F for h in hardware)
    breite = (160, 320, 640)[modus]
    je_byte = (2, 4, 8)[modus]
    stifte = np.zeros((200, breite), np.int64)
    for y in range(200):
        zeile = speicher[(y % 8) * 0x800 + (y // 8) * 80 :][:80]
        for x in range(breite):
            b, n = zeile[x // je_byte], x % je_byte
            if modus == 0:
                stift = (
                    _bit(b, 7 - n) | _bit(b, 3 - n) << 1 | _bit(b, 5 - n) << 2 | _bit(b, 1 - n) << 3
                )
            elif modus == 1:
                stift = _bit(b, 7 - n) | _bit(b, 3 - n) << 1
            else:
                stift = _bit(b, 7 - n)
            stifte[y, x] = stift
    return modus, [h & 0x1F for h in hardware], stifte


def _bbc_lesen(daten, modus):
    assert len(daten) == 20480
    breite = (640, 320, 160)[modus]
    je_byte = (8, 4, 2)[modus]
    logisch = np.zeros((256, breite), np.int64)
    for y in range(256):
        for x in range(breite):
            b, n = daten[(y // 8) * 640 + (x // je_byte) * 8 + y % 8], x % je_byte
            if modus == 0:
                logisch[y, x] = _bit(b, 7 - n)
            elif modus == 1:
                logisch[y, x] = _bit(b, 7 - n) << 1 | _bit(b, 3 - n)
            else:
                logisch[y, x] = sum(_bit(b, 2 * k + 1 - n) << k for k in range(4))
    return logisch


def _farbindex(bild, farben):
    gleich = (bild[..., None, :3] == np.asarray(farben)[None, None]).all(-1)
    assert gleich.any(-1)[bild[..., 3] > 0].all()
    return gleich.argmax(-1)


# CPC-Hardware-Farben (Gate Array) mit Stufe je Kanal (Rot, Grün, Blau), als Stichprobe
# unabhängig von der Tabelle im Kern.
# Hardware-Farbnummern des Gate Array je Stufe (Rot, Grün, Blau), ausgeschrieben nach
# der Farbtabelle im cpcwiki („CPC Palette“), unabhängig von der Tabelle im Kern.
_CPC_TABELLE = {
    (0, 0, 0): 20, (0, 0, 1): 4, (0, 0, 2): 21, (1, 0, 0): 28, (1, 0, 1): 24,
    (1, 0, 2): 29, (2, 0, 0): 12, (2, 0, 1): 5, (2, 0, 2): 13, (0, 1, 0): 22,
    (0, 1, 1): 6, (0, 1, 2): 23, (1, 1, 0): 30, (1, 1, 1): 0, (1, 1, 2): 31,
    (2, 1, 0): 14, (2, 1, 1): 7, (2, 1, 2): 15, (0, 2, 0): 18, (0, 2, 1): 2,
    (0, 2, 2): 19, (1, 2, 0): 26, (1, 2, 1): 25, (1, 2, 2): 27, (2, 2, 0): 10,
    (2, 2, 1): 3, (2, 2, 2): 11,
}  # fmt: skip
_STUFE = (0, 128, 255)


# --- Zuordnung zu Profilen und Modi ---------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "erwartet"),
    [
        ("c64:1", [("artstudio", ".art")]),
        ("c64:2", [("koala", ".koa")]),
        ("c64:3", [("artstudio", ".art")]),
        ("c64:4", [("koala", ".koa")]),
        ("tms9918a:1", [("sc2", ".sc2")]),
        ("tms9918a:3", [("sc3", ".sc3")]),
        ("apple-ii", [("hgr", ".hgr"), ("dos33", ".bin")]),
        ("cpc:1", [("cpc", ".scr")]),
        ("cpc:3", [("cpc", ".scr")]),
        ("bbc:1", [("bbc", ".bb0")]),
        ("bbc:2", [("bbc", ".bb1")]),
        ("bbc:3", [("bbc", ".bb2")]),
        ("bbc:4", [("bbc", ".bb0")]),
        ("bbc:5", [("bbc", ".bb1")]),
    ],
)
def test_systemformate_je_modus(angabe, erwartet):
    profil, modus = _modus(angabe)
    formate = pk.systemformate(profil, modus)
    assert [(f.kennung, f.endung) for f in formate] == erwartet
    for kennung, endung in erwartet:
        assert pk.systemformat_finden(profil, modus, endung).kennung == kennung
        assert pk.systemformat_finden(profil, modus, kennung).endung == endung


def test_nur_cpc_hat_eine_begleitdatei():
    profil, modus = _modus("cpc:2")
    (format_,) = pk.systemformate(profil, modus)
    assert format_.begleitung == (".pal",)
    assert pk.begleitpfade("x/bild.scr", format_) == [pk.Path("x/bild.pal")]
    profil, modus = _modus("c64:2")
    assert pk.systemformate(profil, modus)[0].begleitung == ()


def test_tms_textmodus_ohne_format():
    profil, modus = _modus("tms9918a:2")
    assert pk.systemformate(profil, modus) == ()
    with pytest.raises(pk.PixelkornFehler, match="Für TMS9918A.*gibt es kein Systemformat"):
        pk.systemformat_finden(profil, modus, "sc2")


def test_bbc_feste_modi_haben_die_standardpalette():
    profil, _ = _modus("bbc")
    namen = [m.name for m in profil.modi]
    assert namen[3:] == ["Mode 0, 640 × 256, Standardfarben", "Mode 1, 320 × 256, Standardfarben"]
    assert profil.modi[3].palette.tolist() == [[0, 0, 0], [255, 255, 255]]
    assert profil.modi[4].palette.tolist() == [
        [0, 0, 0],
        [255, 0, 0],
        [255, 255, 0],
        [255, 255, 255],
    ]


# --- C64 ------------------------------------------------------------------------------


@pytest.mark.parametrize("angabe", ["c64:2", "c64:4"])
def test_koala_zeigt_genau_das_ergebnis(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    nummern = _koala_lesen(pk.systemformat_daten("koala", bild, palette, modus))
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(modus.palette[nummern[:h, :w]], bild[..., :3])


@pytest.mark.parametrize("angabe", ["c64:1", "c64:3"])
def test_artstudio_zeigt_genau_das_ergebnis(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    nummern = _artstudio_lesen(pk.systemformat_daten("artstudio", bild, palette, modus))
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(modus.palette[nummern[:h, :w]], bild[..., :3])


def test_koala_hintergrund_ist_die_haeufigste_moegliche_farbe():
    _profil, modus = _modus("c64:2")
    farben = modus.palette
    bild = _deckend(np.repeat(np.repeat(farben[[6]], 200, 0)[:, None], 160, 1))
    bild[:8, :4, :3] = farben[[1, 2, 3, 6]].repeat(2, 0).reshape(8, 1, 3)
    # Zelle 0 hat vier Farben: Nur 6 als Hintergrund lässt dort drei eigene übrig.
    bild[:8, 4:8, :3] = farben[[1, 2, 3, 6]].repeat(2, 0).reshape(8, 1, 3)
    daten = pk.systemformat_daten("koala", bild, farben, modus)
    assert daten[10002] == 6
    np.testing.assert_array_equal(farben[_koala_lesen(daten)], bild[..., :3])


def test_koala_meldet_zu_viele_farben():
    _profil, modus = _modus("c64:2")
    farben = modus.palette
    # Eine Zelle (4 × 8) mit genau fünf Farben: Jeder Hintergrund ließe vier übrig.
    bild = _deckend(farben[np.array([[1, 2, 3, 4]] * 4 + [[5, 5, 5, 5]] * 4)])
    with pytest.raises(pk.PixelkornFehler, match="Multicolor-Regel"):
        pk.systemformat_daten("koala", bild, farben, modus)
    bild[4:, :, :3] = farben[4]
    pk.systemformat_daten("koala", bild, farben, modus)


def test_artstudio_meldet_drei_farben_in_einer_zelle():
    _profil, modus = _modus("c64:1")
    bild = _deckend(modus.palette[[[0, 1, 2]]])
    with pytest.raises(pk.PixelkornFehler, match=r"\(0, 0\) hat mehr als zwei Farben"):
        pk.systemformat_daten("artstudio", bild, modus.palette, modus)


def test_c64_durchsichtig_wird_hintergrund_mit_hinweis():
    _profil, modus = _modus("c64:1")
    bild = _deckend(modus.palette[[[5, 7]]])
    bild[0, 1, 3] = 0
    hinweise = []
    daten = pk.systemformat_daten("artstudio", bild, modus.palette, modus, hinweise)
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_ZELLE in hinweise
    assert pk.HINWEIS_FORMAT_KLEINER in hinweise
    assert _artstudio_lesen(daten)[0, :2].tolist() == [5, 5]


def test_c64_braucht_die_16_farben():
    _profil, modus = _modus("c64:1")
    fremd = dataclasses.replace(modus, palette=modus.palette[:8])
    with pytest.raises(pk.PixelkornFehler, match="16 Farben des C64"):
        pk.systemformat_daten("artstudio", _deckend(modus.palette[[[0]]]), modus.palette, fremd)


# --- MSX ------------------------------------------------------------------------------


def test_sc2_zeigt_genau_das_ergebnis():
    _profil, modus, bild, palette = _ergebnis("tms9918a:1")
    nummern = _sc2_lesen(pk.systemformat_daten("sc2", bild, palette, modus))
    h, w = bild.shape[:2]
    assert (nummern[:h, :w] > 0).all()
    np.testing.assert_array_equal(modus.palette[nummern[:h, :w] - 1], bild[..., :3])


def test_sc2_ohne_sprites_und_mit_namensfolge():
    _profil, modus, bild, palette = _ergebnis("tms9918a:1")
    vram = _bsave_lesen(pk.systemformat_daten("sc2", bild, palette, modus))
    assert vram[0x1B00] == 0xD0
    assert vram[0x1800:0x1B00] == bytes(range(256)) * 3


def test_sc3_zeigt_genau_das_ergebnis():
    _profil, modus = _modus("tms9918a:3")
    bild = _zufall(modus.palette, 48, 64)
    bloecke = _sc3_lesen(pk.systemformat_daten("sc3", bild, modus.palette, modus))
    np.testing.assert_array_equal(modus.palette[bloecke - 1], bild[..., :3])


def test_sc2_meldet_drei_farben_in_einer_musterzeile():
    _profil, modus = _modus("tms9918a:1")
    bild = _deckend(modus.palette[[[0, 1, 2]]])
    with pytest.raises(pk.PixelkornFehler, match="Musterzeile bei \\(0, 0\\)"):
        pk.systemformat_daten("sc2", bild, modus.palette, modus)


def test_msx_durchsichtig_ist_farbe_0():
    _profil, modus = _modus("tms9918a:3")
    bild = _zufall(modus.palette, 2, 2)
    bild[0, 0, 3] = 0
    hinweise = []
    bloecke = _sc3_lesen(pk.systemformat_daten("sc3", bild, modus.palette, modus, hinweise))
    assert bloecke[0, 0] == 0 and bloecke[1, 1] > 0
    assert bloecke[5, 5] == 0
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_TMS in hinweise
    assert pk.HINWEIS_FORMAT_KLEINER in hinweise


# --- Apple II -------------------------------------------------------------------------


def test_hgr_zeigt_genau_das_ergebnis():
    _profil, modus, bild, palette = _ergebnis("apple-ii")
    farben = _hgr_lesen(pk.systemformat_daten("hgr", bild, palette, modus))
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(farben[:h, :w], bild[..., :3])


def test_dos33_kopf_vor_derselben_seite():
    _profil, modus, bild, palette = _ergebnis("apple-ii")
    roh = pk.systemformat_daten("hgr", bild, palette, modus)
    datei = pk.systemformat_daten("dos33", bild, palette, modus)
    assert datei[:4] == b"\x00\x20\x00\x20"
    assert datei[4:] == roh


def test_hgr_meldet_regelverstoss():
    _profil, modus = _modus("apple-ii")
    farben = pk.apple_farben()
    bild = _deckend(farben[[[1, 3, 1, 3, 1, 3, 1]]])
    with pytest.raises(pk.PixelkornFehler, match="Hi-Res-Regel"):
        pk.systemformat_daten("hgr", bild, farben, modus)


def test_hgr_kleiner_und_durchsichtig():
    _profil, modus = _modus("apple-ii")
    bild = np.zeros((3, 7, 4), np.uint8)
    hinweise = []
    seite = pk.systemformat_daten("hgr", bild, pk.apple_farben(), modus, hinweise)
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_APPLE in hinweise
    assert pk.HINWEIS_FORMAT_KLEINER in hinweise
    assert len(seite) == 8192


# --- Amstrad CPC ----------------------------------------------------------------------


def _cpc_farben(n, seed=2):
    stufen = np.array([0, 128, 255], np.uint8)
    alle = np.array([[r, g, b] for r in stufen for g in stufen for b in stufen], np.uint8)
    return alle[np.random.default_rng(seed).choice(27, n, replace=False)]


@pytest.mark.parametrize(("angabe", "nummer"), [("cpc:1", 0), ("cpc:2", 1), ("cpc:3", 2)])
def test_cpc_zeigt_genau_das_ergebnis(angabe, nummer):
    _profil, modus = _modus(angabe)
    farben = _cpc_farben(modus.farbzahl)
    bild = _zufall(farben, 200, modus.breite)
    (_, scr), (endung, pal) = pk.systemformat_dateien("cpc", bild, farben, modus, stamm="bild")
    assert endung == ".pal"
    modus_nr, hardware, stifte = _cpc_lesen(scr, pal)
    assert modus_nr == nummer
    np.testing.assert_array_equal(farben[stifte], bild[..., :3])
    rueck = {h: rgb for rgb, h in _CPC_TABELLE.items()}
    for stift, farbe in enumerate(farben):
        assert [_STUFE[v] for v in rueck[hardware[stift]]] == farbe.tolist()


def test_cpc_hardwaretabelle_vollstaendig():
    assert len(set(_CPC_TABELLE.values())) == 27
    for stufen, hardware in _CPC_TABELLE.items():
        farbe = np.array([_STUFE[v] for v in stufen], np.uint8)
        assert pk._cpc_hardware(farbe) == hardware, stufen


@pytest.mark.parametrize(("wert", "geht"), [(126, True), (129, True), (125, False), (131, False)])
def test_cpc_toleranz(wert, geht):
    farbe = np.array([wert, 0, 255], np.uint8)
    if geht:
        assert pk._cpc_hardware(farbe) == _CPC_TABELLE[(1, 0, 2)]
    else:
        with pytest.raises(pk.PixelkornFehler, match="gibt es beim CPC nicht"):
            pk._cpc_hardware(farbe)


def test_cpc_unbenutzte_stifte_haben_stift_0():
    _profil, modus = _modus("cpc:1")
    farben = _cpc_farben(3)
    (_, scr), (_, pal) = pk.systemformat_dateien("cpc", _zufall(farben, 4, 4), farben, modus)
    _m, hardware, _s = _cpc_lesen(scr, pal)
    assert hardware[3:] == [hardware[0]] * 13
    assert pal[128 + 195 : 128 + 207] == bytes([0x40 | hardware[0]]) * 12


def test_amsdos_name():
    _profil, modus = _modus("cpc:3")
    farben = _cpc_farben(2)
    (_, scr), (_, pal) = pk.systemformat_dateien(
        "cpc", _zufall(farben, 2, 8), farben, modus, stamm="mein bild-ä"
    )
    assert scr[1:12] == b"MEINBILDSCR"
    assert pal[1:12] == b"MEINBILDPAL"
    (_, scr), _ = pk.systemformat_dateien("cpc", _zufall(farben, 2, 8), farben, modus)
    assert scr[1:9] == b"PIXELKOR"


def test_cpc_fremde_farbe_und_zu_viele():
    _profil, modus = _modus("cpc:3")
    with pytest.raises(pk.PixelkornFehler, match="gibt es beim CPC nicht"):
        farben = np.array([[0, 0, 0], [200, 0, 0]], np.uint8)
        pk.systemformat_dateien("cpc", _zufall(farben, 2, 8), farben, modus)
    farben = _cpc_farben(3)
    with pytest.raises(pk.PixelkornFehler, match="höchstens 2 Farben"):
        pk.systemformat_dateien("cpc", _zufall(farben, 2, 8), farben, modus)


def test_cpc_falsche_groesse():
    _profil, modus = _modus("cpc:1")
    fremd = dataclasses.replace(modus, breite=200)
    farben = _cpc_farben(2)
    with pytest.raises(pk.PixelkornFehler, match="160, 320 und 640"):
        pk.systemformat_dateien("cpc", _zufall(farben, 2, 8), farben, fremd)


def test_speichern_schreibt_die_begleitdatei(tmp_path):
    _profil, modus = _modus("cpc:2")
    farben = _cpc_farben(4)
    bild = _zufall(farben, 200, 320)
    alt = tmp_path / "b.pal"
    alt.write_bytes(b"alt")
    pk.systemformat_speichern("cpc", bild, farben, modus, tmp_path / "b.scr")
    (_, scr), (_, pal) = pk.systemformat_dateien("cpc", bild, farben, modus, stamm="b")
    assert (tmp_path / "b.scr").read_bytes() == scr
    assert alt.read_bytes() == pal


# --- BBC Micro ------------------------------------------------------------------------


def _bbc_rgb(physisch):
    return [[(p & 1) * 255, (p >> 1 & 1) * 255, (p >> 2 & 1) * 255] for p in physisch]


@pytest.mark.parametrize(
    ("angabe", "nummer", "physisch"),
    [("bbc:4", 0, (0, 7)), ("bbc:5", 1, (0, 1, 3, 7)), ("bbc:3", 2, tuple(range(8)))],
)
def test_bbc_zeigt_genau_das_ergebnis(angabe, nummer, physisch):
    _profil, modus = _modus(angabe)
    farben = np.array(_bbc_rgb(physisch), np.uint8)
    bild = _zufall(farben, 256, modus.breite)
    logisch = _bbc_lesen(pk.systemformat_daten("bbc", bild, farben, modus), nummer)
    np.testing.assert_array_equal(farben[logisch], bild[..., :3])


@pytest.mark.parametrize("angabe", ["bbc:4", "bbc:5", "bbc:3"])
def test_bbc_ergebnis_der_festen_modi_passt_immer(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    pk.systemformat_daten("bbc", bild, palette, modus)


def test_bbc_freie_farben_nennen_den_festen_modus():
    _profil, modus = _modus("bbc:2")
    farben = np.array(_bbc_rgb((0, 2, 4, 7)), np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="Schwarz, Rot, Gelb, Weiß.*Mode 1, Standard"):
        pk.systemformat_daten("bbc", _zufall(farben, 2, 4), farben, modus)


def test_bbc_kleiner_mit_hinweis_und_zu_gross():
    _profil, modus = _modus("bbc:4")
    farben = modus.palette
    hinweise = []
    daten = pk.systemformat_daten("bbc", _zufall(farben, 3, 5), farben, modus, hinweise)
    assert pk.HINWEIS_FORMAT_KLEINER in hinweise
    assert len(daten) == 20480
    with pytest.raises(pk.PixelkornFehler, match="größer als der Bildschirm"):
        pk.systemformat_daten("bbc", _zufall(farben, 257, 8), farben, modus)


# --- Feste Bildschirmgröße ------------------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "kennung", "hoehe", "breite"),
    [
        ("c64:2", "koala", 201, 4),
        ("c64:1", "artstudio", 8, 321),
        ("tms9918a:1", "sc2", 193, 8),
        ("tms9918a:3", "sc3", 2, 65),
        ("apple-ii", "hgr", 193, 7),
        ("cpc:2", "cpc", 201, 4),
    ],
)
def test_zu_gross_ist_fehler(angabe, kennung, hoehe, breite):
    _profil, modus = _modus(angabe)
    farben = modus.palette if modus.palette is not None else _cpc_farben(2)
    bild = _deckend(np.repeat(np.repeat(farben[[0]], hoehe, 0)[:, None], breite, 1))
    with pytest.raises(pk.PixelkornFehler, match="größer als der Bildschirm"):
        pk.systemformat_dateien(kennung, bild, farben[:1], modus)


# --- Reservieren und Kommandozeile ----------------------------------------------------


def test_gruppe_reservieren_gleiche_nummer(tmp_path):
    (tmp_path / "b.pal").write_bytes(b"x")
    pfade = pk.gruppe_reservieren(tmp_path / "b.scr", (".pal",))
    assert [p.name for p in pfade] == ["b_2.scr", "b_2.pal"]
    assert not (tmp_path / "b.scr").exists()
    assert (tmp_path / "b.pal").read_bytes() == b"x"
    assert all(p.stat().st_size == 0 for p in pfade)


def test_paar_reservieren_bleibt(tmp_path):
    bild, json_pfad = pk.paar_reservieren(tmp_path / "s.png")
    assert (bild.name, json_pfad.name) == ("s.png", "s.json")


@pytest.fixture
def vorlage(tmp_path):
    pfad = tmp_path / "v.png"
    Image.fromarray(_vorlage(200, 320)).save(pfad)
    return pfad


def test_cli_cpc_mit_begleitdatei(vorlage, tmp_path, capsys):
    ziel = tmp_path / "bild.scr"
    for _ in range(2):
        assert pk.main([str(vorlage), "--profil", "cpc:2", "-o", str(ziel)]) == 0
    namen = sorted(p.name for p in tmp_path.iterdir())
    assert namen == ["bild.pal", "bild.scr", "bild_2.pal", "bild_2.scr", "v.png"]
    ausgabe = capsys.readouterr()
    assert "Begleitdatei: bild_2.pal" in ausgabe.err
    assert "bild_2.scr" in ausgabe.out


def test_cli_scheitern_hinterlaesst_nichts(vorlage, tmp_path, capsys):
    assert pk.main([str(vorlage), "--profil", "bbc:2", "-o", str(tmp_path / "b.bb1")]) == 1
    assert "Standardfarben" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.png"]


@pytest.mark.parametrize(
    ("angabe", "format_", "datei", "groesse"),
    [
        ("c64:2", "koala", "v_pixelkorn.koa", 10003),
        ("c64:1", "artstudio", "v_pixelkorn.art", 9002),
        ("tms9918a:1", "sc2", "v_pixelkorn.sc2", 16391),
        ("tms9918a:3", "sc3", "v_pixelkorn.sc3", 16391),
        ("apple-ii", "hgr", "v_pixelkorn.hgr", 8192),
        ("apple-ii", "dos33", "v_pixelkorn.bin", 8196),
        ("bbc:3", "bbc", "v_pixelkorn.bb2", 20480),
    ],
)
def test_cli_formate(vorlage, angabe, format_, datei, groesse):
    assert pk.main([str(vorlage), "--profil", angabe, "--format", format_]) == 0
    assert len(vorlage.with_name(datei).read_bytes()) == groesse


def test_cli_endung_waehlt_bbc(vorlage, tmp_path):
    ziel = tmp_path / "b.bb0"
    assert pk.main([str(vorlage), "--profil", "bbc:4", "-o", str(ziel)]) == 0
    assert len(ziel.read_bytes()) == 20480


def test_cli_textmodus_ohne_format(vorlage, capsys):
    assert pk.main([str(vorlage), "--profil", "tms9918a:2", "--format", "sc2"]) == 1
    assert "kein Systemformat" in capsys.readouterr().err


# --- Nachträge nach der Testprüfung -----------------------------------------------------


@pytest.mark.parametrize("angabe", ["cpc:1", "cpc:2", "cpc:3"])
def test_cpc_ergebnis_aus_dem_profil(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    (_, scr), (_, pal) = pk.systemformat_dateien("cpc", bild, palette, modus)
    _m, _h, stifte = _cpc_lesen(scr, pal)
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(palette[stifte[:h, :w]], bild[..., :3])


@pytest.mark.parametrize(("angabe", "zahl"), [("cpc:2", 2), ("cpc:3", 1)])
def test_cpc_unvollstaendige_palette(angabe, zahl):
    _profil, modus = _modus(angabe)
    farben = _cpc_farben(zahl, seed=4)
    bild = _zufall(farben, 200, modus.breite)
    (_, scr), (_, pal) = pk.systemformat_dateien("cpc", bild, farben, modus)
    _m, hardware, stifte = _cpc_lesen(scr, pal)
    np.testing.assert_array_equal(farben[stifte], bild[..., :3])
    assert hardware[zahl:] == [hardware[0]] * (16 - zahl)


def test_cpc_durchsichtig_ist_stift_0():
    _profil, modus = _modus("cpc:2")
    farben = _cpc_farben(4)
    bild = _zufall(farben, 200, 320)
    bild[0, 0] = [1, 2, 3, 0]
    hinweise = []
    (_, scr), (_, pal) = pk.systemformat_dateien("cpc", bild, farben, modus, hinweise)
    assert _cpc_lesen(scr, pal)[2][0, 0] == 0
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG in hinweise


def test_cpc_falsche_hoehe():
    _profil, modus = _modus("cpc:1")
    fremd = dataclasses.replace(modus, hoehe=256)
    farben = _cpc_farben(2)
    with pytest.raises(pk.PixelkornFehler, match="160, 320 und 640"):
        pk.systemformat_dateien("cpc", _zufall(farben, 2, 8), farben, fremd)


def test_amsdos_name_randfaelle():
    assert pk._amsdos_name("äöü") == b"PIXELKOR"
    assert pk._amsdos_name("sehrlangername") == b"SEHRLANG"
    assert pk._amsdos_name("bild_2") == b"BILD2   "


def test_amsdos_unbenutzte_felder_sind_null():
    kopf = pk._amsdos_kopf("b", "SCR", 0x4000, 0xC000)
    for von, bis in ((0, 1), (12, 18), (23, 24), (26, 64), (69, 128)):
        assert kopf[von:bis] == bytes(bis - von), (von, bis)


def test_speichern_nimmt_den_namen_vom_ziel(tmp_path):
    _profil, modus = _modus("cpc:3")
    farben = _cpc_farben(2)
    pk.systemformat_speichern("cpc", _zufall(farben, 2, 8), farben, modus, tmp_path / "bild.v2.scr")
    assert (tmp_path / "bild.v2.scr").read_bytes()[1:12] == b"BILDV2  SCR"
    assert (tmp_path / "bild.v2.pal").read_bytes()[1:12] == b"BILDV2  PAL"


def _sperren(ziel):
    """Ein Ordner an der Stelle der Temp-Datei lässt das Schreiben von ``ziel`` scheitern."""
    sperre = pk._temp_pfad(ziel)
    sperre.mkdir()
    return sperre


def _cpc_speichern(tmp_path):
    _profil, modus = _modus("cpc:3")
    farben = _cpc_farben(2)
    pk.systemformat_speichern("cpc", _zufall(farben, 2, 8), farben, modus, tmp_path / "b.scr")


def _alte_dateien(tmp_path):
    for name in ("b.scr", "b.pal"):
        (tmp_path / name).write_bytes(b"alt")


@pytest.mark.parametrize("gesperrt", ["b.scr", "b.pal"])
def test_schreiben_scheitert_laesst_die_alten_dateien(tmp_path, gesperrt):
    _alte_dateien(tmp_path)
    sperre = _sperren(tmp_path / gesperrt)
    with pytest.raises(pk.PixelkornFehler, match=f"{gesperrt} ließ sich nicht schreiben.*nichts"):
        _cpc_speichern(tmp_path)
    assert (tmp_path / "b.scr").read_bytes() == (tmp_path / "b.pal").read_bytes() == b"alt"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["b.pal", "b.scr", sperre.name])


def test_schreiben_scheitert_ohne_alte_dateien(tmp_path):
    sperre = _sperren(tmp_path / "b.pal")
    with pytest.raises(pk.PixelkornFehler):
        _cpc_speichern(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [sperre.name]


def test_einzelne_datei_scheitert_mit_dem_ursprungsfehler(tmp_path):
    _profil, modus = _modus("c64:2")
    (tmp_path / "x.koa").write_bytes(b"alt")
    _sperren(tmp_path / "x.koa")
    farben = modus.palette[:4]
    with pytest.raises(OSError):
        pk.systemformat_speichern("koala", _zufall(farben, 4, 8), farben, modus, tmp_path / "x.koa")
    assert (tmp_path / "x.koa").read_bytes() == b"alt"


def _ersetzen_scheitert(monkeypatch, endung):
    echt = pk.os.replace

    def ersetzen(quelle, ziel):
        if str(ziel).endswith(endung):
            raise PermissionError("gesperrt")
        echt(quelle, ziel)

    monkeypatch.setattr(pk.os, "replace", ersetzen)


def test_ersetzen_der_begleitdatei_scheitert(tmp_path, monkeypatch):
    _alte_dateien(tmp_path)
    _ersetzen_scheitert(monkeypatch, ".pal")
    with pytest.raises(
        pk.PixelkornFehler, match="b.pal ließ sich nicht speichern.*b.scr ist schon"
    ):
        _cpc_speichern(tmp_path)
    assert (tmp_path / "b.scr").read_bytes() != b"alt"
    assert (tmp_path / "b.pal").read_bytes() == b"alt"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["b.pal", "b.scr"]


def test_ersetzen_der_hauptdatei_scheitert(tmp_path, monkeypatch):
    _alte_dateien(tmp_path)
    _ersetzen_scheitert(monkeypatch, ".scr")
    with pytest.raises(PermissionError):
        _cpc_speichern(tmp_path)
    assert (tmp_path / "b.scr").read_bytes() == (tmp_path / "b.pal").read_bytes() == b"alt"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["b.pal", "b.scr"]


def test_abbruch_beim_ersetzen_laesst_keine_temp_datei(tmp_path, monkeypatch):
    echt = pk.os.replace

    def ersetzen(quelle, ziel):
        echt(quelle, ziel)
        raise KeyboardInterrupt

    monkeypatch.setattr(pk.os, "replace", ersetzen)
    with pytest.raises(KeyboardInterrupt):
        _cpc_speichern(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["b.scr"]


def test_temp_pfad_je_faden_verschieden(tmp_path):
    namen = []
    faden = threading.Thread(target=lambda: namen.append(pk._temp_pfad(tmp_path / "b.scr")))
    faden.start()
    faden.join(10)
    assert namen and namen[0] != pk._temp_pfad(tmp_path / "b.scr")
    assert namen[0].name.startswith(".b.scr.") and namen[0].suffix == ".tmp"


def test_cli_begleitdatei_scheitert(vorlage, tmp_path, capsys):
    sperre = _sperren(tmp_path / "b.pal")
    assert pk.main([str(vorlage), "--profil", "cpc:2", "-o", str(tmp_path / "b.scr")]) == 1
    assert "nichts gespeichert" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["v.png", sperre.name])


def test_gruppe_reservieren_ueberspringt_teilbelegte(tmp_path):
    (tmp_path / "b.scr").write_bytes(b"x")
    (tmp_path / "b_2.pal").write_bytes(b"x")
    pfade = pk.gruppe_reservieren(tmp_path / "b.scr", (".pal",))
    assert [p.name for p in pfade] == ["b_3.scr", "b_3.pal"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["b.scr", "b_2.pal", "b_3.pal", "b_3.scr"]


def test_gruppe_reservieren_obergrenze(tmp_path, monkeypatch):
    monkeypatch.setattr(pk, "MAX_NUMMER", 2)
    for name in ("b.pal", "b_2.pal"):
        (tmp_path / name).write_bytes(b"x")
    with pytest.raises(pk.PixelkornFehler, match="Keine freie Nummer"):
        pk.gruppe_reservieren(tmp_path / "b.scr", (".pal",))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["b.pal", "b_2.pal"]


@pytest.mark.parametrize(
    ("angabe", "datei", "groesse"),
    [
        ("c64:2", "x.koa", 10003),
        ("c64:1", "x.art", 9002),
        ("tms9918a:1", "x.sc2", 16391),
        ("tms9918a:3", "x.sc3", 16391),
        ("apple-ii", "x.hgr", 8192),
        ("apple-ii", "x.bin", 8196),
        ("bbc:5", "x.bb1", 20480),
        ("bbc:3", "x.bb2", 20480),
    ],
)
def test_cli_endung_waehlt_das_format(vorlage, tmp_path, angabe, datei, groesse):
    ziel = tmp_path / datei
    assert pk.main([str(vorlage), "--profil", angabe, "-o", str(ziel)]) == 0
    assert len(ziel.read_bytes()) == groesse


@pytest.mark.parametrize(
    ("zusatz", "meldung"),
    [
        (["--profil", "bbc:4", "-o", "x.bb1"], r"möglich: bbc \(\.bb0\)"),
        (["--profil", "c64:2", "-o", "x.art"], r"möglich: koala \(\.koa\)"),
        (["--breite", "30", "-o", "x.scr"], "nur mit einem eingebauten Systemprofil"),
    ],
)
def test_cli_endung_passt_nicht(vorlage, tmp_path, zusatz, meldung, capsys):
    zusatz = [str(tmp_path / z) if z.startswith("x.") else z for z in zusatz]
    assert pk.main([str(vorlage), *zusatz]) == 1
    assert pytest.importorskip("re").search(meldung, capsys.readouterr().err)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.png"]


def test_cli_stapel_mit_fehler(tmp_path, capsys):
    bunt = tmp_path / "bunt.png"
    Image.fromarray(_vorlage(256, 320)).save(bunt)
    schwarzweiss = tmp_path / "sw.png"
    sw = np.zeros((256, 320, 3), np.uint8)
    sw[:, 160:] = 255
    Image.fromarray(_deckend(sw)).save(schwarzweiss)
    rueck = pk.main([str(bunt), str(schwarzweiss), "--profil", "bbc:2", "--format", "bbc"])
    assert rueck == 1
    assert "Fehler bei" in capsys.readouterr().err
    namen = sorted(p.name for p in tmp_path.iterdir())
    assert namen == ["bunt.png", "sw.png", "sw_pixelkorn.bb1"]


def test_koala_durchsichtig_zaehlt_nicht_als_farbe():
    _profil, modus = _modus("c64:2")
    farben = modus.palette
    bild = _deckend(np.repeat(np.repeat(farben[[6]], 16, 0)[:, None], 8, 1))
    bild[:8, :4, :3] = farben[np.array([[1, 2, 3, 6]] * 8)]
    bild[0, 3, 3] = 0
    hinweise = []
    daten = pk.systemformat_daten("koala", bild, farben, modus, hinweise)
    nummern = _koala_lesen(daten)
    erwartet = _farbindex(bild, farben)
    erwartet[0, 3] = 6
    np.testing.assert_array_equal(nummern[:16, :8], erwartet)
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_ZELLE in hinweise


def test_koala_ganz_durchsichtig_und_gleichstand():
    _profil, modus = _modus("c64:2")
    farben = modus.palette
    daten = pk.systemformat_daten("koala", np.zeros((8, 4, 4), np.uint8), farben, modus)
    assert daten[10002] == 0
    bild = _deckend(farben[np.array([[5] * 4] * 8 + [[3] * 4] * 8)])
    assert pk.systemformat_daten("koala", bild, farben, modus)[10002] == 3


def test_artstudio_durchsichtig_in_zweifarbiger_zelle():
    _profil, modus = _modus("c64:1")
    bild = _deckend(modus.palette[[[9, 4, 9]]])
    bild[0, 2, 3] = 0
    assert _artstudio_lesen(pk.systemformat_daten("artstudio", bild, modus.palette, modus))[
        0, :3
    ].tolist() == [9, 4, 4]


def _rest_lesen(kennung, daten, nebendaten=None):
    if kennung == "koala":
        return _koala_lesen(daten)
    if kennung == "artstudio":
        return _artstudio_lesen(daten)
    if kennung == "sc2":
        return _sc2_lesen(daten)
    if kennung == "sc3":
        return _sc3_lesen(daten)
    if kennung == "cpc":
        return _cpc_lesen(daten, nebendaten)[2]
    return _bbc_lesen(daten, 0)


@pytest.mark.parametrize(
    ("angabe", "kennung", "farben", "fuellung", "hinweis"),
    [
        ("c64:2", "koala", [7, 2], None, pk.HINWEIS_FORMAT_KLEINER_HINTERGRUND),
        ("c64:1", "artstudio", [7, 2], 0, pk.HINWEIS_FORMAT_KLEINER),
        ("tms9918a:1", "sc2", [4, 9], 0, pk.HINWEIS_FORMAT_KLEINER),
        ("tms9918a:3", "sc3", [4, 9], 0, pk.HINWEIS_FORMAT_KLEINER),
        ("cpc:1", "cpc", None, 0, pk.HINWEIS_FORMAT_KLEINER),
        ("bbc:4", "bbc", [0, 1], 0, pk.HINWEIS_FORMAT_KLEINER),
    ],
)
def test_kleiner_laesst_den_rest_leer(angabe, kennung, farben, fuellung, hinweis):
    _profil, modus = _modus(angabe)
    palette = modus.palette if farben else _cpc_farben(2, seed=6)
    nummern = np.array(farben or [0, 1])
    rng = np.random.default_rng(7)
    breite = 3 if kennung == "sc3" else 5
    feld = nummern[rng.integers(0, 2, (3, breite))]
    if kennung in ("koala", "sc2"):
        feld[:] = nummern[1]
    bild = _deckend(palette[feld])
    hinweise = []
    dateien = pk.systemformat_dateien(kennung, bild, palette, modus, hinweise)
    gelesen = _rest_lesen(kennung, dateien[0][1], dateien[-1][1])
    if kennung in ("sc2", "sc3"):
        gelesen = gelesen - 1
    np.testing.assert_array_equal(gelesen[:3, :breite], feld)
    leer = -1 if kennung in ("sc2", "sc3") else fuellung
    if kennung == "koala":
        leer = dateien[0][1][10002]
    rest = gelesen.copy()
    if kennung == "artstudio":
        # Leere Pixel der angeschnittenen Zelle bekommen deren untere Farbe.
        zelle = rest[:8, :8].copy()
        zelle[:3, :breite] = min(farben)
        assert (zelle == min(farben)).all()
        rest[:8, :8] = leer
    rest[:3, :breite] = leer
    assert (rest == leer).all()
    assert hinweis in hinweise


def test_sc2_durchsichtig_und_palette():
    _profil, modus = _modus("tms9918a:1")
    bild = _deckend(modus.palette[[[3, 3, 3]]])
    bild[0, 1, 3] = 0
    assert _sc2_lesen(pk.systemformat_daten("sc2", bild, modus.palette, modus))[0, :3].tolist() == [
        4,
        0,
        4,
    ]
    bild = _deckend(modus.palette[[[3, 5, 3]]])
    bild[0, 1, 3] = 0
    bild[0, 2, :3] = modus.palette[7]
    with pytest.raises(pk.PixelkornFehler, match="Musterzeile"):
        pk.systemformat_daten("sc2", bild, modus.palette, modus)
    fremd = dataclasses.replace(modus, palette=modus.palette[:8])
    with pytest.raises(pk.PixelkornFehler, match="15 Farben des TMS9918A"):
        pk.systemformat_daten("sc3", _deckend(modus.palette[[[0]]]), modus.palette, fremd)


def test_hgr_randfaelle():
    _profil, modus = _modus("apple-ii")
    farben = pk.apple_farben()
    with pytest.raises(pk.PixelkornFehler, match="größer als der Bildschirm"):
        pk.systemformat_daten("hgr", _deckend(farben[[[0] * 281]]), farben, modus)
    fremd = dataclasses.replace(modus, apple_hires=False)
    with pytest.raises(pk.PixelkornFehler, match="Hi-Res-Modus"):
        pk.systemformat_daten("hgr", _deckend(farben[[[0]]]), farben, fremd)


def test_hgr_durchsichtig_verletzt_keine_regel():
    _profil, modus, bild, palette = _ergebnis("apple-ii")
    loecher = bild.copy()
    loecher[::2, ::3, 3] = 0
    loecher[::2, ::3, :3] = 77
    farben = _hgr_lesen(pk.systemformat_daten("hgr", loecher, palette, modus))
    sichtbar = loecher[..., 3] > 0
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(farben[:h, :w][sichtbar], bild[..., :3][sichtbar])


@pytest.mark.parametrize("angabe", ["bbc:4", "bbc:5", "bbc:3"])
def test_bbc_ergebnis_der_festen_modi_liest_sich_zurueck(angabe):
    _profil, modus, bild, palette = _ergebnis(angabe)
    nummer = pk._bbc_modus(modus)
    logisch = _bbc_lesen(pk.systemformat_daten("bbc", bild, palette, modus), nummer)
    farben = np.array(_bbc_rgb(pk._BBC_PALETTEN[nummer]), np.uint8)
    h, w = bild.shape[:2]
    np.testing.assert_array_equal(farben[logisch[:h, :w]], bild[..., :3])


def test_bbc_freier_modus_mit_standardfarben():
    _profil, modus = _modus("bbc:2")
    farben = np.array(_bbc_rgb((0, 7)), np.uint8)
    bild = _zufall(farben, 4, 8)
    logisch = _bbc_lesen(pk.systemformat_daten("bbc", bild, farben, modus), 1)
    np.testing.assert_array_equal(logisch[:4, :8], np.where(bild[..., 0] > 0, 3, 0))


def test_bbc_fehler_nennen_position_und_modus():
    _profil, modus = _modus("bbc:1")
    farben = np.array(_bbc_rgb((0, 1)), np.uint8)
    bild = _deckend(farben[[[0, 0, 1]]])
    with pytest.raises(pk.PixelkornFehler, match=r"bei \(2, 0\).*„Mode 0, Standardfarben“"):
        pk.systemformat_daten("bbc", bild, farben, modus)
    with pytest.raises(pk.PixelkornFehler, match="größer als der Bildschirm"):
        pk.systemformat_daten("bbc", _zufall(farben[:1], 2, 641), farben, modus)
    fremd = dataclasses.replace(modus, hoehe=200)
    with pytest.raises(pk.PixelkornFehler, match="nur in Mode 0, 1 und 2"):
        pk.systemformat_daten("bbc", bild, farben, fremd)


def test_systemformate_leer_fuer_fremde_modi():
    profil, modus = _modus("c64:1")
    assert pk.systemformate(profil, dataclasses.replace(modus, zellen=None)) == ()
    profil, modus = _modus("cpc:1")
    assert pk.systemformate(profil, dataclasses.replace(modus, breite=200)) == ()
    profil, modus = _modus("bbc:1")
    assert pk.systemformate(profil, dataclasses.replace(modus, hoehe=200)) == ()


def test_bbc_neue_modi_hinten_angehaengt():
    profil, _ = _modus("bbc")
    assert [m.breite for m in profil.modi[:3]] == [640, 320, 160]
    assert [m.palette is None for m in profil.modi] == [True, True, True, False, False]

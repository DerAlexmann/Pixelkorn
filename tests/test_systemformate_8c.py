"""Systemformate aus Etappe 8c: Kacheln, Palette und Kachelkarte der Konsolen.

Die Leser hier folgen den Belegen (nesdev, fullsnes, Pan Docs, GBATEK, SMS Power,
plutiedev/SGDK, Data Crystal), nicht dem Schreiber. SuperFamiconv und NESTiler haben die
Dateien zusätzlich Pixel für Pixel bzw. Byte für Byte bestätigt; beim Mega-Drive-Halbbyte
und der Game-Gear-Farbe gelten SGDK und MAME (SuperFamiconv 0.12-beta weicht dort ab).
"""

import numpy as np
import pytest
from PIL import Image

import pixelkern as pk


def _modus(angabe):
    return pk.profil_finden(angabe)


def _deckend(rgb):
    return np.dstack([rgb, np.full(rgb.shape[:2] + (1,), 255, np.uint8)]).astype(np.uint8)


def _stufe(bits, i):
    return round(i * 255 / ((1 << bits) - 1))


def _kloetze(hoehe, breite, seed=4, block=16):
    """Große einfarbige Flächen mit einigen Mustern: wenige Kacheln, auch gespiegelte."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:hoehe, 0:breite]
    farben = rng.integers(0, 256, (hoehe // block + 1, breite // block + 1, 3))
    rgb = farben[y // block, x // block].astype(np.uint8)
    muster = np.zeros((8, 8), bool)
    muster[1, 1:6] = muster[2:7, 1] = muster[4, 1:4] = True
    for i, m in enumerate((muster, muster[:, ::-1], muster[::-1], muster[::-1, ::-1])):
        rgb[8 * i : 8 * i + 8, 0:8] = np.where(m[..., None], 255, 0)
    return _deckend(rgb)


def _ergebnis(angabe, vorlage=None):
    profil, modus = _modus(angabe)
    if vorlage is None:
        vorlage = _kloetze(modus.hoehe, modus.breite)
    unterpaletten = []
    h, w = vorlage.shape[:2]
    einstellungen = pk.Einstellungen(modus=modus, ziel_breite=w, ziel_hoehe=h)
    bild, palette = pk.verarbeiten(vorlage, einstellungen, unterpaletten_aus=unterpaletten)
    return modus, bild, palette, (unterpaletten[0] if unterpaletten else None)


def _dateien(kennung, angabe, vorlage=None, hinweise=None):
    modus, bild, palette, up = _ergebnis(angabe, vorlage)
    dateien = dict(pk.systemformat_dateien(kennung, bild, palette, modus, hinweise, "x", up))
    return modus, bild, palette, up, dateien


# --- Leser nach den Belegen ---------------------------------------------------------


def _bits(byte):
    """Acht Pixelbits, das höchste Bit ist der linke Pixel."""
    return (np.asarray(byte, np.int64)[..., None] >> np.arange(7, -1, -1)) & 1


def _ebenen(kachel_bytes, lage):
    """``lage(ebene, zeile)`` → Byte-Index innerhalb einer Kachel."""
    ebenen = 1 + max(e for e in range(8) if lage(e, 0) is not None)
    zahl = len(kachel_bytes)
    k = np.zeros((zahl, 8, 8), np.int64)
    for e in range(ebenen):
        for r in range(8):
            k[:, r] |= _bits(kachel_bytes[:, lage(e, r)]) << e
    return k


def _lage_nes(e, r):
    return e * 8 + r if e < 2 else None


def _lage_gb(e, r):
    return 2 * r + e if e < 2 else None


def _lage_snes(ebenen):
    # Je zwei Ebenen zeilenweise verschränkt (16 Bytes), dann die nächsten zwei.
    return lambda e, r: 16 * (e // 2) + 2 * r + e % 2 if e < ebenen else None


def _lage_sms(e, r):
    return 4 * r + e if e < 4 else None


def _kacheln_lesen(kennung, daten):
    groesse = {"nes": 16, "gbc": 16, "snes8": 64, "gba8": 64}.get(kennung, 32)
    b = np.frombuffer(daten, np.uint8).reshape(-1, groesse).astype(np.int64)
    if kennung == "nes":
        return _ebenen(b, _lage_nes)
    if kennung == "gbc":
        return _ebenen(b, _lage_gb)
    if kennung in ("snes", "pce"):
        return _ebenen(b, _lage_snes(4))
    if kennung == "snes8":
        return _ebenen(b, _lage_snes(8))
    if kennung in ("sms", "gg"):
        return _ebenen(b, _lage_sms)
    zeilen = b.reshape(-1, 8, 4)
    k = np.zeros((len(b), 8, 8), np.int64)
    if kennung == "md":  # plutiedev, SGDK: linker Pixel im oberen Halbbyte
        k[..., 0::2], k[..., 1::2] = zeilen >> 4, zeilen & 15
    elif kennung == "gba":  # GBATEK: linker Pixel im unteren Halbbyte
        k[..., 0::2], k[..., 1::2] = zeilen & 15, zeilen >> 4
    else:  # gba8
        return b.reshape(-1, 8, 8)
    return k


# Karteneintrag: (Format, Bits der Kachelnummer, H, V, Palette (Lage, Breite), Priorität)
_KARTE = {
    "sms": ("<u2", 9, 9, 10, (11, 1), 12),
    "gg": ("<u2", 9, 9, 10, (11, 1), 12),
    "md": (">u2", 11, 11, 12, (13, 2), 15),
    "snes": ("<u2", 10, 14, 15, (10, 3), 13),
    "snes8": ("<u2", 10, 14, 15, (10, 3), 13),
    "gba": ("<u2", 10, 10, 11, (12, 4), None),
    "gba8": ("<u2", 10, 10, 11, (12, 4), None),
    "pce": ("<u2", 12, None, None, (12, 4), None),
}


def _karte_lesen(kennung, dateien, ty, tx):
    """Je Kachelplatz: Nummer, Unterpalette, H, V, Priorität."""
    if kennung == "nes":
        karte = dateien[".map"]
        assert len(karte) == 1024
        nummer = np.frombuffer(karte[:960], np.uint8).reshape(30, 32).astype(np.int64)
        attribute = np.frombuffer(karte[960:], np.uint8).reshape(8, 8).astype(np.int64)
        y, x = np.mgrid[0:30, 0:32]
        schieben = ((y // 2) % 2 * 2 + (x // 2) % 2) * 2
        pal = (attribute[y // 4, x // 4] >> schieben) & 3
        null = np.zeros_like(nummer)
        return nummer, pal, null, null, null
    if kennung == "gbc":
        nummer = np.frombuffer(dateien[".map"], np.uint8).reshape(ty, tx).astype(np.int64)
        attr = np.frombuffer(dateien[".atr"], np.uint8).reshape(ty, tx).astype(np.int64)
        return nummer | (attr >> 3 & 1) << 8, attr & 7, attr >> 5 & 1, attr >> 6 & 1, attr >> 7
    format_, nbits, h, v, (pl, pb), prio = _KARTE[kennung]
    wert = np.frombuffer(dateien[".map"], format_).reshape(ty, tx).astype(np.int64)
    feld = lambda stelle, breite=1: (  # noqa: E731
        (wert >> stelle) & ((1 << breite) - 1) if stelle is not None else np.zeros_like(wert)
    )
    return wert & ((1 << nbits) - 1), feld(pl, pb), feld(h), feld(v), feld(prio)


def _farbe_lesen(kennung, daten):
    """Farben der Palettendatei als RGB (N × 3)."""
    if kennung == "nes":
        return pk.nes_farben()[np.frombuffer(daten, np.uint8)]
    if kennung == "sms":  # --BBGGRR
        w = np.frombuffer(daten, np.uint8).astype(np.int64)
        kanaele, bits = [w & 3, w >> 2 & 3, w >> 4 & 3], 2
    elif kennung == "md":  # ----BBB-GGG-RRR-, Big Endian
        w = np.frombuffer(daten, ">u2").astype(np.int64)
        stufen = np.asarray(pk.MEGA_DRIVE_STUFEN)
        return np.stack([stufen[w >> 1 & 7], stufen[w >> 5 & 7], stufen[w >> 9 & 7]], -1)
    else:
        w = np.frombuffer(daten, "<u2").astype(np.int64)
        if kennung == "gg":  # ----BBBBGGGGRRRR
            kanaele, bits = [w & 15, w >> 4 & 15, w >> 8 & 15], 4
        elif kennung == "pce":  # GGGRRRBBB
            kanaele, bits = [w >> 3 & 7, w >> 6 & 7, w & 7], 3
        else:  # -BBBBBGGGGGRRRRR
            kanaele, bits = [w & 31, w >> 5 & 31, w >> 10 & 31], 5
    m = (1 << bits) - 1
    return np.stack([np.round(k * 255 / m) for k in kanaele], -1).astype(np.int64)


def _bild_lesen(kennung, modus, dateien, hoehe, breite):
    satz = _kacheln_lesen(kennung, dateien[""])
    ty, tx = -(-hoehe // 8), -(-breite // 8)
    nummer, pal, h, v, _ = _karte_lesen(kennung, dateien, ty, tx)
    farben = _farbe_lesen(kennung, dateien[".pal"])
    je = 256 if modus.kacheln is None else modus.kacheln.farben
    bild = np.zeros((nummer.shape[0] * 8, nummer.shape[1] * 8, 3), np.int64)
    for y in range(nummer.shape[0]):
        for x in range(nummer.shape[1]):
            k = satz[nummer[y, x]]
            k = k[:, ::-1] if h[y, x] else k
            k = k[::-1] if v[y, x] else k
            bild[8 * y : 8 * y + 8, 8 * x : 8 * x + 8] = farben[pal[y, x] * je + k]
    return bild[:hoehe, :breite]


# --- Zuordnung zu Profilen und Modi ---------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "erwartet"),
    [
        ("nes:1", [("nes", (".pal", ".map"))]),
        ("nes:2", [("nes", (".pal", ".map"))]),
        ("master-system", [("sms", (".pal", ".map"))]),
        ("game-gear", [("gg", (".pal", ".map"))]),
        ("mega-drive:1", [("md", (".pal", ".map"))]),
        ("mega-drive:6", [("md", (".pal", ".map"))]),
        ("snes:1", [("snes8", (".pal", ".map"))]),
        ("snes:3", [("snes", (".pal", ".map"))]),
        ("game-boy-color", [("gbc", (".pal", ".map", ".atr"))]),
        ("game-boy-advance:1", [("gba8", (".pal", ".map")), ("gba-bitmap", (".pal",))]),
        ("game-boy-advance:2", [("gba", (".pal", ".map"))]),
        ("pc-engine:2", [("pce", (".pal", ".map"))]),
    ],
)
def test_konsolenformate_je_modus(angabe, erwartet):
    profil, modus = _modus(angabe)
    formate = pk.systemformate(profil, modus)
    assert [(f.kennung, f.begleitung) for f in formate] == erwartet
    for format_ in formate:
        assert format_.endung == (".bin" if format_.kennung == "gba-bitmap" else ".chr")
        assert pk.systemformat_finden(profil, modus, format_.kennung) == format_
    assert pk.systemformat_finden(profil, modus, ".chr").kennung == erwartet[0][0]


def test_dateityp_nennt_alle_endungen():
    profil, modus = _modus("game-boy-color")
    (format_,) = pk.systemformate(profil, modus)
    assert format_.dateityp("de") == "Kacheln (Game Boy Color) – *.chr + *.pal + *.map + *.atr"


# --- Das Ergebnis kommt unverändert zurück -------------------------------------------


@pytest.mark.parametrize(
    ("kennung", "angabe"),
    [
        ("nes", "nes:1"),
        ("nes", "nes:2"),
        ("sms", "master-system"),
        ("gg", "game-gear"),
        ("md", "mega-drive:1"),
        ("md", "mega-drive:3"),
        ("snes8", "snes:1"),
        ("snes8", "snes:2"),
        ("snes", "snes:3"),
        ("snes", "snes:4"),
        ("gbc", "game-boy-color"),
        ("gba8", "game-boy-advance:1"),
        ("gba", "game-boy-advance:2"),
        ("pce", "pc-engine:1"),
        ("pce", "pc-engine:2"),
    ],
)
def test_dateien_zeigen_genau_das_ergebnis(kennung, angabe):
    hinweise = []
    modus, bild, _palette, _up, dateien = _dateien(kennung, angabe, hinweise=hinweise)
    h, w = bild.shape[:2]
    gelesen = _bild_lesen(kennung, modus, dateien, h, w)
    assert np.array_equal(gelesen, bild[..., :3])
    assert not any("verschiedene Kacheln" in de for de, _ in hinweise)


@pytest.mark.parametrize("angabe", ["mega-drive:4", "mega-drive:6"])
def test_schatten_und_licht_zeigt_die_grundfarben(angabe):
    hinweise = []
    modus, bild, palette, up, dateien = _dateien("md", angabe, hinweise=hinweise)
    h, w = bild.shape[:2]
    gelesen = _bild_lesen("md", modus, dateien, h, w)
    flaeche = pk._auf_kacheln(bild, None, None)
    nummer, wahl, abgeleitet = pk.unterpaletten_zuordnen(flaeche, palette, up, modus.kacheln)
    grund = palette[up[wahl, nummer]][:h, :w]
    assert np.array_equal(gelesen, grund)
    assert abgeleitet.any()
    assert pk.HINWEIS_SCHATTEN_LICHT in hinweise
    *_, prio = _karte_lesen("md", dateien, -(-h // 8), -(-w // 8))
    assert (prio == 1).all()


def test_mega_drive_ohne_schatten_hat_prioritaet_0():
    hinweise = []
    _modus_, bild, _p, _u, dateien = _dateien("md", "mega-drive:3", hinweise=hinweise)
    *_, prio = _karte_lesen("md", dateien, -(-bild.shape[0] // 8), -(-bild.shape[1] // 8))
    assert (prio == 0).all()
    assert pk.HINWEIS_SCHATTEN_LICHT not in hinweise


# --- Feste Bytes nach den Belegen ------------------------------------------------------


def _eine_kachel():
    """Kachel mit vier Farbnummern 0–15, links oben eine 15: jede Bitlage unterscheidbar."""
    k = np.arange(64).reshape(8, 8) % 16
    k[0, 0] = 15
    return k[None].astype(np.uint8)


def test_kachelbytes_mega_drive_linker_pixel_oben():
    zeile = pk._kacheln_md(_eine_kachel())[0, 0]
    assert bytes(zeile) == bytes([0xF1, 0x23, 0x45, 0x67])


def test_kachelbytes_gba_linker_pixel_unten():
    zeile = pk._kacheln_gba4(_eine_kachel())[0, 0]
    assert bytes(zeile) == bytes([0x1F, 0x32, 0x54, 0x76])


def test_kachelbytes_nes_und_game_boy():
    k = np.zeros((1, 8, 8), np.uint8)
    k[0, 0] = [3, 1, 2, 0, 0, 0, 0, 1]
    nes = pk._kacheln_nes(k).tobytes()
    gb = pk._kacheln_gb(k).tobytes()
    # Ebene 0 = 1100 0001, Ebene 1 = 1010 0000
    assert nes[0] == 0xC1 and nes[8] == 0xA0 and len(nes) == 16
    assert gb[0] == 0xC1 and gb[1] == 0xA0 and len(gb) == 16


def test_kachelbytes_snes_pce_und_master_system():
    k = np.zeros((1, 8, 8), np.uint8)
    k[0, 1, 0] = 0b1111  # Zeile 1, linker Pixel: alle vier Ebenen
    snes = pk._kacheln_paarweise(k, 4).tobytes()
    assert [i for i, b in enumerate(snes) if b] == [2, 3, 18, 19]
    assert all(snes[i] == 0x80 for i in (2, 3, 18, 19))
    sms = pk._kacheln_sms(k).tobytes()
    assert [i for i, b in enumerate(sms) if b] == [4, 5, 6, 7]
    k[0, 1, 0] = 0xFF
    snes8 = pk._kacheln_paarweise(k, 8).tobytes()
    assert [i for i, b in enumerate(snes8) if b] == [2, 3, 18, 19, 34, 35, 50, 51]


def _rgb(*werte):
    return np.array([werte], np.uint8)


def test_farbbytes_game_gear_rot_unten():
    farbe = _rgb(_stufe(4, 1), _stufe(4, 2), _stufe(4, 3))
    assert pk._farben_gg(farbe) == bytes([0x21, 0x03])


def test_farbbytes_mega_drive_bgr():
    farbe = _rgb(pk.MEGA_DRIVE_STUFEN[7], pk.MEGA_DRIVE_STUFEN[1], pk.MEGA_DRIVE_STUFEN[2])
    assert pk._farben_md(farbe) == bytes([0x04, 0x2E])


def test_farbbytes_sms_snes_pce():
    assert pk._farben_sms(_rgb(_stufe(2, 1), _stufe(2, 2), _stufe(2, 3))) == bytes([0x39])
    assert pk._farben_bgr555(_rgb(_stufe(5, 1), _stufe(5, 2), _stufe(5, 3))) == bytes([0x41, 0x0C])
    assert pk._farben_pce(_rgb(_stufe(3, 1), _stufe(3, 2), _stufe(3, 3))) == bytes([0x8B, 0x00])


def test_nes_schwarz_ist_0f_und_kleinste_nummer_sonst():
    farben = pk.nes_farben()
    assert pk.nes_nummern(farben[[0x0D, 0x0F, 0x1D]]).tolist() == [0x0F, 0x0F, 0x0F]
    assert pk.nes_nummern(farben[[0x20, 0x30]]).tolist() == [0x20, 0x20]
    assert pk.nes_nummern(farben[[0x16]]).tolist() == [0x16]


@pytest.mark.parametrize(
    ("kodierer", "rgb", "teil"),
    [
        (pk._farben_sms, (100, 0, 0), "Master System"),
        (pk._farben_md, (53, 0, 0), "Mega Drive"),
        (pk._farben_bgr555, (1, 0, 0), "Konsole"),
        (pk._farben_nes, (1, 2, 3), "NES"),
    ],
)
def test_fremde_farbe_ist_fehler(kodierer, rgb, teil):
    with pytest.raises(pk.PixelkornFehler, match=teil):
        kodierer(_rgb(*rgb))


def test_nes_attribute_bitlage():
    pal = np.zeros((15, 16), np.int64)
    pal[0, 0], pal[0, 1], pal[1, 0], pal[1, 1] = 0, 1, 2, 3
    pal[14, 15] = 2
    tabelle = pk._nes_attribute(pal)
    assert len(tabelle) == 64
    assert tabelle[0] == 0b11100100
    # Bereich (Zeile 14, Spalte 15) ist rechts oben im letzten Byte.
    assert tabelle[7 * 8 + 7] == 0b00001000


# --- Kacheln sammeln und spiegeln -------------------------------------------------------


def _gespiegelt():
    k = np.zeros((8, 8), np.uint8)
    k[1, 1:6] = k[2:7, 1] = 1
    return np.hstack([k, k[:, ::-1], k[::-1], k[::-1, ::-1], k])


def test_gespiegelte_kacheln_nur_einmal():
    satz, nummer, h, v = pk.kacheln_sammeln(_gespiegelt(), spiegeln=True)
    assert len(satz) == 1
    assert nummer.tolist() == [[0, 0, 0, 0, 0]]
    assert h.tolist() == [[0, 1, 0, 1, 0]]
    assert v.tolist() == [[0, 0, 1, 1, 0]]


def test_ohne_spiegeln_jede_variante_eigen():
    satz, nummer, h, v = pk.kacheln_sammeln(_gespiegelt(), spiegeln=False)
    assert len(satz) == 4
    assert nummer.tolist() == [[0, 1, 2, 3, 0]]
    assert not h.any() and not v.any()


@pytest.mark.parametrize(("kennung", "angabe"), [("nes", "nes:1"), ("pce", "pc-engine:1")])
def test_nes_und_pce_spiegeln_nicht(kennung, angabe):
    _m, bild, _p, _u, dateien = _dateien(kennung, angabe)
    _, _, h, v, _ = _karte_lesen(kennung, dateien, -(-bild.shape[0] // 8), -(-bild.shape[1] // 8))
    assert not h.any() and not v.any()


def test_snes_spiegelt_die_vier_muster():
    _m, bild, _p, _u, dateien = _dateien("snes", "snes:3")
    nummer, _pal, h, v, _ = _karte_lesen(
        "snes", dateien, -(-bild.shape[0] // 8), -(-bild.shape[1] // 8)
    )
    assert len(set(nummer[:4, 0].tolist())) == 1
    assert (h[:4, 0].tolist(), v[:4, 0].tolist()) == ([0, 1, 0, 1], [0, 0, 1, 1])


# --- Paletten- und Kartengröße ---------------------------------------------------------


@pytest.mark.parametrize(
    ("kennung", "angabe", "palette", "karte"),
    [
        ("nes", "nes:1", 16, 1024),
        ("sms", "master-system", 32, 32 * 24 * 2),
        ("gg", "game-gear", 64, 20 * 18 * 2),
        ("md", "mega-drive:1", 128, 40 * 28 * 2),
        ("snes", "snes:3", 256, 32 * 28 * 2),
        ("snes8", "snes:1", 512, 32 * 28 * 2),
        ("gbc", "game-boy-color", 64, 20 * 18),
        ("gba", "game-boy-advance:2", 512, 30 * 20 * 2),
        ("gba8", "game-boy-advance:1", 512, 30 * 20 * 2),
        ("pce", "pc-engine:2", 512, 64 * 30 * 2),
    ],
)
def test_groesse_von_palette_und_karte(kennung, angabe, palette, karte):
    _m, _b, _p, _u, dateien = _dateien(kennung, angabe)
    assert len(dateien[".pal"]) == palette
    assert len(dateien[".map"]) == karte


def test_wenige_unterpaletten_werden_mit_der_ersten_aufgefuellt():
    _profil, modus = _modus("snes:3")
    palette = np.array([[_stufe(5, i), 0, 0] for i in range(32)], np.uint8)
    up = np.array([np.arange(16), np.r_[0, np.arange(17, 32)]])
    bild = _deckend(palette[np.arange(64).reshape(8, 8) % 16])
    dateien = dict(pk.systemformat_dateien("snes", bild, palette, modus, None, "x", up))
    reihen = np.frombuffer(dateien[".pal"], "<u2").reshape(8, 16)
    assert reihen[1, 1] == 17
    assert (reihen[2:] == reihen[0]).all()


def test_256_farben_palette_aufgefuellt_und_grenze():
    _profil, modus = _modus("game-boy-advance:1")
    palette = np.array([[_stufe(5, i), 0, 0] for i in range(3)], np.uint8)
    bild = _deckend(palette[np.arange(64).reshape(8, 8) % 3])
    dateien = dict(pk.systemformat_dateien("gba8", bild, palette, modus))
    farben = np.frombuffer(dateien[".pal"], "<u2")
    assert len(farben) == 256 and (farben[3:] == farben[2]).all()
    zu_viele = np.zeros((257, 3), np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="256 Farben"):
        pk.systemformat_dateien("gba8", bild, zu_viele, modus)


# --- Fehlerwege und Hinweise ------------------------------------------------------------


@pytest.mark.parametrize(
    ("fehlt", "meldung"),
    [
        ("keine", "fehlen die Unterpaletten"),
        ("form", r"Form \d+ × 5 \(int64\); der Modus braucht 1 bis 8 Reihen mit je 16"),
        ("leer", r"Form 0 × 16"),
        ("zu_viele", r"Form 9 × 16"),
        ("typ", r"\(float64\)"),
        ("wahrheitswerte", r"\(bool\)"),
        ("index", r"die Palette hat nur 0 bis \d+"),
        ("negativ", r"verweisen auf Farbe -1 bis"),
    ],
)
def test_ungueltige_unterpaletten_sind_fehler(fehlt, meldung):
    modus, bild, palette, up = _ergebnis("snes:3")
    up = up.astype(np.int64)
    falsch = {
        "keine": None,
        "form": up[:, :5],
        "leer": up[:0],
        "zu_viele": np.vstack([up] * 9)[:9],
        "typ": up.astype(float),
        "wahrheitswerte": up.astype(bool),
        "index": np.where(up == up.max(), len(palette), up),
        "negativ": np.where(up == up.max(), -1, up),
    }[fehlt]
    with pytest.raises(pk.PixelkornFehler, match=meldung):
        pk.systemformat_dateien("snes", bild, palette, modus, None, "x", falsch)


def test_kachel_ausserhalb_der_unterpaletten_nennt_die_stelle():
    _profil, modus = _modus("snes:3")
    palette = np.array([[0, 0, 0], [255, 0, 0], [0, 255, 0], [0, 0, 255]], np.uint8)
    # Zwei Unterpaletten ohne gemeinsame Farbe; die Kachel bei (40, 16) mischt beide.
    up = np.array([[0] + [1] * 15, [2] + [3] * 15])
    nummern = np.zeros((24, 44), np.int64)
    nummern[16:24, 40:44] = 2
    nummern[17, 41] = 1
    with pytest.raises(pk.PixelkornFehler, match=r"Kachel bei \(40, 16\) passt in keine"):
        pk.systemformat_dateien("snes", _deckend(palette[nummern]), palette, modus, None, "", up)


def _verschiedene_kacheln(zahl, hoehe, breite):
    """Farbnummern 0/1 mit genau ``zahl`` verschiedenen Kacheln, auch unter Spiegeln:
    Jede Musterkachel trägt die Ecke oben links, ihre Nummer steht binär im Inneren;
    der Rest sind leere Kacheln (die letzte der ``zahl``)."""
    ty, tx = hoehe // 8, breite // 8
    assert zahl <= ty * tx
    nummern = np.zeros((hoehe, breite), np.int64)
    innen = np.argwhere(np.ones((6, 6), bool)) + 1
    for i in range(zahl - 1):
        y, x = 8 * (i // tx), 8 * (i % tx)
        nummern[y, x] = 1
        for bit, (r, c) in enumerate(innen):
            nummern[y + r, x + c] = (i >> bit) & 1
    if zahl == ty * tx:
        y, x = 8 * (ty - 1), 8 * (tx - 1)
        nummern[y, x] = 1
        nummern[y + 1 : y + 7, x + 1 : x + 7] = 1
    return nummern


def _einfache_unterpaletten(modus):
    if modus.kacheln is None:
        return None
    spalten = modus.kacheln.farben * (1 + len(modus.ableitungen))
    return np.array([[0] + [1] * (spalten - 1)])


def _kachelzahl_pruefen(kennung, angabe, zahl, hoehe, breite):
    _profil, modus = _modus(angabe)
    farben = pk.nes_farben()[[0x0F, 0x30]] if kennung == "nes" else np.array([[0] * 3, [255] * 3])
    bild = _deckend(farben[_verschiedene_kacheln(zahl, hoehe, breite)].astype(np.uint8))
    hinweise = []
    dateien = dict(
        pk.systemformat_dateien(
            kennung, bild, farben, modus, hinweise, "", _einfache_unterpaletten(modus)
        )
    )
    return [de for de, _ in hinweise if "verschiedene Kacheln" in de], dateien


@pytest.mark.parametrize(
    ("kennung", "angabe", "zahl", "hoehe", "breite", "hinweis"),
    [
        ("nes", "nes:1", 256, 240, 256, False),
        ("sms", "master-system", 448, 192, 256, False),
        ("sms", "master-system", 449, 192, 256, True),
        ("sms", "master-system", 512, 192, 256, True),
        ("gbc", "game-boy-color", 512, 256, 256, False),
        ("md", "mega-drive:1", 2048, 264, 512, False),
    ],
)
def test_kachelzahl_genau_an_der_grenze(kennung, angabe, zahl, hoehe, breite, hinweis):
    texte, dateien = _kachelzahl_pruefen(kennung, angabe, zahl, hoehe, breite)
    groesse = {"nes": 16, "sms": 32, "gbc": 16, "md": 32}[kennung]
    assert len(dateien[""]) == zahl * groesse
    if hinweis:
        (text,) = texte
        assert text == (
            f"{zahl} verschiedene Kacheln; Das Master System fasst höchstens 448 im Kachelspeicher."
        )
    else:
        assert texte == []


@pytest.mark.parametrize(
    ("kennung", "angabe", "zahl", "hoehe", "breite", "meldung"),
    [
        ("nes", "nes:1", 257, 240, 256, "257 verschiedene Kacheln; die Karte des NES kann nur 256"),
        ("sms", "master-system", 513, 192, 256, "die Karte des Master System kann nur 512"),
        ("gbc", "game-boy-color", 513, 256, 256, "die Karte des Game Boy Color kann nur 512"),
        ("md", "mega-drive:1", 2049, 264, 512, "die Karte des Mega Drive kann nur 2048"),
    ],
)
def test_ueber_dem_kartenfeld_ist_fehler(kennung, angabe, zahl, hoehe, breite, meldung):
    with pytest.raises(pk.PixelkornFehler, match=meldung):
        _kachelzahl_pruefen(kennung, angabe, zahl, hoehe, breite)


def test_ueber_dem_kartenfeld_pce_heisst_der():
    with pytest.raises(pk.PixelkornFehler, match="die Karte der PC Engine kann nur 4096"):
        _kachelzahl_pruefen("pce", "pc-engine:2", 4097, 8 * 65, 512)


def test_nes_feste_flaeche_kleiner_und_zu_gross():
    _profil, modus = _modus("nes:2")
    palette = pk.nes_farben()[[0x0F, 0x30]]
    up = np.array([[0, 1, 1, 1]])
    hinweise = []
    klein = _deckend(palette[np.zeros((224, 256), np.int64)])
    dateien = dict(pk.systemformat_dateien("nes", klein, palette, modus, hinweise, "", up))
    assert len(dateien[".map"]) == 1024
    assert pk.HINWEIS_FORMAT_KLEINER in hinweise
    gross = _deckend(palette[np.zeros((248, 256), np.int64)])
    with pytest.raises(pk.PixelkornFehler, match="größer"):
        pk.systemformat_dateien("nes", gross, palette, modus, None, "", up)


def test_auffuellen_auf_ganze_kacheln_mit_hinweis():
    hinweise = []
    vorlage = _kloetze(100, 90)
    modus, bild, palette, up = _ergebnis("snes:3", vorlage)
    h, w = bild.shape[:2]
    assert h % 8 or w % 8
    dateien = dict(pk.systemformat_dateien("snes", bild, palette, modus, hinweise, "", up))
    assert pk.HINWEIS_KACHELN_AUFGEFUELLT in hinweise
    # Der aufgefüllte Rand ist kein durchsichtiger Teil des Ergebnisses.
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND not in hinweise
    assert len(dateien[".map"]) == -(-h // 8) * -(-w // 8) * 2
    gelesen = _bild_lesen("snes", modus, dateien, -(-h // 8) * 8, -(-w // 8) * 8)
    assert np.array_equal(gelesen[:h, :w], bild[..., :3])
    hintergrund = palette[up[0, 0]]
    assert (gelesen[h:] == hintergrund).all() and (gelesen[:, w:] == hintergrund).all()


@pytest.mark.parametrize(
    ("kennung", "angabe", "hinweis"),
    [
        ("snes", "snes:3", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("snes8", "snes:1", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("nes", "nes:1", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("md", "mega-drive:1", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("gba", "game-boy-advance:2", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("gba8", "game-boy-advance:1", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("pce", "pc-engine:1", pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND),
        ("gbc", "game-boy-color", pk.HINWEIS_FORMAT_DURCHSICHTIG_KACHEL),
        ("sms", "master-system", pk.HINWEIS_FORMAT_DURCHSICHTIG_KACHEL),
        ("gg", "game-gear", pk.HINWEIS_FORMAT_DURCHSICHTIG_KACHEL),
    ],
)
def test_durchsichtig_wird_farbe_0_mit_passendem_hinweis(kennung, angabe, hinweis, tmp_path):
    modus, bild, palette, up = _ergebnis(angabe)
    loch = bild.copy()
    loch[:8, 8:16] = 0
    hinweise = []
    ziel = tmp_path / "x.chr"
    pk.systemformat_speichern(kennung, loch, palette, modus, ziel, hinweise, up)
    assert hinweis in hinweise
    dateien = {"": ziel.read_bytes()}
    for endung in pk._BEGLEITUNG[kennung]:
        dateien[endung] = ziel.with_suffix(endung).read_bytes()
    satz = _kacheln_lesen(kennung, dateien[""])
    nummer, *_ = _karte_lesen(kennung, dateien, -(-bild.shape[0] // 8), -(-bild.shape[1] // 8))
    assert (satz[nummer[0, 1]] == 0).all()


def test_unterpaletten_zuordnen_grundfarbe_vor_abgeleiteter():
    kacheln = pk.Kacheln(8, 8, 2, 2, 0)
    palette = np.array([[0, 0, 0], [10, 10, 10], [20, 20, 20]], np.uint8)
    # Spalte 1 ist die Grundfarbe 1, Spalte 2 (abgeleitet) wieder Farbe 1, Spalte 3 Farbe 2.
    up = np.array([[0, 1, 1, 2]])
    bild = _deckend(palette[np.array([[1] * 8] * 4 + [[2] * 8] * 4)])
    nummer, wahl, abgeleitet = pk.unterpaletten_zuordnen(bild, palette, up, kacheln)
    assert (nummer[:4] == 1).all() and not abgeleitet[:4].any()
    assert (nummer[4:] == 1).all() and abgeleitet[4:].all()
    assert (wahl == 0).all()


def test_unterpaletten_zuordnen_exakte_vor_abgeleiteter():
    kacheln = pk.Kacheln(8, 8, 2, 2, 0)
    palette = np.array([[0, 0, 0], [10, 10, 10], [20, 20, 20]], np.uint8)
    # Farbe 1 hat Unterpalette 0 nur abgeleitet (Spalte 2), Unterpalette 1 als Grundfarbe.
    up = np.array([[0, 2, 1, 2], [0, 1, 2, 2]])
    bild = _deckend(palette[np.ones((8, 8), np.int64)])
    nummer, wahl, abgeleitet = pk.unterpaletten_zuordnen(bild, palette, up, kacheln)
    assert (wahl == 1).all() and (nummer == 1).all() and not abgeleitet.any()


def test_unterpaletten_zuordnen_nimmt_die_erste_passende():
    kacheln = pk.Kacheln(8, 8, 3, 2, 0)
    palette = np.array([[0, 0, 0], [50, 50, 50], [90, 90, 90]], np.uint8)
    up = np.array([[0, 2], [0, 1], [1, 0]])
    bild = _deckend(palette[np.hstack([np.ones((8, 8), int), np.full((8, 8), 2)])])
    nummer, wahl, _ = pk.unterpaletten_zuordnen(bild, palette, up, kacheln)
    assert wahl[0, 0] == 1 and wahl[0, 8] == 0
    assert nummer[0, 0] == 1 and nummer[0, 8] == 1


# --- Game Boy Color: Bank-Bit, Game Boy Advance Bitmap ---------------------------------


def test_gbc_bank_bit_ab_kachel_256():
    _profil, modus = _modus("game-boy-color")
    palette = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    rng = np.random.default_rng(7)
    nummern = rng.integers(0, 2, (144, 160))
    up = np.array([[0, 1, 1, 1]])
    hinweise = []
    dateien = dict(
        pk.systemformat_dateien("gbc", _deckend(palette[nummern]), palette, modus, hinweise, "", up)
    )
    attr = np.frombuffer(dateien[".atr"], np.uint8)
    nummer, *_ = _karte_lesen("gbc", dateien, 18, 20)
    assert nummer.max() == 359
    assert ((attr >> 3 & 1) == (nummer.ravel() >= 256)).all()


def test_gba_bitmap_bytes_und_palette():
    _profil, modus = _modus("game-boy-advance:1")
    palette = np.array([[0, 0, 0], [_stufe(5, 31), 0, 0], [0, 0, _stufe(5, 1)]], np.uint8)
    nummern = np.zeros((10, 12), np.int64)
    nummern[0, 0], nummern[9, 11] = 1, 2
    hinweise = []
    (_, haupt), (endung, pal) = pk.systemformat_dateien(
        "gba-bitmap", _deckend(palette[nummern]), palette, modus, hinweise
    )
    assert len(haupt) == 240 * 160 and endung == ".pal" and len(pal) == 512
    assert haupt[0] == 1 and haupt[9 * 240 + 11] == 2 and haupt[240 * 160 - 1] == 0
    assert pal[:6] == bytes([0, 0, 0x1F, 0x00, 0x00, 0x04])
    assert pk.HINWEIS_FORMAT_KLEINER in hinweise
    with pytest.raises(pk.PixelkornFehler, match="größer"):
        pk.systemformat_dateien(
            "gba-bitmap", _deckend(palette[np.zeros((161, 10), int)]), palette, modus
        )
    with pytest.raises(pk.PixelkornFehler, match="256 Farben"):
        pk.systemformat_dateien(
            "gba-bitmap", _deckend(palette[nummern]), np.zeros((257, 3), np.uint8), modus
        )


# --- verarbeiten reicht die Unterpaletten heraus ----------------------------------------


def test_verarbeiten_reicht_unterpaletten_nur_bei_kacheln():
    _m, _b, palette, up = _ergebnis("snes:3")
    assert up.ndim == 2 and up.shape[1] == 16 and 1 <= len(up) <= 8
    assert up.max() < len(palette)
    *_, ohne = _ergebnis("snes:1")
    assert ohne is None


# --- Kommandozeile -----------------------------------------------------------------------


@pytest.fixture
def vorlage(tmp_path):
    pfad = tmp_path / "v.png"
    Image.fromarray(_kloetze(120, 160)).save(pfad)
    return pfad


@pytest.mark.parametrize(
    ("angabe", "endungen"),
    [
        ("snes:3", [".chr", ".map", ".pal"]),
        ("game-boy-color", [".atr", ".chr", ".map", ".pal"]),
        ("nes:1", [".chr", ".map", ".pal"]),
    ],
)
def test_cli_kacheln_mit_begleitdateien(vorlage, tmp_path, angabe, endungen, capsys):
    ziel = tmp_path / "bild.chr"
    assert pk.main([str(vorlage), "--profil", angabe, "-o", str(ziel)]) == 0
    namen = sorted(p.name for p in tmp_path.iterdir() if p.stem == "bild")
    assert namen == [f"bild{e}" for e in endungen]
    assert "Begleitdatei" in capsys.readouterr().err


def test_cli_gba_bitmap_ueber_format(vorlage, tmp_path):
    ziel = tmp_path / "bm.bin"
    assert (
        pk.main(
            [
                str(vorlage),
                "--profil",
                "game-boy-advance:1",
                "--format",
                "gba-bitmap",
                "-o",
                str(ziel),
            ]
        )
        == 0
    )
    assert len(ziel.read_bytes()) == 38400
    assert len(ziel.with_suffix(".pal").read_bytes()) == 512


def test_cli_endung_chr_waehlt_das_kachelformat(vorlage, tmp_path):
    ziel = tmp_path / "k.chr"
    assert pk.main([str(vorlage), "--profil", "game-boy-advance:1", "-o", str(ziel)]) == 0
    assert len(ziel.read_bytes()) % 64 == 0
    assert len(ziel.with_suffix(".map").read_bytes()) == 20 * 15 * 2


def test_cli_ergebnis_gleicht_der_dateien(vorlage, tmp_path):
    ziel = tmp_path / "s.chr"
    png = tmp_path / "s.png"
    assert pk.main([str(vorlage), "--profil", "snes:3", "-o", str(ziel)]) == 0
    assert pk.main([str(vorlage), "--profil", "snes:3", "-o", str(png)]) == 0
    _p, modus = _modus("snes:3")
    bild = np.asarray(Image.open(png).convert("RGB")).astype(np.int64)
    dateien = {"": ziel.read_bytes()}
    for endung in (".pal", ".map"):
        dateien[endung] = ziel.with_suffix(endung).read_bytes()
    gelesen = _bild_lesen("snes", modus, dateien, *bild.shape[:2])
    assert np.array_equal(gelesen, bild)


def test_gba_bitmap_durchsichtig_wird_farbe_0():
    modus, bild, palette, _up = _ergebnis("game-boy-advance:1")
    loch = bild.copy()
    loch[:8, 8:16] = 0
    hinweise = []
    dateien = dict(pk.systemformat_dateien("gba-bitmap", loch, palette, modus, hinweise, "x"))
    pixel = np.frombuffer(dateien[""], np.uint8).reshape(160, 240)
    assert (pixel[:8, 8:16] == 0).all()
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND in hinweise


def test_halbdurchsichtig_wird_deckend_mit_hinweis():
    modus, bild, palette, up = _ergebnis("snes:3")
    halb = bild.copy()
    halb[8:16, 0:8, 3] = 128
    hinweise = []
    dateien = dict(pk.systemformat_dateien("snes", halb, palette, modus, hinweise, "", up))
    assert pk.HINWEIS_FORMAT_DURCHSICHTIG_HINTERGRUND in hinweise
    h, w = bild.shape[:2]
    assert np.array_equal(_bild_lesen("snes", modus, dateien, h, w), bild[..., :3])


def test_teilweise_durchsichtige_kachel_mit_fremder_farbe_darunter():
    modus, bild, palette, up = _ergebnis("snes:3")
    teil = bild.copy()
    # Unter durchsichtigen Pixeln steht eine Farbe, die keine Unterpalette hat.
    teil[0:4, 8:16] = (1, 2, 3, 0)
    hinweise = []
    dateien = dict(pk.systemformat_dateien("snes", teil, palette, modus, hinweise, "", up))
    gelesen = _bild_lesen("snes", modus, dateien, *bild.shape[:2])
    assert np.array_equal(gelesen[4:8, 8:16], bild[4:8, 8:16, :3])
    assert (gelesen[0:4, 8:16] == palette[up[0, 0]]).all()


# --- Spiegeln in allen Formaten ---------------------------------------------------------


@pytest.mark.parametrize(
    ("kennung", "angabe"),
    [
        ("sms", "master-system"),
        ("gg", "game-gear"),
        ("md", "mega-drive:1"),
        ("snes", "snes:3"),
        ("snes8", "snes:1"),
        ("gbc", "game-boy-color"),
        ("gba", "game-boy-advance:2"),
        ("gba8", "game-boy-advance:1"),
    ],
)
def test_spiegelbits_in_allen_spiegelnden_formaten(kennung, angabe):
    _profil, modus = _modus(angabe)
    farben = np.array([[0] * 3, [255] * 3], np.uint8)
    # Muster, seine drei Spiegelbilder und eine symmetrische leere Kachel.
    nummern = np.hstack([_gespiegelt()[:, :32], np.zeros((8, 8), np.uint8)])
    bild = _deckend(farben[nummern])
    dateien = dict(
        pk.systemformat_dateien(
            kennung, bild, farben, modus, None, "", _einfache_unterpaletten(modus)
        )
    )
    nummer, _pal, h, v, _ = _karte_lesen(kennung, dateien, 1, 5)
    assert len(_kacheln_lesen(kennung, dateien[""])) == 2
    assert nummer.tolist() == [[0, 0, 0, 0, 1]]
    assert h.tolist() == [[0, 1, 0, 1, 0]]
    assert v.tolist() == [[0, 0, 1, 1, 0]]


# --- Format und Modus müssen zusammenpassen ----------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "kennung"),
    [
        ("snes:1", "snes"),
        ("snes:3", "snes8"),
        ("game-boy-advance:2", "gba-bitmap"),
        ("game-boy-advance:2", "gba8"),
        ("game-boy-advance:2", "sms"),
        ("snes:3", "nes"),
        ("nes:1", "snes"),
        ("game-boy-color", "gbc8"),
    ],
)
def test_falsches_kachelformat_zum_modus(angabe, kennung):
    profil, modus = _modus(angabe)
    with pytest.raises(pk.PixelkornFehler):
        pk.systemformat_finden(profil, modus, kennung)
    if kennung not in pk._FORMATE:
        return
    modus_, bild, palette, up = _ergebnis(angabe)
    with pytest.raises(pk.PixelkornFehler, match="passt nicht zum"):
        pk.systemformat_dateien(kennung, bild, palette, modus_, None, "x", up)


def test_cli_falsches_kachelformat(vorlage, tmp_path, capsys):
    ziel = tmp_path / "x.chr"
    argumente = [str(vorlage), "--profil", "snes:1", "--format", "snes", "-o", str(ziel)]
    assert pk.main(argumente) == 1
    assert "snes" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.png"]


# --- Farben ------------------------------------------------------------------------------


def test_nes_nummern_fuer_alle_64_farben():
    farben = pk.nes_farben()
    nummern = pk.nes_nummern(farben)
    assert np.array_equal(farben[nummern], farben)
    assert 0x0D not in nummern.tolist()
    schwarz = [n for n in range(64) if not farben[n].any()]
    assert all(nummern[n] == 0x0F for n in schwarz)


@pytest.mark.parametrize(
    ("kennung", "angabe"),
    [
        ("nes", "nes:1"),
        ("md", "mega-drive:1"),
        ("snes", "snes:3"),
        ("gba", "game-boy-advance:2"),
        ("pce", "pc-engine:1"),
    ],
)
def test_farbe_0_aller_unterpaletten_gleich(kennung, angabe):
    modus, *_rest, dateien = _dateien(kennung, angabe)
    farben = _farbe_lesen(kennung, dateien[".pal"]).reshape(
        modus.kacheln.unterpaletten, modus.kacheln.farben, 3
    )
    assert (farben[:, 0] == farben[0, 0]).all()


@pytest.mark.parametrize(
    ("kodierer", "rgb"), [(pk._farben_gg, (16, 0, 0)), (pk._farben_pce, (0, 30, 0))]
)
def test_fremde_farbe_gg_und_pce(kodierer, rgb):
    with pytest.raises(pk.PixelkornFehler, match="kann"):
        kodierer(np.array([rgb], np.uint8))


# --- Kommandozeile: Hinweise, vorhandene Dateien, Schreibfehler, mehrere Eingaben --------


def test_cli_zu_viele_kacheln_ist_fehler_und_laesst_nichts(tmp_path, capsys):
    rng = np.random.default_rng(5)
    rauschen = tmp_path / "r.png"
    Image.fromarray(rng.integers(0, 256, (240, 256, 3), np.uint8)).save(rauschen)
    ziel = tmp_path / "x.chr"
    argumente = [str(rauschen), "--profil", "nes:1", "--dithering", "floyd-steinberg"]
    assert pk.main([*argumente, "-o", str(ziel)]) == 1
    assert "die Karte des NES kann nur 256" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r.png"]


def test_cli_hinweis_aufgefuellt(vorlage, tmp_path, capsys):
    ziel = tmp_path / "x.chr"
    assert pk.main([str(vorlage), "--profil", "snes:3", "--breite", "90", "-o", str(ziel)]) == 0
    assert "auf ganze Kacheln aufgefüllt" in capsys.readouterr().err


def test_cli_vorhandene_begleitdatei_gibt_neuen_namen(vorlage, tmp_path, capsys):
    (tmp_path / "bild.map").write_bytes(b"alt")
    assert pk.main([str(vorlage), "--profil", "snes:3", "-o", str(tmp_path / "bild.chr")]) == 0
    namen = sorted(p.name for p in tmp_path.iterdir() if p.stem.startswith("bild"))
    assert namen == ["bild.map", "bild_2.chr", "bild_2.map", "bild_2.pal"]
    assert (tmp_path / "bild.map").read_bytes() == b"alt"


def test_gbc_ersetzen_der_dritten_datei_scheitert(tmp_path, monkeypatch):
    modus, bild, palette, up = _ergebnis("game-boy-color")
    ziel = tmp_path / "g.chr"
    for endung in (".chr", ".pal", ".map", ".atr"):
        ziel.with_suffix(endung).write_bytes(b"alt")
    echt = pk.os.replace

    def ersetzen(quelle, ziel_):
        if str(ziel_).endswith(".map"):
            raise PermissionError("gesperrt")
        echt(quelle, ziel_)

    monkeypatch.setattr(pk.os, "replace", ersetzen)
    with pytest.raises(pk.PixelkornFehler, match="g.map ließ sich nicht speichern") as fehler:
        pk.systemformat_speichern("gbc", bild, palette, modus, ziel, [], up)
    text = str(fehler.value)
    assert "g.chr" in text and "g.pal" in text
    assert ziel.with_suffix(".map").read_bytes() == ziel.with_suffix(".atr").read_bytes() == b"alt"
    assert ziel.read_bytes() != b"alt"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["g.atr", "g.chr", "g.map", "g.pal"]


def test_cli_zwei_eingaben_je_eigene_unterpaletten(tmp_path):
    eingaben = []
    for seed in (7, 8):
        pfad = tmp_path / f"v{seed}.png"
        Image.fromarray(_kloetze(120, 160, seed=seed)).save(pfad)
        eingaben.append(str(pfad))
    kacheln, pngs = tmp_path / "k", tmp_path / "p"
    kacheln.mkdir()
    pngs.mkdir()
    argumente = [*eingaben, "--profil", "snes:3"]
    assert pk.main([*argumente, "--format", "snes", "-o", str(kacheln)]) == 0
    assert pk.main([*argumente, "-o", str(pngs)]) == 0
    _p, modus = _modus("snes:3")
    for chr_pfad in sorted(kacheln.glob("*.chr")):
        bild = np.asarray(Image.open(pngs / f"{chr_pfad.stem}.png").convert("RGB"))
        dateien = {"": chr_pfad.read_bytes()}
        for endung in (".pal", ".map"):
            dateien[endung] = chr_pfad.with_suffix(endung).read_bytes()
        gelesen = _bild_lesen("snes", modus, dateien, *bild.shape[:2])
        assert np.array_equal(gelesen, bild)
    assert len(list(kacheln.glob("*.chr"))) == 2


@pytest.mark.parametrize(
    "zusatz",
    [
        {"dithering": "floyd-steinberg"},
        {"einzelpixel": True},
        {"umriss_farbe": (0, 0, 0)},
        {"transparenz_schwelle": 128},
    ],
)
@pytest.mark.parametrize(
    ("kennung", "angabe"),
    [("snes", "snes:3"), ("nes", "nes:1"), ("md", "mega-drive:1"), ("gba", "game-boy-advance:2")],
)
def test_kachelformat_nach_nachbearbeitung(kennung, angabe, zusatz):
    _profil, modus = _modus(angabe)
    vorlage = _kloetze(modus.hoehe, modus.breite)
    vorlage[40:80, 40:120, 3] = 0
    unterpaletten = []
    einstellungen = pk.Einstellungen(
        modus=modus, ziel_breite=modus.breite, ziel_hoehe=modus.hoehe, **zusatz
    )
    bild, palette = pk.verarbeiten(vorlage, einstellungen, unterpaletten_aus=unterpaletten)
    if kennung == "nes" and "dithering" in zusatz:
        # Dithering über das ganze Bild ergibt mehr Kacheln, als die NES-Karte fasst.
        with pytest.raises(pk.PixelkornFehler, match="kann nur 256"):
            pk.systemformat_dateien(kennung, bild, palette, modus, [], "", unterpaletten[0])
        return
    dateien = dict(pk.systemformat_dateien(kennung, bild, palette, modus, [], "", unterpaletten[0]))
    gelesen = _bild_lesen(kennung, modus, dateien, *bild.shape[:2])
    sichtbar = bild[..., 3] > 0
    assert np.array_equal(gelesen[sichtbar], bild[..., :3][sichtbar])

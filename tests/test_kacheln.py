"""Unterpaletten je Kachel (Etappe 6): Regel, Löser, Dithering, Umriss, Profile."""

import json

import numpy as np
import pytest

import pixelkern as pk

VERFAHREN = ["aus", "bayer4", "floyd-steinberg", "atkinson"]


def _profil(kennung):
    return next(p for p in pk.EINGEBAUTE_PROFILE if p.kennung == kennung)


def _modus(kacheln, bits=(3, 3, 3), breite=64, hoehe=48, **extra):
    return pk.Modus(
        "Kachelig",
        "Tiled",
        breite,
        hoehe,
        bits=bits,
        gleichzeitig=kacheln.gesamt,
        kacheln=kacheln,
        **extra,
    )


def _zufall(hoehe=48, breite=64, seed=3):
    rng = np.random.default_rng(seed)
    rgb = rng.integers(0, 256, (hoehe, breite, 3))
    return np.concatenate([rgb, np.full((hoehe, breite, 1), 255)], -1).astype(np.uint8)


def _verlauf(hoehe=48, breite=64):
    y, x = np.mgrid[0:hoehe, 0:breite]
    bild = np.zeros((hoehe, breite, 4), np.uint8)
    bild[..., 0] = x * 255 // max(breite - 1, 1)
    bild[..., 1] = y * 255 // max(hoehe - 1, 1)
    bild[..., 2] = (x + y) * 4 % 256
    bild[..., 3] = 255
    return bild


def _mitschreiben(monkeypatch):
    """Hält fest, welche Unterpaletten ``verarbeiten`` gewählt hat."""
    gewaehlt = []
    echt = pk.kacheln_waehlen

    def kacheln_waehlen(*a, **k):
        ergebnis = echt(*a, **k)
        gewaehlt.append(ergebnis)
        return ergebnis

    monkeypatch.setattr(pk, "kacheln_waehlen", kacheln_waehlen)
    return gewaehlt


def _regel_eingehalten(bild, palette, unterpaletten, kacheln):
    """Unabhängige Prüfung: Zeigt jede Kachel nur Farben einer einzigen Unterpalette?"""
    saetze = [{tuple(palette[i]) for i in u} for u in unterpaletten]
    sichtbar = bild[..., 3] > 0
    h, w = bild.shape[:2]
    for y in range(0, h, kacheln.hoehe):
        for x in range(0, w, kacheln.breite):
            feld = bild[y : y + kacheln.hoehe, x : x + kacheln.breite, :3]
            maske = sichtbar[y : y + kacheln.hoehe, x : x + kacheln.breite]
            farben = {tuple(f) for f in feld[maske]}
            if not any(farben <= satz for satz in saetze):
                return False
    return True


def _aufbau_stimmt(palette, unterpaletten, modus):
    kacheln = modus.kacheln
    breite = kacheln.farben * (1 + len(modus.ableitungen))
    assert unterpaletten.shape == (kacheln.unterpaletten, breite)
    gemeinsam = unterpaletten[:, : kacheln.gemeinsam]
    assert (gemeinsam == gemeinsam[0]).all()
    # Darstellbar müssen die Grundfarben sein; Schatten und Licht liegen außerhalb.
    grund = palette[unterpaletten[:, : kacheln.farben].ravel()]
    assert (pk.farben_einrasten(grund, modus) == grund).all()
    return True


REGELN = [
    pk.Kacheln(8, 8, 4, 4, 1),
    pk.Kacheln(8, 8, 2, 4),
    pk.Kacheln(16, 16, 4, 4, 1),
    pk.Kacheln(4, 8, 3, 2),
]


@pytest.mark.parametrize("verfahren", VERFAHREN)
@pytest.mark.parametrize("kacheln", REGELN, ids=str)
def test_regel_gilt_fuer_alle_verfahren(monkeypatch, kacheln, verfahren):
    gewaehlt = _mitschreiben(monkeypatch)
    modus = _modus(kacheln)
    e = pk.Einstellungen(ziel_breite=45, modus=modus, dithering=verfahren)
    ergebnis, palette = pk.verarbeiten(_zufall(), e)
    pal, unter = gewaehlt[-1]
    assert _aufbau_stimmt(pal, unter, modus)
    assert _regel_eingehalten(ergebnis, pal, unter, kacheln)
    assert len(palette) <= kacheln.gesamt


@pytest.mark.parametrize("verfahren", ["aus", "floyd-steinberg"])
def test_shadow_highlight_je_kachel(monkeypatch, verfahren):
    gewaehlt = _mitschreiben(monkeypatch)
    modus = _profil("mega-drive").modi[3]
    assert modus.ableitungen and modus.kacheln == pk.Kacheln(8, 8, 4, 16, 1)
    e = pk.Einstellungen(ziel_breite=64, modus=modus, dithering=verfahren)
    ergebnis, _ = pk.verarbeiten(_verlauf(96, 128), e)
    pal, unter = gewaehlt[-1]
    assert _aufbau_stimmt(pal, unter, modus)
    assert _regel_eingehalten(ergebnis, pal, unter, modus.kacheln)
    # Schatten und Licht gehören zur Unterpalette: Ihre Grundfarben liegen vorn.
    grund = pal[unter[0, :16]]
    for t, tabelle in enumerate(modus.ableitungen):
        abgeleitet = pal[unter[0, 16 * (t + 1) : 16 * (t + 2)]]
        assert (tabelle[grund] == abgeleitet).all()


@pytest.mark.parametrize("erweitern", [False, True])
@pytest.mark.parametrize("kacheln", [pk.Kacheln(8, 8, 4, 4, 1), pk.Kacheln(8, 8, 2, 4)], ids=str)
def test_filter_und_umriss_halten_die_regel(monkeypatch, kacheln, erweitern):
    gewaehlt = _mitschreiben(monkeypatch)
    modus = _modus(kacheln)
    bild = _zufall(seed=9)
    bild[:12, :20, 3] = 0
    e = pk.Einstellungen(
        ziel_breite=64 - 2 * erweitern,
        modus=modus,
        dithering="floyd-steinberg",
        einzelpixel=True,
        umriss_farbe=(255, 0, 0),
        umriss_erweitern=erweitern,
    )
    ergebnis, _ = pk.verarbeiten(bild, e)
    assert ergebnis.shape[1] == 64
    pal, unter = gewaehlt[-1]
    rot = int(np.flatnonzero((pal == (255, 0, 0)).all(1))[0])
    if kacheln.gemeinsam:
        assert (unter[:, 0] == rot).all()
    else:
        assert all(rot in u for u in unter)
    assert _regel_eingehalten(ergebnis, pal, unter, kacheln)


def test_umriss_braucht_einen_platz():
    modus = _modus(pk.Kacheln(8, 8, 4, 1))
    e = pk.Einstellungen(modus=modus, umriss_farbe=(255, 0, 0))
    with pytest.raises(pk.PixelkornFehler, match="zu wenig für den Umriss"):
        pk.verarbeiten(_zufall(), e)


def test_zwei_farbwelten_werden_getrennt():
    # Links nur Rottöne, rechts nur Blautöne: Jede Hälfte bekommt ihre Unterpalette und
    # wird genau getroffen.
    modus = _modus(pk.Kacheln(8, 8, 2, 2), bits=(8, 8, 8), breite=32, hoehe=16)
    bild = np.zeros((16, 32, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, :16, :3] = (200, 20, 20)
    bild[::2, :16, :3] = (90, 0, 0)
    bild[:, 16:, :3] = (20, 20, 200)
    bild[::2, 16:, :3] = (0, 0, 90)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    ergebnis = pk.dithern(bild, palette, "aus", 1.0, erlaubt)
    assert (ergebnis == bild).all()


def test_gemeinsame_farbe_gilt_fuer_alle_kacheln():
    # Jede Kachel zeigt Schwarz und eine eigene Farbe: Schwarz wird die gemeinsame Farbe.
    modus = _modus(pk.Kacheln(8, 8, 3, 2, 1), bits=(8, 8, 8), breite=24, hoehe=8)
    bild = np.zeros((8, 24, 4), np.uint8)
    bild[..., 3] = 255
    for i, farbe in enumerate([(220, 0, 0), (0, 220, 0), (0, 0, 220)]):
        bild[1::2, 8 * i : 8 * i + 8, :3] = farbe
    palette, unter = pk.kacheln_waehlen(bild, modus)
    assert (palette[unter[:, 0]] == 0).all()
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    assert (pk.dithern(bild, palette, "aus", 1.0, erlaubt) == bild).all()


def test_gleiche_eingabe_gleiches_ergebnis():
    modus = _modus(pk.Kacheln(8, 8, 4, 4, 1))
    e = pk.Einstellungen(modus=modus, dithering="atkinson", seed=5)
    a = pk.verarbeiten(_zufall(), e)
    b = pk.verarbeiten(_zufall(), e)
    assert (a[0] == b[0]).all() and (a[1] == b[1]).all()


def test_eingabe_bleibt_unveraendert():
    bild = _zufall()
    kopie = bild.copy()
    modus = _modus(pk.Kacheln(8, 8, 4, 4, 1))
    palette, unter = pk.kacheln_waehlen(bild, modus)
    pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    assert (bild == kopie).all()


def test_durchsichtige_kacheln_zaehlen_nicht():
    modus = _modus(pk.Kacheln(8, 8, 2, 2), bits=(8, 8, 8), breite=16, hoehe=8)
    bild = np.zeros((8, 16, 4), np.uint8)
    bild[:, :8] = (250, 250, 0, 255)
    bild[:, 8:] = (0, 0, 255, 0)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    assert not (palette == (0, 0, 255)).all(1).any()
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    assert erlaubt.shape == (8, 16, 2)


def test_ganz_durchsichtiges_bild():
    bild = np.zeros((8, 8, 4), np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren"):
        pk.kacheln_waehlen(bild, _modus(pk.Kacheln(8, 8, 2, 2)))


@pytest.mark.parametrize("form", [(1, 1), (3, 5), (8, 8)])
def test_weniger_kacheln_als_unterpaletten(form):
    modus = _modus(pk.Kacheln(8, 8, 16, 4, 1))
    bild = _zufall(*form)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    assert unter.shape == (16, 4)
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    ergebnis = pk.dithern(bild, palette, "floyd-steinberg", 1.0, erlaubt)
    assert _regel_eingehalten(ergebnis, palette, unter, modus.kacheln)


def test_ohne_kachelregel():
    modus = pk.Modus("M", "M", 64, 48, bits=(3, 3, 3), gleichzeitig=16)
    with pytest.raises(pk.PixelkornFehler, match="keine Kachelregel"):
        pk.kacheln_waehlen(_zufall(), modus)


@pytest.mark.parametrize(
    "unter",
    [
        np.array([0, 1]),
        np.zeros((0, 2), np.intp),
        np.zeros((2, 0), np.intp),
        np.array([[0, 1.0]]),
        np.array([[0, -1]]),
        np.array([[0, 99]]),
        [[0, 1]],
    ],
    ids=["flach", "leer", "ohne_farben", "kommazahl", "negativ", "zu_gross", "liste"],
)
def test_unterpaletten_werden_geprueft(unter):
    palette = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="Unterpaletten passen nicht"):
        pk.kacheln_farben(_zufall(8, 8), palette, unter, pk.Kacheln(8, 8, 1, 2))


@pytest.mark.parametrize(
    "kacheln",
    [
        pk.Kacheln(0, 8, 2, 4),
        pk.Kacheln(8, 65, 2, 4),
        pk.Kacheln(8, 8, 0, 4),
        pk.Kacheln(8, 8, 65, 1),
        pk.Kacheln(8, 8, 1, 0),
        pk.Kacheln(8, 8, 1, 257),
        pk.Kacheln(8, 8, 2, 4, 4),
        pk.Kacheln(8, 8, 2, 4, -1),
        pk.Kacheln(8.0, 8, 2, 4),
        pk.Kacheln(8, 8, True, 4),
    ],
    ids=str,
)
def test_ungueltige_kachelregel(kacheln):
    with pytest.raises(pk.PixelkornFehler):
        pk.kacheln_pruefen(kacheln, 8)


def test_gleichzeitig_muss_zur_regel_passen():
    with pytest.raises(pk.PixelkornFehler, match="zeigt der Modus 13 Farben"):
        pk.Modus(
            "M", "M", 64, 48, bits=(3, 3, 3), gleichzeitig=16, kacheln=pk.Kacheln(8, 8, 4, 4, 1)
        )


def test_zu_aufwendig_fuer_die_aufloesung():
    kacheln = pk.Kacheln(8, 8, 16, 16)
    grenze = pk.MAX_KACHEL_RECHNUNG // (16 * 16)
    pk.kacheln_pruefen(kacheln, 256, pixel=grenze)
    with pytest.raises(pk.PixelkornFehler, match="zu aufwendig"):
        pk.kacheln_pruefen(kacheln, 256, pixel=grenze + 1)
    with pytest.raises(pk.PixelkornFehler, match="zu aufwendig"):
        pk.kacheln_pruefen(kacheln, 256, ableitungen=1, pixel=grenze // 2 + 1)


def test_kachelregel_nicht_mit_fester_palette():
    palette = np.array([[0, 0, 0], [255, 255, 255]], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="farbraum oder bits"):
        pk.Modus("M", "M", 64, 48, palette=palette, kacheln=pk.Kacheln(8, 8, 1, 2))


def test_beschreibung_in_beiden_sprachen():
    kacheln = pk.Kacheln(8, 8, 4, 16, 1)
    assert kacheln.gesamt == 61
    assert kacheln.beschreibung("de") == (
        "Kacheln 8 × 8, 4 Unterpaletten mit je 16 Farben, davon 1 für alle gemeinsam"
    )
    assert kacheln.beschreibung("en") == (
        "tiles 8 × 8, 4 subpalettes of 16 colours each, 1 of them shared by all"
    )
    assert pk.Kacheln(8, 8, 2, 16).beschreibung("de") == (
        "Kacheln 8 × 8, 2 Unterpaletten mit je 16 Farben"
    )


def test_festgehaltene_zentren_bleiben_stehen():
    rng = np.random.default_rng(1)
    punkte = rng.random((200, 3))
    gewicht = np.ones(200)
    # Das feste Zentrum liegt mitten in den Punkten und würde ohne Halt wandern.
    start = np.array([[0.1, 0.1, 0.1], [0.5, 0.5, 0.5], [0.8, 0.8, 0.8]])
    ergebnis = pk._kmeans_schleife(punkte, gewicht, start.copy(), 20, fest=1)
    assert (ergebnis[0] == start[0]).all()
    assert not (ergebnis[1:] == start[1:]).all()
    frei = pk._kmeans_schleife(punkte, gewicht, start.copy(), 20)
    assert not (frei[0] == start[0]).all()


KACHELMODI = {
    "nes": pk.Kacheln(16, 16, 4, 4, 1),
    "master-system": pk.Kacheln(8, 8, 2, 16),
    "game-gear": pk.Kacheln(8, 8, 2, 16),
    "mega-drive": pk.Kacheln(8, 8, 4, 16, 1),
    "pc-engine": pk.Kacheln(8, 8, 16, 16, 1),
    "snes": pk.Kacheln(8, 8, 8, 16, 1),
    "game-boy-color": pk.Kacheln(8, 8, 8, 4),
    "game-boy-advance": pk.Kacheln(8, 8, 16, 16, 1),
}


def test_eingebaute_kachelregeln():
    for profil in pk.EINGEBAUTE_PROFILE:
        regeln = {m.kacheln for m in profil.modi} - {None}
        assert regeln == ({KACHELMODI[profil.kennung]} if profil.kennung in KACHELMODI else set())
        for modus in profil.modi:
            if modus.kacheln is not None:
                assert modus.gleichzeitig == modus.kacheln.gesamt
    # SNES und GBA behalten ihre Modi mit 256 freien Farben vorn.
    assert [m.kacheln for m in _profil("snes").modi[:2]] == [None, None]
    assert _profil("game-boy-advance").modi[0].kacheln is None
    assert all(m.kacheln is None for m in _profil("neo-geo").modi)


def test_pc_engine_mit_neun_bit_farben():
    profil = _profil("pc-engine")
    assert [(m.breite, m.hoehe, m.bits) for m in profil.modi] == [
        (256, 224, (3, 3, 3)),
        (512, 240, (3, 3, 3)),
    ]
    assert "nicht gemessen" in profil.herkunft
    assert "not measured" in profil.herkunft_en


@pytest.mark.parametrize("kennung", ["nes:1", "game-boy-color:1"])
def test_profil_haelt_die_regel(monkeypatch, kennung):
    gewaehlt = _mitschreiben(monkeypatch)
    modus = pk.profil_finden(kennung)[1]
    e = pk.Einstellungen(ziel_breite=96, modus=modus, dithering="floyd-steinberg")
    ergebnis, _ = pk.verarbeiten(_verlauf(120, 160), e)
    pal, unter = gewaehlt[-1]
    assert _aufbau_stimmt(pal, unter, modus)
    assert _regel_eingehalten(ergebnis, pal, unter, modus.kacheln)


def _datei(kacheln, **modus):
    return {
        "format": 1,
        "name": "K",
        "modi": [{"breite": 64, "hoehe": 48, "bits": [3, 3, 3], "kacheln": kacheln, **modus}],
    }


def test_profildatei_mit_kacheln_hin_und_zurueck(tmp_path):
    modus = _modus(pk.Kacheln(8, 8, 4, 16, 1))
    profil = pk.Profil("kachelig", "Kachelig", "Kachelig", "–", "–", (modus,))
    pfad = tmp_path / "kachelig.json"
    pk.profil_speichern(profil, pfad)
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    assert daten["modi"][0]["kacheln"] == {
        "breite": 8, "hoehe": 8, "unterpaletten": 4, "farben": 16, "gemeinsam": 1
    }  # fmt: skip
    geladen = pk.profil_laden(pfad).modi[0]
    assert geladen.kacheln == modus.kacheln
    assert geladen.gleichzeitig == 61


def test_vorgabe_gemeinsam_wird_nicht_geschrieben():
    daten = pk.kacheln_als_daten(pk.Kacheln(8, 8, 2, 16))
    assert daten == {"breite": 8, "hoehe": 8, "unterpaletten": 2, "farben": 16}


def test_gleichzeitig_folgt_aus_der_regel():
    regel = {"breite": 8, "hoehe": 8, "unterpaletten": 2, "farben": 16}
    assert pk.profil_aus_daten(_datei(regel), "k").modi[0].gleichzeitig == 32
    assert pk.profil_aus_daten(_datei(regel, gleichzeitig=32), "k").modi[0].gleichzeitig == 32
    with pytest.raises(pk.PixelkornFehler, match="zeigt der Modus 32 Farben"):
        pk.profil_aus_daten(_datei(regel, gleichzeitig=16), "k")


@pytest.mark.parametrize(
    "kacheln",
    [
        [8, 8, 2, 16],
        {"breite": 8, "hoehe": 8, "unterpaletten": 2},
        {"breite": 8, "hoehe": 8, "unterpaletten": "2", "farben": 16},
        {"breite": 8, "hoehe": 8, "unterpaletten": 2, "farben": 16, "gemeinsame": 1},
        {"breite": 8, "hoehe": 8, "unterpaletten": 2, "farben": 16, "gemeinsam": 16},
        {"breite": 8, "hoehe": 8, "unterpaletten": 32, "farben": 16},
    ],
    ids=["liste", "farben_fehlt", "text", "tippfehler", "alle_gemeinsam", "ueber_256"],
)
def test_ungueltige_kacheln_in_der_datei(kacheln):
    with pytest.raises(pk.PixelkornFehler):
        pk.profil_aus_daten(_datei(kacheln), "k")


def test_kacheln_mit_fester_palette_in_der_datei():
    daten = {
        "format": 1,
        "name": "K",
        "modi": [{"breite": 64, "hoehe": 48, "palette": ["000000", "ffffff"],
                  "kacheln": {"breite": 8, "hoehe": 8, "unterpaletten": 1, "farben": 2}}],
    }  # fmt: skip
    with pytest.raises(pk.PixelkornFehler, match="farbraum oder bits"):
        pk.profil_aus_daten(daten, "k")


def test_ohne_ableitungen_behaelt_die_kachelregel():
    kopie = pk.ohne_ableitungen(_profil("mega-drive"))
    assert all(m.kacheln == KACHELMODI["mega-drive"] for m in kopie.modi)


def test_cli_nennt_die_kachelregel(capsys):
    with pytest.raises(SystemExit):
        pk.main(["--profile"])
    ausgabe = capsys.readouterr().out
    assert (
        "nes:1  256 × 240, 13 aus 54 Farben  (Kacheln 16 × 16, 4 Unterpaletten mit je 4 Farben, "
        "davon 1 für alle gemeinsam)"
    ) in ausgabe
    assert "snes:1  256 × 224, 256 aus 32768 Farben\n" in ausgabe


def test_kosten_in_streifen_gleich_wie_am_stueck(monkeypatch):
    modus = _modus(pk.Kacheln(8, 8, 4, 4, 1))
    bild = _zufall(seed=11)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    am_stueck = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    monkeypatch.setattr(pk, "_STREIFEN_PIXEL", 7)
    assert (pk.kacheln_farben(bild, palette, unter, modus.kacheln) == am_stueck).all()
    assert pk.kacheln_waehlen(bild, modus)[1].tolist() == unter.tolist()


def _welten_bild():
    """4 × 4 Kacheln aus vier Farbwelten zu je drei Farben; jede Kachel mischt sie anders,
    sodass es mehr verschiedene Kachelmittel als Unterpaletten gibt."""
    welten = [
        [(0, 0, 0), (200, 30, 30), (250, 160, 160)],
        [(0, 60, 0), (40, 200, 40), (180, 250, 180)],
        [(0, 0, 80), (40, 40, 220), (170, 170, 250)],
        [(90, 80, 0), (230, 210, 30), (250, 250, 200)],
    ]
    bild = np.zeros((32, 32, 4), np.uint8)
    bild[..., 3] = 255
    for ky in range(4):
        for kx in range(4):
            a, b, c = welten[(ky * 4 + kx) % 4]
            feld = bild[ky * 8 : ky * 8 + 8, kx * 8 : kx * 8 + 8]
            feld[..., :3] = a
            feld[: 1 + ky + kx, :, :3] = b
            feld[:, : 1 + (kx * 3 + ky) % 6, :3] = c
    return bild


def test_vier_farbwelten_werden_genau_getroffen():
    modus = _modus(pk.Kacheln(8, 8, 4, 3), bits=(8, 8, 8), breite=32, hoehe=32)
    bild = _welten_bild()
    palette, unter = pk.kacheln_waehlen(bild, modus)
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    assert (pk.dithern(bild, palette, "aus", 1.0, erlaubt) == bild).all()


def _fehler(ergebnis, bild):
    a = pk.srgb_zu_oklab(ergebnis[..., :3].reshape(-1, 3))
    b = pk.srgb_zu_oklab(bild[..., :3].reshape(-1, 3))
    return float(((a - b) ** 2).sum(1).mean())


def test_unterpaletten_schlagen_eine_palette_und_runden_helfen(monkeypatch):
    modus = _modus(pk.Kacheln(8, 8, 4, 4), bits=(8, 8, 8), breite=64, hoehe=64)
    bild = _verlauf(64, 64)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    mit = pk.dithern(
        bild, palette, "aus", 1.0, pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    )
    eine = pk.dithern(bild, pk.kmeans_palette(bild, 4), "aus")
    assert _fehler(mit, bild) < 0.5 * _fehler(eine, bild)
    monkeypatch.setattr(pk, "_KACHEL_RUNDEN", 1)
    palette1, unter1 = pk.kacheln_waehlen(bild, modus)
    erlaubt1 = pk.kacheln_farben(bild, palette1, unter1, modus.kacheln)
    assert _fehler(mit, bild) < _fehler(pk.dithern(bild, palette1, "aus", 1.0, erlaubt1), bild)


@pytest.mark.parametrize(("einzelpixel", "mit_umriss"), [(True, False), (False, True)])
def test_zweiter_durchgang_fuer_filter_oder_umriss(monkeypatch, einzelpixel, mit_umriss):
    aufrufe = []
    echt = pk.kacheln_farben
    monkeypatch.setattr(pk, "kacheln_farben", lambda *a: aufrufe.append(1) or echt(*a))
    gewaehlt = _mitschreiben(monkeypatch)
    modus = _modus(pk.Kacheln(8, 8, 4, 4, 1))
    bild = _zufall(seed=4)
    bild[:12, :20, 3] = 0
    e = pk.Einstellungen(
        modus=modus,
        einzelpixel=einzelpixel,
        umriss_farbe=(255, 0, 0) if mit_umriss else None,
    )
    ergebnis, _ = pk.verarbeiten(bild, e)
    assert len(aufrufe) == 2
    pal, unter = gewaehlt[-1]
    assert _regel_eingehalten(ergebnis, pal, unter, modus.kacheln)


def test_ohne_filter_und_umriss_ein_durchgang(monkeypatch):
    aufrufe = []
    echt = pk.kacheln_farben
    monkeypatch.setattr(pk, "kacheln_farben", lambda *a: aufrufe.append(1) or echt(*a))
    pk.verarbeiten(_zufall(), pk.Einstellungen(modus=_modus(pk.Kacheln(8, 8, 4, 4, 1))))
    assert len(aufrufe) == 1


def test_zwei_gemeinsame_farben():
    modus = _modus(pk.Kacheln(8, 8, 3, 4, 2), bits=(8, 8, 8), breite=24, hoehe=8)
    bild = np.zeros((8, 24, 4), np.uint8)
    bild[..., 3] = 255
    bild[::2, :, :3] = 255
    for i, farbe in enumerate([(220, 0, 0), (0, 220, 0), (0, 0, 220)]):
        bild[1::4, 8 * i : 8 * i + 8, :3] = farbe
    palette, unter = pk.kacheln_waehlen(bild, modus)
    gemeinsam = [tuple(int(v) for v in palette[i]) for i in unter[0, :2]]
    assert (255, 255, 255) in gemeinsam
    assert len(set(gemeinsam)) == 2
    assert (unter[:, :2] == unter[0, :2]).all()
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    assert (pk.dithern(bild, palette, "aus", 1.0, erlaubt) == bild).all()
    # Mit Umriss ist er die erste gemeinsame Farbe, die zweite wählt der Löser.
    palette, unter = pk.kacheln_waehlen(bild, modus, umriss=(255, 0, 0))
    assert (palette[unter[:, 0]] == (255, 0, 0)).all()
    assert (unter[:, 1] == unter[0, 1]).all()


def test_shadow_highlight_mit_umriss(monkeypatch):
    gewaehlt = _mitschreiben(monkeypatch)
    modus = _profil("mega-drive").modi[3]
    e = pk.Einstellungen(
        ziel_breite=64,
        modus=modus,
        dithering="floyd-steinberg",
        einzelpixel=True,
        umriss_farbe=(255, 0, 0),
    )
    bild = _verlauf(96, 128)
    bild[:20, :30, 3] = 0
    ergebnis, _ = pk.verarbeiten(bild, e)
    pal, unter = gewaehlt[-1]
    rot = pk.farben_einrasten(np.array([[255, 0, 0]], np.uint8), modus)[0]
    assert (pal[unter[:, 0]] == rot).all()
    grund = pal[unter[0, :16]]
    assert (modus.ableitungen[0][grund] == pal[unter[0, 16:32]]).all()
    assert _regel_eingehalten(ergebnis, pal, unter, modus.kacheln)


@pytest.mark.parametrize(
    ("kacheln", "umriss"),
    [
        (pk.Kacheln(8, 8, 4, 2), (255, 0, 0)),
        (pk.Kacheln(8, 8, 4, 2, 1), (255, 0, 0)),
        (pk.Kacheln(8, 8, 2, 1), None),
        (pk.Kacheln(8, 8, 2, 2, 1), None),
        (pk.Kacheln(8, 8, 1, 4), None),
    ],
    ids=str,
)
def test_knappe_plaetze(kacheln, umriss):
    modus = _modus(kacheln)
    bild = _zufall()
    palette, unter = pk.kacheln_waehlen(bild, modus, umriss=umriss)
    assert unter.shape == (kacheln.unterpaletten, kacheln.farben)
    erlaubt = pk.kacheln_farben(bild, palette, unter, kacheln)
    ergebnis = pk.dithern(bild, palette, "floyd-steinberg", 1.0, erlaubt)
    assert _regel_eingehalten(ergebnis, palette, unter, kacheln)
    assert len({tuple(f) for f in ergebnis[..., :3].reshape(-1, 3)}) <= kacheln.gesamt


def test_einfarbiges_bild():
    modus = _modus(pk.Kacheln(8, 8, 4, 4, 1))
    bild = np.zeros((16, 16, 4), np.uint8)
    bild[...] = (100, 150, 200, 255)
    ergebnis, palette = pk.verarbeiten(bild, pk.Einstellungen(modus=modus))
    farbe = pk.farben_einrasten(np.array([[100, 150, 200]], np.uint8), modus)[0]
    assert (ergebnis[..., :3] == farbe).all()
    assert len(palette) == 1


ALLE_KACHELMODI = [
    f"{p.kennung}:{i}"
    for p in pk.EINGEBAUTE_PROFILE
    for i, m in enumerate(p.modi, 1)
    if m.kacheln is not None
]


@pytest.mark.parametrize("kennung", ALLE_KACHELMODI)
def test_jeder_eingebaute_kachelmodus(monkeypatch, kennung):
    gewaehlt = _mitschreiben(monkeypatch)
    modus = pk.profil_finden(kennung)[1]
    e = pk.Einstellungen(ziel_breite=48, modus=modus, dithering="bayer4")
    ergebnis, _ = pk.verarbeiten(_verlauf(60, 80), e)
    pal, unter = gewaehlt[-1]
    assert _aufbau_stimmt(pal, unter, modus)
    assert _regel_eingehalten(ergebnis, pal, unter, modus.kacheln)


def test_rechenlimit_gilt_fuer_den_modus():
    kacheln = pk.Kacheln(8, 8, 16, 16)
    pk.Modus("M", "M", 1024, 1024, bits=(3, 3, 3), gleichzeitig=256, kacheln=kacheln)
    with pytest.raises(pk.PixelkornFehler, match="zu aufwendig"):
        pk.Modus("M", "M", 1024, 1025, bits=(3, 3, 3), gleichzeitig=256, kacheln=kacheln)
    daten = _datei(
        {"breite": 8, "hoehe": 8, "unterpaletten": 16, "farben": 16}, breite=2048, hoehe=1024
    )
    with pytest.raises(pk.PixelkornFehler, match="zu aufwendig"):
        pk.profil_aus_daten(daten, "k")


def test_seed_kommt_beim_loeser_an(monkeypatch):
    seeds = []
    echt = pk.kacheln_waehlen

    def kacheln_waehlen(bild, modus, seed=0, umriss=None):
        seeds.append(seed)
        return echt(bild, modus, seed, umriss)

    monkeypatch.setattr(pk, "kacheln_waehlen", kacheln_waehlen)
    pk.verarbeiten(_zufall(), pk.Einstellungen(modus=_modus(pk.Kacheln(8, 8, 4, 4)), seed=7))
    assert seeds == [7]


def test_gemeinsame_farben_nie_doppelt():
    # Mehr gemeinsame Plätze als Kandidaten der groben Palette.
    kacheln = pk.Kacheln(8, 8, 2, 40, 35)
    modus = _modus(kacheln, bits=(8, 8, 8), breite=64, hoehe=64)
    bild = _zufall(64, 64, seed=3)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    gemeinsam = unter[0, :35]
    assert len(set(gemeinsam.tolist())) == 35
    assert (unter[:, :35] == gemeinsam).all()


def test_wenige_bildfarben_viele_gemeinsame_plaetze():
    modus = _modus(pk.Kacheln(8, 8, 2, 4, 3), bits=(8, 8, 8), breite=16, hoehe=8)
    bild = np.zeros((8, 16, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, 8:, :3] = 255
    palette, unter = pk.kacheln_waehlen(bild, modus)
    erlaubt = pk.kacheln_farben(bild, palette, unter, modus.kacheln)
    assert (pk.dithern(bild, palette, "aus", 1.0, erlaubt) == bild).all()


def test_abstand_zum_satz_in_streifen(monkeypatch):
    rng = np.random.default_rng(1)
    lab = rng.random((500, 3)).astype(np.float32)
    satz = rng.random((6, 3)).astype(np.float32)
    erwartet = ((lab[:, None] - satz[None]) ** 2).sum(-1).min(1)
    monkeypatch.setattr(pk, "_STREIFEN_PIXEL", 13)
    assert np.allclose(pk._abstand_zum_satz(lab, satz), erwartet, atol=1e-6)


def test_gemeinsame_farben_ohne_gewinn_trotzdem_verschieden():
    # Die eigenen Plätze decken jede Kachel schon ab; die gemeinsamen bringen keinen
    # Gewinn mehr und dürfen trotzdem nicht doppelt belegt werden.
    modus = _modus(pk.Kacheln(8, 8, 2, 5, 2), bits=(8, 8, 8), breite=16, hoehe=8)
    bild = np.zeros((8, 16, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, :8, :3] = (200, 0, 0)
    bild[::2, :8, :3] = (0, 0, 200)
    bild[:, 8:, :3] = (0, 200, 0)
    bild[::2, 8:, :3] = (250, 250, 0)
    palette, unter = pk.kacheln_waehlen(bild, modus)
    assert unter[0, 0] != unter[0, 1]


@pytest.mark.parametrize("erweitern", [False, True])
def test_kachelraster_passt_zum_fertigen_bild(monkeypatch, erweitern):
    formen = []
    echt = pk.kacheln_farben
    monkeypatch.setattr(pk, "kacheln_farben", lambda b, *a: formen.append(b.shape) or echt(b, *a))
    bild = _verlauf(48, 64)
    bild[:6, :, 3] = 0
    e = pk.Einstellungen(
        modus=_modus(pk.Kacheln(8, 8, 4, 4, 1)),
        dithering="floyd-steinberg",
        umriss_farbe=(255, 0, 0),
        umriss_erweitern=erweitern,
    )
    ergebnis, _ = pk.verarbeiten(bild, e)
    assert formen == [ergebnis.shape, ergebnis.shape]

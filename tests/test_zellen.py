"""Farbgrenzen je Zelle (Etappe 5): Regel, Löser, Dithering je Zelle, Profile."""

import itertools
import json

import numpy as np
import pytest

import pixelkern as pk

PALETTE = np.array(
    [
        [0, 0, 0],
        [255, 255, 255],
        [200, 30, 30],
        [30, 200, 30],
        [30, 30, 200],
        [220, 220, 40],
        [40, 200, 220],
        [180, 60, 190],
    ],
    np.uint8,
)

REGELN = [
    pk.Zellen(8, 8, 2),
    pk.Zellen(4, 8, 4, gemeinsam=1),
    pk.Zellen(8, 1, 2),
    pk.Zellen(4, 4, 2, gruppen=((0, 1, 2, 3), (0, 4, 5, 6, 7))),
    pk.Zellen(4, 8, 3, gemeinsam=1, gruppen=((0, 1, 2, 3), (0, 4, 5, 6, 7))),
    pk.Zellen(8, 8, 1),
    pk.Zellen(4, 4, 2, gemeinsam=1),
]
VERFAHREN = ["aus", "bayer4", "floyd-steinberg", "atkinson"]


def _zufall(hoehe=21, breite=37, seed=3):
    rng = np.random.default_rng(seed)
    rgb = rng.integers(0, 256, (hoehe, breite, 3))
    return np.concatenate([rgb, np.full((hoehe, breite, 1), 255)], -1).astype(np.uint8)


def _nummern(bild, palette):
    gleich = (bild[..., None, :3] == palette[None, None]).all(-1)
    assert gleich.any(-1)[bild[..., 3] > 0].all(), "Farbe außerhalb der Palette"
    return gleich.argmax(-1)


def _regel_eingehalten(bild, palette, zellen):
    """Unabhängige Prüfung: Gibt es eine Wahl gemeinsamer Farben, mit der jede Zelle
    höchstens ``frei`` weitere Farben aus einer Gruppe zeigt?"""
    nummern = _nummern(bild, palette)
    sichtbar = bild[..., 3] > 0
    h, w = nummern.shape
    mengen = []
    for y in range(0, h, zellen.hoehe):
        for x in range(0, w, zellen.breite):
            feld = nummern[y : y + zellen.hoehe, x : x + zellen.breite]
            maske = sichtbar[y : y + zellen.hoehe, x : x + zellen.breite]
            mengen.append(set(feld[maske].tolist()))
    gruppen = [set(g) for g in zellen.gruppen] or [set(range(len(palette)))]
    for probe in itertools.combinations(range(len(palette)), zellen.gemeinsam):
        rest = [m - set(probe) for m in mengen]
        if all(len(r) <= zellen.frei and any(r <= g for g in gruppen) for r in rest):
            return True
    return False


# --- Regel und Löser ---------------------------------------------------------


@pytest.mark.parametrize("zellen", REGELN, ids=lambda z: z.beschreibung())
@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_regel_gilt_fuer_alle_verfahren(zellen, verfahren):
    bild = _zufall()
    ergebnis = pk.zellen_anwenden(bild, PALETTE, zellen, verfahren)
    assert ergebnis.shape == bild.shape
    assert _regel_eingehalten(ergebnis, PALETTE, zellen)


def test_pruefung_erkennt_verstoesse():
    # Gegenprobe zur Prüfhilfe: Ein Bild mit drei Farben in einer Zelle verstößt.
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[..., 3] = 255
    bild[0, 0, :3], bild[0, 1, :3] = PALETTE[1], PALETTE[2]
    assert not _regel_eingehalten(bild, PALETTE, pk.Zellen(8, 8, 2))
    assert _regel_eingehalten(bild, PALETTE, pk.Zellen(8, 8, 3))


def _regeltreues_bild(zellen, hoehe=16, breite=24, seed=5):
    rng = np.random.default_rng(seed)
    bild = np.zeros((hoehe, breite, 4), np.uint8)
    bild[..., 3] = 255
    for y in range(0, hoehe, zellen.hoehe):
        for x in range(0, breite, zellen.breite):
            frei = rng.choice(np.arange(1, len(PALETTE)), zellen.frei, replace=False)
            wahl = np.concatenate([np.zeros(zellen.gemeinsam, int), frei])
            feld = rng.choice(wahl, (zellen.hoehe, zellen.breite))
            bild[y : y + zellen.hoehe, x : x + zellen.breite, :3] = PALETTE[feld]
    return bild


@pytest.mark.parametrize("zellen", REGELN[:3], ids=lambda z: z.beschreibung())
def test_regeltreues_bild_bleibt_gleich(zellen):
    bild = _regeltreues_bild(zellen)
    assert _regel_eingehalten(bild, PALETTE, zellen)
    assert (pk.zellen_anwenden(bild, PALETTE, zellen) == bild).all()


def test_loeser_waehlt_die_haeufigsten_farben():
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[..., 3] = 255
    flach = bild.reshape(-1, 4)
    flach[:40, :3] = PALETTE[2]
    flach[40:60, :3] = PALETTE[4]
    flach[60:, :3] = PALETTE[3]
    ergebnis = pk.zellen_anwenden(bild, PALETTE, pk.Zellen(8, 8, 2))
    assert set(_nummern(ergebnis, PALETTE).ravel().tolist()) == {2, 4}
    assert (ergebnis.reshape(-1, 4)[:60] == flach[:60]).all()


def test_gemeinsame_farbe_gilt_fuer_alle_zellen():
    # Farbe 7 steht in beiden Zellen; nur als gemeinsame Farbe gehen beide verlustfrei.
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[..., 3] = 255
    links = np.array([7, 1, 2, 3] * 8).reshape(8, 4)
    rechts = np.array([7, 4, 5, 6] * 8).reshape(8, 4)
    bild[:, :4, :3] = PALETTE[links]
    bild[:, 4:, :3] = PALETTE[rechts]
    zellen = pk.Zellen(4, 8, 4, gemeinsam=1)
    erlaubt = pk.zellen_farben(bild, PALETTE, zellen)
    assert (erlaubt[..., 0] == 7).all()
    assert (pk.zellen_anwenden(bild, PALETTE, zellen) == bild).all()


def test_randzellen_werden_mitgerechnet():
    bild = _zufall(hoehe=10, breite=10)
    zellen = pk.Zellen(8, 8, 2)
    erlaubt = pk.zellen_farben(bild, PALETTE, zellen)
    assert erlaubt.shape == (10, 10, 2)
    assert _regel_eingehalten(pk.zellen_anwenden(bild, PALETTE, zellen), PALETTE, zellen)


def test_durchsichtige_pixel_zaehlen_nicht():
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[..., :3] = PALETTE[5]
    bild[:2, :, :3] = PALETTE[2]
    bild[2:4, :, :3] = PALETTE[4]
    bild[:4, :, 3] = 255
    ergebnis = pk.zellen_anwenden(bild, PALETTE, pk.Zellen(8, 8, 2))
    assert (ergebnis[:4] == bild[:4]).all()
    assert (ergebnis[..., 3] == bild[..., 3]).all()


def test_gruppen_halten_normal_und_hell_getrennt():
    palette = np.array([[0, 0, 0], [200, 0, 0], [255, 0, 0], [0, 0, 200], [0, 0, 255]], np.uint8)
    zellen = pk.Zellen(8, 8, 2, gruppen=((0, 1, 3), (0, 2, 4)))
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, :4, :3] = palette[1]
    bild[:, 4:, :3] = palette[4]
    farben = set(_nummern(pk.zellen_anwenden(bild, palette, zellen), palette).ravel().tolist())
    assert farben <= {0, 1, 3} or farben <= {0, 2, 4}
    assert len(farben) == 2


def test_gleich_gute_loesungen_fallen_immer_gleich_aus():
    bild = _zufall(seed=11)
    zellen = pk.Zellen(4, 8, 4, gemeinsam=1)
    a = pk.zellen_farben(bild, PALETTE, zellen)
    b = pk.zellen_farben(bild.copy(), PALETTE, zellen)
    assert (a == b).all()


def test_eingabe_bleibt_unveraendert():
    bild = _zufall()
    kopie = bild.copy()
    pk.zellen_anwenden(bild, PALETTE, pk.Zellen(4, 8, 4, gemeinsam=1), "floyd-steinberg")
    assert (bild == kopie).all()


@pytest.mark.parametrize("form", [(1, 1), (3, 5)])
@pytest.mark.parametrize("zellen", [REGELN[0], REGELN[1]], ids=lambda z: z.beschreibung())
@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_bild_kleiner_als_eine_zelle(form, zellen, verfahren):
    bild = _zufall(*form)
    ergebnis = pk.zellen_anwenden(bild, PALETTE, zellen, verfahren)
    assert ergebnis.shape == bild.shape
    assert _regel_eingehalten(ergebnis, PALETTE, zellen)


def test_ganz_durchsichtiges_bild():
    bild = _zufall()
    bild[..., 3] = 0
    for zellen in REGELN:
        ergebnis = pk.zellen_anwenden(bild, PALETTE, zellen, "floyd-steinberg")
        assert (ergebnis[..., 3] == 0).all()


def test_kurze_gruppe_wird_aufgefuellt():
    # Die Gruppe (0, 1) hat weniger Farben als frei; Zellen aus ihr bleiben gleich.
    zellen = pk.Zellen(8, 8, 3, gruppen=((0, 1), (2, 3, 4)))
    bild = np.zeros((8, 16, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, :8, :3] = PALETTE[np.indices((8, 8)).sum(0) % 2]
    bild[:, 8:, :3] = PALETTE[2 + np.indices((8, 8)).sum(0) % 3]
    assert (pk.zellen_anwenden(bild, PALETTE, zellen) == bild).all()


def test_gemeinsame_farbe_und_gruppen_zusammen():
    # Farbe 0 überall gemeinsam, links Gruppe 1, rechts Gruppe 2: geht verlustfrei.
    zellen = pk.Zellen(4, 4, 3, gemeinsam=1, gruppen=((1, 2, 3), (4, 5, 6)))
    bild = np.zeros((4, 8, 4), np.uint8)
    bild[..., 3] = 255
    bild[:, :4, :3] = PALETTE[np.array([0, 1, 2, 0] * 4).reshape(4, 4)]
    bild[:, 4:, :3] = PALETTE[np.array([0, 4, 5, 0] * 4).reshape(4, 4)]
    assert (pk.zellen_anwenden(bild, PALETTE, zellen) == bild).all()


# --- Dithering mit erlaubten Farben ------------------------------------------


@pytest.mark.parametrize("verfahren", VERFAHREN[1:])
def test_staerke_null_gleich_naechste_erlaubte_farbe(verfahren):
    bild = _zufall()
    zellen = pk.Zellen(8, 8, 2)
    ohne = pk.zellen_anwenden(bild, PALETTE, zellen, "aus")
    assert (pk.zellen_anwenden(bild, PALETTE, zellen, verfahren, 0.0) == ohne).all()


def test_dithern_mischt_innerhalb_der_zelle():
    # Graue Fläche, Zelle erlaubt nur Schwarz und Weiß: Dithering mischt beide.
    bild = np.full((8, 8, 4), 255, np.uint8)
    bild[..., :3] = 119
    erlaubt = np.zeros((8, 8, 2), np.intp)
    erlaubt[..., 1] = 1
    for verfahren in VERFAHREN[1:]:
        farben = set(
            _nummern(pk.dithern(bild, PALETTE, verfahren, 1.0, erlaubt), PALETTE).ravel().tolist()
        )
        assert farben == {0, 1}, verfahren


@pytest.mark.parametrize("verfahren", VERFAHREN[1:])
def test_fehler_laeuft_nicht_ueber_die_zellgrenze(verfahren):
    bild = np.full((8, 16, 4), 255, np.uint8)
    bild[..., :3] = 119
    erlaubt = np.zeros((8, 16, 2), np.intp)
    erlaubt[:, :8] = (0, 1)
    erlaubt[:, 8:] = (2, 4)
    nummern = _nummern(pk.dithern(bild, PALETTE, verfahren, 0.7, erlaubt), PALETTE)
    assert set(nummern[:, :8].ravel().tolist()) <= {0, 1}
    assert set(nummern[:, 8:].ravel().tolist()) <= {2, 4}


@pytest.mark.parametrize("verfahren", VERFAHREN)
def test_alle_farben_erlaubt_wie_ohne_regel(verfahren):
    bild = _zufall()
    bild[:3, :5, 3] = 0
    alle = np.broadcast_to(np.arange(len(PALETTE)), bild.shape[:2] + (len(PALETTE),))
    ohne = pk.dithern(bild, PALETTE, verfahren, 0.8)
    assert (pk.dithern(bild, PALETTE, verfahren, 0.8, np.ascontiguousarray(alle)) == ohne).all()


@pytest.mark.parametrize(
    "erlaubt",
    [
        np.zeros((8, 8), np.intp),
        np.zeros((8, 7, 2), np.intp),
        np.zeros((8, 8, 0), np.intp),
        np.full((8, 8, 2), 8, np.intp),
        np.full((8, 8, 2), -1, np.intp),
        np.zeros((8, 8, 2), float),
    ],
    ids=["zweidimensional", "falsche_form", "leer", "zu_gross", "negativ", "kommazahl"],
)
def test_erlaubte_farben_werden_geprueft(erlaubt):
    bild = _zufall(hoehe=8, breite=8)
    with pytest.raises(pk.PixelkornFehler):
        pk.dithern(bild, PALETTE, "aus", 1.0, erlaubt)


# --- Prüfung der Regel -------------------------------------------------------


@pytest.mark.parametrize(
    "zellen",
    [
        pk.Zellen(0, 8, 2),
        pk.Zellen(8, 65, 2),
        pk.Zellen(8, 8, 0),
        pk.Zellen(8, 8, 9),
        pk.Zellen(8, 8, 2, gemeinsam=2),
        pk.Zellen(8, 8, 2, gemeinsam=-1),
        pk.Zellen(8, 8, 2, gruppen=((0, 8),)),
        pk.Zellen(8, 8, 2, gruppen=((1, 1),)),
        pk.Zellen(8, 8, 2, gruppen=((),)),
        pk.Zellen(8, 8, 2, gruppen=((-1, 2),)),
        pk.Zellen(8, 8, 2, gruppen=[(0, 1)]),
        pk.Zellen(8, 8, 2.0),
    ],
    ids=[
        "breite_null", "hoehe_zu_gross", "keine_farbe", "mehr_als_palette", "alle_gemeinsam",
        "gemeinsam_negativ", "nummer_zu_gross", "doppelt", "leere_gruppe", "nummer_negativ",
        "gruppen_als_liste", "kommazahl",
    ],
)  # fmt: skip
def test_ungueltige_zellregel(zellen):
    with pytest.raises(pk.PixelkornFehler):
        pk.Modus("M", "M", 64, 64, palette=PALETTE, zellen=zellen)


def test_zu_viele_kombinationen():
    palette = np.array([[i, i, i] for i in range(64)], np.uint8)
    with pytest.raises(pk.PixelkornFehler, match="Farbkombinationen"):
        pk.Modus("M", "M", 64, 64, palette=palette, zellen=pk.Zellen(8, 8, 6))
    pk.Modus("M", "M", 64, 64, palette=palette, zellen=pk.Zellen(8, 8, 2))


def test_zu_aufwendig_fuer_die_aufloesung():
    farben = next(p for p in pk.EINGEBAUTE_PROFILE if p.kennung == "c64").modi[1].palette
    zellen = pk.Zellen(4, 8, 4, gemeinsam=1)
    pk.Modus("M", "M", 320, 200, palette=farben, zellen=zellen)
    with pytest.raises(pk.PixelkornFehler, match="zu aufwendig"):
        pk.Modus("M", "M", 4096, 4096, palette=farben, zellen=zellen)


def test_zellregel_nur_mit_fester_palette():
    with pytest.raises(pk.PixelkornFehler, match="festen Palette"):
        pk.Modus("M", "M", 64, 64, bits=(4, 4, 4), gleichzeitig=16, zellen=pk.Zellen(8, 8, 2))


def test_beschreibung_in_beiden_sprachen():
    zellen = pk.Zellen(4, 8, 4, gemeinsam=1, gruppen=((0, 1), (2, 3)))
    assert zellen.beschreibung() == (
        "Zellen 4 × 8, 4 Farben je Zelle, davon 1 für alle gemeinsam, aus einer von 2 Gruppen"
    )
    assert zellen.beschreibung("en") == (
        "cells 4 × 8, 4 colours per cell, 1 of them shared by all, from one of 2 groups"
    )
    assert pk.Zellen(8, 1, 1).beschreibung() == "Zellen 8 × 1, 1 Farbe je Zelle"


# --- Profile -----------------------------------------------------------------


def _profil(kennung):
    return next(p for p in pk.EINGEBAUTE_PROFILE if p.kennung == kennung)


def test_c64_und_tms9918a_mit_ihren_zellregeln():
    c64 = _profil("c64")
    assert [(m.breite, m.zellen) for m in c64.modi] == [
        (320, pk.Zellen(8, 8, 2)),
        (160, pk.Zellen(4, 8, 4, gemeinsam=1)),
    ] * 2
    tms = _profil("tms9918a")
    assert tms.modi[0].zellen == pk.Zellen(8, 1, 2)
    assert [m.zellen for m in tms.modi[1:]] == [None, None]
    for profil in (c64, tms):
        assert "noch nicht" not in profil.herkunft
        assert "not yet" not in profil.herkunft_en


@pytest.mark.parametrize("erweitern", [False, True])
def test_verarbeiten_haelt_die_regel_auch_mit_filter_und_umriss(erweitern):
    # Auch mit erweitertem Umriss zählen die Zellen ab der Ecke des fertigen Bildes –
    # dort zeichnet die Oberfläche das Zellgitter.
    modus = _profil("c64").modi[1]
    bild = _zufall(hoehe=240, breite=320, seed=7)
    bild[:10, :10, 3] = 0
    e = pk.Einstellungen(
        ziel_breite=160 - 2 * erweitern,
        modus=modus,
        dithering="floyd-steinberg",
        einzelpixel=True,
        umriss_farbe=(255, 0, 0),
        umriss_erweitern=erweitern,
    )
    ergebnis, palette = pk.verarbeiten(bild, e)
    assert ergebnis.shape[1] == 160
    assert (palette == modus.palette).all()
    assert _regel_eingehalten(ergebnis, modus.palette, modus.zellen)


def test_verarbeiten_ohne_filter_rechnet_einmal(monkeypatch):
    aufrufe = []
    echt = pk.zellen_anwenden
    monkeypatch.setattr(pk, "zellen_anwenden", lambda *a, **k: aufrufe.append(1) or echt(*a, **k))
    modus = _profil("tms9918a").modi[0]
    pk.verarbeiten(_zufall(hoehe=48, breite=64), pk.Einstellungen(ziel_breite=64, modus=modus))
    assert len(aufrufe) == 1


def test_profildatei_mit_zellen_hin_und_zurueck(tmp_path):
    modus = pk.Modus(
        "Zellig",
        "Cellular",
        64,
        48,
        palette=PALETTE,
        zellen=pk.Zellen(4, 8, 3, gemeinsam=1, gruppen=((0, 1, 2), (0, 3, 4, 5))),
    )
    profil = pk.Profil("zellig", "Zellig", "Zellig", "–", "–", (modus,))
    pfad = tmp_path / "zellig.json"
    pk.profil_speichern(profil, pfad)
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    assert daten["modi"][0]["zellen"] == {
        "breite": 4, "hoehe": 8, "farben": 3, "gemeinsam": 1, "gruppen": [[0, 1, 2], [0, 3, 4, 5]]
    }  # fmt: skip
    assert pk.profil_laden(pfad).modi[0].zellen == modus.zellen


def test_vorgaben_der_zellregel_werden_nicht_geschrieben():
    modus = pk.Modus("Z", "Z", 64, 48, palette=PALETTE, zellen=pk.Zellen(8, 8, 2))
    daten = pk.profil_als_daten(pk.Profil("z", "Z", "Z", "–", "–", (modus,)))
    assert daten["modi"][0]["zellen"] == {"breite": 8, "hoehe": 8, "farben": 2}


def _datei(zellen):
    return {
        "format": 1,
        "name": "Z",
        "modi": [{"breite": 64, "hoehe": 48, "palette": ["000000", "ffffff", "ff0000"],
                  "zellen": zellen}],
    }  # fmt: skip


@pytest.mark.parametrize(
    "zellen",
    [
        [8, 8, 2],
        {"breite": 8, "hoehe": 8},
        {"breite": 8, "hoehe": 8, "farben": "2"},
        {"breite": 8, "hoehe": 8, "farben": 2, "gruppe": [[0, 1]]},
        {"breite": 8, "hoehe": 8, "farben": 2, "gruppen": [0, 1]},
        {"breite": 8, "hoehe": 8, "farben": 2, "gruppen": [[0, 1.5]]},
        {"breite": 8, "hoehe": 8, "farben": 2, "gruppen": [[0, 3]]},
        {"breite": 8, "hoehe": 8, "farben": 4},
        {"breite": 8, "hoehe": 8, "farben": 2, "gruppen": [[0, 1]] * 65},
    ],
    ids=[
        "liste", "farben_fehlt", "text", "tippfehler", "flache_gruppen", "kommazahl",
        "nummer_zu_gross", "mehr_als_palette", "zu_viele_gruppen",
    ],
)  # fmt: skip
def test_ungueltige_zellen_in_der_datei(zellen):
    with pytest.raises(pk.PixelkornFehler):
        pk.profil_aus_daten(_datei(zellen), "z")


def test_zellen_ohne_feste_palette_in_der_datei():
    daten = {
        "format": 1,
        "name": "Z",
        "modi": [{"breite": 64, "hoehe": 48, "bits": [4, 4, 4], "gleichzeitig": 16,
                  "zellen": {"breite": 8, "hoehe": 8, "farben": 2}}],
    }  # fmt: skip
    with pytest.raises(pk.PixelkornFehler, match="festen Palette"):
        pk.profil_aus_daten(daten, "z")


def test_ohne_ableitungen_behaelt_die_zellregel():
    kopie = pk.ohne_ableitungen(_profil("c64"))
    assert [m.zellen for m in kopie.modi] == [m.zellen for m in _profil("c64").modi]


def test_cli_nennt_die_zellregel(capsys):
    with pytest.raises(SystemExit):
        pk.main(["--profile"])
    ausgabe = capsys.readouterr().out
    assert "c64:1  Hi-Res 320 × 200, Colodore  (Zellen 8 × 8, 2 Farben je Zelle)" in ausgabe
    assert "tms9918a:1  Graphics II 256 × 192, 15 Farben  (Zellen 8 × 1" in ausgabe
    assert "tms9918a:2  Text 240 × 192, 2 aus 15 Farben\n" in ausgabe

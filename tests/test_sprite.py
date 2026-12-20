"""Sprite-Optionen (Etappe 7c): Farbe zu Transparenz, Eckfarbe, auf Inhalt zuschneiden."""

import json
import time
from collections import deque

import numpy as np
import pytest
from conftest import flaeche, rgba

import pixelkern as pk

WEISS = (255, 255, 255)
ROT = (200, 0, 0)


def _sprite(hoehe=12, breite=16):
    """Weißer Hintergrund, rotes Rechteck mit weißem Auge in der Mitte."""
    bild = flaeche(hoehe, breite, WEISS)
    bild[3:9, 4:12] = rgba(*ROT)
    bild[5, 7] = rgba(*WEISS)
    return bild


def _vom_rand_bfs(maske):
    """Unabhängige Prüfung: Breitensuche ab allen Randpixeln der Maske."""
    h, w = maske.shape
    besucht = np.zeros_like(maske)
    offen = deque(
        (y, x)
        for y in range(h)
        for x in range(w)
        if maske[y, x] and (y in (0, h - 1) or x in (0, w - 1))
    )
    for y, x in offen:
        besucht[y, x] = True
    while offen:
        y, x = offen.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and maske[ny, nx] and not besucht[ny, nx]:
                besucht[ny, nx] = True
                offen.append((ny, nx))
    return besucht


# --- Farbe zu Transparenz ----------------------------------------------------


def test_farbe_transparent_ueberall_und_nur_vom_rand():
    bild = _sprite()
    kopie = bild.copy()
    ueberall = pk.farbe_transparent(bild, WEISS)
    assert ueberall[5, 7, 3] == 0 and ueberall[0, 0].tolist() == [0, 0, 0, 0]
    rand = pk.farbe_transparent(bild, WEISS, nur_rand=True)
    assert rand[5, 7].tolist() == rgba(*WEISS), "Auge im Motiv bleibt"
    assert rand[0, 0, 3] == 0 and rand[4, 4].tolist() == rgba(*ROT)
    assert np.array_equal(bild, kopie), "Eingabe unverändert"


def test_farbe_transparent_folgt_gewundenen_flaechen():
    # Eine Schlange, die vom Rand aus mehrfach die Richtung wechselt.
    bild = flaeche(9, 9, ROT)
    for y, x0, x1 in ((0, 0, 1), (1, 0, 7), (3, 1, 7), (5, 1, 7), (7, 1, 8)):
        bild[y, x0:x1] = rgba(*WEISS)
    for y, x in ((2, 6), (4, 1), (6, 6)):
        bild[y, x] = rgba(*WEISS)
    bild[7, 7] = rgba(*ROT)  # Schlange endet innen
    insel = (8 // 2, 4)
    bild[insel] = rgba(*ROT)
    ergebnis = pk.farbe_transparent(bild, WEISS, nur_rand=True)
    maske = (bild[..., :3] == WEISS).all(-1)
    assert np.array_equal(ergebnis[..., 3] == 0, _vom_rand_bfs(maske))
    assert (ergebnis[7, 1:7, 3] == 0).all(), "auch das Ende der Schlange"


@pytest.mark.parametrize("seed", range(6))
def test_vom_rand_gleicht_der_breitensuche(seed):
    rng = np.random.default_rng(seed)
    bild = flaeche(23, 31, ROT)
    bild[rng.random((23, 31)) < 0.55] = rgba(*WEISS)
    ergebnis = pk.farbe_transparent(bild, WEISS, nur_rand=True)
    maske = (bild[..., :3] == WEISS).all(-1)
    assert np.array_equal(ergebnis[..., 3] == 0, _vom_rand_bfs(maske))


@pytest.mark.parametrize(
    "maske",
    [
        np.ones((1, 1), bool),
        np.zeros((3, 4), bool),
        np.ones((5, 7), bool),
        np.array([[True, False, True, True]]),
        np.array([[True], [False], [True]]),
        np.array([[False, False, False], [False, True, False], [False, False, False]]),
    ],
)
def test_vom_rand_kleinstbilder(maske):
    assert np.array_equal(pk._vom_rand(maske), _vom_rand_bfs(maske))


def _schlange(n):
    """Eine Schlange mit nur einem Eingang am Rand, die n / 2 Mal die Richtung wechselt."""
    maske = np.zeros((n, n), bool)
    maske[1 : n - 1 : 2, 1 : n - 1] = True
    for i, y in enumerate(range(2, n - 2, 2)):
        maske[y, n - 2 if i % 2 == 0 else 1] = True
    maske[0, 1] = True
    return maske


def test_vom_rand_bleibt_bei_verschlungenen_flaechen_schnell():
    maske = _schlange(1024)
    beginn = time.perf_counter()
    ergebnis = pk._vom_rand(maske)
    assert time.perf_counter() - beginn < 1.0
    assert np.array_equal(ergebnis, maske), "die ganze Schlange hängt am Eingang"
    assert np.array_equal(pk._vom_rand(_schlange(40)), _vom_rand_bfs(_schlange(40)))


def test_farbe_transparent_laesst_durchsichtige_pixel_und_meldet_falsche_farbe():
    bild = flaeche(2, 2, WEISS, alpha=0)
    assert np.array_equal(pk.farbe_transparent(bild, (0, 0, 0)), bild)
    with pytest.raises(pk.PixelkornFehler, match="Hintergrundfarbe"):
        pk.farbe_transparent(bild, (0, 0, 256))


def test_eckfarbe():
    bild = flaeche(3, 3, ROT)
    assert pk.eckfarbe(bild) == ROT
    bild[0, 0] = bild[2, 2] = rgba(*WEISS)
    bild[0, 2] = rgba(1, 2, 3)
    assert pk.eckfarbe(bild) == WEISS, "Mehrheit"
    bild[2, 2] = rgba(9, 9, 9)
    assert pk.eckfarbe(bild) == WEISS, "Gleichstand: oben links zuerst"
    bild[0, 0, 3] = 0
    assert pk.eckfarbe(bild) == (1, 2, 3), "durchsichtige Ecken zählen nicht"
    assert pk.eckfarbe(flaeche(2, 2, WEISS, alpha=0)) is None


def test_naechste_bildfarbe():
    bild = _sprite()
    assert pk.naechste_bildfarbe(bild, (250, 240, 240)) == WEISS
    assert pk.naechste_bildfarbe(bild, (150, 10, 10)) == ROT
    assert pk.naechste_bildfarbe(flaeche(1, 1, ROT, alpha=0), ROT) is None


# --- Auf Inhalt zuschneiden --------------------------------------------------


def _punkt(hoehe, breite, y, x, y2=None, x2=None):
    bild = flaeche(hoehe, breite, (0, 0, 0), alpha=0)
    bild[y : (y2 or y) + 1, x : (x2 or x) + 1] = rgba(*ROT)
    return bild


def test_auf_inhalt_ohne_und_mit_rand():
    bild = _punkt(10, 12, 3, 4, 5, 6)
    assert pk.auf_inhalt_zuschneiden(bild).shape == (3, 3, 4)
    mit_rand = pk.auf_inhalt_zuschneiden(bild, 2)
    assert mit_rand.shape == (7, 7, 4) and mit_rand[2, 2].tolist() == rgba(*ROT)


def test_auf_inhalt_rand_endet_am_bild():
    bild = _punkt(6, 6, 0, 5)
    assert pk.auf_inhalt_zuschneiden(bild, 3).shape == (4, 4, 4)


def test_auf_inhalt_rundet_aufs_raster():
    bild = _punkt(20, 24, 9, 9)
    ergebnis = pk.auf_inhalt_zuschneiden(bild, 0, raster=(8, 4))
    # Spalten 8–15, Zeilen 8–11: das Feld, in dem der Punkt liegt.
    assert ergebnis.shape == (4, 8, 4) and ergebnis[1, 1].tolist() == rgba(*ROT)
    # Am Bildrand darf die letzte Zelle angeschnitten sein, wie im Bild selbst.
    assert pk.auf_inhalt_zuschneiden(_punkt(10, 10, 9, 9), 0, raster=(8, 8)).shape == (2, 2, 4)


def test_auf_inhalt_nur_senkrecht():
    ergebnis = pk.auf_inhalt_zuschneiden(_punkt(10, 12, 4, 5), 1, nur_senkrecht=True)
    assert ergebnis.shape == (3, 12, 4)


def test_auf_inhalt_fehler():
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren Pixel"):
        pk.auf_inhalt_zuschneiden(flaeche(2, 2, ROT, alpha=0))
    for rand in (-1, pk.MAX_INHALT_RAND + 1):
        with pytest.raises(pk.PixelkornFehler, match="Rand"):
            pk.auf_inhalt_zuschneiden(_punkt(2, 2, 0, 0), rand)


# --- In der Kette ------------------------------------------------------------


def _e(**werte):
    return pk.Einstellungen(ziel_breite=16, farben=3, verkleinern="mehrheit", **werte)


def test_kette_hintergrund_auto_nimmt_farbe_aus_der_palette():
    klein, palette = pk.verarbeiten(_sprite(), _e(hintergrund_auto=True, hintergrund_nur_rand=True))
    assert klein[0, 0, 3] == 0 and klein[5, 7].tolist() == rgba(*WEISS)
    assert len(palette) == 2, "Weiß bleibt, weil das Auge es noch zeigt"
    klein, palette = pk.verarbeiten(
        _sprite(), _e(hintergrund_auto=True, hintergrund_nur_rand=False)
    )
    assert WEISS not in [tuple(f) for f in palette.tolist()]


def test_kette_hintergrund_farbe_nimmt_die_naechste_ergebnisfarbe():
    klein, _ = pk.verarbeiten(_sprite(), _e(hintergrund_farbe=(240, 250, 245)))
    assert klein[0, 0, 3] == 0 and klein[4, 4].tolist() == rgba(*ROT)


def test_kette_umriss_umschliesst_das_sprite():
    e = _e(hintergrund_auto=True, hintergrund_nur_rand=True, umriss_farbe=(0, 0, 0))
    klein, palette = pk.verarbeiten(_sprite(), e)
    assert klein[2, 4].tolist() == rgba(0, 0, 0) and klein[0, 0, 3] == 0
    assert [0, 0, 0] in palette.tolist()


def test_kette_zuschnitt_nach_umriss():
    e = _e(hintergrund_auto=True, umriss_farbe=(0, 0, 0), auf_inhalt_rand=1)
    klein, _ = pk.verarbeiten(_sprite(), e)
    # Rot 6 × 8, Umriss ringsum 1 px, dann 1 px Rand.
    assert klein.shape == (10, 12, 4)


def test_kette_hintergrund_einzige_farbe():
    with pytest.raises(pk.PixelkornFehler, match="einzige Farbe"):
        pk.verarbeiten(flaeche(8, 16, WEISS), _e(hintergrund_auto=True))


def test_kette_zuschnitt_bis_auf_ein_pixel_und_ohne_sichtbares():
    bild = flaeche(8, 16, WEISS, alpha=0)
    bild[0, 0] = rgba(*ROT)
    e = pk.Einstellungen(ziel_breite=16, farben=2, verkleinern="mehrheit", auf_inhalt_rand=0)
    assert pk.verarbeiten(bild, e)[0].shape == (1, 1, 4)
    with pytest.raises(pk.PixelkornFehler, match="keine sichtbaren Pixel"):
        pk.verarbeiten(flaeche(8, 16, WEISS, alpha=0), e)


def _zellmodus():
    palette = np.array([WEISS, ROT, (0, 0, 0), (0, 0, 200)], np.uint8)
    return pk.Modus("Z", "Z", 32, 24, palette=palette, zellen=pk.Zellen(8, 8, 2))


def _sichtbare_farben_je_feld(bild, breite, hoehe):
    h, w = bild.shape[:2]
    for y in range(0, h, hoehe):
        for x in range(0, w, breite):
            feld = bild[y : y + hoehe, x : x + breite]
            yield len(np.unique(feld[feld[..., 3] > 0][:, :3], axis=0))


def _bunter_rahmen(hoehe=24, breite=40, seed=1):
    """Zufällige Farben in einem weißen Rahmen, der deutlich vom Motiv absteht."""
    bild = np.random.default_rng(seed).integers(0, 256, (hoehe, breite, 4), dtype=np.uint8)
    bild[..., 3] = 255
    bild[:6], bild[-6:], bild[:, :9], bild[:, -9:] = (rgba(*WEISS),) * 4
    return bild


def test_kette_zellen_zuschnitt_bleibt_im_raster():
    bild = flaeche(24, 32, WEISS)
    bild[9:14, 11:20] = rgba(*ROT)
    e = pk.Einstellungen(
        ziel_breite=32, modus=_zellmodus(), hintergrund_auto=True, auf_inhalt_rand=0
    )
    klein, palette = pk.verarbeiten(bild, e)
    assert klein.shape == (8, 16, 4)
    assert len(palette) == 4, "Palette bleibt ganz, Nummern zeigen hinein"
    assert max(_sichtbare_farben_je_feld(klein, 8, 8)) <= 2


def test_kette_kacheln_zuschnitt_bleibt_im_raster():
    kacheln = pk.Kacheln(8, 8, 2, 4, 1)
    modus = pk.Modus("K", "K", 40, 24, bits=(3, 3, 3), gleichzeitig=kacheln.gesamt, kacheln=kacheln)
    e = pk.Einstellungen(ziel_breite=40, modus=modus, hintergrund_auto=True, auf_inhalt_rand=0)
    klein, _ = pk.verarbeiten(_bunter_rahmen(), e)
    # Das Motiv reicht in alle drei Kachelreihen; seitlich fällt je eine Kachel weg.
    assert klein.shape == (24, 24, 4)
    assert max(_sichtbare_farben_je_feld(klein, 8, 8)) <= 4


def test_kette_ham_schneidet_nur_senkrecht_und_haelt_die_regel():
    modus = pk.Modus("H", "H", 40, 24, bits=(4, 4, 4), gleichzeitig=16, ham=6)
    e = pk.Einstellungen(ziel_breite=40, modus=modus, hintergrund_auto=True, auf_inhalt_rand=0)
    klein, palette = pk.verarbeiten(_bunter_rahmen(), e)
    assert klein.shape == (12, 40, 4)
    assert klein[0, 0, 3] == 0
    # Durchsichtige Pixel zeigt die Hardware weiter; auch sie müssen die Regel halten.
    assert pk.ham_verstoss(klein, palette, 6, 4) is None


# --- Reglerwerte und Kommandozeile -------------------------------------------


def _werte(**aenderungen):
    werte = dict(pk.WERTE_VORGABEN)
    werte.update(raster_modus="breite", breite="16", **aenderungen)
    return werte


def test_werte_werden_zu_einstellungen():
    e = pk.einstellungen_aus_werte(_werte(), None)
    assert e.hintergrund_farbe is None and not e.hintergrund_auto and e.auf_inhalt_rand is None
    e = pk.einstellungen_aus_werte(
        _werte(hintergrund="farbe", hintergrund_farbe="#10a0ff", hintergrund_nur_rand=False), None
    )
    assert e.hintergrund_farbe == (16, 160, 255) and not e.hintergrund_nur_rand
    e = pk.einstellungen_aus_werte(
        _werte(hintergrund="auto", auf_inhalt=True, auf_inhalt_rand=3), None
    )
    assert e.hintergrund_auto and e.hintergrund_farbe is None and e.hintergrund_nur_rand
    assert e.auf_inhalt_rand == 3


def test_werte_unlesbar_und_ausserhalb():
    with pytest.raises(pk.WerteUnlesbar) as fehler:
        pk.einstellungen_aus_werte(_werte(hintergrund="farbe", hintergrund_farbe=None), None)
    assert fehler.value.namen == ["hintergrund_farbe"]
    with pytest.raises(pk.WerteUnlesbar) as fehler:
        pk.einstellungen_aus_werte(_werte(hintergrund="bunt"), None)
    assert fehler.value.namen == ["hintergrund"]
    with pytest.raises(pk.PixelkornFehler, match="Rand"):
        pk.einstellungen_aus_werte(_werte(auf_inhalt=True, auf_inhalt_rand=17), None)
    werte, falsch = pk.werte_pruefen(
        {"hintergrund": "bunt", "hintergrund_farbe": "rot", "auf_inhalt_rand": 99}
    )
    assert sorted(falsch) == ["auf_inhalt_rand", "hintergrund", "hintergrund_farbe"]
    assert werte["hintergrund"] == "aus"


def test_cli_sprite_optionen(tmp_path):
    vorlage, ziel = tmp_path / "s.png", tmp_path / "aus.png"
    pk.png_speichern(_sprite(), vorlage)
    argv = [str(vorlage), "-o", str(ziel), "--breite", "16", "--farben", "3"]
    assert pk.main([*argv, "--transparent", "auto", "--nur-rand", "--auf-inhalt", "1"]) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape == (8, 10, 4) and ergebnis[3, 4].tolist() == rgba(*WEISS)
    ziel.unlink()
    assert pk.main([*argv, "--transparent", "#fafafa", "--ueberall", "--auf-inhalt", "0"]) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape == (6, 8, 4) and ergebnis[2, 3, 3] == 0


def test_cli_voreinstellung_und_vorrang(tmp_path):
    vorlage, ziel, vor = tmp_path / "s.png", tmp_path / "aus.png", tmp_path / "v.json"
    pk.png_speichern(_sprite(), vorlage)
    werte = _werte(
        farben="3", skalieren="1", hintergrund="auto", auf_inhalt=True, auf_inhalt_rand=0
    )
    vor.write_text(json.dumps({"format": 1, "name": "v", "werte": werte}), encoding="utf-8")
    argv = [str(vorlage), "-o", str(ziel), "--voreinstellung", str(vor)]
    assert pk.main(argv) == 0
    assert pk.bild_laden(ziel).shape == (6, 8, 4)
    ziel.unlink()
    assert pk.main([*argv, "--auf-inhalt", "2"]) == 0
    assert pk.bild_laden(ziel).shape == (10, 12, 4)


@pytest.mark.parametrize(
    "angabe", [["--transparent", "zzz"], ["--auf-inhalt", "17"], ["--nur-rand", "--ueberall"]]
)
def test_cli_lehnt_falsche_angaben_ab(tmp_path, angabe, capsys):
    vorlage = tmp_path / "s.png"
    pk.png_speichern(_sprite(), vorlage)
    with pytest.raises(SystemExit):
        pk.main([str(vorlage), "--breite", "16", *angabe])
    assert "--" + angabe[0][2:] in capsys.readouterr().err


# --- Hinweise, Funde der Prüfung ---------------------------------------------


def test_hinweis_wenn_der_hintergrund_nichts_bewirkt():
    hinweise = []
    pk.verarbeiten(_sprite(), _e(hintergrund_auto=True), hinweise=hinweise)
    assert hinweise == []
    freigestellt = _sprite()
    freigestellt[[0, 0, -1, -1], [0, -1, 0, -1], 3] = 0
    klein, _ = pk.verarbeiten(freigestellt, _e(hintergrund_auto=True), hinweise=hinweise)
    assert hinweise == [pk.HINWEIS_ECKEN_DURCHSICHTIG]
    hinweise.clear()
    innen = flaeche(12, 16, ROT)
    innen[4:8, 5:10] = rgba(*WEISS)
    klein, _ = pk.verarbeiten(innen, _e(hintergrund_farbe=WEISS), hinweise=hinweise)
    assert hinweise == [pk.HINWEIS_NICHTS_DURCHSICHTIG]
    assert (klein[..., 3] == 255).all()
    # Ohne Liste rechnet die Kette wie bisher.
    assert np.array_equal(pk.verarbeiten(innen, _e(hintergrund_farbe=WEISS))[0], klein)


def test_kette_palette_kuerzen_mit_fester_palette():
    feste = np.array([WEISS, ROT, (0, 0, 0), (0, 0, 200)], np.uint8)
    modus = pk.Modus("F", "F", 16, 12, palette=feste)
    for e in (
        pk.Einstellungen(ziel_breite=16, modus=modus, hintergrund_auto=True),
        pk.Einstellungen(ziel_breite=16, palette=feste, hintergrund_auto=True),
    ):
        klein, palette = pk.verarbeiten(_sprite(), e)
        assert len(palette) == 4, "das Auge zeigt Weiß noch"
        e.hintergrund_nur_rand = False
        klein, palette = pk.verarbeiten(_sprite(), e)
        assert WEISS not in [tuple(f) for f in palette.tolist()] and len(palette) == 3
        sichtbar = {tuple(f) for f in klein[klein[..., 3] > 0][:, :3].tolist()}
        assert sichtbar <= {tuple(f) for f in palette.tolist()}


def test_kette_palette_gekuerzt_bleibt_indiziert_speicherbar(tmp_path):
    klein, palette = pk.verarbeiten(
        _sprite(), _e(hintergrund_auto=True, hintergrund_nur_rand=False)
    )
    ziel = tmp_path / "i.png"
    pk.png_speichern(klein, ziel, indiziert=True)
    assert np.array_equal(pk.bild_laden(ziel), klein)


def test_kette_zellen_mit_hintergrund_umriss_und_zuschnitt():
    bild = flaeche(24, 32, WEISS)
    bild[9:14, 11:20] = rgba(*ROT)
    e = pk.Einstellungen(
        ziel_breite=32,
        modus=_zellmodus(),
        hintergrund_auto=True,
        umriss_farbe=(0, 0, 0),
        auf_inhalt_rand=0,
    )
    klein, _ = pk.verarbeiten(bild, e)
    assert klein.shape[0] % 8 == 0 and klein.shape[1] % 8 == 0
    assert max(_sichtbare_farben_je_feld(klein, 8, 8)) <= 2
    assert (klein[..., :3][klein[..., 3] > 0] == 0).all(axis=1).any(), "Umriss da"


def test_alte_voreinstellung_ohne_sprite_schluessel():
    neu = (
        "hintergrund",
        "hintergrund_farbe",
        "hintergrund_nur_rand",
        "auf_inhalt",
        "auf_inhalt_rand",
    )
    alt = {k: v for k, v in _werte().items() if k not in neu}
    werte, falsch = pk.werte_pruefen(alt)
    assert falsch == [] and werte["hintergrund"] == "aus" and werte["auf_inhalt"] is False
    e = pk.einstellungen_aus_werte(werte, None)
    assert e.hintergrund_farbe is None and not e.hintergrund_auto and e.auf_inhalt_rand is None


def test_werte_pflicht_nur_rand_und_leeres_randfeld():
    with pytest.raises(pk.WerteUnlesbar) as fehler:
        pk.einstellungen_aus_werte(_werte(hintergrund="auto", hintergrund_nur_rand=None), None)
    assert fehler.value.namen == ["hintergrund_nur_rand"]
    with pytest.raises(pk.WerteUnlesbar) as fehler:
        pk.einstellungen_aus_werte(_werte(auf_inhalt=True, auf_inhalt_rand=None), None)
    assert fehler.value.namen == ["auf_inhalt_rand"]


def _voreinstellung(tmp_path, **werte):
    vor = tmp_path / "v.json"
    inhalt = {"format": 1, "name": "v", "werte": _werte(farben="3", skalieren="1", **werte)}
    vor.write_text(json.dumps(inhalt), encoding="utf-8")
    return vor


def test_cli_hintergrund_schlaegt_die_voreinstellung(tmp_path):
    vorlage, ziel = tmp_path / "s.png", tmp_path / "aus.png"
    pk.png_speichern(_sprite(), vorlage)
    vor = _voreinstellung(
        tmp_path, hintergrund="farbe", hintergrund_farbe="#c80000", hintergrund_nur_rand=False
    )
    argv = [str(vorlage), "-o", str(ziel), "--voreinstellung", str(vor)]
    assert pk.main(argv) == 0
    assert pk.bild_laden(ziel)[4, 4, 3] == 0, "Voreinstellung: Rot überall durchsichtig"
    ziel.unlink()
    assert pk.main([*argv, "--transparent", "auto", "--nur-rand"]) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis[0, 0, 3] == 0 and ergebnis[5, 7].tolist() == rgba(*WEISS)
    assert ergebnis[4, 4].tolist() == rgba(*ROT)


def test_cli_ueberall_und_auf_inhalt_aus_gegen_die_voreinstellung(tmp_path):
    vorlage, ziel = tmp_path / "s.png", tmp_path / "aus.png"
    pk.png_speichern(_sprite(), vorlage)
    vor = _voreinstellung(tmp_path, hintergrund="auto", auf_inhalt=True, auf_inhalt_rand=0)
    argv = [str(vorlage), "-o", str(ziel), "--voreinstellung", str(vor)]
    assert pk.main(argv) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape == (6, 8, 4) and ergebnis[2, 3, 3] == 255, "Vorgabe: nur vom Rand"
    ziel.unlink()
    assert pk.main([*argv, "--ueberall", "--auf-inhalt", "aus"]) == 0
    ergebnis = pk.bild_laden(ziel)
    assert ergebnis.shape == (12, 16, 4) and ergebnis[5, 7, 3] == 0


def test_cli_nur_rand_braucht_einen_hintergrund(tmp_path, capsys):
    vorlage = tmp_path / "s.png"
    pk.png_speichern(_sprite(), vorlage)
    for schalter in ("--nur-rand", "--ueberall"):
        assert pk.main([str(vorlage), "--breite", "16", schalter]) == 1
        assert "brauchen --transparent" in capsys.readouterr().err
    assert not (tmp_path / "s_pixelkorn.png").exists()


def test_cli_auf_inhalt_verschluckt_den_pfad_nicht_still(tmp_path, capsys):
    vorlage = tmp_path / "s.png"
    pk.png_speichern(_sprite(), vorlage)
    with pytest.raises(SystemExit):
        pk.main(["--auf-inhalt", str(vorlage), "--breite", "16"])
    assert "RAND muss 0 bis 16 oder aus sein" in capsys.readouterr().err


def test_cli_meldet_hinweis_und_stapel_laeuft_weiter(tmp_path, capsys):
    gut, leer, frei = tmp_path / "gut.png", tmp_path / "leer.png", tmp_path / "frei.png"
    pk.png_speichern(_sprite(), gut)
    pk.png_speichern(flaeche(12, 16, WEISS, alpha=0), leer)
    freigestellt = _sprite()
    freigestellt[[0, 0, -1, -1], [0, -1, 0, -1], 3] = 0
    pk.png_speichern(freigestellt, frei)
    ausgabe = tmp_path / "aus"
    ausgabe.mkdir()
    argv = [str(leer), str(frei), str(gut), "-o", str(ausgabe), "--breite", "16", "--farben", "3"]
    assert pk.main([*argv, "--transparent", "auto", "--auf-inhalt", "0"]) == 1
    fehler = capsys.readouterr().err
    assert f"Fehler bei {leer}" in fehler
    assert f"Hinweis zu {frei}: Eckfarbe" in fehler
    assert sorted(d.name for d in ausgabe.iterdir()) == ["frei_pixelkorn.png", "gut_pixelkorn.png"]

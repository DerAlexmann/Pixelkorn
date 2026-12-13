import ast
from pathlib import Path

import numpy as np
import pytest

import pixelkern as pk

KERN = Path(pk.__file__)


def _fehleraufrufe():
    baum = ast.parse(KERN.read_text(encoding="utf-8"))
    return [
        knoten
        for knoten in ast.walk(baum)
        if isinstance(knoten, ast.Call)
        and isinstance(knoten.func, ast.Name)
        and knoten.func.id == "PixelkornFehler"
    ]


def test_jede_meldung_hat_eine_englische_fassung():
    aufrufe = _fehleraufrufe()
    assert len(aufrufe) >= 30
    ohne = [a.lineno for a in aufrufe if len(a.args) != 2 or a.keywords]
    assert ohne == []


def test_englische_fassung_ist_nicht_die_deutsche():
    gleich = [
        a.lineno
        for a in _fehleraufrufe()
        if ast.dump(a.args[0]) == ast.dump(a.args[1])
        and not (isinstance(a.args[0], ast.JoinedStr) and _nur_platzhalter(a.args[0]))
    ]
    assert gleich == []


def _nur_platzhalter(text: ast.JoinedStr) -> bool:
    return all(
        isinstance(teil, ast.FormattedValue)
        or (isinstance(teil, ast.Constant) and not teil.value.strip(": "))
        for teil in text.values
    )


def test_text_waehlt_die_sprache():
    fehler = pk.PixelkornFehler("deutsch", "english")
    assert str(fehler) == "deutsch"
    assert fehler.text("de") == "deutsch"
    assert fehler.text("en") == "english"


def test_kern_meldet_zweisprachig():
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.verkleinern(np.zeros((0, 2, 4), np.uint8), pk.raster_aus_blockgroesse(2, 1, 1))
    assert info.value.text("de") == "Das Bild ist leer."
    assert info.value.text("en") == "The image is empty."


def test_palettenfehler_bleibt_englisch_mit_pfad(tmp_path):
    datei = tmp_path / "leer.hex"
    datei.write_text("", encoding="utf-8")
    with pytest.raises(pk.PixelkornFehler) as info:
        pk.palette_laden(datei)
    assert info.value.text("en") == f"{datei}: The palette is empty."
    assert str(info.value) == f"{datei}: Die Palette ist leer."

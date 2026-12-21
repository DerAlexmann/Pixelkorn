import tkinter as tk

import pytest
from conftest import tk_starten

import pixelkern


def test_version_ist_gesetzt():
    teile = pixelkern.APP_VERSION.split(".")
    assert len(teile) == 3 and all(t.isdigit() for t in teile)


@pytest.mark.parametrize(
    ("fehler", "aussetzer", "klappt"),
    [
        ("couldn't read init.tcl", 2, True),
        ("couldn't read init.tcl", 3, False),
        ("Can't find a usable tk.tcl", 2, True),
        ("no display", 1, False),
    ],
)
def test_nur_der_aussetzer_von_tcl_wird_wiederholt(monkeypatch, fehler, aussetzer, klappt):
    versuche = []

    def attrappe():
        versuche.append(1)
        if len(versuche) <= aussetzer:
            raise tk.TclError(fehler)
        return "fenster"

    monkeypatch.setattr(tk, "Tk", attrappe)
    if klappt:
        assert tk_starten() == "fenster"
    else:
        with pytest.raises(tk.TclError, match=fehler):
            tk_starten()
        assert len(versuche) == aussetzer

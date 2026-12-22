import time
import tkinter as tk

import pytest
from conftest import tk_starten

import pixelkern


def test_version_ist_gesetzt():
    teile = pixelkern.APP_VERSION.split(".")
    assert len(teile) == 3 and all(t.isdigit() for t in teile)


@pytest.mark.parametrize("aussetzer", [0, 2, 3])
def test_tk_start_wird_bis_zu_dreimal_versucht(monkeypatch, recwarn, aussetzer):
    versuche = []
    pausen = []

    def attrappe():
        versuche.append(1)
        if len(versuche) <= aussetzer:
            raise tk.TclError(f"Aussetzer {len(versuche)}")
        return "fenster"

    monkeypatch.setattr(tk, "Tk", attrappe)
    monkeypatch.setattr(time, "sleep", pausen.append)
    if aussetzer < 3:
        assert tk_starten() == "fenster"
    else:
        with pytest.raises(tk.TclError, match="Aussetzer 3"):
            tk_starten()
    assert len(versuche) == min(aussetzer + 1, 3)
    assert pausen == [0.5] * (len(versuche) - 1)
    # Jeder Aussetzer bleibt im Testbericht sichtbar
    assert [str(w.message) for w in recwarn] == [
        f"Tk-Start {i} gescheitert: Aussetzer {i}" for i in range(1, len(versuche))
    ]

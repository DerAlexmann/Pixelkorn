import pixelkern


def test_version_ist_gesetzt():
    teile = pixelkern.APP_VERSION.split(".")
    assert len(teile) == 3 and all(t.isdigit() for t in teile)

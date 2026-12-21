"""Release-Anhänge prüfen und den Release-Text schreiben (release.yml).

Aufruf nach dem Bau, aus dem Projektordner:

    py -3 werkzeuge/release_text.py

Ergebnis: dist/release-text.md aus der Vorlage release_text.md. Läuft das Skript
auf GitHub für einen Tag, müssen Version und CHANGELOG dazu passen.

MIT License
Copyright 2026 Alexander Unverhau
Created with assistance of Claude AI
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_bauen import DIST, WURZEL, version  # noqa: E402

VORLAGE = Path(__file__).resolve().with_suffix(".md")


def tagfehler(tag: str, soll: str, changelog: str) -> list[str]:
    fehler = []
    if tag != f"v{soll}":
        fehler.append(f"Tag {tag} passt nicht zu APP_VERSION {soll}")
    if not re.search(rf"^## \[{re.escape(soll)}\] – \d{{4}}-\d\d-\d\d$", changelog, re.M):
        fehler.append(f"CHANGELOG.md hat keinen datierten Abschnitt [{soll}]")
    return fehler


def anhaenge(dist: Path, soll: str) -> tuple[Path, str]:
    """ZIP und Prüfsumme der Version; bricht ab, wenn etwas fehlt oder nicht passt."""
    zip_pfad = dist / f"Pixelkorn-{soll}-win64.zip"
    summe_pfad = Path(f"{zip_pfad}.sha256")
    for pfad in (zip_pfad, summe_pfad):
        if not pfad.is_file() or not pfad.stat().st_size:
            sys.exit(f"Anhang fehlt oder ist leer: {pfad.name}")
    summe = hashlib.sha256(zip_pfad.read_bytes()).hexdigest()
    if summe_pfad.read_text(encoding="ascii").split() != [summe, zip_pfad.name]:
        sys.exit(f"{summe_pfad.name} passt nicht zum ZIP")
    return zip_pfad, summe


def release_text(vorlage: str, soll: str, zip_pfad: Path, summe: str) -> str:
    groesse = f"{zip_pfad.stat().st_size / 2**20:.0f}"
    werte = {"version": soll, "zip": zip_pfad.name, "groesse": groesse, "sha256": summe}
    return vorlage.format(**werte)


def main() -> None:
    soll = version()
    if os.environ.get("GITHUB_REF_TYPE") == "tag":
        changelog = (WURZEL / "CHANGELOG.md").read_text(encoding="utf-8")
        if fehler := tagfehler(os.environ["GITHUB_REF_NAME"], soll, changelog):
            sys.exit("\n".join(fehler))
    zip_pfad, summe = anhaenge(DIST, soll)
    text = release_text(VORLAGE.read_text(encoding="utf-8"), soll, zip_pfad, summe)
    (DIST / "release-text.md").write_text(text, encoding="utf-8", newline="\n")
    print(f"{zip_pfad.name}: {summe}")


if __name__ == "__main__":
    main()

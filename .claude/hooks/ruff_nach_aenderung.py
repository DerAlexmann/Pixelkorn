"""PostToolUse-Hook: formatiert und prüft eine geänderte Python-Datei mit ruff.

Bleiben nach ``ruff check --fix`` Fehler übrig, endet der Hook mit Code 2 und
gibt sie auf stderr aus – so sieht Claude sie sofort und kann sie beheben.
"""

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    try:
        daten = json.load(sys.stdin)
    except json.JSONDecodeError as fehler:
        print(f"ruff-Hook: Eingabe nicht lesbar: {fehler}", file=sys.stderr)
        return 2
    if not isinstance(daten, dict):
        print("ruff-Hook: Eingabe ist kein JSON-Objekt", file=sys.stderr)
        return 2
    pfad = (daten.get("tool_input") or {}).get("file_path") or ""
    if Path(pfad).suffix.lower() not in {".py", ".pyw"} or not Path(pfad).is_file():
        return 0
    # Nur Dateien dieses Projekts: Skripte anderswo (Scratch, andere Ordner)
    # folgen nicht seiner ruff-Konfiguration.
    projekt = Path(__file__).resolve().parents[2]
    if not Path(pfad).resolve().is_relative_to(projekt):
        return 0
    ruff = [sys.executable, "-m", "ruff"]
    try:
        subprocess.run([*ruff, "format", "--quiet", pfad], check=False, timeout=60)
        pruefung = subprocess.run(
            [*ruff, "check", "--fix", "--quiet", pfad],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        print(f"ruff-Hook: ruff brauchte länger als 60 s für {pfad}", file=sys.stderr)
        return 2
    if pruefung.returncode != 0:
        print(pruefung.stdout + pruefung.stderr, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

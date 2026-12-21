"""Workflows und Release-Text: was erst beim Taggen auffiele, fällt hier auf."""

import hashlib
import importlib.util
import re
from pathlib import Path

import pytest

import pixelkern as pk

WURZEL = Path(__file__).resolve().parent.parent
GITHUB = WURZEL / ".github"
WORKFLOWS = sorted((GITHUB / "workflows").glob("*.yml"))


@pytest.fixture(scope="module")
def release():
    pfad = WURZEL / "werkzeuge" / "release_text.py"
    spec = importlib.util.spec_from_file_location("release_text", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _jobs(name):
    """Jobname -> Text des Jobs; PyYAML gehört nicht zu den Abhängigkeiten."""
    text = (GITHUB / "workflows" / name).read_text(encoding="utf-8")
    teile = re.split(r"^  (\w+):\n", text.split("\njobs:\n")[1], flags=re.M)
    return dict(zip(teile[1::2], teile[2::2], strict=True))


# ----------------------------------------------------------------- Workflows


@pytest.mark.parametrize("datei", WORKFLOWS, ids=lambda p: p.name)
def test_nur_actions_von_github_oder_am_commit_hash(datei):
    for action in re.findall(r"uses: (.+)", datei.read_text(encoding="utf-8")):
        assert re.match(r"\./\.github/|actions/[\w-]+@v\d+$|\S+@[0-9a-f]{40} # v", action), action


@pytest.mark.parametrize("datei", WORKFLOWS, ids=lambda p: p.name)
def test_grundrecht_ist_nur_lesen_und_jeder_job_hat_ein_zeitlimit(datei):
    kopf = datei.read_text(encoding="utf-8").split("\njobs:\n")[0]
    assert re.search(r"^permissions:\n  contents: read$", kopf, re.M)
    jobs = _jobs(datei.name)
    assert jobs
    assert [
        n for n, text in jobs.items() if not re.search("timeout-minutes:|uses: \\./", text)
    ] == []


def test_release_schreibt_nur_beim_tag_und_nur_einen_entwurf():
    jobs = _jobs("release.yml")
    assert [n for n, text in jobs.items() if "contents: write" in text] == ["entwurf"]
    assert "    if: github.ref_type == 'tag'\n" in jobs["entwurf"]
    assert "    needs: [pruefen, windows]\n" in jobs["entwurf"]
    assert "uses: ./.github/workflows/ci.yml" in jobs["pruefen"]
    assert "  workflow_call:" in (GITHUB / "workflows/ci.yml").read_text(encoding="utf-8")
    assert "--draft" in jobs["entwurf"] and "--verify-tag" in jobs["entwurf"]


def test_bau_laeuft_auch_ohne_tag():
    bau = _jobs("release.yml")["windows"]
    assert "    if:" not in bau
    assert "workflow_dispatch:" in (GITHUB / "workflows/release.yml").read_text(encoding="utf-8")
    assert "if-no-files-found: error" in bau
    assert bau.index("run: build.cmd") < bau.index("run: python werkzeuge/release_text.py")


def test_entwurf_findet_was_der_bau_uebergibt():
    """Der Job läuft nur beim Tag; ein Fehler hier fiele in keinem Probelauf auf."""
    jobs = _jobs("release.yml")
    for datei in ("Pixelkorn-*-win64.zip", "Pixelkorn-*-win64.zip.sha256", "release-text.md"):
        assert f"            dist/{datei}\n" in jobs["windows"]
    entwurf = jobs["entwurf"]
    assert "          name: windows\n" in jobs["windows"] and "          name: windows\n" in entwurf
    assert "          path: dist\n" in entwurf
    assert "--notes-file dist/release-text.md" in entwurf
    assert "GH_TOKEN: ${{ github.token }}" in entwurf
    assert "GH_REPO: ${{ github.repository }}" in entwurf


def test_ci_macht_fenstertests_zur_pflicht_und_prueft_die_aelteste_fassung():
    jobs = _jobs("ci.yml")
    assert 'PIXELKORN_UI_PFLICHT: "1"' in jobs["tests"]
    aelteste = re.search(r'target-version = "py3(\d+)"', (WURZEL / "pyproject.toml").read_text())
    assert f'"3.{aelteste.group(1)}"' in jobs["tests"]
    assert f"3.{aelteste.group(1)} oder neuer" in (WURZEL / "README.md").read_text(encoding="utf-8")
    assert "run: build.cmd" in jobs["bau"]
    # Ohne die Bau-Tests nur unter der ältesten Fassung, mit der nie gebaut wird
    alt, neu = re.split(r"- python-version: ", jobs["tests"])[1:]
    assert "--ignore-glob" in alt and "--ignore" not in neu
    assert "-r requirements-build.txt" in neu


def test_ci_und_release_bauen_mit_demselben_python():
    fassungen = {
        re.search(r'python-version: "([\d.]+)"', text).group(1)
        for text in (_jobs("ci.yml")["bau"], _jobs("release.yml")["windows"])
    }
    assert len(fassungen) == 1


def test_dependabot_laesst_die_untergrenzen_in_ruhe():
    text = (GITHUB / "dependabot.yml").read_text(encoding="utf-8")
    assert "versioning-strategy: increase-if-necessary" in text
    assert 'package-ecosystem: "github-actions"' in text


# ----------------------------------------------------------------- Release-Text

CHANGELOG = "## [Unveröffentlicht]\n\n## [1.2.3] – 2026-12-21\n"


def test_tag_version_und_changelog_passen_zusammen(release):
    assert release.tagfehler("v1.2.3", "1.2.3", CHANGELOG) == []


@pytest.mark.parametrize(
    ("tag", "soll", "changelog", "meldung"),
    [
        ("v1.2.4", "1.2.3", CHANGELOG, "Tag v1.2.4 passt nicht"),
        ("v1.2.3", "1.2.3", "## [Unveröffentlicht]\n", "keinen datierten Abschnitt"),
        ("v1.2.3", "1.2.3", "## [1.2.3]\n", "keinen datierten Abschnitt"),
    ],
)
def test_unpassender_tag_oder_changelog_faellt_auf(release, tag, soll, changelog, meldung):
    fehler = release.tagfehler(tag, soll, changelog)
    assert len(fehler) == 1 and meldung in fehler[0]


def _anhaenge(dist, summe=None):
    zip_pfad = dist / "Pixelkorn-1.2.3-win64.zip"
    zip_pfad.write_bytes(b"inhalt")
    summe = summe or hashlib.sha256(b"inhalt").hexdigest()
    Path(f"{zip_pfad}.sha256").write_text(f"{summe}  {zip_pfad.name}\n", encoding="ascii")
    return zip_pfad


def test_anhaenge_werden_einzeln_verlangt_und_verglichen(release, tmp_path):
    zip_pfad = _anhaenge(tmp_path)
    assert release.anhaenge(tmp_path, "1.2.3") == (zip_pfad, hashlib.sha256(b"inhalt").hexdigest())
    _anhaenge(tmp_path, summe="0" * 64)
    with pytest.raises(SystemExit, match="passt nicht zum ZIP"):
        release.anhaenge(tmp_path, "1.2.3")
    Path(f"{zip_pfad}.sha256").unlink()
    with pytest.raises(SystemExit, match=r"fehlt oder ist leer: .*\.sha256"):
        release.anhaenge(tmp_path, "1.2.3")


def test_main_prueft_den_tag_nur_beim_tag(release, tmp_path, monkeypatch):
    monkeypatch.setattr(release, "DIST", tmp_path)
    monkeypatch.setattr(release, "WURZEL", tmp_path)
    monkeypatch.setattr(release, "version", lambda: "1.2.3")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    _anhaenge(tmp_path)
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
    release.main()
    text = (tmp_path / "release-text.md").read_text(encoding="utf-8")
    assert hashlib.sha256(b"inhalt").hexdigest() in text and "Pixelkorn-1.2.3-win64.zip" in text
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    with pytest.raises(SystemExit, match="passt nicht zu APP_VERSION"):
        release.main()
    monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.3")
    release.main()


def test_vorlage_nennt_zahl_der_profile_und_den_ersten_start(release):
    vorlage = release.VORLAGE.read_text(encoding="utf-8")
    zahl = len(pk.EINGEBAUTE_PROFILE)
    assert f"{zahl} Systemprofile" in vorlage and f"{zahl} system profiles" in vorlage
    assert "Trotzdem ausführen" in vorlage and "Run anyway" in vorlage
    assert set(re.findall(r"\{(\w+)\}", vorlage)) == {"version", "zip", "groesse", "sha256"}

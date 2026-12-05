"""Gemeinsamer Rahmen fuer alle Tests.

Die Tests lesen sonst die ECHTE config/server.yaml. Seit dort ein Passwort
steht, sah der Testclient nur noch die Anmeldeseite und hundert Tests wurden
rot, ohne dass sich am Code etwas geaendert hatte. Jeder Test bekommt deshalb
eine leere Serverkonfiguration: localhost, kein Passwort. Tests, die die
Anmeldung selbst pruefen, setzen `auth.PFAD` weiterhin selbst.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest

# ------------------------------------------------------------------ Testwurzel
#
# Die Tests lesen echte Daten -- das Hauptbuch, config/ -- und einige
# schreiben dort hinein und raeumen danach wieder auf. Das hatte drei Folgen:
# ein abgebrochener Lauf liess halbe Aenderungen in config/ zurueck, ein
# laufendes Dashboard sah waehrend der Tests fremde Zahlen, und parallel
# laufen konnten die Tests nicht, weil sie sich dieselben Dateien teilten.
#
# Deshalb arbeitet jeder Testprozess in einer eigenen Kopie: config/ und
# data/ werden in einen Wegwerfordner gelegt (Auszuege als harte Links, das
# kostet keinen Platz), alles andere -- Code, Tests, docs/ -- wird verlinkt,
# und das Arbeitsverzeichnis wechselt dorthin. Relative Pfade wie
# `Path("data/finance.db")` treffen damit die Kopie.
#
# HOME, APPDATA und XDG_DATA_HOME zeigen ebenfalls in den Wegwerfordner.
# Sonst gewaenne ein eingetragener Datenordner (`finos ort --setzen`) gegen
# das Arbeitsverzeichnis, und die Tests liefen doch wieder auf den echten
# Daten -- und ein eingetragenes Sicherungsziel unter ~ bliebe erreichbar.
#
# Das muss vor dem ersten `import finos` geschehen: die Pfade werden beim
# Import gelesen.


def _quelle() -> Path:
    """Wo die echten Daten liegen -- die Kopiervorlage, nur gelesen.

    Laufen die Tests parallel (`-n auto`), erbt jeder Arbeitsprozess die
    Umgebung des Hauptprozesses, der schon in SEINER Kopie steht. Die echte
    Quelle kommt deshalb aus der Umgebung, sobald sie einmal bestimmt ist.
    """
    import importlib

    # Alte Einstellungen FINCTL_… in die neuen umschreiben, BEVOR sie hier gelesen
    # werden -- sonst gewaenne ein noch exportiertes FINCTL_DATEN spaeter gegen die Kopie.
    import finos  # noqa: F401  (finos/umgebung.py)

    if os.environ.get("FINOS_TEST_QUELLE"):
        return Path(os.environ["FINOS_TEST_QUELLE"])
    if os.environ.get("FINOS_TESTDATEN") == "muster":
        return _musterhaushalt()

    from finos import pfade

    importlib.reload(pfade)
    wurzel = pfade.wurzel_mit_grund()[0].resolve()
    # Ohne eigene Daten -- ein frischer Klon, die automatische Pruefung --
    # laufen die Tests auf dem erfundenen Haushalt statt auf nichts.
    return wurzel if (wurzel / "config").is_dir() else _musterhaushalt()


def _musterhaushalt() -> Path:
    """Den erfundenen Haushalt einmal bauen (tests/musterhaushalt/bauen.py).

    In einem eigenen Prozess, weil finos die Pfade beim Import liest. Die
    Arbeitsprozesse von `-n auto` bauen nicht noch einmal: Sie erben
    FINOS_TEST_QUELLE, das `_umziehen` danach setzt.
    """
    import atexit
    import subprocess
    import sys

    # Wer fragt, auf welchen Daten er laeuft (tests/test_leck.py), liest es hier.
    os.environ["FINOS_TESTDATEN"] = "muster"
    ziel = Path(tempfile.mkdtemp(prefix="finos-muster-"))
    atexit.register(shutil.rmtree, ziel, ignore_errors=True)
    skript = Path(__file__).resolve().parent / "musterhaushalt" / "bauen.py"
    umgebung = {k: v for k, v in os.environ.items() if k != "FINOS_DATEN"}
    lauf = subprocess.run([sys.executable, str(skript), str(ziel)], env=umgebung,
                          capture_output=True, text=True, check=False)
    if lauf.returncode:
        raise SystemExit(f"Musterhaushalt nicht gebaut:\n{lauf.stdout}\n{lauf.stderr}")
    return ziel


def _harter_link(quelle: str, ziel: str) -> None:
    try:
        os.link(quelle, ziel)
    except OSError:
        shutil.copy2(quelle, ziel)


def _ohne_login(db: Path) -> None:
    """Die Anmeldung des Haushalts steht im Hauptbuch; in der Testkopie faellt sie weg.

    Sonst verlangte jede Seite sein Passwort. Tests der Anmeldung bringen ihre eigene mit.
    """
    con = sqlite3.connect(db)
    try:
        with con:
            for (tabelle,) in con.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name LIKE 'zugang!_%' ESCAPE '!'").fetchall():
                con.execute(f'DELETE FROM "{tabelle}"')
    finally:
        con.close()


def _testwurzel_anlegen(quelle: Path) -> Path:
    projekt = Path(__file__).resolve().parent.parent
    wurzel = Path(tempfile.mkdtemp(prefix="finos-test-"))
    daten = wurzel / "data"
    daten.mkdir()
    if (quelle / "config").is_dir():
        shutil.copytree(quelle / "config", wurzel / "config",
                        ignore=shutil.ignore_patterns("*.lock"))
    for eintrag in (quelle / "data").iterdir() if (quelle / "data").is_dir() else ():
        # Vorschlaege einer KI sind offene Arbeit des Haushalts, kein Teil dessen, was die
        # Tests lesen: ein liegengebliebener liesse jede Zahl ihrer Seite wackeln.
        if eintrag.name.startswith((".", "referenz", "vorschlaege")):
            continue
        if eintrag.is_dir():
            shutil.copytree(eintrag, daten / eintrag.name, copy_function=_harter_link)
        elif eintrag.suffix == ".db":
            shutil.copy2(eintrag, daten / eintrag.name)
            _ohne_login(daten / eintrag.name)
    for eintrag in projekt.iterdir():
        if eintrag.name not in ("config", "data") and not (wurzel / eintrag.name).exists():
            (wurzel / eintrag.name).symlink_to(eintrag, target_is_directory=eintrag.is_dir())
    (wurzel / "_heim").mkdir()
    return wurzel


def _umziehen() -> None:
    import atexit
    import importlib

    quelle = _quelle()
    wurzel = _testwurzel_anlegen(quelle)
    atexit.register(shutil.rmtree, wurzel, ignore_errors=True)
    heim = wurzel / "_heim"
    # Fuer Tests, die bewusst die echten Daten lesen muessen (tests/referenz.py).
    os.environ["FINOS_TEST_QUELLE"] = str(quelle)
    os.environ.pop("FINOS_DATEN", None)
    os.environ.update(HOME=str(heim), APPDATA=str(heim / "appdata"),
                      XDG_DATA_HOME=str(heim / "share"), USERPROFILE=str(heim))
    os.chdir(wurzel)

    from finos import pfade

    importlib.reload(pfade)
    if pfade.wurzel_mit_grund()[0].resolve() != wurzel.resolve():
        raise SystemExit("Die Tests liefen nicht in ihrer Kopie -- abgebrochen, "
                         "bevor sie echte Daten anfassen.")


_umziehen()

# Wie die App: die Module melden sich bei der Basis an (ops.module_anschliessen).
from finos import ops as _ops  # noqa: E402, F401
from finos.web import auth  # noqa: E402

# ------------------------------------------------------------------ langsam
#
# Die schnelle Runde (`pytest -m "not langsam"`) ist fuer die Minuten zwischen
# zwei Aenderungen; vor jedem Commit laeuft alles. Langsam ist, was Seiten
# rendert oder echte Auszuege einliest -- gemessen, nicht geschaetzt: diese
# Dateien trugen am 25.09.2026 zusammen ueber neun Zehntel der Laufzeit.
LANGSAM = {
    "test_web.py", "test_design.py", "test_parsers_golden.py", "test_dkb_parser.py",
    "test_referenz.py", "test_jahre.py", "test_forecast.py", "test_ziele_seite.py",
    "test_determinism.py", "test_einrichtung.py", "test_rechenweg.py", "test_erstlauf.py",
    "test_regeln.py", "test_umbenennung.py", "test_server_rechnet.py",
}


def pytest_collection_modifyitems(items):
    for item in items:
        if item.path.name in LANGSAM:
            item.add_marker(pytest.mark.langsam)


# ------------------------------------------------------------------ Browser
#
# `tests/test_browser.py` fuehrt die Skripte der Vorlagen in einem echten
# Browser aus. Ein gebuendeltes Chromium (`playwright install chromium`) wird
# genommen, wenn es da ist; sonst das Chrome des Systems, damit die Probe nicht
# an einem Download haengt, den nicht jeder Rechner will.
@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args, pytestconfig):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return browser_type_launch_args
    with sync_playwright() as p:
        gebuendelt = Path(p.chromium.executable_path)
    if gebuendelt.exists() or pytestconfig.getoption("--browser-channel", default=None):
        return browser_type_launch_args
    return {**browser_type_launch_args, "channel": "chrome"}


@pytest.fixture(autouse=True)
def _server_ohne_passwort(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "PFAD", tmp_path / "server.yaml")


@pytest.fixture(autouse=True)
def _overrides_als_kopie(tmp_path, monkeypatch):
    """Tests schreiben Handentscheidungen in eine Kopie, nie in die echte Datei.

    Die Aufteilungstests zerlegen eine echte Buchung ueber die API. Das Ledger
    stellten sie danach wieder her, die Entscheidung in config/overrides.yaml
    blieb aber stehen -- und machte beim naechsten categorize aus einer Miete
    zwei Abo-Posten.
    """
    import shutil
    from pathlib import Path

    from finos.rules import categorize

    # Ein eigener Unterordner: Tests legen unter tmp_path selbst eine
    # overrides.yaml an und duerfen dort keine fremden Eintraege vorfinden.
    kopie = tmp_path / "_echte_config" / "overrides.yaml"
    kopie.parent.mkdir()
    echt = Path("config/overrides.yaml")
    if echt.exists():
        shutil.copy(echt, kopie)
    monkeypatch.setattr(categorize, "OVERRIDES_PATH", kopie)


@pytest.fixture
def ohne_plaene(tmp_path):
    """Die Planung ohne eingeschaltete Plaene -- nur die Verpflichtungen.

    Ein Test, der eine Eigenschaft der Rechnung prueft, darf nicht davon
    abhaengen, was gerade auf /planung ausprobiert wird: ein eingeschaltetes
    Eigenheim verschiebt Kreditraten und Endkapital, und fuenf Tests wurden
    rot, ohne dass sich am Code etwas geaendert hatte.
    """
    from pathlib import Path

    import yaml

    quelle = Path("config/szenarien.yaml")
    spec = (yaml.safe_load(quelle.read_text(encoding="utf-8")) or {}) if quelle.exists() else {}
    for s in spec.get("szenarien") or []:
        if not s.get("pflicht"):
            s["aktiv"] = False
    pfad = tmp_path / "szenarien_ohne_plaene.yaml"
    pfad.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return pfad

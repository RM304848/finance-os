"""Alte Einstellungen FINCTL_… gelten weiter, unter dem neuen Namen (finos/umgebung.py)."""

from __future__ import annotations

import subprocess
import sys

from finos import umgebung


def test_alter_name_wird_zum_neuen():
    env = {"FINCTL_DATEN": "/irgendwo", "PATH": "x"}
    assert umgebung.uebernehmen(env, warnen=False) == ["FINCTL_DATEN"]
    assert env == {"FINOS_DATEN": "/irgendwo", "PATH": "x"}


def test_neuer_name_gewinnt():
    env = {"FINCTL_APP_PORT": "1", "FINOS_APP_PORT": "2"}
    umgebung.uebernehmen(env, warnen=False)
    assert env == {"FINOS_APP_PORT": "2"}


def test_beim_import_mit_hinweis(tmp_path):
    """Im eigenen Prozess: Der Datenordner wird beim Import bestimmt."""
    env = {k: v for k, v in __import__("os").environ.items()
           if not k.startswith(("FINOS_", "FINCTL_"))}
    env["FINCTL_DATEN"] = str(tmp_path)
    lauf = subprocess.run(
        [sys.executable, "-c", "from finos import pfade; print(pfade.wurzel_mit_grund()[1])"],
        env=env, capture_output=True, text=True, check=True)
    assert lauf.stdout.strip() == "FINOS_DATEN"
    assert "FINCTL_DATEN heisst jetzt FINOS_DATEN" in lauf.stderr

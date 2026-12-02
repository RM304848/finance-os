"""Jede Datei neben dem Python-Code muss im installierten Paket landen.

Fehlt ein Muster in `[tool.setuptools.package-data]`, laufen die Tests im
Quellordner trotzdem grün, aber das Docker-Image startet nicht (so geschehen
mit einer Datei neben dem Code).
"""

from __future__ import annotations

import fnmatch
import tomllib
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "finos"


def _muster() -> dict[str, list[str]]:
    daten = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))
    return daten["tool"]["setuptools"]["package-data"]


def _abgedeckt(datei: Path, muster: dict[str, list[str]]) -> bool:
    for paket, liste in muster.items():
        ordner = WURZEL / Path(*paket.split("."))
        try:
            relativ = datei.relative_to(ordner).as_posix()
        except ValueError:
            continue
        if any(fnmatch.fnmatch(relativ, m) for m in liste):
            return True
    return False


def test_alle_datendateien_stehen_in_package_data():
    muster = _muster()
    fehlend = [
        str(d.relative_to(WURZEL))
        for d in PAKET.rglob("*")
        if d.is_file()
        and d.suffix not in {".py", ".pyc"}
        and "__pycache__" not in d.parts
        and not _abgedeckt(d, muster)
    ]
    assert fehlend == []

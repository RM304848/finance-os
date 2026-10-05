"""Eine Datei nur dann schreiben, wenn sich ihr Inhalt aendert.

Jede Seite, die Handentscheidungen in `config/*.yaml` ablegt, schrieb die ganze
Datei neu -- auch dann, wenn jemand auf Speichern drueckte, ohne etwas zu
aendern. Meist kam derselbe Inhalt heraus; mal war es ein neuerer Kopfkommentar,
mal ein Rundungsrest, mal ein Eintrag, der dem Vorgabewert gleicht und die
Basisdatei danach uebertoent (`tests/test_browser.py`, "Speichern ohne
Aenderung aendert keine Datei").

Verglichen wird, was in der Datei STEHT, nicht der Text: ein anderer Kopf
macht keine Aenderung, eine andere Zahl schon.

Und eine Datei nur dann LESEN, wenn sie sich geaendert hat: `yaml_lesen`.
Eine Seite wie `/konten` rechnet je Konto und fragte dieselben Dateien dabei
hundertfach neu ab (rund 90 % ihrer Zeit); der Zwischenspeicher liegt hier,
damit keine der Stellen, die lesen, es selbst koennen muss.
"""

from __future__ import annotations

import copy
import os
import time
from pathlib import Path
from typing import Any

import yaml

#: Eine Datei, die juengst geaendert wurde, kommt nicht in den Speicher: Zwei
#: Schreibvorgaenge innerhalb der Aufloesung der Dateizeit (je nach System
#: Millisekunden) sehen gleich aus, wenn auch die Groesse gleich blieb. Erst
#: nach dieser Frist ist `st_mtime_ns` ein Beweis, kein Zufall.
FRIST_NS = 2_000_000_000

# (absoluter Pfad) -> ((st_mtime_ns, st_size), Gelesenes)
_SPEICHER: dict[str, tuple[tuple[int, int], Any]] = {}


def yaml_lesen(pfad: Path | str) -> Any:
    """Der Inhalt der YAML-Datei, einmal gelesen, solange sie sich nicht aendert.

    Zurueck kommt eine tiefe Kopie: Wer das Gelesene aendert, aendert nicht den
    naechsten Aufruf. Wie `Path.read_text` wirft die Funktion bei einer
    fehlenden Datei; wer sie als leer behandelt, prueft das vorher selbst.
    """
    schluessel = os.path.abspath(pfad)
    stat = os.stat(schluessel)
    marke = (stat.st_mtime_ns, stat.st_size)
    treffer = _SPEICHER.get(schluessel)
    if treffer is not None and treffer[0] == marke:
        return copy.deepcopy(treffer[1])
    with open(schluessel, encoding="utf-8") as f:
        gelesen = yaml.safe_load(f)
    if time.time_ns() - stat.st_mtime_ns > FRIST_NS:
        _SPEICHER[schluessel] = (marke, gelesen)
        return copy.deepcopy(gelesen)
    _SPEICHER.pop(schluessel, None)
    return gelesen


def gleicher_inhalt(pfad: Path, text: str) -> bool:
    """Steht in der Datei schon, was `text` als YAML sagt?"""
    if not pfad.exists():
        return False
    try:
        return yaml.safe_load(pfad.read_text(encoding="utf-8")) == yaml.safe_load(text)
    except yaml.YAMLError:
        return False


def schreiben_wenn_geaendert(pfad: Path, text: str) -> bool:
    """Schreibt `text`, wenn er etwas anderes sagt als die Datei. `True`, wenn geschrieben."""
    if gleicher_inhalt(pfad, text):
        return False
    pfad.write_text(text, encoding="utf-8")
    _SPEICHER.pop(os.path.abspath(pfad), None)
    return True

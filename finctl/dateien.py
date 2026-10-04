"""Eine Datei nur dann schreiben, wenn sich ihr Inhalt aendert.

Jede Seite, die Handentscheidungen in `config/*.yaml` ablegt, schrieb die ganze
Datei neu -- auch dann, wenn jemand auf Speichern drueckte, ohne etwas zu
aendern. Meist kam derselbe Inhalt heraus; mal war es ein neuerer Kopfkommentar,
mal ein Rundungsrest, mal ein Eintrag, der dem Vorgabewert gleicht und die
Basisdatei danach uebertoent (`tests/test_browser.py`, "Speichern ohne
Aenderung aendert keine Datei").

Verglichen wird, was in der Datei STEHT, nicht der Text: ein anderer Kopf
macht keine Aenderung, eine andere Zahl schon.
"""

from __future__ import annotations

from pathlib import Path

import yaml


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
    return True

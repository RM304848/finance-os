"""Eine Zuordnung in einer `*_custom.yaml` lesen und schreiben.

Das Overlay-Muster -- eine Basisdatei von Hand, daneben eine Datei, die das Dashboard schreibt
und die beim Lesen gewinnt -- gibt es nicht mehr: Schritt 5 (`docs/schritt5_notizen.md`) hat
jedes Paar zu einer Datei zusammengelegt, zuletzt `settings_custom.yaml` (N.3f) in
`assumptions.yaml` und `forecast.yaml`. Uebrig sind die drei Dateien, die keine Basis haben und
ihren Namen behalten (Entscheidung 5): `module_custom.yaml`, `zinssaetze_custom.yaml` und
`prognosebasis_custom.yaml`. Fuer sie steht hier das Lesen und das Schreiben mit dem Kopf der
App; Schritt 8 raeumt die Namen auf.
"""

from __future__ import annotations

from typing import Any

from finctl import notizen as _notizen
from finctl.dateien import schreiben_wenn_geaendert, yaml_lesen
from finctl.pfade import CONFIG_DIR


def lesen(datei: str, schluessel: str) -> dict[str, Any]:
    pfad = CONFIG_DIR / datei
    if not pfad.exists():
        return {}
    spec = yaml_lesen(pfad) or {}
    return spec.get(schluessel) or {}


def schreiben(datei: str, schluessel: str, daten: dict[str, Any],
              kopf: str) -> None:
    """Mit Kopf, damit die Datei erklaert, was sie ist.

    Wer sie in einem Jahr im Editor oeffnet, soll nicht raten muessen, warum
    dieselbe Zahl an zwei Stellen steht und welche gewinnt.
    """
    import yaml

    sauber = {k: v for k, v in daten.items() if v not in (None, {}, "")}
    pfad = CONFIG_DIR / datei
    schreiben_wenn_geaendert(
        pfad, kopf + yaml.safe_dump(_notizen.mit_bereichen({schluessel: sauber}, pfad),
                                    allow_unicode=True, sort_keys=True))

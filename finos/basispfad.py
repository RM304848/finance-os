"""Der Basispfad hinter dem oeffentlichen Host, z. B. `/finos` (`FINOS_BASE_PATH`).

Ist Finance OS unter `https://<tailnet>.ts.net/finos/` erreichbar, entfernt der Proxy den
Pfad: die Routen bleiben unter `/`. Alles, was Finance OS nach draussen gibt (Links,
Weiterleitungen, Formulare, Statisches, Manifest, Service Worker), braucht den Pfad davor.
Eine Installation hat einen Basispfad, deshalb liest ihn dieses Modul aus der Umgebung und
nicht aus der Anfrage.
"""

from __future__ import annotations

import os

from zugang.config import base_path


def basis() -> str:
    """Der Basispfad, `""` wenn Finance OS unter `/` laeuft."""
    return base_path(os.environ.get("FINOS_BASE_PATH", ""))


def zu(pfad: str) -> str:
    """Ein Pfad von Finance OS, wie der Browser ihn braucht. Andere Adressen bleiben."""
    if pfad.startswith("/") and not pfad.startswith("//"):
        return basis() + pfad
    return pfad

"""Die alten Namen der Einstellungen, fuer eine Uebergangszeit.

Bis Version 0.6 hiess das Werkzeug `finctl`, und seine Einstellungen in der
Umgebung hiessen `FINCTL_DATEN`, `FINCTL_OHNE_PASSWORT` und so fort. Seit der
Umbenennung heissen sie `FINOS_…`. Eine bestehende Einrichtung -- ein Heimserver,
ein `export` in der Shell, ein Container -- soll deshalb nicht still auf den
falschen Datenordner zeigen, sondern weiterlaufen und sagen, was zu tun ist.

`uebernehmen()` laeuft beim ersten `import finos`, also bevor `pfade.py` den
Datenordner bestimmt. Ein alter Name wird in den neuen umgeschrieben und aus
der Umgebung genommen: Danach gibt es nur noch EINEN Namen, und wer ihn
entfernt (die Tests tun das mit `FINOS_DATEN`), entfernt ihn wirklich, statt
dass der alte von hinten wieder einspringt. Prozesse, die von hier aus
starten, erben den neuen Namen und warnen nicht noch einmal.

Steht beides da, gilt der neue Name.
"""

from __future__ import annotations

import os
import sys

ALT = "FINCTL_"
NEU = "FINOS_"


def uebernehmen(umgebung: dict[str, str] | None = None, *, warnen: bool = True) -> list[str]:
    """Alte `FINCTL_…` nach `FINOS_…` umschreiben. Gibt die alten Namen zurueck."""
    umgebung = os.environ if umgebung is None else umgebung
    alte = sorted(k for k in umgebung if k.startswith(ALT))
    for alt in alte:
        neu = NEU + alt[len(ALT):]
        wert = umgebung.pop(alt)
        if neu in umgebung:
            if warnen and umgebung[neu] != wert:
                print(f"Hinweis: {alt} wird nicht beachtet, es gilt {neu}={umgebung[neu]}.",
                      file=sys.stderr)
            continue
        umgebung[neu] = wert
        if warnen:
            print(f"Hinweis: {alt} heisst jetzt {neu}. Der alte Name gilt noch eine "
                  f"Weile; bitte umstellen.", file=sys.stderr)
    return alte

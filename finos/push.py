"""Push fuer die Erinnerung zum Monatsabschluss: die duenne Schicht ueber `melden` (ADR 0003).

Schluessel, Abos, Senden, der Block in den Einstellungen und der Teil des Service Workers
kommen aus dem Paket `melden` (vendor/). Diese Datei legt nur fest, was finos dazu sagt:

- wo der Schluessel liegt (`pfade.PUSH_SCHLUESSEL_PATH`, dieselbe Datei wie vor melden),
- den Kontakt (`FINOS_PUSH_KONTAKT`, sonst die oeffentliche Adresse `FINOS_PUBLIC_URL`;
  localhost wird nie gesendet),
- die Texte des Blocks auf Deutsch, wie sie auf der Seite Einstellungen stehen.

Gesendet wird nur, was `erinnerung.py` baut: ein generischer Text ohne Betrag, Konto oder Namen.
Die Routen liegen in `finos/web/routen/push.py`, die Erinnerung selbst in `erinnerung.py`.
"""

from __future__ import annotations

import logging
import os
import sqlite3

from melden import abos as melden_abos
from melden import texte as melden_texte
from melden.schluessel import KontaktFehler, SchluesselFehler, sicherstellen
from melden.schluessel import kontakt as melden_kontakt
from melden.senden import senden as melden_senden

from finos import pfade

log = logging.getLogger(__name__)

#: Die Umgebungsvariable fuer den Kontakt im Schluessel („sub“). Ohne sie gilt
#: `FINOS_PUBLIC_URL`; ohne beides wird nichts gesendet.
UMGEBUNG_KONTAKT = "FINOS_PUSH_KONTAKT"

#: Die Texte des Blocks, wie die Seite Einstellungen sie schon immer hatte. Was hier fehlt,
#: nimmt `melden` (Standardtexte).
TEXTE = melden_texte.mit({
    "erklaerung": "Am 5. eines Monats: nur die Zahl fehlender Auszüge und offener Stände.",
    "knopf_an": "Erinnerung einschalten",
    "zustand_offen": "Auf diesem Gerät ist die Erinnerung noch nicht erlaubt.",
    "zustand_ohne_abo": "Auf diesem Gerät ist die Erinnerung aus.",
    "zustand_aktiv": "Auf diesem Gerät ist die Erinnerung an.",
    "an_gut": "Die Erinnerung ist auf diesem Gerät eingeschaltet.",
    "aus_gut": "Die Erinnerung ist auf diesem Gerät ausgeschaltet.",
    "erlaubnis_fehlt": "Ohne die Erlaubnis im Browser gibt es keine Erinnerung.",
    "test_teilweise": "Testmeldung an {gesendet} von {abos} Geräten gesendet.",
    "test_kein_abo": "Auf diesem Gerät ist keine Erinnerung eingeschaltet.",
})


def tabelle_anlegen(con: sqlite3.Connection) -> None:
    """Legt `push_abo` an, wenn es sie nicht gibt; eine bestehende bleibt unberuehrt."""
    melden_abos.anlegen_tabelle(con)


def kontakt() -> str:
    """Der Kontakt fuer den Push-Dienst. Wirft `KontaktFehler`, wenn keiner brauchbar ist."""
    return melden_kontakt(umgebung=os.environ.get(UMGEBUNG_KONTAKT),
                          oeffentliche_url=os.environ.get("FINOS_PUBLIC_URL"))


def senden(con: sqlite3.Connection, abo: sqlite3.Row, nutzlast: dict) -> bool:
    """Schickt `nutzlast` an ein Abo; `True`, wenn der Push-Dienst sie angenommen hat.

    Wirft nie. Fehlt der Kontakt oder der Schluessel, wird nichts gesendet und das
    geschrieben: der Lauf der Erinnerung darf daran nicht fallen.
    """
    try:
        schluessel = sicherstellen(pfade.PUSH_SCHLUESSEL_PATH)
        absender = kontakt()
    except (KontaktFehler, SchluesselFehler) as fehler:
        log.warning("Push an Abo %s nicht gesendet: %s", abo["id"], fehler)
        return False
    return melden_senden(con, abo, nutzlast, schluessel=schluessel, kontakt=absender)

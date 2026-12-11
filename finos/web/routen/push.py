"""Push-Erinnerung: Geraet an- und abmelden, Testmeldung, alles aus `melden` (ADR 0003).

Die Wege liegen unter `/api/push/...` (wie vor melden): `GET schluessel`, `POST abo`,
`DELETE abo`, `POST test`. Ein Abo gehoert dem Nutzer, der es anlegt; abgemeldet wird nur das
eigene. Wer den Monatsabschluss sehen darf, bekommt die Erinnerung. Die Zugriffsklasse der Routen
(`zugriff.py`, `_tuer` in server.py) entscheidet, wer sie aufrufen darf: lesen fuer den Schluessel,
aendern fuer Abo und Test.
"""

from __future__ import annotations

from fastapi import Request
from melden.router import router as melden_router

from finos import erinnerung, pfade, push
from finos.web import basis


def _besitzer(request: Request) -> str | None:
    """Der angemeldete Nutzer; `None` heisst 401 in melden."""
    identitaet = getattr(request.state, "identitaet", None)
    return identitaet.user_id if identitaet is not None else None


router = melden_router(
    verbindung=lambda _request: basis.conn(),
    besitzer=_besitzer,
    testnutzlast=erinnerung.testnutzlast,
    schluessel_pfad=lambda: pfade.PUSH_SCHLUESSEL_PATH,
    kontakt=push.kontakt,
    praefix="/api/push",
)

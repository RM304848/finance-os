"""Push-Erinnerung: Geraet an- und abmelden, Testmeldung (ADR 0003).

Ein Abo gehoert dem Nutzer, der es anlegt; abgemeldet wird nur das eigene. Wer den Monatsabschluss
sehen darf, bekommt die Erinnerung. Die Zugriffsklasse der Routen (`zugriff.py`, `_tuer` in
server.py) entscheidet, wer sie aufrufen darf: lesen fuer den Schluessel, aendern fuer Abo und Test.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from finos import erinnerung, push
from finos.web import basis

router = APIRouter()


async def _json(request: Request) -> dict:
    try:
        daten = await request.json()
    except ValueError:
        raise push.UngueltigError("Die Anfrage ist kein JSON.") from None
    if not isinstance(daten, dict):
        raise push.UngueltigError("Die Anfrage ist kein JSON-Objekt.")
    return daten


@router.get("/api/push/schluessel")
def schluessel():
    return JSONResponse({"schluessel": push.oeffentlicher_schluessel()},
                        headers={"Cache-Control": "private, no-store"})


@router.post("/api/push/abo")
async def abo_anmelden(request: Request):
    try:
        daten = await _json(request)
        keys = daten.get("keys") if isinstance(daten.get("keys"), dict) else {}
        con = basis.conn()
        try:
            push.abo_speichern(con, request.state.identitaet.user_id, daten.get("endpoint"),
                               keys.get("p256dh"), keys.get("auth"))
        finally:
            con.close()
    except push.UngueltigError as fehler:
        return JSONResponse({"fehler": str(fehler)}, status_code=422)
    except sqlite3.IntegrityError:
        return JSONResponse({"fehler": "Dieses Konto ist hier nicht bekannt."}, status_code=422)
    return Response(status_code=204)


@router.delete("/api/push/abo")
async def abo_abmelden(request: Request):
    try:
        daten = await _json(request)
    except push.UngueltigError as fehler:
        return JSONResponse({"fehler": str(fehler)}, status_code=422)
    # Auch ein Abo, das es nicht (mehr) gibt, ist abgemeldet: 204 in beiden Faellen.
    con = basis.conn()
    try:
        push.abo_loeschen(con, request.state.identitaet.user_id, daten.get("endpoint"))
    finally:
        con.close()
    return Response(status_code=204)


@router.post("/api/push/test")
def testmeldung(request: Request):
    """Testmeldung an alle Geraete dieses Nutzers; zurueck kommt, wie viele sie angenommen haben."""
    con = basis.conn()
    try:
        abos = push.abos(con, request.state.identitaet.user_id)
        text = erinnerung.testnutzlast()
        gesendet = sum(push.senden(con, abo, text) for abo in abos)
    finally:
        con.close()
    return JSONResponse({"abos": len(abos), "gesendet": gesendet})

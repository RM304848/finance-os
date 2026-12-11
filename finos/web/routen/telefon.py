"""Finance OS als App auf dem Telefon: Manifest und Service Worker.

`/manifest.webmanifest` sagt dem Telefon Name, Symbole und Farben (iPhone: Teilen >
Zum Home-Bildschirm; Android: Installieren). `/sw.js` zeigt die Seite "nicht erreichbar",
wenn der Server nicht antwortet, und cacht sonst nichts; hinten dran kommt der Push-Teil von melden.
Beide und `/statisch/` sind ohne Anmeldung erreichbar (`server._tuer`): das Telefon holt sie
ohne Cookie, und keines enthaelt Daten aus dem Hauptbuch.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from melden import sw_push_text

from finos.web import basis

router = APIRouter()


@router.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(basis.manifest(), media_type="application/manifest+json")


@router.get("/sw.js")
def service_worker():
    # Von der Wurzel, sonst deckt er nur /statisch/ ab; no-cache, damit ein neuer
    # Worker beim naechsten Start ankommt. Hinten dran der Push-Teil von melden (ADR 0003).
    js = (basis.STATISCH / "sw.js").read_text(encoding="utf-8") + "\n" + sw_push_text()
    return Response(js, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

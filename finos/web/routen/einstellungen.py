"""Die Einstellungen: was dieses Geraet von der App mitgeteilt bekommt (ADR 0003).

Die Seite zeigt nur den Mitteilungsblock aus melden. Abo und Test laufen ueber die Wege
unter `/api/push` (`routen/push.py`).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from finos.web.basis import TEMPLATES

router = APIRouter()


@router.get("/einstellungen", response_class=HTMLResponse)
def einstellungen(request: Request):
    return TEMPLATES.TemplateResponse(request, "einstellungen.html", {})

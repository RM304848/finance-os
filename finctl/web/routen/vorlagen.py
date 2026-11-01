"""Vorlagen: ein Text zum Kopieren fuer ein Modell nach Wahl, und die Antwort zurueck.

Die Seite schickt nichts. Sie baut die Vorlage (`web/vorlagen.py`), der Haushalt
kopiert sie selbst, und die eingefuegte Antwort wird gelesen und geprueft. Sie
schreibt nichts: Eine Regel aus einem Vorschlag legt erst
`/api/regeln/vorschlaege/uebernehmen` an, nachdem jemand angehakt hat.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from finctl.rules import vorschlaege as vs
from finctl.web import vorlagen as _vl
from finctl.web.basis import TEMPLATES, conn, stueck

router = APIRouter()


def _vorlage(c, body: dict) -> _vl.Vorlage:
    texte = body.get("texte")
    return _vl.bauen(str(body.get("art") or ""), c, monat=str(body.get("monat") or ""),
                     frage=str(body.get("frage") or ""),
                     texte=[str(t) for t in texte] if isinstance(texte, list) else None)


@router.get("/vorlagen", response_class=HTMLResponse)
def vorlagen(request: Request, art: str = "einordnen", monat: str = "", frage: str = ""):
    """Die gewaehlte Vorlage samt Eingaben; ohne Angabe Einordnen."""
    from finctl import module

    arten = [a for a in _vl.ARTEN
             if a != "prognose" or module.seite_an("/konten", "/hochrechnung")]
    art = art if art in arten else "einordnen"
    c = conn()
    try:
        texte = _vl.einordnen_texte(c) if art == "einordnen" else []
        try:
            vorlage, fehler = _vl.bauen(art, c, monat=monat, frage=frage), ""
        except ValueError as e:
            vorlage, fehler = None, str(e)
    finally:
        c.close()
    return TEMPLATES.TemplateResponse(request, "vorlagen.html", {
        "reiter": [{"id": a, "label": _vl.ARTEN[a][0], "href": f"/vorlagen?art={a}"}
                   for a in arten],
        "art": art, "titel": _vl.ARTEN[art][0], "vorlage": vorlage, "fehler": fehler,
        "texte": texte, "monat": monat or _vl.vormonat(date.today()), "frage": frage,
        "frage_max": _vl.FRAGE_MAX})


@router.post("/api/vorlagen/vorlage")
async def api_vorlage(request: Request):
    """Die Vorlage neu bauen, mit den angehakten Texten, dem Monat oder der Frage."""
    body = await request.json()
    c = conn()
    try:
        return {"text": _vorlage(c, body).text}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        c.close()


@router.post("/api/vorlagen/pruefen")
async def api_pruefen(request: Request):
    """Die eingefuegte Antwort lesen und als Vorschlag zeigen. Schreibt nichts."""
    body = await request.json()
    antwort = str(body.get("antwort") or "")
    c = conn()
    try:
        if body.get("art") == "einordnen":
            zeilen = vs.antwort_lesen(antwort)
            if not zeilen:
                return JSONResponse(
                    {"error": "Keine Zeile der Form „Suchtext ; Kategorie“ gefunden."},
                    status_code=400)
            return {"html": stueck("_vorlage_antwort.html", art="einordnen",
                                   zeilen=vs.pruefen(c, zeilen))}
        v = _vorlage(c, body)
        return {"html": stueck("_vorlage_antwort.html", art=v.art,
                               erklaerung=_vl.erklaerung_lesen(antwort, v))}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        c.close()

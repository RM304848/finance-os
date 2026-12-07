"""Zugang: das eigene Passwort, und fuer den Betreiber Nutzer, Rollen und Anmeldeart.

Die Anmeldeseiten selbst (Start, Anmelden, Abmelden, Pocket ID) kommen von zugang. Hier
steht nur die Seite dazu: wer darf hinein und wie. Mit Pocket ID verwaltet der Server die
Nutzer (Gruppen `app-finos-*`), nicht diese Seite.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.datastructures import URL

from finos import anmeldung, basispfad, zugriff
from finos.web.basis import TEMPLATES

router = APIRouter()


def _kodiert(text: str) -> str:
    return str(URL("/").include_query_params(m=text).query).split("=", 1)[1]


def _zurueck(meldung: str = "", fehler: bool = False) -> RedirectResponse:
    ziel = "/zugang"
    if meldung:
        ziel += f"?{'fehler' if fehler else 'ok'}={_kodiert(meldung)}"
    return RedirectResponse(basispfad.zu(ziel), status_code=303)


def letzter_betreiber(z, user_id: str) -> bool:
    """Wuerde das Entfernen oder Entrechten dieses Nutzers niemanden mit `admin` uebrig lassen?"""
    rest = [u for u in z.users.list() if u.id != user_id and "admin" in u.roles]
    return not rest


@router.get("/zugang", response_class=HTMLResponse)
def seite(request: Request):
    z = anmeldung.zugang()
    ich = request.state.identitaet
    betreiber = zugriff.darf(ich, "betrieb")
    return TEMPLATES.TemplateResponse(request, "zugang.html", {
        "modus": z.mode, "betreiber": betreiber, "rollen": anmeldung.ROLLEN,
        "nutzer": z.users.list() if betreiber else [], "ich": ich,
        "eigenes_passwort": z.mode == "local",
        "ok": request.query_params.get("ok", ""),
        "fehler": request.query_params.get("fehler", "")})


@router.post("/zugang/passwort")
async def passwort(request: Request):
    z = anmeldung.zugang()
    f = await request.form()
    if f.get("neu", "") != f.get("wiederholung", ""):
        return _zurueck("Die beiden neuen Passwörter sind nicht gleich.", True)
    try:
        z.users.change_password(request.state.identitaet.user_id, str(f.get("aktuell", "")),
                                str(f.get("neu", "")), request.cookies.get(z.cookie))
    except anmeldung.KontoFehler as fehler:
        return _zurueck(str(fehler), True)
    return _zurueck("Passwort geändert. Andere Geräte sind abgemeldet.")


@router.post("/zugang/modus")
async def modus(request: Request):
    z = anmeldung.zugang()
    f = await request.form()
    try:
        z.set_mode(str(f.get("modus", "")), password=str(f.get("passwort") or "") or None)
    except anmeldung.KontoFehler as fehler:
        return _zurueck(str(fehler), True)
    return _zurueck("Gespeichert.")


@router.post("/zugang/nutzer")
async def nutzer_anlegen(request: Request):
    z = anmeldung.zugang()
    f = await request.form()
    rollen = tuple(r for r in anmeldung.ROLLEN if f.get(f"rolle_{r}"))
    try:
        z.users.create(str(f.get("name", "")).strip(), str(f.get("passwort", "")), rollen)
    except (anmeldung.KontoFehler, ValueError) as fehler:
        return _zurueck(str(fehler), True)
    return _zurueck("Nutzer angelegt.")


@router.post("/zugang/nutzer/rollen")
async def nutzer_rollen(request: Request):
    z = anmeldung.zugang()
    f = await request.form()
    kennung = str(f.get("id", ""))
    rollen = tuple(r for r in anmeldung.ROLLEN if f.get(f"rolle_{r}"))
    if "admin" not in rollen and letzter_betreiber(z, kennung):
        return _zurueck("Es muss mindestens eine Person mit der Rolle admin bleiben.", True)
    z.users.set_roles(kennung, rollen)
    return _zurueck("Gespeichert.")


@router.post("/zugang/nutzer/passwort")
async def nutzer_passwort(request: Request):
    z = anmeldung.zugang()
    f = await request.form()
    try:
        z.users.set_password(str(f.get("id", "")), str(f.get("passwort", "")))
    except anmeldung.KontoFehler as fehler:
        return _zurueck(str(fehler), True)
    return _zurueck("Passwort gesetzt.")


@router.post("/zugang/nutzer/entfernen")
async def nutzer_entfernen(request: Request):
    z = anmeldung.zugang()
    f = await request.form()
    kennung = str(f.get("id", ""))
    if letzter_betreiber(z, kennung):
        return _zurueck("Die letzte Person mit der Rolle admin bleibt.", True)
    z.users.delete(kennung)
    return _zurueck("Entfernt. Die Finanzdaten bleiben.")

"""Die App und die Tuer davor.

Bound to 127.0.0.1 only, and the data never leaves the machine. There is no
CDN dependency either: the page ships its own CSS and a little vanilla
JavaScript, so the dashboard works with no network at all.

Anything saved here is written with source='manual', so it is sticky:
`categorize --recompute` rebuilds every rule-derived split and never touches
what you decided by hand.

Die Seiten selbst stehen in `finos/web/routen/`, je Seitengruppe ein Modul.
Hier stehen nur noch die App, die Anmeldung und das Zusammenhaengen -- diese
Datei war fast 4.000 Zeilen lang und enthielt 57 Routen, und eine Seite zu finden
hiess, an allen anderen vorbeizuscrollen.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import ChoiceLoader, FileSystemLoader
from melden import STATISCH as MELDEN_STATISCH
from zugang import Identity

from finos import anmeldung, basispfad, erinnerung, zugriff
from finos import nachfuehren as _nachfuehren
from finos import ops as _ops  # noqa: F401 -- schliesst die Module an
from finos.ledger import db as ledger
from finos.web import datum, rahmen

# Namen, die ausserhalb an `finos.web.server` haengen: die Tests holen sie
# hier ab, und `finos serve` startet `finos.web.server:app`. Sie stehen
# inzwischen woanders -- hier bleiben sie erreichbar, damit die Aufteilung
# keine Aufruferaenderung erzwingt.
from finos.web.basis import (  # noqa: F401
    CONFIG_DIR,
    DB_PATH,
    STATISCH,
    TEMPLATES,
    _bindung_text,
    betrag,
    conn,
    euro,
)
from finos.web.routen import (
    abos,
    annahmen,
    auswertung,
    buchungen,
    einlesen,
    einrichtung,
    einstellungen,
    energie,
    immobilien,
    kategorien,
    konten,
    kredite,
    planung,
    push,
    regeln,
    reihen,
    renten,
    start,
    system,
    telefon,
    vorlagen,
    vorschlaege,
    ziele,
    zugang,
)
from finos.web.routen.annahmen import _setting_pruefen  # noqa: F401


@asynccontextmanager
async def _lebensdauer(_app: FastAPI):
    """Beim Start einen bestehenden Datenordner auf diesen Code bringen.

    Nicht beim Import: Ein Import darf keine Datei in `config/` schreiben.
    """
    import os

    from finos import anmeldung

    # Prueft nur FINOS_PUBLIC_URL: die Bindeadresse kennt der Start hier nicht. Anfragen, die
    # nicht am Loopback-Socket ankommen, bekommen ohne Anmeldung keine Rolle (`_tuer`).
    anmeldung.ohne_passwort_pruefen(os.environ)
    _nachfuehren.beim_start()
    # Erinnerung zum Monatsabschluss (ADR 0003): Schleife im Hintergrund bis zum Ende des Servers.
    async with erinnerung.laufen():
        yield


app = FastAPI(title="Finance OS", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=_lebensdauer)

#: Die Pruefvorschau (`--ohne-passwort`) ist niemand und darf alles, aber nur am Loopback.
_VORSCHAU = Identity("vorschau", "Vorschau", None, frozenset(), frozenset(anmeldung.ROLLEN))
#: Ohne Anmeldung, aber nicht am Loopback: keine Rolle, also keine Seite und keine Schnittstelle.
_OHNE_ROLLE = Identity("ohne-rolle", "Ohne Rolle", None, frozenset(), frozenset())
_LOOPBACK = ("127.0.0.1", "::1")


def _ohne_anmeldung() -> bool:
    """Pruefvorschau: `finos serve --ohne-passwort` setzt `FINOS_OHNE_PASSWORT=1`.

    Der Schalter gilt fuer den ganzen Prozess; wer ihn bekommt, entscheidet `_tuer` je
    Anfrage anhand des Serversockets (`_am_loopback`).
    """
    import os

    return os.environ.get("FINOS_OHNE_PASSWORT") == "1"


def _am_loopback(request: Request) -> bool:
    """Ob die Anfrage an einem Loopback-Socket ankam (`scope["server"]`, uvicorn: die
    lokale Adresse der Verbindung), nicht ob sie von dort stammt. Fehlt sie: nicht lokal."""
    server = request.scope.get("server")
    return bool(server) and server[0] in _LOOPBACK


@app.middleware("http")
async def _modul_aus(request: Request, call_next):
    """Seiten ausgeschalteter Module antworten mit einem Hinweis statt der Seite.

    Aus der Navigation verschwinden sie ohnehin; das hier faengt Lesezeichen
    und alte Links. Nur Seiten: die Schnittstellen darunter bleiben, weil sie
    nichts zeigen und ein Umschalten mitten im Speichern nichts abbrechen soll.
    Steht VOR `_tuer` im Code und laeuft damit NACH der Anmeldung.
    """
    from finos import module as _module

    pfad = request.url.path
    if request.method == "GET" and not pfad.startswith("/api/"):
        m = _module.modul_der_seite(pfad)
        if m is not None and m.id not in _module.aktive():
            return TEMPLATES.TemplateResponse(request, "modul_aus.html",
                                              {"modul": m}, status_code=404)
    return await call_next(request)


@app.middleware("http")
async def _tuer(request: Request, call_next):
    """Herkunftspruefung und Anmeldung, dann die Zugriffsfunktion (`zugriff.py`).

    Die Herkunftspruefung gilt IMMER: eine fremde Webseite kann auch auf localhost einen
    POST schicken. Wer nicht angemeldet ist, kommt nur auf offene Pfade (Telefon-Manifest,
    Lebenszeichen, Dateien, Anmeldeseiten); wer angemeldet ist, nur dorthin, wo seine Rolle
    es erlaubt -- der Betreiber (`admin`) nie auf Finanzseiten.
    """
    from finos.web import auth as _auth

    if (request.method not in ("GET", "HEAD", "OPTIONS")
            and not _auth.herkunft_passt(request.headers.get("origin"),
                                         request.headers.get("host"))):
        return JSONResponse(
            {"error": "Aufruf von einer fremden Seite abgelehnt."},
            status_code=403)

    pfad = request.url.path
    art = zugriff.klasse(request.method, pfad)
    if art == "offen":
        return await call_next(request)
    if _ohne_anmeldung():
        identitaet = _VORSCHAU if _am_loopback(request) else _OHNE_ROLLE
    else:
        try:
            identitaet = anmeldung.zugang().require(request)
        except HTTPException as weiter:
            if weiter.status_code != 303:
                raise
            if pfad.startswith("/api/"):
                return JSONResponse({"error": "nicht angemeldet"}, status_code=401)
            return RedirectResponse(weiter.headers["Location"], status_code=303)
    request.state.identitaet = identitaet
    if zugriff.darf(identitaet, art):
        return await call_next(request)
    if pfad == "/" and zugriff.darf(identitaet, "betrieb"):
        return RedirectResponse(basispfad.zu("/einrichtung"), status_code=303)
    if pfad.startswith("/api/"):
        return JSONResponse({"error": "keine Berechtigung"}, status_code=403)
    text = ("Dafür fehlt deiner Rolle das Recht." if identitaet.roles
            else "Dein Konto hat in Finance OS keine Rolle.")
    return TEMPLATES.TemplateResponse(request, "verweigert.html", {
        "text": text, "betrieb": zugriff.darf(identitaet, "betrieb")}, status_code=403)


@app.middleware("http")
async def _daten_deutsch(request: Request, call_next):
    """Seiten und Fehlermeldungen zeigen Daten als TT.MM.JJJJ (finos/web/datum.py)."""
    antwort = await call_next(request)
    art = antwort.headers.get("content-type", "")
    seite = art.startswith("text/html")
    fehler = antwort.status_code >= 400 and art.startswith("application/json")
    if not (seite or fehler):
        return antwort
    roh = b"".join([teil async for teil in antwort.body_iterator]).decode()
    headers = {k: v for k, v in antwort.headers.items() if k.lower() != "content-length"}
    if seite:
        roh = datum.html_deutsch(roh)
    else:
        daten = json.loads(roh)
        if isinstance(daten, dict) and isinstance(daten.get("error"), str):
            daten["error"] = datum.meldung(daten["error"])
            roh = json.dumps(daten, ensure_ascii=False)
    return Response(roh, status_code=antwort.status_code, headers=headers)


app.add_middleware(datum.Datumsformat)


@app.exception_handler(ledger.EingabeError)
async def _eingabefehler(request: Request, fehler: ledger.EingabeError) -> JSONResponse:
    """Eine Zahl, die der Server nicht eindeutig lesen kann: Meldung statt Raten."""
    return JSONResponse({"error": str(fehler), "feld": fehler.feld}, status_code=400)


class _ZugangsSeiten:
    """Die Anmeldeseiten von zugang, fuer das Hauptbuch, das gerade gilt.

    Das `Zugang` entsteht erst bei der ersten Anfrage (und wechselt, wenn ein Test oder ein
    anderer Datenordner ein anderes liefert): beim Import darf keine Datei entstehen.
    """

    def __init__(self) -> None:
        self._apps: dict[int, FastAPI] = {}

    async def __call__(self, scope, receive, send) -> None:
        z = anmeldung.zugang()
        if id(z) not in self._apps:
            seiten = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
            z.add_template_globals(**TEMPLATES.env.globals)
            z._jinja.filters.update(TEMPLATES.env.filters)
            z._jinja.loader = ChoiceLoader(
                [z._jinja.loader, FileSystemLoader(str(rahmen.VORLAGEN))])
            z.install(seiten)
            self._apps[id(z)] = seiten
        await self._apps[id(z)](scope, receive, send)


_zugangsseiten = _ZugangsSeiten()
for _pfad in ("/einrichten", "/anmeldung", "/abmelden", "/auth/login", "/auth/callback"):
    app.add_route(_pfad, _zugangsseiten, methods=["GET", "POST"], include_in_schema=False)

# Die Reihenfolge ist Lesereihenfolge, keine Bedeutung: keine zwei Routen
# teilen sich einen Pfad, also entscheidet sie nichts.
for _teil in (start, buchungen, konten, abos, auswertung, immobilien, kredite,
              planung, ziele, renten, annahmen, regeln, reihen, kategorien, energie,
              system, einrichtung, einlesen, vorlagen, vorschlaege, telefon, zugang, push,
              einstellungen):
    app.include_router(_teil.router)
app.include_router(rahmen.router)
app.mount("/gefuehl/static", StaticFiles(directory=rahmen.STATISCH), name="gefuehl-static")
# Vor dem Ordner `statisch`: das Skript von melden liegt unter `/statisch/melden/`.
app.mount("/statisch/melden", StaticFiles(directory=str(MELDEN_STATISCH)), name="melden")
app.mount("/statisch", StaticFiles(directory=STATISCH), name="statisch")

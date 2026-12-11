"""Der Rahmen jeder Seite: gefuehls Shell mit den fuenf Bereichen von Finance OS.

Auf dem Telefon die Leiste unten, am Rechner die Seitenleiste. Was zu einem Bereich gehoert,
steht ueber der Seite; was keinen eigenen Platz in der Leiste hat, unter "Mehr" (/mehr).
"""

from __future__ import annotations

from functools import cache

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from gefuehl import Gefuehl, Section
from gefuehl.praeferenz import (
    COOKIE_NAME,
    EIN_JAHR,
    MODI,
    Praeferenz,
    kodiere,
    sichere_weiterleitung,
)
from gefuehl.shell import PACKAGE, SHARED_DOMAIN

from finos import basispfad
from finos import module as _module

#: Je Bereich: Schluessel, Name, Symbol, seine Gruppen (Name, Seiten). Der erste Link ist das
#: Ziel der Leiste. "Mehr" fuehrt auf /mehr.
BEREICHE = (
    ("abschluss", "Abschluss", "heute", (
        ("Abschluss", (("/monatsabschluss", "Monatsabschluss"),)),)),
    ("rueckblick", "Rückblick", "liste", (
        ("Rückblick", (("/rueckblick", "Rückblick"), ("/transactions", "Buchungen"))),)),
    ("planung", "Planung", "topf", (
        ("Planung", (("/planung", "Planung"), ("/ziele", "Ziele"),
                     ("/hochrechnung", "Hochrechnung"))),)),
    ("konten", "Konten", "geld", (
        ("Konten", (("/konten", "Konten"),)),)),
    ("mehr", "Mehr", "mehr", (
        ("Objekte", (("/immobilien", "Objekte"), ("/kredite", "Kredite"), ("/steuer", "Steuer"))),
        ("Verträge", (("/vertraege", "Verträge"), ("/energie", "Energie"),
                      ("/renten", "Rentenquellen"))),
        ("Einstellungen", (("/einstellungen", "Einstellungen"),)),
        ("Stammdaten", (("/annahmen", "Annahmen"), ("/kategorien", "Kategorien"),
                        ("/regeln", "Regeln"), ("/reihen", "Reihen"), ("/vorlagen", "Vorlagen"),
                        ("/vorschlaege", "Vorschläge"), ("/einrichtung", "Einrichtung"))))),
)

#: Seiten, die zu einem Link gehoeren, aber nicht unter seiner Adresse liegen.
UNTERSEITEN = {"/immobilie": "/immobilien", "/tx": "/transactions", "/abos": "/vertraege",
               "/prognosebasis": "/annahmen", "/strom": "/energie"}


def _unter(pfad: str, adresse: str) -> bool:
    return pfad == adresse or pfad.startswith(adresse + "/")


def gruppen(aktiv: set[str] | None = None) -> list[dict]:
    """Alle Gruppen mit den Seiten eingeschalteter Module; leere Gruppen fehlen."""
    aktiv = _module.aktive() if aktiv is None else aktiv
    out = []
    for bereich, _, _, teile in BEREICHE:
        for name, links in teile:
            an = [{"href": h, "name": n} for h, n in links if _module.seite_an(h, aktiv=aktiv)]
            if an:
                out.append({"bereich": bereich, "name": name, "links": an})
    return out


def _lage(pfad: str, alle: list[dict]) -> tuple[str | None, str | None, dict | None]:
    """Bereich, Link und Gruppe, zu denen `pfad` gehoert."""
    for kurz, ziel in UNTERSEITEN.items():
        if _unter(pfad, kurz):
            pfad = ziel
    for g in alle:
        for link in g["links"]:
            if _unter(pfad, link["href"]):
                return g["bereich"], link["href"], g
    return ("mehr" if pfad in ("/mehr", "/zugang", "/handbuch") else None), None, None


@cache
def _gefuehl(hosted: bool, base: str) -> Gefuehl:
    """Ein Bauplan der Shell je Fall: hinter Pocket ID (`hosted`) oder auf diesem Rechner,
    und je Basispfad (`FINOS_BASE_PATH`)."""
    return Gefuehl(app="finos", name="Finance OS", hosted=hosted, base=base,
                   sections=[Section(k, n, "/" + k, s) for k, n, s, _ in BEREICHE])


def _hosted() -> bool:
    from finos import anmeldung

    return bool(anmeldung.zugang().config.pocket_id)


def rahmen(request: Request, titel: str) -> dict:
    """Was base.html braucht: gefuehls `gf` und die Links ueber der Seite."""
    alle = gruppen()
    bereich, link, gruppe = _lage(request.url.path, alle)
    # gefuehl zeigt drei bis fuenf Bereiche; ohne Prognose fallen zwei weg.
    sections = []
    for key, name, symbol, _ in BEREICHE:
        ziele = [x["href"] for g in alle if g["bereich"] == key for x in g["links"]]
        if key == "mehr":
            sections.append(Section(key, name, "/mehr", symbol))
        elif ziele:
            sections.append(Section(key, name, ziele[0], symbol))
    gf = _gefuehl(_hosted(), basispfad.basis()).context(
        request, title=titel, active=bereich, sections=sections)["gf"]
    unter = gruppe["links"] if gruppe and len(gruppe["links"]) > 1 else []
    return {"gf": gf, "unter": unter, "hier": link, "angemeldet": _angemeldet()}


def _angemeldet() -> bool:
    """Ob jemand angemeldet ist (Pocket ID oder eigene Passwoerter). Ohne Anmeldung gibt es
    nichts abzumelden, also fehlt der Punkt im Konto-Menue."""
    from finos import anmeldung

    return anmeldung.zugang().mode in ("local", "pocket-id")


router = APIRouter()


@router.post("/gefuehl/praeferenz")
def darstellung(request: Request, modus: str = Form(""), weiter: str = Form("/")):
    """Dunkel, Hell oder wie das Geraet. Die Sprache bleibt: Finance OS spricht Deutsch."""
    hosted = _hosted()
    base = basispfad.basis()
    alt = _gefuehl(hosted, base).praeferenz(request)
    neu = Praeferenz(modus if modus in MODI else alt.modus, alt.sprache)
    antwort = RedirectResponse(basispfad.zu(sichere_weiterleitung(weiter)), status_code=303)
    # Unter einem Basispfad ein Cookie nur fuer diesen Rechner, wie gefuehls Shell es setzt
    # (`cookie_domain`): die Domain des Hosts gilt dann nicht fuer die anderen Apps.
    antwort.set_cookie(COOKIE_NAME, kodiere(neu), max_age=EIN_JAHR, path="/", secure=hosted,
                       domain=SHARED_DOMAIN if hosted and not base else None,
                       httponly=True, samesite="lax")
    return antwort


STATISCH = PACKAGE / "static"
VORLAGEN = PACKAGE / "templates"

"""Was alle Seiten des Dashboards brauchen.

Die Verbindung zur Datenbank, die Vorlagen, die Geldformatierung und die
SQL-Bausteine fuer Zeitraum und Basis. Das stand frueher im Kopf von
server.py, zusammen mit 57 Routen -- wer eine Seite suchte, scrollte an allem
vorbei.

Hier haengt nichts an FastAPI: dieses Modul kennt weder `app` noch einen
Router, damit die Richtung der Abhaengigkeiten eindeutig bleibt.
"""

from __future__ import annotations

import datetime as _dtm
import hashlib
import sqlite3
from pathlib import Path

from fastapi.templating import Jinja2Templates
from gefuehl import tokens as _tokens
from jinja2 import ChoiceLoader, FileSystemLoader
from melden import STATISCH as MELDEN_STATISCH
from melden import VORLAGEN as MELDEN_VORLAGEN
from starlette.datastructures import QueryParams
from starlette.responses import RedirectResponse

import finos as _finos
from finos import basispfad
from finos import module as _module
from finos import notizen as _notizen
from finos import pfade as _p
from finos import push as _push
from finos.forecast.herkunft import prozent
from finos.ledger import db as ledger
from finos.web import datum as _datum
from finos.web import rahmen as _rahmen
from finos.web import vorschlaege as _vorschlaege

# Weitergereicht, nicht selbst gebildet: `server.py` haelt die alten Namen
# erreichbar, damit die Aufteilung in Router keine Aufruferaenderung erzwingt.
CONFIG_DIR = _p.CONFIG_DIR
DB_PATH = _p.DB_PATH
TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
#: Die eigenen Vorlagen zuerst, dann gefuehls Shell und Bausteine (`gefuehl/...`).
TEMPLATES.env.loader = ChoiceLoader([TEMPLATES.env.loader,
                                     FileSystemLoader(str(_rahmen.VORLAGEN)),
                                     FileSystemLoader(str(MELDEN_VORLAGEN))])
TEMPLATES.env.globals["rahmen"] = _rahmen.rahmen
#: Der Basispfad hinter dem oeffentlichen Host (`FINOS_BASE_PATH`, leer am eigenen Rechner).
#: Vorlagen setzen ihn vor jede Adresse, die der Browser braucht: `{{ B }}/monatsabschluss`.
TEMPLATES.env.globals["B"] = basispfad.basis()
#: Fuer Adressen aus dem Code, die keinen Vorspann haben: `{{ l.href|zu }}`.
TEMPLATES.env.filters["zu"] = basispfad.zu
#: Symbole, Service Worker und die Seite "nicht erreichbar" (`/statisch/...`, `/sw.js`).
STATISCH = Path(__file__).parent / "statisch"
#: Die Texte des Einstellungsblocks von melden, auf Deutsch (finos/push.py).
TEMPLATES.env.globals["melden_texte"] = _push.TEXTE
#: Fingerabdruck der Symbole fuer `?v=...`: ein Telefon merkt sich ein Symbol lange.
SYMBOL_STAND = hashlib.sha256(b"".join(
    p.read_bytes() for p in sorted(STATISCH.glob("symbol*.png")))).hexdigest()[:8]
TEMPLATES.env.globals["symbol_stand"] = SYMBOL_STAND


def melden_skript() -> str:
    """Das Skript des Einstellungsblocks (melden), mit Fingerabdruck. server.py liefert es unter
    `/statisch/melden/` aus; der Fingerabdruck laesst ein Telefon eine neue Fassung holen."""
    stand = hashlib.sha256((MELDEN_STATISCH / "melden.js").read_bytes()).hexdigest()[:10]
    return basispfad.zu(f"/statisch/melden/melden.js?v={stand}")


TEMPLATES.env.globals["melden_skript"] = melden_skript


def grundfarbe() -> str:
    """gefuehls Grund im dunklen Thema (der Vorgabe): Startbild und Titelleiste der
    installierten App, bevor die Seite geladen ist."""
    return _tokens.MODES["Dunkel"]["grund"]


def manifest() -> dict:
    """Das Web-App-Manifest: Name, Symbole und Farben der App auf dem Startbildschirm."""
    farbe = grundfarbe()
    symbole = [("symbol-192.png", "192x192", "any"), ("symbol-512.png", "512x512", "any"),
               ("symbol-maskable-512.png", "512x512", "maskable")]
    return {
        "name": "Finance OS", "short_name": "Finance OS", "lang": "de",
        "description": "Haushaltsfinanzen, lokal.",
        "id": basispfad.zu("/"), "start_url": basispfad.zu("/monatsabschluss"),
        "scope": basispfad.zu("/"), "display": "standalone",
        "background_color": farbe, "theme_color": farbe,
        "icons": [{"src": basispfad.zu(f"/statisch/{name}?v={SYMBOL_STAND}"), "sizes": groesse,
                   "type": "image/png", "purpose": zweck} for name, groesse, zweck in symbole]
                 + [{"src": basispfad.zu(f"/statisch/symbol.svg?v={SYMBOL_STAND}"), "sizes": "any",
                     "type": "image/svg+xml", "purpose": "any"}],
    }


def lies_texte(body: dict, felder: dict[str, str]) -> dict:
    """Eingaben, die als Text kommen, vom Server lesen lassen.

    Der Browser nimmt auf, was getippt wurde, und schickt es unveraendert als
    `<feld>_text`; die Zahl daraus bildet der Server, mit derselben Funktion
    wie bei den Auszuegen. Frueher rechnete jede Seite selbst, und auf /split
    wurde "1.234,56" als 1,23 EUR gelesen.

    `felder` sagt je Feld, was es ist: "betrag" (Euro -> Cent), "zahl" (wie
    getippt, etwa Prozentpunkte), "anteil" (Prozent -> Anteil) oder "jahre".
    Ein leerer Text ist `None`. Wer das Feld ohne `_text` schickt, wird wie
    bisher gelesen. Eine Zahl, die der Server nicht eindeutig lesen kann, wird
    `EingabeError`; die App beantwortet sie mit 400 und der Meldung.
    """
    lesen = {"betrag": ledger.parse_eingabe_betrag, "zahl": ledger.parse_eingabe_zahl,
             "anteil": ledger.prozent_als_anteil,
             "jahre": lambda t: int(ledger.parse_eingabe_zahl(t))}
    for feld, art in felder.items():
        roh = body.get(f"{feld}_text")
        if roh is None:
            continue
        try:
            body[feld] = None if str(roh).strip() == "" else lesen[art](roh)
        except ledger.EingabeError as fehler:
            raise ledger.EingabeError(str(fehler), feld) from None
    return body


def euro(cents: int | None) -> str:
    return ledger.format_eur(cents or 0)


def betrag(cents: int | None) -> str:
    """Ein Betrag fuer ein EINGABEFELD: deutsch, ohne Waehrungszeichen.

    Die Felder trugen bisher, was Python ausspuckt -- "72.0", "4671.00",
    "831000.0". Gelesen wurden sie von einem Parser, der den Punkt als
    Tausendertrennung wegwirft, denn genau das ist er auf deutschen
    Eingaben. Aus 4671.00 wurden so 467.100,00: Faktor hundert, ausgeloest
    davon, dass jemand auf Speichern drueckt, ohne etwas geaendert zu haben.

    Ausgabe und Eingabe muessen dieselbe Sprache sprechen. Der Parser in
    base.html liest inzwischen beide Schreibweisen, aber darauf soll sich hier
    nichts verlassen muessen.
    """
    if cents is None:
        return ""
    return f"{cents / 100:,.2f}".replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


#: Gesetzt vom Starter (finos/starter.py): beendet den Server. `None`, wenn
#: die App mit `finos serve` laeuft -- dann beendet man sie im Terminal, und
#: ein Knopf dafuer waere einer, der nichts tut.
BEENDEN = None


def app_modus() -> bool:
    """Laeuft die App aus dem Paket (Doppelklick), nicht aus `finos serve`?"""
    return BEENDEN is not None


def _bindung_text() -> str:
    from finos.web import auth as _auth

    # Der Starter bindet immer an diesen Rechner, egal was server.yaml sagt.
    if app_modus():
        return "localhost only"
    host, _ = _auth.bindung()
    if host in ("127.0.0.1", "localhost", "::1"):
        return "localhost only"
    from finos import anmeldung

    angemeldet = anmeldung.zugang().mode in ("local", "pocket-id")
    return f"im Netz ({host})" + ("" if angemeldet else " · OHNE ANMELDUNG")


TEMPLATES.env.globals["bindung_text"] = _bindung_text
TEMPLATES.env.globals["app_modus"] = app_modus
# Steht unten auf jeder Seite: danach fragt die Vorlage fuer Rueckmeldungen.
TEMPLATES.env.globals["version"] = _finos.__version__
# Die Navigation zeigt nur Seiten eingeschalteter Module (finos/module.py).
# `aktive_module` einmal je Seite, `seite_an` je Link mit dieser Menge.
TEMPLATES.env.globals["aktive_module"] = _module.aktive
TEMPLATES.env.globals["seite_an"] = _module.seite_an
# Die Zahl offener Vorschlaege einer KI steht in der Navigation (ADR 0002).
TEMPLATES.env.globals["offene_vorschlaege"] = _vorschlaege.anzahl
TEMPLATES.env.filters["euro"] = euro
TEMPLATES.env.filters["betrag"] = betrag
TEMPLATES.env.filters["prozent"] = prozent


def vorzeichen(cents) -> str:
    """Die Farbklasse eines Betrags mit Richtung: rot raus, gruen rein, null ohne.

    Eine Regel fuer die ganze App (docs/design_conventions.yaml, vorzeichenfarbe):
    Rueckblick faerbte, Vertraege und Planung zeigten dieselben Betraege in
    Textfarbe.
    """
    if cents is None or cents == 0:
        return ""
    return "neg" if cents < 0 else "pos"


TEMPLATES.env.filters["vz"] = vorzeichen


def stueck(vorlage: str, **kontext) -> str:
    """Ein Stück Seite, gerendert aus derselben Vorlage, die die Seite einbindet.

    Skripte setzen Tabellenzeilen und Editoren nicht selbst zusammen
    (docs/design_conventions.yaml, html-vom-server): die Schnittstelle liefert
    das fertige Stück als `html`, das Skript setzt es ein. Die Seite bindet
    dieselbe Vorlage mit `{% include %}` ein, sodass beide gleich aussehen.
    """
    return _datum.html_deutsch(TEMPLATES.get_template(vorlage).render(**kontext))


def adresse(request, pfad: str | None = None, **setzen) -> str:
    """Die Adresse der Seite mit ausgetauschten Parametern -- fuer Reiter.

    Was sonst gefiltert ist, bleibt: ein Reiter wechselt die Ansicht, nicht
    das Konto oder den Zeitraum. Ein leerer Wert nimmt den Parameter heraus.
    """
    params = [(k, v) for k, v in request.query_params.multi_items() if k not in setzen]
    params += [(k, str(v)) for k, v in setzen.items() if v not in (None, "")]
    pfad = request.url.path if pfad is None else pfad
    return basispfad.zu(pfad) + (f"?{QueryParams(params)}" if params else "")


def zeitraeume(heute: _dtm.date, alle_von: str = "") -> list[tuple[str, str, str]]:
    """Die Zeitraeume neben von/bis, als (Text, von, bis) in ISO.

    Kalendergrenzen statt "die letzten 30 Tage", weil die Frage meist "was
    war im September" lautet. Die eine rollende Spanne sind 90 Tage, die
    Vorgabe von Buchungen zuordnen. `alle_von` ist dort der erste Buchungstag,
    weil ein leeres "von" schon die Vorgabe meint.
    """
    monat = heute.replace(day=1)
    vormonat = (monat - _dtm.timedelta(days=1)).replace(day=1)
    return [("alle", alle_von, ""),
            ("dieser Monat", monat.isoformat(), ""),
            ("letzter Monat", vormonat.isoformat(), (monat - _dtm.timedelta(days=1)).isoformat()),
            ("90 Tage", (heute - _dtm.timedelta(days=90)).isoformat(), ""),
            ("dieses Jahr", f"{heute.year}-01-01", ""),
            ("letztes Jahr", f"{heute.year - 1}-01-01", f"{heute.year - 1}-12-31")]


def umleiten(request, pfad: str, anker: str = "", **setzen) -> RedirectResponse:
    """Eine zusammengelegte Seite auf ihren neuen Ort, samt ihrer Parameter.

    307 statt 301: einen dauerhaften Umzug merkt sich der Browser fuer immer,
    und eine Umleitung, die sich spaeter noch einmal aendert, fuehrte dann
    weiter zum alten Ziel.
    """
    ziel = adresse(request, pfad, **setzen) + (f"#{anker}" if anker else "")
    return RedirectResponse(ziel, status_code=307)


TEMPLATES.env.globals["adresse"] = adresse


def conn() -> sqlite3.Connection:
    return ledger.connect(DB_PATH)


def _summe(rows_or_conn, sql: str = "", args=()) -> dict:
    """Anzahl und Summe einer gefilterten Menge, getrennt nach Richtung.

    Eine Nettosumme aus gemischten Vorzeichen luegt: 0,00 kann heissen
    "nichts passiert" oder "12.000 raus und 12.000 rein". Beide Richtungen
    kommen deshalb mit zurueck und werden angezeigt, sobald es beide gibt.

    Nimmt entweder eine fertige Zeilenliste (dann wird in Python gezaehlt)
    oder eine Verbindung samt Abfrage, die vier Werte liefert.
    """
    if not sql:
        betraege = [int(r["amount_cents"] or 0) for r in rows_or_conn]
        return {"n": len(betraege), "netto": sum(betraege),
                "raus": sum(x for x in betraege if x < 0),
                "rein": sum(x for x in betraege if x > 0)}
    n, netto, raus, rein = rows_or_conn.execute(sql, args).fetchone()
    return {"n": n or 0, "netto": netto or 0, "raus": raus or 0, "rein": rein or 0}


def categories(c: sqlite3.Connection) -> list[dict]:
    """Leaf categories only -- parents are headings, not destinations."""
    return [
        {"id": r["id"], "label": f"{r['parent']} / {r['name']}",
         "tax": r["default_tax_id"]}
        for r in c.execute(
            """
            SELECT child.id, child.name, child.default_tax_id, parent.name AS parent
            FROM   mgmt_categories child
            JOIN   mgmt_categories parent ON parent.id = child.parent_id
            WHERE  child.active = 1
            ORDER  BY parent.sort_order, child.sort_order
            """
        )
    ]


def tax_categories(c: sqlite3.Connection) -> list[dict]:
    return [
        {"id": r["id"], "label": f"{r['parent']} / {r['name']}",
         "needs_property": bool(r["requires_property"])}
        for r in c.execute(
            """
            SELECT child.id, child.name, parent.name AS parent, child.requires_property
            FROM   tax_categories child
            JOIN   tax_categories parent ON parent.id = child.parent_id
            WHERE  child.active = 1
            ORDER  BY parent.sort_order, child.sort_order
            """
        )
    ]


# ------------------------------------------------------------------ views


def period_clause(year: str) -> tuple[str, list]:
    """Date filter for a dashboard period.

    'all' means lifetime; anything else is a single year. Defaulting to the
    current year matters once more than one year is loaded: a table headed
    2026 that silently also contains 2027 is worse than no table.
    """
    if year == "all":
        return "1=1", []
    return "substr(t.booking_date,1,4) = ?", [year]


# Categories that move capital rather than spend it. Purchase instalments buy
# an asset; an ETF sale is wealth changing form. Both are real money and
# neither is consumption, and mixing them into a "where does it go" share
# makes every running cost look negligible beside them -- 78.000 of purchase
# instalments put the 2026 total at 174% of income and pushed the biggest
# everyday category to 1,3%.
#
# Excluded from the default view, never hidden: `?basis=alles` shows everything.
CAPITAL_PREFIXES = ("investment/", "immobilie/kaufnebenkosten")


def basis_clause(basis: str) -> tuple[str, list]:
    if basis == "alles":
        return "1=1", []
    return (("COALESCE(s.mgmt_category_id,'') NOT LIKE ? "
             "AND COALESCE(s.mgmt_category_id,'') NOT LIKE ?"),
            [p + "%" for p in CAPITAL_PREFIXES])


def _jsonfaehig(wert):
    """Datumswerte fuer tojson: Jinja kann `date` nicht serialisieren."""
    if isinstance(wert, (_dtm.date, _dtm.datetime)):
        return wert.isoformat()
    if isinstance(wert, dict):
        return {k: _jsonfaehig(v) for k, v in wert.items()}
    if isinstance(wert, (list, tuple)):
        return [_jsonfaehig(v) for v in wert]
    return wert


def _slug(text: str) -> str:
    out = "".join(ch if ch.isalnum() else "-" for ch in text.lower()).strip("-")
    while "--" in out:
        out = out.replace("--", "-")
    return out or "szenario"


def notiz_felder(eintrag, alt=()) -> dict:
    """Die Notiz eines Eintrags fuer eine Seite: `notiz` und `notiz_vom`.

    Das Datum fehlt, wo die Notiz aus der Zeit vor den Notizen stammt; die Seite
    sagt dann „ohne Datum“ (`_notiz.html`).
    """
    n = _notizen.lesen(eintrag, alt)
    return {"notiz": n.text, "notiz_vom": n.vom}


#: Wie viele Zeichen der Notiz die Rückfrage beim Entfernen zeigt: genug, um sie wiederzuerkennen.
NOTIZ_ANFANG = 60


def notiz_geht_mit(text) -> str:
    """Der Satz der Rückfrage beim Entfernen: die Notiz geht mit, hier ihr Anfang.

    Leer, wo der Eintrag keine Notiz hat. Der Anfang endet an einer Wortgrenze; ein
    Zeilenumbruch wird zum Leerzeichen, damit der Dialog eine Zeile zeigt.
    """
    anfang = " ".join(str(text or "").split())
    if not anfang:
        return ""
    if len(anfang) > NOTIZ_ANFANG:
        anfang = anfang[:NOTIZ_ANFANG].rsplit(" ", 1)[0].rstrip(" ,.;:") + " …"
    return f"Die Notiz geht mit: „{anfang}“"


TEMPLATES.env.filters["notiz_geht_mit"] = notiz_geht_mit

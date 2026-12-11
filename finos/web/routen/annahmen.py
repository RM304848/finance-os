"""Annahmen, die Fortschreibung und die Stellschrauben dahinter.

Auch `/api/setting`: was hier gesetzt wird, sind Annahmen, keine Einstellungen
der Oberflaeche.
"""

from __future__ import annotations

import datetime as _dtm
import re

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from finos.dateien import yaml_lesen
from finos.ledger import db as ledger
from finos.web.basis import (
    CONFIG_DIR,
    TEMPLATES,
    conn,
    lies_texte,
    stueck,
)

router = APIRouter()


#: Die Stellschrauben, wie sie auf /annahmen erscheinen: Schluessel,
#: Beschriftung, Einheit und -- das Wichtigste -- WAS sie bewegt. Ohne die
#: letzte Spalte sieht eine Stellschraube aus wie eine Zahl, an der alles haengt,
#: und sie bewegt vielleicht nur eine Seite.
STELLSCHRAUBEN = (
    ("inflation_pa", "Inflation", "prozent",
     "Ziele (Hochrechnung) und Konten ab Monat 13."),
    ("rendite_nominal_pa", "Rendite Tagesgeld, langfristig", "prozent",
     "Ziele, vor Steuer. Gilt, wo unten für ein Konto kein Zinssatz steht."),
    ("rendite_depot_pa", "Rendite Depot und Policen (vor Steuern)", "prozent",
     ("Ziele. Alles über dem Tagesgeld-Ziel fließt ins Depot, ohne Teilfreistellung.")),
    ("steuersatz_kapital", "Steuersatz auf Kapitalerträge", "prozent",
     ("Ziele. Gilt für Zinsen, Vorabpauschale und Verkaufsgewinne über dem "
      "Sparerpauschbetrag; Abgeltungsteuer mit Soli und gegebenenfalls Kirchensteuer.")),
    ("basiszins_pa", "Basiszins für die Vorabpauschale", "prozent",
     ("Ziele. Das Bundesfinanzministerium nennt ihn jedes Jahr; "
      "er bestimmt, wie viel vom Depotwert gilt.")),
    ("sparerpauschbetrag_cents", "Sparerpauschbetrag", "euro",
     ("Ziele. So viel Zinsen, Vorabpauschale und Verkaufsgewinne bleiben im Jahr "
      "steuerfrei; bei Zusammenveranlagung der doppelte.")),
    ("kostenschwelle_pa", "Kostenschwelle für Policen", "prozent",
     "Monatsabschluss: Warnzeichen an Policen mit höheren Effektivkosten."),
    ("gehalt_steigerung_pa", "Gehaltssteigerung p.a.", "prozent",
     "Ziele. Die größte Einzelwirkung von allen."),
    ("salary_floor_cents", "Gehalts-Untergrenze", "euro",
     "Konten und Ziele. Das Gehalt, mit dem beide rechnen; es wächst mit der Gehaltssteigerung."),
    ("teilzeit_anteil", "Teilzeit: Anteil am Gehalt", "prozent",
     "Hochrechnung, sobald die Klammer Teilzeit auf Planung an ist."),
    ("teilzeit_ab", "Teilzeit ab (JJJJ-MM)", "monat",
     "Erster Monat in Teilzeit; ohne Eintrag rechnet die Klammer nicht."),
    ("lebenserwartung", "Lebenserwartung (Alter)", "jahre",
     "Hochrechnung: bis zu welchem Alter gerechnet wird und das Kapital reichen muss."),
    ("abzug_renten", "Abzug auf Renten (Steuer und KV)", "prozent",
     ("Hochrechnung: was von jeder Rente und Kapitalauszahlung abgeht, "
      "ohne die Schichten zu unterscheiden.")),
    ("aufbrauchen", "Vermögen aufbrauchen bis dahin", "prozent",
     "Ziel Rentenlücke: 100 % heißt, das Kapital endet bei null."),
    ("krankenversicherung_pa_cents", "Krankenversicherung ohne Arbeit, je Jahr", "euro",
     ("Rentenlücke und Hochrechnung: was die Versicherung zwischen Aufhören und Rente kostet, "
      "zu heutigen Preisen. Leer: die gemessene Versicherung bleibt.")),
    ("entnahmesteuer", "Steuer auf Entnahmen im Ruhestand", "prozent",
     ("Rentenlücke: pauschal auf jede Entnahme aus dem Kapital. Leer: ohne Steuer gerechnet.")),
)

#: Stellschrauben ohne Vorgabe: leer heißt nicht gesetzt, nie null (Ticket 010).
OHNE_VORGABE = ("krankenversicherung_pa_cents", "entnahmesteuer")


def _renten() -> list[tuple]:
    """Die Rentenquellen als Zeilen der Belegtabelle -- aus renten.yaml.

    Namen und Herleitung aus der Konfiguration: ein Anbieter im Code ist
    einer, den spaeter jemand einzeln wieder herausnehmen muss. Betrag und
    Stand traegt man im Monatsabschluss nach, wenn ein Schreiben kommt.
    """
    from finos import renten as _renten

    aus = []
    for q in _renten.quellen():
        wann = _renten.beginn(q)
        text = " · ".join(t for t in (
            _renten.ARTEN[q.art] + (f" ab {wann.strftime('%Y-%m')}" if wann else ""),
            "heutige Kaufkraft" if q.kaufkraft == "heute" else "nominal",
            f"Stand {q.stand.isoformat()}" if q.stand else "ohne Stand",
            q.notiz) if t)
        aus.append((q.name, q.cents, "euro/Monat" if q.art == "rente" else "euro", text))
    return aus


def _feldtext(einheit: str, wert) -> str:
    """Der Wert einer Stellschraube, wie ihr Feld ihn zeigt.

    Ein Prozentsatz mit zwei Stellen, ausser er braucht mehr (26,375 %): Ein Feld, das auf
    zwei Stellen rundet, schriebe beim Speichern einen anderen Satz in die Datei, auch ohne dass
    jemand etwas getippt hat.
    """
    from finos import assumptions as _ann
    from finos.web.basis import betrag

    if wert in ("", None):
        return ""
    # Text in einer Zahlenzeile der Datei zaehlt wie nicht gesetzt, so wie die Loader es lesen.
    if einheit in ("prozent", "euro") and _ann._endliche_zahl(wert) is None:
        return ""
    if einheit == "prozent":
        prozent = float(wert) * 100
        text = f"{prozent:.2f}"
        if abs(float(text) - prozent) > 1e-9:
            text = f"{prozent:.6f}".rstrip("0")
        return text.replace(".", ",")
    return str(wert) if einheit in ("jahre", "monat") else betrag(wert)


@router.get("/annahmen", response_class=HTMLResponse)
def annahmen(request: Request):
    """Die Zahlen, an denen der ganze Plan haengt.

    Drei Sorten, und sie sehen absichtlich verschieden aus: was man dreht,
    was gemessen wird, und was in einer Unterlage steht. Ein Formular, das
    alle gleich darstellt, laedt dazu ein, eine Standmitteilung zu
    ueberschreiben, weil sie neben der Inflationsrate steht.
    """
    from finos import assumptions as _ann
    from finos import notizen as _notizen
    from finos.dateien import yaml_lesen
    from finos.forecast import jahre as _jm

    _ann.reset_cache()
    notizen = _notizen.bereiche(yaml_lesen(_ann.PATH) if _ann.PATH.exists() else {})
    dreh = []
    for key, label, einheit, wirkung in STELLSCHRAUBEN:
        wert = _ann.get(*_ann.UEBERSCHREIBBAR[key],
                        default=_ann.VORGABEN.get(key, "" if einheit == "monat"
                                                  or key in OHNE_VORGABE else 0))
        notiz = notizen.get(".".join(_ann.UEBERSCHREIBBAR[key]), _notizen.Notiz())
        dreh.append({"key": key, "label": label, "einheit": einheit,
                     "wirkung": wirkung, "wert": wert, "text": _feldtext(einheit, wert),
                     "notiz": notiz.text, "notiz_vom": notiz.vom})

    c = conn()
    try:
        median = _jm.gehalt_median_cents(c)
        # Aus demselben Fenster wie der Median, damit beide dasselbe meinen.
        monate = len(_jm.gehalt_monate(c))
    finally:
        c.close()

    from finos import person as _person

    belegt = _renten()
    beginn = _person.rentenbeginn()
    if beginn:
        belegt.append(("Rentenbeginn", beginn.strftime("%Y-%m"), "text",
                       (f"Monat nach dem {_person.angaben()['rente_ab_alter']}. "
                        "Geburtstag, aus der Einrichtung.")))
    # Die einzige Frist im ganzen Plan, die nicht verschiebbar ist -- und nur
    # fuer Privatversicherte. Hier steht nicht die Sperre selbst, sondern der
    # Tag, an dem man anfangen muss, sich damit zu befassen.
    stichtag = _person.pkv_stichtag()
    if stichtag:
        belegt.append(
            ("PKV-Entscheidung spätestens", stichtag.isoformat(), "text",
             (f"Ein Jahr vor der harten Sperre des §6 Abs. 3a SGB V mit "
              f"{_person.GKV_SPERRE_ALTER} ({_person.pkv_sperre().isoformat()}). "
              "Danach ist die Rückkehr in die GKV ausgeschlossen.")))
    from finos import objekte as _objekte
    from finos import zinssaetze as _zs

    return TEMPLATES.TemplateResponse(request, "annahmen.html", {
        "dreh": dreh, "belegt": belegt, "objekte": _objekte.prognosen(),
        "zinssaetze": _zs.zeilen(), "zinskonten": _tagesgeldkonten(),
        "zinsen_ohne_wirkung": _zinszeilen_ohne_wirkung(),
        "median": median, "median_monate": monate,
        "treffer": _treffer(),
    })


def _lies(name: str) -> dict:
    """Eine YAML-Datei aus `config/`; leer, wo sie fehlt."""

    pfad = CONFIG_DIR / name
    return (yaml_lesen(pfad) or {}) if pfad.exists() else {}


def _tagesgeldkonten() -> list[str]:
    """Die Konten im Topf Tagesgeld: nur ihnen gibt die Seite einen Zinssatz."""
    from finos import bestaende as _best
    from finos.forecast import ziele as _zm

    c = conn()
    try:
        merged = _best.zusammenfuehren(c, _lies("balances.yaml"))
    finally:
        c.close()
    return sorted(_zm.tagesgeld_je_konto(merged))


def _zinszeilen_ohne_wirkung() -> list[dict]:
    """Planzeilen auf Zinsen: keine Prognose wertet sie aus, Stand und Satz des Kontos tun es.

    Die Seite trägt nichts selbst ein; den Satz setzt der Haushalt. Eine Zeile ohne
    Konto bucht auf dem Betriebskonto, wie in der Kontoprognose.
    """
    from finos.forecast import jahre as _jm
    from finos.forecast import konten as _kf
    from finos.forecast import szenarien as _sz

    zeilen = [(s, line) for s, _, line in _jm.ohne_wirkung_in_prognose(
        _sz.load(_lies("szenarien.yaml"))) if line.category_id == _jm.ZINSEN]
    if not zeilen:
        return []
    betrieb = _kf.betriebskonto()

    def zeitraum(line) -> str:
        ab = f"{line.start:%Y-%m}" if line.start else "ohne Beginn"
        if line.frequency == "einmalig":
            return f"einmalig {ab}"
        return f"ab {ab}" + (f", bis {line.end:%Y-%m}" if line.end else "")

    return [{"konto": line.account_id or betrieb or "—",
             "name": f"{s.name}: {line.label}", "zeitraum": zeitraum(line)}
            for s, line in zeilen]


def _lebensende() -> list[int]:
    """Das Jahr, in dem die Lebenserwartung erreicht ist -- bis dahin muss das
    Kapital reichen. Leer ohne Geburtsdatum."""
    from finos import assumptions as _ann
    from finos import person as _person

    g = _person.geburtstag()
    return [g.year + _ann.lebenserwartung()] if g else []


def eingaben_der_hochrechnung(tempo: str = "schnitt"):
    """Die Eingaben der Hochrechnung, wie /hochrechnung sie liest.

    Mit denselben Toepfen wie /ziele und demselben Ausgangsbestand: mit null zu
    beginnen zeigte zwar dieselben Bloecke, aber ein Endkapital, das dem Balken
    auf /ziele widerspricht -- zwei Zahlen fuer eine Rechnung sind schlimmer als
    eine ungenaue. Wer etwas aus der Hochrechnung zeigt (der Pruefwert auf
    /renten), liest hier, nicht an ihr vorbei.
    """
    from finos import bestaende as _best
    from finos.forecast import jahre as _jm
    from finos.forecast import ziele as _zm

    ziele = _zm.aus_spec(_lies("goals.yaml"))
    c = conn()
    try:
        merged = _best.zusammenfuehren(c, _lies("balances.yaml"))
        return _jm.eingaben(c, opening_cents=_zm.liquid_cents(merged),
                            toepfe=_zm.toepfe(merged),
                            depot_gewinn_cents=_zm.depot_gewinn(merged),
                            puffer_cents=_zm.puffer_cents(ziele),
                            policen_je_konto=_zm.policen_je_konto(merged),
                            tagesgeld_je_konto=_zm.tagesgeld_je_konto(merged),
                            tempo=tempo)
    finally:
        c.close()


def _jahresrechnung(tempo: str = "schnitt"):
    """Die Extrapolation Jahr fuer Jahr, mit denselben Toepfen wie /ziele.

    Bis zum spaetesten Stichtag der Ziele und bis zur Lebenserwartung: erst
    dort zeigt sich, ob das Kapital neben den Renten reicht. `tempo` waehlt,
    wie die Basis gemessen wird (`jahre.Tempo`).
    """
    from finos.forecast import abgleich as _ag
    from finos.forecast import jahre as _jm
    from finos.forecast import ziele as _zm

    ziele = _zm.aus_spec(_lies("goals.yaml"))
    stichtage = [int(str(g["stichtag"])[:4])
                 for g in (ziele.get("ziele") or []) if g.get("stichtag")]
    e = eingaben_der_hochrechnung(tempo)
    lauf = _jm.rechnen(e, end_year=max([2045, *stichtage, *_lebensende()]))

    namen = {b.id: b.label for b in _ag.bloecke()}
    namen.update(rendite="Rendite", kaskade="Tagesgeld-Ziel und Depot",
                 depotentnahme="Aus dem Depot entnommen", rente="Renten",
                 policen="Policen ausgezahlt", policen_beitrag="Beiträge in die Policen")
    blockfolge = [b.id for b in _ag.bloecke()]
    reihenfolge = [*blockfolge[:1], "rente", *blockfolge[1:],
                   "depotentnahme", "policen_beitrag", "policen", "rendite", "kaskade"]
    tabelle = []
    for r in lauf.years:
        gruppen = [{"id": g, "label": namen.get(g, g),
                    "summe": sum(p.cents for p in r.posten[g]),
                    "posten": [p.als_dict() for p in r.posten[g]]}
                   for g in reihenfolge if r.posten.get(g)]
        tabelle.append({
            "jahr": r.year, **r.cashflow(),
            "sparrate": r.saving_cents, "rendite": r.return_cents,
            "ins_depot": r.ins_depot_cents,
            "tagesgeld": r.tagesgeld_cents, "depot": r.depot_cents,
            "policen": r.policen_cents, "anfang": r.opening_cents,
            "in_policen": r.in_policen_cents, "abzug": r.abzug_cents,
            "schluss": r.closing_cents, "gruppen": gruppen})

    return lauf, tabelle, namen, e.monat.fenster


@router.get("/hochrechnung", response_class=HTMLResponse)
def hochrechnung(request: Request, fluss: str = "", tempo: str = ""):
    """Wohin das Geld in den naechsten Jahren fliesst -- Jahr fuer Jahr und nach Grund.

    Bis zum 27.09.2026 ein Abschnitt auf /annahmen. Dort stehen die Eingaben;
    was sie bewirken, ist eine eigene Frage und gehoert zur Vorausschau, neben
    Ziele, Konten und Planung.

    `?tempo=juengst` rechnet die ganze Seite im Tempo der letzten Monate; jeder
    andere Wert gilt als Schnitt, wie ohne Parameter.
    """
    from finos.forecast import jahre as _jm
    from finos.forecast.herkunft import QUELLEN as _QUELLEN

    tempo = "juengst" if tempo == "juengst" else "schnitt"
    lauf, tabelle, namen, fenster = _jahresrechnung(tempo)
    # Standard ist das naechste Jahr: das erste, das ganz Prognose ist.
    jahre = [r.year for r in lauf.years]
    naechstes = _dtm.date.today().year + 1
    fluss_jahr = int(fluss) if fluss.isdigit() and int(fluss) in jahre else (
        naechstes if naechstes in jahre else (jahre[0] if jahre else 0))
    return TEMPLATES.TemplateResponse(request, "hochrechnung.html", {
        "quellen": _QUELLEN, "jahre_tabelle": tabelle,
        "fluss": _fluss_prognose(next((r for r in lauf.years if r.year == fluss_jahr), None),
                                 namen, fenster),
        "fluss_jahr": fluss_jahr, "fluss_jahre": jahre,
        "ruhestand": _ruhestand(), "reicht_bis": lauf.reicht_bis,
        "tempo": "" if tempo == "schnitt" else tempo,
        "tempi": [("", _jm.tempo_text("schnitt", fenster)),
                  ("juengst", _jm.tempo_text("juengst", fenster))],
    })


@router.get("/hochrechnung/rechenweg/{jahr}", response_class=HTMLResponse)
def hochrechnung_rechenweg(jahr: int, tempo: str = ""):
    """Der Rechenweg eines Jahres, den /hochrechnung beim Aufklappen holt.

    Dieselbe Rechnung und dieselbe Vorlage wie auf der Seite, nur ohne den Rest:
    die Seite selbst bliebe sonst bei Tausenden Posten.
    """
    from finos.forecast.herkunft import QUELLEN as _QUELLEN

    tempo = "juengst" if tempo == "juengst" else "schnitt"
    _lauf, tabelle, _namen, _fenster = _jahresrechnung(tempo)
    zeile = next((r for r in tabelle if r["jahr"] == jahr), None)
    if zeile is None:
        return HTMLResponse("", status_code=404)
    return HTMLResponse(stueck("_rechenweg.html", r=zeile, quellen=_QUELLEN))


def _ruhestand() -> dict:
    """Die Rentenquellen, wie sie zum Beginn ankommen -- nominal, mit Stand."""
    from finos import assumptions as _ann
    from finos import person as _person
    from finos import renten as _renten

    heute = _dtm.date.today()
    inflation = _ann.inflation_pa()
    zeilen = []
    for q in _renten.quellen():
        wann = _renten.beginn(q)
        zeilen.append({
            "name": q.name, "art": _renten.ARTEN[q.art], "monatlich": q.art == "rente",
            "ab": wann.strftime("%Y-%m") if wann else "", "cents": q.cents,
            "kaufkraft": "heute" if q.kaufkraft == "heute" else "nominal",
            "nominal": _renten.nominal_cents(q, wann.year, inflation) if wann else None,
            "stand": q.stand.isoformat() if q.stand else "", "aktuell": q.aktuell(heute)})
    beginn = _person.rentenbeginn()
    return {"quellen": zeilen, "beginn": beginn.strftime("%Y-%m") if beginn else ""}


#: Posten, die als eigener Knoten stehen: eine Planzeile oder ein Kredit ist
#: ein GRUND, den man beim Namen kennen will. Gemessenes und Angenommenes steht
#: je Block -- vierzig Kategorien waeren vierzig Striche.
_EINZELN = {"plan": "Plan", "vertrag": "Vertrag"}
#: Keine Einnahme und keine Ausgabe, sondern Verteilung auf die Toepfe: die
#: Differenz steht als "gespart" bzw. "aus Rücklagen" im Bild.
_VERTEILUNG = {"rendite", "kaskade", "depotentnahme", "policen", "policen_beitrag"}


def _fluss_verweis(p, block: str, fenster) -> str:
    """Wohin ein Knoten fuehrt: zur Klammer, zum Kredit -- oder zu den
    Buchungen, aus denen sein Block gemessen ist (das Messfenster)."""
    v = p.verweis or ""
    if p.quelle == "plan":
        return f"/planung#klammer-{v.split(':')[0]}" if ":" in v else "/planung"
    if v.startswith("rente:"):
        return "/hochrechnung#ruhestand"
    if p.quelle == "vertrag":
        return "/vertraege" if v.startswith("abo:") else "/kredite"
    if block == "objekt" and v:
        return f"/immobilie/{v}"      # dort steht die Prognose des Objekts
    if fenster is None:
        return "/prognosebasis"
    return (f"/transactions?block={block}&start={fenster.von.isoformat()}"
            f"&end={fenster.bis.isoformat()}")


def _fluss_prognose(r, namen: dict, fenster=None) -> dict:
    """Ein Jahr der Extrapolation als Fluss -- nach dem GRUND, nicht nach Konto.

    Die Frage dahinter: aus welchen Gruenden verschwindet das Geld? Ein Plan
    oder ein Kredit steht deshalb mit Namen da und fuehrt zu der Stelle, an
    der man ihn aendert; Gemessenes (Fortschreibung) und Angenommenes je
    Block. Dieselben Posten wie im Rechenweg darueber, keine zweite Rechnung.
    """
    from finos.web import sankey

    if r is None:
        return {}
    knoten: dict[str, sankey.Posten] = {}
    for g, posten in r.posten.items():
        if g in _VERTEILUNG:
            continue
        for p in posten:
            if not p.cents:
                continue
            # Teilzeit ist kein Geld, das hinausgeht, sondern weniger Gehalt:
            # sie steht im Tooltip des Gehalts, nicht als eigene Senke.
            if g == "rente":
                # Je Rente ein Knoten, wie je Objekt.
                key, label = f"rente:{p.verweis}", p.label
            elif p.quelle in _EINZELN and g != "gehalt":
                key = f"{p.quelle}:{p.verweis}:{p.label}"
                # Die Zeile, nicht die Klammer ("Klammer: Zeile"): die steht im
                # Tooltip. Gekuerzt VOR der Herkunft, damit "(Plan)" bleibt.
                zeile = p.label.split(": ", 1)[-1]
                label = f"{sankey.kurz(zeile, 22)} ({_EINZELN[p.quelle]})"
            elif g == "objekt":
                # Je Objekt ein Knoten: jedes hat seine eigene Prognose.
                key, label = f"objekt:{p.verweis}", p.label.removesuffix(" netto")
            else:
                key = f"block:{g}"          # netto je Block, wie im Rechenweg
                label = namen.get(g, g)
            k = knoten.setdefault(key, sankey.Posten(
                label, 0, href=_fluss_verweis(p, g, fenster),
                # Ein gemessener Block traegt seine Kennung, damit "übrige"
                # auf die Buchungen aller seiner Bloecke zeigen kann.
                kategorien=[g] if key == f"block:{g}" and fenster else []))
            k.cents += p.cents
            k.teile.append(f"{p.label} {sankey.euro_rund(p.cents)}")
    quellen = [k for k in knoten.values() if k.cents > 0]
    senken = [sankey.Posten(k.label, -k.cents, href=k.href, teile=k.teile,
                            kategorien=k.kategorien)
              for k in knoten.values() if k.cents < 0]
    # "gespart" landet auf dem Tagesgeld; was ueber dessen Ziel liegt, wird
    # ins Depot umgeschichtet -- das sagt der Tooltip, die Zahl steht in der
    # Tabelle unter "ins Depot".
    wohin = [f"ins Depot umgeschichtet {sankey.euro_rund(r.ins_depot_cents)}"] \
        if r.ins_depot_cents else ["bleibt auf dem Tagesgeld"]
    # "übrige" aus gemessenen Bloecken fuehrt zu deren Buchungen, der Filter
    # nimmt mehrere. Steckt eine Planzeile oder ein Kredit darin, fuehrt es
    # zum Rechenweg des Jahres, wo jeder Posten einzeln steht.
    def zu_den_buchungen(bloecke: list[str]) -> str:
        from starlette.datastructures import QueryParams

        return "/transactions?" + str(QueryParams(
            [("block", b) for b in bloecke]
            + [("start", fenster.von.isoformat()), ("end", fenster.bis.isoformat())]))

    return sankey.layout(quellen, senken, rest_teile=wohin,
                         rest_href=f"#jahr-{r.year}", uebrig_href=f"#jahr-{r.year}",
                         link=zu_den_buchungen if fenster else None)


def fortschreibung_seite(c):
    """Die Bloecke der Fortschreibung, je Rechnung die Summe und die Quelle (`quellen.bauen`)."""
    from finos import ops
    from finos.forecast import jahre as _jm
    from finos.forecast import quellen as _qn

    e = eingaben_der_hochrechnung()
    # Das erste Jahr, das die Jahresrechnung ganz projiziert: das Basisjahr nur, wenn von
    # ihm nichts im Bestand steckt.
    jahr = e.monat.base_year + (1 if e.monat.vergangen else 0)
    lauf = _jm.rechnen(e, end_year=jahr)
    return _qn.bauen(c, ops.household_accounts(c, months=12), lauf, jahr)


@router.get("/prognosebasis", response_class=HTMLResponse)
def prognosebasis(request: Request):
    """Woraus Monatsmodell und Jahresrechnung fortschreiben: je Block eine Zeile.

    Die Seite rechnet nichts. Sie liest die Posten aus den Rechnungen, die /konten und
    /hochrechnung selbst zeigen (`quellen.bauen`); die Abwahl je Kategorie darunter ist
    die Handentscheidung, die beide Rechnungen lesen.
    """
    from finos.forecast import prognosebasis as _pb
    from finos.forecast import quellen as _qn

    c = conn()
    try:
        seite = fortschreibung_seite(c)
        v = _pb.vergleich(c)
    finally:
        c.close()
    ohne_zuordnung = _qn.vertraege_ohne_zuordnung()
    doppelt = [z["kategorie"] for z in v["zeilen"]
               if z["kategorie"] in ohne_zuordnung and z["schnitt"]]
    return TEMPLATES.TemplateResponse(request, "prognosebasis.html", {
        "seite": seite, "v": v, "doppelt": doppelt,
        "fenster_text": seite.fenster,
    })


def _treffer():
    """Der Treffer-Check: Prognose vom Vormonat gegen das Ist."""
    from finos.forecast import treffer as _tr

    c = conn()
    try:
        ergebnis = _tr.pruefen(c)
    finally:
        c.close()
    return ergebnis if ergebnis["monate"] else None


@router.post("/api/prognosebasis")
async def api_prognosebasis(request: Request):
    from finos.forecast import prognosebasis as _pb

    body = await request.json()
    kategorie = str(body.get("kategorie") or "").strip()
    if not kategorie:
        return JSONResponse({"error": "kategorie fehlt"}, status_code=400)
    c = conn()
    try:
        bekannt = c.execute("SELECT 1 FROM mgmt_categories WHERE id = ?",
                            (kategorie,)).fetchone()
    finally:
        c.close()
    if not bekannt:
        return JSONResponse({"error": f"unbekannte Kategorie {kategorie}"},
                            status_code=400)
    aus = _pb.setzen(kategorie, bool(body.get("fortschreiben")))
    return {"ok": True, "nicht_fortschreiben": sorted(aus)}


def _setting_pruefen(key: str, value) -> str | None:
    """Werte, die die Rechnung sonst still verbiegen, gar nicht erst speichern."""
    if value in (None, ""):
        return None
    einheit = next((e for k, _l, e, _w in STELLSCHRAUBEN if k == key), None)
    if einheit in ("prozent", "euro", "jahre"):
        try:
            float(value)
        except OverflowError:
            return "Zahl zu groß"
        except (TypeError, ValueError):
            return "keine Zahl"
    if einheit == "jahre" and not 60 <= float(value) <= 120:
        return "Alter zwischen 60 und 120"
    if key == "teilzeit_anteil" and not 0 < float(value) < 1:
        return "Anteil zwischen 0 und 100 %"
    if key == "krankenversicherung_pa_cents" and float(value) < 0:
        return "Betrag nicht negativ"
    if key == "entnahmesteuer" and not 0 <= float(value) < 1:
        return "Anteil zwischen 0 und 100 %"
    if einheit == "monat" and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(value)):
        return "Monat als JJJJ-MM"
    return None


@router.post("/api/zinssatz")
async def api_zinssatz(request: Request):
    """Einen datierten Zinssatz für ein Konto eintragen.

    Der Satz kommt als Text und wird vom Server gelesen; gespeichert wird er
    als Anteil, wie die übrigen Prozentwerte.
    """
    from finos import zinssaetze as _zs

    body = lies_texte(await request.json(), {"satz": "anteil"})
    if body.get("satz") is None:
        raise ledger.EingabeError("Zinssatz fehlt.", "satz")
    konto = str(body.get("konto") or "").strip()
    c = conn()
    try:
        bekannt = c.execute("SELECT 1 FROM accounts WHERE id = ?", (konto,)).fetchone()
    finally:
        c.close()
    if not bekannt:
        return JSONResponse({"error": f"unbekanntes Konto „{konto}“"}, status_code=400)
    try:
        _zs.anlegen(konto, body.get("ab"), body.get("bis"), body["satz"])
    except ValueError as fehler:
        return JSONResponse({"error": str(fehler)}, status_code=400)
    return {"ok": True}


@router.post("/api/zinssatz-loeschen")
async def api_zinssatz_loeschen(request: Request):
    from finos import zinssaetze as _zs

    body = await request.json()
    try:
        _zs.loeschen(str(body.get("konto") or ""), int(body.get("nr")))
    except (TypeError, ValueError) as fehler:
        return JSONResponse({"error": str(fehler)}, status_code=400)
    return {"ok": True}


@router.post("/api/rente")
async def api_rente(request: Request):
    """Betrag, Stand und Notiz einer Rentenquelle.

    Dieselbe Form wie /api/bestand, damit die Tabelle dort beide Arten von
    Zeilen gleich speichert.
    """
    from finos import renten as _renten

    body = lies_texte(await request.json(), {"cents": "betrag", "kosten_pa": "anteil"})
    if "cents_text" in body and body["cents"] is None:
        raise ledger.EingabeError("Betrag fehlt.", "cents")
    if "kosten_pa_text" in body and body["kosten_pa"] is None:
        body["kosten_pa"] = ""          # leer heisst "nicht bekannt"
    felder = {}
    if "cents" in body:
        felder["cents"] = body["cents"]
    if body.get("as_of"):
        felder["stand"] = body["as_of"]
    if "note" in body:
        felder["notiz"] = body["note"]
    if "ab" in body:
        felder["ab"] = body["ab"]
    if "kosten_pa" in body:
        felder["kosten_pa"] = body["kosten_pa"]
    try:
        if body.get("loeschen"):
            _renten.loeschen(str(body.get("key") or ""))
        else:
            _renten.setzen(str(body.get("key") or ""), felder)
    except (TypeError, ValueError) as fehler:
        return JSONResponse({"error": str(fehler)}, status_code=400)
    return {"ok": True}


@router.post("/api/rente-neu")
async def api_rente_neu(request: Request):
    """Eine Rente oder Police anlegen -- nominal, wie im Schreiben."""
    from finos import renten as _renten

    body = lies_texte(await request.json(), {"cents": "betrag", "kosten_pa": "anteil"})
    if "cents_text" in body and body["cents"] is None:
        raise ledger.EingabeError("Betrag fehlt.", "cents")
    if "kosten_pa_text" in body and body["kosten_pa"] is None:
        body["kosten_pa"] = ""
    try:
        kennung = _renten.anlegen(body)
    except (TypeError, ValueError) as fehler:
        return JSONResponse({"error": str(fehler)}, status_code=400)
    return {"ok": True, "id": kennung}


def _setting_lesen(einheit: str | None, text) -> object:
    """Was in das Feld getippt wurde, als Wert der Einstellung.

    Welche Einheit gilt, weiss der Server: ein Prozentfeld speichert den Anteil
    (2,5 -> 0,025), ein Eurofeld Cent, ein Jahrefeld ganze Jahre.
    """
    if str(text).strip() == "":
        return ""                       # zuruecksetzen
    if einheit == "prozent":
        return ledger.prozent_als_anteil(text)
    if einheit == "euro":
        return ledger.parse_eingabe_betrag(text)
    if einheit == "jahre":
        zahl = ledger.parse_eingabe_zahl(text)
        if zahl != int(zahl):
            raise ledger.EingabeError(f"„{str(text).strip()}“: ganze Jahre, bitte.")
        return int(zahl)
    return str(text).strip()


@router.post("/api/setting")
async def api_setting(request: Request):
    body = await request.json()
    key, value = body.get("key"), body.get("value")
    if not key:
        return JSONResponse({"error": "key required"}, status_code=400)
    if "text" in body:
        einheit = next((e for k, _l, e, _w in STELLSCHRAUBEN if k == key), None)
        try:
            value = _setting_lesen(einheit, body["text"])
        except ledger.EingabeError as fehler:
            raise ledger.EingabeError(str(fehler), "value") from None
    from finos import assumptions as _ann

    fehler = _setting_pruefen(str(key), value)
    if fehler:
        return JSONResponse({"error": fehler}, status_code=400)
    if key not in _ann.UEBERSCHREIBBAR:
        return JSONResponse({"error": "unbekannte Annahme"}, status_code=400)

    # Die Seite schreibt die ganze Datei, `assumptions.yaml`, an den Pfad der Stellschraube.
    # Ein Wert, der schon so gilt (auch der Vorgabewert im Code), aendert sie nicht.
    try:
        _ann.setzen(str(key), value)
    except ValueError as grund:
        return JSONResponse({"error": str(grund)}, status_code=400)
    return {"ok": True}

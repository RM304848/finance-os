"""Worauf die beiden Prognosen stehen -- je Kategorie, nebeneinander.

Zwei Rechnungen, eine Basis. /konten und die Jahresrechnung messen dieselben
zwoelf Monate und nehmen die Zwoelfmonatssumme je Kategorie; /konten teilt sie
durch zwoelf und bucht sie auf dem Konto, auf dem gemessen wurde. Was die beiden
noch trennt, ist keine Frage der Basis (das Gehalt, Zinsen), aber
eine Differenz, deren Grund niemand sieht, sieht aus wie ein Fehler oder wird fuer
keinen gehalten.

Hier steht je Kategorie: die gemessenen Monate, was /konten daraus macht, was
die Jahresrechnung daraus macht, und warum beide verschieden sind.

NICHT FORTSCHREIBEN wirkt in beiden Rechnungen. Eine Schenkung, die in zwei von
zwoelf Monaten kam, schrieb die Jahresrechnung als 367 im Monat fort -- ein
Einkommen, das es nicht gibt. Die Wahl liegt in
config/prognosebasis_custom.yaml, und dort steht nur, was abgewaehlt ist.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from finctl import notizen as _notizen
from finctl.dateien import yaml_lesen
from finctl.forecast import abgleich as _ag
from finctl.forecast import messung
from finctl.pfade import CONFIG_DIR

DATEI = "prognosebasis_custom.yaml"
SCHLUESSEL = "nicht_fortschreiben"

KOPF = """# Unter Prognosebasis (/annahmen) abgewaehlte Kategorien.
#
# Eine Kategorie hier wird in KEINER Prognose fortgeschrieben -- weder auf
# /konten noch in der Jahresrechnung (/annahmen, /ziele). Gemessen und im
# Abgleich gezeigt wird sie weiter.
#
# Gedacht fuer Unregelmaessiges, das zufaellig im Messfenster lag: eine
# Schenkung, eine Erstattung. Was wirklich wiederkehrt, gehoert nicht hierher.

"""

#: Mindestens so viele Monate mit Buchungen, sonst gilt eine Kategorie als
#: unregelmaessig -- sofern sie keine Fixkosten sind, die jaehrlich kommen.
REGELMAESSIG_AB = 6

#: Bis hierhin gilt eine Differenz je Kategorie als Rundung: /konten rundet die
#: Monatsrate je Konto auf den Cent, die Jahresrechnung einmal auf der Summe.
RUNDUNG_CENTS = 5


def nicht_fortschreiben() -> set[str]:

    pfad = CONFIG_DIR / DATEI
    if not pfad.exists():
        return set()
    spec = yaml_lesen(pfad) or {}
    return {str(k) for k in (spec.get(SCHLUESSEL) or [])}


def setzen(kategorie: str, fortschreiben: bool) -> set[str]:
    """Eine Kategorie ab- oder wieder anwaehlen. Gespeichert wird nur die
    Abweichung; ist nichts abgewaehlt, verschwindet die Datei."""
    import yaml

    aus = nicht_fortschreiben()
    if fortschreiben:
        aus.discard(kategorie)
    else:
        aus.add(kategorie)
    pfad = CONFIG_DIR / DATEI
    spec = _notizen.mit_bereichen({SCHLUESSEL: sorted(aus)} if aus else {}, pfad)
    if not spec:
        pfad.unlink(missing_ok=True)
        return aus
    pfad.write_text(KOPF + yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return aus


def _monate(conn: sqlite3.Connection, f) -> dict[str, dict[str, int]]:
    """Je Kategorie die Monatssummen im Fenster, haushaltsweit."""
    out: dict[str, dict[str, int]] = {}
    summen = messung.summiere(messung.monatssummen(conn, von=f.von, bis=f.bis),
                              lambda z: (z.kategorie, z.monat))
    for (kategorie, monat), cents in sorted(summen.items()):
        out.setdefault(kategorie, {})[monat] = cents
    return out


def _konten_je_kategorie(conn: sqlite3.Connection) -> tuple[dict[str, int], dict]:
    """Was /konten je Kategorie im Monat fortschreibt, ueber alle Konten.

    Aus DENSELBEN abgeleiteten Posten wie die Kontoprognose. Eine Reihe mit
    festem Takt zaehlt mit ihrem Monatsanteil (Betrag je Termin durch den Takt),
    damit sie neben dem Rest ihrer Kategorie stehen kann.
    """

    from finctl import abos as _ab
    from finctl.forecast import jahre as jm
    from finctl.forecast import konten as ops
    from finctl.forecast import szenarien as _sz

    fcfg = ops.forecast_config()
    abos = _ab.alle_vertraege()
    durchlaufend = ops.durchlaufende_konten(fcfg)
    konten = [r["id"] for r in conn.execute(
        "SELECT id FROM accounts WHERE ingest_mode='parsed' AND active=1")
        if r["id"] not in durchlaufend]
    summe: dict[str, float] = {}
    reihen = ops.reihen_vor(conn, ops._erster_offener_monat(conn), abos, fcfg=fcfg)
    for konto in konten:
        for item in ops.abgeleitete_posten(conn, konto, fcfg, abos, abwahl=False,
                                           reihen=reihen):
            if not item.category:
                continue
            summe[item.category] = (summe.get(item.category, 0.0)
                                    + item.amount_cents / (item.every_months or 1))
    overrides = ops._income_overrides(fcfg, ops._erster_offener_monat(conn).year)
    return {k: round(v) for k, v in summe.items()}, {
        "fcfg": fcfg, "overrides": overrides,
        "abo_kategorien": {a["kategorie"] for a in abos if a.get("kategorie")},
        # Eine erwartete Einnahme ersetzt die Messung ihrer Kategorie in beiden Rechnungen.
        "erwartet": {line.category_id for s in _sz.active(jm._szenarien_laden())
                     for line in s.lines if line.kind == "erwartet" and line.category_id},
        # Ein Vertrag ohne eine einzige zugeordnete Buchung kann seine Reihe
        # nicht aus der Messung nehmen -- er weiss ja nicht, welche sie ist.
        # Dann steht sein Beitrag zweimal da, und das muss jemand sagen.
        "ohne_zuordnung": {a["kategorie"] for a in abos
                           if a.get("kategorie") and not a["buchungen"]}}


#: Zinsen und Kapitalertragsteuer schreibt keine der beiden Rechnungen fort, sie rechnen
#: sie: Stand mal Zinssatz je Konto, Steuer nach dem Sparerpauschbetrag.
GERECHNET_GRUND = ("beide Rechnungen: nicht fortgeschrieben, gerechnet — "
                   "Stand mal Zinssatz je Konto, Steuer nach Sparerpauschbetrag")


def vergleich(conn: sqlite3.Connection) -> dict:
    """Je Kategorie: gemessen, /konten, Jahresrechnung, Differenz mit Grund."""
    from finctl import assumptions as ann
    from finctl.forecast import abgleich as ag
    from finctl.forecast import engine as fc
    from finctl.forecast import jahre as jm
    from finctl.forecast import konten as ops

    f = ag.fenster(conn)
    if f is None:
        return {"fenster": None, "zeilen": [], "monate": []}
    monatsliste = [f"{m.year}-{m.month:02d}" for m in f.monatsliste()]
    gemessen = _monate(conn, f)
    aus = nicht_fortschreiben()

    # Die Jahresrechnung, wie sie rechnet: Basis ohne die Abwahl, damit die
    # Seite auch zeigt, was eine abgewaehlte Kategorie waere.
    geladen = jm._szenarien_laden()
    basis = jm._base_kategorien(conn, f, jm.ohne_messung(conn, geladen),
                                auch_abgewaehlte=True)
    block_von = {k: b for b, kat in basis.items() for k in kat}

    konten, kontext = _konten_je_kategorie(conn)
    fcfg = kontext["fcfg"]
    ausgeschlossen_konten = set(fcfg.get("exclude_from_recurring") or [])
    fixkosten = {r[0] for r in conn.execute(
        "SELECT id FROM mgmt_categories WHERE fixkosten = 1")}
    namen = {r["id"]: r["name"] for r in conn.execute(
        "SELECT id, name FROM mgmt_categories")}
    untergrenze = ann.salary_floor_cents()
    erster_offener = ops._erster_offener_monat(conn)

    zeilen = []
    for kategorie in sorted(set(gemessen) | set(konten)):
        werte = gemessen.get(kategorie, {})
        mit_buchung = sum(1 for m in monatsliste if werte.get(m))
        block = block_von.get(kategorie) or _block_fuer(conn, kategorie)
        abgewaehlt = kategorie in aus
        # Jahresrechnung je Monat.
        if kategorie in jm.GERECHNET:
            jahr = None
        elif block in jm.FROM_BASE:
            jahr = round(basis.get(block, {}).get(kategorie, 0) / 12)
        elif block == "gehalt":
            # Die Jahresrechnung ersetzt den Block durch die Untergrenze.
            jahr = untergrenze
        else:
            jahr = None
        konto = konten.get(kategorie)
        if kategorie in kontext["overrides"]:
            # Im ersten Monat nach dem Fenster: die Untergrenze steigt erst danach.
            konto = fc.override_in(kontext["overrides"], kategorie, erster_offener)
        konto_wirksam, jahr_wirksam = (None, None) if abgewaehlt else (konto, jahr)

        unregelmaessig = (block in jm.FROM_BASE and 0 < mit_buchung < REGELMAESSIG_AB
                          and kategorie not in fixkosten)
        zeilen.append({
            "kategorie": kategorie, "name": namen.get(kategorie, ""),
            "block": block, "werte": [werte.get(m, 0) for m in monatsliste],
            "mit_buchung": mit_buchung,
            "schnitt": round(sum(werte.values()) / f.monate),
            "konten": konto_wirksam, "jahr": jahr_wirksam,
            "konten_roh": konto, "jahr_roh": jahr,
            "delta": ((jahr_wirksam or 0) - (konto_wirksam or 0)),
            "grund": GERECHNET_GRUND if kategorie in jm.GERECHNET else _grund(
                kategorie, block, konto, jahr, abgewaehlt, ausgeschlossen_konten,
                kontext),
            "unregelmaessig": unregelmaessig, "abgewaehlt": abgewaehlt,
            "abwaehlbar": block in jm.FROM_BASE,
        })
    return {"fenster": f, "monate": monatsliste, "zeilen": zeilen,
            "summe_konten": sum(z["konten"] or 0 for z in zeilen),
            "summe_jahr": sum(z["jahr"] or 0 for z in zeilen)}


def _block_fuer(conn: sqlite3.Connection, kategorie: str) -> str | None:
    """Der Block einer Kategorie ohne Buchung im Fenster -- per derselben
    Zuordnung wie im Abgleich."""
    from finctl.forecast import abgleich as ag

    return ag.block_der_kategorie(conn, kategorie)


def _grund_vertrag(konto, ohne_zuordnung: bool) -> str:
    """Warum eine Kategorie mit Vertrag auf /konten so dasteht, wie sie dasteht.

    Drei Faelle, und zwei davon waren frueher stumm. Ein Vertrag nimmt SEINE
    Reihe aus der Messung, nicht die ganze Kategorie: was daneben liegt --
    eine Erstattung, ein zweiter Anbieter -- bleibt gemessen und gehoert auch
    dorthin. Ohne eine zugeordnete Buchung kennt er seine Reihe aber nicht und
    steht neben ihr statt an ihrer Stelle. Ohne diese Saetze stand die
    Restzahl da, als erklaere sie sich selbst.
    """
    if ohne_zuordnung:
        return ("Vertrag ohne zugeordnete Buchung: zählt doppelt, solange "
                "seine Buchungen in der Messung stehen — eine genügt")
    if konto is None:
        return "auf /konten als Vertrag mit Termin, nicht aus der Messung"
    return ("Vertrag mit Termin für seine Reihe; was daneben in der "
            "Kategorie liegt, bleibt gemessen")


#: Der Grund einer Differenz, der nur am Block der Kategorie hängt.
_GRUND_JE_BLOCK = {
    "kredit": "Kreditraten kommen in beiden Rechnungen aus dem Tilgungsplan",
    "investment": "Umschichtung, keine Ausgabe: in beiden Rechnungen nicht fortgeschrieben",
    _ag.EINMALIG: "eigene Quelle: Planung bzw. Annahme, nicht die Messung",
    _ag.OBJEKT: "eigene Quelle: Planung bzw. Annahme, nicht die Messung",
}


def _grund(kategorie, block, konto, jahr, abgewaehlt, ausgeschlossen_konten,
           kontext) -> str:
    if abgewaehlt:
        return "abgewählt: in keiner Prognose fortgeschrieben"
    if block in _GRUND_JE_BLOCK:
        return _GRUND_JE_BLOCK[block]
    if kategorie in kontext["erwartet"]:
        return ("erwartete Einnahme in Planung: ersetzt die Messung in beiden Rechnungen, "
                "die Zeile zählt voll")
    if kategorie == "einkommen/gehalt":
        return ("Untergrenze statt Messung: beide Rechnungen rechnen vorsichtig mit der "
                "Gehalts-Untergrenze aus den Annahmen")
    if kategorie in kontext["overrides"]:
        return "fest aus forecast.yaml (overrides): ersetzt die Messung"
    if kategorie in ausgeschlossen_konten:
        return "in forecast.yaml ausgeschlossen: /konten schreibt nicht fort"
    if kategorie in kontext["abo_kategorien"]:
        return _grund_vertrag(konto, kategorie in kontext["ohne_zuordnung"])
    if konto is None:
        return "/konten schreibt diese Kategorie auf keinem Konto fort"
    if jahr is not None and abs(konto - jahr) <= RUNDUNG_CENTS:
        return "gleiche Basis: Summe von zwölf Monaten; /konten rundet je Konto auf den Cent"
    return ""


def monat_text(d: date) -> str:
    return f"{d.month:02d}/{d.year}"

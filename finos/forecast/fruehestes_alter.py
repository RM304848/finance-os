"""Das fruehestmoegliche Aufhoeralter: das erste Alter, in dem die Rechnung haelt.

Ein Aufhoeren haelt, wenn zwei Bedingungen gelten:

* Das Kapital, das am RENTENBEGINN noch da ist (ohne Notgroschen), reicht fuer die Rentenluecke.
  Beide Seiten rechnen neu: ein frueheres Aufhoeren kuerzt die Rente, und die Rentenluecke
  wird dann mit der gekuerzten Rente gerechnet.
* Das Tagesgeld bleibt zwischen Aufhoeren und Rentenbeginn nie im Minus. Ein gesperrter Vertrag
  kann den Endstand gut aussehen lassen, waehrend das Geld zum Leben fehlt.

Geprueft wird jedes ganze Lebensjahr vom heutigen bis zum Rentenalter. Die Jahresrechnung kennt
nur Jahresenden, das Tagesgeld wird also zum Jahresende geprueft, nicht je Monat.

Nichts wird gespeichert. Die Rechnung laeuft auf Anfrage, auf Eingaben, die `/ziele` ohnehin liest.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date

from finos import person as _person
from finos.forecast import jahre as jm
from finos.forecast import rentenluecke as rl

#: Die Depotrenditen: die eingestellte, ein Punkt und zwei Punkte weniger.
SCHRITTE = (0.0, 0.01, 0.02)
#: Das zusaetzliche Sparen je Monat, das die zweite Zeile rechnet.
MEHR_SPAREN_CENTS = 10_000
#: Wie die Spalte je Schritt heisst.
TITEL = {0.0: "wie eingestellt", 0.01: "ein Punkt weniger", 0.02: "zwei Punkte weniger"}


@dataclass(frozen=True, slots=True)
class Pruefung:
    """Ein Aufhoeren, gegen das geprueft wurde, mit den drei Zahlen, aus denen es folgt."""

    alter: int
    aufhoer: date
    #: Das Kapital zum Rentenbeginn, ohne Notgroschen (wie das Ziel `/ziele` misst).
    kapital_cents: int
    #: Die Rentenluecke, mit diesem Aufhoeren gerechnet.
    ziel_cents: int
    #: Der kleinste Jahresendstand des Tagesgelds von Aufhoeren bis Rentenbeginn.
    tiefster_tagesgeld_cents: int

    @property
    def haelt(self) -> bool:
        return self.kapital_cents >= self.ziel_cents and self.tiefster_tagesgeld_cents >= 0


def _variante(e: jm.Eingaben, aufhoer: date, rendite: float,
              mehr_sparen: int) -> jm.Eingaben:
    """Die Eingaben mit diesem Aufhoeren, dieser Depotrendite und diesem Mehrsparen.

    Die Rendite gilt wie in der Hochrechnung fuer das Depot und die Policen; das Tagesgeld
    bleibt bei seinem Satz.
    """
    annahmen = dataclasses.replace(e.annahmen, rendite_depot=rendite)
    return dataclasses.replace(e, aufhoer=aufhoer, annahmen=annahmen,
                               mehr_sparen_cents=mehr_sparen)


def pruefen(e: jm.Eingaben, alter: int, aufhoer: date, *, end_year: int) -> Pruefung | None:
    """Rechnet ein Aufhoeren neu, mit Rente und Rentenluecke. None ohne Rentenbeginn."""
    lauf = jm.rechnen(e, end_year=end_year)
    luecke = rl.rechnen(lauf, e)
    if luecke is None:
        return None
    beginn = e.rentenbeginn
    kapital = lauf.zum(beginn, lambda zeile: zeile.frei_cents)
    tiefster = min(zeile.tagesgeld_cents for zeile in lauf.years
                   if aufhoer.year <= zeile.year <= beginn.year)
    return Pruefung(alter=alter, aufhoer=aufhoer, kapital_cents=kapital,
                    ziel_cents=luecke.kapital_cents, tiefster_tagesgeld_cents=tiefster)


def kandidaten(e: jm.Eingaben, heute: date) -> list[tuple[int, date]]:
    """Je Lebensjahr das Aufhoeren (Alter, Termin), das noch in der Zukunft liegt und nicht nach
    dem Rentenbeginn. Der Rentenbeginn selbst ist der letzte: dort kuerzt nichts."""
    if e.geburtsdatum is None or e.rentenbeginn is None:
        return []
    termine = []
    for alter in range(18, 100):
        aufhoer = _person.aufhoerbeginn_aus(
            {"geburtsdatum": e.geburtsdatum, "aufhoeren_ab_alter": alter})
        if aufhoer > e.rentenbeginn:
            break
        if aufhoer > heute:
            termine.append((alter, aufhoer))
    return termine


def frueheste(e: jm.Eingaben, *, rendite: float, mehr_sparen: int, end_year: int,
              heute: date) -> Pruefung | None:
    """Das erste Aufhoeren, das haelt -- oder None, wenn bis zum Rentenbeginn keines haelt."""
    for alter, aufhoer in kandidaten(e, heute):
        p = pruefen(_variante(e, aufhoer, rendite, mehr_sparen), alter, aufhoer,
                    end_year=end_year)
        if p is not None and p.haelt:
            return p
    return None


def rechnen_alle(e: jm.Eingaben, *, rendite: float, end_year: int, heute: date) -> dict:
    """Die Tabelle der Seite: je Depotrendite das fruehestes Aufhoeren ohne und mit dem Mehrsparen.

    `e` ist die Hochrechnung im Schnitt, wie `/ziele` sie liest. Die Renditen sind die
    eingestellte und zwei Schritte darunter. Gerechnet wird nur, was jemand anfragt.
    """
    if e.rentenbeginn is None or e.geburtsdatum is None:
        return {"fehlt": True}
    spalten = []
    for abzug in SCHRITTE:
        satz = rendite - abzug
        ohne = frueheste(e, rendite=satz, mehr_sparen=0, end_year=end_year, heute=heute)
        mit = frueheste(e, rendite=satz, mehr_sparen=MEHR_SPAREN_CENTS, end_year=end_year,
                        heute=heute)
        spalten.append({"satz": satz, "abzug": abzug, "ohne": ohne, "mit": mit})
    return {"fehlt": False, "rentenbeginn": e.rentenbeginn, "spalten": spalten}

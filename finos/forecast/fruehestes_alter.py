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
from finos.forecast import simulation as sim

#: Die Depotrenditen: die eingestellte, ein Punkt und zwei Punkte weniger.
SCHRITTE = (0.0, 0.01, 0.02)
#: Das zusaetzliche Sparen je Monat, das die zweite Zeile rechnet.
MEHR_SPAREN_CENTS = 10_000
#: Die Schwankung der Jahresrendite fuer die Simulation, fest. Ein fester Seed macht die Zahl
#: stabil.
SIM_VOLATILITAET = 0.15
SIM_SEED = 1
#: Die Simulation laeuft mit so vielen Pfaden, wie das Simulationsmodul mindestens verlangt.
SIM_PFADE = sim.MINDEST_PFADE
#: Wie die Spalte je Schritt heisst.
TITEL = {0.0: "wie eingestellt", 0.01: "ein Punkt weniger", 0.02: "zwei Punkte weniger"}


@dataclass(frozen=True, slots=True)
class Pruefung:
    """Ein Aufhoeren, gegen das geprueft wurde, mit den drei Zahlen, aus denen es folgt."""

    alter: int
    aufhoer: date
    #: Das Kapital zum Rentenbeginn, ohne Notgroschen und ohne das verrentete Guthaben (das
    #: zaehlt die Rente, `_kapital_am_beginn`).
    kapital_cents: int
    #: Die Rentenluecke, mit diesem Aufhoeren gerechnet. None: nie erreichbar (keine Kapitalsumme
    #: deckt sie, weil nichts vom Kapital bleiben darf und die Rendite nicht ueber null liegt).
    ziel_cents: int | None
    #: Der kleinste Jahresendstand des Tagesgelds von Aufhoeren bis zur Lebenserwartung.
    tiefster_tagesgeld_cents: int
    #: Die Rentenluecke, aus der das Ziel stammt: Bedarf, Einnahmen und Steuer fuer die Simulation.
    luecke: rl.Luecke | None = None

    @property
    def haelt(self) -> bool:
        return (self.ziel_cents is not None and self.kapital_cents >= self.ziel_cents
                and self.tiefster_tagesgeld_cents >= 0)


def _variante(e: jm.Eingaben, aufhoer: date, rendite: float,
              mehr_sparen: int) -> jm.Eingaben:
    """Die Eingaben mit diesem Aufhoeren, dieser Depotrendite und diesem Mehrsparen.

    Die Rendite gilt wie in der Hochrechnung fuer das Depot und die Policen; das Tagesgeld
    bleibt bei seinem Satz.
    """
    annahmen = dataclasses.replace(e.annahmen, rendite_depot=rendite)
    return dataclasses.replace(e, aufhoer=aufhoer, annahmen=annahmen,
                               mehr_sparen_cents=mehr_sparen)


def _kapital_am_beginn(lauf: jm.Projection, beginn: date) -> int:
    """Das Kapital zum Rentenbeginn, interpoliert wie `/ziele` es misst, ohne das verrentete
    Guthaben.

    Verrentet wird ein Guthaben im Rentenjahr: am Jahresende davor steht es noch im Topf, danach
    im Tagesgeld. Seine Rente kuerzt die Luecke aber schon. Also wird es in beiden Jahresenden
    abgezogen, damit es nur einmal zaehlt.
    """
    verrentet = -sum(p.cents for p in lauf.year(beginn.year).posten.get(jm.RENTE, [])
                     if p.einmalig and p.cents < 0 and (p.verweis or "").startswith("rente:"))

    def wert(zeile: jm.Year) -> int:
        abzug = verrentet if zeile.year in (beginn.year - 1, beginn.year) else 0
        return zeile.frei_cents - abzug

    return lauf.zum(beginn, wert)


def kv_fehlt(e: jm.Eingaben) -> bool:
    """Ohne Arbeit fehlt die Krankenversicherung, wenn weder die Annahmen noch eine gemessene
    Versicherung eine Zahl dafuer geben."""
    if e.annahmen.krankenversicherung_cents is not None:
        return False
    gemessen = any(k == jm.KV_KATEGORIE and v for kat in e.base.values() for k, v in kat.items())
    return not gemessen


def pruefen(e: jm.Eingaben, alter: int, aufhoer: date, *, end_year: int) -> Pruefung | None:
    """Rechnet ein Aufhoeren neu, mit Rente und Rentenluecke. None ohne Rentenbeginn.

    Das Tagesgeld wird bis zur Lebenserwartung geprueft, nicht nur bis zum Rentenbeginn: nach dem
    Rentenbeginn zehrt die Rente das Kapital weiter auf.
    """
    bis = e.geburtsdatum.year + e.annahmen.lebenserwartung
    lauf = jm.rechnen(e, end_year=max(end_year, bis))
    luecke = rl.rechnen(lauf, e)
    if luecke is None:
        return None
    tiefster = min(zeile.tagesgeld_cents for zeile in lauf.years
                   if aufhoer.year <= zeile.year <= bis)
    ziel = None if rl.unerreichbar(luecke) else luecke.kapital_cents
    return Pruefung(alter=alter, aufhoer=aufhoer,
                    kapital_cents=_kapital_am_beginn(lauf, e.rentenbeginn),
                    ziel_cents=ziel, tiefster_tagesgeld_cents=tiefster, luecke=luecke)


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
    vorbei = e.rentenbeginn <= heute
    spalten = []
    for abzug in SCHRITTE:
        satz = rendite - abzug
        ohne = frueheste(e, rendite=satz, mehr_sparen=0, end_year=end_year, heute=heute)
        mit = frueheste(e, rendite=satz, mehr_sparen=MEHR_SPAREN_CENTS, end_year=end_year,
                        heute=heute)
        spalten.append({"satz": satz, "abzug": abzug, "ohne": ohne, "mit": mit})
    return {"fehlt": False, "rentenbeginn": e.rentenbeginn, "vorbei": vorbei,
            "kv_fehlt": kv_fehlt(e), "spalten": spalten}


def erfolgsquote(p: Pruefung | None, rendite: float) -> sim.Simulation | None:
    """Wie oft das Kapital am Rentenbeginn bis zur Lebenserwartung reicht, in Marktverlaeufen.

    Ab Rentenbeginn, nicht ab dem Aufhoeren: die Jahre dazwischen sind nicht simuliert. Die
    Entnahme ist die brutto gerechnete Luecke, wie `rentenluecke.rechnen` sie ansetzt. Ist sie
    null oder negativ, reicht das Geld in jedem Pfad, und es wird nichts gezogen. None, wenn es kein
    haltendes Aufhoeren gibt.
    """
    if p is None or p.luecke is None or not p.haelt:
        return None
    lu = p.luecke
    netto = lu.bedarf_cents - lu.einnahmen_cents
    brutto = round(netto / (1 - lu.entnahmesteuer)) if lu.entnahmesteuer else netto
    if brutto <= 0:
        return sim.Simulation(pfade=SIM_PFADE, ohne_ruin=1.0, restwert_erreicht=1.0,
                              endwert_median_cents=p.kapital_cents)
    return sim.simulieren(p.kapital_cents, brutto, lu.jahre, rendite, lu.inflation, lu.aufbrauchen,
                          volatilitaet=SIM_VOLATILITAET, pfade=SIM_PFADE, seed=SIM_SEED)

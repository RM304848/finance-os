"""Erfolgsquote durch Simulation: wie oft reicht das Kapital bis zur Lebenserwartung.

Dieselben Regeln wie `rentenluecke.kapitalbedarf`: Die Entnahme (Luecke, mit der
Inflation wachsend) geschieht zu Jahresbeginn, verzinst wird jedes Jahr mit der
Depotrendite, und am Ende bleibt der nicht aufgebrauchte Anteil stehen. Neu ist
nur, dass die Rendite pro Jahr schwankt.

Festlegung: `rendite` ist der MEDIAN der jaehrlichen Rendite. Der Faktor eines
Jahres ist `(1 + rendite) * exp(volatilitaet * Z)` mit Z standardnormal, also
lognormal mit Median `1 + rendite`. Der Mittelwert liegt darueber
(`(1 + rendite) * exp(volatilitaet**2 / 2)`), er ist hier nicht die Eingabe.

Ruin: der Kontostand faellt zu einer Entnahme unter null. Ein geruinierter Pfad
zaehlt nicht als Erfolg, und sein Endwert ist null.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

MINDEST_PFADE = 10_000
# Rundung auf ganze Cent: ein Kontostand darunter gilt noch als null.
TOLERANZ_CENTS = 0.5


@dataclass(slots=True, frozen=True)
class Simulation:
    pfade: int
    ohne_ruin: float  # Anteil der Pfade ohne Ruin, 0 bis 1
    restwert_erreicht: float  # Anteil ohne Ruin, der am Ende (1 - aufbrauchen) des Kapitals hat
    endwert_median_cents: int  # Median der Endwerte; geruinierte Pfade zaehlen mit null


def simulieren(
    kapital_cents: int,
    luecke_cents: int,
    jahre: int,
    rendite: float,
    inflation: float,
    aufbrauchen: float,
    *,
    volatilitaet: float = 0.0,
    pfade: int = MINDEST_PFADE,
    seed: int = 0,
) -> Simulation:
    """Simuliert `pfade` Lebensverlaeufe mit festem `seed`.

    Pro Pfad werden alle Jahresrenditen vorab gezogen, unabhaengig vom Kapital.
    Dieselben Zufallszahlen fuer ein hoeheres Kapital machen jeden Kontostand
    hoeher, deshalb sinkt die Erfolgsquote nie, wenn das Kapital steigt.
    """
    if pfade < MINDEST_PFADE:
        raise ValueError(f"mindestens {MINDEST_PFADE} Pfade, nicht {pfade}")
    rng = random.Random(seed)
    wachstum = 1 + rendite
    entnahmen = [luecke_cents * (1 + inflation) ** t for t in range(jahre)]
    gewuenscht = (1 - aufbrauchen) * kapital_cents

    ohne_ruin = 0
    restwert = 0
    endwerte: list[float] = []
    for _ in range(pfade):
        faktoren = [wachstum * math.exp(volatilitaet * rng.gauss(0, 1)) for _ in range(jahre)]
        kontostand = float(kapital_cents)
        geruiniert = False
        for t in range(jahre):
            kontostand -= entnahmen[t]
            if kontostand < -TOLERANZ_CENTS:
                geruiniert = True
                break
            kontostand *= faktoren[t]
        if geruiniert:
            endwerte.append(0.0)
            continue
        ohne_ruin += 1
        if kontostand >= gewuenscht - TOLERANZ_CENTS:
            restwert += 1
        endwerte.append(kontostand)

    return Simulation(
        pfade=pfade,
        ohne_ruin=ohne_ruin / pfade,
        restwert_erreicht=restwert / pfade,
        endwert_median_cents=round(statistics.median(endwerte)),
    )

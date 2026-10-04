"""Zinsen auf dem Tagesgeld: ein Satz je Konto, datiert, zum Topf gemischt.

Die Hochrechnung kennt nur den Topf Tagesgeld, keine einzelnen Konten. Welchen
Satz er in einem Jahr verdient, folgt aus den Konten darin: jedes mit seinem
Satz, gewichtet mit dem Stand von heute. Rein: nichts hier liest eine Datei
oder die Datenbank, damit `jahre.rechnen` ohne beides laeuft. Gelesen werden die
Saetze in `finctl/zinssaetze.py`, die Staende reicht der Aufrufer herein
(`ziele.tagesgeld_je_konto`).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import NamedTuple

#: Die Bestandsart, die den langfristigen Satz bekommt, wenn nichts eingetragen
#: ist. Jede andere Art im Topf (das Girokonto) verdient dann nichts.
VERZINST = "tagesgeld"


@dataclass(frozen=True, slots=True)
class Zinssatz:
    """Ein Satz fuer einen Zeitraum, einschliesslich beider Monate."""

    ab: date                       # erster Monat, Tag 1
    bis: date | None               # letzter Monat, Tag 1; None: ohne Ende
    satz: float                    # 0,03 fuer 3 %

    def gilt(self, monat: date) -> bool:
        return self.ab <= monat and (self.bis is None or monat <= self.bis)


class Konto(NamedTuple):
    """Ein Konto im Topf Tagesgeld, so wie es heute dasteht."""

    art: str                       # Bestandsart: "tagesgeld" oder "giro"
    cents: int


@dataclass(frozen=True, slots=True)
class Mischung:
    """Der Satz des Topfs in einem Jahr und woraus er besteht."""

    satz: float
    #: (Konto, Anteil am Topf, Satz des Kontos in diesem Jahr), nach Anteil.
    teile: tuple[tuple[str, float, float], ...] = ()


def satz_im_monat(saetze: Sequence[Zinssatz], art: str, monat: date,
                  langfristig: float) -> float:
    """Welcher Satz fuer ein Konto in einem Monat gilt.

    1. Der Eintrag, in dessen Zeitraum der Monat faellt; ueberschneiden sich
       zwei, der mit dem spaeteren `ab`.
    2. Sonst, wenn das Konto ueberhaupt Eintraege hat, der langfristige Satz:
       ein Aktionszins endet, das Konto zahlt danach weiter etwas.
    3. Sonst nach Art: ein Tagesgeld bekommt den langfristigen Satz, alles
       andere (ein Girokonto) nichts. Ein Verrechnungskonto mit Zinsen hat die
       Art `giro` und bekommt seinen Satz deshalb nur ueber einen Eintrag.
    """
    treffer = [z for z in saetze if z.gilt(monat)]
    if treffer:
        return max(treffer, key=lambda z: z.ab).satz
    if saetze:
        return langfristig
    return langfristig if art == VERZINST else 0.0


def _mittel(werte: Sequence[float]) -> float:
    """Das Mittel; gleiche Werte bleiben exakt, damit nichts davon abdriftet."""
    if len(set(werte)) == 1:
        return werte[0]
    return math.fsum(werte) / len(werte)


def mischung(konten: Mapping[str, Konto], saetze: Mapping[str, Sequence[Zinssatz]],
             monate: Iterable[date], langfristig: float) -> Mischung:
    """Der Satz des Topfs fuer die Monate eines Jahres.

    Satz = Summe ueber die Konten mit positivem Stand von Stand mal Satz des
    Kontos, geteilt durch die Summe der Staende. Der Satz eines Kontos ist das
    Mittel seiner Monatssaetze. Ein leerer Topf verdient den langfristigen
    Satz. Was kuenftig dazukommt, verzinst sich mit derselben Mischung: eine
    Vereinfachung, die der Rechenweg ausspricht.
    """
    monate = list(monate)
    positiv = {k: v for k, v in konten.items() if v.cents > 0}
    gesamt = sum(v.cents for v in positiv.values())
    if not positiv or not monate:
        return Mischung(langfristig)
    je_konto = {
        k: _mittel([satz_im_monat(saetze.get(k, ()), v.art, m, langfristig)
                    for m in monate])
        for k, v in positiv.items()}
    verschieden = set(je_konto.values())
    satz = (next(iter(verschieden)) if len(verschieden) == 1
            else math.fsum(positiv[k].cents * je_konto[k] for k in positiv) / gesamt)
    teile = tuple(sorted(((k, positiv[k].cents / gesamt, je_konto[k]) for k in positiv),
                         key=lambda t: (-t[1], t[0])))
    return Mischung(satz, teile)

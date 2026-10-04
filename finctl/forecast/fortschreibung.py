"""Die Fortschreibung: Messung, Reihe bilden, Verfahren waehlen.

Kontoprognose und Hochrechnung schreiben dasselbe fort und unterscheiden sich
nur darin, was sie dafuer waehlen: welche Reihe (die eines Kontos oder die des
Haushalts, ueber alle Konten addiert), welches Verfahren je Art Kategorie,
welche Buchungen die Messung nicht sieht. Genau das steht in einer `Vorschau`,
als Wert. Das Wissen, wie aus Monatssummen ein Posten wird, steht in
`messung.py` und `verfahren.py`, nicht hier.

Welche Reihe es ist, entscheidet die Vorschau, nicht das Verfahren: Ein
Verfahren rechnet auf einer Monatsreihe und weiss nicht, ob sie von einem Konto
oder vom Haushalt stammt. Bei `reihe="haushalt"` rundet es deshalb von selbst
einmal auf der Haushaltssumme, nicht je Konto.

Wer eine `Vorschau` baut, steht bei seiner Vorschau (`konten.kontoprognose`,
`jahre._hochrechnung`), nicht hier: Der Kern nimmt Werte und liest keine
Konfiguration. `tests/test_fortschreibung.py` haelt seine Importe fest.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from finctl.forecast import messung, verfahren
from finctl.forecast.messung import Monatssumme
from finctl.forecast.verfahren import add_months


@dataclass(frozen=True, slots=True)
class Vorschau:
    """Wie eine Vorschau fortschreibt. Ein Wert, kein Wissen im Code."""

    reihe: Literal["konto", "haushalt"]
    regeln: verfahren.Regeln
    ausschluss: messung.Ausschluss
    #: Hochrechnung: ja, die Kategorie steht je Block fuer sich. Kontoprognose: nein.
    je_block: bool
    #: Beginn des kurzen Fensters, einschliesslich.
    since: str
    #: Ende des Fensters, einschliesslich. None: kein Ende.
    until: str | None = None
    #: Eigenes, laengeres Fenster fuer Kategorien mit Fixkosten-Merkmal.
    since_fixkosten: str | None = None
    min_occurrences: int = 5
    #: Jaehrliche Steigerung. Die Kontoprognose bucht damit (`escalation_pa`
    #: jedes Postens); im Verfahren erscheint sie nur im Text des Rechenwegs.
    steigerung: float = 0.0
    #: Kategorien, die NACH der Messung herausfallen (Kredite, Abwahl).
    ausser: frozenset[str] = frozenset()
    #: Bekannte Enden je Kategorie.
    enden: Mapping[str, date] = field(default_factory=dict)
    #: Die Monate des Fensters. None: ab dem ersten Auszug des Kontos zaehlen
    #: (nur bei `reihe="konto"`); bei `reihe="haushalt"` muss sie gesetzt sein.
    fenster_monate: int | None = None
    #: Eine eigene Tabelle fuer einzelne Bloecke; ein Block, der hier fehlt,
    #: nimmt `regeln`. Nur mit `je_block=True`: ohne Block gibt es keinen Schluessel.
    regeln_je_block: Mapping[str, verfahren.Regeln] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.regeln_je_block and not self.je_block:
            raise ValueError("regeln_je_block braucht je_block=True")


@dataclass(frozen=True, slots=True)
class Fortgeschrieben:
    """Ein fortgeschriebener Posten mit seinem Schluessel.

    `konto` ist bei `reihe="haushalt"` leer, `block` bei `je_block=False`.
    `gemessen_bis` ist der letzte Monat, aus dem die Reihen dieses Schluessels
    (Konto) etwas gemessen haben.
    """

    konto: str
    kategorie: str
    block: str | None
    ergebnis: verfahren.Ergebnis
    ende: date | None
    gemessen_bis: date | None


@dataclass(frozen=True, slots=True)
class Gemessen:
    """Was die Messung aus dem Hauptbuch liest: Monatssummen je Reihe.

    Sie haengt nur an dem, was eine `Vorschau` misst (Fenster, Ausschluss,
    Blockschluessel), nicht an dem, wie sie daraus rechnet. Zwei Vorschauen, die
    sich nur in ihrer Tabelle unterscheiden (Schnitt und Juengst der Hochrechnung),
    teilen sich deshalb eine Messung statt zweier Abfragen.
    """

    #: Was die Messung bestimmt hat; `fortschreiben` prueft, dass die Vorschau
    #: dazu passt.
    messt: tuple
    is_fixed: frozenset[str]
    summen: Mapping[tuple[str, str, str | None, str], int]
    letzter: Mapping[str, date]


def _messt(v: Vorschau) -> tuple:
    return (v.reihe, v.ausschluss, v.je_block, v.since, v.since_fixkosten, v.until)


def messen(conn: sqlite3.Connection, vorschau: Vorschau, *,
           konten: frozenset[str] | None = None) -> Gemessen:
    """Die Monatssummen im Fenster der Vorschau, je Konto, Kategorie und Block."""
    # Welche Kategorien vertraglich wiederkehren. Entscheidet, ob eine
    # Position mit zwei Buchungen eine Jahreszahlung ist oder ein Zufall --
    # und welches Fenster fuer sie gilt.
    is_fixed = {r[0] for r in conn.execute(
        "SELECT id FROM mgmt_categories WHERE fixkosten = 1")}
    zeilen = _im_fenster(messung.monatssummen(
        conn, von=min(vorschau.since, vorschau.since_fixkosten or vorschau.since),
        bis=vorschau.until, konten=konten, ausschluss=vorschau.ausschluss,
        je_block=vorschau.je_block), is_fixed, vorschau.since)

    konto_von = _konto_von(vorschau)
    summen = messung.summiere(zeilen, lambda z: (konto_von(z), z.kategorie, z.block, z.monat))
    return Gemessen(_messt(vorschau), frozenset(is_fixed), summen,
                    _letzte_monate(zeilen, konto_von))


def fortschreiben(conn: sqlite3.Connection, vorschau: Vorschau,
                  gemessen: Gemessen) -> list[Fortgeschrieben]:
    """Je Reihe `verfahren.wahl`, auf einer fertigen Messung.

    Sortiert nach Konto, Kategorie, Block. Eine Reihe, fuer die kein Verfahren
    einen Posten liefert, fehlt.
    """
    if _messt(vorschau) != gemessen.messt:
        raise ValueError("die Vorschau misst anders als die Messung, auf der sie rechnet")
    summen, letzter = gemessen.summen, gemessen.letzter
    is_fixed = set(gemessen.is_fixed)

    # Das Fenster haengt am Konto, nicht an der Kategorie: einmal rechnen.
    einstellungen: dict[str, verfahren.Einstellung] = {}
    ergebnis: list[Fortgeschrieben] = []
    for (konto, kategorie, block), gruppe in itertools.groupby(
            sorted(summen), key=lambda k: k[:3]):
        if kategorie in vorschau.ausser:
            continue
        monate_und_cents = [(k[3], summen[k]) for k in gruppe]
        ende = vorschau.enden.get(kategorie)
        if konto not in einstellungen:
            einstellungen[konto] = _einstellung(
                conn, vorschau, konto, letzter.get(konto), is_fixed)
        erg = verfahren.wahl(
            kategorie, [m for m, _ in monate_und_cents],
            [c for _, c in monate_und_cents], einstellungen[konto],
            ende, vorschau.regeln_je_block.get(block, vorschau.regeln))
        if erg is not None:
            ergebnis.append(Fortgeschrieben(
                konto, kategorie, block, erg, ende, letzter.get(konto)))
    return ergebnis


def fortschreibung(conn: sqlite3.Connection, vorschau: Vorschau, *,
                   konten: frozenset[str] | None = None) -> list[Fortgeschrieben]:
    """Messung, Reihe bilden, je Reihe `verfahren.wahl`."""
    return fortschreiben(conn, vorschau, messen(conn, vorschau, konten=konten))


def _konto_von(vorschau: Vorschau) -> Callable[[Monatssumme], str]:
    """Zu welcher Reihe eine Zeile gehoert: ihrem Konto, oder dem Haushalt ('')."""
    if vorschau.reihe == "konto":
        return lambda z: z.konto
    return lambda z: ""


def _im_fenster(zeilen: list[Monatssumme], is_fixed: set[str],
                since: str) -> list[Monatssumme]:
    """Das lange Fenster gilt nur fuer Fixkosten: variable Kategorien vor
    `since` fallen weg und zaehlen auch nicht fuer den letzten gemessenen
    Monat."""
    return [z for z in zeilen if z.kategorie in is_fixed or z.monat >= since[:7]]


def _letzte_monate(zeilen: list[Monatssumme],
                   konto_von: Callable[[Monatssumme], str]) -> dict[str, date]:
    """Der letzte gemessene Monat je Konto (bei der Haushaltsreihe: je '')."""
    letzter: dict[str, date] = {}
    for z in zeilen:
        monat = date(int(z.monat[:4]), int(z.monat[5:7]), 1)
        k = konto_von(z)
        letzter[k] = max(monat, letzter.get(k, monat))
    return letzter


def _einstellung(conn: sqlite3.Connection, v: Vorschau, konto: str,
                 letzter: date | None, is_fixed: set[str]) -> verfahren.Einstellung:
    if v.fenster_monate is not None:
        monate = v.fenster_monate
    elif v.reihe == "konto":
        monate = _fenstermonate(conn, konto, v.since, v.until, letzter)
    else:
        raise ValueError("eine Haushaltsreihe braucht fenster_monate")
    return verfahren.Einstellung(
        rate=v.steigerung, min_occurrences=v.min_occurrences, since=v.since,
        since_fixkosten=v.since_fixkosten,
        ende_monat=(v.until[:7] if v.until else
                    (f"{letzter.year}-{letzter.month:02d}" if letzter else "")),
        fenster_monate=monate, is_fixed=is_fixed)


def _fenstermonate(conn: sqlite3.Connection, account_id: str, since: str,
                   until: str | None, letzter: date | None) -> int:
    """Wie viele Monate das Fenster umfasst -- ab dem ersten Auszug des Kontos."""
    if letzter is None and until is None:
        return 0
    von = date.fromisoformat(since).replace(day=1)
    try:
        erster = conn.execute(
            "SELECT MIN(period_start) FROM statements WHERE account_id = ? "
            "AND status = 'imported'", (account_id,)).fetchone()[0]
    except sqlite3.OperationalError:
        erster = None
    if erster:
        e = date.fromisoformat(erster)
        voll = e if e.day == 1 else add_months(e.replace(day=1), 1)
        von = max(von, voll)
    bis = date.fromisoformat(until).replace(day=1) if until else letzter
    return max(0, (bis.year - von.year) * 12 + bis.month - von.month + 1)

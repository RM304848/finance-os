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
"""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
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
    #: Jaehrliche Steigerung, nur fuer den Text des Rechenwegs.
    steigerung: float = 0.0
    #: Kategorien, die NACH der Messung herausfallen (Kredite, Abwahl).
    ausser: frozenset[str] = frozenset()
    #: Bekannte Enden je Kategorie.
    enden: Mapping[str, date] = field(default_factory=dict)
    #: Die Monate des Fensters. None: ab dem ersten Auszug des Kontos zaehlen
    #: (nur bei `reihe="konto"`); bei `reihe="haushalt"` muss sie gesetzt sein.
    fenster_monate: int | None = None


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


def steigerung(escalation_pa: float | None) -> float:
    """Die Steigerung kommt aus assumptions.yaml, wenn der Aufrufer keine nennt.

    An genau einer Stelle, wie jede andere Annahme auch.
    """
    if escalation_pa is not None:
        return float(escalation_pa)
    from finctl import assumptions as _ann

    try:
        return float(_ann.inflation_pa())
    except Exception:
        return 0.0


def hashes_aus(ohne: Iterable[Mapping] | None) -> frozenset[str]:
    """Die Buchungen, die ausgeschlossene Regeln nennen, als eine Menge.

    Vertrags-Hashes und Wegfall-Hashes sind dasselbe: einzelne Buchungen, die
    die Messung nicht sieht.
    """
    return frozenset(h for regel in (ohne or ())
                     for h in regel.get("dedup_hashes") or ())


def vorschau_konto(*, since: str, until: str | None, since_fixkosten: str | None,
                   min_occurrences: int, exclude: set[str] | None,
                   include_transfers: bool, durchlaufend: set[str] | None,
                   escalation_pa: float | None, ends: Mapping[str, date] | None,
                   ohne: Iterable[Mapping] | None,
                   variabel_als_schnitt: bool) -> Vorschau:
    """Die Vorschau der Kontoprognose.

    Teile ohne Kategorie fallen heraus, Umbuchungen nach ihrer Art (ausser auf
    einem durchlaufenden Konto), und was `ohne` nennt, ersetzt der Vertrag.
    """
    return Vorschau(
        reihe="konto",
        regeln=verfahren.kontoprognose_regeln(variabel_als_schnitt=variabel_als_schnitt),
        ausschluss=messung.Ausschluss(
            umbuchung="art", umbuchungen_zaehlen=include_transfers,
            durchlaufend=frozenset(durchlaufend or ()),
            ohne_kategorie=False, hashes=hashes_aus(ohne)),
        je_block=False, since=since, until=until or None,
        since_fixkosten=since_fixkosten, min_occurrences=min_occurrences,
        steigerung=steigerung(escalation_pa),
        ausser=frozenset(exclude or ()), enden=dict(ends or {}))


def kontoprognose(conn: sqlite3.Connection, account: str, fcfg: dict,
                  erklaerte_abos: list | None, *, abwahl: bool, heute: date,
                  ohne_reihen: frozenset[str]) -> Vorschau:
    """Die Vorschau eines Kontos aus `forecast.yaml`.

    Rolling window, not a fixed start. A pattern that stopped -- an account
    goes quiet when its standing orders move to another one -- has to decay out
    of the baseline on its own, or the forecast keeps charging for spending
    that no longer happens.

    NUR VOLLSTAENDIGE MONATE. Ab heute zurueckgerechnet lag der angebrochene
    Monat im Fenster: ein September mit Miete, aber noch ohne Gehalt, ging als
    eigener Monat in den Median ein. `heute` ist deshalb der erste Monat nach
    dem Stichtag, und das Fenster endet am Tag davor.
    """
    from finctl import abos as _ab
    from finctl.forecast import prognosebasis as _pb
    from finctl.forecast.konten import _as_month

    window = int(fcfg.get("window_months", 0) or 0)
    since = add_months(heute, -window).isoformat() if window else "2026-01-01"
    # Fixkosten ueber ein eigenes, laengeres Fenster: eine Jahrespraemie aus dem
    # Januar muss im September noch sichtbar sein.
    fenster_fix = int(fcfg.get("window_months_fixkosten", 0) or 0)
    since_fix = add_months(heute, -fenster_fix).isoformat() if fenster_fix else None
    if erklaerte_abos is None:
        erklaerte_abos = _ab.alle_vertraege()

    # Konten, die nichts halten. Geld dorthin ist ausgegeben, nicht geparkt --
    # und auf ihnen selbst ist die Deckung ein echter Zufluss.
    durchlaufend = {k for k, v in (fcfg.get("account_roles") or {}).items()
                    if (v or {}).get("role") == "durchlaufend"}
    # kredit/* comes from the amortisation schedules, never from history. A loan
    # account carried BOTH: the rate inferred from its own payments plus the full
    # rate from the schedule, so an account that is neutral by construction
    # projected into the red.
    #
    # Was durch eine Entscheidung AUFHOERT, steht nicht hier, sondern als
    # Wegfall-Zeile auf /planung oder als Kuendigung auf /abos -- siehe
    # `wegfall_posten`.
    kredite = {r["id"] for r in conn.execute(
        "SELECT id FROM mgmt_categories WHERE parent_id = 'kredit'")}
    # Unter Prognosebasis abgewaehlt: gilt fuer BEIDE Rechnungen.
    abgewaehlt = _pb.nicht_fortschreiben() if abwahl else set()

    return vorschau_konto(
        since=since, until=(heute - timedelta(days=1)).isoformat(),
        since_fixkosten=since_fix,
        min_occurrences=int(fcfg.get("min_occurrences", 5)),
        exclude=set(fcfg.get("exclude_from_recurring", []) or []) | kredite | abgewaehlt,
        include_transfers=account in durchlaufend, durchlaufend=durchlaufend,
        escalation_pa=None,
        # Bekannte Enden, wo eines belegt ist. Ueber zwoelf Monate entbehrlich,
        # ueber sechzig nicht.
        ends={cat: _as_month(when) for cat, when in (fcfg.get("enden") or {}).items()},
        # Was in `abos.yaml` mit Termin erklaert ist, wird nicht zusaetzlich
        # gemessen -- sonst stuende derselbe Betrag zweimal da.
        ohne=[*_ab.ausschluesse(conn, erklaerte_abos),
              *([{"dedup_hashes": sorted(ohne_reihen)}] if ohne_reihen else [])],
        # Variable Kosten als Schnitt ueber das Fenster, siehe `verfahren`.
        variabel_als_schnitt=str(fcfg.get("variable_kosten") or "") == "schnitt")


def fortschreibung(conn: sqlite3.Connection, vorschau: Vorschau, *,
                   konten: frozenset[str] | None = None) -> list[Fortgeschrieben]:
    """Messung, Reihe bilden, je Reihe `verfahren.wahl`.

    Sortiert nach Konto, Kategorie, Block. Eine Reihe, fuer die kein Verfahren
    einen Posten liefert, fehlt.
    """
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
    letzter = _letzte_monate(zeilen, konto_von)

    ergebnis: list[Fortgeschrieben] = []
    for (konto, kategorie, block), gruppe in itertools.groupby(
            sorted(summen), key=lambda k: k[:3]):
        if kategorie in vorschau.ausser:
            continue
        monate_und_cents = [(k[3], summen[k]) for k in gruppe]
        ende = vorschau.enden.get(kategorie)
        erg = verfahren.wahl(
            kategorie, [m for m, _ in monate_und_cents],
            [c for _, c in monate_und_cents],
            _einstellung(conn, vorschau, konto, letzter.get(konto), is_fixed),
            ende, vorschau.regeln)
        if erg is not None:
            ergebnis.append(Fortgeschrieben(
                konto, kategorie, block, erg, ende, letzter.get(konto)))
    return ergebnis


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

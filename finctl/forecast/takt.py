"""Der Takt einer Reihe: wie oft sie zahlt, und was sie je Termin zahlt.

Eine Zahlung, die regelmaessig kommt, ist kein Haufen von Monatssummen,
sondern eine Folge von Terminen. Eine Miete, deren Buchungstag ueber das
Monatsende rutscht, hat in einem Fenster von zwoelf Monaten dreizehn
Buchungen, und zwoelf Termine. Wer die Summe des Fensters aufs Jahr nimmt,
zaehlt den dreizehnten mit; wer den Betrag je Termin mal die Termine je Jahr
nimmt, nicht.

Eine Reihe ist Gegenpartei und Kategorie, ueber alle Konten (`ledger/reihe.py`).
Ihr Takt ist eine Zahl von Monaten (1, 2, 3, 4, 6, 12 -- die Teiler des Jahres)
oder ein Wort: `einmalig` oder `unregelmaessig`. DIE ERKENNUNG LIEFERT NIE
`einmalig`: Was einmal vorkam, kann wiederkommen, und eine Erkennung, die es
herausnaehme, verschwiege Ausgaben. `einmalig` kommt aus einer
Handentscheidung oder einem Merkmal der Kategorie, nicht von hier.

`erkennen` und `fortschreiben` sind reine Funktionen auf Listen von Buchungen
und Terminen: sie lesen weder die Datenbank noch Dateien. Nur `reihen` liest
(die Teile der letzten 24 Monate) und ruft beide je Reihe.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from finctl.forecast import messung
from finctl.forecast.herkunft import eur_genau
from finctl.forecast.herkunft import monat as _mm
from finctl.forecast.verfahren import add_months
from finctl.ledger.reihe import TOLERANZ

EINMALIG = "einmalig"
UNREGELMAESSIG = "unregelmaessig"
Takt = int | Literal["einmalig", "unregelmaessig"]

#: Die festen Takte in Monaten: die Teiler des Jahres, wie `abos.yaml`.
FESTE_TAKTE = (1, 2, 3, 4, 6, 12)

#: Wie weit zurueck erkannt wird, ein Fenster fuer beide Vorschauen.
FENSTER_MONATE = 24
#: Wie weit ein Abstand von `takt` Monaten abweichen darf, als Anteil.
ABSTAND_TOLERANZ = 0.25
#: Wie viele der Abstaende (und, getrennt, der Betraege) passen muessen.
ANTEIL_REGELMAESSIG = 0.75
#: Eine Reihe ist beendet, wenn ihr letzter Termin mehr als so viele Takte
#: vor dem Ende des Stichtagsmonats liegt.
UEBERFAELLIG_TAKTE = 1.5
#: Aus wie vielen der letzten Termine der Betrag je Termin der Median ist.
LETZTE_TERMINE = 3
#: Ueber wie viele Monate zurueck Termine fuer den Betrag zaehlen.
BETRAGSFENSTER_MONATE = 12
#: Mindestzahl Termine; bei `jaehrlich` genuegen zwei.
MIN_TERMINE = 3
MIN_TERMINE_JAEHRLICH = 2
#: Ein Jahr durch zwoelf, in Tagen.
TAGE_JE_MONAT = 365.2425 / 12


@dataclass(frozen=True, slots=True)
class Termin:
    """Ein Zahlungstermin: eine oder, bei Raten, mehrere benachbarte Buchungen.

    `tag` ist der der ersten Buchung, `cents` die Summe aller.
    """

    tag: date
    cents: int
    buchungen: tuple[tuple[date, int], ...]


@dataclass(frozen=True, slots=True)
class Erkannt:
    """Der erkannte Takt und die Termine, aus denen er folgt (leer, wo
    `unregelmaessig`)."""

    takt: Takt
    termine: tuple[Termin, ...]


@dataclass(frozen=True, slots=True)
class Beitrag:
    """Was eine Reihe mit festem Takt fortgeschrieben beitraegt.

    `ausreisser` sind die Termine der letzten zwoelf Monate, deren Betrag zu
    weit vom Betrag je Termin liegt: Sie gehoeren nicht zum Takt, sondern zum
    Rest ihrer Kategorie. `jahreswert` ist null, wo die Reihe beendet ist.
    """

    takt: int
    betrag_je_termin: int
    laeuft: bool
    letzter_termin: date
    ausreisser: tuple[Termin, ...]
    jahreswert: int
    text: str


def takt_name(takt: Takt) -> str:
    """Der Takt, wie ihn die Seiten nennen."""
    if takt == 1:
        return "monatlich"
    if takt == 12:
        return "jährlich"
    if isinstance(takt, int):
        return f"alle {takt} Monate"
    return "einmalig" if takt == EINMALIG else "unregelmäßig"


def _median(werte: list[int]) -> int:
    """Bei gerader Anzahl das obere mittlere Element, wie `verfahren.median`:
    ein Betrag, der wirklich gebucht wurde."""
    return sorted(werte)[len(werte) // 2]


def _nah(cents: int, betrag: int) -> bool:
    """Gleiches Vorzeichen und hoechstens `TOLERANZ` vom Betrag entfernt."""
    return cents * betrag > 0 and abs(cents - betrag) <= TOLERANZ * abs(betrag)


# ------------------------------------------------------------- Erkennen


def termine_bilden(buchungen: Iterable[tuple[date, int]], takt: int) -> tuple[Termin, ...]:
    """Buchungen zu Terminen zusammenlegen.

    Bei Takt 1 ist jede Buchung ein Termin. Ab 2 gehoert eine Buchung zum
    Termin davor, wenn sie weniger als einen halben Takt nach dessen erster
    Buchung liegt: eine Jahrespraemie in zwei Raten im Januar und Februar ist
    ein Termin.
    """
    halber_takt = takt * TAGE_JE_MONAT / 2
    gruppen: list[list[tuple[date, int]]] = []
    for buchung in sorted(buchungen):
        if takt > 1 and gruppen and (buchung[0] - gruppen[-1][0][0]).days < halber_takt:
            gruppen[-1].append(buchung)
        else:
            gruppen.append([buchung])
    return tuple(Termin(g[0][0], sum(c for _, c in g), tuple(g)) for g in gruppen)


def _abstaende_regelmaessig(termine: tuple[Termin, ...], takt: int) -> bool:
    soll = takt * TAGE_JE_MONAT
    abstaende = [(b.tag - a.tag).days for a, b in itertools.pairwise(termine)]
    passend = sum(1 for d in abstaende if abs(d - soll) <= ABSTAND_TOLERANZ * soll)
    return bool(abstaende) and passend >= ANTEIL_REGELMAESSIG * len(abstaende)


def _betraege_gleich(termine: tuple[Termin, ...]) -> bool:
    mitte = _median([t.cents for t in termine])
    passend = sum(1 for t in termine if _nah(t.cents, mitte))
    return mitte != 0 and passend >= ANTEIL_REGELMAESSIG * len(termine)


def _traegt(termine: tuple[Termin, ...], takt: int) -> bool:
    """Genug Termine, regelmaessiger Abstand, gleicher Betrag."""
    mindest = MIN_TERMINE_JAEHRLICH if takt == 12 else MIN_TERMINE
    return (len(termine) >= mindest and _abstaende_regelmaessig(termine, takt)
            and _betraege_gleich(termine))


def erkennen(buchungen: list[tuple[date, int]], *, fixkosten: bool) -> Erkannt:
    """Der Takt einer Reihe aus ihren Buchungen `(Tag, Cent)`.

    Der erste Takt in der Reihenfolge 1, 2, 3, 4, 6, 12, dessen Termine genug
    sind, regelmaessig liegen und gleich viel zahlen. Keiner: `unregelmaessig`,
    ausser bei einer Kategorie mit Fixkosten-Merkmal, die im Fenster genau
    einen Termin (als Jahrestermin gebildet) hat: Die gilt als jaehrlich, damit
    die Kontoprognose nicht verliert, was ihr Jahresposten heute findet.
    """
    for takt in FESTE_TAKTE:
        termine = termine_bilden(buchungen, takt)
        if _traegt(termine, takt):
            return Erkannt(takt, termine)
    if fixkosten:
        jaehrlich = termine_bilden(buchungen, 12)
        if len(jaehrlich) == 1:
            return Erkannt(12, jaehrlich)
    return Erkannt(UNREGELMAESSIG, ())


# --------------------------------------------------------- Fortschreiben


def _monatsende(tag: date) -> date:
    return add_months(tag.replace(day=1), 1) - timedelta(days=1)


def _im_betragsfenster(termine: tuple[Termin, ...], stichtag: date) -> list[Termin]:
    """Die Termine der letzten zwoelf Monate; haette keiner dort Platz, der
    letzte, damit eine seltene Reihe einen Betrag behaelt."""
    von = add_months(stichtag.replace(day=1), -(BETRAGSFENSTER_MONATE - 1))
    return [t for t in termine if t.tag >= von] or [termine[-1]]


def _text(takt: int, betrag: int, jahr: int, gewaehlt: list[Termin],
          ausreisser: tuple[Termin, ...]) -> str:
    wo = (f"Median der letzten {len(gewaehlt)} Termine" if len(gewaehlt) > 1
          else f"letzter Termin {_mm(gewaehlt[-1].tag)}")
    text = (f"{takt_name(takt)}, je Termin {eur_genau(betrag)} ({wo}), "
            f"× {12 // takt} = {eur_genau(jahr)} im Jahr")
    if ausreisser:
        text += ("; 1 abweichender Termin zählt" if len(ausreisser) == 1 else
                 f"; {len(ausreisser)} abweichende Termine zählen") + " im Rest der Kategorie"
    return text


def fortschreiben(termine: tuple[Termin, ...], takt: int, *, stichtag: date) -> Beitrag:
    """Betrag je Termin, ob die Reihe noch laeuft, und ihr Jahreswert.

    Der Betrag je Termin ist der Median der Termine der letzten zwoelf Monate,
    hoechstens der letzten drei (jaehrlich: der letzte): So kommt eine
    Erhoehung nach zwei Terminen an und wird nicht von einem Jahr alter
    Beitraege ueberstimmt. Ein Termin, der mehr als `reihe.TOLERANZ` davon
    abweicht, ist ein Ausreisser.

    Eine Reihe laeuft, bis ihr naechster Termin um mehr als einen halben Takt
    ueberfaellig ist: Liegt ihr letzter Termin des Takts (ohne Ausreisser)
    mehr als 1,5 Takte vor dem Ende des Stichtagsmonats, ist sie beendet und
    hat den Jahreswert null.
    """
    if takt not in FESTE_TAKTE or not termine:
        raise ValueError(f"kein fester Takt oder keine Termine: {takt!r}")
    im_fenster = _im_betragsfenster(termine, stichtag)
    gewaehlt = im_fenster[-(1 if takt == 12 else LETZTE_TERMINE):]
    betrag = _median([t.cents for t in gewaehlt])
    ausreisser = tuple(t for t in im_fenster if not _nah(t.cents, betrag))
    im_takt = [t for t in termine if t not in ausreisser] or list(termine)
    letzter = im_takt[-1].tag
    laeuft = (_monatsende(stichtag) - letzter).days <= (
        UEBERFAELLIG_TAKTE * takt * TAGE_JE_MONAT)
    if not laeuft:
        return Beitrag(takt, betrag, False, letzter, ausreisser, 0,
                       f"{takt_name(takt)}, beendet, zuletzt {_mm(letzter)}")
    jahr = betrag * (12 // takt)
    return Beitrag(takt, betrag, True, letzter, ausreisser, jahr,
                   _text(takt, betrag, jahr, gewaehlt, ausreisser))


# ----------------------------------------------------------------- Lesen


@dataclass(frozen=True, slots=True)
class Reihe:
    """Eine Reihe mit ihrem Takt. `beitrag` fehlt bei `unregelmaessig`."""

    gegenpartei: str
    kategorie: str
    takt: Takt
    #: True: der Haushalt hat den Takt festgelegt, False: erkannt.
    festgelegt: bool
    termine: tuple[Termin, ...]
    teile: tuple[messung.Teil, ...]
    beitrag: Beitrag | None

    @property
    def fest(self) -> bool:
        return isinstance(self.takt, int)


@dataclass(frozen=True, slots=True)
class Reihen:
    """Die Reihen der 24 Monate bis zum Stichtag, sortiert nach Kategorie und
    Gegenpartei."""

    stichtag: date
    von: date
    reihen: tuple[Reihe, ...]

    def nach_schluessel(self, gegenpartei: str, kategorie: str) -> Reihe | None:
        return next((r for r in self.reihen
                     if (r.gegenpartei, r.kategorie) == (gegenpartei, kategorie)), None)


def _pruefe_festgelegt(festgelegt: Mapping[tuple[str, str], Takt]) -> None:
    for schluessel, takt in festgelegt.items():
        if takt not in (*FESTE_TAKTE, UNREGELMAESSIG):
            raise ValueError(
                f"{schluessel}: {takt!r} gilt nicht fuer eine ganze Reihe "
                f"(einmalig gilt fuer Buchungen)")


def _reihe(gegenpartei: str, kategorie: str, teile: list[messung.Teil], *,
           fixkosten: bool, festgelegt: Takt | None, stichtag: date) -> Reihe:
    buchungen = [(t.tag, t.cents) for t in teile]
    if festgelegt is None:
        erkannt = erkennen(buchungen, fixkosten=fixkosten)
    elif isinstance(festgelegt, int):
        erkannt = Erkannt(festgelegt, termine_bilden(buchungen, festgelegt))
    else:
        erkannt = Erkannt(festgelegt, ())
    beitrag = (fortschreiben(erkannt.termine, erkannt.takt, stichtag=stichtag)
               if isinstance(erkannt.takt, int) else None)
    return Reihe(gegenpartei, kategorie, erkannt.takt, festgelegt is not None,
                 erkannt.termine, tuple(teile), beitrag)


def reihen(conn: sqlite3.Connection, *, bis: date,
           festgelegt: Mapping[tuple[str, str], Takt] | None = None) -> Reihen:
    """Die Reihen mit ihrem Takt, aus den Teilen der 24 Monate bis `bis`.

    Gelesen werden alle Teile aller Konten, Umbuchungen nach dem Praefix
    heraus (die Regel "praefix" der Messung). Teile ohne Gegenpartei gehoeren
    zu keiner Reihe. `festgelegt` sind die Handentscheidungen je (Gegenpartei,
    Kategorie): Sie schlagen die Erkennung.
    """
    festgelegt = festgelegt or {}
    _pruefe_festgelegt(festgelegt)
    von = add_months(bis.replace(day=1), -(FENSTER_MONATE - 1))
    fixkosten = {r[0] for r in conn.execute(
        "SELECT id FROM mgmt_categories WHERE fixkosten = 1")}
    gruppen: dict[tuple[str, str], list[messung.Teil]] = defaultdict(list)
    for teil in messung.teile(conn, von=von, bis=bis):
        if teil.gegenpartei:
            gruppen[(teil.gegenpartei, teil.kategorie)].append(teil)
    return Reihen(bis, von, tuple(
        _reihe(g, k, teile, fixkosten=k in fixkosten,
               festgelegt=festgelegt.get((g, k)), stichtag=bis)
        for (g, k), teile in sorted(gruppen.items(), key=lambda e: (e[0][1], e[0][0]))))

"""Die Wirkung: wie weit sich ein Ziel gegenueber dem Monat davor bewegt hat, und warum.

Verglichen werden zwei Hochrechnungen: die von heute und die zum Stichtag davor,
jede mit dem Hauptbuch nur bis zu ihrem Stichtag. Gespeichert wird keine; was
nicht gespeichert wird, kann nicht veralten.

DIE URSACHEN WERDEN NACHEINANDER AUSGETAUSCHT. Die Eingaben der Rechnung von
damals werden Gruppe fuer Gruppe durch die von heute ersetzt, in fester
Reihenfolge, und nach jedem Tausch wird neu gerechnet. Die Differenz zur
Rechnung davor ist die Wirkung dieser Ursache. Nach dem letzten Tausch stehen
genau die Eingaben von heute da, also summieren sich die Ursachen exakt zur
Bewegung des Ziels -- es gibt keinen Rest, der "Sonstiges" hiesse. Die Reihenfolge
ist festgelegt (`_folge`); eine andere Reihenfolge verteilte dieselbe Summe
anders, weil sich die Gruppen ueberlagern (ein Gehalt wirkt in jedem Jahr der
Rechnung mit dem Bestand zusammen).

ANNAHMEN, ZIELE, PLANZEILEN, KREDITE UND VERPFLICHTUNGEN GELTEN FUER BEIDE
RECHNUNGEN SO, WIE SIE HEUTE STEHEN. Die Wirkung zeigt, was die Buchungen bewegt
haben, nicht was der Haushalt umgestellt hat. Ein Feld von `jahre.Eingaben`, das
in keiner Gruppe getauscht wird und sich trotzdem unterscheidet, waere eine
Wirkung ohne Ursache; `wirkung` wirft dann einen Fehler, der das Feld nennt.

FEHLT EIN STAND VON DAMALS, GIBT ES KEINE ZAHLEN. Ein getippter Stand, den
niemand zum Stichtag davor eingetragen hat, zaehlt nicht als null
(`bestaende.zum`); ebenso ein Konto, das erst spaeter eingelesen wurde. Dann
bleibt `fehlt` mit den Namen und `ab` mit dem Stichtag, ab dem es den Vergleich gibt.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields, replace
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

from finctl import assumptions as ann
from finctl import bestaende as best
from finctl.forecast import abgleich as ag
from finctl.forecast import jahre as jm
from finctl.forecast import ziele as zl
from finctl.forecast.herkunft import Posten, eur_genau, monat

Tempo = jm.Tempo

#: Welche Felder von `jahre.Eingaben` eine Ursache tauscht. Alle anderen gelten
#: in beiden Rechnungen gleich (`_gleiche_felder`).
GETAUSCHT = frozenset({"monat", "base", "base_monate", "gehalt_median", "planzeilen"})


@dataclass(frozen=True, slots=True)
class ZielWirkung:
    """Wie sich ein Ziel gegenueber dem Stichtag davor bewegt hat."""

    ziel: zl.Progress
    #: Der Stichtag, bis zu dem heute gerechnet ist, und der davor.
    stichtag: date
    davor: date
    #: Der Wert an seinem Stichdatum, wie `/ziele` ihn als Hochrechnung zeigt:
    #: vor einem Monat und heute. None bei einem Ziel ohne Hochrechnung, und
    #: `vorher` auch, wenn Staende von damals fehlen.
    vorher: int | None
    heute: int | None
    #: Summanden im Sinne von `herkunft.Posten`: ihre Summe ist `heute - vorher`.
    ursachen: list[Posten] = field(default_factory=list)
    #: Der Balken des Ziels (Bestand gegen Zielbetrag) zum Stichtag davor und
    #: heute. Auch ein Ziel ohne Hochrechnung hat ihn.
    balken_vorher: int | None = None
    balken_heute: int = 0
    #: Welche Staende zum Stichtag davor nicht bekannt sind, woran es liegt
    #: ("stand", "konto", "hauptbuch") und ab welchem Stichtag es den Vergleich gibt.
    fehlt: tuple[str, ...] = ()
    fehlt_grund: Mapping[str, str] = field(default_factory=dict)
    ab: date | None = None

    @property
    def aenderung(self) -> int | None:
        """Wie weit sich der Wert bewegt hat; None, wo es keinen Vergleich gibt."""
        if self.vorher is None or self.heute is None:
            return None
        return self.heute - self.vorher

    @property
    def balken_aenderung(self) -> int | None:
        return None if self.balken_vorher is None else self.balken_heute - self.balken_vorher

    @property
    def satz(self) -> str | None:
        """Was statt der Zahlen auf der Seite steht, wenn Staende fehlen."""
        return fehlt_satz(self.davor, self.fehlt, self.fehlt_grund, self.ab) \
            if self.fehlt else None


def _liste(namen: list[str]) -> str:
    return namen[0] if len(namen) == 1 else f"{', '.join(namen[:-1])} und {namen[-1]}"


def fehlt_satz(davor: date, fehlt: tuple[str, ...], grund: Mapping[str, str],
               ab: date | None) -> str:
    """Der Satz, der sagt, warum es keinen Vergleich gibt und ab wann es einen gibt."""
    stichtag = monat(davor)
    teile = []
    staende = [n for n in fehlt if grund.get(n) == "stand"]
    konten = [n for n in fehlt if grund.get(n) == "konto"]
    if staende:
        teile.append(f"Von {_liste(staende)} liegt kein Stand zum Stichtag {stichtag} vor "
                     "(im Monatsabschluss eintragen).")
    if konten:
        teile.append(f"Für {_liste(konten)} gibt es zum Stichtag {stichtag} noch keinen Auszug.")
    if "hauptbuch" in grund.values():
        teile.append(f"Das Hauptbuch beginnt erst nach dem Stichtag {stichtag}.")
    if ab:
        teile.append(f"Ein Vergleich ist ab dem Stichtag {monat(ab)} möglich.")
    return " ".join(teile)


class _Tausch(NamedTuple):
    """Eine Ursache: was sie heisst, woran man sie nachschlaegt, was sie tauscht."""

    label: str
    verweis: str | None
    quelle: str
    was: str
    tausche: Callable[[jm.Eingaben], jm.Eingaben]


def _block(alt: Mapping, neu: Mapping, block: str) -> dict:
    """`alt`, in dem nur der Eintrag `block` der von `neu` ist (oder fehlt, wo er dort fehlt)."""
    out = dict(alt)
    if block in neu:
        out[block] = neu[block]
    else:
        out.pop(block, None)
    return out


def _folge(heute: jm.Eingaben, davor: date, stichtag: date) -> list[_Tausch]:
    """Die Ursachen in der festen Reihenfolge: der Monat, das Tempo je Block, das Gehalt,
    die Planzeilen.

    Bestand und Zeit stehen in EINER Gruppe (`jahre.Monat`): getrennt zeigte die
    Zeit ein grosses Minus (ein Monat Sparen fehlt in der Rechnung) und der
    Bestand ein grosses Plus (er liegt jetzt auf dem Konto), und beide hoben sich
    fast auf. Zusammen bleibt, was der Monat anders brachte als erwartet.

    `base` und `base_monate` gehoeren zusammen und werden je Block gemeinsam
    getauscht, sonst nennte der Rechenweg das Fenster des anderen Stichtags.
    """
    von, bis = monat(davor), monat(stichtag)
    namen = {b.id: b.label for b in ag.bloecke()}
    folge = [_Tausch(
        "Der Monat", None, "gemessen",
        f"Bestand, vergangene Monate und Messfenster von Ende {von} auf Ende {bis}",
        lambda e: replace(e, monat=heute.monat))]
    for block in jm.FROM_BASE:
        folge.append(_Tausch(
            f"Tempo: {namen.get(block, block)}", block, "gemessen",
            f"gemessene Jahreswerte im Block {namen.get(block, block)} "
            f"von Ende {von} auf Ende {bis}",
            lambda e, b=block: replace(
                e, base=_block(e.base, heute.base, b),
                base_monate=_block(e.base_monate, heute.base_monate, b))))
    folge.append(_Tausch(
        "Gehalt", None, "gemessen", f"gemessenes Gehalt von Ende {von} auf Ende {bis}",
        lambda e: replace(e, gehalt_median=heute.gehalt_median)))
    folge.append(_Tausch(
        "Planzeilen", None, "plan",
        f"Messungen der Planzeilen, Vertragsenden und Verkäufe von Ende {von} auf Ende {bis}",
        lambda e: replace(e, planzeilen=heute.planzeilen)))
    return folge


def _gleiche_felder(davor: jm.Eingaben, heute: jm.Eingaben) -> None:
    """Jedes Feld, das keine Ursache tauscht, muss in beiden Rechnungen gleich sein."""
    for f in fields(jm.Eingaben):
        if f.name not in GETAUSCHT and getattr(davor, f.name) != getattr(heute, f.name):
            raise ValueError(
                f"Eingaben.{f.name} ist in den Rechnungen zu beiden Stichtagen verschieden, "
                "gehört aber zu keiner Ursache: die Wirkung hätte keinen Grund.")


def _lesen(conn: sqlite3.Connection, tempi: tuple[Tempo, ...], bestand: dict,
           ziele: dict, bis: date | None, assumptions: Path | str,
           szenarien: Path | str | None) -> dict[Tempo, jm.Eingaben]:
    """Die Eingaben beider Stichtage lesen sich gleich: nur `bis` und die Staende unterscheiden
    sie."""
    kw = {"opening_cents": zl.liquid_cents(bestand), "toepfe": zl.toepfe(bestand),
          "depot_gewinn_cents": zl.depot_gewinn(bestand),
          "puffer_cents": zl.puffer_cents(ziele),
          "policen_je_konto": zl.policen_je_konto(bestand),
          "tagesgeld_je_konto": zl.tagesgeld_je_konto(bestand),
          "assumptions": assumptions, "szenarien": szenarien, "bis": bis}
    if len(tempi) == 1:
        return {tempi[0]: jm.eingaben(conn, tempo=tempi[0], **kw)}
    gelesen = jm.eingaben_je_tempo(conn, **kw)
    return {t: gelesen[t] for t in tempi}


def _hauptbuch_ab(conn: sqlite3.Connection) -> date | None:
    """Ab welchem Stichtag das Hauptbuch ein Fenster hat (`abgleich.fenster`)."""
    erster = conn.execute(
        "SELECT MIN(period_start) FROM statements WHERE status = 'imported'").fetchone()[0]
    if not erster:
        return None
    e = date.fromisoformat(erster)
    voll = e if e.day == 1 else ag.folgetag(e)
    return ag.folgetag(ag.folgetag(voll)) - timedelta(days=1)


class Messung:
    """Der Wert jedes Ziels aus einer Rechnung. Der Horizont reicht bis zum spaetesten Stichdatum.

    `/ziele` rechnet bis ins erste volle Rentenjahr, weil die Rentenluecke ihren
    Bedarf von dort nimmt; fuer den Wert eines Ziels an seinem Stichdatum zaehlt
    nur, dass die Rechnung bis dahin reicht (spaetere Jahre aendern frueheren
    nichts).
    """

    def __init__(self, progs: list[zl.Progress]) -> None:
        self.progs = progs
        self.ende = max([2045, *(p.due.year for p in progs if p.due)])

    def __call__(self, e: jm.Eingaben) -> dict[str, int | None]:
        lauf = jm.rechnen(e, end_year=self.ende)
        out = {}
        for p in self.progs:
            h = zl.hochgerechnet(lauf, p)
            out[p.goal_id] = h.cents if h else None
        return out


def wirkung(conn: sqlite3.Connection, ziele: dict, *, tempo: Tempo,
            assumptions: Path | str = ann.PATH, szenarien: Path | str | None = None,
            basis: dict | None = None) -> list[ZielWirkung]:
    """Die Wirkung jedes Ziels im Tempo `tempo`. `wirkung_je_tempo` liest nur einmal."""
    return wirkung_je_tempo(conn, ziele, tempi=(tempo,), assumptions=assumptions,
                            szenarien=szenarien, basis=basis)[tempo]


def wirkung_je_tempo(conn: sqlite3.Connection, ziele: dict, *,
                     tempi: tuple[Tempo, ...] = jm.TEMPI,
                     assumptions: Path | str = ann.PATH,
                     szenarien: Path | str | None = None,
                     basis: dict | None = None) -> dict[Tempo, list[ZielWirkung]]:
    """Die Wirkung jedes Ziels gegenueber dem Stichtag davor, je Tempo.

    `ziele` ist das Ziel-Dokument, wie es `ziele.progress` nimmt und wie die
    Seite es nach `rentenluecke.mit_ziel` hat: der Zielbetrag steht darin fest
    und gilt zu beiden Stichtagen und in beiden Tempi. `basis` ist
    `balances.yaml` (ohne sie wird sie gelesen).

    Ohne Hauptbuch gibt es nichts zu vergleichen (leere Listen).
    """
    stichtag = ag.letzter_vollstaendiger_monat(conn)
    if stichtag is None:
        return {t: [] for t in tempi}
    davor = stichtag.replace(day=1) - timedelta(days=1)
    basis = best.basisdatei() if basis is None else basis
    jetzt = best.zusammenfuehren(conn, basis)
    progs = zl.progress(ziele, jetzt)
    damals = best.zum(conn, davor, basis)

    fehlt = list(damals["fehlt"])
    grund = dict(damals["fehlt_grund"])
    ab = damals["fehlt_ab"]
    if ag.fenster(conn, bis=davor) is None:
        fehlt.append("Hauptbuch")
        grund["Hauptbuch"] = "hauptbuch"
        ab = max(filter(None, [ab, _hauptbuch_ab(conn)]), default=None)

    heute = _lesen(conn, tempi, jetzt, ziele, None, assumptions, szenarien)
    messen = Messung(progs)
    vorher = None if fehlt else _lesen(
        conn, tempi, damals, ziele, davor, assumptions, szenarien)
    balken = None if fehlt else {p.goal_id: p.have_cents
                                 for p in zl.progress(ziele, damals)}

    aus: dict[Tempo, list[ZielWirkung]] = {}
    for t in tempi:
        if vorher is None:
            werte = messen(heute[t])
            aus[t] = [ZielWirkung(
                p, stichtag, davor, None, werte[p.goal_id], balken_heute=p.have_cents,
                fehlt=tuple(fehlt), fehlt_grund=grund, ab=ab) for p in progs]
            continue
        w0, w1, ursachen = tauschen(vorher[t], heute[t], messen, davor, stichtag)
        aus[t] = [ZielWirkung(
            p, stichtag, davor, w0[p.goal_id], w1[p.goal_id], ursachen[p.goal_id],
            balken_vorher=balken[p.goal_id], balken_heute=p.have_cents)
            for p in progs]
    return aus


def tauschen(davor: jm.Eingaben, heute: jm.Eingaben, messen: Messung,
             von: date, bis: date,
             ) -> tuple[dict, dict, dict[str, list[Posten]]]:
    """Die Eingaben von damals in die von heute tauschen.

    Liefert den Wert je Ziel vor dem ersten Tausch (damals) und nach dem letzten
    (heute), und je Ziel die Ursachen. Rein: liest weder Datenbank noch Dateien,
    deshalb rechnen die Tests an dieser Stelle mit Eingaben von Hand.
    """
    _gleiche_felder(davor, heute)
    e = davor
    werte = messen(e)
    erste = werte
    ursachen: dict[str, list[Posten]] = {p.goal_id: [] for p in messen.progs}
    for tausch in _folge(heute, von, bis):
        neu = tausch.tausche(e)
        # Ein Tausch, der nichts aendert, kostet keine Rechnung und ist keine Ursache.
        if neu == e:
            continue
        e = neu
        jetzt = messen(e)
        for ziel, wert in jetzt.items():
            if wert is None or werte[ziel] is None or wert == werte[ziel]:
                continue
            ursachen[ziel].append(Posten(
                label=tausch.label, cents=wert - werte[ziel], quelle=tausch.quelle,
                verweis=tausch.verweis,
                herleitung=(f"{eur_genau(werte[ziel])} → {eur_genau(wert)}, wenn "
                            f"{tausch.was} gelten")))
        werte = jetzt
    # Was `rechnen` nicht liest (Bloecke ausserhalb von FROM_BASE in `base`), ist
    # kein Wert der Rechnung; es zu tauschen aendert kein Ergebnis.
    e = replace(e, base=heute.base, base_monate=heute.base_monate)
    if e != heute:
        raise AssertionError("nach dem letzten Tausch sind es nicht die Eingaben von heute")
    return erste, werte, ursachen

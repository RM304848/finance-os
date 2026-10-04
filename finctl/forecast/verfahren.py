"""Verfahren: wie aus gemessenen Monaten ein Betrag wird.

Die Messung (`messung.py`) sagt, was je Monat gebucht wurde. Ein Verfahren
macht daraus den Betrag, der fortgeschrieben wird. Es sind reine Funktionen:
Eingabe ist eine Monatsreihe und die Einstellung des Fensters, nie eine
Datenbankverbindung, und was herauskommt ist ein `Ergebnis` mit seinem
Rechenweg. Wer ein Verfahren aendern will, aendert es an einer Stelle und kann
es mit einer erfundenen Reihe pruefen.

Welches Verfahren fuer welche Art Kategorie gilt, steht NICHT in den Funktionen,
sondern in einer Tabelle je Vorschau (`kontoprognose_regeln`, `HOCHRECHNUNG`).
Die Vorschau reicht ihre Tabelle herein; die Verfahren wissen nichts davon,
wer sie ruft.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import date
from typing import Literal

from finctl.forecast.herkunft import Posten, eur_genau, prozent

#: Die Arten, in die eine Kategorie fuer die Tabelle faellt.
FIXKOSTEN, KOSTEN, EINNAHME = "fixkosten", "kosten", "einnahme"


def add_months(d: date, months: int) -> date:
    index = d.month - 1 + months
    return date(d.year + index // 12, index % 12 + 1, 1)


def _monatsabstand(a: date, b: date) -> int:
    """Wie viele Monate zwischen zwei Monatsersten liegen."""
    return (b.year - a.year) * 12 + (b.month - a.month)


def _mm(monat: str) -> str:
    return f"{monat[5:7]}/{monat[:4]}"


@dataclass(frozen=True, slots=True)
class Einstellung:
    """Das Fenster, unter dem eine Kategorie verrechnet wird.

    Sie stehen zusammen, weil sie zusammen gelten: die Wege, auf denen aus
    gemessenen Monaten ein Betrag wird, brauchen fast dieselben Werte, und
    jeder Weg als Funktion mit zehn Parametern waere eine Liste, die man beim
    Aufruf abzaehlen muss.
    """

    #: Jaehrliche Steigerung, nur fuer den Text des Rechenwegs.
    rate: float
    min_occurrences: int
    since: str
    since_fixkosten: str | None
    ende_monat: str
    fenster_monate: int
    is_fixed: set[str]


@dataclass(frozen=True, slots=True)
class Ergebnis:
    """Ein Betrag mit dem Weg, auf dem er entstand.

    `every_months` und `starts` sind nur bei einem Jahresposten gesetzt, der
    klumpig statt auf ein Zwoelftel geglaettet gebucht wird. `letzte_monate`
    ist nur bei Juengst gesetzt: ueber wie viele der letzten Monate des Fensters
    die Summe zaehlt; 0 heisst das ganze Fenster.
    """

    cents: int
    herkunft: Posten
    every_months: int = 1
    starts: date | None = None
    letzte_monate: int = 0


@dataclass(frozen=True, slots=True)
class Regel:
    """Was fuer eine Art Kategorie gilt.

    `verfahren`: "median", "schnitt" oder "summe". `fenster`: "lang" gibt
    Kategorien dieser Art das Fixkostenfenster (`Einstellung.since_fixkosten`),
    sofern die Vorschau eines hat; "juengst" zaehlt von der Summe nur die
    letzten drei Monate des Fensters (`JUENGST_MONATE`) und gilt deshalb nur
    fuer `verfahren="summe"`. `selten`: was gilt, wenn die Kategorie
    seltener als `min_occurrences` vorkam; ohne Eintrag faellt sie heraus --
    eine seltene Gutschrift ist kein Einkommen, auf das eine Dispo-Warnung
    bauen darf.
    """

    verfahren: Literal["median", "schnitt", "summe"]
    fenster: Literal["kurz", "lang", "juengst"] = "kurz"
    selten: Literal["jahresposten"] | None = None

    def __post_init__(self) -> None:
        if self.fenster == "juengst" and self.verfahren != "summe":
            raise ValueError("das Fenster \"juengst\" gilt nur fuer die Summe")


Regeln = dict[str, Regel]

#: Die Hochrechnung rechnet jede Kategorie gleich: Summe des Fensters aufs Jahr.
HOCHRECHNUNG: Regeln = {
    FIXKOSTEN: Regel("summe"),
    KOSTEN: Regel("summe"),
    EINNAHME: Regel("summe"),
}

#: Wie `HOCHRECHNUNG`, nur zaehlen Kosten die letzten drei Monate. Einnahmen und
#: Fixkosten bleiben beim ganzen Fenster: Ein Nebenjob, der einmal im Jahr zahlt,
#: waere in drei Monaten null oder das Vierfache. Welche Bloecke diese Tabelle
#: bekommen, sagt die Vorschau (`Vorschau.regeln_je_block`).
HOCHRECHNUNG_JUENGST: Regeln = {
    **HOCHRECHNUNG,
    KOSTEN: Regel("summe", fenster="juengst"),
}

#: Wie viele der letzten Monate Jüngst zaehlt.
JUENGST_MONATE = 3


def kontoprognose_regeln(*, variabel_als_schnitt: bool) -> Regeln:
    """Die Tabelle der Kontoprognose.

    Fixkosten: Median im langen Fenster, wo es etwas findet, das das kurze
    nicht sieht; seltene als Jahresposten. Kosten ohne Fixkosten-Merkmal:
    Schnitt ueber alle Monate des Fensters, wenn die Vorschau es so will,
    sonst Median. Einnahmen: Median mit Mindestzahl.
    """
    return {
        FIXKOSTEN: Regel("median", fenster="lang", selten="jahresposten"),
        KOSTEN: Regel("schnitt" if variabel_als_schnitt else "median"),
        EINNAHME: Regel("median"),
    }


def art_der_kategorie(kategorie: str, betraege: list[int], is_fixed: set[str]) -> str:
    if kategorie in is_fixed:
        return FIXKOSTEN
    return KOSTEN if sum(betraege) < 0 else EINNAHME


def summe_aufs_jahr(cents: int, monate: int) -> int:
    """Die Summe eines Fensters als Jahresbetrag, auf Haushaltsebene gerundet."""
    return round(cents / monate * 12)


def summe(kategorie: str, betraege: list[int], cfg: Einstellung) -> Ergebnis | None:
    """Die Hochrechnung: Summe des Fensters aufs Jahr, ohne Mindestzahl.

    Auch eine Nullsumme bleibt ein Ergebnis: die Hochrechnung fuehrt eine
    Kategorie, die sich im Fenster aufhebt, weiter mit null, und ihre Bloecke
    sind die Summe ihrer Kategorien. Ohne Monate im Fenster gibt es nichts,
    wodurch die Summe zu teilen waere.
    """
    if not cfg.fenster_monate:
        return None
    gesamt = sum(betraege)
    jahr = summe_aufs_jahr(gesamt, cfg.fenster_monate)
    text = (f"Summe {eur_genau(gesamt)} über {cfg.fenster_monate} Monate, "
            f"aufs Jahr {eur_genau(jahr)}")
    return Ergebnis(jahr, _gemessen(kategorie, jahr, text))


def juengst(kategorie: str, monate: list[str], betraege: list[int],
            cfg: Einstellung) -> Ergebnis | None:
    """Die Summe der letzten drei Monate des Fensters aufs Jahr.

    Gemessen wird weiter das ganze Fenster: Eine Kategorie ohne Buchung in
    diesen Monaten ergibt null und bleibt als Posten mit null stehen, damit
    beide Tempi dieselbe Menge Posten zeigen. Ist das Fenster juenger als drei
    Monate, zaehlt es ganz und die Summe wird durch seine Monate geteilt.
    """
    if not cfg.fenster_monate or not cfg.ende_monat:
        return None
    n = min(JUENGST_MONATE, cfg.fenster_monate)
    ende = date(int(cfg.ende_monat[:4]), int(cfg.ende_monat[5:7]), 1)
    erster = add_months(ende, -(n - 1))
    von = f"{erster.year}-{erster.month:02d}"
    gesamt = sum(c for m, c in zip(monate, betraege, strict=True) if m >= von)
    jahr = summe_aufs_jahr(gesamt, n)
    zeitraum = (f"den letzten Monat ({_mm(cfg.ende_monat)})" if n == 1 else
                f"die letzten {n} Monate ({_mm(von)}–{_mm(cfg.ende_monat)})")
    text = (f"Summe {eur_genau(gesamt)} über {zeitraum}, "
            f"aufs Jahr {eur_genau(jahr)}")
    return Ergebnis(jahr, _gemessen(kategorie, jahr, text), letzte_monate=n)


def verrutschter_buchungstag(kategorie: str, paare: list[tuple[str, int]],
                             cfg: Einstellung) -> Ergebnis | None:
    """Monatlich mit verrutschtem Buchungstag: Summe ueber die Monate seit der
    ersten Buchung. Ein Median naehme die Monate mit ZWEI Abbuchungen als
    Betrag."""
    ende_d = date(int(cfg.ende_monat[:4]), int(cfg.ende_monat[5:7]), 1)
    monate = [date(int(m[:4]), int(m[5:7]), 1) for m, _ in paare]
    spanne = _monatsabstand(monate[0], ende_d) + 1
    betrag = round(sum(c for _, c in paare) / spanne)
    if not betrag:
        return None
    text = (f"Fixkosten mit verrutschtem Buchungstag: "
            f"{eur_genau(sum(c for _, c in paare))} über "
            f"{spanne} Monate seit {_mm(paare[0][0])} = "
            f"{eur_genau(betrag)} je Monat ("
            + ", ".join(f"{_mm(m)} {eur_genau(c)}" for m, c in paare)
            + ")" + (f"; steigt jährlich um {prozent(cfg.rate)}"
                     if cfg.rate else ""))
    return Ergebnis(betrag, _gemessen(kategorie, betrag, text))


def langes_fenster(kategorie: str, monate: list[str], betraege: list[int],
                   cfg: Einstellung) -> tuple[list[tuple[str, int]] | None,
                                              bool, Ergebnis | None]:
    """DAS LANGE FENSTER NUR, WO ES ETWAS FINDET, DAS DAS KURZE NICHT SIEHT.

    Drei Faelle, in dieser Reihenfolge:

    1. Im kurzen Fenster regelmaessig: Median dort, wie bisher. Eine
       Beitragserhoehung im Maerz soll nicht vom alten Beitrag ueberstimmt
       werden.
    2. Im langen Fenster in fast jedem Monat (hoechstens ein Monat Luecke) UND
       im letzten Monat gebucht: Summe durch die Monate seit der ersten
       Buchung. Ein Streamingabo kommt mal am 1., mal am 31. und hat im kurzen
       Fenster nur vier Monate mit Buchung.
    3. Sonst Jahresposten ueber das lange Fenster -- die KFZ-Praemie aus dem
       Januar, die Grundsteuer im Quartal, auch wenn eine Nachbuchung sie auf
       fuenf Monate bringt.

    Regelmaessig, aber nicht mehr gebucht, faellt heraus: Abos, die auf ein anderes
    Konto gewandert sind, kaemen sonst als Monatskosten auf das alte zurueck.

    Zurueck kommen die weiter zu verwendenden Paare, ob das lange Fenster
    gilt, und ein fertiges Ergebnis, wo dieser Weg hier schon endet.
    """
    paare = sorted(zip(monate, betraege, strict=True))
    kurz = [(m, c) for m, c in paare if m >= cfg.since[:7]]
    if len(kurz) >= cfg.min_occurrences:
        return kurz, False, None

    if len(paare) >= cfg.min_occurrences:
        if paare[-1][0] < cfg.ende_monat:
            return None, False, None
        monate_d = [date(int(m[:4]), int(m[5:7]), 1) for m, _ in paare]
        luecke = max(_monatsabstand(a, b) for a, b in itertools.pairwise(monate_d))
        if luecke <= 2:
            return None, False, verrutschter_buchungstag(kategorie, paare, cfg)

    return paare, True, None


def schnitt(kategorie: str, monate: list[str], betraege: list[int],
            cfg: Einstellung) -> Ergebnis | None:
    """Kosten ohne Fixkosten-Merkmal als Schnitt ueber alle Monate des Fensters."""
    durchschnitt = round(sum(betraege) / cfg.fenster_monate)
    if not durchschnitt:
        return None
    verlauf = sorted(zip(monate, betraege, strict=True))
    text = (f"Schnitt {eur_genau(durchschnitt)} über {cfg.fenster_monate} vollständige "
            f"Monate ({len(verlauf)} mit Buchung): "
            + ", ".join(f"{_mm(m)} {eur_genau(c)}" for m, c in verlauf)
            + (f"; steigt jährlich um {prozent(cfg.rate)}" if cfg.rate else ""))
    return Ergebnis(durchschnitt, _gemessen(kategorie, durchschnitt, text))


def _bloecke(fenster: list[tuple[date, int]]) -> list[list[tuple[date, int]]]:
    """BENACHBARTE Monate sind eine Zahlung in Raten und kein eigener Termin.

    Die KFZ-Versicherung kam im Januar und im Februar, das ist eine
    Jahrespraemie und keine halbjaehrliche.
    """
    gruppen: list[list[tuple[date, int]]] = [[fenster[0]]]
    for monat, cents in fenster[1:]:
        if _monatsabstand(gruppen[-1][-1][0], monat) <= 1:
            gruppen[-1].append((monat, cents))
        else:
            gruppen.append([(monat, cents)])
    return gruppen


def _takt(bloecke: list[list[tuple[date, int]]]) -> int:
    """WELCHER TAKT.

    Ein Jahresposten war lange die einzige Antwort, und fuer die Grundsteuer
    ist sie falsch: die kommt vierteljaehrlich, und vier Quartale zu einem
    Jahresklumpen zusammenzuziehen laesst drei Monate leer stehen und den
    vierten um das Dreifache zu hoch.

    Auf einen Teiler des Jahres gerundet: ein Bescheid kommt zum Quartal, auch
    wenn eine Lastschrift einmal zwei Wochen spaeter gebucht wurde. Bei
    Gleichstand der kuerzere Takt -- zu frueh erwartet ist fuer die Senke der
    harmlosere Fehler.
    """
    if len(bloecke) <= 1:
        return 12
    abstaende = sorted(_monatsabstand(bloecke[i][0][0], bloecke[i + 1][0][0])
                       for i in range(len(bloecke) - 1))
    gemessen = abstaende[len(abstaende) // 2]
    return min((2, 3, 4, 6, 12), key=lambda t: (abs(t - gemessen), t))


def jahresposten(kategorie: str, monate: list[str], betraege: list[int],
                 cfg: Einstellung, *, fix_lang: bool,
                 ende: date | None) -> Ergebnis | None:
    """JAEHRLICHE FIXKOSTEN FALLEN SONST GANZ HERAUS.

    Eine Jahrespraemie erscheint in einem Monat von neun und unterschreitet
    damit jede sinnvolle Mindestzahl. KFZ-Steuer, KFZ-Versicherung, Hausrat,
    PHV und Risiko-LV zusammen sind leicht 1.000 im Jahr echter Verpflichtung,
    von denen die Kontoprognose schlicht nichts wusste. Das Haushaltsmodell
    hatte das behoben, die Kontoprognose nie -- dieselbe Asymmetrie wie beim
    Kredit, der aus der Historie UND aus dem Tilgungsplan kam.

    NUR fuer Kategorien mit Fixkosten-Merkmal: eine Praemie kehrt wieder, weil
    ein Vertrag es sagt, waehrend ein Einzelkauf, der zufaellig zweimal
    vorkam, es nicht tut. Periodizitaet aus zwei Beobachtungen gewoehnlicher
    Ausgaben zu raten erfaende Verpflichtungen.
    """
    if kategorie not in cfg.is_fixed or not betraege:
        return None

    # SUMME JE BLOCK, nicht Median ueber die Buchungen. Zwei Zahlungen auf
    # einen Vertrag sind zusammen die Praemie; ihr Median ist keine von beiden
    # und die Jahreskosten von gar nichts. Eine Hausratpraemie von 600 in einer grossen
    # und einer kleinen Rate meldete der Median als einen Bruchteil davon.
    #
    # Auf die letzten zwoelf beobachteten Monate begrenzt, damit ein zweites
    # Jahr Auszuege die Praemie nicht verdoppelt.
    letzte = max(monate)
    grenze = add_months(date(int(letzte[:4]), int(letzte[5:7]), 1), -11)
    fenster = sorted(
        (date(int(monat[:4]), int(monat[5:7]), 1), cents)
        for cents, monat in zip(betraege, monate, strict=True)
        if date(int(monat[:4]), int(monat[5:7]), 1) >= grenze)
    if not fenster:
        return None

    bloecke = _bloecke(fenster)
    summen = sorted(sum(c for _, c in block) for block in bloecke)
    betrag = summen[len(summen) // 2]
    if not betrag:
        return None

    takt = _takt(bloecke)
    anker = bloecke[-1][-1][0]
    # Ein Takt, dessen naechster Termin im langen Fenster schon verstrichen
    # ist, ist beendet: ein Abo, das vor Monaten zuletzt kam, liefe
    # sonst alle zwei Monate weiter.
    if fix_lang and cfg.ende_monat and add_months(anker, takt) <= date(
            int(cfg.ende_monat[:4]), int(cfg.ende_monat[5:7]), 1):
        return None
    # Klumpig statt auf ein Zwoelftel geglaettet: die Senke ist das, was
    # die Dispowarnung liest, und eine 640er Hausratpraemie in einem Monat
    # ist eine andere Liquiditaetstatsache als 53 im Monat, die nie
    # stattfinden.
    return Ergebnis(
        betrag,
        _herkunft_jahresposten(kategorie, bloecke, betrag, takt,
                               add_months(anker, takt), cfg.rate, ende),
        every_months=takt, starts=add_months(anker, takt))


def median(kategorie: str, monate: list[str], betraege: list[int],
           cfg: Einstellung, *, fix_lang: bool,
           ende: date | None) -> Ergebnis | None:
    """Der Median der beobachteten Monate, der Normalfall.

    Bei gerader Anzahl das obere mittlere Element der Sortierung, nicht der
    Mittelwert der beiden: ein Betrag, der wirklich gebucht wurde.
    """
    verlauf = sorted(zip(monate, betraege, strict=True))
    sortiert = sorted(betraege)
    mitte = sortiert[len(sortiert) // 2]
    if mitte == 0:
        return None
    return Ergebnis(mitte, _herkunft_median(
        kategorie, verlauf, mitte,
        (cfg.since_fixkosten or cfg.since) if fix_lang else cfg.since,
        cfg.min_occurrences, cfg.rate, ende))


def wahl(kategorie: str, monate: list[str], betraege: list[int],
         cfg: Einstellung, ende: date | None, regeln: Regeln) -> Ergebnis | None:
    """Welcher Weg fuer diese Kategorie gilt -- nach der Tabelle der Vorschau."""
    regel = regeln[art_der_kategorie(kategorie, betraege, cfg.is_fixed)]
    if regel.verfahren == "summe":
        if regel.fenster == "juengst":
            return juengst(kategorie, monate, betraege, cfg)
        return summe(kategorie, betraege, cfg)
    fix_lang = False
    if regel.fenster == "lang" and cfg.since_fixkosten:
        kurz, fix_lang, fertig = langes_fenster(kategorie, monate, betraege, cfg)
        if fertig is not None:
            return fertig
        if not kurz:
            return None
        monate = [m for m, _ in kurz]
        betraege = [c for _, c in kurz]

    # Ohne Monate im Fenster gibt es nichts, wodurch ein Schnitt zu teilen waere.
    if regel.verfahren == "schnitt" and cfg.fenster_monate:
        return schnitt(kategorie, monate, betraege, cfg)
    if len(betraege) < cfg.min_occurrences or fix_lang:
        if regel.selten == "jahresposten":
            return jahresposten(kategorie, monate, betraege, cfg,
                                fix_lang=fix_lang, ende=ende)
        return None
    return median(kategorie, monate, betraege, cfg, fix_lang=fix_lang, ende=ende)


def _gemessen(kategorie: str, cents: int, herleitung: str) -> Posten:
    """Der Rechenweg einer aus Monatssummen gemessenen Kategorie."""
    return Posten(label=kategorie, cents=cents, quelle="gemessen",
                  herleitung=herleitung, verweis=kategorie)


def _herkunft_median(kategorie: str, verlauf: list[tuple[str, int]], mitte: int,
                     since: str, mindestens: int, rate: float,
                     ende: date | None) -> Posten:
    """Wie ein Median entstand -- mit den Monatswerten, aus denen er stammt."""
    werte = ", ".join(f"{_mm(m)} {eur_genau(c)}" for m, c in verlauf)
    text = (f"Median {eur_genau(mitte)} aus {len(verlauf)} Monaten mit Buchungen "
            f"(Fenster ab {_mm(since)}, mindestens {mindestens}): {werte}")
    if rate:
        text += f"; steigt jährlich um {prozent(rate)}"
    if ende:
        text += f"; endet {ende.month:02d}/{ende.year}"
    return _gemessen(kategorie, mitte, text)


def _herkunft_jahresposten(kategorie: str, bloecke, betrag: int, takt: int,
                           naechster: date, rate: float,
                           ende: date | None) -> Posten:
    """Wie ein seltener Fixkostenposten zu Betrag und Takt kam."""
    zahlungen = ", ".join(
        f"{b[0][0].month:02d}/{b[0][0].year} {eur_genau(sum(c for _, c in b))}"
        for b in bloecke)
    text = (f"Fixkosten unter der Mindestzahl: {len(bloecke)} Zahlungen in zwölf "
            f"Monaten ({zahlungen}), Median {eur_genau(betrag)} alle {takt} Monate, "
            f"nächste {naechster.month:02d}/{naechster.year}")
    if rate:
        text += f"; steigt jährlich um {prozent(rate)}"
    if ende:
        text += f"; endet {ende.month:02d}/{ende.year}"
    return _gemessen(kategorie, betrag, text)

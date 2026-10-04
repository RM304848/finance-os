"""Monthly cash-flow projection with intra-month liquidity.

The month-end balance is the wrong number to steer by. Costs land at the start
of the month and salary at the end, so the lowest point inside a month sits
well below where it closes. A projection that only reports month-end can show
a comfortable year while you are repeatedly in the Dispokredit.

This reproduces the sequence the Haushaltsbuch already modelled by hand:

    vor Gehalt  ->  minus all costs  ->  nach Kosten  ->  plus income  ->  nach Gehalt
                                         ^^^^^^^^^^^
                                         the trough that matters

`nach Gehalt` carries into the next month as `vor Gehalt`. The Dispo warning
fires on the trough, never on the closing balance.

Assuming every cost precedes every receipt is deliberately pessimistic. It is
the right bias for a liquidity guard: being warned about a trough that does
not materialise costs nothing, while missing one costs Dispo interest.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from finctl.forecast import messung, verfahren
from finctl.forecast.messung import Monatssumme
from finctl.forecast.verfahren import add_months
from finctl.realestate.loan import Schedule

# Days used when an item carries none. Pessimistic by design: costs assumed
# at the start of the month, receipts at the end.
UNDATED_COST_DAY, UNDATED_INCOME_DAY = 1, 28


@dataclass(slots=True)
class RecurringItem:
    label: str
    account_id: str
    amount_cents: int              # signed: income positive, cost negative
    category: str | None = None
    # Which object produced it, where one did. Carried so a FIRE calculation can
    # exclude a leasehold's income without excluding rent as a whole.
    property_id: str | None = None
    starts: date | None = None
    ends: date | None = None
    every_months: int = 1
    #: Jaehrliche Steigerung, als Anteil. Null heisst flach.
    #:
    #: Ueber zwoelf Monate ist eine flache Fortschreibung vertretbar. Ueber
    #: sechzig nicht: die Stromrechnung von 2031 ist nicht die von heute, und
    #: eine Prognose, die das behauptet, sieht in Monat 50 praezise aus und
    #: liegt systematisch zu niedrig.
    escalation_pa: float = 0.0
    #: Der Monat, ab dem gerechnet statt gemessen wird. Nur zur Anzeige --
    #: `/konten` markiert damit, wo die Zahlen aufhoeren, aus Auszuegen zu
    #: stammen.
    measured_until: date | None = None
    #: Woher der Betrag kommt: {"quelle", "herleitung", "verweis"}. Die
    #: Quellen sind derselbe feste Satz wie in herkunft.QUELLEN.
    herkunft: dict | None = None

    def amount_in(self, month: date, anchor: date) -> int:
        """Der Betrag in diesem Monat, mit der Steigerung seit `anchor`.

        Jaehrlich gestuft statt monatlich verzinst: ein Abo steigt zum
        Vertragsjahr, nicht kontinuierlich, und eine glatte Kurve wuerde eine
        Genauigkeit vortaeuschen, die die Sache nicht hat.
        """
        if not self.escalation_pa:
            return self.amount_cents
        jahre = (month.year - anchor.year) + (month.month - anchor.month) / 12.0
        if jahre <= 0:
            return self.amount_cents
        return int(round(self.amount_cents * (1.0 + self.escalation_pa) ** int(jahre)))

    def due_in(self, month: date) -> bool:
        if self.starts and month < self.starts.replace(day=1):
            return False
        if self.ends and month > self.ends.replace(day=1):
            return False
        if self.every_months == 1:
            return True
        anchor = (self.starts or month).replace(day=1)
        delta = (month.year - anchor.year) * 12 + (month.month - anchor.month)
        return delta >= 0 and delta % self.every_months == 0


def planned_amount_cents(item: dict) -> int:
    """The euro amount of a planned item, converting where it is not in euro.

    A foreign purchase is contracted in its own currency. Writing a euro
    estimate into planned.yaml hides that: the figure sitting there was
    60.000 against an obligation of 900.000.000 in the foreign currency, which
    implies 15.000 per euro -- a rate that does not exist. It was an
    independent guess dressed as an amount.

    Recording the foreign amount and the rate separately keeps the exposure
    visible and makes re-pricing one number rather than arithmetic done by
    hand. At 18.000 the same obligation is 50.000, at 20.000 it is 45.000 --
    a 5.000 swing on a single payment, in a plan whose headroom in that month
    may well be smaller than that.
    """
    if item.get("amount_foreign") is not None:
        rate = item.get("fx_rate")
        if not rate:
            raise ValueError(
                f"planned item {item.get('label')!r} is in "
                f"{item.get('currency', '?')} but declares no fx_rate")
        return int(round(float(item["amount_foreign"]) / float(rate) * 100))
    return int(item["amount_cents"])


def funding_legs(item: dict) -> list[dict]:
    """The internal transfer that pays for a planned item.

    A large payment is booked against the account it leaves from, but the money
    is not sitting there -- it gets moved over from savings a few days earlier.
    Modelling only the outflow makes the paying account's forecast permanently
    alarming: the giro account projected to -60.000 for the instalments of a
    purchase, which is not what will happen and is exactly the warning that
    teaches you to ignore warnings.

    Declared once on the payment, as `funded_from` and `funded_on`, so the
    amount cannot drift between the payment and the transfer that covers it.
    Returns both legs -- out of savings, into the paying account -- and nothing
    at all when no funding is declared.

    Household-level forecasts must NOT expand these: a transfer between your
    own accounts nets to zero there, and adding both legs would only add noise.
    """
    funding = item.get("funding") or []
    if not funding:
        return []

    default_when = str(item.get("date") or item.get("month") or "")
    label = f"Deckung: {item.get('label', 'geplante Zahlung')}"
    legs: list[dict] = []
    for part in funding:
        # `when`, deliberately not `on`: YAML 1.1 reads a bare `on` as the
        # boolean True, so `on: 2026-10-07` produces the key True and the date
        # is silently unreachable. That cost an afternoon -- every transfer
        # quietly fell back to the payment date and the trough stayed wrong.
        when = str(part.get("when") or default_when)
        amount = abs(int(part["amount_cents"]))
        if not when or not amount:
            continue
        legs.append({"account": part["from"], "when": when,
                     "amount_cents": -amount, "label": label})
        legs.append({"account": item.get("account"), "when": when,
                     "amount_cents": amount, "label": label})
    return legs


@dataclass(slots=True)
class OneOff:
    """A dated obligation or receipt the forecast cannot infer.

    `day` places it inside the month so the trough reflects real sequence. A
    65.000 payment on the 15th funded by a transfer on the 1st never dips; the
    same two amounts with no days look like a 65.000 hole.

    `reduces_cost` ist fuer den einen Fall, in dem das Vorzeichen die falsche
    Auskunft gibt: ein WEGFALL ist positiv, weil Geld aufhoert zu fliessen --
    aber er ist keine Einnahme, sondern eine negative Ausgabe. Nach Vorzeichen
    einsortiert landete er bei den Einnahmen, und die kommen per Konvention
    NACH den Kosten. Der Monatstiefpunkt blieb dadurch unveraendert, obwohl
    genau er sich verbessert: faellt der Sprit weg, wird er trotzdem noch als
    bezahlt dargestellt. Das ist die Zahl, fuer die die Trough-Mechanik
    ueberhaupt existiert.
    """

    label: str
    account_id: str
    month: date
    amount_cents: int
    day: int | None = None          # None -> sequenced pessimistically
    #: Positiv, aber eine Kostenminderung -- siehe Klassendoku.
    reduces_cost: bool = False
    #: Die Kategorie der Planzeile. Laeuft ein undatierter Posten gegen eine
    #: fortgeschriebene Position derselben Kategorie, steht er neben ihr --
    #: siehe `_korrektur_tage`.
    category: str | None = None
    #: Woher der Betrag kommt, wie bei RecurringItem.
    herkunft: dict | None = None


@dataclass(slots=True)
class MonthRow:
    month: date
    opening_cents: int             # vor Gehalt
    costs_cents: int               # negative
    trough_cents: int              # nach Kosten
    income_cents: int              # positive
    closing_cents: int             # nach Gehalt
    breaches_dispo: bool
    # Was über dem Deckel lag und deshalb abgeräumt wird. Der Deckel ist kein
    # Zustand, den man beobachtet, sondern ein Auftrag: alles darüber gehört
    # aufs Tagesgeld, wo es Zinsen bringt.
    swept_cents: int = 0
    detail: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class Projection:
    account_id: str
    dispo_threshold_cents: int
    rows: list[MonthRow] = field(default_factory=list)

    @property
    def worst(self) -> MonthRow | None:
        return min(self.rows, key=lambda r: r.trough_cents) if self.rows else None

    @property
    def breaches(self) -> list[MonthRow]:
        return [r for r in self.rows if r.breaches_dispo]


def _nach_kategorie(zeilen: list[Monatssumme], is_fixed: set[str],
                    since: str) -> tuple[dict[str, list[int]],
                                         dict[str, list[str]], date | None]:
    """Die gemessenen Monate je Kategorie, und der letzte davon."""
    by_category: dict[str, list[int]] = {}
    months_seen: dict[str, list[str]] = {}
    letzter_monat: date | None = None
    for zeile in zeilen:
        by_category.setdefault(zeile.kategorie, []).append(zeile.cents)
        months_seen.setdefault(zeile.kategorie, []).append(zeile.monat)
        # Das lange Fenster gilt nur fuer Fixkosten und zaehlt nicht fuer
        # den letzten gemessenen Monat der uebrigen.
        if zeile.kategorie not in is_fixed and zeile.monat < since[:7]:
            by_category[zeile.kategorie].pop()
            months_seen[zeile.kategorie].pop()
            if not by_category[zeile.kategorie]:
                del by_category[zeile.kategorie], months_seen[zeile.kategorie]
            continue
        monat = date(int(zeile.monat[:4]), int(zeile.monat[5:7]), 1)
        letzter_monat = monat if letzter_monat is None else max(letzter_monat, monat)
    return by_category, months_seen, letzter_monat


def _steigerung(escalation_pa: float | None) -> float:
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


def derive_recurring(
    conn: sqlite3.Connection,
    account_id: str,
    *,
    since: str = "2026-01-01",
    min_occurrences: int = 5,
    exclude: set[str] | None = None,
    include_transfers: bool = False,
    durchlaufend: set[str] | None = None,
    escalation_pa: float | None = None,
    ends: dict[str, date] | None = None,
    ohne: list[dict] | None = None,
    until: str | None = None,
    variabel_als_schnitt: bool = False,
    since_fixkosten: str | None = None,
) -> list[RecurringItem]:
    """Build a recurring baseline from what actually happened.

    Uses the MEDIAN of observed months per category rather than the mean, so a
    single unusual month does not set the run rate.

    Abgeleitete Positionen bekommen eine STEIGERUNG und, wo eines bekannt ist,
    ein ENDE. Beides ist ueber zwoelf Monate entbehrlich und ueber sechzig
    nicht: ein flach fortgeschriebener Median zeigt ab Monat 13 etwas, das
    plausibel aussieht und nicht stimmt -- ein Handyvertrag, der 2028
    auslaeuft, bucht sonst bis 2031 weiter, und die Stromrechnung von 2031 ist
    die von heute.

    Vertraglich bekannte Positionen sind davon nicht betroffen: Kreditplaene
    und Szenariozeilen tragen ihre Enddaten ohnehin.

    `include_transfers` is the difference between the two questions this gets
    asked. At HOUSEHOLD level a transfer is not income and not a cost -- a euro
    moved from the giro account to savings appears on both sides and counting it would
    inflate income and spending equally. At ACCOUNT level the same euro is
    entirely real: an account that receives 100 every month and spends about
    70 projected deep into the red within months once the inflow was dropped, on an account that is
    in fact stable. That is the budget model the owner ran in the spreadsheet
    -- a fixed allocation in, observed spending out -- and it only works if the
    allocation is allowed to count.

    `variabel_als_schnitt` rechnet Kosten OHNE fixkosten-Flag als Schnitt
    ueber alle Monate des Fensters, Monate ohne Buchung als null -- auch wenn
    sie seltener als `min_occurrences` vorkamen. Der Median aus den Monaten
    MIT Buchung liess Kleidung, Geschenke und Events ganz fallen und nahm bei
    gerader Anzahl den kleineren Wert; der Treffer-Check zeigte die
    Konsumprognose dadurch Monat fuer Monat um rund 1.000 zu niedrig. Fixkosten
    bleiben beim Median bzw. Jahresposten, Einnahmen brauchen weiter die
    Mindestzahl -- eine seltene Gutschrift ist kein Einkommen, auf das eine
    Dispo-Warnung bauen darf.

    `since_fixkosten` gibt Kategorien MIT fixkosten-Flag ein eigenes, laengeres
    Fenster. Mit einem Fenster fuer alles sah die Jahrespostenregel nur sechs
    Monate: KFZ-Versicherung und Haftpflicht, gebucht im Januar, lagen im
    September ausserhalb und fehlten Anfang 2027 in der Prognose -- rund 860
    im Jahr. Variable Kosten und Einnahmen bleiben beim kurzen Fenster, damit
    ein beendetes Muster schnell herausfaellt.

    `until` schneidet das Fenster hinten ab (einschliesslich). Der
    Treffer-Check rechnet damit eine Prognose nach, wie sie am Monatsende
    davor ausgesehen haette -- ohne eine Buchung aus dem Monat, den sie
    vorhersagen soll.
    """
    # EINE UMBUCHUNG AUF EIN DURCHLAUFENDES KONTO IST EINE AUSGABE.
    #
    # Sonst ist sie es nicht: ein Euro vom Girokonto aufs Tagesgeld ist auf beiden
    # Seiten real und auf keiner ein Verbrauch. Geld auf PayPal dagegen ist
    # weg -- das Konto haelt nichts, es reicht im selben Moment weiter. Die
    # Karte zu belasten, um eine PayPal-Zahlung zu decken, aus dem Budget
    # herauszurechnen, machte die Ausgabe unsichtbar, obwohl sie stattfand.
    # Die Regel "art" der Messung tut das; hier steht nur, fuer wen sie gilt.
    #
    # WAS ERKLAERT IST, WIRD NICHT GEMESSEN. Ein Posten, dessen Termin in
    # `config/abos.yaml` steht, ersetzt seine Spur im Ledger, statt neben ihr
    # zu stehen -- sonst zaehlt derselbe Betrag zweimal. Genau diese Buchungen
    # und keine anderen: bei einem Haendler stehen Einkauf und Abo unter
    # demselben Namen, und nur die zugeordnete Buchung gehoert zum Abo.
    hashes = frozenset(h for regel in (ohne or [])
                       for h in regel.get("dedup_hashes") or ())
    zeilen = messung.monatssummen(
        conn, von=min(since, since_fixkosten or since), bis=until or None,
        konten=frozenset({account_id}),
        ausschluss=messung.Ausschluss(
            umbuchung="art", umbuchungen_zaehlen=include_transfers,
            durchlaufend=frozenset(durchlaufend or ()),
            ohne_kategorie=False, hashes=hashes))

    # Welche Kategorien vertraglich wiederkehren. Entscheidet, ob eine
    # Position mit zwei Buchungen eine Jahreszahlung ist oder ein Zufall --
    # und welches Fenster fuer sie gilt.
    is_fixed = {r[0] for r in conn.execute(
        "SELECT id FROM mgmt_categories WHERE fixkosten = 1")}

    by_category, months_seen, letzter_monat = _nach_kategorie(zeilen, is_fixed, since)

    cfg = verfahren.Einstellung(
        rate=_steigerung(escalation_pa),
        min_occurrences=min_occurrences,
        since=since,
        since_fixkosten=since_fixkosten,
        ende_monat=(until[:7] if until else
                    (f"{letzter_monat.year}-{letzter_monat.month:02d}"
                     if letzter_monat else "")),
        fenster_monate=_fenstermonate(conn, account_id, since, until, letzter_monat),
        is_fixed=is_fixed,
    )
    regeln = verfahren.kontoprognose_regeln(variabel_als_schnitt=variabel_als_schnitt)

    skip = exclude or set()
    items: list[RecurringItem] = []
    for category, values in by_category.items():
        if category in skip:
            continue
        ende = (ends or {}).get(category)
        erg = verfahren.wahl(category, months_seen[category], values, cfg, ende, regeln)
        if erg is not None:
            items.append(RecurringItem(
                label=category, account_id=account_id, amount_cents=erg.cents,
                category=category, escalation_pa=cfg.rate, ends=ende,
                measured_until=letzter_monat, herkunft=erg.herkunft,
                starts=erg.starts, every_months=erg.every_months))
    return items


def _fenstermonate(conn, account_id: str, since: str, until: str | None,
                   letzter: date | None) -> int:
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


def _korrektur_tage(recurring: list[RecurringItem]) -> dict[tuple[str, bool], int]:
    """Wo eine undatierte Korrektur im Monat steht: neben der Position, die sie korrigiert.

    Schluessel ist (Kategorie, Korrektur positiv?). Eine Planzeile mit
    entgegengesetztem Vorzeichen in derselben Kategorie nimmt einen Teil der
    fortgeschriebenen Position zurueck. Nach Vorzeichen einsortiert stand sie
    am falschen Ende des Monats: "keine Zinsen" (negativ) am 1., die Zinsen
    selbst am 28. Am Monatsende hoben sich beide auf, aber der Tiefpunkt sah
    die Korrektur ohne das, was sie aufhebt, und lag Monat fuer Monat um
    ihren Betrag zu tief.

    Gleiches Vorzeichen ist keine Korrektur, sondern mehr vom Selben, und
    bleibt bei der pessimistischen Reihenfolge.
    """
    tage: dict[tuple[str, bool], int] = {}
    for item in recurring:
        if item.category and item.amount_cents:
            kosten = item.amount_cents < 0
            tage[(item.category, kosten)] = (UNDATED_COST_DAY if kosten
                                             else UNDATED_INCOME_DAY)
    return tage


def _platz(event: OneOff, korrektur_tage: dict[tuple[str, bool], int]) -> tuple[int, bool]:
    """Tag im Monat und ob der Posten vor den Kosten dieses Tages steht."""
    positiv = event.amount_cents > 0
    if event.day is not None:
        # EIN DATIERTER EINGANG STEHT VOR DEN KOSTEN SEINES TAGES.
        # Die Auffuellung am 1. existiert, damit die Kosten vom 1.
        # gedeckt sind. Nach ihnen einsortiert, bildete sich der
        # Tiefpunkt vor dem Geld: ein Konto fiel trotz Auffuellung
        # ins Minus, und die Warnung blieb stehen, obwohl die Regel sie
        # beheben sollte. Undatierte Eingaenge bleiben am 28.
        return event.day, positiv
    gegen = korrektur_tage.get((getattr(event, "category", None), positiv))
    if gegen is not None:
        # Eine Korrektur steht neben dem, was sie korrigiert. Die Minderung
        # einer Ausgabe kommt vor ihr, die Minderung einer Einnahme nach ihr
        # -- die Einnahme wurde frueher eingereiht.
        return gegen, positiv
    kosten = event.amount_cents < 0 or getattr(event, "reduces_cost", False)
    return (UNDATED_COST_DAY if kosten else UNDATED_INCOME_DAY), False


def project(
    *,
    account_id: str,
    opening_cents: int,
    start: date,
    months: int,
    recurring: list[RecurringItem],
    one_offs: list[OneOff] | None = None,
    loan_schedules: list[Schedule] | None = None,
    dispo_threshold_cents: int = 0,
    income_overrides: dict[str, int] | None = None,
    sweep_above_cents: int | None = None,
) -> Projection:
    """Project forward, splitting each month into costs then income.

    `sweep_above_cents` models the operating account actually being emptied
    down to its ceiling each month. Without it the projection shows 40.000
    piling up on an account that pays no interest -- a number that is only
    true if you decide not to act on it, and the whole point of the ceiling
    is that you do.
    """
    projection = Projection(account_id=account_id,
                            dispo_threshold_cents=dispo_threshold_cents)
    balance = opening_cents
    events = one_offs or []
    overrides = income_overrides or {}
    korrektur_tage = _korrektur_tage(recurring)

    for offset in range(months):
        month = add_months(start.replace(day=1), offset)
        detail: dict[str, int] = {}
        # (Tag, Rang innerhalb des Tages, Betrag). Der Rang existiert fuer
        # genau einen Fall: ein WEGFALL ist die Abwesenheit einer Zahlung,
        # nicht eine spaeter eintreffende Gutschrift. Er muss deshalb VOR den
        # Kosten desselben Tages stehen, sonst wird der Tiefpunkt gebildet,
        # bevor die Entlastung ankommt -- und faellt der Sprit weg, zeigt die
        # Prognose den Tiefpunkt weiter so, als wuerde er bezahlt.
        sequence: list[tuple[int, int, int]] = []
        costs = income = 0

        def add(day: int, amount: int, label: str,
                cost_side: bool = False, zuerst: bool = False,
                # An den Monat gebunden, in dem die Funktion entsteht.
                detail: dict = detail, sequence: list = sequence) -> None:
            nonlocal costs, income
            detail[label] = detail.get(label, 0) + amount
            sequence.append((day, 0 if cost_side or zuerst else 1, amount))
            # `cost_side` gewinnt ueber das Vorzeichen: ein Wegfall ist positiv
            # und gehoert trotzdem zu den Kosten, sonst verbessert er den
            # Monatstiefpunkt nicht.
            if amount < 0 or cost_side:
                costs += amount
            else:
                income += amount

        for item in recurring:
            if not item.due_in(month):
                continue
            # Ein Override ist eine gesetzte Zahl und wird NICHT gesteigert:
            # wer den Gehaltsfloor auf 4.500 setzt, meint 4.500 und nicht
            # 4.500 mit Tariferhoehung.
            amount = overrides.get(item.label)
            if amount is None:
                amount = item.amount_in(month, start)
            add(UNDATED_COST_DAY if amount < 0 else UNDATED_INCOME_DAY,
                amount, item.label)

        for schedule in loan_schedules or []:
            for payment in schedule.payments:
                if payment.month.year == month.year and payment.month.month == month.month:
                    add(payment.month.day, -payment.payment_cents,
                        f"loan:{schedule.loan_id}")

        for event in events:
            if event.account_id != account_id:
                continue
            if event.month.year == month.year and event.month.month == month.month:
                day, zuerst = _platz(event, korrektur_tage)
                add(day, event.amount_cents, event.label,
                    cost_side=getattr(event, "reduces_cost", False),
                    zuerst=zuerst)

        # The trough is the running minimum through the month in date order --
        # not simply "balance after every cost". Ordering is what distinguishes
        # a funded payment from an overdraft.
        running = balance
        trough = balance
        for _, _, amount in sorted(sequence, key=lambda t: (t[0], t[1])):
            running += amount
            trough = min(trough, running)
        closing = running
        swept = 0
        if sweep_above_cents is not None and closing > sweep_above_cents:
            swept = closing - sweep_above_cents
            closing = sweep_above_cents
        projection.rows.append(
            MonthRow(
                month=month,
                opening_cents=balance,
                costs_cents=costs,
                trough_cents=trough,
                income_cents=income,
                closing_cents=closing,
                breaches_dispo=trough < dispo_threshold_cents,
                swept_cents=swept,
                detail=detail,
            )
        )
        balance = closing

    return projection

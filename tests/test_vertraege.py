"""Verträge zählen in beiden Modellen über ihre Tatsachen (Schritt 5b, E.2d).

Vorrat, Kündigung, Pause durch eine Wegfall-Zeile und offene Rückzahlungen der Mitzahler
gelten in der Jahresrechnung wie im Monatsmodell. Alles hier ist erfunden und rund.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from finctl import abos
from finctl.forecast import jahre as jm
from finctl.forecast import szenarien as sz
from finctl.forecast import vertraege as vt

MITTE = 2026.0
RATE = 0.0


def _abo(**extra):
    basis = {"id": "x", "name": "X", "kategorie": "abo/office", "konto": "a",
             "betrag_cents": -1_000, "takt": 1, "faellig": "2027-01-15"}
    basis.update(extra)
    return abos.normalisieren(basis)


def _jahr(vertrag: jm.Vertrag, jahr: int, nach: int = 0) -> int:
    posten = jm._vertragsposten((vertrag,), jahr, nach, MITTE, RATE)
    return sum(p.cents for liste in posten.values() for p in liste)


def _monatsmodell(a: dict, pausen, jahr: int) -> int:
    return sum(t["betrag_cents"] for t in abos.posten(
        [a], a["konto"], ab=date(jahr, 1, 1), bis=date(jahr, 12, 31), pausen={a["id"]: pausen}))


def test_a_prepaid_stock_costs_nothing_in_the_year_calculation_either():
    a = _abo(vorrat_bis="2027-07-15")
    v = jm.Vertrag(abo=a, block="fixkosten")
    assert _jahr(v, 2027) == -1_000 * 6        # Juli bis Dezember
    assert _jahr(v, 2028) == -1_000 * 12


def test_after_the_cancellation_nothing_is_due_in_either_model():
    a = _abo(gekuendigt_zum="2027-03-31")
    v = jm.Vertrag(abo=a, block="fixkosten")
    assert _jahr(v, 2027) == -1_000 * 3 == _monatsmodell(a, (), 2027)
    assert _jahr(v, 2028) == 0


def test_the_base_year_counts_only_the_months_still_to_come():
    v = jm.Vertrag(abo=_abo(), block="fixkosten")
    assert _jahr(v, 2027, nach=9) == -1_000 * 3


def test_a_pause_and_a_cancellation_together_take_every_due_date_out_once():
    pause = ((date(2027, 2, 1), date(2027, 3, 1)),)
    a = _abo(gekuendigt_zum="2027-06-30")
    v = jm.Vertrag(abo=a, block="fixkosten", pausen=pause)
    # Januar, April, Mai, Juni: vier Termine, ohne Februar und Maerz
    assert _jahr(v, 2027) == -1_000 * 4 == _monatsmodell(a, pause, 2027)


def test_a_pause_without_an_end_runs_on():
    a = _abo()
    pause = ((date(2027, 5, 1), None),)
    v = jm.Vertrag(abo=a, block="fixkosten", pausen=pause)
    assert _jahr(v, 2027) == -1_000 * 4
    assert _jahr(v, 2030) == 0


def test_what_the_partners_still_owe_comes_in_its_month():
    v = jm.Vertrag(abo=_abo(takt=12, faellig="2027-04-15"), block="fixkosten",
                   rueckzahlungen=((date(2027, 9, 1), 600), (date(2028, 4, 1), 300)))
    assert _jahr(v, 2027) == -1_000 + 600
    assert _jahr(v, 2028) == -1_000 + 300
    assert _jahr(v, 2027, nach=9) == 0         # April und September sind schon vorbei


def test_an_annual_contract_grows_at_its_due_date_like_in_the_account_model():
    a = _abo(takt=12, faellig="2027-12-15", betrag_cents=-10_000)
    wert = vt.vertragsbetrag(a, date(2027, 12, 15), mitte=MITTE, rate=0.02, police=())
    posten = jm._vertragsposten((jm.Vertrag(abo=a, block="fixkosten"),), 2027, 0, MITTE, 0.02)
    assert sum(p.cents for p in posten["fixkosten"]) == wert < -10_000


def test_a_police_contribution_stays_flat():
    a = _abo(id="police", betrag_cents=-10_000)
    assert vt.vertragsbetrag(a, date(2030, 1, 15), mitte=MITTE, rate=0.02,
                             police={"police"}) == -10_000


# ------------------------------------------------------------ Wegfall-Zeilen und Mitzahler

def _db(*buchungen):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE transactions (id INTEGER PRIMARY KEY, account_id TEXT,
            booking_date TEXT, amount_cents INTEGER, counterparty TEXT,
            counterparty_norm TEXT, raw_text TEXT, dedup_hash TEXT);
        CREATE TABLE splits (transaction_id INTEGER, seq INTEGER DEFAULT 0,
            mgmt_category_id TEXT, amount_cents INTEGER);
    """)
    for n, (wann, cents, name, kat, h) in enumerate(buchungen, start=1):
        norm = "".join(ch for ch in name.lower() if ch.isalnum())
        conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)",
                     (n, "a", wann, cents, name, norm, f"Zahlung {name}", h))
        conn.execute("INSERT INTO splits VALUES (?,0,?,?)", (n, kat, cents))
    return conn


def _klammer(*zeilen):
    return [sz.Scenario(id="k", name="K", active=True, lines=list(zeilen))]


def test_a_removal_line_on_the_series_of_a_contract_pauses_it():
    conn = _db(("2026-11-15", -1_000, "Dienst", "abo/office", "v1"))
    a = _abo(buchungen=["v1"])
    zeile = sz.Line(label="Dienst entfaellt", amount_cents=0, kind="wegfall",
                    start=date(2027, 4, 1), buchungen=["v1"])
    assert vt.pausen(conn, _klammer(zeile), [a]) == {"x": ((date(2027, 4, 1), None),)}


def test_a_line_that_only_moves_the_series_between_accounts_does_not_pause():
    conn = _db(("2026-11-15", -1_000, "Dienst", "abo/office", "v1"))
    a = _abo(buchungen=["v1"])
    zeile = sz.Line(label="zieht um", amount_cents=0, kind="wegfall",
                    start=date(2027, 4, 1), buchungen=["v1"], nur_kontoprognose=True)
    assert vt.pausen(conn, _klammer(zeile), [a]) == {}


def test_the_payments_of_the_partners_leave_the_measurement_with_the_contract():
    conn = _db(("2026-11-15", -1_000, "Dienst", "abo/office", "v1"),
               ("2026-11-20", 500, "Mitzahler Eins", "abo/office", "m1"),
               ("2026-12-20", 500, "Mitzahler Eins", "abo/office", "m2"))
    a = _abo(buchungen=["v1"], geteilt={"zeitraeume": [
        {"von": "2026-11", "bis": "2026-11", "einsammeln": "2026-11", "personen": [
            {"name": "Mitzahler Eins", "anteil_cents": 500, "zahlungen": ["m1"]}]}]})
    ausgenommen = vt.aus_der_messung(conn, [a])
    assert "v1" in ausgenommen and "m1" in ausgenommen
    assert "m2" not in ausgenommen            # kein Teil des Zeitraums: bleibt gemessen


def test_a_contract_on_a_pass_through_account_counts_on_the_covering_account():
    a = _abo(konto="pp")
    gedeckt = abos.posten([a], {"a", "pp"}, ab=date(2027, 1, 1), bis=date(2027, 3, 31))
    assert [t["faellig"].month for t in gedeckt] == [1, 2, 3]
    assert abos.posten([a], "a", ab=date(2027, 1, 1), bis=date(2027, 3, 31)) == []

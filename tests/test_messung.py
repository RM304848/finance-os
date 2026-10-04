"""Die eine Messung: je Feld des Ausschlusses ein Fall, der genau eine Buchung
hinein- oder herausnimmt. Ein Hauptbuch im Speicher, alles erfunden."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from finctl.forecast.messung import Ausschluss, Monatssumme, monatssummen, summiere


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE mgmt_categories (id TEXT PRIMARY KEY, kind TEXT,
                                      fixkosten INTEGER DEFAULT 0);
        CREATE TABLE transactions (id INTEGER PRIMARY KEY, account_id TEXT,
                                   booking_date TEXT, dedup_hash TEXT NOT NULL);
        CREATE TABLE splits (transaction_id INTEGER, mgmt_category_id TEXT,
                             amount_cents INTEGER, transfer_account_id TEXT,
                             property_id TEXT);
        INSERT INTO mgmt_categories VALUES
            ('einkommen/gehalt', 'income', 0),
            ('konsum/essen', 'expense', 0),
            ('transfer/eigenkonto', 'transfer', 0),
            ('konsum/umschichtung', 'transfer', 0);
    """)
    yield c
    c.close()


def _buche(c, tag, konto, kategorie, cents, *, hash_=None, ziel=None):
    n = c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] + 1
    c.execute("INSERT INTO transactions VALUES (?, ?, ?, ?)",
              (n, konto, tag, hash_ or f"h{n}"))
    c.execute("INSERT INTO splits VALUES (?, ?, ?, ?, NULL)",
              (n, kategorie, cents, ziel))


def _summen(zeilen):
    return {(z.konto, z.kategorie, z.monat): z.cents for z in zeilen}


def test_sums_per_account_category_and_month_sorted(conn):
    _buche(conn, "2026-02-03", "b", "konsum/essen", -300)
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-20", "a", "konsum/essen", -50)
    _buche(conn, "2026-01-21", "a", "einkommen/gehalt", 5000)
    zeilen = monatssummen(conn, von="2026-01-01")
    assert zeilen == [
        Monatssumme("a", "einkommen/gehalt", None, "2026-01", 5000),
        Monatssumme("a", "konsum/essen", None, "2026-01", -150),
        Monatssumme("b", "konsum/essen", None, "2026-02", -300),
    ]


def test_von_and_bis_are_inclusive_and_bis_may_be_open(conn):
    for tag in ("2025-12-31", "2026-01-01", "2026-01-31", "2026-02-01"):
        _buche(conn, tag, "a", "konsum/essen", -100)
    assert _summen(monatssummen(conn, von=date(2026, 1, 1), bis=date(2026, 1, 31))) == {
        ("a", "konsum/essen", "2026-01"): -200}
    assert _summen(monatssummen(conn, von="2026-01-01")) == {
        ("a", "konsum/essen", "2026-01"): -200, ("a", "konsum/essen", "2026-02"): -100}


def test_konten_limits_the_accounts_and_none_takes_all(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-05", "b", "konsum/essen", -200)
    assert {z.konto for z in monatssummen(conn, von="2026-01-01")} == {"a", "b"}
    assert {z.konto for z in monatssummen(
        conn, von="2026-01-01", konten=frozenset({"b"}))} == {"b"}


def test_praefix_drops_by_category_prefix_not_by_kind(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-05", "a", "transfer/eigenkonto", -700)
    _buche(conn, "2026-01-05", "a", "konsum/umschichtung", -900)
    assert _summen(monatssummen(conn, von="2026-01-01")) == {
        ("a", "konsum/essen", "2026-01"): -100,
        ("a", "konsum/umschichtung", "2026-01"): -900}


def test_art_drops_by_kind_not_by_prefix(conn):
    """Eine Kategorie mit Art `transfer` ausserhalb von `transfer/` faellt hier
    heraus, eine mit dem Praefix und anderer Art nicht."""
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-05", "a", "transfer/eigenkonto", -700)
    _buche(conn, "2026-01-05", "a", "konsum/umschichtung", -900)
    conn.execute("UPDATE mgmt_categories SET kind = 'expense' "
                 "WHERE id = 'transfer/eigenkonto'")
    assert _summen(monatssummen(
        conn, von="2026-01-01", ausschluss=Ausschluss(umbuchung="art"))) == {
        ("a", "konsum/essen", "2026-01"): -100,
        ("a", "transfer/eigenkonto", "2026-01"): -700}


def test_beide_drops_by_prefix_and_by_kind(conn):
    """Die dritte Regel: Praefix UND Art. Eine Kategorie faellt heraus, wenn eine
    der beiden Regeln sie erkennt, und durchlaufende Konten aendern daran
    nichts."""
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-05", "a", "transfer/eigenkonto", -700, ziel="paypal")
    _buche(conn, "2026-01-05", "a", "konsum/umschichtung", -900)
    conn.execute("UPDATE mgmt_categories SET kind = 'expense' "
                 "WHERE id = 'transfer/eigenkonto'")
    beide = Ausschluss(umbuchung="beide", durchlaufend=frozenset({"paypal"}))
    assert _summen(monatssummen(conn, von="2026-01-01", ausschluss=beide)) == {
        ("a", "konsum/essen", "2026-01"): -100}


def test_umbuchungen_zaehlen_takes_the_transfers_back_in(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-05", "a", "transfer/eigenkonto", 400)
    art = Ausschluss(umbuchung="art")
    assert ("a", "transfer/eigenkonto", "2026-01") not in _summen(
        monatssummen(conn, von="2026-01-01", ausschluss=art))
    zaehlen = Ausschluss(umbuchung="art", umbuchungen_zaehlen=True)
    assert _summen(monatssummen(conn, von="2026-01-01", ausschluss=zaehlen))[
        ("a", "transfer/eigenkonto", "2026-01")] == 400


def test_durchlaufend_keeps_only_transfers_to_those_accounts(conn):
    _buche(conn, "2026-01-05", "a", "transfer/eigenkonto", -4000, ziel="paypal")
    _buche(conn, "2026-01-06", "a", "transfer/eigenkonto", -50000, ziel="sparbuch")
    ohne = Ausschluss(umbuchung="art")
    mit = Ausschluss(umbuchung="art", durchlaufend=frozenset({"paypal"}))
    assert monatssummen(conn, von="2026-01-01", ausschluss=ohne) == []
    assert _summen(monatssummen(conn, von="2026-01-01", ausschluss=mit)) == {
        ("a", "transfer/eigenkonto", "2026-01"): -4000}


def test_ohne_kategorie_decides_where_uncategorised_parts_go(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-06", "a", None, -250)
    assert _summen(monatssummen(conn, von="2026-01-01")) == {
        ("a", "", "2026-01"): -250, ("a", "konsum/essen", "2026-01"): -100}
    streng = Ausschluss(umbuchung="art", ohne_kategorie=False)
    assert _summen(monatssummen(conn, von="2026-01-01", ausschluss=streng)) == {
        ("a", "konsum/essen", "2026-01"): -100}


def test_hashes_take_single_bookings_out(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100, hash_="weg")
    _buche(conn, "2026-01-06", "a", "konsum/essen", -40, hash_="bleibt")
    ausschluss = Ausschluss(hashes=frozenset({"weg", "gibt-es-nicht"}))
    assert _summen(monatssummen(conn, von="2026-01-01", ausschluss=ausschluss)) == {
        ("a", "konsum/essen", "2026-01"): -40}


def test_je_block_adds_the_block_and_otherwise_it_stays_none(conn):
    _buche(conn, "2026-01-05", "a", "einkommen/gehalt", 5000)
    _buche(conn, "2026-01-06", "a", "konsum/essen", -100)
    assert {z.block for z in monatssummen(conn, von="2026-01-01")} == {None}
    blocks = {z.kategorie: z.block
              for z in monatssummen(conn, von="2026-01-01", je_block=True)}
    assert blocks == {"einkommen/gehalt": "gehalt", "konsum/essen": "konsum"}


def test_summiere_keeps_zero_sums(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -100)
    _buche(conn, "2026-01-06", "a", "konsum/essen", 100)
    zeilen = monatssummen(conn, von="2026-01-01")
    assert summiere(zeilen, lambda z: z.kategorie) == {"konsum/essen": 0}
    assert summiere(zeilen, lambda z: z.monat) == {"2026-01": 0}

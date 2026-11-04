"""Der Livestand steht nur da, wenn er etwas sagt, was der Auszug nicht sagt."""

import sqlite3
from datetime import date

from finctl.monatsabschluss import konten


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE accounts (id TEXT, display_name TEXT, ingest_mode TEXT);
        CREATE TABLE statements (account_id TEXT, period_end TEXT, status TEXT,
                                 reconcile_basis TEXT);
        CREATE TABLE balance_snapshots (account_id TEXT, as_of TEXT, balance_cents INTEGER);
        INSERT INTO accounts VALUES ('c24','C24','parsed'), ('dkb','DKB','parsed');
        INSERT INTO statements VALUES ('c24','2026-08-31','imported','booking'),
                                      ('dkb','2026-09-04','imported','booking');
    """)
    return conn


def test_a_live_balance_as_old_as_the_statement_is_not_shown():
    zeilen = konten(_db(), date(2026, 9, 14), "2026-09", [
        {"account_id": "c24", "cents": 6057, "as_of": "2026-08-31"}])
    assert next(p for p in zeilen if p.name == "C24").zusatz == ""


def test_a_newer_live_balance_is_shown_with_its_amount():
    zeilen = konten(_db(), date(2026, 9, 14), "2026-09", [
        {"account_id": "dkb", "cents": 1234567, "as_of": "2026-09-11"}])
    zusatz = next(p for p in zeilen if p.name == "DKB").zusatz
    assert zusatz.startswith("Livestand 2026-09-11")
    assert "12.345,67" in zusatz


def _mit_abgelehntem(period_end: str):
    conn = _db()
    conn.execute("UPDATE statements SET period_end = '2026-09-30' WHERE account_id = 'dkb'")
    conn.execute("INSERT INTO statements VALUES ('dkb', ?, 'rejected', 'value')", (period_end,))
    return next(p for p in konten(conn, date(2026, 10, 14), "2026-10", [])
                if p.name == "DKB")


def test_a_rejected_statement_leaves_the_account_open_and_says_so():
    zeile = _mit_abgelehntem("2026-10-31")
    assert not zeile.erledigt
    assert zeile.beleg == ""
    assert "Auszug bis 2026-10-31 abgelehnt" in zeile.hinweis
    assert zeile.stand == date(2026, 9, 30)


def test_a_rejected_statement_older_than_the_last_accepted_one_changes_nothing():
    zeile = _mit_abgelehntem("2026-08-31")
    assert zeile.erledigt
    assert zeile.beleg == "Auszug bis 2026-09-30"

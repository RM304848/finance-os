"""Die Fortschreibung: dieselbe Messung und dieselben Verfahren, nur Reihe,
Tabelle und Ausschluss wechseln. Ein Hauptbuch im Speicher, alles erfunden."""

from __future__ import annotations

import ast
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from finctl.forecast import fortschreibung as kern
from finctl.forecast import verfahren as vf
from finctl.forecast.fortschreibung import Vorschau, fortschreibung
from finctl.forecast.konten import vorschau_konto
from finctl.forecast.messung import Ausschluss


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE mgmt_categories (id TEXT PRIMARY KEY, kind TEXT,
                                      fixkosten INTEGER DEFAULT 0, einmalig INTEGER DEFAULT 0);
        CREATE TABLE transactions (id INTEGER PRIMARY KEY, account_id TEXT,
                                   booking_date TEXT, dedup_hash TEXT NOT NULL);
        CREATE TABLE splits (transaction_id INTEGER, mgmt_category_id TEXT,
                             amount_cents INTEGER, transfer_account_id TEXT,
                             property_id TEXT);
        INSERT INTO mgmt_categories (id, kind, fixkosten) VALUES
            ('einkommen/gehalt', 'income', 0),
            ('konsum/essen', 'expense', 0),
            ('konsum/kleidung', 'expense', 0),
            ('konsum/erstattung', 'income', 0),
            ('steuern/nachzahlung', 'expense', 0),
            ('versicherung/haftpflicht', 'expense', 1);
    """)
    yield c
    c.close()


def _buche(c, tag, konto, kategorie, cents):
    n = c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] + 1
    c.execute("INSERT INTO transactions VALUES (?, ?, ?, ?)", (n, konto, tag, f"h{n}"))
    c.execute("INSERT INTO splits VALUES (?, ?, ?, NULL, NULL)", (n, kategorie, cents))


def _haushalt(**anders) -> Vorschau:
    werte = dict(reihe="haushalt", regeln=vf.HOCHRECHNUNG, ausschluss=Ausschluss(),
                 je_block=False, since="2026-01-01", until="2026-07-31",
                 fenster_monate=7)
    werte.update(anders)
    return Vorschau(**werte)


def test_the_household_series_adds_the_accounts_before_it_rounds(conn):
    """Zwei Konten mit je 50 Cent: je Konto gerundet waeren es 2 x 86, auf der
    Haushaltssumme 171."""
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    _buche(conn, "2026-03-06", "b", "konsum/essen", -50)
    posten = fortschreibung(conn, _haushalt())
    assert [(p.konto, p.kategorie, p.block, p.ergebnis.cents) for p in posten] == [
        ("", "konsum/essen", None, -171)]
    assert vf.summe_aufs_jahr(-50, 7) * 2 == -172


def test_the_account_series_keeps_one_item_per_account(conn):
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    _buche(conn, "2026-03-06", "b", "konsum/essen", -70)
    posten = fortschreibung(conn, _haushalt(reihe="konto"))
    assert [(p.konto, p.ergebnis.cents) for p in posten] == [("a", -86), ("b", -120)]


def test_the_account_series_can_be_limited_to_one_account(conn):
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    _buche(conn, "2026-03-06", "b", "konsum/essen", -70)
    posten = fortschreibung(conn, _haushalt(reihe="konto"), konten=frozenset({"b"}))
    assert [p.konto for p in posten] == ["b"]


def test_the_block_belongs_to_the_key_when_asked_for(conn):
    _buche(conn, "2026-03-05", "a", "einkommen/gehalt", 5000)
    _buche(conn, "2026-03-06", "a", "konsum/essen", -100)
    posten = fortschreibung(conn, _haushalt(je_block=True))
    assert {p.kategorie: p.block for p in posten} == {
        "einkommen/gehalt": "gehalt", "konsum/essen": "konsum"}


def test_a_household_series_without_its_window_is_refused(conn):
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    with pytest.raises(ValueError, match="fenster_monate"):
        fortschreibung(conn, _haushalt(fenster_monate=None))


def test_categories_to_leave_out_fall_away_after_the_measurement(conn):
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    _buche(conn, "2026-03-06", "a", "konsum/kleidung", -70)
    posten = fortschreibung(conn, _haushalt(ausser=frozenset({"konsum/essen"})))
    assert [p.kategorie for p in posten] == ["konsum/kleidung"]


def test_the_end_of_a_category_rides_along(conn):
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    ende = date(2027, 3, 1)
    posten = fortschreibung(conn, _haushalt(enden={"konsum/essen": ende}))
    assert posten[0].ende == ende


def test_the_last_measured_month_is_the_last_one_with_a_booking(conn):
    _buche(conn, "2026-03-05", "a", "konsum/essen", -50)
    _buche(conn, "2026-05-06", "a", "konsum/kleidung", -70)
    posten = fortschreibung(conn, _haushalt(ausser=frozenset({"konsum/kleidung"})))
    assert posten[0].gemessen_bis == date(2026, 5, 1)


def test_only_fixkosten_see_the_long_window(conn):
    """Das lange Fenster gilt nur fuer Fixkosten: eine variable Kategorie vor
    `since` faellt weg und zaehlt auch nicht fuer den letzten Monat."""
    _buche(conn, "2025-11-05", "a", "konsum/essen", -50)
    _buche(conn, "2025-11-06", "a", "versicherung/haftpflicht", -70)
    _buche(conn, "2026-03-05", "a", "konsum/kleidung", -30)
    posten = fortschreibung(conn, _haushalt(since_fixkosten="2025-10-01"))
    assert [p.kategorie for p in posten] == ["konsum/kleidung", "versicherung/haftpflicht"]
    assert {p.gemessen_bis for p in posten} == {date(2026, 3, 1)}


def test_the_kontoprognose_preset_drops_uncategorised_parts_and_names_its_table():
    v = vorschau_konto(
        since="2026-04-01", until="2026-09-30", since_fixkosten=None,
        min_occurrences=5, exclude={"kredit/zinsen"}, include_transfers=False,
        durchlaufend={"pp"}, escalation_pa=0.0, ends=None,
        ohne=[{"dedup_hashes": ["x", "y"]}, {"dedup_hashes": ["y", "z"]}],
        variabel_als_schnitt=True)
    assert v.reihe == "konto" and not v.je_block
    assert v.regeln == vf.kontoprognose_regeln(variabel_als_schnitt=True)
    assert v.ausschluss == Ausschluss(
        umbuchung="art", durchlaufend=frozenset({"pp"}), ohne_kategorie=False,
        hashes=frozenset({"x", "y", "z"}))
    assert v.ausser == {"kredit/zinsen"} and v.steigerung == 0.0


def test_the_window_is_worked_out_once_per_account_not_once_per_series(conn):
    """Das Fenster haengt am Konto. Je Kategorie nachgefragt, kostete jede
    Reihe eine Abfrage auf `statements`."""
    conn.execute("CREATE TABLE statements (account_id TEXT, period_start TEXT, status TEXT)")
    conn.execute("INSERT INTO statements VALUES ('a', '2026-01-01', 'imported')")
    conn.execute("INSERT INTO statements VALUES ('b', '2026-02-01', 'imported')")
    for konto in ("a", "b"):
        for kategorie in ("konsum/essen", "konsum/kleidung", "einkommen/gehalt"):
            _buche(conn, "2026-03-05", konto, kategorie, -50)
    abfragen: list[str] = []
    conn.set_trace_callback(lambda sql: abfragen.append(sql) if "statements" in sql else None)
    posten = fortschreibung(conn, Vorschau(
        reihe="konto", regeln=vf.kontoprognose_regeln(variabel_als_schnitt=True),
        ausschluss=Ausschluss(), je_block=False, since="2026-01-01", until="2026-07-31"))
    assert len(posten) == 6
    assert len(abfragen) == 2


def _importe(pfad: Path) -> set[str]:
    """Jedes Modul aus `finctl`, das eine Datei importiert -- auch in Funktionen."""
    out: set[str] = set()
    for knoten in ast.walk(ast.parse(pfad.read_text(encoding="utf-8"))):
        if isinstance(knoten, ast.Import):
            out |= {a.name for a in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.module:
            if knoten.module in ("finctl", "finctl.forecast"):
                out |= {f"{knoten.module}.{a.name}" for a in knoten.names}
            else:
                out.add(knoten.module)
    return {m for m in out if m == "finctl" or m.startswith("finctl.")}


def _juengst(**anders) -> Vorschau:
    """Vorschau im Tempo der letzten drei Monate fuer den Konsum."""
    return _haushalt(je_block=True, regeln_je_block={"konsum": vf.HOCHRECHNUNG_JUENGST},
                     **anders)


def test_the_juengst_table_of_a_block_replaces_the_default_for_that_block(conn):
    """Sieben Monate im Fenster: Schnitt durch sieben, Jüngst nur die letzten drei."""
    _buche(conn, "2026-01-05", "a", "konsum/essen", -7000)
    _buche(conn, "2026-06-05", "a", "konsum/essen", -1000)
    _buche(conn, "2026-07-05", "a", "konsum/essen", -2000)
    schnitt = fortschreibung(conn, _haushalt(je_block=True))
    juengst = fortschreibung(conn, _juengst())
    assert [p.ergebnis.cents for p in schnitt] == [vf.summe_aufs_jahr(-10000, 7)]
    assert [p.ergebnis.cents for p in juengst] == [vf.summe_aufs_jahr(-3000, 3)]
    assert "über die letzten 3 Monate (05/2026–07/2026)" in (
        juengst[0].ergebnis.herkunft.herleitung)


def test_a_category_without_booking_in_the_last_three_months_stays_with_zero(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -7000)
    _buche(conn, "2026-07-05", "a", "konsum/kleidung", -2000)
    juengst = fortschreibung(conn, _juengst())
    assert {p.kategorie: p.ergebnis.cents for p in juengst} == {
        "konsum/essen": 0, "konsum/kleidung": vf.summe_aufs_jahr(-2000, 3)}
    schnitt = fortschreibung(conn, _haushalt(je_block=True))
    assert {p.kategorie for p in schnitt} == {p.kategorie for p in juengst}


def test_an_income_in_the_konsum_block_stays_with_the_whole_window(conn):
    """Netto positiv ist Einnahme, und die zaehlt Jüngst nicht: eine Erstattung,
    die einmal im Jahr kommt, waere in drei Monaten null oder das Vierfache."""
    _buche(conn, "2026-01-05", "a", "konsum/erstattung", 7000)
    juengst = fortschreibung(conn, _juengst())
    assert [p.block for p in juengst] == ["konsum"]
    assert [p.ergebnis.cents for p in juengst] == [vf.summe_aufs_jahr(7000, 7)]


def test_a_cost_outside_the_konsum_block_stays_with_the_whole_window(conn):
    """Eine Steuernachzahlung ist ein Klumpen, keine Gewohnheit."""
    _buche(conn, "2026-01-05", "a", "steuern/nachzahlung", -7000)
    _buche(conn, "2026-07-05", "a", "steuern/nachzahlung", -7000)
    juengst = fortschreibung(conn, _juengst())
    assert [p.block for p in juengst] == ["steuern"]
    assert juengst[0].ergebnis.cents == vf.summe_aufs_jahr(-14000, 7)


def test_a_window_of_two_months_divides_by_two(conn):
    _buche(conn, "2026-06-05", "a", "konsum/essen", -1000)
    _buche(conn, "2026-07-05", "a", "konsum/essen", -3000)
    juengst = fortschreibung(conn, _juengst(since="2026-06-01", fenster_monate=2))
    assert juengst[0].ergebnis.cents == vf.summe_aufs_jahr(-4000, 2)


def test_two_tables_share_one_measurement(conn):
    _buche(conn, "2026-01-05", "a", "konsum/essen", -7000)
    _buche(conn, "2026-07-05", "a", "konsum/essen", -2000)
    schnitt, juengst = _haushalt(je_block=True), _juengst()
    gemessen = kern.messen(conn, schnitt)
    assert kern.fortschreiben(conn, schnitt, gemessen) == fortschreibung(conn, schnitt)
    assert kern.fortschreiben(conn, juengst, gemessen) == fortschreibung(conn, juengst)
    assert kern.fortschreiben(conn, juengst, gemessen)[0].ergebnis.letzte_monate == 3
    assert kern.fortschreiben(conn, schnitt, gemessen)[0].ergebnis.letzte_monate == 0


def test_a_measurement_does_not_serve_a_preview_that_measures_differently(conn):
    gemessen = kern.messen(conn, _haushalt(je_block=True))
    with pytest.raises(ValueError, match="misst anders"):
        kern.fortschreiben(conn, _haushalt(je_block=True, since="2026-03-01"), gemessen)


def test_tables_per_block_need_the_block_in_the_key():
    with pytest.raises(ValueError, match="je_block"):
        _haushalt(je_block=False, regeln_je_block={"konsum": vf.HOCHRECHNUNG_JUENGST})


def test_the_core_knows_only_the_measurement_and_the_methods():
    """Wer eine Vorschau baut, steht bei seiner Vorschau. Importiert der Kern
    Konfiguration, Vertraege oder `konten`, kennt er wieder, wer ihn ruft."""
    assert _importe(Path(kern.__file__)) == {
        "finctl.forecast.messung", "finctl.forecast.verfahren"}

"""Aufhoeralter vor dem Rentenalter: Gehalt endet frueher, die Rente nicht.

Alle Zahlen sind erfunden und rund. Die Rechnung laeuft auf der Testkopie des
Musterhaushalts, wie `tests/test_jahre.py`.
"""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest
import yaml

from finos import person
from finos import renten as rn
from finos.forecast import jahre as jm

RENTE = "rente"
BEGINN = date(2047, 8, 1)      # Rentenbeginn: Geburt 1980-07-15, Rentenalter 67
AUFHOEREN = date(2040, 8, 1)   # Aufhoeralter 60


@pytest.fixture
def conn():
    from finos.ledger.db import connect

    c = connect()
    yield c
    c.close()


def _eingaben(conn, *, aufhoer, kuerzung=None):
    """Musterhaushalt mit einer Gesetzlichen Rente: 1.000 Euro im Monat, nominal."""
    e = jm.eingaben(conn, base_year=2026)
    quelle = rn.Quelle(id="gesetzlich", name="Gesetzliche Rente", art="rente",
                       cents=100_000, kaufkraft="nominal",
                       kuerzung_je_fehlendem_jahr=kuerzung)
    return dataclasses.replace(
        e, geburtsdatum=date(1980, 7, 15), rentenbeginn=BEGINN, aufhoer=aufhoer,
        rentenquellen=(quelle,), rentenbeginne={"gesetzlich": BEGINN})


def _jahr(lauf, year):
    return next(y for y in lauf.years if y.year == year)


def _rente(lauf, year):
    return _jahr(lauf, year).posten[RENTE]


def test_the_stop_date_follows_the_pension_rule(tmp_path):
    (tmp_path / "lebensplan.yaml").write_text(
        "person:\n  birth_date: 1980-07-15\nschwellen:\n  grv_ab_alter: 67\n"
        "  aufhoeren_ab_alter: 60\n", encoding="utf-8")
    a = person.angaben(tmp_path)
    assert a["aufhoeren_ab_alter"] == 60
    assert person.aufhoerbeginn_aus(a) == AUFHOEREN
    assert person.rentenbeginn_aus(a) == BEGINN


def test_without_a_stop_age_there_is_no_stop_date(tmp_path):
    (tmp_path / "lebensplan.yaml").write_text(
        "person:\n  birth_date: 1980-07-15\n", encoding="utf-8")
    assert person.aufhoerbeginn_aus(person.angaben(tmp_path)) is None


def test_the_work_ends_at_the_earlier_of_stop_and_pension():
    assert jm._arbeitsende(BEGINN, AUFHOEREN) == AUFHOEREN
    assert jm._arbeitsende(BEGINN, None) == BEGINN
    assert jm._arbeitsende(BEGINN, date(2050, 1, 1)) == BEGINN
    assert jm._arbeitsende(None, AUFHOEREN) == AUFHOEREN


def test_missing_contribution_years_are_counted_in_months():
    assert jm._fehlende_jahre(AUFHOEREN, BEGINN) == 7.0
    assert jm._fehlende_jahre(None, BEGINN) == 0.0
    assert jm._fehlende_jahre(date(2050, 1, 1), BEGINN) == 0.0


def test_salary_stops_at_the_stop_date_and_the_pension_waits_for_its_own(conn):
    ohne = jm.rechnen(_eingaben(conn, aufhoer=None), end_year=2050)
    mit = jm.rechnen(_eingaben(conn, aufhoer=AUFHOEREN), end_year=2050)
    assert _jahr(ohne, 2041).blocks["gehalt"] > 0
    assert _jahr(mit, 2041).blocks["gehalt"] == 0
    assert _jahr(mit, 2046).blocks["gehalt"] == 0
    # 2040: nur die Monate Januar bis Juli stehen noch im Gehalt.
    assert _jahr(mit, 2040).blocks["gehalt"] == pytest.approx(
        _jahr(ohne, 2040).blocks["gehalt"] * 7 / 12, abs=12)
    # Die Rente beginnt trotzdem erst mit dem Rentenalter.
    assert all(sum(p.cents for p in _rente(mit, y)) == 0 for y in range(2041, 2047))
    assert sum(p.cents for p in _rente(mit, 2047)) > 0


def test_without_a_stop_age_an_entered_reduction_changes_nothing(conn):
    mit = jm.rechnen(_eingaben(conn, aufhoer=None, kuerzung=0.02), end_year=2050)
    ohne = jm.rechnen(_eingaben(conn, aufhoer=None), end_year=2050)
    assert _jahr(mit, 2048).blocks[RENTE] == _jahr(ohne, 2048).blocks[RENTE]
    assert _jahr(mit, 2048).blocks["gehalt"] == _jahr(ohne, 2048).blocks["gehalt"]


def test_missing_years_reduce_the_statutory_pension_by_the_entered_share(conn):
    ungekuerzt = jm.rechnen(_eingaben(conn, aufhoer=AUFHOEREN), end_year=2050)
    gekuerzt = jm.rechnen(_eingaben(conn, aufhoer=AUFHOEREN, kuerzung=0.02), end_year=2050)
    # 7 fehlende Jahre x 2 % = 14 % weniger, Monat fuer Monat gerundet.
    assert _jahr(gekuerzt, 2048).blocks[RENTE] == pytest.approx(
        _jahr(ungekuerzt, 2048).blocks[RENTE] * 0.86, rel=1e-4)
    herleitung = _rente(gekuerzt, 2048)[0].herleitung
    assert "14,00 % für 7,0 fehlende Beitragsjahre" in herleitung


def test_without_a_reduction_entered_the_pension_stays_and_the_text_says_why(conn):
    mit = jm.rechnen(_eingaben(conn, aufhoer=AUFHOEREN), end_year=2050)
    herleitung = _rente(mit, 2048)[0].herleitung
    assert "ohne Kürzung für 7,0 fehlende Beitragsjahre" in herleitung


def test_a_reduction_outside_zero_to_ten_percent_is_refused(tmp_path):
    (tmp_path / "renten.yaml").write_text(yaml.safe_dump({"renten": [
        {"id": "gesetzlich", "name": "Gesetzliche Rente", "art": "rente", "cents": 100000,
         "kuerzung_je_fehlendem_jahr": 0.5}]}, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="kuerzung_je_fehlendem_jahr"):
        rn.quellen(tmp_path)


def test_the_reduction_is_read_from_the_source_and_empty_means_none(tmp_path):
    (tmp_path / "renten.yaml").write_text(yaml.safe_dump({"renten": [
        {"id": "a", "name": "A", "art": "rente", "cents": 100000,
         "kuerzung_je_fehlendem_jahr": 0.02},
        {"id": "b", "name": "B", "art": "rente", "cents": 50000}]}), encoding="utf-8")
    a, b = rn.quellen(tmp_path)
    assert a.kuerzung_je_fehlendem_jahr == 0.02
    assert b.kuerzung_je_fehlendem_jahr is None

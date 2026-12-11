"""Das fruehestmoegliche Aufhoeralter: die Suche, ihre Regeln und die Seite.

Alle Zahlen sind erfunden und rund; die Rechnung laeuft auf der Testkopie des Musterhaushalts
wie in `tests/test_aufhoeralter.py`. Der Lebensplan stammt aus dem Musterhaushalt, deshalb liest
der Test Geburtsdatum und Rentenbeginn aus den Eingaben, statt sie zu nennen.
"""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest
from fastapi.testclient import TestClient

from finos.forecast import fruehestes_alter as fa
from finos.forecast import jahre as jm
from finos.forecast import rentenluecke as rl

HEUTE = date(2026, 12, 11)
ENDE = 2060


@pytest.fixture
def conn():
    from finos.ledger.db import connect

    c = connect()
    yield c
    c.close()


def _eingaben(conn):
    return jm.eingaben(conn, base_year=2026)


def _rendite(e) -> float:
    return e.annahmen.rendite_depot


def test_the_candidates_run_up_to_the_pension_and_end_at_it(conn):
    e = _eingaben(conn)
    kandidaten = fa.kandidaten(e, HEUTE)
    alter = [a for a, _ in kandidaten]
    termine = [t for _, t in kandidaten]
    assert alter == list(range(alter[0], alter[-1] + 1))
    assert all(t > HEUTE for t in termine)
    assert termine[-1] == e.rentenbeginn


def test_extra_saving_is_booked_in_the_salary_block_until_work_ends(conn):
    e = dataclasses.replace(_eingaben(conn), aufhoer=date(2040, 8, 1))
    mit = dataclasses.replace(e, mehr_sparen_cents=10_000)
    ohne_lauf, mit_lauf = jm.rechnen(e, end_year=ENDE), jm.rechnen(mit, end_year=ENDE)

    def unterschied(jahr: int) -> int:
        return mit_lauf.year(jahr).blocks["gehalt"] - ohne_lauf.year(jahr).blocks["gehalt"]

    assert unterschied(2030) == 10_000 * 12
    # Bis zum Aufhoeren im August 2040 sind es Januar bis Juli.
    assert unterschied(2040) == 10_000 * 7
    assert unterschied(2041) == 0


def test_extra_saving_leaves_the_pension_gap_unchanged(conn):
    e = dataclasses.replace(_eingaben(conn), aufhoer=date(2040, 8, 1))
    mit = dataclasses.replace(e, mehr_sparen_cents=10_000)
    ohne = rl.rechnen(jm.rechnen(e, end_year=ENDE), e)
    mit_luecke = rl.rechnen(jm.rechnen(mit, end_year=ENDE), mit)
    assert mit_luecke.kapital_cents == ohne.kapital_cents
    assert mit_luecke.bedarf_cents == ohne.bedarf_cents


def test_a_negative_cash_balance_rejects_even_with_enough_capital():
    p = fa.Pruefung(alter=60, aufhoer=date(2046, 8, 1), kapital_cents=900_00,
                    ziel_cents=500_00, tiefster_tagesgeld_cents=-1)
    assert p.kapital_cents >= p.ziel_cents and not p.haelt


def test_enough_capital_and_no_cash_gap_holds():
    p = fa.Pruefung(alter=60, aufhoer=date(2046, 8, 1), kapital_cents=900_00,
                    ziel_cents=500_00, tiefster_tagesgeld_cents=0)
    assert p.haelt


def test_the_cash_check_looks_only_between_stop_and_pension(conn):
    e = _eingaben(conn)
    aufhoer = date(2040, 8, 1)
    eingaben = fa._variante(e, aufhoer, _rendite(e), 0)
    p = fa.pruefen(eingaben, 52, aufhoer, end_year=ENDE)
    lauf = jm.rechnen(eingaben, end_year=ENDE)
    assert p.tiefster_tagesgeld_cents == min(
        z.tagesgeld_cents for z in lauf.years if 2040 <= z.year <= e.rentenbeginn.year)


@pytest.mark.langsam
def test_the_earliest_age_holds_and_no_earlier_one_does(conn):
    e = _eingaben(conn)
    r = _rendite(e)
    gefunden = fa.frueheste(e, rendite=r, mehr_sparen=0, end_year=ENDE, heute=HEUTE)
    pruefungen = [fa.pruefen(fa._variante(e, t, r, 0), a, t, end_year=ENDE)
                  for a, t in fa.kandidaten(e, HEUTE)]
    haltende = [p for p in pruefungen if p is not None and p.haelt]
    if not haltende:
        assert gefunden is None
    else:
        assert gefunden is not None and gefunden.alter == haltende[0].alter
        assert gefunden.haelt


def test_an_early_stop_with_a_reduced_pension_raises_the_target(conn):
    """Kuerzung je fehlendem Jahr: ein frueheres Aufhoeren kuerzt die Rente und vergroessert
    damit die Luecke, die das Kapital decken muss."""
    from finos import renten as rn

    base = _eingaben(conn)
    e = dataclasses.replace(base, aufhoer=date(2040, 8, 1), rentenquellen=(),
                            rentenbeginne={"gesetzlich": base.rentenbeginn})

    def mit(kuerzung):
        q = rn.Quelle(id="gesetzlich", name="Gesetzliche Rente", art="rente", cents=10_000,
                      kaufkraft="nominal", kuerzung_je_fehlendem_jahr=kuerzung)
        f = dataclasses.replace(e, rentenquellen=(q,))
        return rl.rechnen(jm.rechnen(f, end_year=ENDE), f).kapital_cents

    assert mit(0.02) > mit(None) > 0


@pytest.mark.langsam
def test_without_a_pension_the_gap_is_real_and_the_earliest_age_is_later(conn):
    """Ohne Rente gibt es eine Luecke; die fruehesten Alter muessen dann spaeter liegen als mit
    der Rente im Musterhaushalt, deren Luecke null ist."""
    e = _eingaben(conn)
    ohne = dataclasses.replace(e, rentenquellen=())
    r = _rendite(e)
    mit_rente = fa.frueheste(e, rendite=r, mehr_sparen=0, end_year=ENDE, heute=HEUTE)
    ohne_rente = fa.frueheste(ohne, rendite=r, mehr_sparen=0, end_year=ENDE, heute=HEUTE)
    assert ohne_rente is None or mit_rente is None or ohne_rente.alter > mit_rente.alter
    assert ohne_rente is None or ohne_rente.ziel_cents > 0


@pytest.mark.langsam
def test_three_returns_one_point_apart_with_the_configured_one_first(conn):
    e = _eingaben(conn)
    r = _rendite(e)
    ergebnis = fa.rechnen_alle(e, rendite=r, end_year=ENDE, heute=HEUTE)
    satze = [round(s["satz"], 4) for s in ergebnis["spalten"]]
    assert satze == [round(r, 4), round(r - 0.01, 4), round(r - 0.02, 4)]


def test_without_a_birth_date_there_is_nothing_to_compute(conn):
    e = dataclasses.replace(_eingaben(conn), geburtsdatum=None)
    assert fa.rechnen_alle(e, rendite=0.05, end_year=ENDE, heute=HEUTE) == {"fehlt": True}


@pytest.mark.langsam
def test_the_page_fragment_loads_on_demand_and_the_page_itself_does_not_compute():
    from finos.web.server import app

    client = TestClient(app)
    fragment = client.get("/ziele/fruehestes-alter")
    assert fragment.status_code == 200
    assert "Frühestes Aufhören" in fragment.text
    assert "Mit 100 € mehr im Monat" in fragment.text
    assert "Rentenbeginn" in fragment.text
    seite = client.get("/ziele").text
    assert 'id="fa-ergebnis"' in seite and "Mit 100 € mehr im Monat" not in seite

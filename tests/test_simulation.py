"""Erfolgsquote durch Simulation (finos/forecast/simulation.py)."""

from __future__ import annotations

import dataclasses
import itertools
import time
from datetime import date

import pytest

from finos.forecast import fruehestes_alter as fa
from finos.forecast import rentenluecke as rl
from finos.forecast.simulation import MINDEST_PFADE, simulieren
from finos.web.routen import ziele as seite


def test_ohne_volatilitaet_ist_das_kapitalbedarf_gerade_noch_genug():
    kapital = rl.kapitalbedarf(10_000_00, 30, 0.05, 0.02, 0.5)
    s = simulieren(kapital + 10, 10_000_00, 30, 0.05, 0.02, 0.5)
    assert s.ohne_ruin == 1.0
    assert s.restwert_erreicht == 1.0


def test_ohne_volatilitaet_scheitert_knapp_unter_kapitalbedarf():
    kapital = rl.kapitalbedarf(10_000_00, 30, 0.05, 0.02, 0.5)
    s = simulieren(kapital * 99 // 100, 10_000_00, 30, 0.05, 0.02, 0.5)
    assert s.restwert_erreicht == 0.0


def test_ohne_volatilitaet_bei_vollem_aufbrauchen_reicht_der_kapitalbedarf():
    kapital = rl.kapitalbedarf(10_000_00, 30, 0.05, 0.02, 1.0)
    s = simulieren(kapital + 10, 10_000_00, 30, 0.05, 0.02, 1.0)
    assert s.ohne_ruin == 1.0
    assert s.restwert_erreicht == 1.0


def test_gleicher_seed_gleiches_ergebnis():
    a = simulieren(300_000_00, 10_000_00, 30, 0.04, 0.02, 1.0, volatilitaet=0.15, seed=7)
    b = simulieren(300_000_00, 10_000_00, 30, 0.04, 0.02, 1.0, volatilitaet=0.15, seed=7)
    assert a == b


def test_anderer_seed_anderes_ergebnis():
    a = simulieren(300_000_00, 10_000_00, 30, 0.04, 0.02, 1.0, volatilitaet=0.15, seed=7)
    b = simulieren(300_000_00, 10_000_00, 30, 0.04, 0.02, 1.0, volatilitaet=0.15, seed=8)
    assert a.endwert_median_cents != b.endwert_median_cents


def test_mehr_kapital_senkt_die_erfolgsquote_nie():
    kapitalien = [250_000_00, 300_000_00, 350_000_00, 400_000_00]
    ergebnisse = [
        simulieren(k, 12_000_00, 30, 0.03, 0.02, 0.5, volatilitaet=0.2, seed=3) for k in kapitalien
    ]
    for wenig, viel in itertools.pairwise(ergebnisse):
        assert viel.ohne_ruin >= wenig.ohne_ruin
        assert viel.restwert_erreicht >= wenig.restwert_erreicht
        assert viel.endwert_median_cents >= wenig.endwert_median_cents


def test_zu_wenige_pfade_werden_abgelehnt():
    with pytest.raises(ValueError):
        simulieren(300_000_00, 10_000_00, 30, 0.04, 0.02, 1.0, pfade=MINDEST_PFADE - 1)


def test_zehntausend_pfade_mit_fixem_seed_laufen_schnell():
    s = simulieren(300_000_00, 10_000_00, 35, 0.04, 0.02, 1.0, volatilitaet=0.15, seed=1)
    assert s.pfade == 10_000
    assert 0.0 <= s.restwert_erreicht <= s.ohne_ruin <= 1.0

# ------------------------------------------- Die Zeile auf der Seite (Erfolgsquote ab Rentenbeginn)



def _pruefung(*, kapital: int, ziel: int | None, luecke: rl.Luecke | None) -> fa.Pruefung:
    return fa.Pruefung(alter=60, aufhoer=date(2040, 8, 1), kapital_cents=kapital,
                       ziel_cents=ziel, tiefster_tagesgeld_cents=0, luecke=luecke)


def _luecke(bedarf: int, einnahmen: int = 0, steuer: float | None = None) -> rl.Luecke:
    return rl.Luecke(beginn=date(2047, 8, 1), jahr=2048, bis_jahr=2060, bedarf_cents=bedarf,
                     einnahmen_cents=einnahmen, rendite=0.04, inflation=0.02, aufbrauchen=1.0,
                     kapital_cents=0, entnahmesteuer=steuer)


def test_the_line_says_what_it_counts_in_german():
    s = simulieren(0, 0, 1, 0.0, 0.0, 1.0, pfade=MINDEST_PFADE)
    s = dataclasses.replace(s, ohne_ruin=0.9712)
    assert seite._simulation_text(s) == (
        "Simuliert ab Rentenbeginn mit 15 % Schwankung je Jahr: In 9.712 von 10.000 "
        "Marktverläufen reicht das Geld bis zur Lebenserwartung. Die Jahre zwischen Aufhören "
        "und Rentenbeginn sind nicht simuliert.")
    assert seite._simulation_text(None) is None


def test_no_stop_age_that_holds_gives_no_simulation():
    p = _pruefung(kapital=300_000_00, ziel=None, luecke=_luecke(20_000_00))
    assert fa.erfolgsquote(p, 0.04) is None
    assert fa.erfolgsquote(None, 0.04) is None


def test_a_gap_of_zero_or_less_means_the_money_always_lasts():
    p = _pruefung(kapital=300_000_00, ziel=100_000_00, luecke=_luecke(10_000_00, 12_000_00))
    s = fa.erfolgsquote(p, 0.04)
    assert s.ohne_ruin == 1.0 and s.pfade == MINDEST_PFADE


def test_withdrawal_tax_makes_the_gap_larger_and_the_result_worse():
    ohne_steuer = _pruefung(kapital=300_000_00, ziel=1, luecke=_luecke(20_000_00))
    mit_steuer = _pruefung(kapital=300_000_00, ziel=1, luecke=_luecke(20_000_00, steuer=0.25))
    mit = fa.erfolgsquote(mit_steuer, 0.04).ohne_ruin
    ohne = fa.erfolgsquote(ohne_steuer, 0.04).ohne_ruin
    assert mit <= ohne


def test_the_simulation_is_fixed_by_seed_and_fast():
    p = _pruefung(kapital=300_000_00, ziel=1, luecke=_luecke(20_000_00))
    anfang = time.perf_counter()
    a = fa.erfolgsquote(p, 0.04)
    dauer = time.perf_counter() - anfang
    assert a == fa.erfolgsquote(p, 0.04)
    assert dauer < 2.0
    assert a.pfade == 10_000 and fa.SIM_VOLATILITAET == 0.15


def test_the_fragment_shows_the_line_only_when_a_stop_age_holds():
    from finos.web.basis import stueck

    basis = {"fehlt": False, "rentenbeginn": date(2047, 8, 1), "vorbei": False,
             "kv_fehlt": False, "spalten": []}
    mit = dict(basis, erfolg=dataclasses.replace(
        simulieren(0, 0, 1, 0.0, 0.0, 1.0, pfade=MINDEST_PFADE), ohne_ruin=0.5))
    html = stueck("_fruehestes_alter.html", **seite._fruehestes_alter_text(mit))
    assert "In 5.000 von 10.000 Marktverläufen" in html
    ohne = stueck("_fruehestes_alter.html", **seite._fruehestes_alter_text(basis))
    assert "Simuliert" not in ohne

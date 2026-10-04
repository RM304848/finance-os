"""Die Verfahren als reine Funktionen: erfundene Monatsreihen, keine Datenbank.

Jeder Fall nimmt eine Reihe, die genau den Randfall zeigt, an dem ein
Verfahren in der Vergangenheit falsch lag. Die Zahlen sind rund und erfunden.
"""

from __future__ import annotations

from datetime import date

import pytest

from finctl.forecast import verfahren as vf


def _cfg(**anders) -> vf.Einstellung:
    werte = dict(rate=0.0, min_occurrences=3, since="2026-04-01",
                 since_fixkosten="2025-10-01", ende_monat="2026-09",
                 fenster_monate=6, is_fixed=set())
    werte.update(anders)
    return vf.Einstellung(**werte)


def _reihe(*paare: tuple[str, int]) -> tuple[list[str], list[int]]:
    return [m for m, _ in paare], [c for _, c in paare]


# --- Median ----------------------------------------------------------------


def test_median_takes_the_upper_middle_of_an_even_count():
    """Bei gerader Anzahl das obere mittlere Element der Sortierung, kein
    Mittelwert: ein Betrag, der wirklich gebucht wurde. Bei Kosten, die
    negativ sind, ist das der kleinere Betrag."""
    monate, betraege = _reihe(("2026-04", -1000), ("2026-05", -2000),
                              ("2026-06", -3000), ("2026-07", -4000))
    erg = vf.median("x", monate, betraege, _cfg(), fix_lang=False, ende=None)
    assert erg.cents == -2000


def test_median_of_an_odd_count_is_the_middle_value_whatever_the_order():
    monate, betraege = _reihe(("2026-04", -9000), ("2026-05", -1000),
                              ("2026-06", -5000))
    erg = vf.median("x", monate, betraege, _cfg(), fix_lang=False, ende=None)
    assert erg.cents == -5000


def test_median_of_zero_is_no_item():
    monate, betraege = _reihe(("2026-04", 0), ("2026-05", 0), ("2026-06", 100))
    assert vf.median("x", monate, betraege, _cfg(), fix_lang=False, ende=None) is None


def test_median_names_window_rate_and_end_in_its_text():
    monate, betraege = _reihe(("2026-04", -1000), ("2026-05", -1000),
                              ("2026-06", -1000))
    erg = vf.median("x", monate, betraege, _cfg(rate=0.025), fix_lang=False,
                    ende=date(2027, 3, 1))
    assert erg.herkunft.herleitung == (
        "Median −10,00 € aus 3 Monaten mit Buchungen (Fenster ab 04/2026, "
        "mindestens 3): 04/2026 −10,00 €, 05/2026 −10,00 €, 06/2026 −10,00 €"
        "; steigt jährlich um 2,50 %; endet 03/2027")
    assert erg.herkunft.verweis == "x"


def test_a_long_window_median_names_the_fixkosten_start():
    monate, betraege = _reihe(("2026-01", -1000), ("2026-02", -1000),
                              ("2026-03", -1000))
    erg = vf.median("x", monate, betraege, _cfg(), fix_lang=True, ende=None)
    assert "Fenster ab 10/2025" in erg.herkunft.herleitung


# --- Jüngst ----------------------------------------------------------------


def test_juengst_sums_only_the_last_three_months_of_the_window():
    """Sechs Monate im Fenster, aber nur 07 bis 09 zaehlen: 3 x 100 aufs Jahr."""
    monate, betraege = _reihe(("2026-04", -9000), ("2026-05", -9000),
                              ("2026-07", -10000), ("2026-08", -10000),
                              ("2026-09", -10000))
    erg = vf.juengst("x", monate, betraege, _cfg())
    assert erg.cents == -120000
    assert erg.herkunft.herleitung == (
        "Summe −300,00 € über die letzten 3 Monate (07/2026–09/2026), "
        "aufs Jahr −1.200,00 €")
    assert erg.herkunft.verweis == "x"


def test_juengst_keeps_a_category_without_booking_in_those_months_at_zero():
    """Ein Posten mit null, kein fehlender: beide Tempi zeigen dieselbe Menge."""
    monate, betraege = _reihe(("2026-04", -9000), ("2026-05", -9000))
    erg = vf.juengst("x", monate, betraege, _cfg())
    assert erg is not None
    assert erg.cents == 0
    assert "Summe 0,00 € über die letzten 3 Monate (07/2026–09/2026)" in (
        erg.herkunft.herleitung)


def test_juengst_with_a_two_month_window_divides_by_two():
    monate, betraege = _reihe(("2026-08", -1000), ("2026-09", -3000))
    erg = vf.juengst("x", monate, betraege, _cfg(fenster_monate=2))
    assert erg.cents == vf.summe_aufs_jahr(-4000, 2) == -24000
    assert "über die letzten 2 Monate (08/2026–09/2026)" in erg.herkunft.herleitung


def test_juengst_with_a_one_month_window_names_that_month():
    monate, betraege = _reihe(("2026-09", -1000))
    erg = vf.juengst("x", monate, betraege, _cfg(fenster_monate=1))
    assert erg.cents == -12000
    assert "über den letzten Monat (09/2026)" in erg.herkunft.herleitung


def test_juengst_without_months_in_the_window_is_no_item():
    assert vf.juengst("x", [], [], _cfg(fenster_monate=0)) is None


def test_juengst_counts_a_cost_that_was_net_positive_in_the_window_as_income():
    """Kosten oder Einnahme entscheidet die Summe des ganzen Fensters, nicht die
    der drei Monate: Eine Erstattung im Fenster bleibt beim Schnitt."""
    tabelle = vf.HOCHRECHNUNG_JUENGST
    monate, betraege = _reihe(("2026-04", 9000), ("2026-08", -1000))
    erg = vf.wahl("x", monate, betraege, _cfg(), None, tabelle)
    assert erg.cents == vf.summe_aufs_jahr(8000, 6)
    assert "über 6 Monate" in erg.herkunft.herleitung


def test_the_juengst_table_changes_only_the_costs():
    assert vf.HOCHRECHNUNG_JUENGST[vf.KOSTEN] == vf.Regel("summe", fenster="juengst")
    assert vf.HOCHRECHNUNG_JUENGST[vf.FIXKOSTEN] == vf.HOCHRECHNUNG[vf.FIXKOSTEN]
    assert vf.HOCHRECHNUNG_JUENGST[vf.EINNAHME] == vf.HOCHRECHNUNG[vf.EINNAHME]


def test_wahl_follows_the_juengst_window_of_the_rule_for_costs():
    monate, betraege = _reihe(("2026-04", -9000), ("2026-08", -1000),
                              ("2026-09", -1000))
    schnitt_ = vf.wahl("x", monate, betraege, _cfg(), None, vf.HOCHRECHNUNG)
    juengst_ = vf.wahl("x", monate, betraege, _cfg(), None, vf.HOCHRECHNUNG_JUENGST)
    assert schnitt_.cents == vf.summe_aufs_jahr(-11000, 6)
    assert juengst_.cents == vf.summe_aufs_jahr(-2000, 3)


def test_the_juengst_window_is_only_for_the_sum():
    with pytest.raises(ValueError, match="juengst"):
        vf.Regel("median", fenster="juengst")


# --- Schnitt ---------------------------------------------------------------


def test_schnitt_counts_months_without_booking_as_zero():
    """Zwei Buchungen in sechs Monaten: durch sechs, nicht durch zwei."""
    monate, betraege = _reihe(("2026-05", -3000), ("2026-08", -3000))
    erg = vf.schnitt("x", monate, betraege, _cfg())
    assert erg.cents == -1000
    assert "über 6 vollständige Monate (2 mit Buchung)" in erg.herkunft.herleitung


def test_schnitt_rounds_half_to_even():
    monate, betraege = _reihe(("2026-05", -5), ("2026-08", -5))
    assert vf.schnitt("x", monate, betraege, _cfg(fenster_monate=4)).cents == -2


def test_schnitt_of_a_vanishing_amount_is_no_item():
    monate, betraege = _reihe(("2026-05", -1), ("2026-08", 1))
    assert vf.schnitt("x", monate, betraege, _cfg()) is None


# --- Jahresposten ----------------------------------------------------------


FIX = {"vers"}


def test_adjacent_installments_are_one_annual_payment():
    """Januar und Februar sind eine Prämie in zwei Raten, kein halbjährlicher
    Termin: die Summe des Blocks ist der Betrag."""
    monate, betraege = _reihe(("2026-01", -40000), ("2026-02", -20000))
    erg = vf.jahresposten("vers", monate, betraege, _cfg(is_fixed=FIX),
                          fix_lang=False, ende=None)
    assert erg.cents == -60000
    assert erg.every_months == 12
    assert erg.starts == date(2027, 2, 1)


def test_quarterly_payments_get_a_quarterly_takt():
    monate, betraege = _reihe(("2026-01", -3000), ("2026-04", -3000),
                              ("2026-07", -3000))
    erg = vf.jahresposten("vers", monate, betraege, _cfg(is_fixed=FIX),
                          fix_lang=False, ende=None)
    assert (erg.cents, erg.every_months) == (-3000, 3)
    assert erg.starts == date(2026, 10, 1)


def test_the_upper_middle_block_sum_is_the_amount():
    """Sortiert wie gebucht (Kosten negativ): Index len // 2, wie beim Median."""
    monate, betraege = _reihe(("2026-01", -1000), ("2026-04", -2000),
                              ("2026-07", -3000), ("2026-10", -4000))
    erg = vf.jahresposten("vers", monate, betraege, _cfg(is_fixed=FIX),
                          fix_lang=False, ende=None)
    assert erg.cents == -2000


def _mit_abstand(monate: int) -> list[list[tuple[date, int]]]:
    return [[(date(2026, 1, 1), -1)], [(add := vf.add_months(date(2026, 1, 1), monate), -1)],
            [(vf.add_months(add, monate), -1)]]


def test_a_takt_rounds_to_the_nearest_divider_of_the_year():
    assert vf._takt(_mit_abstand(7)) == 6
    assert vf._takt(_mit_abstand(3)) == 3
    assert vf._takt(_mit_abstand(1)) == 2


def test_a_takt_halfway_between_two_dividers_takes_the_shorter():
    """Fünf Monate liegen genau zwischen 4 und 6, neun zwischen 6 und 12: der
    kürzere Takt, weil zu früh erwartet für die Senke der harmlosere Fehler ist."""
    assert vf._takt(_mit_abstand(5)) == 4
    assert vf._takt(_mit_abstand(9)) == 6


def test_a_single_block_is_annual():
    assert vf._takt([[(date(2026, 1, 1), -1)]]) == 12


def test_a_payment_whose_next_date_has_passed_ends():
    """Zuletzt vor über einem Jahr gebucht, im langen Fenster: das Abo ist weg."""
    monate, betraege = _reihe(("2025-08", -1200))
    erg = vf.jahresposten("vers", monate, betraege, _cfg(is_fixed=FIX),
                          fix_lang=True, ende=None)
    assert erg is None


def test_jahresposten_ignores_categories_without_the_fixkosten_flag():
    monate, betraege = _reihe(("2026-01", -40000))
    assert vf.jahresposten("laden", monate, betraege, _cfg(), fix_lang=False,
                           ende=None) is None


# --- langes Fenster --------------------------------------------------------


def test_the_short_window_wins_where_it_is_regular():
    monate, betraege = _reihe(("2026-04", -1), ("2026-05", -1), ("2026-06", -1))
    kurz, lang, fertig = vf.langes_fenster("vers", monate, betraege, _cfg())
    assert (len(kurz), lang, fertig) == (3, False, None)


def test_a_shifted_booking_day_is_summed_over_the_months_since_the_first():
    """Mal am Ersten, mal am Letzten: im kurzen Fenster nur zwei Monate mit
    Buchung, aber im langen in jedem Monat -- Summe durch die Spanne."""
    monate, betraege = _reihe(("2026-01", -1000), ("2026-02", -1000),
                              ("2026-03", -1000), ("2026-05", -1000),
                              ("2026-07", -1000), ("2026-09", -1000))
    kurz, lang, fertig = vf.langes_fenster(
        "vers", monate, betraege, _cfg(min_occurrences=5, since="2026-08-01"))
    assert kurz is None and not lang
    assert fertig.cents == -667
    assert fertig.herkunft.herleitung.startswith(
        "Fixkosten mit verrutschtem Buchungstag: −60,00 € über 9 Monate seit 01/2026")


def test_a_regular_booking_that_stopped_is_dropped():
    monate, betraege = _reihe(("2026-01", -1), ("2026-02", -1), ("2026-03", -1),
                              ("2026-04", -1))
    kurz, lang, fertig = vf.langes_fenster(
        "vers", monate, betraege, _cfg(min_occurrences=4, since="2026-08-01"))
    assert (kurz, lang, fertig) == (None, False, None)


def test_a_rare_booking_in_the_long_window_is_handed_on_as_annual():
    monate, betraege = _reihe(("2026-01", -1000))
    kurz, lang, fertig = vf.langes_fenster("vers", monate, betraege, _cfg())
    assert (kurz, lang, fertig) == ([("2026-01", -1000)], True, None)


# --- Summe aufs Jahr -------------------------------------------------------


def test_summe_aufs_jahr_scales_the_window_to_twelve_months():
    assert vf.summe_aufs_jahr(-60000, 6) == -120000


def test_summe_aufs_jahr_rounds_once_on_the_summed_cents():
    """Je Konto gerundet und dann addiert wäre ein Cent anders."""
    assert vf.summe_aufs_jahr(-100, 7) == -171
    assert 2 * vf.summe_aufs_jahr(-50, 7) == -172


# --- die Tabellen ----------------------------------------------------------


def _wahl(kategorie, paare, regeln, **anders):
    monate, betraege = _reihe(*paare)
    return vf.wahl(kategorie, monate, betraege, _cfg(**anders), None, regeln)


def test_the_kontoprognose_table_sends_variable_costs_to_schnitt_when_asked():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=True)
    erg = _wahl("laden", [("2026-05", -3000), ("2026-08", -3000)], regeln)
    assert erg.cents == -1000


def test_the_kontoprognose_table_keeps_the_median_without_that_wish():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=False)
    paare = [("2026-04", -1000), ("2026-05", -2000), ("2026-06", -3000)]
    assert _wahl("laden", paare, regeln).cents == -2000


def test_a_cost_seen_too_rarely_for_the_median_drops_out():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=False)
    assert _wahl("laden", [("2026-05", -3000), ("2026-08", -3000)], regeln) is None


def test_an_income_needs_the_minimum_even_when_costs_use_schnitt():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=True)
    assert _wahl("lohn", [("2026-05", 3000), ("2026-08", 3000)], regeln) is None


def test_schnitt_without_months_in_the_window_falls_back_to_the_median():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=True)
    paare = [("2026-04", -1000), ("2026-05", -2000), ("2026-06", -3000)]
    erg = _wahl("laden", paare, regeln, fenster_monate=0)
    assert erg.cents == -2000


def test_fixkosten_with_few_bookings_become_an_annual_item_in_the_long_window():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=True)
    erg = _wahl("vers", [("2026-01", -60000)], regeln, is_fixed=FIX)
    assert (erg.cents, erg.every_months) == (-60000, 12)


def test_fixkosten_without_a_long_window_use_the_short_one_only():
    regeln = vf.kontoprognose_regeln(variabel_als_schnitt=True)
    paare = [("2026-04", -1000), ("2026-05", -1000), ("2026-06", -1000)]
    erg = _wahl("vers", paare, regeln, is_fixed=FIX, since_fixkosten=None)
    assert erg.cents == -1000 and erg.every_months == 1


def test_the_hochrechnung_table_knows_one_verfahren_for_every_kind():
    assert {r.verfahren for r in vf.HOCHRECHNUNG.values()} == {"summe"}
    assert set(vf.HOCHRECHNUNG) == {vf.FIXKOSTEN, vf.KOSTEN, vf.EINNAHME}


def test_the_kind_of_a_category_follows_the_flag_and_the_sign():
    assert vf.art_der_kategorie("v", [100], {"v"}) == vf.FIXKOSTEN
    assert vf.art_der_kategorie("l", [-100, 40], set()) == vf.KOSTEN
    assert vf.art_der_kategorie("l", [-100, 100], set()) == vf.EINNAHME


def test_wahl_with_the_hochrechnung_table_sums_every_kind_onto_the_year():
    """Ohne Mindestzahl, ohne Median, ohne langes Fenster: jede Art Kategorie
    wird zur Summe des Fensters aufs Jahr, auch eine, die nur einmal vorkam."""
    kosten = _wahl("laden", [("2026-05", -3000)], vf.HOCHRECHNUNG)
    assert kosten.cents == vf.summe_aufs_jahr(-3000, 6) == -6000
    einnahme = _wahl("lohn", [("2026-04", 100), ("2026-05", 100), ("2026-06", 100),
                              ("2026-07", 100), ("2026-08", 100), ("2026-09", 700)],
                     vf.HOCHRECHNUNG)
    assert einnahme.cents == vf.summe_aufs_jahr(1200, 6) == 2400
    fix = _wahl("vers", [("2026-01", -60000)], vf.HOCHRECHNUNG, is_fixed=FIX)
    assert fix.cents == -120000 and fix.every_months == 1 and fix.starts is None


def test_wahl_with_the_hochrechnung_table_keeps_a_sum_of_zero():
    erg = _wahl("laden", [("2026-04", -100), ("2026-05", 100)], vf.HOCHRECHNUNG)
    assert erg is not None and erg.cents == 0


def test_summe_without_months_in_the_window_is_no_item():
    assert _wahl("laden", [("2026-05", -3000)], vf.HOCHRECHNUNG,
                 fenster_monate=0) is None


def test_herkunft_summe_is_only_used_where_posten_are_summands():
    """`Posten.cents` ist in der Hochrechnung ein Summand, in der Kontoprognose
    der Betrag je Termin (siehe `herkunft.Posten`). Die Summe ueber Posten der
    Kontoprognose waere eine Zahl ohne Sinn; `summe` kommt deshalb nur in der
    Jahresrechnung vor."""
    import ast
    from pathlib import Path

    wurzel = Path(vf.__file__).resolve().parents[1]
    nutzer = set()
    for datei in wurzel.rglob("*.py"):
        for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            holt = (isinstance(knoten, ast.ImportFrom)
                    and knoten.module == "finctl.forecast.herkunft"
                    and any(a.name == "summe" for a in knoten.names))
            ruft = (isinstance(knoten, ast.Attribute) and knoten.attr == "summe"
                    and isinstance(knoten.value, ast.Name) and knoten.value.id == "herkunft")
            if holt or ruft:
                nutzer.add(datei.relative_to(wurzel).as_posix())
    assert nutzer == {"forecast/jahre.py"}

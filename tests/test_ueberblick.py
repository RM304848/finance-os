"""Die FIRE-Uebersicht: welche Ziele dazugehoeren und ab wann eines erreicht ist."""

from __future__ import annotations

from datetime import date

from finos.forecast import ueberblick
from finos.forecast import ziele as zm
from finos.forecast.jahre import Projection, Year

ZIEL = 100_000_00


def _lauf(*staende: int) -> Projection:
    """Je Stand ein Jahr ab 2030, das mit diesem Kapital endet."""
    return Projection(years=[Year(year=2030 + i, opening_cents=c)
                             for i, c in enumerate(staende)], base_year=2030)


def _prog(**extra) -> zm.Progress:
    return zm.Progress(goal_id="a", name="A", target_cents=ZIEL, have_cents=0,
                       due=date(2032, 1, 1), **extra)


def test_reached_from_is_the_first_year_that_holds_until_the_end():
    lauf = _lauf(50_000_00, ZIEL, 150_000_00, 200_000_00)
    assert ueberblick.erreicht_ab(lauf, _prog(), zm.hochgerechnet) == 2031


def test_a_single_year_above_the_target_does_not_count():
    lauf = _lauf(50_000_00, 150_000_00, 90_000_00, 120_000_00)
    assert ueberblick.erreicht_ab(lauf, _prog(), zm.hochgerechnet) == 2033
    assert ueberblick.erreicht_ab(_lauf(150_000_00, 90_000_00), _prog(), zm.hochgerechnet) is None


def test_reached_from_counts_the_pots_of_the_basis():
    lauf = _lauf(200_000_00, 200_000_00)
    lauf.years[1].depot_cents = ZIEL
    assert ueberblick.erreicht_ab(lauf, _prog(basis=("depot",)), zm.hochgerechnet) == 2031


def test_a_basis_across_the_pots_cannot_be_answered():
    prog = _prog(basis=("ein-konto",))
    assert not ueberblick.messbar(_lauf(ZIEL), prog, zm.hochgerechnet)
    assert ueberblick.erreicht_ab(_lauf(ZIEL), prog, zm.hochgerechnet) is None


def test_only_marked_goals_and_the_pension_gap_are_listed():
    goals = {"ziele": [{"id": "a"}, {"id": "b", "fire": True}, {"id": "c", "fire": "ja"},
                       {"id": "rentenluecke"}]}
    assert ueberblick.ausgewaehlt(goals) == {"b", "rentenluecke"}
    assert ueberblick.ausgewaehlt({}) == set()


def test_a_goal_without_a_date_shows_only_today():
    prog = zm.Progress(goal_id="a", name="A", target_cents=ZIEL, have_cents=0)
    karte = {"name": "A", "target": ZIEL, "pct": 0.0, "due": None,
             "projiziert_pct": 0.0, "projiziert_jahr": None}
    zeile, = ueberblick.zeilen({"ziele": [{"id": "a", "fire": True}]}, [karte], [prog],
                               _lauf(ZIEL), zm.hochgerechnet)
    assert zeile["nur_heute"] and zeile["projiziert_pct"] is None
    assert not zeile["messbar"] and zeile["erreicht_ab"] is None

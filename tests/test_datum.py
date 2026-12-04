"""Daten: innen ISO, vor dem Menschen TT.MM.JJJJ (finos/web/datum.py)."""

from __future__ import annotations

import pytest

from finos.web.datum import deutsch, html_deutsch, iso, meldung


@pytest.mark.parametrize(("innen", "aussen"), [
    ("2026-09-04", "04.09.2026"),
    ("2026-09", "09.2026"),
    ("2026-01-01–2026-02-01", "01.01.2026–01.02.2026"),
    ("ab 2027-04.", "ab 04.2027."),
    ("2026-09-27 21:31", "27.09.2026, 21:31"),
])
def test_dates_are_shown_the_european_way(innen, aussen):
    assert deutsch(innen) == aussen


@pytest.mark.parametrize("text", [
    "vorschlag_2026-10-25.md", "finance-os_20260927-213124.tar.gz", "RE-2026-09-0001",
    "/transactions?start=2026-01-01", "1.234,56", "2026",
])
def test_names_paths_and_numbers_stay(text):
    assert deutsch(text) == text


@pytest.mark.parametrize(("getippt", "innen"), [
    ("04.09.2026", "2026-09-04"), ("4.9.2026", "2026-09-04"), ("09.2026", "2026-09"),
    ("2026-09-04", "2026-09-04"), ("1.234,56", "1.234,56"), ("13.2026", "13.2026"),
    ("Miete 04.09.2026", "Miete 04.09.2026"),
])
def test_what_is_typed_comes_back_as_iso(getippt, innen):
    assert iso(getippt) == innen


def test_a_page_changes_only_what_a_person_reads():
    seite = ('<a href="/t?start=2026-01-01">2026-01-01</a>'
             '<input value="2026-01" placeholder="2027-04">'
             '<input type="hidden" value="2026-01-01">'
             '<script>const d = "2026-01-01";</script>'
             '<div class="raw">Rechnung 2026-01-01</div>'
             '<textarea>2026-01-01</textarea><td data-d="2026-01-01">x</td>')
    assert html_deutsch(seite) == (
        '<a href="/t?start=2026-01-01">01.01.2026</a>'
        '<input value="01.2026" placeholder="04.2027">'
        '<input type="hidden" value="2026-01-01">'
        '<script>const d = "2026-01-01";</script>'
        '<div class="raw">Rechnung 2026-01-01</div>'
        '<textarea>2026-01-01</textarea><td data-d="2026-01-01">x</td>')


def test_eine_fehlermeldung_verlangt_die_deutsche_form():
    assert meldung("Beginn: ein Datum als JJJJ-MM-TT") == "Beginn: ein Datum als TT.MM.JJJJ"
    assert meldung("bitte als 2035-12-31") == "bitte als 31.12.2035"
    assert meldung("ziele.yaml: Monat als JJJJ-MM") == "ziele.yaml: Monat als JJJJ-MM"

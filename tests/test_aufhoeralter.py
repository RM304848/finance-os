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
from finos.forecast import policen as pol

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
    assert jm.arbeitsende(BEGINN, AUFHOEREN) == AUFHOEREN
    assert jm.arbeitsende(BEGINN, None) == BEGINN
    assert jm.arbeitsende(BEGINN, date(2050, 1, 1)) == BEGINN
    assert jm.arbeitsende(None, AUFHOEREN) == AUFHOEREN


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


# ---------------------------------------------------------- Prueferbefunde

def _bav():
    """Eine betriebliche Altersvorsorge mit Modell (erfundene, runde Zahlen): 200.000 Euro
    zum 1.8.2047, Stand 20.000 Euro zum 1.1.2026, 2.400 Euro Arbeitgeberbeitrag im Jahr."""
    return rn.Quelle(id="bav", name="Betriebsrente", art="kapital", cents=20_000_000,
                     kaufkraft="nominal", ab=date(2047, 8, 1), stand_cents=2_000_000,
                     stand_wert=date(2026, 1, 1), beitrag_ag_cents=240_000)


def test_bav_contributions_stop_with_the_work_even_without_a_part_time_line():
    """Befund 1: ohne Teilzeit-Zeile endeten die Arbeitgeberbeitraege nicht mit dem Gehalt."""
    [p] = jm._rentenposten([_bav()], 2047, 0, 0.0, 0.0, gehalt_bis=date(2030, 8, 1))
    # 124.343,79 Euro; in Cent gezaehlt.
    assert p.cents == pytest.approx(124_344_00, rel=0.001)


def test_bav_without_a_stop_is_still_the_written_amount():
    """Ohne Aufhoeren und ohne Teilzeit bleibt der Betrag des Schreibens."""
    [p] = jm._rentenposten([_bav()], 2047, 0, 0.0, 0.0, gehalt_bis=None)
    assert p.cents == 20_000_000


def test_the_reduction_for_missing_years_stops_at_the_whole_pension():
    """Befund 2: 27 fehlende Jahre x 5 % ergaben mehr als 100 % -- negative Rente."""
    q = rn.Quelle(id="gesetzlich", name="Gesetzliche Rente", art="rente", cents=100_000,
                  kaufkraft="nominal", kuerzung_je_fehlendem_jahr=0.05)
    [p] = jm._rentenposten([q], 2048, 0, 0.0, 0.0, beginn_von=lambda _q: date(2047, 8, 1),
                           fehlend=27.0)
    assert p.cents == 0
    assert "100,00 %" in p.herleitung


@pytest.mark.parametrize("wert", [True, 0, -5, 6, 17, 101, 60.9, "sechzig", "60", 9000])
def test_an_invalid_stop_age_counts_as_not_set(tmp_path, wert):
    """Befund 3: ungueltige Werte beenden kein Gehalt und lassen keine Seite abbrechen."""
    (tmp_path / "lebensplan.yaml").write_text(yaml.safe_dump({
        "person": {"birth_date": "1980-07-15"},
        "schwellen": {"aufhoeren_ab_alter": wert}}), encoding="utf-8")
    a = person.angaben(tmp_path)
    assert a["aufhoeren_ab_alter"] is None
    assert person.aufhoerbeginn_aus(a) is None


@pytest.mark.parametrize("wert", [18, 60, 100])
def test_a_whole_stop_age_in_range_is_read(tmp_path, wert):
    (tmp_path / "lebensplan.yaml").write_text(yaml.safe_dump({
        "person": {"birth_date": "1980-07-15"},
        "schwellen": {"aufhoeren_ab_alter": wert}}), encoding="utf-8")
    assert person.angaben(tmp_path)["aufhoeren_ab_alter"] == wert


def test_the_pension_page_uses_the_same_work_end_for_a_bav_with_a_model(monkeypatch):
    """Befund 4: die Seite rechnet die Betriebsrente bis Arbeitsende wie die Hochrechnung."""
    from fastapi.testclient import TestClient

    from finos import module
    from finos.forecast import jahre as jm_mod
    from finos.web.server import app

    if not module.seite_an("/renten"):
        pytest.skip("Prognose ist ausgeschaltet")
    aufgerufen = []
    echt = jm_mod.modellzeile
    monkeypatch.setattr(jm_mod, "modellzeile",
                        lambda q, beginn, teilzeit, ende: aufgerufen.append(ende) or
                        echt(q, beginn, teilzeit, ende))
    monkeypatch.setattr(rn, "quellen", lambda *a, **k: [_bav()])
    monkeypatch.setattr(person, "angaben", lambda *a, **k: {
        "geburtsdatum": date(1980, 7, 15), "krankenversicherung": "",
        "rente_ab_alter": 67, "aufhoeren_ab_alter": 60})
    TestClient(app).get("/renten")
    assert aufgerufen and all(ende == AUFHOEREN for ende in aufgerufen)


def test_the_reduction_is_named_only_where_it_is_entered(tmp_path):
    """Befund 5: ohne Eintrag wird keine Kuerzung behauptet, auch fuer andere Renten."""
    q = rn.Quelle(id="andere", name="Private Rente", art="rente", cents=100_000,
                  kaufkraft="nominal")
    [p] = jm._rentenposten([q], 2048, 0, 0.0, 0.0, beginn_von=lambda _q: date(2047, 8, 1),
                           fehlend=7.0)
    assert "ohne Kürzung" not in p.herleitung
    assert "kuerzung_je_fehlendem_jahr" not in p.herleitung


def test_the_luecke_text_says_the_target_leaves_out_the_years_before_the_pension(conn):
    """Befund 6: Der Rechenweg sagt, dass das Ziel die Jahre bis zum Rentenbeginn nicht enthaelt."""
    from finos.forecast import rentenluecke as rl

    mit = _eingaben(conn, aufhoer=AUFHOEREN)
    ohne = _eingaben(conn, aufhoer=None)
    weg_mit = rl.rechnen(jm.rechnen(mit, end_year=2070), mit)
    weg_ohne = rl.rechnen(jm.rechnen(ohne, end_year=2070), ohne)
    assert any("Aufhören" in z and "nicht enthalten" in z for z in weg_mit.rechenweg)
    assert not any("nicht enthalten" in z for z in weg_ohne.rechenweg)


# --- Krankenversicherung und Entnahmesteuer (Ticket 003). Erfundene, runde Zahlen. ---

def _mit(e, **annahmen):
    return dataclasses.replace(e, annahmen=dataclasses.replace(e.annahmen, **annahmen))


def _kv_posten(lauf, year):
    return [p for p in _jahr(lauf, year).posten["fixkosten"]
            if p.label.startswith("Krankenversicherung")]


def test_without_the_two_assumptions_no_number_changes(conn):
    e = _eingaben(conn, aufhoer=AUFHOEREN)
    ohne = jm.rechnen(e, end_year=2050)
    leer = jm.rechnen(_mit(e, entnahmesteuer=0.0), end_year=2050)
    assert [y.closing_cents for y in ohne.years] == [y.closing_cents for y in leer.years]
    assert not any(_kv_posten(ohne, y.year) for y in ohne.years)


def test_the_insurance_is_booked_by_the_month_from_the_stop_to_the_pension(conn):
    e = _mit(_eingaben(conn, aufhoer=AUFHOEREN), inflation=0.0,
             krankenversicherung_cents=1_200_000)
    lauf = jm.rechnen(e, end_year=2050)

    def kv(year):
        return sum(p.cents for p in _kv_posten(lauf, year))

    assert kv(2039) == 0
    assert kv(2040) == -500_000      # Aug bis Dez: 5/12 von 1.200.000
    assert kv(2041) == -1_200_000
    assert kv(2047) == -700_000      # Jan bis Jul bis zum Rentenbeginn: 7/12
    assert kv(2048) == 0


def test_the_insurance_follows_inflation_from_the_measuring_year(conn):
    e = _mit(_eingaben(conn, aufhoer=AUFHOEREN), inflation=0.02,
             krankenversicherung_cents=1_200_000)
    lauf = jm.rechnen(e, end_year=2050)
    spaet = sum(p.cents for p in _kv_posten(lauf, 2041))
    # 2041 liegt rund fuenfzehn Jahre nach dem Messjahr: mehr als nominal, aber nicht beliebig.
    assert -1_200_000 * 1.02 ** 16 < spaet < -1_200_000 * 1.02 ** 14


def test_without_a_stop_there_is_no_work_gap_to_insure(conn):
    e = _mit(_eingaben(conn, aufhoer=None), krankenversicherung_cents=1_200_000)
    lauf = jm.rechnen(e, end_year=2050)
    assert not any(_kv_posten(lauf, y.year) for y in lauf.years)


def test_the_withdrawal_tax_does_not_change_the_yearly_projection(conn):
    """Verkaufsgewinne tragen die Kapitalertragsteuer schon; die Pauschale zaehlte sie doppelt."""
    e = _eingaben(conn, aufhoer=AUFHOEREN)
    ohne = jm.rechnen(e, end_year=2050)
    mit = jm.rechnen(_mit(e, entnahmesteuer=0.25), end_year=2050)
    assert [y.closing_cents for y in ohne.years] == [y.closing_cents for y in mit.years]


def test_the_pension_gap_grosses_the_withdrawal_up_and_names_both_costs(conn):
    from finos.forecast import rentenluecke as rl

    e = _mit(_eingaben(conn, aufhoer=AUFHOEREN), krankenversicherung_cents=1_200_000)
    lauf = jm.rechnen(e, end_year=2050)
    ohne = rl.rechnen(lauf, _mit(e, entnahmesteuer=None, krankenversicherung_cents=None))
    mit = rl.rechnen(lauf, _mit(e, entnahmesteuer=0.25))
    netto = mit.bedarf_cents - mit.einnahmen_cents
    assert netto > 0, "die Rechnung braucht eine Lücke, sonst prueft sie nichts"
    assert mit.kapital_cents == rl.kapitalbedarf(round(netto / 0.75), mit.jahre, mit.rendite,
                                                 mit.inflation, mit.aufbrauchen)
    assert mit.kapital_cents > ohne.kapital_cents
    text = "\n".join(mit.rechenweg)
    assert "Entnahmesteuer 25,00 %" in text
    assert "Krankenversicherung von" in text
    assert "Krankenversicherung" not in "\n".join(ohne.rechenweg)


def test_the_gap_costs_are_not_counted_twice_in_the_pension_years(conn):
    """Ab Rentenbeginn deckt der Abzug auf die Renten die KV; die Buchung endet."""
    e = _mit(_eingaben(conn, aufhoer=AUFHOEREN), inflation=0.0,
             krankenversicherung_cents=1_200_000)
    lauf = jm.rechnen(e, end_year=2050)
    assert all(not _kv_posten(lauf, y) for y in range(2048, 2051))


@pytest.mark.parametrize("wert, erwartet", [
    (None, None), ("", None), (True, None), (12.5, None), (-5, None), ("viel", None),
    (0, 0), (1_200_000, 1_200_000)])
def test_the_insurance_reads_only_whole_non_negative_amounts(tmp_path, wert, erwartet):
    from finos import assumptions as ann

    datei = tmp_path / "assumptions.yaml"
    datei.write_text(yaml.safe_dump({"ruhestand": {"krankenversicherung_pa_cents": wert}}),
                     encoding="utf-8")
    assert ann.krankenversicherung_pa_cents(datei) == erwartet


@pytest.mark.parametrize("wert, erwartet", [
    (None, None), (True, None), (-0.1, None), (1.0, None), ("x", None),
    (0.0, 0.0), (0.25, 0.25)])
def test_the_withdrawal_tax_reads_only_a_share_below_one(tmp_path, wert, erwartet):
    from finos import assumptions as ann

    datei = tmp_path / "assumptions.yaml"
    datei.write_text(yaml.safe_dump({"ruhestand": {"entnahmesteuer": wert}}), encoding="utf-8")
    assert ann.entnahmesteuer(datei) == erwartet


def test_neither_assumption_has_a_default_and_both_may_stay_empty(tmp_path):
    """Keine Vorgabe im Code: nicht gesetzt ist nicht null. Beide stehen auf /annahmen (010),
    und leer lassen oder leeren ist erlaubt."""
    from finos import assumptions as ann

    datei = tmp_path / "assumptions.yaml"
    datei.write_text("ruhestand: {}\n", encoding="utf-8")
    assert ann.krankenversicherung_pa_cents(datei) is None
    assert ann.entnahmesteuer(datei) is None
    assert "krankenversicherung_pa_cents" not in ann.VORGABEN
    assert "entnahmesteuer" not in ann.VORGABEN
    assert "krankenversicherung_pa_cents" in ann.UEBERSCHREIBBAR
    assert "entnahmesteuer" in ann.UEBERSCHREIBBAR
    assert {"krankenversicherung_pa_cents", "entnahmesteuer"} <= ann.OPTIONAL


def _mit_pkv(e, cents=-600_000):
    """Die gemessene Krankenversicherung (`versicherung/pkv`) im Basisblock, je Jahr."""
    basis = {**e.base, "fixkosten": {**e.base.get("fixkosten", {}), "versicherung/pkv": cents}}
    return dataclasses.replace(e, base=basis)


def _pkv(lauf, year):
    return sum(p.cents for p in _jahr(lauf, year).posten["fixkosten"]
               if p.label == "versicherung/pkv")


def test_the_measured_premium_stops_in_the_gap_and_returns_at_the_pension(conn):
    """Mit Krankenversicherung ohne Arbeit zahlt die Gap-Zeit nur diese Zahl, nicht zusaetzlich
    die gemessene Praemie. Vor dem Aufhoeren und ab Rentenbeginn bleibt die Messung wie sie war."""
    e = _mit_pkv(_mit(_eingaben(conn, aufhoer=AUFHOEREN), inflation=0.0,
                      krankenversicherung_cents=1_200_000))
    lauf = jm.rechnen(e, end_year=2050)
    assert _pkv(lauf, 2039) == -600_000
    assert _pkv(lauf, 2040) == -350_000     # Aug bis Dez gehen weg: 7/12 bleiben
    assert _pkv(lauf, 2041) == 0
    assert _pkv(lauf, 2046) == 0
    assert _pkv(lauf, 2047) == -250_000     # Jan bis Jul gehen weg: 5/12 bleiben
    assert _pkv(lauf, 2048) == -600_000


def test_an_entered_zero_premium_leaves_no_measured_premium_in_the_gap(conn):
    """Eine eingetragene Null sagt: in der Luecke kostet die Krankenversicherung nichts."""
    e = _mit_pkv(_mit(_eingaben(conn, aufhoer=AUFHOEREN), inflation=0.0,
                      krankenversicherung_cents=0))
    lauf = jm.rechnen(e, end_year=2050)
    assert _pkv(lauf, 2041) == 0
    assert _pkv(lauf, 2040) == -350_000     # Jan bis Jul vor dem Aufhoeren bleiben
    assert not any(_kv_posten(lauf, y.year) for y in lauf.years)


def test_without_the_insurance_assumption_the_measured_premium_is_unchanged(conn):
    e = _mit_pkv(_mit(_eingaben(conn, aufhoer=AUFHOEREN), inflation=0.0))
    lauf = jm.rechnen(e, end_year=2050)
    assert all(_pkv(lauf, y) == -600_000 for y in (2040, 2041, 2046, 2047))


def test_the_rechenweg_says_the_measured_premium_is_replaced_in_the_gap(conn):
    from finos.forecast import rentenluecke as rl

    e = _mit_pkv(_mit(_eingaben(conn, aufhoer=AUFHOEREN),
                      krankenversicherung_cents=1_200_000))
    lauf = jm.rechnen(e, end_year=2050)
    text = "\n".join(rl.rechnen(lauf, e).rechenweg)
    assert "gemessenen Krankenversicherung" in text
    assert "versicherung/pkv" in text


@pytest.mark.parametrize("wert", [float("inf"), float("-inf"), float("nan"), "1200000", 12.5])
def test_the_insurance_refuses_non_finite_and_non_whole_values(tmp_path, wert):
    from finos import assumptions as ann

    datei = tmp_path / "assumptions.yaml"
    datei.write_text(yaml.safe_dump({"ruhestand": {"krankenversicherung_pa_cents": wert}}),
                     encoding="utf-8")
    assert ann.krankenversicherung_pa_cents(datei) is None


@pytest.mark.parametrize("wert", ["0.25", float("inf"), float("nan")])
def test_the_withdrawal_tax_refuses_quoted_and_non_finite_values(tmp_path, wert):
    from finos import assumptions as ann

    datei = tmp_path / "assumptions.yaml"
    datei.write_text(yaml.safe_dump({"ruhestand": {"entnahmesteuer": wert}}), encoding="utf-8")
    assert ann.entnahmesteuer(datei) is None


# ---------------------------------------------- Beitraege in Policen ruhen mit dem Aufhoeren

VERTRAG = "vertrag-x"
POLICE = "police-x"
#: 300 Euro im Monat, 3.600 Euro im Jahr, nominal.
BEITRAG_JAHR = 360_000


def _policenhaus(conn, *, aufhoer, pausen=(), art="kapital"):
    """Eine Police, aus einem Vertrag mit 300 Euro im Monat gespeist, zahlt zum Rentenbeginn aus.
    Keine Inflation, damit die Zahlen rund bleiben; Rente und Police sind die einzigen Quellen.
    `art="rente"` macht aus derselben Police eine Rente mit festem Betrag (Schreiben).
    """
    e0 = jm.eingaben(conn, base_year=2026)
    police = pol.Police(
        konto=POLICE, quelle=POLICE, name="Police X", kosten_pa=0.0, kosten_bekannt=True,
        beginn=BEGINN, beitrag=pol.Beitrag(vertrag=VERTRAG, name="Vertrag X", cents=30_000,
                                           takt=1, termin=date(2030, 1, 1), pausen=pausen))
    quelle = rn.Quelle(id=POLICE, name="Police X", art=art, cents=1, kaufkraft="nominal",
                       konto=POLICE, ab=BEGINN, kosten_pa=0.0, beitrag=VERTRAG)
    ende = date(2047, 7, 1)            # letzter Beitragsmonat vor der Auszahlung
    planzeilen = dataclasses.replace(
        e0.planzeilen, verkaeufe=(), messungen={},
        beitraege=({"id": VERTRAG, "name": "Vertrag X", "police": "Police X",
                    "block": "fixkosten", "jahr": BEITRAG_JAHR},),
        enden=({"id": VERTRAG, "name": "Vertrag X", "block": "fixkosten", "ende": ende,
                "cents": BEITRAG_JAHR, "police": "Police X", "auszahlung": BEGINN,
                "nominal": True, "pausen": pausen, "jahr": BEITRAG_JAHR, "gedeckelt": False,
                "monate": 12, "buchungen": 12, "rest": 0, "takt": []},))
    return dataclasses.replace(
        e0, geburtsdatum=date(1980, 7, 15), rentenbeginn=BEGINN, aufhoer=aufhoer,
        rentenquellen=(quelle,), rentenbeginne={POLICE: BEGINN},
        policen={POLICE: police}, planzeilen=planzeilen,
        base={"fixkosten": {"versicherung/rente": -BEITRAG_JAHR}},
        base_monate={}, base_reihen={},
        annahmen=dataclasses.replace(e0.annahmen, inflation=0.0),
        monat=dataclasses.replace(e0.monat, policen=10_000_00,
                                  policen_je_konto={POLICE: 10_000_00}))


def _vertrag_ausgabe(lauf, year):
    """Die Ausgabe des Vertrags X im Jahr: seine Kategorie in der Basis und ihr Ende (ruht)."""
    return sum(p.cents for p in _jahr(lauf, year).posten["fixkosten"]
               if p.label in ("versicherung/rente", "Vertrag X ruht ab Aufhören"))


def _beitrag_in_police(lauf, year):
    return sum(p.cents for p in _jahr(lauf, year).posten.get("policen_beitrag", []))


def _ruht(lauf, year):
    return [p for p in _jahr(lauf, year).posten["fixkosten"] if "ruht" in p.label]


def test_contributions_into_the_police_stop_with_the_work(conn):
    ohne = jm.rechnen(_policenhaus(conn, aufhoer=None), end_year=2048)
    mit = jm.rechnen(_policenhaus(conn, aufhoer=AUFHOEREN), end_year=2048)
    assert _beitrag_in_police(ohne, 2040) == BEITRAG_JAHR
    # Bis Juli zahlt er noch, ab August nicht mehr: sieben Monate.
    assert _beitrag_in_police(mit, 2040) == 7 * 30_000
    assert _beitrag_in_police(mit, 2041) == 0
    assert _beitrag_in_police(mit, 2046) == 0
    # Die Police zahlt trotzdem zum Rentenbeginn aus: bis 2046 da, 2047 weg.
    assert _jahr(mit, 2046).policen_cents < _jahr(ohne, 2046).policen_cents
    assert _jahr(mit, 2046).policen_cents > 0 == _jahr(mit, 2047).policen_cents


def test_the_expense_for_the_contribution_stops_in_the_stop_month(conn):
    ohne = jm.rechnen(_policenhaus(conn, aufhoer=None), end_year=2048)
    mit = jm.rechnen(_policenhaus(conn, aufhoer=AUFHOEREN), end_year=2048)
    assert _vertrag_ausgabe(ohne, 2040) == -BEITRAG_JAHR
    # Aug bis Dez zaehlen nicht mehr als Ausgabe: 5/12 kommen zurueck.
    assert _vertrag_ausgabe(mit, 2040) == -BEITRAG_JAHR + 150_000
    assert _vertrag_ausgabe(mit, 2041) == 0
    assert _vertrag_ausgabe(mit, 2046) == 0
    # Ohne Aufhoeren bleibt die Ausgabe bis zur Auszahlung, wie sie war.
    assert _vertrag_ausgabe(ohne, 2041) == -BEITRAG_JAHR


def test_the_rechenweg_says_from_which_month_the_contributions_pause(conn):
    mit = jm.rechnen(_policenhaus(conn, aufhoer=AUFHOEREN), end_year=2048)
    [post] = _ruht(mit, 2040)
    assert post.label == "Vertrag X ruht ab Aufhören"
    assert "Beiträge ruhen ab 08/2040" in post.herleitung
    assert "Police X zahlt 08/2047 aus" in post.herleitung


def test_a_fixed_pension_from_a_letter_keeps_paying_its_contributions(conn):
    """Eine Rente mit festem Betrag aus einem Schreiben: Pausieren spart Beitraege ohne Kosten,
    also ruhen nur Kapitalquellen. Die Rente zahlt ihre Beitraege bis zum Rentenbeginn weiter.
    """
    e = _policenhaus(conn, aufhoer=AUFHOEREN, art="rente")
    assert jm._beitraege_ruhen(e).policen == e.policen
    assert jm._beitraege_ruhen(e).planzeilen.enden == e.planzeilen.enden
    mit = jm.rechnen(e, end_year=2048)
    assert _beitrag_in_police(mit, 2040) == BEITRAG_JAHR
    assert _beitrag_in_police(mit, 2041) == BEITRAG_JAHR
    assert _ruht(mit, 2040) == []


def test_without_a_stop_date_nothing_is_paused(conn):
    e = _policenhaus(conn, aufhoer=None)
    assert jm._beitraege_ruhen(e) is e
    lauf = jm.rechnen(e, end_year=2048)
    assert _ruht(lauf, 2040) == [] and _ruht(lauf, 2041) == []
    assert _vertrag_ausgabe(lauf, 2041) == -BEITRAG_JAHR


def test_the_stop_is_applied_when_the_stop_date_is_varied_afterwards(conn):
    """Die Suche nach dem fruehesten Aufhoeren setzt `aufhoer` per replace: dieselbe Rechnung."""
    e = _policenhaus(conn, aufhoer=None)
    gesetzt = jm.rechnen(dataclasses.replace(e, aufhoer=AUFHOEREN), end_year=2048)
    direkt = jm.rechnen(_policenhaus(conn, aufhoer=AUFHOEREN), end_year=2048)
    assert _beitrag_in_police(gesetzt, 2041) == _beitrag_in_police(direkt, 2041) == 0
    assert _vertrag_ausgabe(gesetzt, 2041) == _vertrag_ausgabe(direkt, 2041) == 0


def test_a_wegfall_that_already_pauses_the_contribution_is_not_subtracted_twice(conn):
    """Eine Wegfall-Zeile setzt den Beitrag schon aus: der Abzug kommt von dort, nur einmal."""
    e = _policenhaus(conn, aufhoer=AUFHOEREN, pausen=((date(2030, 1, 1), None),))
    lauf = jm.rechnen(e, end_year=2048)
    assert _ruht(lauf, 2040) == [] and _ruht(lauf, 2041) == []
    assert _beitrag_in_police(lauf, 2040) == 0

"""Rentenquellen: Herleitung in renten.yaml, Betrag und Stand aus dem
Monatsabschluss. Alle Quellen hier sind erfunden."""

from __future__ import annotations

from datetime import date

import pytest
import yaml

from finctl import renten

BASIS = """renten:
  - id: drv
    name: Gesetzliche Rente
    art: rente
    kaufkraft: heute
    cents: 150000
    ab: 2050-01
    stand: 2026-02-01
    # Die Herleitung, die kein Klick loeschen darf.
    herleitung: Renteninformation.
  - id: police
    name: Fondspolice
    art: kapital
    kaufkraft: nominal
    cents: 5000000
    ab: 2045-06
"""


def _config(tmp_path):
    (tmp_path / "renten.yaml").write_text(BASIS, encoding="utf-8")
    return tmp_path


def test_todays_money_is_grown_to_the_start_nominal_stays(tmp_path):
    """Die DRV rechnet ohne Rentenanpassungen, eine Standmitteilung meist
    nominal. Gewandelt wird beim Rechnen, nicht in der Quelle."""
    drv, police = renten.quellen(_config(tmp_path))
    assert renten.nominal_cents(drv, 2026, 0.02) == 150000
    # 24 Jahre bei 2 %: Faktor 1,61.
    assert renten.nominal_cents(drv, 2050, 0.02) == round(150000 * 1.02 ** 24)
    assert renten.nominal_cents(police, 2045, 0.02) == 5000000


def test_a_letter_is_current_in_its_year(tmp_path):
    drv, police = renten.quellen(_config(tmp_path))
    assert drv.aktuell(date(2026, 9, 1)) and not drv.aktuell(date(2027, 1, 1))
    assert not police.aktuell(date(2026, 9, 1))      # ohne Stand


def test_the_monthly_close_writes_only_what_differs(tmp_path):
    cfg = _config(tmp_path)
    renten.setzen("drv", {"cents": 150000, "stand": "2026-03-01"}, cfg)
    roh = yaml.safe_load((cfg / "renten_custom.yaml").read_text(encoding="utf-8"))
    assert roh["renten"] == {"drv": {"stand": "2026-03-01"}}
    renten.setzen("drv", {"cents": 160000}, cfg)
    drv = renten.quellen(cfg)[0]
    assert (drv.cents, drv.stand, drv.eigen) == (160000, date(2026, 3, 1), True)
    renten.setzen("drv", {"entfernen": True}, cfg)
    drv = renten.quellen(cfg)[0]
    assert (drv.cents, drv.eigen) == (150000, False)
    assert "Die Herleitung" in (cfg / "renten.yaml").read_text(encoding="utf-8")


def test_without_its_own_date_a_pension_starts_with_retirement(tmp_path, monkeypatch):
    from finctl import person

    monkeypatch.setattr(person, "rentenbeginn", lambda: date(2061, 3, 1))
    q = renten.Quelle(id="x", name="x", art="rente", cents=1)
    assert renten.beginn(q) == date(2061, 3, 1)


def test_a_start_that_is_handed_in_is_not_read_again(monkeypatch):
    """Wer viele Quellen fragt, liest den Rentenbeginn einmal -- auch wenn er
    fehlt: `None` ist eine Antwort, kein Grund, noch einmal zu lesen."""
    from finctl import person

    def verboten():
        raise AssertionError("der Rentenbeginn wurde noch einmal gelesen")

    monkeypatch.setattr(person, "rentenbeginn", verboten)
    ohne = renten.Quelle(id="x", name="x", art="rente", cents=1)
    mit = renten.Quelle(id="y", name="y", art="rente", cents=1, ab=date(2050, 1, 1))
    assert renten.beginn(ohne, date(2061, 3, 1)) == date(2061, 3, 1)
    assert renten.beginn(ohne, None) is None
    assert renten.beginn(mit, date(2061, 3, 1)) == date(2050, 1, 1)


@pytest.mark.parametrize("felder", [{"cents": -1}, {"stand": "2999-01-01"}])
def test_wrong_input_is_refused(tmp_path, felder):
    with pytest.raises(ValueError):
        renten.setzen("drv", felder, _config(tmp_path))


def test_the_payout_start_is_chosen_in_the_monthly_close(tmp_path):
    """Eine Police zahlt oft wahlweise ab 62 oder ab 67: das "Bezug ab" traegt
    man selbst ein. Leer heisst Rentenbeginn aus der Einrichtung."""
    cfg = _config(tmp_path)
    renten.setzen("police", {"ab": "2050-02"}, cfg)
    assert renten.quellen(cfg)[1].ab == date(2050, 2, 1)
    renten.setzen("police", {"ab": ""}, cfg)
    assert renten.quellen(cfg)[1].ab == date(2045, 6, 1)
    with pytest.raises(ValueError):
        renten.setzen("police", {"ab": "62"}, cfg)


# -------------------------------------------------- anlegen, Effektivkosten

def test_a_newcomer_creates_a_pension_without_any_file(tmp_path):
    """Ohne renten.yaml: angelegt wird im Overlay, immer nominal."""
    kennung = renten.anlegen({"name": "Gesetzliche Rente", "art": "rente",
                              "cents": 150_000}, tmp_path)
    [q] = renten.quellen(tmp_path)
    assert (q.id, q.kaufkraft, q.cents, q.angelegt) == (kennung, "nominal", 150_000, True)
    assert kennung == "gesetzliche-rente"


def test_a_created_pension_takes_amount_updates_and_can_be_deleted(tmp_path):
    kennung = renten.anlegen({"name": "Police", "art": "kapital", "cents": 5_000_000,
                              "ab": "2050-01", "kosten_pa": 0.018}, tmp_path)
    renten.setzen(kennung, {"cents": 5_500_000}, tmp_path)
    [q] = renten.quellen(tmp_path)
    assert (q.cents, q.ab, q.kosten_pa) == (5_500_000, date(2050, 1, 1), 0.018)
    renten.loeschen(kennung, tmp_path)
    assert renten.quellen(tmp_path) == []


def test_a_pension_from_the_base_file_is_not_deleted_here(tmp_path):
    with pytest.raises(ValueError):
        renten.loeschen("drv", _config(tmp_path))


def test_two_pensions_with_the_same_name_get_two_ids(tmp_path):
    a = renten.anlegen({"name": "Police", "cents": 1}, tmp_path)
    b = renten.anlegen({"name": "Police", "cents": 1}, tmp_path)
    assert (a, b) == ("police", "police-2")


@pytest.mark.parametrize("felder", [
    {"name": "", "cents": 1}, {"name": "x"}, {"name": "x", "cents": -5},
    {"name": "x", "cents": 1, "art": "lotto"}, {"name": "x", "cents": 1, "ab": "2050"},
    {"name": "x", "cents": 1, "kosten_pa": 0.5}])
def test_a_pension_with_wrong_input_is_refused(tmp_path, felder):
    with pytest.raises(ValueError):
        renten.anlegen(felder, tmp_path)


def test_costs_are_set_and_cleared_on_an_existing_source(tmp_path):
    cfg = _config(tmp_path)
    renten.setzen("drv", {"kosten_pa": 0.015}, cfg)
    assert renten.quellen(cfg)[0].kosten_pa == 0.015
    renten.setzen("drv", {"kosten_pa": ""}, cfg)
    assert renten.quellen(cfg)[0].kosten_pa is None


def test_costs_above_the_threshold_are_flagged_on_the_monthly_close(monkeypatch):
    from finctl import assumptions as ann
    from finctl.web.routen import auswertung

    teuer = renten.Quelle(id="p", name="Police", art="kapital", cents=1, kosten_pa=0.02)
    guenstig = renten.Quelle(id="q", name="Fonds", art="kapital", cents=1, kosten_pa=0.01)
    monkeypatch.setattr(renten, "quellen", lambda *a, **k: [teuer, guenstig])
    monkeypatch.setattr(ann, "kostenschwelle_pa", lambda *a, **k: 0.013)

    class P:
        gruppe = "renten"

        def __init__(self, schluessel):
            self.schluessel = schluessel

    zeilen = auswertung._rentenzeilen([P("p"), P("q")])
    assert [z["kosten_hoch"] for z in zeilen] == [True, False]


# --------------------------------------------------------------- /renten

def test_the_pension_page_is_the_one_place_to_maintain_them(monkeypatch):
    """Anlegen und Pflegen auf /renten; der Monatsabschluss prueft nur und
    fuehrt hierher -- zwei Felder fuer einen Betrag laufen auseinander."""
    from fastapi.testclient import TestClient

    from finctl import module
    from finctl.web.server import app

    if not module.seite_an("/renten"):
        pytest.skip("Prognose ist ausgeschaltet")
    q = renten.Quelle(id="erfunden", name="Erfundene Rente", art="rente", cents=123_400,
                      kosten_pa=0.02)
    monkeypatch.setattr(renten, "quellen", lambda *a, **k: [q])
    client = TestClient(app)
    seite = client.get("/renten").text
    assert 'id="rente-erfunden"' in seite and 'id="rente-neu"' in seite
    assert "⚠" in seite.split('id="rente-erfunden"')[1].split("</tr>")[0]

    abschluss = client.get("/monatsabschluss").text
    zeile = abschluss.split('id="pos-rente-erfunden"')[1].split("</tr>")[0]
    assert 'href="/renten#rente-erfunden"' in zeile
    assert 'data-feld="wert"' not in zeile, "im Monatsabschluss nur lesen"
    assert 'id="rente-neu"' not in abschluss


def test_without_any_pension_the_page_opens_the_form(monkeypatch):
    from fastapi.testclient import TestClient

    from finctl import module
    from finctl.web.server import app

    if not module.seite_an("/renten"):
        pytest.skip("Prognose ist ausgeschaltet")
    monkeypatch.setattr(renten, "quellen", lambda *a, **k: [])
    seite = TestClient(app).get("/renten").text
    assert '<details class="klapp" id="rente-neu" open>' in seite


# ------------------------------------------- Beitrag und Pruefwert einer Police

VERTRAEGE = """versicherungen:
  - id: police-beitrag
    name: Beitrag Fondspolice
    kategorie: versicherung/rente
    konto: giro
    betrag: -150.00
    takt: 1
    faellig: 2026-10-01
"""
ABOS = """abos:
  - id: abo-beitrag
    name: Beitrag Kapitalpolice
    kategorie: versicherung/rente
    konto: giro
    betrag_cents: -9000
    takt: 3
    faellig: 2026-10-01
"""


def _police(tmp_path, zusatz: str):
    (tmp_path / "renten.yaml").write_text(
        "renten:\n  - id: police\n    name: Fondspolice\n    art: kapital\n"
        "    cents: 5000000\n    ab: 2045-06\n    konto: police\n" + zusatz,
        encoding="utf-8")
    return tmp_path


def test_a_source_without_the_new_fields_has_none(tmp_path):
    [q] = renten.quellen(_police(tmp_path, ""))
    assert (q.beitrag, q.pruefwert) == (None, None)


def test_the_contribution_names_a_contract_from_either_contract_file(tmp_path):
    (tmp_path / "versicherungen.yaml").write_text(VERTRAEGE, encoding="utf-8")
    (tmp_path / "abos.yaml").write_text(ABOS, encoding="utf-8")
    [q] = renten.quellen(_police(tmp_path, "    beitrag: police-beitrag\n"))
    assert q.beitrag == "police-beitrag"
    [q] = renten.quellen(_police(tmp_path, "    beitrag: abo-beitrag\n"))
    assert q.beitrag == "abo-beitrag"


def test_a_contract_that_only_the_page_file_knows_is_found(tmp_path):
    (tmp_path / "versicherungen_custom.yaml").write_text(
        "versicherungen:\n  eigen:\n    name: Eigener Beitrag\n"
        "    kategorie: versicherung/rente\n    konto: giro\n    betrag_cents: -5000\n"
        "    takt: 1\n    faellig: 2026-10-01\n", encoding="utf-8")
    [q] = renten.quellen(_police(tmp_path, "    beitrag: eigen\n"))
    assert q.beitrag == "eigen"


def test_an_unknown_contract_is_an_error_not_a_silent_zero(tmp_path):
    (tmp_path / "versicherungen.yaml").write_text(VERTRAEGE, encoding="utf-8")
    with pytest.raises(ValueError, match=r"police.*gibt-es-nicht"):
        renten.quellen(_police(tmp_path, "    beitrag: gibt-es-nicht\n"))


def test_a_contract_in_neither_file_exists_for_a_source_without_files(tmp_path):
    with pytest.raises(ValueError, match="kein Vertrag"):
        renten.quellen(_police(tmp_path, "    beitrag: police-beitrag\n"))


def test_the_contract_files_are_not_read_without_a_contribution(tmp_path):
    (tmp_path / "versicherungen.yaml").write_text("versicherungen: [kaputt", encoding="utf-8")
    [q] = renten.quellen(_police(tmp_path, ""))
    assert q.beitrag is None


def test_the_check_value_reads_rate_amount_and_month(tmp_path):
    [q] = renten.quellen(_police(
        tmp_path, "    pruefwert: {satz: 0.06, cents: 12000000, zum: 2056-02}\n"))
    assert q.pruefwert == renten.Pruefwert(satz=0.06, cents=12_000_000, zum=date(2056, 2, 1))


@pytest.mark.parametrize("zusatz", ["{cents: 12000000, zum: 2056-02}",
                                    "{satz: , cents: 12000000, zum: 2056-02}"])
def test_the_check_value_may_come_without_a_rate(tmp_path, zusatz):
    [q] = renten.quellen(_police(tmp_path, f"    pruefwert: {zusatz}\n"))
    assert q.pruefwert == renten.Pruefwert(satz=None, cents=12_000_000, zum=date(2056, 2, 1))


@pytest.mark.parametrize("pruefwert", [
    "{satz: 0.06, cents: 12000000}", "{satz: 0.06, zum: 2056-02}", "{zum: 2056-02}",
    "{cents: 12000000}", "{cents: 12000000, zum: 2056-02, satz: x}",
    "{satz: 0.06, cents: -1, zum: 2056-02}", "{satz: 0.06, cents: 1, zum: bald}",
    "{cents: -1, zum: 2056-02}", "{cents: eins, zum: 2056-02}", "{cents: 1, zum: bald}",
    "{satz: 0.9, cents: 1, zum: 2056-02}", "5"])
def test_a_check_value_with_a_missing_or_wrong_field_is_an_error(tmp_path, pruefwert):
    with pytest.raises(ValueError, match="pruefwert"):
        renten.quellen(_police(tmp_path, f"    pruefwert: {pruefwert}\n"))


def test_the_overlay_may_replace_the_check_value_field_by_field(tmp_path):
    cfg = _police(tmp_path, "    pruefwert: {satz: 0.06, cents: 1, zum: 2056-02}\n")
    (cfg / "renten_custom.yaml").write_text(
        "renten:\n  police:\n    pruefwert: {satz: 0.04, cents: 2, zum: 2057-02}\n",
        encoding="utf-8")
    [q] = renten.quellen(cfg)
    assert (q.pruefwert.satz, q.pruefwert.cents) == (0.04, 2)

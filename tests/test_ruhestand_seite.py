"""Ruhestand-Eingaben auf /annahmen (Ticket 010): Krankenversicherung ohne Arbeit und
Entnahmesteuer als Stellschrauben. Leer heisst nicht gesetzt, nie null.

Alle Zahlen sind erfunden und rund. Die Datei ist die Testkopie des Musterhaushalts.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient

import yaml

from finos import assumptions as ann
from finos.web.basis import stueck
from finos.web.routen import annahmen as seite
from finos.web.routen.ziele import _fruehestes_alter_text
from finos.web.server import app

client = TestClient(app)
KV = "krankenversicherung_pa_cents"
ENTNAHME = "entnahmesteuer"


@pytest.fixture
def datei():
    """Die Datei der Annahmen, wie sie vorher stand; danach wieder so."""
    pfad = ann.PATH
    vorher = pfad.read_bytes()
    yield pfad
    pfad.write_bytes(vorher)
    ann.reset_cache()


def _setzen(key: str, text: str):
    return client.post("/api/setting", json={"key": key, "text": text})


def test_both_fields_are_on_the_page_with_anchors_and_their_period(datei):
    _setzen(KV, "")
    _setzen(ENTNAHME, "")
    seite = client.get("/annahmen").text
    assert 'id="a-krankenversicherung_pa_cents"' in seite
    assert 'id="a-entnahmesteuer"' in seite
    assert "Krankenversicherung ohne Arbeit, je Jahr" in seite
    assert "Steuer auf Entnahmen im Ruhestand" in seite


def test_an_empty_field_stays_unset_and_is_never_saved_as_zero(datei):
    _setzen(KV, "")
    _setzen(ENTNAHME, "")
    seite = client.get("/annahmen").text
    # Das Feld zeigt nichts, keine 0,00.
    for key in (KV, ENTNAHME):
        feld = re.search(rf'id="a-{key}".*?value="([^"]*)"', seite, re.S)
        assert feld and feld.group(1) == "", key
    vorher = datei.read_bytes()
    # Speichern ohne Eingabe bleibt ohne Wirkung.
    assert _setzen(KV, "").status_code == 200
    assert _setzen(ENTNAHME, "").status_code == 200
    assert datei.read_bytes() == vorher
    assert ann.in_datei(KV) is None and ann.in_datei(ENTNAHME) is None
    assert ann.krankenversicherung_pa_cents() is None and ann.entnahmesteuer() is None


def test_an_amount_per_year_is_stored_in_cents_and_can_be_cleared(datei):
    assert _setzen(KV, "1.200,00").status_code == 200
    ann.reset_cache()
    assert ann.in_datei(KV) == 120_000
    assert ann.krankenversicherung_pa_cents() == 120_000
    assert _setzen(KV, "").status_code == 200
    ann.reset_cache()
    assert ann.in_datei(KV) is None
    assert ann.krankenversicherung_pa_cents() is None


def test_a_withdrawal_tax_is_stored_as_a_share_and_refuses_out_of_range(datei):
    assert _setzen(ENTNAHME, "25").status_code == 200
    ann.reset_cache()
    assert ann.in_datei(ENTNAHME) == pytest.approx(0.25)
    assert ann.entnahmesteuer() == pytest.approx(0.25)
    vorher = datei.read_bytes()
    for text in ("150", "-5", "100"):
        assert _setzen(ENTNAHME, text).status_code == 400, text
    assert datei.read_bytes() == vorher
    assert _setzen(ENTNAHME, "").status_code == 200
    ann.reset_cache()
    assert ann.entnahmesteuer() is None


def test_a_negative_insurance_amount_is_refused(datei):
    vorher = datei.read_bytes()
    assert _setzen(KV, "-100").status_code == 400
    assert datei.read_bytes() == vorher


def test_a_text_in_a_number_field_of_the_file_shows_as_unset(datei):
    """Die Datei von Hand mit Text in den Zahlen: die Seite zeigt leer, wie die Loader es lesen,
    und stuerzt nicht ab."""
    from finos.dateien import yaml_lesen
    spec = yaml_lesen(datei)
    spec.setdefault("ruhestand", {}).update({ENTNAHME: "0,2", KV: "abc"})
    datei.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    ann.reset_cache()
    antwort = client.get("/annahmen")
    assert antwort.status_code == 200
    assert seite._feldtext("prozent", "0,2") == ""
    assert seite._feldtext("euro", "abc") == ""
    assert ann.entnahmesteuer(datei) is None and ann.krankenversicherung_pa_cents(datei) is None


def test_a_400_digit_amount_is_refused_not_a_server_error(datei):
    vorher = datei.read_bytes()
    antwort = client.post("/api/setting", content='{"key": "%s", "value": %s}' % (KV, "9" * 400),
                          headers={"content-type": "application/json"})
    assert antwort.status_code == 400
    assert datei.read_bytes() == vorher


def test_the_missing_insurance_warning_links_to_the_field():
    ergebnis = {"fehlt": False, "rentenbeginn": date(2047, 8, 1), "vorbei": False,
                "kv_fehlt": True, "spalten": []}
    text = _fruehestes_alter_text(ergebnis)
    [warnung, _] = text["hinweise"]
    assert warnung["warn"] is True
    assert warnung["href"] == "/annahmen#a-krankenversicherung_pa_cents"
    html = stueck("_fruehestes_alter.html", **text)
    assert 'href="/annahmen#a-krankenversicherung_pa_cents"' in html


def test_the_rentenluecke_card_links_both_fields():
    assert "/annahmen#a-entnahmesteuer" in client.get("/ziele").text

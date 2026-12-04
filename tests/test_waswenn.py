"""„Was wäre wenn“ auf /planung rechnet mit angehakten Klammern und speichert nichts."""

from __future__ import annotations

from fastapi.testclient import TestClient

from finos.forecast import szenarien
from finos.pfade import CONFIG_DIR
from finos.web.server import app

client = TestClient(app)

SPEC = {"szenarien": [
    {"id": "pflicht", "name": "Pflicht", "pflicht": True, "zeilen": []},
    {"id": "an", "name": "An", "aktiv": True, "zeilen": []},
    {"id": "aus", "name": "Aus", "zeilen": []},
]}


def _aktiv() -> set[str]:
    return {s.id for s in szenarien.load(SPEC) if s.active} - {szenarien.TEILZEIT_ID}


def test_an_assumption_replaces_the_saved_switches_only_for_its_block():
    assert _aktiv() == {"pflicht", "an"}
    with szenarien.angenommen({"aus"}):
        assert _aktiv() == {"pflicht", "aus"}, "eine Verpflichtung gilt immer"
    assert _aktiv() == {"pflicht", "an"}


def test_the_preview_writes_nothing():
    datei = CONFIG_DIR / "szenarien.yaml"
    vorher = datei.read_bytes() if datei.exists() else None
    antwort = client.get("/planung/was-waere-wenn")
    assert antwort.status_code == 200
    assert (datei.read_bytes() if datei.exists() else None) == vorher


def test_the_planning_page_offers_a_switch_per_optional_bracket():
    seite = client.get("/planung").text
    assert 'id="was-waere-wenn"' in seite and "/planung/was-waere-wenn?" in seite

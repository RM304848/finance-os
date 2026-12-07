"""Hinter dem oeffentlichen Host (`FINOS_BASE_PATH=/finos`): Links, Weiterleitungen,
Formulare, Fetch-Aufrufe, Manifest und Service Worker tragen den Pfad; die Routen bleiben gleich."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from zugang.config import StartupError

import finos.web.server as srv
from finos import basispfad
from finos.web import basis

VORLAGEN = Path(basis.__file__).parent / "templates"


@pytest.fixture
def unter_pfad(monkeypatch):
    monkeypatch.setenv("FINOS_BASE_PATH", "/finos")
    # Die Vorlagen lesen B einmal beim Start; fuer diesen Test setzen wir es neu.
    monkeypatch.setitem(basis.TEMPLATES.env.globals, "B", "/finos")


def test_zu_setzt_den_pfad_nur_vor_pfade(unter_pfad):
    assert basispfad.zu("/konten") == "/finos/konten"
    assert basispfad.zu("/?x=1") == "/finos/?x=1"
    assert basispfad.zu("https://example.test/x") == "https://example.test/x"
    assert basispfad.zu("#jahr-2026") == "#jahr-2026"


def test_ohne_pfad_bleibt_alles(monkeypatch):
    monkeypatch.delenv("FINOS_BASE_PATH", raising=False)
    assert basispfad.zu("/konten") == "/konten"


def test_ungueltiger_pfad_wird_abgelehnt(monkeypatch):
    monkeypatch.setenv("FINOS_BASE_PATH", "finos")
    with pytest.raises(StartupError):
        basispfad.basis()


def test_seite_traegt_den_pfad(unter_pfad):
    html = TestClient(srv.app).get("/monatsabschluss").text
    assert 'href="/finos/handbuch"' in html
    assert 'action="/finos/gefuehl/praeferenz"' in html
    assert 'src="/finos/gefuehl/static/gefuehl-pwa.js"' in html
    assert 'content="/finos"' in html


def test_fetch_aufrufe_tragen_den_pfad(unter_pfad):
    html = TestClient(srv.app).get("/einrichtung").text
    assert "'/finos/api/datenordner'" in html


def test_weiterleitung_der_startseite_traegt_den_pfad(unter_pfad):
    antwort = TestClient(srv.app).get("/", follow_redirects=False)
    assert antwort.status_code == 307
    assert antwort.headers["location"] == "/finos/monatsabschluss"


def test_zusammengelegte_seite_leitet_mit_pfad_um(unter_pfad):
    antwort = TestClient(srv.app).get("/kontenregister", follow_redirects=False)
    assert antwort.status_code == 307
    assert antwort.headers["location"] == "/finos/einrichtung#konten"


def test_darstellung_kehrt_mit_pfad_zurueck(unter_pfad):
    antwort = TestClient(srv.app).post("/gefuehl/praeferenz",
                                       data={"modus": "Hell", "weiter": "/konten"},
                                       follow_redirects=False)
    assert antwort.status_code == 303
    assert antwort.headers["location"] == "/finos/konten"


def test_handbuch_links_tragen_den_pfad(unter_pfad):
    html = TestClient(srv.app).get("/handbuch").text
    assert 'href="/finos/kategorien"' in html


def test_manifest_tragen_den_pfad(unter_pfad):
    m = TestClient(srv.app).get("/manifest.webmanifest").json()
    assert m["start_url"] == "/finos/monatsabschluss"
    assert m["scope"] == m["id"] == "/finos/"
    assert all(i["src"].startswith("/finos/statisch/") for i in m["icons"])


def test_service_worker_findet_seine_seite_relativ():
    sw = (srv.STATISCH / "sw.js").read_text(encoding="utf-8")
    assert 'const OFFLINE = "statisch/offline.html";' in sw


def test_vorlagen_schreiben_keine_wurzelpfade_mehr():
    """Jede Adresse, die der Browser bekommt, traegt `{{ B }}`. Ausgenommen sind Zeilen mit
    Jinja-Anweisungen (`{% if x == '/' %}`) und Anhaengsel hinter `+` (`'/entfernen'`).
    """
    funde = []
    for vorlage in sorted(VORLAGEN.rglob("*.html")):
        for nummer, zeile in enumerate(vorlage.read_text(encoding="utf-8").splitlines(), 1):
            if "{%" in zeile:
                continue
            if re.search(r"""(?:href|src|action|formaction|hx-[a-z-]+) ?= ?["']/[^/{]""", zeile) \
                    or re.search(r"""(?<!\+ )(?<!\+)['"`]/[a-z]""", zeile):
                funde.append(f"{vorlage.name}:{nummer}: {zeile.strip()[:80]}")
    assert not funde, "\n".join(funde)

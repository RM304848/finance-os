"""Die Routen der Erinnerung (ADR 0003): Anmeldung wie bei jeder Route, eigene Abos, Testmeldung."""

from __future__ import annotations

import sqlite3
import uuid

import pytest
from zugang_hilfe import PASSWORT, anmelden, client

from finos import anmeldung, push
from finos.web import basis


def _abo() -> dict:
    """Ein Abo mit eigenem Endpunkt, damit kein Test die Geraete eines anderen anfasst."""
    endpunkt = f"https://push.example.test/v1/{uuid.uuid4().hex}"
    return {"endpoint": endpunkt, "keys": {"p256dh": "AAAA", "auth": "BBBB"}}


@pytest.fixture
def zugang(tmp_path, monkeypatch):
    """Die Anmeldung auf einer Kopie des Hauptbuchs dieses Tests. Die gemeinsame Testdatenbank
    bleibt unberuehrt: eine Anmeldung darin trifft alle spaeteren Tests des Prozesses."""
    quelle = sqlite3.connect(basis.DB_PATH)
    kopie = tmp_path / "hauptbuch.sqlite"
    ziel = sqlite3.connect(kopie)
    quelle.backup(ziel)
    ziel.close()
    quelle.close()
    monkeypatch.setattr(basis, "DB_PATH", kopie)
    z = anmeldung.neu(env={}, store=kopie)
    if z.mode != "local":
        z.set_mode("local", name=f"Erster-{uuid.uuid4().hex[:6]}", password=PASSWORT)
    monkeypatch.setattr(anmeldung, "zugang", lambda: z)
    return z


def _eingeloggt(z, rolle: str):
    """Ein Nutzer mit genau dieser Rolle, angemeldet. Namen sind eindeutig je Aufruf."""
    name = f"Muster-{uuid.uuid4().hex[:8]}"
    nid = z.users.create(name, PASSWORT, (rolle,))
    c = client()
    anmelden(c, name)
    return c, nid


@pytest.fixture
def versand(monkeypatch):
    gesendet = []

    def senden(con, abo, nutzlast):
        gesendet.append(nutzlast)
        return True

    monkeypatch.setattr(push, "senden", senden)
    return gesendet


def test_schluessel_braucht_eine_anmeldung(zugang):
    antwort = client().get("/api/push/schluessel")
    assert antwort.status_code == 401


def test_schluessel_gibt_den_oeffentlichen_teil(zugang):
    c, _ = _eingeloggt(zugang, "user")
    antwort = c.get("/api/push/schluessel")
    assert antwort.status_code == 200
    assert antwort.json()["schluessel"]


def test_abo_anmelden_und_wieder_abmelden(zugang, versand):
    c, nid = _eingeloggt(zugang, "user")
    abo = _abo()
    assert c.post("/api/push/abo", json=abo).status_code == 204
    assert push.abos_zaehlen(basis.conn(), nid) == 1
    entfernen = c.request("DELETE", "/api/push/abo", json={"endpoint": abo["endpoint"]})
    assert entfernen.status_code == 204
    assert push.abos_zaehlen(basis.conn(), nid) == 0


def test_testmeldung_geht_an_die_eigenen_geraete(zugang, versand):
    c, _ = _eingeloggt(zugang, "user")
    c.post("/api/push/abo", json=_abo())
    antwort = c.post("/api/push/test", json={})
    assert antwort.status_code == 200
    assert antwort.json() == {"abos": 1, "gesendet": 1}
    assert versand and "Testmeldung" in versand[0]["text"]


def test_ungueltiges_abo_wird_abgewiesen(zugang):
    c, _ = _eingeloggt(zugang, "user")
    antwort = c.post("/api/push/abo", json={"endpoint": "http://push.example.test/x",
                                            "keys": {"p256dh": "AAAA", "auth": "BBBB"}})
    assert antwort.status_code == 422
    assert "fehler" in antwort.json()


def test_der_betreiber_darf_kein_geraet_anmelden(zugang):
    c, _ = _eingeloggt(zugang, "admin")
    assert c.post("/api/push/abo", json=_abo()).status_code == 403


def test_abmelden_trifft_nie_das_abo_eines_anderen(zugang):
    anna, anna_id = _eingeloggt(zugang, "user")
    abo = _abo()
    anna.post("/api/push/abo", json=abo)
    ben, _ = _eingeloggt(zugang, "user")
    entfernen = {"endpoint": abo["endpoint"]}
    assert ben.request("DELETE", "/api/push/abo", json=entfernen).status_code == 204
    assert push.abos_zaehlen(basis.conn(), anna_id) == 1


def test_die_einstellungen_zeigen_den_block(zugang):
    c, _ = _eingeloggt(zugang, "user")
    antwort = c.get("/einstellungen")
    assert antwort.status_code == 200
    assert "Einstellungen" in antwort.text and "Mitteilungen" in antwort.text
    assert 'id="push-block"' in antwort.text
    assert "Erinnerung einschalten" in antwort.text and "Test senden" in antwort.text
    assert "/api/push/abo" in antwort.text


def test_einstellungen_brauchen_anmeldung(zugang):
    antwort = client().get("/einstellungen", follow_redirects=False)
    assert antwort.status_code in (303, 401, 403)
    assert "push-block" not in antwort.text


def test_mehr_verlinkt_die_einstellungen(zugang):
    c, _ = _eingeloggt(zugang, "user")
    assert 'href="/einstellungen"' in c.get("/mehr").text


def test_der_monatsabschluss_traegt_keinen_block_mehr(zugang):
    c, _ = _eingeloggt(zugang, "user")
    html = c.get("/monatsabschluss").text
    assert 'id="push-block"' not in html
    assert "Erinnerung einschalten" not in html


def test_der_service_worker_traegt_den_push_teil(zugang):
    js = client().get("/sw.js").text
    assert 'addEventListener("push"' in js
    assert 'addEventListener("notificationclick"' in js

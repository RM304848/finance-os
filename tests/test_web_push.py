"""Die Routen der Erinnerung (ADR 0003), aus melden unter /api/push: Anmeldung, eigene Abos,
Testmeldung, Block auf der Seite Einstellungen, Service Worker und das Skript.

Gesendet wird ueber den echten Weg von melden; nur `webpush` (der Push-Dienst) ist ersetzt.
"""

from __future__ import annotations

import sqlite3
import uuid
from types import SimpleNamespace

import melden.senden as melden_senden
import pytest
from melden import abos as melden_abos
from melden import sw_push_text
from zugang_hilfe import PASSWORT, anmelden, client

from finos import anmeldung, pfade
from finos.web import basis


def _abo() -> dict:
    """Ein Abo mit eigenem Endpunkt, damit kein Test die Geraete eines anderen anfasst."""
    endpunkt = f"https://push.example.org/v1/{uuid.uuid4().hex}"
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
    monkeypatch.setattr(pfade, "PUSH_SCHLUESSEL_PATH", tmp_path / "push.schluessel")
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
def kontakt(monkeypatch):
    """Ein Kontakt in der Umgebung, damit melden senden darf (localhost wird nie gesendet)."""
    monkeypatch.delenv("FINOS_PUBLIC_URL", raising=False)
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", "https://finos.example.org")


@pytest.fixture
def ersatz(monkeypatch):
    """Der Push-Dienst: `webpush` in melden. Jeder Aufruf gelingt, außer `ausfall` ist gesetzt."""
    gesendet = []
    ausfall = []

    def webpush(**kwargs):
        if ausfall:
            raise ausfall[0]
        gesendet.append(kwargs)

    monkeypatch.setattr(melden_senden, "webpush", webpush)
    return SimpleNamespace(gesendet=gesendet, ausfall=ausfall)


def test_schluessel_braucht_eine_anmeldung(zugang):
    antwort = client().get("/api/push/schluessel")
    assert antwort.status_code == 401


def test_schluessel_gibt_den_oeffentlichen_teil(zugang):
    c, _ = _eingeloggt(zugang, "user")
    antwort = c.get("/api/push/schluessel")
    assert antwort.status_code == 200
    assert antwort.json()["schluessel"]
    assert "no-store" in antwort.headers["cache-control"]


def test_abo_anmelden_und_wieder_abmelden(zugang):
    c, nid = _eingeloggt(zugang, "user")
    abo = _abo()
    assert c.post("/api/push/abo", json=abo).status_code == 204
    assert melden_abos.zaehlen(basis.conn(), nid) == 1
    entfernen = c.request("DELETE", "/api/push/abo", json={"endpoint": abo["endpoint"]})
    assert entfernen.status_code == 204
    assert melden_abos.zaehlen(basis.conn(), nid) == 0


def test_testmeldung_geht_an_die_eigenen_geraete(zugang, kontakt, ersatz):
    c, _ = _eingeloggt(zugang, "user")
    c.post("/api/push/abo", json=_abo())
    antwort = c.post("/api/push/test", json={})
    assert antwort.status_code == 200
    assert antwort.json() == {"abos": 1, "gesendet": 1}
    assert "Testmeldung" in ersatz.gesendet[0]["data"]


def test_testmeldung_ohne_kontakt_sagt_warum_und_sendet_nichts(zugang, ersatz, monkeypatch):
    # Ohne Kontakt, auch ohne oeffentliche Adresse: kein Versuch, localhost zu senden.
    monkeypatch.delenv("FINOS_PUSH_KONTAKT", raising=False)
    monkeypatch.delenv("FINOS_PUBLIC_URL", raising=False)
    c, _ = _eingeloggt(zugang, "user")
    c.post("/api/push/abo", json=_abo())
    antwort = c.post("/api/push/test", json={})
    assert antwort.status_code == 503 and antwort.json()["fehler"]
    assert ersatz.gesendet == []


def test_ungueltiges_abo_wird_abgewiesen(zugang):
    c, _ = _eingeloggt(zugang, "user")
    antwort = c.post("/api/push/abo", json={"endpoint": "http://push.example.org/x",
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
    assert melden_abos.zaehlen(basis.conn(), anna_id) == 1


def test_die_einstellungen_zeigen_den_block_von_melden_mit_den_texten_der_app(zugang):
    c, _ = _eingeloggt(zugang, "user")
    antwort = c.get("/einstellungen")
    assert antwort.status_code == 200
    assert 'id="melden"' in antwort.text and 'data-praefix="/api/push"' in antwort.text
    assert "Erinnerung einschalten" in antwort.text and "Test senden" in antwort.text
    assert "Am 5. eines Monats" in antwort.text
    assert "/statisch/melden/melden.js?v=" in antwort.text
    assert "push-block" not in antwort.text


def test_einstellungen_brauchen_anmeldung(zugang):
    antwort = client().get("/einstellungen", follow_redirects=False)
    assert antwort.status_code in (303, 401, 403)
    assert 'id="melden"' not in antwort.text


def test_mehr_verlinkt_die_einstellungen(zugang):
    c, _ = _eingeloggt(zugang, "user")
    assert 'href="/einstellungen"' in c.get("/mehr").text


def test_der_monatsabschluss_traegt_keinen_block_mehr(zugang):
    c, _ = _eingeloggt(zugang, "user")
    html = c.get("/monatsabschluss").text
    assert 'id="melden"' not in html
    assert "Erinnerung einschalten" not in html


def test_der_service_worker_traegt_den_push_teil_von_melden(zugang):
    js = client().get("/sw.js").text
    assert 'addEventListener("push"' in js
    assert 'addEventListener("notificationclick"' in js
    assert sw_push_text() in js


def test_das_skript_von_melden_fragt_die_erlaubnis_nur_nach_einem_klick(zugang):
    antwort = client().get("/statisch/melden/melden.js")
    assert antwort.status_code == 200
    text = antwort.text
    assert text.count("requestPermission()") == 1
    assert text.index("function anschalten(") < text.index("requestPermission()") < \
        text.index("function abschalten(")

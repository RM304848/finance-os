"""Push: Schluessel, Abos und das Senden (ADR 0003). `webpush` ist ersetzt; kein Netz."""

from __future__ import annotations

import sqlite3
import stat
import uuid
from types import SimpleNamespace

import pytest
from pywebpush import WebPushException

from finos import anmeldung, pfade, push
from finos.ledger import db as ledger

ENDPUNKT = "https://push.example.test/v1/abc"


@pytest.fixture
def con(tmp_path):
    pfad = tmp_path / "hauptbuch.sqlite"
    anmeldung.neu(env={}, store=pfad)          # die Tabellen von zugang
    verbindung = ledger.connect(pfad)
    yield verbindung
    verbindung.close()


def _anlegen(con) -> str:
    """Ein Nutzer in zugang_user, wie ihn die Anmeldung anlegt (Name und Id sind erfunden)."""
    nid = str(uuid.uuid4())
    con.execute("INSERT INTO zugang_user (id, name) VALUES (?, ?)", (nid, f"Muster {nid[:6]}"))
    con.commit()
    return nid


@pytest.fixture
def nutzer(con):
    return _anlegen(con)


@pytest.fixture
def schluesselpfad(tmp_path, monkeypatch):
    pfad = tmp_path / "push.schluessel"
    monkeypatch.setattr(pfade, "PUSH_SCHLUESSEL_PATH", pfad)
    return pfad


def test_schluessel_beim_ersten_bedarf_und_nur_fuer_den_besitzer(schluesselpfad):
    assert not schluesselpfad.exists()
    erster = push.schluessel()
    assert push.schluessel() == erster
    assert stat.S_IMODE(schluesselpfad.stat().st_mode) == 0o600
    assert erster["sub"] == "mailto:finos@localhost"


def test_kontakt_aus_der_umgebung(schluesselpfad, monkeypatch):
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", "mailto:betrieb@example.test")
    assert push.kontakt() == "mailto:betrieb@example.test"
    monkeypatch.delenv("FINOS_PUSH_KONTAKT")
    assert push.kontakt() == "mailto:finos@localhost"


@pytest.mark.parametrize("endpunkt", ["", "http://push.example.test/a", "https://127.0.0.1/a",
                                      "https://localhost/a", "https://nas.local/a"])
def test_nur_https_und_nichts_aus_dem_eigenen_netz(con, nutzer, endpunkt):
    with pytest.raises(push.UngueltigError):
        push.abo_speichern(con, nutzer, endpunkt, "AAAA", "BBBB")
    assert push.abos_zaehlen(con, nutzer) == 0


@pytest.mark.parametrize(("p256dh", "auth"), [("", "BBBB"), ("AAAA", "ist kein base64!"),
                                              ("A" * 300, "BBBB")])
def test_schluessel_muessen_base64url_und_in_der_laenge_passen(con, nutzer, p256dh, auth):
    with pytest.raises(push.UngueltigError):
        push.abo_speichern(con, nutzer, ENDPUNKT, p256dh, auth)
    assert push.abos_zaehlen(con, nutzer) == 0


def test_ein_endpunkt_steht_nur_einmal_und_wandert_zum_neuen_nutzer(con, nutzer):
    zwei = _anlegen(con)
    push.abo_speichern(con, nutzer, ENDPUNKT, "AAAA", "BBBB")
    push.abo_speichern(con, zwei, ENDPUNKT, "CCCC", "DDDD")
    assert (push.abos_zaehlen(con, nutzer), push.abos_zaehlen(con, zwei)) == (0, 1)


def test_abmelden_trifft_nur_das_eigene_abo(con, nutzer):
    andere = _anlegen(con)
    push.abo_speichern(con, nutzer, ENDPUNKT, "AAAA", "BBBB")
    assert push.abo_loeschen(con, andere, ENDPUNKT) is False
    assert push.abos_zaehlen(con, nutzer) == 1
    assert push.abo_loeschen(con, nutzer, ENDPUNKT) is True
    assert push.abos_zaehlen(con, nutzer) == 0


def test_ein_abo_gehoert_zu_einem_bekannten_nutzer(con):
    with pytest.raises(sqlite3.IntegrityError):
        push.abo_speichern(con, "gibt-es-nicht", ENDPUNKT, "AAAA", "BBBB")


@pytest.mark.parametrize(("status", "bleibt"), [(404, 0), (410, 0), (500, 1)])
def test_totes_abo_wird_geloescht(con, nutzer, monkeypatch, status, bleibt):
    push.abo_speichern(con, nutzer, ENDPUNKT, "AAAA", "BBBB")
    abo = push.abos(con, nutzer)[0]
    fehler = WebPushException("Push-Dienst", response=SimpleNamespace(status_code=status))
    monkeypatch.setattr(push, "webpush", _werfen(fehler))
    monkeypatch.setattr(push, "schluessel", _schluessel)
    assert push.senden(con, abo, {"text": "x"}) is False
    assert push.abos_zaehlen(con, nutzer) == bleibt


def test_netzfehler_wirft_nicht_und_behaelt_das_abo(con, nutzer, monkeypatch):
    push.abo_speichern(con, nutzer, ENDPUNKT, "AAAA", "BBBB")
    abo = push.abos(con, nutzer)[0]
    monkeypatch.setattr(push, "webpush", _werfen(OSError("kein Netz")))
    monkeypatch.setattr(push, "schluessel", _schluessel)
    assert push.senden(con, abo, {"text": "x"}) is False
    assert push.abos_zaehlen(con, nutzer) == 1


def test_gelungen_ist_wahr(con, nutzer, monkeypatch):
    push.abo_speichern(con, nutzer, ENDPUNKT, "AAAA", "BBBB")
    abo = push.abos(con, nutzer)[0]
    monkeypatch.setattr(push, "webpush", lambda **_: None)
    monkeypatch.setattr(push, "schluessel", _schluessel)
    assert push.senden(con, abo, {"text": "x"}) is True


def _werfen(fehler):
    def werfen(**_):
        raise fehler
    return werfen


def _schluessel():
    from py_vapid import Vapid02
    vapid = Vapid02()
    vapid.generate_keys()
    return {"privat_pem": vapid.private_pem().decode("ascii"), "oeffentlich": "x",
            "sub": "mailto:finos@localhost"}

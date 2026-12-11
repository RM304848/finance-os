"""Push fuer die Erinnerung: finos' Schicht ueber melden (ADR 0003). `webpush` ist ersetzt.

Schluessel, Abos und Senden selbst testet melden (vendor/, Tests dort). Hier steht, was finos
dazu festlegt: der Schluesselpfad, der Kontakt, die Tabelle im bestehenden Hauptbuch und dass
Abos und Schluessel aus frueheren Versionen weiter gelten.
"""

from __future__ import annotations

import json
import sqlite3
import stat
import uuid
from types import SimpleNamespace

import melden.senden as melden_senden
import pytest
from melden import abos as melden_abos
from melden.schluessel import KontaktFehler
from py_vapid import Vapid02
from pywebpush import WebPushException

from finos import anmeldung, pfade, push
from finos.ledger import db as ledger

ENDPUNKT = "https://push.example.org/v1/abc"
KONTAKT = "https://finos.example.org"

#: Die Tabelle, so wie finos sie bis zur Umstellung auf melden angelegt hat (ledger/db.py,
#: `_ADDED_TABLES`). Bestehende Hauptbuecher haben genau dieses Schema.
ALTES_SCHEMA = """CREATE TABLE IF NOT EXISTS push_abo (
        id                INTEGER PRIMARY KEY,
        nutzer_id         TEXT NOT NULL REFERENCES zugang_user (id) ON DELETE CASCADE,
        endpunkt          TEXT NOT NULL UNIQUE,
        schluessel_p256dh TEXT NOT NULL,
        schluessel_auth   TEXT NOT NULL
    )"""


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
    monkeypatch.delenv("FINOS_PUSH_KONTAKT", raising=False)
    monkeypatch.delenv("FINOS_PUBLIC_URL", raising=False)
    return pfad


@pytest.fixture
def ersatz(monkeypatch):
    """Ersetzt `webpush` in melden. Zeichnet die Aufrufe auf; wirft, was `ausloesen` enthaelt."""
    aufrufe = []
    ausloesen: list[Exception] = []

    def webpush(**kwargs):
        aufrufe.append(kwargs)
        if ausloesen:
            raise ausloesen[0]

    monkeypatch.setattr(melden_senden, "webpush", webpush)
    return SimpleNamespace(aufrufe=aufrufe, ausloesen=ausloesen)


def _abo(con, nutzer_id: str):
    melden_abos.speichern(con, nutzer_id, ENDPUNKT, "AAAA", "BBBB")
    return melden_abos.abos(con, nutzer_id)[0]


# ----------------------------------------------------------------- Tabelle

def test_die_tabelle_entsteht_mit_dem_hauptbuch(con):
    zeile = con.execute("SELECT sql FROM sqlite_master WHERE name = 'push_abo'").fetchone()
    assert zeile is not None and "nutzer_id" in zeile["sql"]


def test_eine_bestehende_tabelle_bleibt_unberuehrt_und_die_alten_abos_gelten(tmp_path):
    """Das Hauptbuch vor der Umstellung: die Tabelle mit ihrem Fremdschluessel und zwei Abos.

    Nach dem Oeffnen mit finos ist die Tabelle unveraendert, die Abos sind da, melden findet sie
    beim Besitzer, und der Fremdschluessel gilt weiter.
    """
    pfad = tmp_path / "hauptbuch.sqlite"
    alt = sqlite3.connect(pfad)
    alt.execute(ALTES_SCHEMA)                  # zuerst: sonst legte melden die neue Form an
    alt.commit()
    alt.close()
    anmeldung.neu(env={}, store=pfad)          # die Tabellen von zugang
    alt = sqlite3.connect(pfad)
    schema_vorher = alt.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'push_abo'").fetchone()[0]
    nid = str(uuid.uuid4())
    alt.execute("INSERT INTO zugang_user (id, name) VALUES (?, ?)", (nid, "Muster"))
    alt.execute("INSERT INTO push_abo (nutzer_id, endpunkt, schluessel_p256dh, schluessel_auth) "
                "VALUES (?, ?, ?, ?)", (nid, ENDPUNKT, "AAAA", "BBBB"))
    alt.execute("INSERT INTO push_abo (nutzer_id, endpunkt, schluessel_p256dh, schluessel_auth) "
                "VALUES (?, ?, ?, ?)", (nid, ENDPUNKT + "2", "CCCC", "DDDD"))
    alt.commit()
    alt.close()

    con = ledger.connect(pfad)
    try:
        schema_nachher = con.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'push_abo'").fetchone()[0]
        assert schema_nachher == schema_vorher
        abos = melden_abos.abos(con, nid)
        assert [a["endpunkt"] for a in abos] == [ENDPUNKT, ENDPUNKT + "2"]
        assert melden_abos.zaehlen(con, nid) == 2
        with pytest.raises(sqlite3.IntegrityError):    # der Fremdschluessel gilt weiter
            melden_abos.speichern(con, "gibt-es-nicht", ENDPUNKT + "3", "AAAA", "BBBB")
    finally:
        con.close()


def test_ein_browser_eines_anderen_nutzers_wechselt_das_abo(con, nutzer):
    """Der Endpunkt steht nur einmal: meldet sich ein Browser mit einem anderen Nutzer an, gehoert
    das Abo dem neuen (sonst ginge die Erinnerung des einen an das Geraet des anderen)."""
    zwei = _anlegen(con)
    melden_abos.speichern(con, nutzer, ENDPUNKT, "AAAA", "BBBB")
    melden_abos.speichern(con, zwei, ENDPUNKT, "CCCC", "DDDD")
    assert (melden_abos.zaehlen(con, nutzer), melden_abos.zaehlen(con, zwei)) == (0, 1)


# ----------------------------------------------------------- Schluessel

def test_der_schluessel_entsteht_beim_ersten_senden_und_bleibt_dann_gleich(
        con, nutzer, schluesselpfad, ersatz, monkeypatch):
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", KONTAKT)
    abo = _abo(con, nutzer)
    assert not schluesselpfad.exists()
    push.senden(con, abo, {"text": "x"})
    assert stat.S_IMODE(schluesselpfad.stat().st_mode) == 0o600
    assert set(json.loads(schluesselpfad.read_text(encoding="utf-8"))) >= {
        "privat_pem", "oeffentlich"}
    erster = schluesselpfad.read_text(encoding="utf-8")
    push.senden(con, abo, {"text": "y"})
    assert schluesselpfad.read_text(encoding="utf-8") == erster


def test_eine_schluesseldatei_aus_frueheren_zeiten_gilt_weiter(con, nutzer, schluesselpfad,
                                                             ersatz, monkeypatch):
    """Die Datei hat das alte Format mit dem Feld `sub`. melden liest es nicht und stoert sich
    nicht daran; der Kontakt kommt jetzt aus der Umgebung, nicht aus der Datei."""
    vapid = Vapid02()
    vapid.generate_keys()
    alt = {"privat_pem": vapid.private_pem().decode("ascii"), "oeffentlich": "x",
           "sub": "mailto:finos@localhost"}
    schluesselpfad.write_text(json.dumps(alt), encoding="utf-8")
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", KONTAKT)
    abo = _abo(con, nutzer)
    assert push.senden(con, abo, {"text": "x"}) is True
    assert ersatz.aufrufe[0]["vapid_claims"] == {"sub": KONTAKT}
    assert json.loads(schluesselpfad.read_text(encoding="utf-8")) == alt   # nichts umgeschrieben


# -------------------------------------------------------------- Kontakt

def test_der_kontakt_kommt_aus_der_umgebung(monkeypatch):
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", "mailto:betrieb@example.org")
    monkeypatch.setenv("FINOS_PUBLIC_URL", KONTAKT)
    assert push.kontakt() == "mailto:betrieb@example.org"


def test_ohne_umgebungsangabe_gilt_die_oeffentliche_adresse(monkeypatch):
    monkeypatch.delenv("FINOS_PUSH_KONTAKT", raising=False)
    monkeypatch.setenv("FINOS_PUBLIC_URL", KONTAKT)
    assert push.kontakt() == KONTAKT


@pytest.mark.parametrize("oeffentlich", [None, "http://localhost:8765", "https://127.0.0.1:8765"])
def test_ohne_brauchbaren_kontakt_gibt_es_einen_fehler_und_nie_localhost(monkeypatch,
                                                                       oeffentlich):
    monkeypatch.delenv("FINOS_PUSH_KONTAKT", raising=False)
    if oeffentlich is None:
        monkeypatch.delenv("FINOS_PUBLIC_URL", raising=False)
    else:
        monkeypatch.setenv("FINOS_PUBLIC_URL", oeffentlich)
    with pytest.raises(KontaktFehler):
        push.kontakt()


def test_ohne_kontakt_wird_nichts_gesendet_und_das_abo_bleibt(con, nutzer, schluesselpfad,
                                                            ersatz, monkeypatch):
    monkeypatch.delenv("FINOS_PUSH_KONTAKT", raising=False)
    monkeypatch.delenv("FINOS_PUBLIC_URL", raising=False)
    abo = _abo(con, nutzer)
    assert push.senden(con, abo, {"text": "x"}) is False
    assert ersatz.aufrufe == []
    assert melden_abos.zaehlen(con, nutzer) == 1


# ----------------------------------------------------------------- Senden

def test_gesendet_wird_die_nutzlast_als_json_an_das_abo(con, nutzer, schluesselpfad, ersatz,
                                                       monkeypatch):
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", KONTAKT)
    abo = _abo(con, nutzer)
    nutzlast = {"titel": "Monatsabschluss", "text": "1 Kontoauszug fehlt."}
    assert push.senden(con, abo, nutzlast) is True
    aufruf = ersatz.aufrufe[0]
    assert aufruf["subscription_info"]["endpoint"] == ENDPUNKT
    assert json.loads(aufruf["data"]) == nutzlast


@pytest.mark.parametrize(("status", "bleibt"), [(404, 0), (410, 0), (500, 1)])
def test_totes_abo_wird_geloescht_und_ein_anderer_fehler_nicht(con, nutzer, schluesselpfad,
                                                              ersatz, monkeypatch, status,
                                                              bleibt):
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", KONTAKT)
    abo = _abo(con, nutzer)
    ersatz.ausloesen.append(
        WebPushException("Push-Dienst", response=SimpleNamespace(status_code=status)))
    assert push.senden(con, abo, {"text": "x"}) is False
    assert melden_abos.zaehlen(con, nutzer) == bleibt


def test_ein_netzfehler_wirft_nicht_und_behaelt_das_abo(con, nutzer, schluesselpfad, ersatz,
                                                       monkeypatch):
    monkeypatch.setenv("FINOS_PUSH_KONTAKT", KONTAKT)
    abo = _abo(con, nutzer)
    ersatz.ausloesen.append(OSError("kein Netz"))
    assert push.senden(con, abo, {"text": "x"}) is False
    assert melden_abos.zaehlen(con, nutzer) == 1

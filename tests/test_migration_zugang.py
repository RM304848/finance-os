"""Das Haushaltspasswort wird der erste Nutzer: der Hash aus server.yaml wandert nach zugang."""

from __future__ import annotations

import base64
import hashlib
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import yaml

from finos import anmeldung
from finos.web import auth

PASSWORT = "altes-haushaltspasswort"


def alter_hash(passwort: str) -> str:
    """So hat `finos passwort` bis 0.6 den Hash geschrieben (salz$hash, scrypt n=2**14)."""
    salz = os.urandom(16)
    h = hashlib.scrypt(passwort.encode(), salt=salz, n=2**14, r=8, p=1)
    return base64.b64encode(salz).decode() + "$" + base64.b64encode(h).decode()


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "PFAD", tmp_path / "server.yaml")
    return tmp_path


def mit_hauptbuch(pfad):
    """Eine Datei, die wie ein Hauptbuch mit Daten aussieht."""
    con = sqlite3.connect(pfad)
    con.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY)")
    con.execute("INSERT INTO accounts VALUES ('k1')")
    con.commit()
    con.close()


def server_yaml(spec):
    auth.PFAD.write_text(yaml.safe_dump(spec), encoding="utf-8")


def frisch(ordner, **kw):
    return anmeldung.neu(env={}, store=ordner / "finance.db")


def test_das_passwort_wird_ein_lokaler_nutzer_mit_allen_rollen(ordner):
    server_yaml({"host": "0.0.0.0", "port": 9000, "passwort_hash": alter_hash(PASSWORT),
                 "geheimnis": "x"})
    z = frisch(ordner)
    assert z.mode == "local"
    (nutzer,) = z.users.list()
    assert nutzer.roles == {"user", "superuser", "admin"} and nutzer.has_password


def test_das_alte_passwort_gilt_weiter_und_wird_danach_argon2(ordner):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    server_yaml({"passwort_hash": alter_hash(PASSWORT)})
    z = frisch(ordner)
    (nutzer,) = z.users.list()
    app = FastAPI()
    z.install(app)
    c = TestClient(app, follow_redirects=False)
    assert c.post("/anmeldung", data={"name": nutzer.name, "password": PASSWORT}
                  ).status_code == 303
    with z.store.tx() as con:
        gespeichert = con.execute("SELECT password_hash FROM zugang_user").fetchone()[0]
    assert gespeichert.startswith("$argon2")


def test_host_und_port_bleiben_der_hash_geht_aus_der_datei(ordner):
    server_yaml({"host": "0.0.0.0", "port": 9000, "passwort_hash": alter_hash(PASSWORT),
                 "geheimnis": "x"})
    frisch(ordner)
    spec = yaml.safe_load(auth.PFAD.read_text(encoding="utf-8"))
    assert spec["host"] == "0.0.0.0" and spec["port"] == 9000
    assert "passwort_hash" not in spec and "geheimnis" not in spec
    assert (ordner / "server.yaml.vor-zugang").read_text(encoding="utf-8").count("passwort_hash")


def test_zweimal_ist_harmlos(ordner):
    server_yaml({"passwort_hash": alter_hash(PASSWORT)})
    z1 = frisch(ordner)
    z2 = frisch(ordner)
    assert len(z2.users.list()) == 1 and z1.users.list()[0].id == z2.users.list()[0].id


def test_ohne_passwort_aber_mit_daten_gilt_kein_login(ordner):
    mit_hauptbuch(ordner / "finance.db")
    z = frisch(ordner)
    assert z.mode == "none"
    assert len(z.users.list()) == 1


def test_ohne_passwort_und_ohne_daten_waehlt_der_startbildschirm(ordner):
    z = frisch(ordner)
    assert z.mode is None and z.users.list() == []


def test_ein_schon_gewaehlter_modus_bleibt(ordner):
    z = frisch(ordner)
    z.set_mode("local", name="Anna", password="ein-langes-passwort")
    server_yaml({"passwort_hash": alter_hash(PASSWORT)})
    z = frisch(ordner)
    assert z.mode == "local" and [u.name for u in z.users.list()] == ["Anna"]


def test_der_name_des_uebernommenen_nutzers_kommt_aus_einer_stelle(ordner, monkeypatch):
    monkeypatch.setattr(anmeldung, "personenname", lambda: "Maria")
    server_yaml({"passwort_hash": alter_hash(PASSWORT)})
    assert [u.name for u in frisch(ordner).users.list()] == ["Maria"]


def test_mit_pocket_id_wird_nichts_uebernommen_und_nichts_scheitert(ordner):
    from zugang_hilfe import POCKET

    mit_hauptbuch(ordner / "finance.db")
    server_yaml({"passwort_hash": alter_hash(PASSWORT)})
    z = anmeldung.neu(env=POCKET, store=ordner / "finance.db")
    assert z.mode == "pocket-id" and z.users.list() == []


def test_zwei_prozesse_legen_nur_einen_nutzer_an(ordner, monkeypatch):
    """Zwei eigene `Zugang` auf einem Hauptbuch, wie zwei Prozesse: keine Thread-Sperre hilft."""
    from zugang.store import Store

    mit_hauptbuch(ordner / "finance.db")
    echt = Store.add_user

    def langsam(self, *a, **kw):
        time.sleep(0.2)
        return echt(self, *a, **kw)

    monkeypatch.setattr(Store, "add_user", langsam)
    with ThreadPoolExecutor(2) as pool:
        beide = list(pool.map(lambda _: frisch(ordner), range(2)))
    assert [z.mode for z in beide] == ["none", "none"]
    assert len(beide[0].users.list()) == 1

"""Gehen (access.md, Punkt 7): ein Nutzer verschwindet, die Finanzdaten des Haushalts bleiben."""

from __future__ import annotations

import sqlite3

from typer.testing import CliRunner
from zugang_hilfe import PASSWORT, zugang_einsetzen

from finos import anmeldung
from finos.cli import app as cli
from finos.pfade import DB_PATH


def _zaehlen():
    con = sqlite3.connect(DB_PATH)
    try:
        return con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    finally:
        con.close()


def test_ein_entfernter_nutzer_nimmt_keine_buchung_mit(monkeypatch, tmp_path):
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("local", name="Chef", password=PASSWORT)
    zweiter = z.users.create("gast", PASSWORT, ("user",))
    vorher = _zaehlen()
    r = CliRunner().invoke(cli, ["nutzer", "entfernen", "gast"])
    assert r.exit_code == 0, r.output
    assert [u.name for u in z.users.list()] == ["Chef"] and zweiter
    assert _zaehlen() == vorher


def test_der_letzte_admin_bleibt(monkeypatch, tmp_path):
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("local", name="Chef", password=PASSWORT)
    r = CliRunner().invoke(cli, ["nutzer", "entfernen", "Chef"])
    assert r.exit_code != 0 and len(z.users.list()) == 1


def test_nutzer_anlegen_und_rollen_setzen(monkeypatch, tmp_path):
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("local", name="Chef", password=PASSWORT)
    runner = CliRunner()
    r = runner.invoke(cli, ["nutzer", "anlegen", "gast", "--rollen", "user"],
                      input="ein-langes-passwort\nein-langes-passwort\n")
    assert r.exit_code == 0, r.output
    assert {u.name: u.roles for u in z.users.list()}["gast"] == {"user"}
    r = runner.invoke(cli, ["nutzer", "rollen", "gast", "user,superuser"])
    assert r.exit_code == 0, r.output
    assert {u.name: u.roles for u in z.users.list()}["gast"] == {"user", "superuser"}
    assert "gast" in runner.invoke(cli, ["nutzer", "liste"]).output


def test_der_passwortbefehl_setzt_das_passwort_des_einen_nutzers(monkeypatch, tmp_path):
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("local", name="Chef", password=PASSWORT)
    neu = "neues-langes-passwort\n"
    r = CliRunner().invoke(cli, ["passwort"], input=neu * 2)
    assert r.exit_code == 0, r.output
    assert anmeldung.zugang() is z


def test_ein_nutzer_wird_vor_dem_wechsel_mit_pocket_id_verknuepft(monkeypatch, tmp_path):
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("local", name="Chef", password=PASSWORT)
    z.users.create("gast", PASSWORT, ("user",))
    runner = CliRunner()
    r = runner.invoke(cli, ["nutzer", "verknuepfen", "chef", " sub-chef "])
    assert r.exit_code == 0, r.output
    verknuepft = {u.name: u for u in z.users.list()}["Chef"]
    assert verknuepft.external_id == "sub-chef" and verknuepft.has_password
    assert "sub-chef" in runner.invoke(cli, ["nutzer", "liste"]).output
    # Dasselbe Pocket-ID-Konto gehoert nur einem Nutzer, und eine leere Kennung gibt es nicht.
    assert runner.invoke(cli, ["nutzer", "verknuepfen", "gast", "sub-chef"]).exit_code != 0
    assert runner.invoke(cli, ["nutzer", "verknuepfen", "gast", "  "]).exit_code != 0
    assert {u.name: u for u in z.users.list()}["gast"].external_id is None

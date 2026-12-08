"""Finance OS in den drei Anmeldearten: kein Login, eigene Passwoerter, Pocket ID."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import respx
from fake_pocket_id import FakePocketId
from fastapi.testclient import TestClient
from zugang_hilfe import PASSWORT, POCKET, anmelden, client, zugang_einsetzen

from finos import anmeldung


def test_ohne_gewaehlten_modus_fuehrt_alles_zum_startbildschirm(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path)
    c = client()
    r = c.get("/monatsabschluss")
    assert r.status_code == 303 and r.headers["location"].startswith("/einrichten")
    seite = c.get("/einrichten").text
    assert "Willkommen" in seite and "Pocket" not in seite
    # Telefon-Manifest und Zustandsprobe bleiben ohne Anmeldung erreichbar.
    assert c.get("/manifest.webmanifest").status_code == 200
    assert c.get("/healthz").status_code == 200


def test_kein_login_oeffnet_direkt(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path)
    c = client()
    c.post("/einrichten", data={"mode": "none"})
    assert c.get("/ziele").status_code == 200


def test_eigene_passwoerter_sperren_seiten_und_schnittstelle(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path)
    c = client()
    c.post("/einrichten", data={"mode": "local", "name": "Anna", "password": PASSWORT})
    assert c.get("/ziele").status_code == 303
    # Die API antwortet mit 401 und nicht mit einer Anmeldeseite: ein Aufruf aus dem
    # Seitenskript soll einen Fehler sehen, kein HTML.
    assert c.post("/api/ziel", json={"id": "fire"}).status_code == 401
    anmelden(c, "Anna")
    assert c.get("/ziele").status_code == 200
    c.post("/abmelden")
    assert c.get("/ziele").status_code == 303
    assert c.post("/anmeldung", data={"name": "Anna", "password": "falsch"}).status_code == 401


def test_eine_fremde_seite_darf_nicht_schreiben(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("none", name="Anna")
    r = client().post("/api/ziel", json={"id": "fire"}, headers={"origin": "http://boese.example"})
    assert r.status_code == 403


def test_das_telefon_holt_manifest_und_symbole_ohne_anmeldung(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    c = client()
    for pfad in ("/manifest.webmanifest", "/sw.js", "/statisch/symbol-192.png",
                 "/statisch/offline.html"):
        assert c.get(pfad).status_code == 200, pfad
    assert c.get("/monatsabschluss").status_code == 303
    assert c.get("/statisch/../templates/base.html").status_code != 200


def test_die_vorschau_schaltet_nur_der_schalter_die_anmeldung_ab(monkeypatch):
    from finos.web import server

    monkeypatch.setenv("FINOS_OHNE_PASSWORT", "1")
    assert server._ohne_anmeldung()
    monkeypatch.delenv("FINOS_OHNE_PASSWORT")
    assert not server._ohne_anmeldung()


def test_die_vorschau_startet_nicht_unter_einem_oeffentlichen_namen(monkeypatch):
    from zugang import StartupError

    from finos import anmeldung

    anmeldung.ohne_passwort_pruefen({"FINOS_OHNE_PASSWORT": "1"}, "127.0.0.1")  # lokal: gut
    anmeldung.ohne_passwort_pruefen({"FINOS_PUBLIC_URL": "https://x.example.test"}, "127.0.0.1")
    with pytest.raises(StartupError, match="FINOS_PUBLIC_URL"):
        anmeldung.ohne_passwort_pruefen(
            {"FINOS_OHNE_PASSWORT": "1", "FINOS_PUBLIC_URL": "https://x.example.test"}, "127.0.0.1")
    with pytest.raises(StartupError, match=r"127\.0\.0\.1"):
        anmeldung.ohne_passwort_pruefen({"FINOS_OHNE_PASSWORT": "1"}, "0.0.0.0")


@pytest.mark.parametrize("adresse", ["http://127.0.0.1", "http://[::1]"])
def test_ohne_passwort_gibt_auf_dem_loopback_die_rollen(monkeypatch, tmp_path, adresse):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    monkeypatch.setenv("FINOS_OHNE_PASSWORT", "1")
    assert client(base_url=adresse).get("/ziele").status_code == 200


@pytest.mark.parametrize("adresse", ["http://192.168.1.20", "http://0.0.0.0"])
def test_ohne_passwort_gibt_am_netz_keine_rolle(monkeypatch, tmp_path, adresse):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    monkeypatch.setenv("FINOS_OHNE_PASSWORT", "1")
    netz = client(base_url=adresse)
    assert netz.get("/ziele").status_code == 403
    assert netz.post("/api/ziel", json={"id": "fire"}).status_code == 403


def test_ohne_passwort_startet_mit_oeffentlichem_namen_nicht(monkeypatch, tmp_path):
    from zugang import StartupError

    from finos.web import server

    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    monkeypatch.setenv("FINOS_OHNE_PASSWORT", "1")
    monkeypatch.setenv("FINOS_PUBLIC_URL", "https://x.example.test")
    with pytest.raises(StartupError, match="FINOS_PUBLIC_URL"), TestClient(server.app):
        pass


def test_serve_verweigert_die_vorschau_mit_oeffentlichem_namen(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from finos.cli import app as cli

    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    monkeypatch.setenv("FINOS_OHNE_PASSWORT", "0")      # Merker: `serve` setzt den Schalter selbst
    monkeypatch.setenv("FINOS_PUBLIC_URL", "https://finos.example.test")
    r = CliRunner().invoke(cli, ["serve", "--ohne-passwort", "--host", "127.0.0.1", "--no-reload"])
    assert r.exit_code == 1 and "FINOS_PUBLIC_URL" in r.output


def test_eine_anfrage_von_loopback_ohne_anmeldung_bekommt_keine_rolle(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    monkeypatch.delenv("FINOS_OHNE_PASSWORT", raising=False)
    von_loopback = client(client=("127.0.0.1", 50000))
    assert von_loopback.get("/ziele").status_code == 303
    assert von_loopback.post("/api/ziel", json={"id": "fire"}).status_code == 401
    # Mit Anmeldung von derselben Adresse geht es wie immer.
    anmelden(von_loopback, "Anna")
    assert von_loopback.get("/ziele").status_code == 200


def test_ohne_login_verweigert_der_server_ein_offenes_netz(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from finos.cli import app as cli

    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("none", name="Anna")
    r = CliRunner().invoke(cli, ["serve", "--host", "0.0.0.0", "--no-reload"])
    assert r.exit_code == 1 and "127.0.0.1" in r.output


def test_die_kopfzeile_sagt_wo_der_server_hoert(monkeypatch, tmp_path):
    from finos.web import auth
    from finos.web.server import _bindung_text

    monkeypatch.setattr(auth, "PFAD", tmp_path / "server.yaml")
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("none", name="Anna")
    assert _bindung_text() == "localhost only"
    auth.PFAD.write_text("host: 192.168.1.42\nport: 8765\n", encoding="utf-8")
    text = _bindung_text()
    assert "192.168.1.42" in text and "OHNE ANMELDUNG" in text


@pytest.fixture
def pocket():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        yield FakePocketId(router)


def _pocket_client(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path, env=POCKET)
    from finos.web.server import app

    return TestClient(app, base_url="https://finos.example.test", follow_redirects=False,
                      raise_server_exceptions=False)


def test_pocket_id_user_sieht_die_finanzen(pocket, monkeypatch, tmp_path):
    c = _pocket_client(monkeypatch, tmp_path)
    assert c.get("/ziele").status_code == 303
    assert pocket.finish(c, pocket.start(c)).status_code == 303
    assert c.get("/ziele").status_code == 200
    assert c.get("/einrichtung").status_code == 403


def test_pocket_id_ohne_gruppe_kein_zugang(pocket, monkeypatch, tmp_path):
    pocket.claims = {"groups": []}
    c = _pocket_client(monkeypatch, tmp_path)
    assert pocket.finish(c, pocket.start(c)).status_code == 403
    assert c.get("/ziele").status_code == 303


def test_pocket_id_nur_admin_sieht_keine_finanzen(pocket, monkeypatch, tmp_path):
    pocket.claims = {"groups": ["app-finos-admin"]}
    c = _pocket_client(monkeypatch, tmp_path)
    pocket.finish(c, pocket.start(c))
    assert c.get("/ziele").status_code == 403
    assert c.get("/einrichtung").status_code == 200


def test_pocket_id_zeigt_keinen_startbildschirm(pocket, monkeypatch, tmp_path):
    assert _pocket_client(monkeypatch, tmp_path).get("/einrichten").status_code == 404


def test_der_zugang_ist_je_hauptbuch_derselbe():
    assert anmeldung.zugang() is anmeldung.zugang()


def test_pocket_id_verknuepfter_nutzer_wird_derselbe(pocket, monkeypatch, tmp_path):
    """Nach `finos nutzer verknuepfen` entsteht beim ersten Pocket-ID-Login kein zweiter."""
    alt = zugang_einsetzen(monkeypatch, tmp_path)
    alt.set_mode("local", name="Ich", password=PASSWORT)
    (ich,) = alt.users.list()
    alt.users.link_external_id(ich.id, "sub-anna")
    c = _pocket_client(monkeypatch, tmp_path)          # dieselbe Datei, jetzt mit Pocket ID
    assert pocket.finish(c, pocket.start(c)).status_code == 303
    assert c.get("/ziele").status_code == 200
    (danach,) = anmeldung.zugang().users.list()
    assert danach.id == ich.id and danach.name == "Ich" and danach.has_password


def test_gleichzeitige_erste_anfragen_uebernehmen_nur_einmal(monkeypatch):
    aufrufe = []

    def langsam():
        aufrufe.append(1)
        time.sleep(0.05)
        return object()

    monkeypatch.setattr(anmeldung, "neu", langsam)
    monkeypatch.setattr(anmeldung, "_ZUGAENGE", {})
    with ThreadPoolExecutor(4) as pool:
        ergebnisse = list(pool.map(lambda _: anmeldung.zugang(), range(4)))
    assert len(aufrufe) == 1 and len(set(map(id, ergebnisse))) == 1


def _konto_menue(html: str) -> str:
    """Der Abschnitt des Konto-Menues (desktop und Telefon nehmen denselben)."""
    return html.split('class="gf-konto-feld"', 1)[1].split("</details>", 1)[0]


def test_konto_menue_hat_abmelden_mit_eigenen_passwoertern(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    c = client()
    anmelden(c, "Anna")
    assert 'action="/abmelden"' in _konto_menue(c.get("/ziele").text)
    # Die Seite Zugang hat keinen eigenen Punkt mehr: genau einer im ganzen Text.
    assert c.get("/zugang").text.count('action="/abmelden"') == 1


def test_konto_menue_hat_abmelden_mit_pocket_id(pocket, monkeypatch, tmp_path):
    c = _pocket_client(monkeypatch, tmp_path)
    assert pocket.finish(c, pocket.start(c)).status_code == 303
    assert 'action="/abmelden"' in _konto_menue(c.get("/ziele").text)


def test_konto_menue_ohne_anmeldung_hat_kein_abmelden(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("none", name="Anna")
    menue = _konto_menue(client().get("/ziele").text)
    assert "Zugang" in menue and 'action="/abmelden"' not in menue

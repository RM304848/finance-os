"""Die eine Zugriffsfunktion (homeserver/docs/access.md, Punkt 6): verweigert ist die Vorgabe.

Die Klassen: `lesen` und `aendern` (Rollen user, superuser), `verwalten` (superuser), `betrieb`
(admin, nie Finanzdaten), `angemeldet` (jede Rolle), `offen` (niemand muss angemeldet sein).
"""

from __future__ import annotations

import pytest
from zugang import Identity
from zugang_hilfe import PASSWORT, anmelden, client, konkret, routen, zugang_einsetzen

from finos import zugriff


def ident(*rollen: str) -> Identity:
    return Identity("u1", "Test", None, frozenset(f"app-finos-{r}" for r in rollen),
                    frozenset(rollen))


MATRIX = {
    # Klasse:    user   superuser nur admin  ohne Rolle
    "offen":      (True, True, True, True),
    "angemeldet": (True, True, True, False),
    "lesen":      (True, True, False, False),
    "aendern":    (True, True, False, False),
    "verwalten":     (False, True, False, False),
    "betrieb":    (False, False, True, False),
}


@pytest.mark.parametrize("klasse", sorted(MATRIX))
def test_jede_rolle_bekommt_genau_ihre_klassen(klasse):
    user, superuser, admin, ohne = MATRIX[klasse]
    assert zugriff.darf(ident("user"), klasse) is user
    assert zugriff.darf(ident("superuser"), klasse) is superuser
    assert zugriff.darf(ident("user", "superuser", "admin"), klasse) is True
    assert zugriff.darf(ident("admin"), klasse) is admin
    assert zugriff.darf(ident(), klasse) is ohne


def test_ohne_anmeldung_ist_nur_offenes_erlaubt():
    assert zugriff.darf(None, "offen") is True
    for klasse in ("angemeldet", "lesen", "aendern", "verwalten", "betrieb"):
        assert zugriff.darf(None, klasse) is False


def test_eine_unbekannte_klasse_ist_verboten():
    assert zugriff.darf(ident("user", "superuser", "admin"), "irgendwas") is False


def test_die_rechte_addieren_sich_ohne_erben():
    # admin allein ist kein user: Betreiben gibt kein Recht auf Finanzdaten.
    assert not zugriff.darf(ident("admin"), "lesen")
    # superuser allein darf nicht betreiben.
    assert not zugriff.darf(ident("superuser"), "betrieb")


BETRIEB = {
    ("POST", "/api/update"), ("POST", "/api/backup"), ("GET", "/api/backup/ziel"),
    ("POST", "/api/backup/ziel"), ("GET", "/einrichtung"), ("POST", "/api/wiederherstellen"),
    ("POST", "/api/wiederherstellen-datei"), ("POST", "/api/person"), ("POST", "/api/module"),
    ("GET", "/api/datenordner"), ("POST", "/api/datenordner"), ("POST", "/api/beenden"),
}


def test_betrieb_und_pflege_sind_genau_die_vorgesehenen_routen():
    alle = {(m, p): zugriff.klasse(m, konkret(p)) for m, p in routen()}
    assert {k for k, v in alle.items() if v == "betrieb"} >= BETRIEB
    assert {k for k, v in alle.items() if v == "betrieb"} - BETRIEB <= {
        ("GET", "/zugang/nutzer"), ("POST", "/zugang/nutzer"),
        ("POST", "/zugang/nutzer/rollen"), ("POST", "/zugang/nutzer/passwort"),
        ("POST", "/zugang/nutzer/entfernen"), ("POST", "/zugang/modus")}
    for m, p in (("POST", "/api/einlesen/ablegen"), ("POST", "/api/regeln"),
                 ("POST", "/api/konto-neu"), ("POST", "/api/kredit-neu"),
                 ("POST", "/api/vorlagen/anbindung")):
        assert alle[(m, p)] == "verwalten", (m, p)
    assert alle[("GET", "/monatsabschluss")] == "lesen"
    assert alle[("POST", "/api/ziel")] == "aendern"
    assert alle[("GET", "/manifest.webmanifest")] == "offen"


def test_ohne_anmeldung_antwortet_keine_route_ausser_den_offenen(monkeypatch, tmp_path):
    zugang_einsetzen(monkeypatch, tmp_path).set_mode("local", name="Anna", password=PASSWORT)
    c = client()
    for methode, vorlage in routen():
        pfad = konkret(vorlage)
        if zugriff.klasse(methode, pfad) == "offen":
            continue
        antwort = c.request(methode, pfad)
        assert antwort.status_code in (401, 303), (methode, pfad, antwort.status_code)


@pytest.fixture
def drei_nutzer(monkeypatch, tmp_path):
    z = zugang_einsetzen(monkeypatch, tmp_path)
    z.set_mode("local", name="Chef", password=PASSWORT)
    z.users.create("nurnutzer", PASSWORT, ("user",))
    z.users.create("super", PASSWORT, ("user", "superuser"))
    z.users.create("betreiber", PASSWORT, ("admin",))
    return z


def _eingeloggt(name):
    c = client()
    anmelden(c, name)
    return c


def test_admin_allein_sieht_auf_keiner_finanzroute_etwas(drei_nutzer):
    c = _eingeloggt("betreiber")
    for methode, vorlage in routen():
        pfad = konkret(vorlage)
        klasse = zugriff.klasse(methode, pfad)
        if klasse in ("lesen", "aendern", "verwalten") and pfad != "/":
            assert c.request(methode, pfad).status_code in (403, 401), (methode, pfad)


def test_ein_user_darf_weder_pflegen_noch_betreiben(drei_nutzer):
    c = _eingeloggt("nurnutzer")
    for methode, vorlage in routen():
        pfad = konkret(vorlage)
        if zugriff.klasse(methode, pfad) in ("verwalten", "betrieb"):
            assert c.request(methode, pfad).status_code == 403, (methode, pfad)


def test_ein_superuser_darf_pflegen_aber_nicht_betreiben(drei_nutzer):
    c = _eingeloggt("super")
    for methode, vorlage in routen():
        pfad = konkret(vorlage)
        klasse = zugriff.klasse(methode, pfad)
        if klasse == "betrieb":
            assert c.request(methode, pfad).status_code == 403, (methode, pfad)
        elif klasse in ("verwalten", "aendern", "lesen"):
            assert c.request(methode, pfad).status_code != 403, (methode, pfad)


def test_der_betreiber_kommt_auf_die_einrichtung_nicht_auf_die_startseite(drei_nutzer):
    c = _eingeloggt("betreiber")
    assert c.get("/einrichtung").status_code == 200
    r = c.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/einrichtung"
    assert c.get("/monatsabschluss").status_code == 403

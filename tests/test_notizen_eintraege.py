"""Je Eintragsart: Die Notiz uebersteht Lesen und Schreiben (Schritt 5, N.1).

Fuer jede Art von Eintrag, die eine Seite schreibt:

- LESEN: `notiz` gilt vor dem alten Namen (`herleitung`, `note`, `warum`), und das
  Datum gehoert zu dem Text, der gilt.
- SCHREIBEN: Die Seite behaelt die Notiz des Eintrags und den Block `notizen:` der
  Datei. Speichern ohne Aenderung aendert nichts, auch das Datum nicht, auch ein
  fehlendes. Ein neuer Text steht unter `notiz`, mit dem heutigen Datum.

Die Seiten, die ueber eine Route schreiben (Bestaende, Verpflichtungen, Ziele,
Klammern, Kredit-Anschluss), stehen in `tests/test_notizen_seiten.py`. Alle Dateien
hier sind erfunden und liegen in einem Wegwerfordner, nie in `config/`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml

from finctl import abos, geteilt, kontenregeln, objekte, overlays, renten, strom, zinssaetze
from finctl import konten as konten_register
from finctl.forecast import prognosebasis
from finctl.forecast import ziele as ziele_mod
from finctl.ledger.db import connect, init_db
from finctl.rules import engine, regelwerk
from finctl.tax import taxonomy as tx

HEUTE = date.today().isoformat()
BEREICH = {"bereich": {"notiz": "Fuer die ganze Datei", "notiz_vom": "2026-01-01"}}


def _datei(pfad: Path, inhalt: dict | str) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt if isinstance(inhalt, str) else
                    yaml.safe_dump(inhalt, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")
    return pfad


def _gelesen(pfad: Path) -> dict:
    return yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}


@pytest.fixture
def config(tmp_path, monkeypatch) -> Path:
    """Ein leerer `config/`-Ordner, auf den die Module zeigen, die ihn selbst suchen."""
    ordner = tmp_path / "config"
    ordner.mkdir()
    for modul in (kontenregeln, overlays):
        monkeypatch.setattr(modul, "CONFIG_DIR", ordner)
    return ordner


# ------------------------------------------------------------------ Rente


def _renten(config: Path) -> None:
    _datei(config / "renten.yaml", {"renten": [
        {"id": "gesetzlich", "name": "Gesetzliche Rente", "art": "rente",
         "cents": 150_000, "stand": "2026-01-01", "herleitung": "Aus der Renteninformation"},
        {"id": "police", "name": "Police", "art": "kapital", "kaufkraft": "nominal",
         "cents": 4_000_000, "notiz": "Aus der Basisdatei", "notiz_vom": "2026-02-01"}]})


def test_a_pension_reads_the_note_from_both_files_and_the_derivation_as_a_last_resort(config):
    _renten(config)
    q = {x.id: x for x in renten.quellen(config)}
    # Ohne `notiz` gilt die Herleitung, ohne Datum.
    assert (q["gesetzlich"].notiz, q["gesetzlich"].notiz_vom) == ("Aus der Renteninformation", "")
    # Eine Notiz in der Basisdatei wird gelesen (bisher nur die der Seite).
    assert (q["police"].notiz, q["police"].notiz_vom) == ("Aus der Basisdatei", "2026-02-01")

    _datei(config / "renten_custom.yaml", {"renten": {
        "police": {"notiz": "Von der Seite"}, "gesetzlich": {"notiz": "Eigene"}}})
    q = {x.id: x for x in renten.quellen(config)}
    # Die Seite gewinnt, und das Datum der Basisdatei gehoert nicht zu ihrem Text.
    assert (q["police"].notiz, q["police"].notiz_vom) == ("Von der Seite", "")
    assert q["gesetzlich"].notiz == "Eigene" and q["gesetzlich"].herleitung


def test_saving_a_pension_keeps_its_note_its_date_and_the_block(config):
    _renten(config)
    eigen = _datei(config / "renten_custom.yaml", {
        "renten": {"police": {"notiz": "Ohne Datum", "ab": "2060-01"}}, "notizen": BEREICH})
    renten.setzen("police", {"cents": 4_100_000}, config)
    police = _gelesen(eigen)["renten"]["police"]
    assert (police["notiz"], police.get("notiz_vom"), police["cents"]) == (
        "Ohne Datum", None, 4_100_000)
    assert _gelesen(eigen)["notizen"] == BEREICH

    # Derselbe Text noch einmal: nichts aendert sich, auch kein Datum.
    vorher = eigen.read_bytes()
    renten.setzen("police", {"notiz": "Ohne Datum"}, config)
    renten.setzen("police", {"notiz": "  Ohne Datum \n"}, config)
    assert eigen.read_bytes() == vorher


def test_a_pension_note_that_equals_the_base_note_is_no_deviation(config):
    _renten(config)
    renten.setzen("gesetzlich", {"notiz": "Aus der Renteninformation"}, config)
    renten.setzen("police", {"notiz": "Aus der Basisdatei"}, config)
    assert renten.quellen(config)[0].notiz == "Aus der Renteninformation"
    eigen = config / "renten_custom.yaml"
    assert not (_gelesen(eigen).get("renten") if eigen.exists() else None)


def test_a_changed_pension_note_gets_todays_date_and_empty_shows_the_base_again(config):
    _renten(config)
    renten.setzen("police", {"notiz": "Neu"}, config)
    police = _gelesen(config / "renten_custom.yaml")["renten"]["police"]
    assert (police["notiz"], police["notiz_vom"]) == ("Neu", HEUTE)
    assert {q.id: q.notiz_vom for q in renten.quellen(config)}["police"] == HEUTE

    renten.setzen("police", {"notiz": ""}, config)
    q = {x.id: x for x in renten.quellen(config)}
    assert (q["police"].notiz, q["police"].notiz_vom) == ("Aus der Basisdatei", "2026-02-01")


# ------------------------------------------------------------ Konto-Regel


def test_an_account_rule_shows_its_note_under_both_names(config):
    _datei(config / "forecast.yaml", {"account_roles": {
        "a": {"role": "operating", "notiz": "Neuer Name", "notiz_vom": "2026-02-01"},
        "b": {"role": "puffer"}}})
    regeln = kontenregeln.wirksam()["account_roles"]
    assert (regeln["a"]["note"], regeln["a"]["notiz"], regeln["a"]["notiz_vom"]) == (
        "Neuer Name", "Neuer Name", "2026-02-01")
    assert "note" not in regeln["b"]


def test_saving_an_account_rule_keeps_the_note_and_the_block(config):
    datei = _datei(config / "forecast.yaml", {
        "account_roles": {"a": {"role": "operating", "floor_cents": 100, "notiz": "Ohne Datum"}},
        "notizen": BEREICH})
    kontenregeln.setzen("a", {"ceiling_cents": 500_000})
    regel = _gelesen(datei)["account_roles"]["a"]
    assert (regel["notiz"], "notiz_vom" in regel, regel["floor_cents"], regel["role"]) == (
        "Ohne Datum", False, 100, "operating")
    assert _gelesen(datei)["notizen"] == BEREICH

    # Derselbe Text, auch mit Rand: keine Aenderung, kein Datum.
    vorher = datei.read_bytes()
    kontenregeln.setzen("a", {"note": "Ohne Datum"})
    kontenregeln.setzen("a", {"note": " Ohne Datum"})
    assert datei.read_bytes() == vorher

    # Ein neuer Text bekommt das heutige Datum; der alte Name kommt nicht in die Datei.
    kontenregeln.setzen("a", {"note": "Neu"})
    regel = _gelesen(datei)["account_roles"]["a"]
    assert (regel["notiz"], regel["notiz_vom"], "note" in regel) == ("Neu", HEUTE, False)
    assert kontenregeln.wirksam()["account_roles"]["a"]["note"] == "Neu"

    # Leer loescht die Notiz samt Datum -- es gibt keine Basis mehr, die dann wieder gilt.
    kontenregeln.setzen("a", {"note": ""})
    regel = _gelesen(datei)["account_roles"]["a"]
    assert "notiz" not in regel and "notiz_vom" not in regel


def test_saving_an_account_rule_without_a_change_changes_nothing(config):
    """Was die Seite beim Speichern sendet, ist jedes Feld -- auch der Standard eines Schalters."""
    datei = _datei(config / "forecast.yaml", {
        "account_roles": {"a": {"role": "operating", "ceiling_cents": 500_000,
                                "notiz": "Warum"}},
        "account_budgets": {"a": 40_000}})
    vorher = datei.read_bytes()
    kontenregeln.setzen("a", {"note": "Warum", "role": "operating", "auffuellen": True,
                              "floor_from_loan": False, "ceiling_cents": 500_000,
                              "sweep_to": None, "budget_cents": 40_000})
    assert datei.read_bytes() == vorher


def test_an_account_rule_is_written_as_a_whole_entry_and_a_cleared_field_is_gone(config):
    datei = _datei(config / "forecast.yaml", {
        "min_occurrences": 5,
        "account_roles": {"a": {"role": "operating", "ceiling_cents": 500_000,
                                "sweep_to": "b", "notiz": "Warum"}}})
    kontenregeln.setzen("a", {"ceiling_cents": None, "auffuellen": False, "budget_cents": 100})
    spec = _gelesen(datei)
    assert spec["account_roles"]["a"] == {"role": "operating", "sweep_to": "b",
                                          "notiz": "Warum", "auffuellen": False}
    assert (spec["min_occurrences"], spec["account_budgets"]) == (5, {"a": 100})
    # Ohne Betriebskonto-Rolle rechnet das Abraeumziel nichts: es faellt weg.
    kontenregeln.setzen("a", {"role": "savings"})
    assert "sweep_to" not in _gelesen(datei)["account_roles"]["a"]


def test_a_new_account_rule_creates_the_file_and_the_block_survives(config):
    kontenregeln.setzen("a", {"role": "savings", "note": "Neu angelegt"})
    spec = _gelesen(config / "forecast.yaml")
    assert spec["account_roles"]["a"]["role"] == "savings"
    assert (spec["account_roles"]["a"]["notiz"], spec["account_roles"]["a"]["notiz_vom"]) == (
        "Neu angelegt", HEUTE)


# ------------------------------------------------------------------- Abo


def _abo(kennung: str, **mehr) -> dict:
    return {"id": kennung, "name": kennung.capitalize(), "kategorie": "freizeit/abo",
            "konto": "giro", "betrag_cents": -1_000, "takt": 1, "faellig": "2026-01-05", **mehr}


def _abodateien(config: Path):
    basis = _datei(config / "abos.yaml", {"abos": [
        _abo("alt", warum="Alter Name"),
        _abo("neu", notiz="Neuer Name", notiz_vom="2026-02-01", warum="Alter Name")]})
    return basis, config / "abos_custom.yaml"


def test_a_contract_reads_the_note_before_its_old_name_and_the_page_still_calls_it_warum(config):
    basis, eigen = _abodateien(config)
    a = {x["id"]: x for x in abos.laden(basis, eigen)}
    assert (a["alt"]["warum"], a["neu"]["warum"]) == ("Alter Name", "Neuer Name")

    _datei(eigen, {"abos": {"neu": {"notiz": "Von der Seite"}, "alt": {"warum": "Eigen alt"}}})
    a = {x["id"]: x for x in abos.laden(basis, eigen)}
    assert (a["neu"]["warum"], a["alt"]["warum"]) == ("Von der Seite", "Eigen alt")


def test_saving_a_contract_keeps_the_note_the_date_and_the_block(config):
    basis, eigen = _abodateien(config)
    _datei(eigen, {"abos": {"alt": {"notiz": "Ohne Datum", "betrag_cents": -2_000}},
                   "notizen": BEREICH})
    # Wie die Seite speichert: das ganze Abo, so wie sie es geladen hat.
    seite = next(x for x in abos.laden(basis, eigen) if x["id"] == "alt")
    abos.speichern({**seite, "takt": 3}, basis, eigen)
    gespeichert = _gelesen(eigen)
    assert gespeichert["abos"]["alt"]["notiz"] == "Ohne Datum"
    assert "notiz_vom" not in gespeichert["abos"]["alt"]
    assert gespeichert["notizen"] == BEREICH

    # Speichern ohne Aenderung aendert nichts.
    vorher = eigen.read_bytes()
    seite = next(x for x in abos.laden(basis, eigen) if x["id"] == "alt")
    abos.speichern(seite, basis, eigen)
    assert eigen.read_bytes() == vorher


def test_a_changed_contract_note_is_written_as_note_and_an_old_name_goes(config):
    basis, eigen = _abodateien(config)
    seite = next(x for x in abos.laden(basis, eigen) if x["id"] == "alt")
    abos.speichern({**seite, "warum": "Neu"}, basis, eigen)
    eintrag = _gelesen(eigen)["abos"]["alt"]
    assert (eintrag["notiz"], eintrag["notiz_vom"], "warum" in eintrag) == ("Neu", HEUTE, False)
    assert next(x for x in abos.laden(basis, eigen) if x["id"] == "alt")["warum"] == "Neu"

    # Zurueck auf den Text der Basis: keine Abweichung mehr.
    abos.speichern({**seite, "warum": "Alter Name"}, basis, eigen)
    assert "alt" not in (_gelesen(eigen).get("abos") or {})


def test_an_insurance_is_the_same_machine(config):
    basis = _datei(config / "versicherungen.yaml", {"versicherungen": [_abo("haus", warum="Alt")]})
    eigen = config / "versicherungen_custom.yaml"
    seite = abos.laden(basis, eigen, "versicherung")[0]
    abos.speichern({**seite, "warum": "Neu"}, basis, eigen, "versicherung")
    assert _gelesen(eigen)["versicherungen"]["haus"]["notiz"] == "Neu"
    assert abos.laden(basis, eigen, "versicherung")[0]["warum"] == "Neu"


# ------------------------------------------------------------------ Konto


def test_an_account_keeps_its_note_when_another_is_created(config, tmp_path):
    _datei(config / "accounts.yaml", {"accounts": [
        {"id": "giro", "display_name": "Giro", "institution": "Bank A", "account_type": "giro",
         "ingest_mode": "summary", "notiz": "Aus der Basis", "notiz_vom": "2026-02-01"}]})
    eigen = _datei(config / "accounts_custom.yaml", {
        "accounts": {"giro": {"notiz": "Von der Seite"}}, "notizen": BEREICH})
    konten = {k["id"]: k for k in konten_register.laden(config)}
    # Die Seite gewinnt, mit ihrem Text und ohne das Datum der Basis.
    assert (konten["giro"]["notiz"], "notiz_vom" in konten["giro"]) == ("Von der Seite", False)

    c = connect(init_db(tmp_path / "t.db"))
    konten_register.anlegen(c, {"id": "tag", "display_name": "Tag", "institution": "Bank B",
                                "account_type": "tagesgeld", "ingest_mode": "summary"},
                            config, tmp_path / "auszuege")
    c.close()
    gespeichert = _gelesen(eigen)
    assert gespeichert["accounts"]["giro"]["notiz"] == "Von der Seite"
    assert gespeichert["notizen"] == BEREICH
    assert "tag" in gespeichert["accounts"]


def test_an_account_cannot_be_called_like_a_field_of_a_note(config):
    for wort in ("notiz", "notiz_vom", "notizen"):
        fehler = konten_register.pruefen(
            {"id": wort, "display_name": "X", "institution": "Y", "account_type": "giro",
             "ingest_mode": "summary"}, set())
        assert any("reserviert" in f for f in fehler), wort


# ----------------------------------------------------------------- Kredit


def _kredite(config: Path):
    _datei(config / "loans.yaml", {"loans": [
        {"id": "kredit-a", "name": "Kredit A", "notiz": "Aus der Basis",
         "notiz_vom": "2026-02-01"}]})
    return _datei(config / "loans_custom.yaml", {
        "kredite": {"kredit-a": {"notiz": "Von der Seite"},
                    "kredit-b": {"name": "Kredit B", "notiz": "Eigener",
                                 "notiz_vom": "2026-03-03"}},
        "notizen": BEREICH})


def test_a_loan_reads_the_note_from_the_file_that_says_it(config):
    from finctl.realestate.loan import lade_kredite

    _kredite(config)
    k = {x["id"]: x for x in lade_kredite(config)}
    assert (k["kredit-a"]["notiz"], "notiz_vom" in k["kredit-a"]) == ("Von der Seite", False)
    assert (k["kredit-b"]["notiz"], k["kredit-b"]["notiz_vom"]) == ("Eigener", "2026-03-03")


def test_creating_and_removing_a_loan_keeps_the_notes_of_the_others(config):
    from finctl import kredite

    eigen = _kredite(config)
    neu = kredite.ratenkredit({
        "id": "kredit-c", "name": "Kredit C", "lender": "Bank", "servicing_account_id": "giro",
        "start": "2026-01-01", "ende": "2028-01-01", "opening_balance_cents": 1_000_000,
        "annual_rate_pct": 4.0, "annuity_cents": 50_000})
    kredite.anlegen({**neu, "annuity_cents": 50_000, "annual_rate_pct": 4.0,
                     "opening_balance_cents": 1_000_000, "start": "2026-01-01",
                     "ende": "2028-01-01"}, config)
    gespeichert = _gelesen(eigen)
    assert gespeichert["kredite"]["kredit-b"]["notiz"] == "Eigener"
    assert gespeichert["kredite"]["kredit-a"]["notiz"] == "Von der Seite"
    assert gespeichert["notizen"] == BEREICH
    kredite.entfernen("kredit-c", config)
    assert _gelesen(eigen)["kredite"]["kredit-b"]["notiz_vom"] == "2026-03-03"


# ----------------------------------------------------------------- Objekt


def test_a_property_keeps_its_note_through_every_page_that_writes_it(config):
    _datei(config / "properties.yaml", {"properties": [
        {"id": "haus-a", "name": "Haus A", "status": "vermietet",
         "notiz": "Aus der Basis", "notiz_vom": "2026-02-01"}]})
    eigen = _datei(config / "properties_custom.yaml", {
        "objekte": {"haus-a": {"notiz": "Von der Seite"}}, "notizen": BEREICH})
    haus = objekte.vorhandene(config)["haus-a"]
    assert (haus["notiz"], "notiz_vom" in haus) == ("Von der Seite", False)

    objekte.prognose_setzen("haus-a", {"miete_monatlich_cents": 100_000}, config)
    objekte.anlegen({"id": "haus-b", "name": "Haus B", "status": "rented"}, config)
    overlays.objekt_setzen("haus-a", {"purchase_price_cents": 5_000_000})
    gespeichert = _gelesen(eigen)
    assert gespeichert["objekte"]["haus-a"]["notiz"] == "Von der Seite"
    assert gespeichert["notizen"] == BEREICH
    assert gespeichert["objekte"]["haus-a"]["purchase_price_cents"] == 5_000_000


# ------------------------------------------------------------------ Regel


def test_a_rule_keeps_its_note_when_the_page_saves_it(tmp_path):
    basis = _datei(tmp_path / "rules.yaml", {"rules": [
        {"id": "r-a", "name": "Regel A", "match": {"text": ["alpha"]},
         "set": {"mgmt": "konsum/essen"}, "notiz": "Aus der Basis", "notiz_vom": "2026-02-01"},
        {"id": "r-b", "name": "Regel B", "match": {"text": ["beta"]},
         "set": {"mgmt": "konsum/essen"}}]})
    eigen = _datei(tmp_path / "rules_custom.yaml", {
        "regeln": {"r-b": {"name": "Regel B neu", "notiz": "Ohne Datum"}}, "notizen": BEREICH})
    regeln = {r["id"]: r for r in regelwerk.laden(basis, eigen)}
    assert (regeln["r-b"]["notiz"], "notiz_vom" in regeln["r-b"]) == ("Ohne Datum", False)
    assert regeln["r-a"]["notiz_vom"] == "2026-02-01"

    # Die Seite reicht die Regel durch, wie sie sie geladen hat.
    regelwerk.speichern({**regeln["r-b"], "priority": 50}, basis, eigen)
    regelwerk.speichern(regeln["r-a"], basis, eigen)
    gespeichert = _gelesen(eigen)
    assert gespeichert["regeln"]["r-b"]["notiz"] == "Ohne Datum"
    assert "notiz_vom" not in gespeichert["regeln"]["r-b"]
    assert "r-a" not in gespeichert["regeln"]
    assert gespeichert["notizen"] == BEREICH

    vorher = eigen.read_bytes()
    regelwerk.speichern({**regelwerk.laden(basis, eigen)[1]}, basis, eigen)
    assert eigen.read_bytes() == vorher
    assert [r["notiz"] for r in engine.rohe_regeln(basis, eigen)] == [
        "Aus der Basis", "Ohne Datum"]


# -------------------------------------------------------------- Kategorie


def test_a_category_keeps_its_note_when_a_leaf_is_added_or_removed(tmp_path):
    datei = _datei(tmp_path / "taxonomy.yaml", {
        "management": {"alltag": {"name": "Alltag", "kind": "expense",
                                  "children": {"markt": "Markt", "essen": "Essen"},
                                  "notiz": "Warum der Oberbegriff so ist",
                                  "notiz_vom": "2026-01-01"}},
        "notizen": BEREICH})

    tx.save("management", "alltag", "reise", "Reise", path=datei)
    tx.save("management", "alltag", "essen", None, remove=True, path=datei)
    tx.save("management", "alltag", "reise", None, remove=True, path=datei)
    gespeichert = _gelesen(datei)
    knoten = gespeichert["management"]["alltag"]
    assert (knoten["notiz"], knoten["notiz_vom"], knoten["name"]) == (
        "Warum der Oberbegriff so ist", "2026-01-01", "Alltag")
    assert gespeichert["notizen"] == BEREICH
    assert set(tx.load_spec(datei)["management"]["alltag"]["children"]) == {"markt"}


def test_renaming_a_leaf_keeps_what_else_it_says(tmp_path):
    datei = _datei(tmp_path / "taxonomy.yaml", {"management": {
        "alltag": {"name": "Alltag", "kind": "expense", "children": {
            "markt": {"name": "Markt", "fix": True, "tax": "privat/x"}, "essen": "Essen"}}}})
    tx.save("management", "alltag", "markt", "Wochenmarkt", path=datei)
    tx.save("management", "alltag", "essen", "Mittagessen", path=datei)
    blaetter = _gelesen(datei)["management"]["alltag"]["children"]
    assert blaetter == {"markt": {"name": "Wochenmarkt", "fix": True, "tax": "privat/x"},
                        "essen": "Mittagessen"}


def test_saving_a_category_without_a_change_changes_nothing(tmp_path):
    datei = _datei(tmp_path / "taxonomy.yaml", {"management": {
        "alltag": {"name": "Alltag", "kind": "expense", "children": {"markt": "Markt"}}}})
    vorher = datei.read_bytes()
    tx.save("management", "alltag", "markt", "Markt", path=datei)
    assert datei.read_bytes() == vorher


def test_a_category_note_does_not_become_a_category(tmp_path):
    datei = _datei(tmp_path / "taxonomy.yaml", {"management": {
        "alltag": {"name": "Alltag", "kind": "expense",
                   "children": {"markt": "Markt", "notiz_vom": "2026-01-01"}}}})
    assert set(tx.load_spec(datei)["management"]["alltag"]["children"]) == {"markt"}
    with pytest.raises(ValueError, match="reserviert"):
        tx.save("management", "alltag", "notiz", "Notiz", path=datei)


# ----------------------------------------------------------------- Projekt


def test_a_shared_project_keeps_its_note_and_the_block(tmp_path):
    pfad = _datei(tmp_path / "geteilt_custom.yaml", {
        "personen": [{"id": "p", "name": "P"}],
        "projekte": [{"id": "reise", "name": "Reise", "personen": ["p"],
                      "notiz": "Ohne Datum"}],
        "buchungen": [], "notizen": BEREICH})
    daten = geteilt.laden(pfad)
    assert daten.projekte["reise"].notiz.text == "Ohne Datum"
    vorher = pfad.read_bytes()
    geteilt.schreiben(daten, pfad)
    gespeichert = _gelesen(pfad)
    assert gespeichert["projekte"][0]["notiz"] == "Ohne Datum"
    assert "notiz_vom" not in gespeichert["projekte"][0]
    assert gespeichert["notizen"] == BEREICH
    assert yaml.safe_load(vorher) == gespeichert


# ------------------------------------------- Einstellungen, Dateien ohne Eintrag


def test_a_setting_keeps_the_block_of_notes_and_a_note_is_no_setting(config):
    datei = _datei(config / "settings_custom.yaml", {
        "einstellungen": {"inflation_pa": 0.02, "notiz": "falsch gesetzt"},
        "notizen": {"inflation_pa": {"notiz": "Warum 2 %", "notiz_vom": "2026-02-01"}}})
    assert overlays.einstellungen() == {"inflation_pa": 0.02}
    overlays.einstellung_setzen("rendite_depot_pa", 0.05)
    gespeichert = _gelesen(datei)
    assert gespeichert["notizen"]["inflation_pa"]["notiz"] == "Warum 2 %"
    assert gespeichert["einstellungen"] == {"inflation_pa": 0.02, "rendite_depot_pa": 0.05}


def test_files_without_entries_keep_their_block_when_a_page_writes_them(config, tmp_path):
    # Zinssaetze (ueber `overlays`) und die Basis der Prognose.
    zins = _datei(config / "zinssaetze_custom.yaml", {
        "zinssaetze": {"tag": [{"ab": "2026-01", "bis": "2026-06", "satz": 0.02}]},
        "notizen": BEREICH})
    zinssaetze.anlegen("tag", "2026-07", None, 0.03)
    assert _gelesen(zins)["notizen"] == BEREICH
    assert len(_gelesen(zins)["zinssaetze"]["tag"]) == 2

    basis = _datei(config / prognosebasis.DATEI, {
        "nicht_fortschreiben": ["a"], "notizen": BEREICH})
    prognosebasis.setzen("b", False)
    assert _gelesen(basis)["notizen"] == BEREICH
    # Auch ohne Abweichung bleibt die Datei, solange sie Notizen traegt.
    prognosebasis.setzen("a", True)
    prognosebasis.setzen("b", True)
    assert _gelesen(basis) == {"notizen": BEREICH}

    # Strom (eigene Datei, eigener Pfad).
    s = _datei(tmp_path / "strom.yaml", {"zeitraeume": [], "ablesungen": [], "notizen": BEREICH})
    zeitraeume, ablesungen = strom.laden(s)
    strom.schreiben(zeitraeume, ablesungen, s)
    assert _gelesen(s)["notizen"] == BEREICH


def test_the_goals_machine_keeps_its_note_pair_from_one_file(config):
    basis = {"ziele": [{"id": "z", "name": "Z", "cents": 100_000, "notiz": "Aus der Basis",
                        "notiz_vom": "2026-02-01"}]}
    z = ziele_mod.merge_edits(basis, {"ziele": {"z": {"notiz": "Von der Seite"}}})["ziele"][0]
    assert (z["notiz"], "notiz_vom" in z) == ("Von der Seite", False)
    z = ziele_mod.merge_edits(basis, {"ziele": {"z": {"cents": 5}}})["ziele"][0]
    assert (z["notiz"], z["notiz_vom"]) == ("Aus der Basis", "2026-02-01")
    z = ziele_mod.merge_edits(basis, {"ziele": {"z": {"notiz": ""}}})["ziele"][0]
    assert not z.get("notiz")           # leer blendet die Notiz der Basis aus


# ------------------------------------------------------------------ Reihe


def test_a_series_note_without_a_date_stays_without_one(tmp_path, monkeypatch):
    from finctl import reihen

    ordner = tmp_path / "config"
    monkeypatch.setattr(reihen, "CONFIG_DIR", ordner)
    h1, h2 = "a" * 64, "b" * 64
    pfad = _datei(ordner / reihen.DATEI, {
        "reihen": [{"buchungen": [h1], "takt": 1, "notiz": "Ohne Datum"}],
        "zusammen": {"x gmbh": "x", "notiz": "falsch gesetzt"}, "notizen": BEREICH})
    assert [(e.notiz, e.notiz_vom) for e in reihen.lesen()] == [("Ohne Datum", "")]
    assert reihen.zusammen() == {"x gmbh": "x"}
    reihen._schreiben([reihen.Eintrag((h1,), 1, "Ohne Datum"),
                       reihen.Eintrag((h2,), 3, "Neu", "2026-05-05")])
    gespeichert = _gelesen(pfad)
    assert gespeichert["notizen"] == BEREICH
    assert "notiz_vom" not in gespeichert["reihen"][0]
    assert gespeichert["reihen"][1]["notiz_vom"] == "2026-05-05"
    assert reihen._notiz(reihen.lesen()[0], "Ohne Datum") == ("Ohne Datum", "")
    assert reihen._notiz(reihen.lesen()[0], "Anders") == ("Anders", HEUTE)

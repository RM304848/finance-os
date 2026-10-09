"""Basis- und Seitendatei werden eine Datei (Schritt 5, N.3a: `forecast` und `taxonomy`).

Alle Dateien hier sind erfunden. Gezaehlt wird, was N.0 (Nummer 7) und N.3 sagen: Es gilt
danach genau, was vorher galt; trafen zwei Notizen zusammen, steht die der Basis zuerst; ein
Wert der Basis, den die Seite ueberschrieben hatte, steht in einer Notiz; nach dem Lauf gibt
es die Seitendatei nicht mehr.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import date
from pathlib import Path

import pytest
import yaml

from finctl import kontenregeln, umstellen
from finctl import umstellen_paare as paare
from finctl.dateien import yaml_text
from finctl.tax import taxonomy as tx

HEUTE = date(2026, 10, 8)

FORECAST = {
    "min_occurrences": 5,
    "account_budgets": {"karte": 40_000, "spar": 10_000},
    "account_roles": {
        "giro": {"role": "operating", "floor_cents": 150_000, "ceiling_cents": 700_000,
                 "sweep_to": "tag", "notiz": "Betriebskonto.", "notiz_vom": "2026-09-01"},
        "karte": {"role": "consumption", "auffuellen": False, "notiz": "Alltag."},
        "tag": {"role": "savings", "floor_cents": 0},
    },
}
SEITE = {
    "account_roles": {
        "karte": {"role": "budget", "ceiling_cents": 5_000, "notiz": "Auf der Seite geaendert."},
        "tag": {"auffuellen": False},
        "neu": {"role": "savings", "notiz": "Nur auf der Seite."},
    },
    "account_budgets": {"karte": 55_000, "spar": None, "extra": 20_000},
}

TAXONOMIE = {
    "management": {
        "wohnen": {"name": "Wohnen", "kind": "expense", "fix": True, "notiz": "Mieten.",
                   "children": {"miete": {"name": "Miete", "fix": True},
                                "strom": "Strom"}},
        "versicherung": {"name": "Versicherung", "kind": "expense",
                         "children": {"bu": "Berufsunfaehigkeit", "phv": "Haftpflicht"}},
    },
    "tax": {"anlage_n": {"name": "Anlage N", "children": {"arbeit": {"name": "Arbeit"}}}},
}
TAX_SEITE = {
    "management": {
        "wohnen": {"name": "Wohnen und Co",
                   "children": {"miete": "Miete neu", "telefon": "Telefon"}},
        "versicherung": {"children": {"bu": "BU", "phv": "Haftpflicht"}, "notiz": "Gekuerzt."},
        "neu": {"children": {"x": "Ex"}},
    },
}


def _config(tmp_path: Path, **dateien) -> Path:
    config = tmp_path / "Daten" / "config"
    config.mkdir(parents=True)
    for name, inhalt in dateien.items():
        (config / name).write_text(
            inhalt if isinstance(inhalt, str) else yaml_text(inhalt), encoding="utf-8")
    return config


def _gelesen(config: Path, name: str) -> dict:
    return yaml.safe_load((config / name).read_text(encoding="utf-8"))


def _legen(paar: paare.Paar, basis: dict, seite: dict) -> tuple[dict, paare.Zusammenlegung]:
    gelegt = paare.zusammenlegen(paar, basis, seite)
    assert not gelegt.fehler, gelegt.fehler
    return yaml.safe_load(gelegt.neu), gelegt


FORECAST_PAAR = paare.PAARE[0]
TAXONOMIE_PAAR = paare.PAARE[1]


# ------------------------------------------------------------- forecast


def test_what_the_page_set_wins_field_by_field_as_before():
    neu, _ = _legen(FORECAST_PAAR, FORECAST, SEITE)
    rollen = neu["account_roles"]
    # Die Seite gewinnt, wo sie ein Feld nennt; was sie nicht nennt, bleibt.
    assert (rollen["karte"]["role"], rollen["karte"]["auffuellen"]) == ("budget", False)
    assert rollen["karte"]["ceiling_cents"] == 5_000
    assert rollen["giro"]["sweep_to"] == "tag"
    # Ein Feld, das nur in der Seite stand, gilt, und ein Konto nur in der Seite ebenso.
    assert rollen["tag"]["auffuellen"] is False
    assert rollen["neu"]["role"] == "savings"
    # Der Rest der Datei bleibt.
    assert neu["min_occurrences"] == 5


def test_the_merged_file_reads_like_both_files_did():
    basis, seite = FORECAST, SEITE
    neu, _ = _legen(FORECAST_PAAR, basis, seite)
    assert FORECAST_PAAR.alt(basis, seite) == FORECAST_PAAR.neu(neu)


def test_a_budget_is_replaced_or_removed_and_one_only_the_page_had_is_kept():
    neu, gelegt = _legen(FORECAST_PAAR, FORECAST, SEITE)
    assert neu["account_budgets"] == {"karte": 55_000, "extra": 20_000}
    assert sorted(gelegt.budgets) == ["extra", "karte", "spar"]


def test_a_base_value_the_page_overrode_stays_in_the_note_of_the_entry():
    neu, gelegt = _legen(FORECAST_PAAR, FORECAST, SEITE)
    notiz = neu["account_roles"]["karte"]["notiz"]
    assert "`role`: consumption" in notiz
    assert notiz.startswith("Alltag.\n\nAuf der Seite geaendert.\n\n")
    # Das Budget nennt seinen alten Wert in der Notiz der Konto-Regel, mit „Budget:“ davor.
    assert "Budget: Bis zur Umstellung stand in der Datei: 40000." in notiz
    assert ("karte.role", "consumption") in gelegt.ueberschrieben
    assert ("karte.budget", "40000") in gelegt.ueberschrieben
    assert ("spar.budget", "10000") in gelegt.ueberschrieben
    # Ein Konto nur mit Budget hat keine Regel: Der Satz geht in die Notiz des Bereichs.
    assert "Zu `account_budgets.spar`: Budget: " in neu["notizen"]["bereich"]["notiz"]
    assert "die Seite hatte es entfernt" in neu["notizen"]["bereich"]["notiz"]


def test_two_notes_become_one_with_the_base_first_and_the_later_date():
    seite = {"account_roles": {"giro": {"notiz": "Von der Seite.", "notiz_vom": "2026-10-02"}}}
    neu, gelegt = _legen(FORECAST_PAAR, FORECAST, seite)
    giro = neu["account_roles"]["giro"]
    assert giro["notiz"] == "Betriebskonto.\n\nVon der Seite."
    assert str(giro["notiz_vom"]) == "2026-10-02"
    assert gelegt.notizen == ["giro"]

    # Gleicher Text oder nur eine Notiz: nichts doppelt, das Datum bleibt.
    gleich = {"account_roles": {"giro": {"notiz": "Betriebskonto."}}}
    neu, gelegt = _legen(FORECAST_PAAR, FORECAST, gleich)
    assert neu["account_roles"]["giro"]["notiz"] == "Betriebskonto."
    assert str(neu["account_roles"]["giro"]["notiz_vom"]) == "2026-09-01"
    assert gelegt.notizen == []


def test_a_field_the_reader_never_read_is_reported_and_not_taken_over():
    seite = {"account_roles": {"giro": {"unbekannt": 1, "ceiling_cents": 800_000}}}
    neu, gelegt = _legen(FORECAST_PAAR, FORECAST, seite)
    assert "unbekannt" not in neu["account_roles"]["giro"]
    assert gelegt.ungelesen == ["account_roles.giro.unbekannt"]


def test_a_page_file_with_nothing_to_say_changes_nothing_in_the_base():
    gelegt = paare.zusammenlegen(FORECAST_PAAR, FORECAST, {},
                                 basis_text=yaml_text(FORECAST))
    assert gelegt.neu is None and not gelegt.fehler


def test_an_account_the_page_listed_without_fields_still_counts_as_an_account_rule():
    """Der alte Leser legte das Konto an, auch ohne Felder."""
    neu, _ = _legen(FORECAST_PAAR, FORECAST, {"account_roles": {"leer": None}})
    assert neu["account_roles"]["leer"] == {}


def test_the_floor_set_on_the_page_still_goes_before_the_declared_one(tmp_path):
    """`floor_cents:<konto>` aus `settings_custom.yaml` bleibt bis N.3f; sein Vorrang gilt."""
    from finctl.forecast import konten as fk
    from finctl.ledger.db import connect, init_db

    neu, _ = _legen(FORECAST_PAAR, FORECAST,
                    {"account_roles": {"giro": {"floor_cents": 120_000}}})
    c = connect(init_db(tmp_path / "t.db"))
    c.row_factory = sqlite3.Row
    acct = {"dispo_threshold_cents": 5_000}
    fcfg = kontenregeln.aus_spec(neu)
    assert fk._floor_for(c, "giro", fcfg, acct) == 120_000        # die Seite, jetzt in der Datei
    c.execute("INSERT INTO settings (key, value, updated_at) VALUES (?,?,?)",
              ("floor_cents:giro", "90000", "2026-10-08"))
    assert fk._floor_for(c, "giro", fcfg, acct) == 90_000         # getippt gilt davor
    fcfg["account_roles"]["giro"]["floor_from_loan"] = "k1"
    assert fk._floor_for(c, "tag", fcfg, acct) == 0               # Rolle ohne getippten Wert
    c.close()


# ------------------------------------------------------------- taxonomy


def test_a_leaf_of_the_page_replaces_the_leaf_of_the_base_and_the_parent_name_too():
    neu, gelegt = _legen(TAXONOMIE_PAAR, TAXONOMIE, TAX_SEITE)
    wohnen = neu["management"]["wohnen"]
    assert wohnen["name"] == "Wohnen und Co"
    assert wohnen["children"] == {"miete": "Miete neu", "strom": "Strom", "telefon": "Telefon"}
    # Die Merkmale des Oberbegriffs bleiben, wo die Seite sie nicht nennt.
    assert wohnen["fix"] is True
    assert neu["management"]["versicherung"]["children"]["bu"] == "BU"
    assert TAXONOMIE_PAAR.alt(TAXONOMIE, TAX_SEITE) == TAXONOMIE_PAAR.neu(neu)
    assert ("management.wohnen/miete", "{fix: true, name: Miete}") in gelegt.ueberschrieben


def test_a_parent_only_the_page_had_comes_with_name_kind_and_leaves():
    neu, gelegt = _legen(TAXONOMIE_PAAR, TAXONOMIE, TAX_SEITE)
    assert neu["management"]["neu"] == {"name": "neu", "kind": "expense",
                                        "children": {"x": "Ex"}}
    assert "management.neu (Oberbegriff, neu)" in gelegt.aus_seite
    assert "management.wohnen/telefon (Blatt, neu)" in gelegt.aus_seite
    assert "management.wohnen/miete (Blatt, ersetzt)" in gelegt.aus_seite
    assert "management.versicherung/phv (Blatt, gleich der Basis)" in gelegt.aus_seite


def test_what_the_page_replaced_in_the_taxonomy_stays_in_the_note_of_the_parent():
    neu, _ = _legen(TAXONOMIE_PAAR, TAXONOMIE, TAX_SEITE)
    wohnen = neu["management"]["wohnen"]["notiz"]
    assert wohnen.startswith("Mieten.\n\n" + paare.STAND_VORHER + ": ")
    assert "`name`: Wohnen" in wohnen and "Blatt `miete`: {fix: true, name: Miete}" in wohnen
    # Zwei Notizen am Oberbegriff: die der Basis zuerst; ohne Notiz in der Basis nur die der Seite.
    assert neu["management"]["versicherung"]["notiz"].startswith("Gekuerzt.\n\n")


def test_a_trait_the_old_reader_never_took_from_the_page_is_reported():
    seite = {"management": {"wohnen": {"kind": "income", "children": {}},
                            "neu": {"fix": True, "children": {"x": "Ex"}}}}
    neu, gelegt = _legen(TAXONOMIE_PAAR, TAXONOMIE, seite)
    assert neu["management"]["wohnen"]["kind"] == "expense"
    assert "fix" not in neu["management"]["neu"]
    assert sorted(gelegt.ungelesen) == ["management.neu.fix", "management.wohnen.kind"]


def test_a_missing_base_is_the_template_the_app_would_have_copied(tmp_path):
    config = _config(tmp_path, **{"taxonomy_custom.yaml": TAX_SEITE})
    plan = umstellen.planen(config)
    [gelegt] = plan.zusammenlegungen
    assert gelegt.neu is not None
    neu = yaml.safe_load(gelegt.neu)
    assert "einkommen" in neu["management"]                       # aus der Startvorlage
    assert neu["management"]["wohnen"]["children"]["telefon"] == "Telefon"


# --------------------------------------------- im Datenordner: der Lauf


def _pruefsumme(ordner: Path) -> str:
    h = hashlib.sha256()
    for pfad in sorted(p for p in ordner.rglob("*") if p.is_file()):
        h.update(str(pfad.relative_to(ordner)).encode())
        h.update(pfad.read_bytes())
    return h.hexdigest()


def _beide(tmp_path: Path) -> Path:
    config = _config(tmp_path, **{
        "forecast.yaml": FORECAST, "forecast_custom.yaml": SEITE,
        "taxonomy.yaml": TAXONOMIE, "taxonomy_custom.yaml": TAX_SEITE})
    return config.parent


def test_the_run_merges_both_pairs_removes_the_page_files_and_keeps_them_in_the_backup(tmp_path):
    wurzel = _beide(tmp_path)
    vorher = {n: (wurzel / "config" / n).read_bytes()
              for n in ("forecast_custom.yaml", "taxonomy_custom.yaml")}
    plan, sicherung, bericht = umstellen.ausfuehren(wurzel, heute=HEUTE)

    assert not plan.fehler
    assert sorted(p.name for p in (wurzel / "config").iterdir()) == [
        "forecast.yaml", "taxonomy.yaml"]
    assert {n: (sicherung / "config" / n).read_bytes() for n in vorher} == vorher
    text = bericht.read_text(encoding="utf-8")
    assert "Zusammengelegt: `forecast_custom.yaml` in `forecast.yaml`" in text
    assert "Zusammengelegt: `taxonomy_custom.yaml` in `taxonomy.yaml`" in text
    assert "`karte.role`: consumption" in text

    # Zweiter Lauf: nichts, keine neue Sicherung, Prueffsumme gleich.
    summe = _pruefsumme(wurzel)
    plan, sicherung, bericht = umstellen.ausfuehren(wurzel, heute=HEUTE)
    assert not plan.zu_tun and sicherung is None and bericht is None
    assert _pruefsumme(wurzel) == summe


def test_a_data_folder_with_only_the_base_file_has_nothing_to_do(tmp_path):
    config = _config(tmp_path, **{"forecast.yaml": FORECAST, "taxonomy.yaml": TAXONOMIE})
    assert not umstellen.planen(config).offen


def test_only_the_page_file_becomes_the_base_file(tmp_path):
    config = _config(tmp_path, **{"forecast_custom.yaml": SEITE})
    umstellen.ausfuehren(config.parent, heute=HEUTE)
    assert sorted(p.name for p in config.iterdir()) == ["forecast.yaml"]
    spec = _gelesen(config, "forecast.yaml")
    assert spec["account_roles"]["neu"]["role"] == "savings"
    assert spec["account_budgets"] == {"karte": 55_000, "extra": 20_000}


def test_the_probe_leaves_the_data_folder_alone_and_the_copy_has_no_page_file(tmp_path):
    wurzel = _beide(tmp_path)
    vorher = _pruefsumme(wurzel)
    probe = tmp_path / "Probe"
    plan, _ = umstellen.probieren(wurzel, probe, heute=HEUTE)
    assert _pruefsumme(wurzel) == vorher
    assert sorted(p.name for p in (probe / "config").iterdir()) == [
        "forecast.yaml", "taxonomy.yaml"]

    # Byte fuer Byte das, was der echte Lauf schreibt.
    umstellen.ausfuehren(wurzel, heute=HEUTE)
    for name in ("forecast.yaml", "taxonomy.yaml"):
        assert (probe / "config" / name).read_bytes() == (wurzel / "config" / name).read_bytes()
    assert plan.zusammenlegungen


def test_a_failed_check_writes_nothing(tmp_path, monkeypatch):
    """Verliert das Zusammenlegen ein Feld, hat der neue Leser andere Werte: Es bleibt alles."""
    def verliert(basis, seite, bericht):
        gelegt = paare._forecast_legen(basis, seite, bericht)
        gelegt["account_roles"]["giro"].pop("ceiling_cents")
        return gelegt

    kaputt = paare.Paar(FORECAST_PAAR.basis, FORECAST_PAAR.seite, verliert, FORECAST_PAAR.alt,
                        FORECAST_PAAR.neu, wurzeln=FORECAST_PAAR.wurzeln)
    monkeypatch.setattr(umstellen, "PAARE", (kaputt,))
    wurzel = _beide(tmp_path)
    vorher = _pruefsumme(wurzel)
    plan, sicherung, bericht = umstellen.ausfuehren(wurzel, heute=HEUTE)
    assert plan.fehler and "liest sich nicht" in plan.fehler[0]
    assert sicherung is None and bericht is None and _pruefsumme(wurzel) == vorher
    assert plan.offen                                      # und die App bleibt angehalten


def test_a_lost_note_is_a_failed_check_too(monkeypatch):
    def verliert(basis, seite, bericht):
        gelegt = paare._forecast_legen(basis, seite, bericht)
        gelegt["account_roles"]["giro"]["notiz"] = "Etwas anderes."
        return gelegt

    kaputt = paare.Paar(FORECAST_PAAR.basis, FORECAST_PAAR.seite, verliert, FORECAST_PAAR.alt,
                        FORECAST_PAAR.neu, wurzeln=FORECAST_PAAR.wurzeln)
    gelegt = paare.zusammenlegen(kaputt, FORECAST,
                                 {"account_roles": {"giro": {"notiz": "Von der Seite."}}})
    assert any("steht nicht in der zusammengelegten" in f for f in gelegt.fehler)


def test_comments_of_both_files_become_notes_before_the_two_are_merged(tmp_path):
    config = _config(tmp_path, **{
        "forecast.yaml": "# Kopf der Basis.\naccount_roles:\n  giro:\n    role: operating\n"
                         "    # Warum.\n    floor_cents: 1000\n",
        "forecast_custom.yaml": "# Auf /konten gesetzt.\naccount_roles:\n  giro:\n"
                                "    # Aus der Seite.\n    ceiling_cents: 5000\n"})
    umstellen.ausfuehren(config.parent, heute=HEUTE)
    spec = _gelesen(config, "forecast.yaml")
    assert spec["account_roles"]["giro"]["notiz"] == "Warum.\n\nAus der Seite."
    assert spec["account_roles"]["giro"]["ceiling_cents"] == 5000
    assert "Kopf der Basis." in spec["notizen"]["bereich"]["notiz"]
    assert "Auf /konten gesetzt." in spec["notizen"]["bereich"]["notiz"]


# ----------------------------------------- Leser und Schreiber: nur noch eine Datei


def test_the_readers_and_writers_know_only_the_one_file(tmp_path, monkeypatch):
    """`kontenregeln` und `tax.taxonomy` lesen und schreiben `forecast.yaml` und `taxonomy.yaml`."""
    monkeypatch.setattr(kontenregeln, "CONFIG_DIR", tmp_path)
    (tmp_path / "forecast_custom.yaml").write_text(yaml_text(SEITE), encoding="utf-8")
    (tmp_path / "forecast.yaml").write_text(yaml_text(FORECAST), encoding="utf-8")
    assert kontenregeln.wirksam()["account_roles"]["karte"]["role"] == "consumption"
    kontenregeln.setzen("karte", {"role": "budget"})
    assert (tmp_path / "forecast_custom.yaml").read_text(encoding="utf-8") == yaml_text(SEITE)
    assert _gelesen(tmp_path, "forecast.yaml")["account_roles"]["karte"]["role"] == "budget"

    datei = tmp_path / "taxonomy.yaml"
    datei.write_text(yaml_text(TAXONOMIE), encoding="utf-8")
    (tmp_path / "taxonomy_custom.yaml").write_text(yaml_text(TAX_SEITE), encoding="utf-8")
    assert tx.load_spec(datei)["management"]["wohnen"]["name"] == "Wohnen"
    tx.save("management", "wohnen", "telefon", "Telefon", path=datei)
    assert _gelesen(tmp_path, "taxonomy.yaml")["management"]["wohnen"]["children"]["telefon"]
    assert (tmp_path / "taxonomy_custom.yaml").read_text(encoding="utf-8") == yaml_text(TAX_SEITE)


@pytest.mark.parametrize("fehlt", ["forecast.yaml", "taxonomy.yaml"])
def test_the_readers_need_no_second_file(tmp_path, monkeypatch, fehlt):
    monkeypatch.setattr(kontenregeln, "CONFIG_DIR", tmp_path)
    if fehlt == "taxonomy.yaml":
        (tmp_path / "forecast.yaml").write_text(yaml_text(FORECAST), encoding="utf-8")
        assert kontenregeln.wirksam()["account_budgets"] == {"karte": 40_000, "spar": 10_000}
    else:
        assert kontenregeln.wirksam()["account_roles"] == {}


def test_a_second_run_on_the_same_day_keeps_the_first_report(tmp_path):
    wurzel = _beide(tmp_path)
    _, _, erster = umstellen.ausfuehren(wurzel, heute=HEUTE)
    text = erster.read_text(encoding="utf-8")
    (wurzel / "config" / "forecast_custom.yaml").write_text(
        yaml_text({"account_roles": {"giro": {"ceiling_cents": 1}}}), encoding="utf-8")
    _, sicherung, zweiter = umstellen.ausfuehren(wurzel, heute=HEUTE)
    assert zweiter != erster and zweiter.name == "umstellung_2026-10-08_2.md"
    assert erster.read_text(encoding="utf-8") == text
    assert sicherung.name == "vor_umstellung_2026-10-08_2"


# =============================================================== N.3b: renten, abos, versicherungen


def _paar(basis: str) -> paare.Paar:
    return next(p for p in paare.PAARE if p.basis == basis)


RENTEN_PAAR = _paar("renten.yaml")
ABOS_PAAR = _paar("abos.yaml")
VERSICHERUNGEN_PAAR = _paar("versicherungen.yaml")

RENTEN = {
    "renten": [
        {"id": "gesetzlich", "name": "Gesetzliche Rente", "art": "rente", "kaufkraft": "heute",
         "cents": 150_000, "stand": None, "notiz": "Renteninformation.",
         "notiz_vom": "2026-09-01"},
        {"id": "police-a", "name": "Police A", "art": "kapital", "kaufkraft": "heute",
         "cents": 9_000_000, "ab": "2050-08", "konto": "police-a", "stand": None,
         "notiz": "Herleitung der Basis."},
        {"id": "police-b", "name": "Police B", "art": "kapital", "kaufkraft": "heute",
         "cents": 2_500_000, "ab": "2040-06", "stand": None},
    ],
    "notizen": {"bereich": {"notiz": "Was im Ruhestand hereinkommt."}},
}
RENTEN_SEITE = {
    "renten": {
        "gesetzlich": {"cents": 160_000, "stand": "2026-09-30"},
        "police-a": {"kosten_pa": 0.01, "ab": "2051-01", "notiz": "Im Monatsabschluss gesetzt.",
                     "notiz_vom": "2026-10-02"},
        "police-b": {"name": "Anderer Name"},
        "ohne-quelle": {"cents": 1},
    },
    "neu": [{"id": "bav", "name": "Betriebliche AV", "art": "kapital", "kaufkraft": "nominal",
             "ab": "2055-08", "cents": 20_000_000, "stand_cents": 2_000_000,
             "stand_wert": "2026-09-01", "beitrag_ag_cents": 240_000,
             "notiz": "Nur der Arbeitgeber zahlt."}],
    "notizen": {"bereich": {"notiz": "Im Monatsabschluss eingetragen."}},
}


def test_the_page_wins_per_pension_field_and_what_it_created_joins_the_list():
    neu, gelegt = _legen(RENTEN_PAAR, RENTEN, RENTEN_SEITE)
    je = {e["id"]: e for e in neu["renten"]}
    assert [e["id"] for e in neu["renten"]] == ["gesetzlich", "police-a", "police-b", "bav"]
    assert (je["gesetzlich"]["cents"], je["gesetzlich"]["stand"]) == (160_000, "2026-09-30")
    assert (je["police-a"]["ab"], je["police-a"]["kosten_pa"]) == ("2051-01", 0.01)
    assert je["bav"]["stand_cents"] == 2_000_000 and "neu" not in neu
    assert gelegt.aus_seite == ["bav (Quelle, in der Seite angelegt)"]


def test_the_merged_pension_file_reads_like_both_files_did():
    neu, _ = _legen(RENTEN_PAAR, RENTEN, RENTEN_SEITE)
    assert RENTEN_PAAR.alt(RENTEN, RENTEN_SEITE) == RENTEN_PAAR.neu(neu)


def test_only_a_base_value_that_was_really_replaced_counts_as_overridden():
    """Ein leerer Wert der Basis (`stand: null`) ist kein Wert, den die Seite ueberschrieb."""
    neu, gelegt = _legen(RENTEN_PAAR, RENTEN, RENTEN_SEITE)
    assert gelegt.ueberschrieben == [("gesetzlich.cents", "150000"), ("police-a.ab", "2050-08")]
    je = {e["id"]: e for e in neu["renten"]}
    assert "`cents`: 150000" in je["gesetzlich"]["notiz"]
    assert "stand" not in je["gesetzlich"]["notiz"].replace("Bis zur Umstellung stand", "")


def test_the_note_of_the_base_comes_first_then_the_one_of_the_page():
    neu, gelegt = _legen(RENTEN_PAAR, RENTEN, RENTEN_SEITE)
    police = {e["id"]: e for e in neu["renten"]}["police-a"]
    assert police["notiz"] == ("Herleitung der Basis.\n\nIm Monatsabschluss gesetzt.\n\n"
                               "Bis zur Umstellung stand in der Datei: `ab`: 2050-08.")
    assert str(police["notiz_vom"]) == "2026-10-02"
    assert "police-a" in gelegt.notizen and "notizen.bereich" in gelegt.notizen
    assert neu["notizen"]["bereich"]["notiz"] == (
        "Was im Ruhestand hereinkommt.\n\nIm Monatsabschluss eingetragen.")


def test_a_pension_field_or_entry_no_reader_ever_took_is_reported():
    neu, gelegt = _legen(RENTEN_PAAR, RENTEN, RENTEN_SEITE)
    assert sorted(gelegt.ungelesen) == ["renten.ohne-quelle (keine Quelle dazu)",
                                        "renten.police-b.name"]
    assert {e["id"]: e for e in neu["renten"]}["police-b"]["name"] == "Police B"


def test_a_created_pension_with_the_id_of_a_base_one_is_a_failed_check():
    gelegt = paare.zusammenlegen(RENTEN_PAAR, RENTEN, {"neu": [{"id": "gesetzlich"}]})
    assert gelegt.fehler and "steht schon in" in gelegt.fehler[0]


def test_a_pension_setting_of_the_page_can_empty_a_value_of_the_base():
    seite = {"renten": {"police-a": {"ab": None}}}
    neu, _ = _legen(RENTEN_PAAR, RENTEN, seite)
    assert RENTEN_PAAR.alt(RENTEN, seite) == RENTEN_PAAR.neu(neu)
    assert RENTEN_PAAR.neu(neu)[1]["ab"] is None


# ---------------------------------------------------------------- abos und versicherungen

ABOS = {
    "abos": [
        {"id": "video", "name": "Videodienst", "kategorie": "abo/video", "konto": "alltag",
         "betrag": -99.99, "takt": 12, "faellig": date(2027, 3, 10), "weg": "direkt",
         "notiz": "Ein Jahresabo."},
        {"id": "office", "name": "Office", "kategorie": "abo/office", "konto": "alltag",
         "betrag": -69.0, "takt": 12, "faellig": date(2027, 11, 1),
         "vorrat_bis": date(2027, 11, 1), "notiz": "Beim Haendler gekauft."},
        {"id": "altes", "name": "Altes Abo", "kategorie": "abo/x", "konto": "alltag",
         "betrag": -5.0, "takt": 1, "faellig": date(2026, 12, 1), "notiz": "Gekuendigt."},
    ],
    "notizen": {"bereich": {"notiz": "Abos mit Termin."}},
}
ABOS_SEITE = {
    "abos": {
        "video": {"betrag_cents": -12_000, "buchungen": ["h1", "h2"], "notiz": "Preis erhoeht.",
                  "notiz_vom": "2026-10-01"},
        "office": {"geteilt": {"besetzung": [{"name": "Mitnutzer", "anteil_cents": 1500}],
                               "zeitraeume": []}},
        "altes": {"entfernt": True},
        "streaming": {"name": "Streaming", "kategorie": "abo/y", "konto": "alltag",
                      "betrag_cents": -500, "takt": 1, "faellig": "2026-12-15",
                      "buchungen": [], "ignoriert": [], "geteilt": None,
                      "unbekannt": 1},
        "weg-damit": {"entfernt": True},
    },
}


def test_the_page_wins_per_contract_field_and_a_hidden_entry_is_gone():
    neu, gelegt = _legen(ABOS_PAAR, ABOS, ABOS_SEITE)
    je = {e["id"]: e for e in neu["abos"]}
    assert list(je) == ["video", "office", "streaming"]
    assert "betrag" not in je["video"] and je["video"]["betrag_cents"] == -12_000
    assert je["video"]["buchungen"] == ["h1", "h2"]
    assert je["office"]["geteilt"]["besetzung"][0]["name"] == "Mitnutzer"
    assert gelegt.ausgeblendet == ["weg-damit", "altes"]
    # Ein Eintrag, der nur in der Seite stand und ausgeblendet war, kommt gar nicht erst vor.
    assert "weg-damit" not in je and gelegt.aus_seite == [
        "streaming (Vertrag, in der Seite angelegt)"]
    # Die Begruendung des ausgeblendeten steht danach bei der Notiz des Bereichs.
    assert neu["notizen"]["bereich"]["notiz"] == (
        "Abos mit Termin.\n\nAusgeblendet bis zur Umstellung: `altes` (Altes Abo). Gekuendigt.")
    # Leere Felder der Seite stehen nicht in der Datei.
    assert set(je["streaming"]) == {"id", "name", "kategorie", "konto", "betrag_cents", "takt",
                                    "faellig", "notiz"} - {"notiz"}


def test_the_merged_contract_file_reads_like_both_files_did():
    neu, _ = _legen(ABOS_PAAR, ABOS, ABOS_SEITE)
    assert ABOS_PAAR.alt(ABOS, ABOS_SEITE) == ABOS_PAAR.neu(neu)
    assert [a["id"] for a in ABOS_PAAR.neu(neu)] == ["video", "office", "streaming"]


def test_a_contract_value_the_page_replaced_stays_in_the_note_of_the_base_first():
    neu, gelegt = _legen(ABOS_PAAR, ABOS, ABOS_SEITE)
    video = {e["id"]: e for e in neu["abos"]}["video"]
    assert video["notiz"] == ("Ein Jahresabo.\n\nPreis erhoeht.\n\nBis zur Umstellung stand "
                              "in der Datei: `betrag_cents`: -9999.")
    assert str(video["notiz_vom"]) == "2026-10-01"
    assert ("video.betrag_cents", "-9999") in gelegt.ueberschrieben
    assert gelegt.notizen == ["video"]
    assert gelegt.ungelesen == ["streaming.unbekannt"]


def test_insurances_are_merged_by_the_same_machine():
    basis = {"versicherungen": [
        {"id": "haftpflicht", "name": "Haftpflicht", "kategorie": "versicherung/phv",
         "konto": "alltag", "betrag": -6.0, "takt": 12, "faellig": date(2027, 1, 15)}]}
    seite = {"versicherungen": {"haftpflicht": {"faellig": "2028-01-15", "buchungen": ["x"]}}}
    neu, _ = _legen(VERSICHERUNGEN_PAAR, basis, seite)
    [eintrag] = neu["versicherungen"]
    assert (str(eintrag["faellig"]), eintrag["buchungen"]) == ("2028-01-15", ["x"])
    assert VERSICHERUNGEN_PAAR.alt(basis, seite) == VERSICHERUNGEN_PAAR.neu(neu)
    assert [a["id"] for a in VERSICHERUNGEN_PAAR.neu(neu)] == ["haftpflicht"]


# ---------------------------------------------------------- im Datenordner: der Lauf

def _drei_paare(tmp_path: Path) -> Path:
    config = _config(tmp_path, **{
        "renten.yaml": RENTEN, "renten_custom.yaml": RENTEN_SEITE,
        "abos.yaml": ABOS, "abos_custom.yaml": ABOS_SEITE,
        "versicherungen.yaml": {"versicherungen": []},
        "versicherungen_custom.yaml": {"versicherungen": {"phv": {
            "name": "Haftpflicht", "kategorie": "versicherung/phv", "konto": "alltag",
            "betrag_cents": -600, "takt": 12, "faellig": "2027-01-15"}}}})
    return config.parent


def test_the_run_merges_pensions_contracts_and_insurances_and_a_second_run_does_nothing(tmp_path):
    wurzel = _drei_paare(tmp_path)
    seiten = ("renten_custom.yaml", "abos_custom.yaml", "versicherungen_custom.yaml")
    vorher = {n: (wurzel / "config" / n).read_bytes() for n in seiten}
    plan, sicherung, bericht = umstellen.ausfuehren(wurzel, heute=HEUTE)

    assert not plan.fehler, plan.fehler
    assert sorted(p.name for p in (wurzel / "config").iterdir()) == [
        "abos.yaml", "renten.yaml", "versicherungen.yaml"]
    assert {n: (sicherung / "config" / n).read_bytes() for n in vorher} == vorher
    text = bericht.read_text(encoding="utf-8")
    for seite, basis in zip(seiten, ("renten", "abos", "versicherungen"), strict=True):
        assert f"Zusammengelegt: `{seite}` in `{basis}.yaml`" in text
    assert "Ausgeblendet" in text and "`altes`" in text

    summe = _pruefsumme(wurzel)
    plan, sicherung, bericht = umstellen.ausfuehren(wurzel, heute=HEUTE)
    assert not plan.zu_tun and sicherung is None and bericht is None
    assert _pruefsumme(wurzel) == summe


@pytest.mark.parametrize("name", ["renten", "abos", "versicherungen"])
def test_a_data_folder_with_only_the_page_file_gets_it_as_the_base_file(tmp_path, name):
    inhalt = {"renten": RENTEN_SEITE, "abos": {"abos": {
                  "video": {"name": "Videodienst", "kategorie": "abo/video", "konto": "alltag",
                            "betrag_cents": -12_000, "takt": 12, "faellig": "2027-03-10",
                            "notiz": "Preis erhoeht."},
                  "altes": {"entfernt": True}}},
              "versicherungen": {"versicherungen": {"phv": {
                  "name": "Haftpflicht", "kategorie": "versicherung/phv", "konto": "alltag",
                  "betrag_cents": -600, "takt": 12, "faellig": "2027-01-15"}}}}[name]
    config = _config(tmp_path, **{f"{name}_custom.yaml": inhalt})
    plan, _, _ = umstellen.ausfuehren(config.parent, heute=HEUTE)
    assert not plan.fehler, plan.fehler
    assert sorted(p.name for p in config.iterdir()) == [f"{name}.yaml"]
    assert not umstellen.planen(config).offen


@pytest.mark.parametrize("name", ["renten", "abos", "versicherungen"])
def test_a_data_folder_with_only_the_base_file_has_nothing_to_do_for_these_either(tmp_path, name):
    inhalt = {"renten": RENTEN, "abos": ABOS, "versicherungen": {"versicherungen": []}}[name]
    config = _config(tmp_path, **{f"{name}.yaml": inhalt})
    assert not umstellen.planen(config).offen


def test_comments_of_a_pension_pair_become_notes_before_the_two_are_merged(tmp_path):
    config = _config(tmp_path, **{
        "renten.yaml": "renten:\n  - id: gesetzlich\n    name: Rente\n    cents: 100\n"
                       "    # Aus dem Schreiben.\n    stand: null\n",
        "renten_custom.yaml": "renten:\n  gesetzlich:\n    # Im Abschluss.\n    cents: 200\n"})
    umstellen.ausfuehren(config.parent, heute=HEUTE)
    [rente] = _gelesen(config, "renten.yaml")["renten"]
    assert rente["notiz"].startswith("Aus dem Schreiben.\n\nIm Abschluss.")
    assert rente["cents"] == 200

"""Einen bestehenden Datenordner auf den Stand dieses Codes bringen.

Die Startvorlagen (`vorgaben/`) kommen nur dorthin, wo eine Datei fehlt, und
eine vorhandene wird nie angefasst. Was der Code spaeter neu kennt, erreicht
einen Datenordner, der schon besteht, damit nicht. Gefunden bei 4.3: Das
Merkmal `einmalig` steht in der mitgelieferten Taxonomie, nicht in der eines
bestehenden Haushalts; der Block `einmalig` bliebe leer, und Hochrechnung,
Ziele und Treffer-Check zaehlten die Kaufnebenkosten wieder mit, ohne Hinweis.

Zwei Teile, beide ohne Folge fuer eine Zahl, wo der Datenordner schon auf dem
Stand ist:

* `taxonomie` -- `config/taxonomy.yaml` bekommt das Merkmal, wenn sie es
  nirgends kennt. Als Text eingefuegt, nicht neu geschrieben: die Datei traegt
  ihre Begruendungen in Kommentaren, und ein YAML-Schreiber verwirft jeden.
* `daten` -- ruft `taxonomie` und laedt die Kategorien in die Datenbank, wenn
  die Taxonomie ein Merkmal nennt, das dort keine Zeile hat. (Die Spalte
  `mgmt_categories.einmalig` selbst legt `ledger.db.connect` an.)

Aufgerufen wird es an den Stellen, an denen ein Datenordner zum ersten Mal mit
neuem Code zusammentrifft: `finctl init`, jeder Befehl, der das Hauptbuch
braucht, und der Start der App.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import yaml

from finctl import dateien
from finctl.pfade import CONFIG_DIR

#: Die Kategorie, die das Merkmal bekommt: eine Anschaffung geschieht einmal,
#: und was dort gebucht ist, kommt nicht wieder. Dieselbe wie in der
#: mitgelieferten Taxonomie (`vorgaben/taxonomy.yaml`).
ELTERN = "immobilie"
KIND = "kaufnebenkosten"
MERKMAL = "einmalig"


def _knoten(wurzel: yaml.Node, *pfad: str) -> yaml.Node | None:
    """Der Wert unter einem Schluesselpfad im Knotenbaum, sonst `None`."""
    aktuell = wurzel
    for schluessel in pfad:
        if not isinstance(aktuell, yaml.MappingNode):
            return None
        aktuell = next((wert for key, wert in aktuell.value
                        if getattr(key, "value", None) == schluessel), None)
        if aktuell is None:
            return None
    return aktuell


def _merkmale(spec: dict) -> list:
    """Die Werte, die das Merkmal in den Verwaltungskategorien hat (am Ast oder am Kind).

    Leer heisst: nirgends genannt. Auch `einmalig: false` ist eine Nennung: Dann
    hat der Haushalt es gesehen und entschieden. Ein Wort im Kommentar zaehlt
    nicht, darum der geparste Baum.
    """
    werte = []
    for node in (spec.get("management") or {}).values():
        werte += [node[MERKMAL]] if MERKMAL in node else []
        for kind in (node.get("children") or {}).values():
            werte += [kind[MERKMAL]] if isinstance(kind, dict) and MERKMAL in kind else []
    return werte


def _mit_merkmal(text: str, wert: yaml.Node) -> str | None:
    """Der Text, in dem die Kategorie das Merkmal traegt; `None`, wenn die Form fremd ist.

    Gekonnt sind die zwei Formen, die die Taxonomie benutzt: `{name: X, ...}`
    und der nackte Name. Alles andere ist von Hand zu setzen.
    """
    anfang, ende = wert.start_mark.index, wert.end_mark.index
    stueck = text[anfang:ende]
    if isinstance(wert, yaml.MappingNode) and wert.flow_style and stueck.endswith("}"):
        return text[:ende - 1].rstrip() + f", {MERKMAL}: true" + text[ende - 1:]
    if isinstance(wert, yaml.ScalarNode) and wert.style is None:
        return text[:anfang] + f"{{name: {stueck}, {MERKMAL}: true}}" + text[ende:]
    return None


def _gesetzt(text: str) -> bool:
    """Steht im neuen Text die Kategorie mit dem Merkmal, und ist er lesbar?"""
    try:
        spec = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return False
    kind = ((spec.get("management") or {}).get(ELTERN) or {}).get("children", {}).get(KIND)
    return isinstance(kind, dict) and kind.get(MERKMAL) is True


def taxonomie(config_dir: Path | None = None) -> list[str]:
    """`taxonomy.yaml` das Merkmal geben, wenn sie es nirgends kennt.

    Gibt zurueck, was zu melden ist: eine Zeile, wenn die Datei geaendert
    wurde, oder eine Zeile mit der Bitte, es von Hand zu tun. Leer, wenn
    nichts zu tun ist.
    """
    pfad = (config_dir or CONFIG_DIR) / "taxonomy.yaml"
    if not pfad.exists():
        return []
    text = pfad.read_text(encoding="utf-8")
    spec = yaml.safe_load(text) or {}
    if _merkmale(spec):
        return []
    wert = _knoten(yaml.compose(text), "management", ELTERN, "children", KIND)
    if wert is None:
        return []  # die Kategorie gibt es in diesem Haushalt nicht
    neu = _mit_merkmal(text, wert)
    if neu is None or not _gesetzt(neu):
        von_hand = (f"config/taxonomy.yaml: {ELTERN}/{KIND} braucht `{MERKMAL}: true`, "
                    "und die Zeile ist nicht in einer Form, die sich selbst aendern laesst. "
                    "Bitte von Hand eintragen.")
        return [von_hand]
    dateien.schreiben_wenn_geaendert(pfad, neu)
    return [f"config/taxonomy.yaml: {ELTERN}/{KIND} traegt jetzt `{MERKMAL}: true`"]


def daten(conn: sqlite3.Connection, config_dir: Path | None = None) -> list[str]:
    """Taxonomie nachfuehren und, wo noetig, in die Datenbank laden."""
    from finctl.tax import taxonomy as tx

    config_dir = config_dir or CONFIG_DIR
    meldungen = taxonomie(config_dir)
    pfad = config_dir / "taxonomy.yaml"
    if not pfad.exists():
        return meldungen
    try:
        ohne_zeile = conn.execute(
            f"SELECT COUNT(*) FROM mgmt_categories WHERE {MERKMAL} = 1").fetchone()[0] == 0
    except sqlite3.OperationalError:  # noch kein Schema: `finctl init` legt es an
        return meldungen
    if ohne_zeile and any(_merkmale(tx.load_spec(pfad))):
        tx.load_into_db(conn, pfad)
        conn.commit()
        meldungen.append("Kategorien neu geladen: das Merkmal "
                         f"`{MERKMAL}` steht jetzt auch in der Datenbank")
    return meldungen


def beim_start() -> list[str]:
    """Der Start der App: nachfuehren, wenn es ein Hauptbuch gibt, und melden."""
    from finctl.ledger import db as ledger
    from finctl.pfade import DB_PATH

    if not DB_PATH.exists():
        return []
    conn = ledger.connect(DB_PATH)
    try:
        meldungen = daten(conn)
    finally:
        conn.close()
    for zeile in meldungen:
        print(f"Nachgefuehrt: {zeile}", flush=True)
    return meldungen

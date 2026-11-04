"""Die Reihe, zu der eine zugeordnete Buchung gehoert.

EINE DEFINITION FUER BEIDE SEITEN -- Vertraege wie Planzeilen. Eine
Handentscheidung zeigt auf eine Buchung: "das hier ist die PKV", "das hier ist
die Miete, die wegfaellt". Gemeint ist nie die eine Buchung, sondern die
Reihe: derselbe Zahlungsempfaenger in derselben Kategorie, Monat fuer Monat.

Ohne diesen Schritt haengt die Prognose daran, wie viele Haken jemand gesetzt
hat. Ein Vertrag, von dem nur eine Handvoll Buchungen angehakt war, liess den
ganzen Rest im Median stehen und buchte seinen Termin trotzdem: derselbe
Beitrag zweimal, Monat fuer Monat, ohne dass irgendeine Seite es gesagt haette.

Erkannt wird die Reihe an `counterparty_norm` und NICHT am Betrag allein: ein
Beitrag steigt, ein Tarif wechselt, der Empfaenger bleibt. Begrenzt ist sie
auf die Kategorie der angehakten Buchung.

`betrag_cents` engt weiter ein, wo einer bekannt ist -- ein Vertrag kennt
seinen. Derselbe Empfaenger in derselben Kategorie ist naemlich nicht immer
dieselbe Sache: bei Amazon liegen Einkauf und Abo unter einem Namen, und nur
das Abo gehoert zum Vertrag. Wer einen Betrag mitgibt, bekommt nur, was ihm
nahekommt.

Eine Buchung ohne Gegenpartei zieht nichts nach sich. Sie steht fuer sich, und
alles andere waere geraten.

Schreibt die Bank denselben Empfaenger neu und hat der Haushalt beide
Schreibweisen zusammengefuehrt (`zusammen` in `reihen_custom.yaml`), gehoeren
beide zur Reihe: Sonst stuende die neue neben dem Vertrag, und sein Beitrag
zaehlte wieder zweimal. Regeln und Handentscheidungen bleiben bei
`counterparty_norm`.

Liegt im Hauptbuch und nicht bei der Prognose, weil Vertraege (`abos.py`) und
Prognose sie beide brauchen -- und keins der beiden Module das andere
voraussetzen darf (`finctl/module.py`).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping

from finctl import notizen as _notizen
from finctl.dateien import yaml_lesen
from finctl.pfade import CONFIG_DIR

#: Die Datei und der Schluessel der zusammengefuehrten Schreibweisen.
DATEI = "reihen_custom.yaml"
ZUSAMMEN = "zusammen"

#: Wie weit eine Buchung vom Vertragsbetrag abweichen darf und noch als
#: derselbe Posten gilt. Ein Viertel ist grosszuegig fuer eine Beitrags-
#: erhoehung -- die bewegt sich im Messfenster im niedrigen Prozentbereich --
#: und weist trotzdem ab, was nur zufaellig beim selben Empfaenger liegt: ein
#: Einkauf neben einem Abo ist meist um ein Vielfaches daneben, nicht um ein
#: Viertel. Ein Vorzeichenwechsel, also eine Erstattung, liegt immer draussen.
TOLERANZ = 0.25

_PAARE = """
    SELECT DISTINCT t.counterparty_norm AS gegenpartei,
           s.mgmt_category_id AS kategorie
    FROM   transactions t JOIN splits s ON s.transaction_id = t.id
    WHERE  t.dedup_hash IN ({platz})
"""

_REIHE = """
    SELECT t.dedup_hash, s.amount_cents
    FROM   transactions t JOIN splits s ON s.transaction_id = t.id
    WHERE  t.counterparty_norm = ? AND s.mgmt_category_id IS ?
"""


def zusammen_aufloesen(zusammen: Mapping[str, str]) -> dict[str, str]:
    """Je Schreibweise die Gegenpartei, unter der ihre Reihe steht: Zeigt ein Ziel selbst
    auf ein anderes, gilt das letzte der Kette. Ein Kreis (a auf b, b auf a) ist ein Fehler."""
    aus: dict[str, str] = {}
    for schreibweise in zusammen:
        gesehen = [schreibweise]
        ziel = zusammen[schreibweise]
        while ziel in zusammen:
            if ziel in gesehen:
                raise ValueError("zusammen: " + " -> ".join([*gesehen, ziel]) + " ist ein Kreis")
            gesehen.append(ziel)
            ziel = zusammen[ziel]
        aus[schreibweise] = ziel
    return aus


def _ziele() -> dict[str, str]:
    """Die aufgeloesten Schreibweisen aus der Datei; ohne Datei keine. Geprueft wird die
    Datei beim Lesen fuer die Vorschau (`reihen.zusammen`)."""
    pfad = CONFIG_DIR / DATEI
    if not pfad.exists():
        return {}
    roh = (yaml_lesen(pfad) or {}).get(ZUSAMMEN) or {}
    return zusammen_aufloesen(_notizen.ohne(roh))


def _schreibweisen(gegenpartei: str, ziele: Mapping[str, str]) -> set[str]:
    """Die Gegenpartei und alle Schreibweisen, die mit ihr zu einer Reihe gehoeren."""
    kopf = ziele.get(gegenpartei, gegenpartei)
    return {kopf, gegenpartei, *(s for s, z in ziele.items() if z == kopf)}


def paare(conn: sqlite3.Connection,
          buchungen) -> list[tuple[str, str | None]]:
    """Die (Gegenpartei, Kategorie)-Paare der angehakten Buchungen."""
    buchungen = sorted(set(buchungen or []))
    if not buchungen or conn is None:
        return []
    platz = ",".join("?" * len(buchungen))
    return [(r[0], r[1]) for r in
            conn.execute(_PAARE.format(platz=platz), buchungen) if r[0]]


def hashes(conn: sqlite3.Connection, buchungen,
           betrag_cents: int | None = None) -> list[str]:
    """Die angehakten Buchungen UND die uebrigen derselben Reihe, auch unter einer
    zusammengefuehrten Schreibweise.

    Was hier herauskommt, ist die Menge, die eine Erklaerung aus der Messung
    nimmt: der Vertrag ersetzt seine ganze Spur im Ledger, nicht die Haelfte
    davon. Angehaktes bleibt immer drin -- eine Handentscheidung schlaegt
    jede Regel.
    """
    alle = set(buchungen or [])
    grenze = abs(betrag_cents) * TOLERANZ if betrag_cents else None
    gefunden = paare(conn, alle)
    ziele = _ziele() if gefunden else {}
    for gegenpartei, kategorie in gefunden:
        for name in _schreibweisen(gegenpartei, ziele):
            for dedup_hash, cents in conn.execute(_REIHE, (name, kategorie)):
                if grenze is None or abs(cents - betrag_cents) <= grenze:
                    alle.add(dedup_hash)
    return sorted(alle)

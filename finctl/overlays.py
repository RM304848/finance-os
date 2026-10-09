"""Das Overlay-Muster an einer Stelle.

Zwei Dateien je Sache. Die eine ist von Hand geschrieben und traegt die
Begruendung -- warum ein Teil des Notgroschens jemand anderem gehoert, wie
eine Anfangsrestschuld rueckwaerts gerechnet wurde. Die andere schreibt das
Dashboard, und sie enthaelt nur Zahlen. Beim Lesen gewinnt die zweite; die
erste wird nie angefasst, sonst waere die Begruendung beim ersten Klick weg.

`balances.yaml` / `balances_custom.yaml`, `goals.yaml` / `ziele_custom.yaml` --
zweimal dasselbe, jedesmal neu geschrieben. Hier steht es einmal. (Schritt 5 legt
die Paare Bereich fuer Bereich zusammen; `loans` und `properties` sind seit N.3c je
eine Datei und stehen nicht mehr hier.)

Die Kontountergrenzen und die Gehaltsuntergrenze schrieben direkt in die
Datenbank. Datenbank weg hiess: diese Zahlen weg, obwohl jede YAML und jeder
Kontoauszug noch dalag. Genau die Zahlen, die man nicht aus einem Auszug
zurueckgewinnen kann, weil sie nirgends gebucht sind.
"""

from __future__ import annotations

from typing import Any

from finctl import notizen as _notizen
from finctl.dateien import schreiben_wenn_geaendert, yaml_lesen
from finctl.pfade import CONFIG_DIR


def lesen(datei: str, schluessel: str) -> dict[str, Any]:
    pfad = CONFIG_DIR / datei
    if not pfad.exists():
        return {}
    spec = yaml_lesen(pfad) or {}
    return spec.get(schluessel) or {}


def schreiben(datei: str, schluessel: str, daten: dict[str, Any],
              kopf: str) -> None:
    """Mit Kopf, damit die Datei erklaert, was sie ist.

    Wer sie in einem Jahr im Editor oeffnet, soll nicht raten muessen, warum
    dieselbe Zahl an zwei Stellen steht und welche gewinnt.
    """
    import yaml

    sauber = {k: v for k, v in daten.items() if v not in (None, {}, "")}
    pfad = CONFIG_DIR / datei
    schreiben_wenn_geaendert(
        pfad, kopf + yaml.safe_dump(_notizen.mit_bereichen({schluessel: sauber}, pfad),
                                    allow_unicode=True, sort_keys=True))


EINSTELLUNGEN_KOPF = """# Im Dashboard gesetzte Stellschrauben.
#
# Ueberschreibt, was config/assumptions.yaml und config/forecast.yaml
# dokumentiert vorgeben. Die Basisdateien bleiben unangetastet, weil dort die
# Begruendung zu jeder Zahl steht -- und die Begruendung ist das, was am
# schnellsten verfaellt.
#
# `salary_floor_cents`   : die Untergrenze, mit der die Prognose rechnen darf
# `floor_cents:<konto>`  : das Mindestniveau eines einzelnen Kontos

"""


def einstellungen() -> dict[str, Any]:
    # Die Schluessel sind die Einstellungen selbst: eine Notiz gehoert nicht hierher.
    return _notizen.ohne(lesen("settings_custom.yaml", "einstellungen"))


def einstellung_setzen(key: str, value: Any) -> None:
    daten = einstellungen()
    if value in (None, ""):
        daten.pop(key, None)
    else:
        daten[key] = value
    schreiben("settings_custom.yaml", "einstellungen", daten, EINSTELLUNGEN_KOPF)


def anwenden(conn) -> None:
    """Die Einstellungen aus `settings_custom.yaml` in die Datenbank spiegeln.

    Beim `init` aufgerufen, damit eine frisch gebaute Datenbank denselben
    Stand hat wie die verlorene. Die Datenbank bleibt damit das, was sie sein
    soll: eine ableitbare Sicht, keine Ablage. (Die Zahlen der Objekte spiegelt
    `objekte.in_db`.)
    """
    from finctl.ledger.db import now_iso

    for key, value in einstellungen().items():
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (str(key), str(value), now_iso()))
    conn.commit()


SICHERUNG_KOPF = """# Im Dashboard gesetztes Backup-Ziel.
#
# Ueberschreibt config/backup.yaml. Die Basisdatei bleibt unangetastet, weil
# dort steht, WARUM nur zwoelf Staende aufbewahrt werden und was das Archiv
# enthaelt -- und weil sie auf einer frischen Installation die Vorlage ist.
#
# `directory` : wohin gesichert wird. Cloud-Ordner, externe Platte, USB-Stick.
# `keep`      : wie viele Staende bleiben. Aeltere werden beim Schreiben
#               geloescht.
"""


def sicherung() -> dict[str, Any]:
    return lesen("backup_custom.yaml", "backup")


def sicherung_setzen(felder: dict[str, Any]) -> None:
    daten = sicherung()
    for k, v in felder.items():
        if v in (None, ""):
            daten.pop(k, None)
        else:
            daten[k] = v
    schreiben("backup_custom.yaml", "backup", daten, SICHERUNG_KOPF)

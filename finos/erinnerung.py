"""Die Erinnerung zum Monatsabschluss: am 5. ein Hinweis aufs Geraet (ADR 0003).

Am 5. ab 09:00 Uhr (Berlin) rechnet der Server den Monatsabschluss, so wie die Seite ihn am 5.
zeigt. Sind Positionen offen, geht ein generischer Hinweis an jedes Geraet der Nutzer, die den
Abschluss sehen duerfen. Er nennt nur Anzahlen, zuerst die fehlenden Kontoauszuege: keinen Betrag,
kein Konto, keinen Namen.

Einmal im Monat: der Monat wird in `push_erinnerung` beansprucht, BEVOR gesendet wird, mit einem
einzigen bedingten Schreibzugriff. Das gilt auch, wenn nichts offen ist, damit nicht jede Minute
neu gerechnet wird. Stuerzt der Prozess dazwischen ab, fehlt die Erinnerung lieber, als dass sie
doppelt kommt. Nicht nachgeholt: war der Server am 5. aus, kommt fuer diesen Monat nichts mehr.

Die Schleife im Server ruft `tick` jede Minute, im Arbeitsfaden. Sie faengt jeden Fehler, damit
der Server nie wegen einer Erinnerung faellt. `FINOS_ERINNERUNG=0` schaltet sie aus.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
import os
import sqlite3
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from finos import basispfad, pfade, push
from finos import monatsabschluss as _ma
from finos.ledger import db as ledger

log = logging.getLogger(__name__)

ZEITZONE = "Europe/Berlin"
TAG = 5
ERST_UM = dt.time(9, 0)
#: Wie oft die Schleife nachsieht.
INTERVALL_SEKUNDEN = 60
#: `FINOS_ERINNERUNG=0` schaltet die Schleife aus (Tests, eine zweite Instanz).
UMGEBUNG = "FINOS_ERINNERUNG"
TITEL = "Monatsabschluss"
#: Die Rollen, die den Monatsabschluss sehen duerfen (`zugriff.py`: Klasse `lesen`).
SEHEN = ("user", "superuser")


@dataclass(frozen=True)
class Ergebnis:
    """Was `tick` an diesem Tag getan hat."""

    monat: str       # JJJJ-MM, der Monat, an dessen Anfang gemeldet wurde
    offen: int       # Positionen, die der Abschluss offen zeigt
    abos: int        # an wie viele Geraete ging es
    gesendet: int    # wie viele hat der Push-Dienst angenommen


def _beanspruchen(con: sqlite3.Connection, monat: str) -> bool:
    """Traegt den Monat ein; `True`, wenn *dieser* Aufruf ihn bekommen hat."""
    zeile = con.execute(
        "INSERT INTO push_erinnerung (monat, beansprucht_am) "
        "VALUES (?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now')) ON CONFLICT (monat) DO NOTHING",
        (monat,))
    con.commit()
    return zeile.rowcount == 1


def _empfaenger(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """Die Abos der Nutzer, die den Abschluss sehen duerfen; die anderen bekommen nichts.

    Ohne die Tabellen von zugang gibt es keine Nutzer, also auch keinen Empfaenger. Sie entstehen
    beim ersten Aufruf der Anmeldung; bis dahin ist das kein Fehler.
    """
    if con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'zugang_role'"
                   ).fetchone() is None:
        return []
    platzhalter = ", ".join("?" * len(SEHEN))
    return con.execute(
        "SELECT p.* FROM push_abo p WHERE EXISTS (SELECT 1 FROM zugang_role r "
        f"WHERE r.user_id = p.nutzer_id AND r.role IN ({platzhalter})) ORDER BY p.id",
        SEHEN).fetchall()


def _zeile(text: str) -> dict:
    return {"titel": TITEL, "text": text, "tag": "monatsabschluss",
            "url": basispfad.zu("/monatsabschluss"),
            "icon": basispfad.zu("/statisch/symbol-192.png")}


def _zaehlen(abschluss: _ma.Abschluss) -> tuple[int, int]:
    """Offene Kontoauszuege (k) und alle anderen offenen Staende (o)."""
    offene = [p for p in abschluss.posten if not p.erledigt]
    k = sum(1 for p in offene if p.gruppe == "konten")
    return k, len(offene) - k


def _text(k: int, o: int) -> str:
    """Der Text lautet mit den Kontoauszuegen. Nur Anzahlen, keine Namen, keine Betraege."""
    auszuege = "1 Kontoauszug fehlt" if k == 1 else f"{k} Kontoauszüge fehlen"
    staende = "1 weiterer Stand" if o == 1 else f"{o} weitere Stände"
    if k and o:
        return f"{auszuege}, dazu {staende}."
    if k:
        return f"{auszuege}."
    return "1 Stand ist noch offen." if o == 1 else f"{o} Stände sind noch offen."


def nutzlast(k: int, o: int) -> dict:
    """Die Erinnerung: Kontoauszuege zuerst, dann die uebrigen Staende, als Anzahlen."""
    return _zeile(_text(k, o))


def testnutzlast() -> dict:
    """Die Testmeldung aus dem Knopf auf der Seite: dieselbe Form, ein fester Text."""
    return _zeile("Testmeldung: So sieht eine Erinnerung aus.")


def tick(con: sqlite3.Connection, jetzt: dt.datetime) -> Ergebnis | None:
    """Ein Durchlauf; `jetzt` ist die Uhr (mit Zeitzone).

    `None`, wenn heute nichts anstand: nicht der 5., noch vor 09:00, oder der Monat ist schon
    beansprucht. Sonst das Ergebnis, auch wenn nichts gesendet wurde.
    """
    lokal = jetzt.astimezone(ZoneInfo(ZEITZONE))
    if lokal.day != TAG or lokal.time() < ERST_UM:
        return None
    monat = f"{lokal:%Y-%m}"
    if not _beanspruchen(con, monat):
        return None
    k, o = _zaehlen(_ma.abschluss(con, lokal.date()))
    if k + o == 0:
        return Ergebnis(monat, 0, 0, 0)
    abos = _empfaenger(con)
    if not abos:
        return Ergebnis(monat, k + o, 0, 0)
    text = nutzlast(k, o)
    gesendet = sum(push.senden(con, abo, text) for abo in abos)
    return Ergebnis(monat, k + o, len(abos), gesendet)


# ------------------------------------------------------------------ Schleife

def _durchlauf() -> None:
    """Ein Tick mit eigener Verbindung -- im Arbeitsfaden, denn Senden wartet aufs Netz."""
    con = ledger.connect(pfade.DB_PATH)
    try:
        ergebnis = tick(con, dt.datetime.now(dt.UTC))
    finally:
        con.close()
    if ergebnis is not None:
        log.info("Erinnerung zum Monatsabschluss %s: %s offen, %s von %s Geraeten gesendet.",
                 ergebnis.monat, ergebnis.offen, ergebnis.gesendet, ergebnis.abos)


async def schleife() -> None:
    """Jede Minute ein Tick, bis die Aufgabe abgebrochen wird. Faellt nie wegen eines Fehlers."""
    while True:
        try:
            await asyncio.to_thread(_durchlauf)
        except Exception:
            log.exception("Die Erinnerung zum Monatsabschluss hat einen Durchlauf verloren")
        await asyncio.sleep(INTERVALL_SEKUNDEN)


def aktiv() -> bool:
    return os.environ.get(UMGEBUNG, "1") != "0"


@contextlib.asynccontextmanager
async def laufen():
    """Startet die Schleife fuer die Dauer des `async with`-Blocks (Lebensdauer der App)."""
    aufgabe = asyncio.create_task(schleife()) if aktiv() else None
    try:
        yield aufgabe
    finally:
        if aufgabe is not None:
            aufgabe.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await aufgabe

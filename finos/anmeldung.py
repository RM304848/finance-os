"""Anmeldung: Finance OS haengt an `zugang`, dem gemeinsamen Anmeldebaustein der Heim-Apps.

zugang haelt, wer sich anmelden darf (Nutzer, Passwoerter, Rollen, Sitzungen) -- in vier
Tabellen `zugang_*` im Hauptbuch selbst, damit Sicherung und Wiederherstellung sie mitnehmen.
Hier steht nur, was finos dazu braucht: die Rollen, die Uebernahme des alten Haushaltspassworts
und die Wahl des Modus fuer einen Bestand.

Finance OS kennt keine Besitzer je Zeile: ein Datenordner ist ein Haushalt, und wer die Rolle
`user` hat, sieht ihn ganz (Entscheidung vom 02.12.2026; kommt eine Sicht je Person, wird das
Datenmodell gesamt umgebaut und migriert). Ob jemand etwas darf, sagt allein `zugriff.py`.

Kein Web hier: dieses Modul kennt FastAPI nicht, nur die Datenbank, server.yaml und zugang.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import shutil
import sqlite3
import threading
from pathlib import Path

import yaml
from filelock import FileLock
from zugang import ModeError, StartupError, Zugang

from finos import pfade
from finos.web import auth

APP = "finos"
#: Adressen, an die die Pruefvorschau ohne Anmeldung gebunden sein darf (cli.py `serve`).
_LOKAL = ("127.0.0.1", "localhost", "::1")
#: Alle drei: `user` liest und erfasst, `superuser` pflegt (Regeln, Konten, Einlesen),
#: `admin` betreibt (Sicherung, Update, Nutzer) und sieht nie Finanzen (zugriff.py).
ROLLEN = ("user", "superuser", "admin")
#: Eigene Seiten fuer zugang: `login.html`, `setup.html`, `denied.html`.
VORLAGEN = Path(__file__).resolve().parent / "web" / "templates"

#: Ein Fehler mit einem Satz fuer den Menschen (zugangs `ModeError`).
KontoFehler = ModeError

#: Was im alten Haushaltspasswort-Hash steht: scrypt, salz$hash, beides base64.
_ALT = "scrypt-alt$"


def _alt_pruefen(gespeichert: str, passwort: str) -> bool:
    """Der Hash der alten Anmeldung; zugang ruft das nur fuer Hashes, die nicht argon2 sind,
    und ersetzt den Hash nach dem ersten Erfolg."""
    if not gespeichert.startswith(_ALT):
        return False
    try:
        salz_b64, hash_b64 = gespeichert[len(_ALT):].split("$", 1)
        erwartet = base64.b64decode(hash_b64)
        berechnet = hashlib.scrypt(passwort.encode(), salt=base64.b64decode(salz_b64),
                                   n=2**14, r=8, p=1)
    except ValueError:
        return False
    return hmac.compare_digest(berechnet, erwartet)


def personenname() -> str:
    """Wie der Nutzer heisst, der aus dem Haushaltspasswort wird. Ohne Angabe: „Ich“."""
    return "Ich"


# ------------------------------------------------------------------- zugang

_ZUGAENGE: dict[str, Zugang] = {}
#: Die ersten Anfragen kommen gleichzeitig; die Uebernahme darf nur einmal laufen.
_SPERRE = threading.Lock()


def neu(env: dict | None = None, store: Path | str | None = None) -> Zugang:
    """Ein frisches `Zugang`. `env=None`: die echte Umgebung; `store=None`: das Hauptbuch.

    Einen Bestand (altes Passwort oder vorhandene Daten) uebernimmt es dabei gleich, damit
    nach dem Umstieg kein Startbildschirm vor Daten steht.
    """
    z = Zugang(app=APP, roles=ROLLEN, store=store or pfade.DB_PATH, env=env,
               templates=VORLAGEN, legacy_verify=_alt_pruefen)
    # Auch ueber Prozesse hinweg nur einmal: App, Terminal und Seitenlauf teilen das Hauptbuch.
    with FileLock(f"{z.store.path}.anmeldung.lock", timeout=30):
        uebernehmen(z)
    return z


def zugang() -> Zugang:
    """Das eine `Zugang` je Hauptbuch (Tests biegen `pfade.DB_PATH` um oder ersetzen dies)."""
    schluessel = str(pfade.DB_PATH)
    with _SPERRE:
        if schluessel not in _ZUGAENGE:
            _ZUGAENGE[schluessel] = neu()
    return _ZUGAENGE[schluessel]


def vergessen() -> None:
    """Fuer Tests."""
    _ZUGAENGE.clear()


def ohne_passwort_pruefen(env, host: str | None = None) -> None:
    """Die Pruefvorschau (`FINOS_OHNE_PASSWORT=1`) darf nur lokal und nie oeffentlich laufen.

    Mit diesem Schalter laesst die App jede Anfrage ohne Anmeldung durch, und zwar fuer den
    ganzen Prozess: Eine Anfrage von 127.0.0.1 belegt nichts, denn ein Vermittler wie
    Tailscale Funnel leitet fremde Anfragen genauso von dort weiter. Deshalb verweigert der
    Start die Kombination mit einem oeffentlichen Namen und mit einer Adresse im Netz.
    """
    if env.get("FINOS_OHNE_PASSWORT") != "1":
        return
    if (env.get("FINOS_PUBLIC_URL") or "").strip():
        raise StartupError(
            "FINOS_OHNE_PASSWORT=1 und FINOS_PUBLIC_URL schliessen sich aus: Die Pruefvorschau "
            "ohne Anmeldung gibt es nur auf diesem Computer, nicht unter einem "
            "oeffentlichen Namen.")
    if host is not None and host not in _LOKAL:
        raise StartupError(
            f"FINOS_OHNE_PASSWORT=1 geht nur mit 127.0.0.1, nicht mit {host}.")


# ----------------------------------------------------------------- Uebernahme

def _hat_daten(db: str) -> bool:
    try:
        con = sqlite3.connect(db)
    except sqlite3.Error:
        return False
    try:
        return bool(con.execute("SELECT 1 FROM accounts LIMIT 1").fetchone())
    except sqlite3.Error:
        return False
    finally:
        con.close()


def uebernehmen(z: Zugang) -> str | None:
    """Einen Bestand ohne gewaehlten Modus auf zugang bringen. Gibt zurueck, was geschah.

    - Ein Haushaltspasswort in `server.yaml`: ein lokaler Nutzer mit allen Rollen und genau
      diesem Passwort (der alte Hash wird beim ersten Anmelden durch argon2 ersetzt).
      `host` und `port` bleiben in der Datei; Hash und Geheimnis gehen heraus, eine Kopie
      der alten Datei bleibt als `server.yaml.vor-zugang`.
    - Kein Passwort, aber Daten im Hauptbuch: „kein Login“, wie es bis dahin war.
    - Sonst nichts: ein ganz neuer Ordner zeigt den Startbildschirm.
    """
    if z.config.pocket_id or z.store.get_setting("mode") is not None or z.users.list():
        return None      # Pocket ID legt seine Nutzer beim Anmelden an
    spec = yaml.safe_load(auth.PFAD.read_text(encoding="utf-8")) if auth.PFAD.exists() else {}
    spec = spec or {}
    alt = spec.get("passwort_hash")
    if alt:
        z.store.add_user(personenname(), _ALT + str(alt), ROLLEN)
        z.store.set_setting("mode", "local")
        shutil.copy2(auth.PFAD, auth.PFAD.with_name(auth.PFAD.name + ".vor-zugang"))
        spec.pop("passwort_hash", None)
        spec.pop("geheimnis", None)
        auth._schreiben(spec)
        return "passwort"
    if _hat_daten(z.store.path):
        z.set_mode("none", name=personenname())
        return "ohne"
    return None

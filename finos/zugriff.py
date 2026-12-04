"""Die eine Zugriffsfunktion: wer darf was (homeserver/docs/access.md, Punkt 6).

Verweigert ist die Vorgabe: was hier nicht ausdruecklich erlaubt wird, ist verboten.
Rechte addieren sich; es gibt keine Verbote und keine geerbten Rechte.

| Klasse       | erlaubt, wenn die Rolle ...                                      |
|--------------|-------------------------------------------------------------------|
| `offen`      | -- (Telefon-Manifest, Lebenszeichen, Dateien, die Anmeldeseiten)   |
| `angemeldet` | irgendeine Rolle dieser App da ist (eigenes Passwort aendern)      |
| `lesen`      | `user` oder `superuser` da ist: Finanzseiten ansehen               |
| `aendern`    | `user` oder `superuser`: erfassen, zuordnen, Ziele, Notizen        |
| `verwalten`     | `superuser`: Regeln, Konten, Kredite, Einlesen, Anbindung          |
| `betrieb`    | `admin`: Sicherung, Wiederherstellung, Update, Nutzer, Einrichtung |

`admin` gibt kein Recht auf Finanzdaten (und `superuser` keines auf den Betrieb): wer beides
braucht, hat beide Rollen. Ein Datenordner ist ein Haushalt; wer `user` ist, sieht ihn ganz.
Eine Sicht je Person gibt es nicht (Entscheidung vom 02.12.2026).

`klasse()` ordnet jeder Anfrage eine Klasse zu; eine Seite, die hier nicht genannt ist, ist
Finanzseite (`lesen`/`aendern`) und damit auch fuer niemanden ohne Rolle `user` offen.
Alles andere -- Seiten, Schnittstelle -- fragt diese Funktion, nie eine eigene Pruefung.
"""

from __future__ import annotations

import re

from zugang import Identity

#: (Methoden oder None fuer alle, Muster auf den Pfad, Klasse); die erste Zeile, die passt.
_REGELN: tuple[tuple[frozenset[str] | None, re.Pattern[str], str], ...] = tuple(
    (frozenset(m.split()) if m else None, re.compile(p), k) for m, p, k in (
        # Offen: nichts davon enthaelt Daten aus dem Hauptbuch.
        ("", r"/(healthz|manifest\.webmanifest|sw\.js|einrichten|anmeldung|abmelden)", "offen"),
        ("", r"/(statisch|auth|gefuehl)(/.*)?", "offen"),
        # Betrieb: der Server, nicht die Finanzen.
        ("", (r"/api/(update|backup(/ziel)?|wiederherstellen(-datei)?|person|module"
              r"|datenordner|beenden)"), "betrieb"),
        ("GET", r"/einrichtung", "betrieb"),
        ("", r"/zugang/(nutzer(/.*)?|modus)", "betrieb"),
        # Angemeldet: das eigene Passwort.
        ("", r"/zugang(/passwort)?", "angemeldet"),
        # Pflege: was die Regeln, den Aufbau und den Weg der Daten aendert.
        ("POST", r"/api/(einlesen|regeln|vorlagen|reihen|zinssatz|zinssatz-loeschen)(/.*)?",
         "verwalten"),
        ("POST", (r"/api/(category|rule-repoint|konto-neu|konto-stammdaten|kredit-neu"
                  r"|kredit-entfernen|kredit-anschluss|kredit-vorlage|objekt-neu"
                  r"|objekt-entfernen|setting|prognosebasis|bestand-neu|bestand-entfernen"
                  r"|rente-neu|energie/zaehler|energie/entfernen)(/.*)?"), "verwalten"),
        # Alles Uebrige: Lesen ist GET, alles andere erfasst oder aendert.
        ("GET HEAD", r".*", "lesen"),
        (None, r".*", "aendern"),
    ))


def klasse(methode: str, pfad: str) -> str:
    for methoden, muster, wert in _REGELN:
        if (methoden is None or methode.upper() in methoden) and muster.fullmatch(pfad):
            return wert
    return "aendern"          # nicht erreichbar: die letzte Regel passt immer


def darf(identitaet: Identity | None, art: str) -> bool:
    """`art` ist eine Klasse aus der Tabelle oben; alles Unbekannte ist verboten."""
    if art == "offen":
        return True
    if identitaet is None:
        return False
    rollen = identitaet.roles
    if art == "angemeldet":
        return bool(rollen)
    if art in ("lesen", "aendern"):
        return bool(rollen & {"user", "superuser"})
    if art == "verwalten":
        return "superuser" in rollen
    if art == "betrieb":
        return "admin" in rollen
    return False

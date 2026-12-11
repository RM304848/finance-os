# Push-Erinnerung zum Monatsabschluss: die einzige Sendung nach draußen, ohne Finanzdaten

Am 5. eines Monats meldet sich der Server, wenn der Monatsabschluss des Vormonats noch offene
Positionen zeigt. Die Mitteilung geht über den Push-Dienst des Browserherstellers (Apple, Google
oder Mozilla) an die Geräte, die der Haushalt eingeschaltet hat. Sie enthält einen festen Titel
und die Anzahlen fehlender Kontoauszüge und anderer offener Stände, sonst nichts: keinen Betrag, kein Konto, kein Institut, keinen
Namen. Der Haushalt hat das am 11.12.2026 entschieden.

Das ist die einzige Ausnahme von ADR 0002 für Daten, die den Rechner verlassen. ADR 0002 gilt für
alles andere unverändert: Daten verlassen den Rechner nur auf ausdrückliche Wahl des Haushalts.
Die Erinnerung ist eine solche Wahl, und sie wird auf jedem Gerät einzeln getroffen, durch das
Einschalten auf der Seite Einstellungen (Mitteilungen), von Mehr aus erreichbar.

## Considered Options

- **Keine Erinnerung, nur die Seite:** abgelehnt. Die Seite wird am 5. nicht von allein geöffnet,
  und der Abschluss rutscht genau dann weg, wenn er gebraucht wird.
- **E-Mail über einen Versanddienst:** abgelehnt. Sie bräuchte Zugangsdaten zu einem Postfach und
  einen Dienst, der jede Mitteilung im Klartext liest und speichert.
- **Push mit Beträgen oder Konten im Text:** abgelehnt. Dann liegen Finanzdaten beim Dienst des
  Herstellers, und jede Mitteilung wäre eine Auskunft über den Haushalt.

## Consequences

- Der Text ist fest. Veränderlich sind nur zwei Anzahlen: Kontoauszüge und andere offene Stände. Die
  Regel steht in `finos/erinnerung.py`; `tests/test_erinnerung.py` prüft, dass sonst nichts im
  Text steht.
- Web Push verschlüsselt die Nutzlast gegenüber dem Gerät. Der Dienst sieht, dass eine Mitteilung
  zugestellt wurde, ihre Größe und ihren Zeitpunkt, nicht den Text.
- Gesendet wird nur aus `finos/push.py`, und nur die Erinnerung ruft es auf. `tests/test_netz.py`
  hält beides fest: jeder andere Netzweg fällt im Test.
- Die Abos sind dem Nutzer zugeordnet, der sie angelegt hat. Gesendet wird nur an Nutzer, die den
  Monatsabschluss sehen dürfen (Rollen `user` und `superuser`, `finos/zugriff.py`).
- Die Schlüssel des Servers liegen im Datenordner, nicht in `config/`.
- Schalter: `FINOS_ERINNERUNG=0` schaltet die Schleife aus, `FINOS_PUSH_KONTAKT` setzt den
  Kontakt im Schlüssel.
- ADR 0002 bleibt gültig. `CLAUDE.md` verweist hier.

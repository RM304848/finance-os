# 011: Push-Erinnerung zum Monatsabschluss

Status: **umgesetzt** (11.12.2026)

Der Monatsabschluss wird vergessen, weil nichts erinnert. Am 5. meldet sich das Gerät, wenn der
Vormonat noch offene Positionen zeigt. Begründung und Ausnahme zu ADR 0002: `adr/0003`.

## Ziel
Eine Erinnerung, die nur Anzahlen nennt, zuerst fehlende Kontoauszüge, einmal im Monat, auf den Geräten,
die der Haushalt eingeschaltet hat.

## Fertig, wenn
- Am 5. ab 09:00 (Berlin) sendet der Server genau eine Mitteilung je Monat, wenn der Abschluss
  offene Positionen zeigt. Sind keine offen, sendet er nichts. Der Monat ist in beiden Fällen
  verbraucht.
- Der Text nennt nur Anzahlen: Kontoauszüge zuerst, dann andere offene Stände. Kein Betrag, kein Konto, kein Name.
- Nur Nutzer mit Lesezugriff auf den Monatsabschluss bekommen sie.
- Auf der Seite Einstellungen, Abschnitt Mitteilungen, gibt es einen Block mit Status,
  Einschalten, Ausschalten und Testmeldung. Der Monatsabschluss zeigt ihn nicht.
- Ein Abo, das der Dienst als tot meldet, wird gelöscht. Andere Fehler lassen es bestehen.
- Der Server startet auch dann, wenn der Dienst nicht erreichbar ist.

## Ehrlich
- Wer am 5. nicht läuft, bekommt für diesen Monat nichts. Das ist gewollt; nachgeholt wird nicht.
- Die Erinnerung zählt den Abschluss so, wie die Seite ihn am 5. zeigt. Stände, die am 5. noch
  nicht eingetragen sind, zählen als offen.
- Auf dem Telefon geht die Erinnerung nur über eine Adresse mit `https`.

## Umsetzung
- `finos/erinnerung.py`: `tick(con, jetzt)` mit dem Anspruch in `push_erinnerung`, dazu die
  Schleife, die `finos/web/server.py` beim Start mitlaufen lässt.
- `finos/push.py`: die dünne Schicht über `melden` (vendor/): Schlüsseldatei, Kontakt, Texte des
  Blocks, Tabelle `push_abo`. VAPID-Schlüssel, Abos, Senden und der Block kommen aus `melden`.
- `finos/monatsabschluss.py`: `abschluss(conn, heute)` ist der eine Weg zu den Positionen, für die
  Seite und für die Erinnerung.
- `finos/web/routen/push.py`: der Router von `melden` unter `/api/push`: Schlüssel, Abo an und ab,
  Testmeldung.
- Anzeige und Tipp auf die Mitteilung: der Push-Teil des Service Workers aus `melden`
  (`sw_push_text()`); `/sw.js` hängt ihn an (`finos/web/routen/telefon.py`).
- `finos/web/templates/_erinnerung.html`: der Block von `melden` mit den deutschen Texten aus
  `finos/push.py`, eingebunden von `einstellungen.html`; `finos/web/routen/einstellungen.py`: die Seite.

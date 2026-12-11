# 010: Ruhestand-Eingaben und Beiträge, die mit dem Aufhören ruhen

Status: **umgesetzt** (11.12.2026)

Hebt die Aussage in 003 auf, dass beide Annahmen nur in `config/assumptions.yaml` stehen.

## Ziel
Die Krankenversicherung ohne Arbeit und die Entnahmesteuer lassen sich auf /annahmen
eintragen, wie die übrigen Stellschrauben. Und: Wer mit dem Aufhören aufhört zu arbeiten,
zahlt nicht mehr in die Policen ein, die eine Kapitalquelle speisen. Die Police zahlt zum
Rentenbeginn mit dem Stand aus, den sie bis dahin hat. Haengt an 002 bis 004.

## Fertig, wenn
- `ruhestand.krankenversicherung_pa_cents` (Euro je Jahr) und `ruhestand.entnahmesteuer`
  (Prozent) sind Stellschrauben auf /annahmen. Das Feld sagt "je Jahr" bzw. "Prozent".
- Leer heißt nicht gesetzt. Ein leeres Feld wird nie zu 0 gespeichert, und leeren kann man
  beide wieder.
- Die Warnung "Krankenversicherung ohne Arbeit ist nicht enthalten" auf dem frühesten
  Aufhören und die Rentenlücke-Karte auf /ziele verlinken auf die Felder
  (`/annahmen#a-…`).
- Ohne Aufhören ändert sich keine Zahl.
- Mit Aufhören ruhen die Beiträge in eine Police ab dem Monat des Aufhörens, aber nur bei einer
  Quelle mit `art: kapital`. Eine Rente mit festem Betrag zahlt ihre Beiträge weiter, denn das
  Pausieren spart Prämien ohne Kosten und machte das früheste Aufhören zu günstig. Die Beiträge sind keine
  Ausgabe mehr und fließen nicht mehr in die Police. Der Rechenweg nennt den Monat.
- Die Berechnung hängt am Zeitpunkt der Rechnung, nicht an den geladenen Daten. Ein
  `dataclasses.replace(e, aufhoer=…)` aus der Suche nach dem frühesten Aufhören wirkt
  also genauso.
- Hat eine Wegfall-Zeile denselben Beitrag schon ausgesetzt, wird er nicht noch einmal
  abgezogen.
- Nur Verträge, die eine Kapitalquelle über `beitrag` speisen. Keine neuen Kategorieregeln.

## Ehrlich
- Eine Rente mit festem Betrag aus einem Schreiben (Standmitteilung, betriebliche
  Altersvorsorge mit festem Betrag) rechnet das Aufhören nicht neu. Fehlende Beitragsjahre
  kürzen sie nur über `kuerzung_je_fehlendem_jahr` an der Quelle.
- Die Police wird aus ihrem Stand und Satz weitergerechnet. Ihr Betrag ist kein Schreiben.

## Umsetzung
- `finos/assumptions.py`: zwei Schlüssel in `UEBERSCHREIBBAR` und `OPTIONAL`.
- `finos/forecast/jahre.py`: `_beitraege_ruhen(e)` läuft am Anfang von `rechnen`. Es setzt
  das Ende des Beitrags und der Vertragsenden auf den Monat vor dem Aufhören, wenn das
  früher liegt, und nur für Verträge mit einer Kapitalquelle (`art == "kapital"`). Der Rest läuft über die bestehenden Mechanismen (`Beitrag.ende`,
  `_vertragsende_posten`, `pausen`).
- `finos/web/routen/annahmen.py`: Zeilen, Leerwert und Prüfung.
- `finos/web/routen/ziele.py` und `_fruehestes_alter.html`: Verweis am Hinweis.
- `finos/web/templates/ziele.html`: Verweis an der Rentenlücke-Karte.

## Hinweis auf der Seite (aus dem Entwurf entfernt)
Ab dem Aufhören ruhen die Beiträge in Policen, die eine Kapitalquelle speisen: die Police zahlt
zum Rentenbeginn mit dem Stand aus, den sie dann hat. Eine Rente mit festem Betrag aus einem
Schreiben wird durch das Aufhören nicht neu gerechnet; fehlende Beitragsjahre kürzen sie nur
über die Kürzung je fehlendem Jahr an der Quelle.

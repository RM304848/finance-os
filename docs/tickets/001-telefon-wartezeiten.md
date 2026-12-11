# 001: Wartezeiten auf dem Telefon (Planung, Ziele, Hochrechnung)

Status: **offen** (11.12.2026)

## Befund (gemessen auf einer Kopie der Daten)
- `/planung` startet beim Laden von selbst `/planung/was-waere-wenn` fuer die schon
  gesetzten Haken (rund 2,6 s). Wer in der Zeit auf Ziele tippt, wartet gut 4 s statt 0,8 s.
- Beim Tippen auf eine Seite zeigt nichts, dass geladen wird.
- `/hochrechnung` ist rund 3 MB mit 42 000 Elementen.

## Fertig, wenn
1. Beim Laden von `/planung` laeuft keine Was-waere-wenn-Rechnung, solange die Haken dem
   gespeicherten Stand entsprechen; nach einer Aenderung rechnet sie wie bisher.
   Auch nach Zurueck-Navigieren mit geaenderten Haken stimmt die Anzeige.
2. Beim Wechsel der Seite erscheint sofort ein Ladezeichen (auch nach Zurueck-Navigieren
   verschwindet es wieder).
3. `/hochrechnung` liefert die Einzelheiten je Jahr erst beim Aufklappen; die erste Antwort
   ist deutlich kleiner (Ziel: unter 500 KB). Anker wie `#jahr-2030` gehen weiterhin.
   Keine Zahl aendert sich.
4. Tests dafuer, alle Tests gruen.

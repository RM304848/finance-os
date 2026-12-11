# 005: Erfolgsquote durch Simulation

Status: **teilweise umgesetzt** (11.12.2026)

Umgesetzt: der Rechenkern `finos/forecast/simulation.py` (10.000 Pfade, fester Seed, Median
der Rendite) und eine Zeile auf der Seite `/ziele/fruehestes-alter`, nur auf Anfrage: der
Anteil der Pfade, in denen das Geld ab Rentenbeginn bis zur Lebenserwartung reicht, bei 15 %
Schwankung je Jahr, mit dem Kapital am Rentenbeginn und der brutto gerechneten Lücke.
Offen: der Anteil mit gewünschtem Restwert steht nicht auf der Seite.

## Ziel
Neben dem Zielkapital zeigen, wie oft es bis zur Lebenserwartung reicht. Vorher festlegen, ob die Renditeannahme Median oder Mittelwert ist.

## Fertig, wenn
- Mindestens 10000 Pfade, fester Startwert, ohne neue schwere Abhaengigkeit, unter 10 Sekunden.
- Anteil ohne Ruin und Anteil mit gewuenschtem Restwert.

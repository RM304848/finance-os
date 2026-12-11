# 003: Krankenversicherung und Entnahmesteuer in der Rentenluecke

Status: **umgesetzt** (11.12.2026)

Keine Eingabezeile auf /annahmen: beide Annahmen stehen nur in `config/assumptions.yaml`
unter `ruhestand` (`krankenversicherung_pa_cents`, `entnahmesteuer`), bis die Seite sie anbietet.

## Ziel
Zwischen Aufhoeren und Rente kostet die Krankenversicherung selbst, und Entnahmen werden besteuert. Haengt an 002.

## Fertig, wenn
- Beitrag je Jahr als Annahme, eingerechnet ab Aufhoeralter.
- Steuer auf die Entnahme als Annahme (zunaechst pauschal).
- Beides steht im Rechenweg.

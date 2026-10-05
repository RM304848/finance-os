# Schritt Barista: Das Ziel zählt, was nach dem Stichtag noch kommt

Arbeitsplan für die Umsetzung, geschrieben für ein Modell, das ihn Teil für
Teil abarbeitet (Claude Sonnet). Gesamtplan: `docs/Neufassung_plan.md`, dort
als Schritt 4c. Begriffe: `CONTEXT.md`. Setzt Schritt 4b voraus
(`docs/schritt_policen.md`): Die Auszahlung einer Police mit Beitrag und
Beitragsende kommt von dort.

## Ziel in einem Satz

Ein Ziel nach der 4-%-Regel, etwa Barista FIRE, rechnet Kapital, das erst
nach seinem Stichtag ausgezahlt wird (Policen, betriebliche
Altersvorsorge), mit seinem Barwert zum Stichtag als „zugesagt“ an. Gerechnet
wird unter dem Szenario, das zum Ziel gehört, und eine betriebliche
Altersvorsorge bekommt dabei so viel Beitrag, wie die Teilzeit übrig lässt.

## Befund (Opus, 05.10.2026)

- Das Ziel steht als getippter Betrag in `ziele_custom.yaml`, nominal in Euro
  des Stichtags, hergeleitet aus der 4-%-Regel (Ausgaben minus Einkommen im
  Ziel, geteilt durch 4 %). Was nach dem Stichtag ausgezahlt wird, kennt es
  nicht. Policen zählen nur, wenn ihre Bestandsart in der Basis angehakt ist,
  und dann mit vollem Policenwert, ohne Steuer und obwohl das Geld gebunden
  ist.
- `ziele.Progress.covered_cents` („zugesagt“, aus `gedeckt_durch`) ist genau
  die Stelle für Geld, das sicher kommt, aber noch nicht da ist. Heute wird
  es nur getippt.
- Eine Rentenquelle `art: kapital` ohne `konto` zahlt einen festen Betrag
  aus. Eine betriebliche Altersvorsorge, die nur der Arbeitgeber zahlt, hängt
  aber am Gehalt: Bei Teilzeit sinkt der Beitrag und damit die Auszahlung.
  Heute rechnet die Hochrechnung bei jeder Teilzeit mit dem vollen Betrag.

## Entscheidungen (mit dem Haushalt abgestimmt, 05.10.2026)

1. **Das Ziel selbst bleibt getippt** (4-%-Regel, nominal, Euro des
   Stichtags). Dieser Schritt ändert nur, was als „zugesagt“ dagegen steht.
2. **Barwert als zugesagt.** Für jede Rentenquelle `art: kapital`, deren
   Auszahlung nach dem Stichtag liegt:
   `Auszahlung × (1 − abzug_renten) / (1 + Depotsatz) ^ Jahre`, minus den
   Barwert der Beiträge, die der Haushalt nach dem Stichtag noch zahlt (die
   Ausgaben im Ziel enthalten sie nicht). Beiträge des Arbeitgebers zieht
   niemand ab, denn der Haushalt zahlt sie nicht. Jede Quelle ist eine eigene
   Zeile „zugesagt“ mit Herleitung. Getippte `gedeckt_durch` bleiben daneben
   möglich.
3. **Nur, wer es will.** Ein Ziel rechnet so, wenn es `rentenquellen: true`
   trägt. Die Rentenlücke nicht: Sie misst schon gegen die Hochrechnung, in
   der die Auszahlungen stecken.
4. **Das Szenario gehört zum Ziel.** `szenario: <id>` am Ziel: Die Barwerte
   kommen aus einer Hochrechnung, in der dieses Szenario eingeschaltet ist,
   egal ob es auf /planung gerade an ist. Ohne das Feld gilt die Hochrechnung,
   wie sie ist. /ziele nennt das Szenario in der Herleitung. Für Barista ist
   das die Klammer „Teilzeit“ (`szenarien.TEILZEIT_ID`).
5. **Teilzeit steht einmal, in den Annahmen.** Anteil und Start sind
   `teilzeit_anteil` und `teilzeit_ab` auf /annahmen. Eine Teilzeit-Zeile
   ohne eigene Werte nimmt sie schon heute (`_teilzeit_aus_annahmen`). Neu
   ist: Auch jede andere Zeile der Klammer „Teilzeit“ ohne `start` beginnt
   mit `teilzeit_ab`. So fällt etwa ein Policenbeitrag (Wegfall-Zeile) mit
   dem Wechsel weg und wandert mit, wenn sich das Datum ändert. Eine Zeile
   mit eigenem `start` behält ihn. Außerhalb der Klammer bleibt eine Zeile
   ohne `start` ein Fehler beim Lesen, wie heute.
6. **Betriebliche Altersvorsorge als Modell.** Eine Rentenquelle
   `art: kapital` ohne `konto` darf tragen: `stand_cents` und `stand_wert`
   (Wert laut Mitteilung mit Datum), `beitrag_ag_cents` (Beitrag des
   Arbeitgebers je Jahr, nominal fest) und `cents` (die Hochrechnung der
   Mitteilung zu `ab`). Daraus ergibt sich **ein** Satz: der, mit dem Stand
   plus Beitrag genau `cents` zu `ab` erreichen. Er wird einmal gerechnet,
   steht in der Herleitung, und der Haushalt tippt keinen Zinssatz.
   - Ohne Teilzeit zahlt die Quelle damit genau `cents` aus. Für einen
     Haushalt ohne Teilzeit ist der Schritt gleich.
   - Mit Teilzeit wird der Beitrag ab ihrem Start mit ihrem `anteil`
     multipliziert (`_sz.teilzeit_im_monat`, dieselbe Quelle wie das Gehalt).
     Mit dem Gehalt (`rente_ab`) endet er ganz.
   - Sie bleibt eine Rentenquelle, keine Position: kein Teil des liquiden
     Vermögens, kein Notfallwert, kein Abzug von der Sparrate.
   - Ohne die neuen Felder bleibt alles wie heute: fester Betrag.
   - `cents` ist der Wert, mit dem der Haushalt rechnen will. Er darf
     bewusst unter der Hochrechnung der Mitteilung liegen. Die Zahl der
     Mitteilung steht dann als `pruefwert: {cents, zum}` daneben, wie bei
     den Policen. /renten zeigt beide Sätze (eigener und der der Mitteilung).
   - Die Felder stehen beim Haushalt schon in `renten_custom.yaml` unter
     `neu:`. Die heutige App ignoriert sie, und ihre Namen sind damit
     festgelegt.
7. **Liquidität sichtbar machen, nicht verbieten.** Die Herleitung des Ziels
   nennt den tiefsten Stand des freien Kapitals zwischen Stichtag und letzter
   Auszahlung in der Hochrechnung des Szenarios, mit Jahr. Liegt er unter dem
   Notgroschen, steht dort ein Hinweis. Der Barwert unterstellt, dass das
   Depot die Zeit bis zur Auszahlung allein trägt, und genau das zeigt die
   Zeile.
8. **Werte des Haushalts gehören nach `config/`**, nie in Code, Tests oder
   diesen Plan. Die Zahlen des Haushalts stehen in `notizen/policen.md` im
   echten Datenordner, Abschnitte „Barista FIRE“ und „Betriebliche AV“.

## Offen (nicht in diesem Schritt)

- Laufende Renten (gesetzliche Rente) als Barwert gegen das Ziel. Sie wären
  der größte Posten, aber die 4-%-Regel endet nicht. Gehört zur Frage, ob das
  Ziel als Brücke bis zur Rente gerechnet wird statt mit der 4-%-Regel.
- Die gesetzliche Rente bei Teilzeit (heute fest laut Renteninformation).

## Was „gleich“ und was „gewollt“ heißt

Wie in `docs/schritt4_reihe_takt.md`. Vor jedem Befehl gilt:

```bash
export FINCTL_DATEN="$HOME/Library/Application Support/Finance OS Entwicklung"
```

**Vorher, als eigener Schritt mit neu geschriebener Referenz:** Die
Entwicklungskopie bekommt die betriebliche Altersvorsorge, die es im echten
Datenordner schon gibt (`renten_custom.yaml`, `neu:`), dazu die Klammer
„Teilzeit“ aus `szenarien.yaml` und `teilzeit_anteil`/`teilzeit_ab` aus
`settings_custom.yaml`. Das ist eine Datenänderung, keine
Codeänderung. Sie darf nicht in B.1 bis B.3 mitlaufen.

Der Musterhaushalt bekommt eine betriebliche Altersvorsorge mit erfundenen,
runden Werten, eine Teilzeit-Zeile in einem eigenen Szenario und ein Ziel
mit `rentenquellen: true` und `szenario:`.

## Die Teilschritte

### B.1 Betriebliche Altersvorsorge als Modell (gleich)

Entscheidungen 5 und 6.

- Zeilen der Klammer „Teilzeit“ ohne `start` beginnen mit `teilzeit_ab`
  (Entscheidung 5). Test: Eine Wegfall-Zeile ohne `start` in der Klammer
  beginnt mit den Annahmen, und eine außerhalb ist ein Fehler.
- `renten.Quelle` liest `stand_cents`, `stand_wert`, `beitrag_ag_cents`.
  Eine Funktion rechnet daraus den Satz (Bisektion genügt) und die Auszahlung
  zu `ab` bei gegebenem Teilzeitverlauf. Rein, ohne Ledger.
- `_rentenposten` nimmt bei einer solchen Quelle die gerechnete Auszahlung
  statt `cents`.
- Tests: Ohne Teilzeit ist die Auszahlung `cents` (auf den Cent). Mit 50 %
  ab der Hälfte der Zeit sinkt sie um den Endwert der halben Beiträge der
  zweiten Hälfte. Mit Teilzeit 0 % zahlt der Arbeitgeber danach nichts. Ohne
  die neuen Felder bleibt `cents`.

**Fertig wenn:** gleich. Die Teilzeit der Entwicklungskopie ist
ausgeschaltet.

### B.2 Barwerte als zugesagt (gewollt)

Entscheidungen 2, 3, 4 und 7.

- `ziele` bekommt die Barwerte je Quelle als eigene Zugesagt-Zeilen.
  `covered_cents` ist ihre Summe plus `gedeckt_durch`.
- Die Hochrechnung für ein Ziel mit `szenario:` läuft einmal je Aufruf mit
  diesem Szenario eingeschaltet. Bei mehreren solchen Zielen mit demselben
  Szenario nur einmal.
- Tiefster Stand des freien Kapitals (Entscheidung 7).
- **Die Fortschrittszeile misst gegen die Basis des Ziels** (Fund vom
  05.10.2026). `auswertung._fortschritt_zeile` nimmt für „hochgerechnet“
  `Year.frei_cents`, und darin steckt die Anlageklasse Policen, auch wenn
  die Basis des Ziels Rentenversicherungen ausschließt. /ziele rechnet
  dagegen nur die Anlageklassen der Basis hoch (`toepfe_fuer_basis`). Auf
  der Entwicklungskopie liegt die Zeile dadurch rund 20 Prozentpunkte über
  /ziele. Ab hier zählten die Policen sonst doppelt: im Bestand und als
  zugesagt. Die Zeile nimmt dieselbe Rechnung wie /ziele. Allgemein gilt:
  Eine Quelle, deren `konto` in der Basis des Ziels liegt, zählt dort und
  nicht noch einmal als zugesagt.
- Tests mit erfundenen Zahlen: Barwert einer Auszahlung in n Jahren, minus
  die Beiträge danach. Eine Auszahlung vor dem Stichtag zählt nicht. Ein Ziel
  ohne `rentenquellen` bleibt gleich. Mit `szenario:` ändert sich der Barwert
  einer betrieblichen Altersvorsorge mit der Teilzeit, und der einer Police
  mit einer Wegfall-Zeile über ihren Beitrag.
- **Erwartet** (Entwicklungskopie): Nur das Ziel mit `rentenquellen: true`
  ändert sich. Sein „zugesagt“ liegt nahe der Summe in `notizen/policen.md`,
  und der monatlich nötige Betrag sinkt entsprechend.

**Seiten mit Unterschieden:** `/ziele`, die Fortschrittszeile im
Monatsabschluss und die Auswertung, soweit sie den Fortschritt des Ziels
zeigt. Keine in Hochrechnung, Hauptbuch, Konten oder Kontoprognose.

### B.3 Zeigen (gleich in den Zahlen)

Vorher `docs/design_conventions.yaml` lesen.

- `/ziele`: je Zugesagt-Zeile Quelle, Auszahlung, Datum, Barwert, und am
  Ziel der tiefste Stand mit Jahr.
- `/renten`: bei einer betrieblichen Altersvorsorge mit Modell Stand,
  Beitrag, gerechneter Satz und die Auszahlung mit und ohne die Teilzeit des
  Ziel-Szenarios.
- `/ziele` kann `rentenquellen` und `szenario` am Ziel setzen. Gespeichert
  wird über `finctl/dateien.py`.
- Browsertests: `.venv/bin/python -m pytest -m browser -n 0`.

**Fertig wenn:** `pruefen --nur-zahlen` ist grün. Der Bericht legt die
Textunterschiede bei.

## Gefundene Abweichungen

(Hier trägt jede Sitzung ein, was nicht in den Plan passt.)

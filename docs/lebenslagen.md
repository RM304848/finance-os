# Lebenslagen: Finance OS für Haushalte, die nicht wie der Entwickler leben

Stand: 05.12.2026. Gemessen, Schritte 1 und 2 des Vorschlags gebaut.

## Frage

Persönliche Namen stehen nicht mehr im Code (`tests/test_namen.py` steht auf
null). Das reicht nicht: Die App ist um **eine** Lebenslage gebaut, mit
Gehalt, vermieteter Wohnung, Teilzeitplan, FIRE-Ziel und Privatversicherung.
Wer anders lebt, sieht keine fremden Namen. Er sieht aber fremde Begriffe,
und seine eigenen Buchungen bleiben offen.

## Messung

`tests/haushalte/` hat drei erfundene Haushalte, die bewusst wenig mit dem
Musterhaushalt gemein haben:

| Haushalt | Lage | Konten |
|---|---|---|
| `familie` | zwei Gehälter, zwei Kinder (Kita, Hort), Hund, selbst bewohntes Haus mit Baufinanzierung, geleastes Auto | Giro, Tagesgeld |
| `alleinerziehend` | Teilzeitgehalt, ein Kind, Miete, Unterhalt mit Lücken, Wohngeld, Ratenkauf, Dispo | nur Giro |
| `rentner` | zwei gesetzliche Renten, Betriebsrente, abbezahlte Wohnung mit Hausgeld, viel Bargeld, Spenden, Enkel | Giro, Tagesgeld |

Jeder bekommt nur, was jemand ohne Überblick nach der Einrichtung hat:
`finos init`, Konten über `konten.anlegen` und zwei Jahre Auszüge. Es gibt
keine eigene Regel, keinen Kredit, kein Objekt und keinen Plan.

```bash
.venv/bin/python tests/haushalte/messen.py
```

### Ergebnis 1: Gut die Hälfte blieb offen

| Haushalt | offen vorher | offen mit neuer Taxonomie und Startregeln |
|---|---|---|
| familie | 53 % | 14 % |
| alleinerziehend | 56 % | 16 % |
| rentner | 53 % | 10 % |

Was jetzt noch offen ist, sind vor allem erfundene Namen, die keine Regel
kennen kann (Mobilfunkanbieter, Bekleidung, Tanzschule), Überweisungen an
Personen und die Rate der Baufinanzierung, die zum Kredit gehört. Dazu kommen
die Umbuchungen zwischen eigenen Konten beim Rentnerhaushalt (siehe unten).

Es bleiben vor allem die **festen, wiederkehrenden** Posten offen, also genau
die, aus denen ein Überblick besteht. Supermarkt, Drogerie, Bargeld, Tanken
und Streaming ordnen die Startregeln schon zu.

Teils liegt das an erfundenen Händlernamen, die keine Startregel kennen kann.
Das ist kein Befund. Ein echter Befund ist alles, wofür es **keine Kategorie**
gibt oder wofür der Absender in ganz Deutschland gleich heißt:

| Fehlt | Absender oder Text, überall gleich | Wer |
|---|---|---|
| Kategorie **Rente** (gesetzlich, Betriebsrente) | Deutsche Rentenversicherung, „Rente“, „Betriebsrente“ | rentner |
| Kategorie **Kindergeld** | Familienkasse | familie, alleinerziehend |
| Kategorie **Unterhalt** (Eingang) | „Unterhalt“ | alleinerziehend |
| Kategorie **Wohngeld / Sozialleistung** | „Wohngeld“, „Kinderzuschlag“ | alleinerziehend |
| Bereich **Kinder**: Kita, Hort, Schule, Vereine, Kleidung | „Elternbeitrag“, „Hortgebühr“, „Klassenfahrt“ | familie, alleinerziehend |
| **Haustier** nur als ein Blatt unter „Familie & Partnerschaft“ | „Hundesteuer“, „Tierhalterhaftpflicht“, Tierarzt | familie |
| **Eigenheim** ohne Vermietung: Wohngebäude, Abfall, Grundsteuer, Hausgeld | „Wohngebäudeversicherung“, „Abfallgebühren“, „Hausgeld“ | familie, rentner |
| **Energie**: keine Startregel für Abschläge | „Abschlag Strom“, „Abschlag Gas“ | alle |
| **Dispozinsen** | „Sollzinsen“, „Dispositionskredit“ | alleinerziehend |
| **Ratenkauf** | Klarna, „Ratenkauf“ | alleinerziehend |
| **Leasing** hat eine Kategorie, aber keine Startregel | „Leasingrate“ | familie |
| Zweites Gehalt mit „Entgelt“ im Text: **bleibt offen**, das Wort steckt auch in Gebühren | „Entgelt“ | familie |
| **Umbuchung zwischen eigenen Konten** bei Banken ohne Gegen-IBAN im Export (ING-Format): **offen**, braucht eine Erkennung im Import, keine Regel | Name des Inhabers | rentner |
| Sterbegeld, Hörgerät, Physiotherapie | „Sterbekasse“, „Hörgeräte“, „Physiotherapie“ | rentner |

### Ergebnis 2: Alle Seiten laufen, aber sie reden vom Entwickler

Alle Seiten antworten mit 200, mit der Basis allein und mit allen Modulen.
Bei allen drei Haushalten tauchen dieselben fremden Begriffe auf, weil sie aus
dem Code kommen und nicht aus den Daten:

- **Monatsabschluss:** „davon Gehalt“ auf der Einnahmenkachel. Das ist bei
  Rentnern immer null, bei der Alleinerziehenden nur ein Teil des Einkommens.
  „Objektkosten“ steht da, auch wenn es kein Objekt gibt.
- **Kategorien und Regeln** (Basis): „Mieteinnahme“, „Fixkosten Partner“,
  dreizehnmal „Partner“, elfmal „Kredit“. Das kommt aus der mitgelieferten
  Taxonomie, die der Haushalt am ersten Tag sieht.
- **Einrichtung:** „Privatversichert“, „Anschlussfinanzierung“, „Rentenlücke“
  und „Depot“ schon in der Begrüßung.
- **Planung, Annahmen** (mit Prognose): Die Klammer „Teilzeit“ ist immer da,
  ebenso die Annahmen zu Teilzeit und PKV.
- **Hochrechnung:** über sechzigmal „Gehalt“ und „Depot“, auch bei Rentnern.
- **Steuer:** „Anlage V“ ohne vermietetes Objekt.

## Vorschlag

Schritte 1 und 2 sind gebaut. Die neuen Regeln und ihre Fallen hält
`test_lines_of_other_households_land_where_expected` in
`tests/test_grundschicht.py` fest: Rente vor Gehalt (Banken buchen Renten als
„Gehalt/Rente“), Kinderzuschlag vor Kindergeld (beide von der Familienkasse),
Wohngeld nur als Eingang und drei Haftpflichten in drei Kategorien.

Beides wirkt nur, wo die Grundschicht eingeschaltet ist und die Kategorie im
eigenen Baum steht, also in neuen Einrichtungen. Eine bestehende Einrichtung
behält ihren Baum, und eine allgemeine Regel auf eine Kategorie, die dort
fehlt, wird ausgelassen.

1. **Taxonomie ergänzen** (Startdatei, betrifft nur neue Einrichtungen):
   Einkommen um Rente, Kindergeld, Unterhalt und Sozialleistungen erweitern;
   Bereiche Kinder und Haustier anlegen; „Wohnen“ um Wohngebäude, Abfall,
   Hausgeld und Grundsteuer ergänzen; Dispozinsen und Ratenkauf aufnehmen.
   „Fixkosten Partner“ und „Mieteinnahme“ kommen nur mit ihrer Lebenslage.
2. **Startregeln** für alles mit bundesweit gleichem Absender oder Text
   (Tabelle oben). Wird gemessen: Der Anteil offener Buchungen muss sinken.
3. **Lebenslagen in der Einrichtung:** Haken für Kinder, Haustier, Eigenheim
   (selbst bewohnt, vermietet), Auto (gekauft, finanziert, geleast), Rente,
   Teilzeit, FIRE. Jeder Haken bringt Kategorien, Regeln, Module, Fristen
   und Planposten mit. Die Klammer „Teilzeit“ und die FIRE-Übersicht werden
   so zu einer Lebenslage unter anderen.
4. **Texte nach Einkommensart:** „davon Gehalt“ wird zu „davon Erwerbseinkommen“
   oder „davon Rente“, je nachdem, was den Haushalt trägt. Die Begrüßung
   nennt erst den Rückblick und die Prognose erst, wenn sie eingeschaltet ist.
5. **Messen statt glauben:** `messen.py` wird ein Test in der Art von
   `ZU_VERZWEIGT`. Je Haushalt eine Obergrenze für offene Buchungen und eine
   Liste fremder Begriffe je Seite, beides darf nur kleiner werden.

## Offen

- Ob /immobilien, /kredite und /steuer mit einem **selbst bewohnten** Haus
  ohne Mieteinnahme sauber rechnen, ist nicht gemessen. Die Haushalte haben
  noch kein Objekt und keinen Kredit.
- Leasing als Vertrag mit Enddatum und Planposten „Anschlussauto“ ist noch
  nicht entworfen.

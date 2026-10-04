# Schritt 2: Eine Fortschreibung für beide Vorschauen

Arbeitsplan für die Umsetzung, geschrieben für ein Modell, das ihn Teil für
Teil abarbeitet (Claude Sonnet). Gesamtplan: `docs/Neufassung_plan.md`.
Begriffe: `CONTEXT.md`. Stand des Codes beim Schreiben: nach Schritt 1
(`08b2054`).

## Ziel in einem Satz

Kontoprognose und Hochrechnung bekommen ihre fortgeschriebenen Posten aus
einer gemeinsamen Messung und gemeinsamen Verfahren. Jede Vorschau wählt nur
noch Fenster, Verfahren und Ausschlüsse. Keine einzige Zahl und kein Text auf
einer Seite ändert sich.

## Was „gleich“ hier heißt

Jeder Teilschritt ist **gleich**. Nach jedem Teilschritt gilt:

```bash
export FINCTL_DATEN="$HOME/Library/Application Support/Finance OS Entwicklung"
.venv/bin/python -m pytest -q
FINCTL_TESTDATEN=muster .venv/bin/python -m pytest -q
.venv/bin/python tests/referenz.py pruefen
```

Alle drei grün, und zwar `pruefen` **ohne** `--nur-zahlen`: Die Rechenwege
stehen als Text auf den Seiten („Schnitt … über 6 vollständige Monate …“).
Auch ein geändertes Wort darin ist ein Fehler.

## Regeln für jede Sitzung

1. **Ein Teilschritt pro Sitzung.** Lies vorher `CLAUDE.md`, `CONTEXT.md`
   und diesen Plan. Mach nichts aus späteren Teilschritten.
2. **Die Referenz wird in Schritt 2 nie neu geschrieben**, auch nicht „nur
   kurz“. Ausnahme ist allein Teilschritt 2.0, der eine neue Ebene anlegt.
   Zeigt `pruefen` einen Unterschied, ist der Code falsch, nicht die
   Referenz.
3. **Unterschiede zwischen den Vorschauen werden benannt, nicht
   angeglichen.** Wer eine Abweichung findet, die „offensichtlich ein Fehler“
   ist, trägt sie in die Liste am Ende dieses Plans ein und lässt sie stehen.
   Angleichen ist eine gewollte Änderung und gehört in einen späteren Schritt.
4. **Abbruch statt Raten:** Bleibt `pruefen` nach zwei Erklärungsversuchen
   rot, hör auf. Committe nichts. Schreib in die Antwort, welche Datei und
   welche Zahl abweicht und was du vermutest.
5. **Lint-Sperren:** Keine neue Funktion über Verzweigungsgrad 10, nichts
   Neues in `ZU_VERZWEIGT` (`tests/test_lint.py`). Wird eine gelistete
   Funktion kleiner, Eintrag senken oder streichen; der Test verlangt das.
6. **Kommentare erklären das Warum, mit erfundenen runden Zahlen.** Keine
   Beträge, Konten oder Anbieter aus den Daten (`tests/test_leck.py`).
7. **Commit** nur mit den Dateien des Teilschritts (`git add <pfade>`, nie
   `-a`). In diesem Checkout arbeiten andere Sitzungen mit.

## Bestand: die zwei Herleitungen heute

**Kontoprognose** (je Konto, `finctl/forecast/konten.py`):
`abgeleitete_posten` stellt Fenster und Ausschlüsse zusammen und ruft
`engine.derive_recurring`. Das fragt Monatssummen je Kategorie ab und wählt je
Kategorie einen von vier Wegen (`_posten_fuer_kategorie`): Schnitt,
Jahresposten mit Takt, Median, verrutschter Buchungstag. Heraus kommen
`RecurringItem`s, der Rechenweg als Dict in `herkunft`.

**Hochrechnung** (Haushalt, `finctl/forecast/jahre.py`):
`_base_kategorien` ruft `abgleich.measure_kategorien`. Das ordnet jeden Teil
per `CASE` dem ersten passenden Block zu und summiert je Block und Kategorie
über das Haushaltsfenster (`abgleich.fenster`, zwölf Monate). Daraus wird
`round(summe / monate * 12)` je Kategorie, das `project` mit Inflation
fortschreibt. Der Rechenweg sind `herkunft.Posten`.

**Daneben**, und alle müssen nach Schritt 2 aus derselben Quelle lesen:

| Wer | Liest heute |
|---|---|
| `prognosebasis.vergleich` (`/annahmen`) | beide Seiten getrennt, um ihren Unterschied zu zeigen |
| `treffer` | `abgleich.measure` und `abgeleitete_posten(stichtag=…)` |
| `ohne_objekt` | `abgleich.measure_kategorien` |
| `abgleich.build` und `planned` | `abgleich.measure` |
| `konten.wegfall_posten` | `abgeleitete_posten` zweimal, mit und ohne Reihe |

**Bleibt in Schritt 2 außen vor**, weil es keine Fortschreibung ist: Gehalt
(Median beziehungsweise Untergrenze), Kredite (Tilgungspläne), Objekte
(Annahme), Planzeilen (`szenarien.messung`), Rentenquellen.

## Die Unterschiede, die erhalten bleiben müssen

Das ist die wichtigste Liste dieses Plans. Jeder Punkt wird zu einem
benannten Parameter, keiner wird angeglichen.

1. **Fenster.** Kontoprognose: je Konto, endet mit dem letzten vom Auszug
   dieses Kontos ganz gedeckten Monat (`_erster_offener_monat`), variable
   Kosten über `window_months`, Fixkosten über `window_months_fixkosten`,
   gezählt ab dem ersten Auszug des Kontos (`_fenstermonate`). Hochrechnung:
   ein Fenster für alle Konten, endet mit dem letzten Monat, den **alle**
   Konten decken (`letzter_vollstaendiger_monat`), zwölf Monate, beginnt
   frühestens mit dem ersten vollen Monat.
2. **Umbuchungen.** Kontoprognose: Kategorie muss gesetzt sein, und
   `kind <> 'transfer'`, außer auf durchlaufenden Konten oder bei Teilen mit
   `transfer_account_id` auf ein durchlaufendes Konto. Hochrechnung:
   `mgmt_category_id NOT LIKE 'transfer/%'`, Teile ohne Kategorie zählen
   unter `''`. Das sind zwei verschiedene Regeln; eine Kategorie mit Art
   „transfer“ außerhalb von `transfer/` fällt nur bei einer heraus.
3. **Kredite.** Kontoprognose schließt die Kinder von `kredit` aus. Die
   Hochrechnung misst sie in den Block `kredit`, nimmt den Block aber nicht
   aus der Basis (`FROM_BASE`).
4. **Verträge.** Kontoprognose nimmt erklärte Verträge aus der Messung
   (`abos.ausschluesse`: Hashes oder Kategorie, Gegenpartei, Betrag) und
   bucht sie nach Vertrag. Die Hochrechnung lässt sie in der Basis und zieht
   erst bei Kündigung ab (`_vertragsenden`).
5. **Einmaliges.** Hochrechnung schließt die Hashes einmaliger Planzeilen aus
   (`szenarien.einmalig_zugeordnet`). Die Kontoprognose nicht.
6. **Abwahl auf `/annahmen`.** Kontoprognose: Kategorie fällt ganz heraus.
   Hochrechnung: nur in den Blöcken aus `FROM_BASE`.
7. **Kontenmenge.** Kontoprognose: aktive geparste Konten. Hochrechnung: jede
   Buchung im Hauptbuch.
8. **Rundung.** Hochrechnung rundet **je Kategorie auf Haushaltsebene**:
   erst über alle Konten summieren, dann `round(c / monate * 12)`. Wer je
   Konto rundet und dann addiert, bekommt Centabweichungen. Schnitt:
   `round(sum / fenster_monate)`. Median: das obere mittlere Element,
   `sortiert[len // 2]`, nicht `statistics.median`. Jahresposten: Median der
   Blocksummen nach derselben Regel; Takt auf 2, 3, 4, 6 oder 12, bei
   Gleichstand der kürzere.
9. **Steigerung.** Kontoprognose: `escalation_pa` je Posten ab dem
   gemessenen Monat. Hochrechnung: Inflation von der Mitte des Fensters zur
   Mitte des Jahres. Das ist Sache der Vorschau, nicht der Fortschreibung.
10. **Groß- und Kleinschreibung.** `counterparty_norm LIKE ?` in SQLite ist
    für ASCII unabhängig von Groß- und Kleinschreibung. Wer Filter nach
    Python verlegt, muss das nachbauen. Besser: Filter bleiben in SQL.
11. **Stichtag.** `treffer` rechnet mit `stichtag`/`until` so, als wäre heute
    ein früherer Monatserster. Jede neue Funktion braucht das Ende des
    Fensters als Eingabe, nie `date.today()`.

## Die Teilschritte

### 2.0 Ableitungsreferenz (Sicherheitsnetz)

**Warum:** Die Seiten zeigen nicht jede Zwischenzahl. Ein Posten, der sich
verschiebt, aber in einer Summe aufgeht, fällt auf keiner Seite auf.

**Was:** `tests/referenz.py` bekommt eine dritte Ebene `ableitung/` neben
`hauptbuch/` und `seiten/`, als JSON, sortiert, ohne Zeitstempel:
- je aktivem geparsten Konto die Ergebnisse von `abgeleitete_posten`:
  Kategorie, Betrag, `every_months`, `starts`, `ends`, `escalation_pa`,
  Herkunft (Quelle und Herleitungstext);
- je Konto `account_forecast` mit Horizont 12 und 60: Monat, Endstand,
  Tiefpunkt;
- `jahre._base_kategorien` mit und ohne `auch_abgewaehlte`;
- die Jahre von `jahre.project`, aufgerufen wie in
  `finctl/web/routen/annahmen.py` (`_jahresrechnung`): je Jahr die Blöcke und
  je Block die Posten (Bezeichnung, Cent, Quelle);
- `abgleich.build(conn, abgleich.planned(conn))`,
  `prognosebasis.vergleich(conn)`, `treffer.pruefen(conn)`.

`pruefen` vergleicht die Ebene streng; `--nur-zahlen` lässt sie unberührt.

**Ablauf:** Code committen. Dann einmal
`tests/referenz.py schreiben` mit `FINCTL_DATEN` auf der
Entwicklungskopie. Das legt nur die neue Ebene an, weil sich sonst nichts
geändert hat; danach `pruefen` grün. Die Referenz liegt im Datenordner, nie
im Repository.

**Fertig wenn:** `pruefen` grün; ein absichtlich geänderter Schnitt (lokal
ausprobieren, nicht committen) lässt `ableitung/` rot werden.

### 2.1 Eine Messung

**Was:** Neues Modul `finctl/forecast/messung.py`. Es baut die eine Abfrage
„Monatssummen je Konto, Kategorie, Block und Monat“ über einem Fenster, mit
einem `Ausschluss` als Eingabe. Der `Ausschluss` ist eine Dataclass mit
benannten Feldern für jeden Punkt der Liste oben: Umbuchungsregel (`"art"`
oder `"praefix"`), durchlaufende Konten, Kategorien raus, Hashes raus,
Vertragsregeln (`abos.ausschluesse`), Kontenmenge, Ende (`bis`).

- Die SQL-Bausteine wandern aus `engine._ausschluss`,
  `engine.derive_recurring` und `abgleich._case_expression` hierher, als
  Text unverändert.
- `derive_recurring`, `abgleich.measure`, `abgleich.measure_kategorien` und
  `prognosebasis._monate` rufen die Messung, statt selbst abzufragen.
- Die Blockzuordnung (`abgleich.bloecke`) bleibt, wo sie ist; die Messung
  benutzt sie.

**Falle:** Die Kontoprognose fragt ab `min(since, since_fixkosten)` ab und
wirft variable Kategorien vor `since` erst in Python weg
(`_nach_kategorie`). Diese Reihenfolge erhalten oder exakt nachbauen.

**Fertig wenn:** In `finctl/` steht `FROM splits` für diese Messungen nur
noch in `messung.py`. `pruefen` grün.

### 2.2 Verfahren als reine Funktionen

**Was:** Neues Modul `finctl/forecast/verfahren.py`. Hierher wandern aus
`engine.py` die Wege von Monatswerten zu einem Posten: `_schnittposten`,
`_medianposten`, `_jahresposten` mit `_bloecke` und `_takt`,
`_verrutschter_buchungstag`, `_langes_fenster`. Dazu kommt das
Hochrechnungsverfahren „Summe aufs Jahr“ (`round(c / monate * 12)`).

- Eingabe ist eine Monatsreihe (`list[tuple[str, int]]`) und die
  Fenstergröße, nie eine Datenbankverbindung.
- Die Wahl des Wegs (`_posten_fuer_kategorie`) wird eine Tabelle je Vorschau:
  welche Art Kategorie (Fixkosten, variabel, Einnahme) welches Verfahren mit
  welchem Fenster bekommt. Für die Kontoprognose ergibt die Tabelle genau die
  heutige Verzweigung, für die Hochrechnung „Summe“ für alles.
- Die Namen der Verfahren folgen `CONTEXT.md`: `median`, `schnitt`, und
  Platz für `juengst` aus Schritt 3, das hier **nicht** gebaut wird.

**Prüfung zusätzlich:** Unit-Tests je Verfahren mit erfundenen Reihen,
darunter die Randfälle: gerade Anzahl Monate beim Median, Monate ohne
Buchung beim Schnitt, zwei benachbarte Raten als ein Jahresposten,
Gleichstand beim Takt.

**Fertig wenn:** `engine.py` enthält keine Ableitungswege mehr, nur noch
`derive_recurring` als dünnen Aufruf und `project`. `pruefen` grün.

### 2.3 Ein Rechenweg-Typ

**Was:** `RecurringItem.herkunft` (ein Dict mit `quelle`, `herleitung`,
`verweis`) wird ein `herkunft.Posten` wie in der Hochrechnung, oder eine
Liste davon. Vorlagen und Aufrufer, die `herkunft["…"]` lesen, lesen die
Felder.

**Fallen:**
- Der Text der Herleitung steht auf den Seiten. Er muss Zeichen für Zeichen
  gleich bleiben.
- Das Dict entsteht nicht nur in `derive_recurring`, sondern an rund zehn
  Stellen in `konten.py` (Budgets, Verträge, Auffüllen, Planzeilen) und an
  `OneOff`. Alle umstellen oder keine.
- Jinja liest `h.quelle` aus einem Dict und aus einer Dataclass gleich,
  Python nicht: `ohne_objekt.py` benutzt `herkunft.get(...)`.
- Schnittstellen unter `/api/…` geben die Herkunft als JSON aus, und ihre
  Antworten stehen in der Referenz. Was dort ankommt, muss genau die heutigen
  Schlüssel haben, keinen mehr. Eine Methode am Posten, die das heutige Dict
  liefert, ist der sichere Weg.

Erst alle Stellen finden (`grep -rn "herkunft" finctl`), dann umstellen.

**Fertig wenn:** Es gibt einen Rechenweg-Typ. `pruefen` grün, auch die
Textebene.

### 2.4 Die Fortschreibung als Ergebnis

**Was:** In `finctl/forecast/fortschreibung.py` eine Funktion, die für eine
Vorschau die Posten liefert: je Konto und Kategorie Betrag, Takt, Start,
Ende, Verfahren, Fenster und Rechenweg. Sie ruft Messung und Verfahren. Die
Konfiguration der Vorschau (Fenster, Verfahrenstabelle, Ausschluss) ist ein
Wert, der hineingeht, kein Wissen, das darin steht.

`konten.abgeleitete_posten` wird zum Aufruf dieser Funktion mit der
Konfiguration „Kontoprognose“, aus `forecast.yaml` gelesen wie heute.

**Fertig wenn:** `abgeleitete_posten` ist höchstens ein Dutzend Zeilen und
liefert dieselben Posten. `pruefen` grün, Ableitungsebene eingeschlossen.

### 2.5 Die Hochrechnung liest dieselbe Fortschreibung

**Was:** `jahre._base_kategorien` ruft die Fortschreibung mit der
Konfiguration „Hochrechnung“: Haushaltsfenster, Verfahren „Summe aufs Jahr“,
Ausschluss nach den Punkten 2, 5, 6 und 7 der Liste oben. Die Fortschreibung
liefert je Konto; `_base_kategorien` summiert über die Konten und rundet
**danach** (Punkt 8).

**Fertig wenn:** `jahre.py` fragt das Hauptbuch für die Basis nicht mehr
selbst ab. `pruefen` grün.

### 2.6 Die Nebenrechnungen umstellen

**Was:** `prognosebasis.vergleich`, `treffer`, `ohne_objekt`,
`abgleich.build` und `planned`, `konten.wegfall_posten` lesen aus der
Fortschreibung beziehungsweise der Messung. Ein Teilschritt je Datei ist
erlaubt, wenn eine Sitzung sonst zu groß wird.

`prognosebasis.vergleich` zeigt weiter beide Spalten. Der Unterschied ist
jetzt aber kein Vergleich zweier Rechnungen mehr, sondern zweier
Konfigurationen derselben Rechnung. Der Text der Seite bleibt in Schritt 2
gleich; eine neue Erklärung gehört zu Schritt 6.

**Fertig wenn:** Keine Datei außer `messung.py` misst selbst. `pruefen` grün.

### 2.7 Aufräumen

**Was:** Tote Funktionen und Aliase löschen. Einträge in `ZU_VERZWEIGT`
senken oder streichen, wo die Funktionen kleiner geworden sind. Die Liste
„Gefundene Abweichungen“ unten durchsehen und jeden Eintrag mit einem Satz
begründen. Sie ist die Eingabe für die gewollten Schritte 3 und 4.

**Fertig wenn:** Beide Läufe der Suite und `pruefen` grün, `ruff` ohne Fund.

## Wo ein stärkeres Modell sich lohnt

- **Vor 2.1:** den `Ausschluss` und die Signatur der Messung einmal mit Opus
  festlegen. Daran hängen alle weiteren Teilschritte.
- **Nach 2.5:** `/code-review` über die Teilschritte 2.1 bis 2.5.

Alles andere ist Abarbeiten gegen die Referenz.

## Auftrag für eine Sitzung (Vorlage)

> Setze Teilschritt 2.N aus `docs/schritt2_fortschreibung.md` um. Lies
> vorher `CLAUDE.md`, `CONTEXT.md` und den ganzen Plan. Arbeite mit
> `FINCTL_DATEN` auf der Entwicklungskopie. Fertig ist der Teilschritt, wenn
> beide Läufe der Suite und `tests/referenz.py pruefen` (ohne
> `--nur-zahlen`) grün sind. Schreib die Referenz nicht neu. Bleibt
> `pruefen` rot, hör auf und berichte. Committe nur die Dateien dieses
> Teilschritts.

## Gefundene Abweichungen

Hier tragen die Sitzungen ein, was zwischen den Vorschauen verschieden ist
und vielleicht nicht sein sollte. Jeder Eintrag: wo, was, und ob es eine
Zahl ändern würde. Nichts davon wird in Schritt 2 behoben.

- (noch keine)

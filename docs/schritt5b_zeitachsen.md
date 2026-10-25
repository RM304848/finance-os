# Schritt 5b: Ein Haushalt, zwei Zeitachsen

Arbeitsplan für die Umsetzung, geschrieben für ein Modell, das ihn Teil für
Teil abarbeitet (Claude Sonnet). Gesamtplan: `docs/Neufassung_plan.md`, dort
als Schritt 5b. Kommt **nach dem Umstieg** (Schritt 5,
`docs/schritt5_notizen.md`) und vor Schritt 6. Er baut auf Schritt 2 auf
(`docs/schritt2_fortschreibung.md`): Dort bekam jede Vorschau ihre Eingaben
als Wert, und die Unterschiede blieben mit Absicht stehen. Hier werden sie
angeglichen.

## Ziel in einem Satz

Monatsmodell und Jahresrechnung bekommen ihre Eingaben aus einer Quelle. Der
einzige bleibende Unterschied ist die Kaskade der Jahresrechnung, und ein
Test hält das fest.

## Befund (Diagnose vom 08.10.2026)

Die Rechnung mit den Beträgen steht in `notizen/diagnose_konten_vs_jahre.md`
der Entwicklungskopie. Hier steht nur, was sie für den Plan heißt.

- **Zwei Modelle:**
  - Das **Monatsmodell** (`forecast/konten.py`, `household_accounts`, Seite
    `/konten`) rechnet je Konto und Monat. Es fragt, ob ein Konto ins Minus
    rutscht.
  - Die **Jahresrechnung** (`forecast/jahre.py`, `eingaben_je_tempo` und
    `rechnen`, Seiten `/hochrechnung` und „hochgerechnet“ auf `/ziele`)
    rechnet je Jahr für den Haushalt. Sie fragt, wie das Vermögen wächst.
- **Gleicher Ausgangspunkt:** Beide beginnen beim selben Bestand und kennen
  dieselben Kreditraten, Policenbeiträge und aktiven Klammern.
- **Die Rechnung ist nicht verschieden.** Eine Bilanzprobe geht auf den Cent
  auf. Verschieden sind die **Eingaben**:

| # | Eingabe | Monatsmodell | Jahresrechnung |
|---|---|---|---|
| 1 | Objektprognose (Miete, Kosten) | fehlt; nur gemessene Buchungen des Objekts | aus `properties.yaml`, `prognose` |
| 2 | Gehalt | Untergrenze, flach | Median, mit der Gehaltssteigerung |
| 3 | Nebentätigkeit | aus der letzten Zahlung eine Jahresreihe | fehlt |
| 4 | Schenkungen | fehlen | als laufende Einnahme fortgeschrieben |
| 5 | Zinsen | gemessen, dazu feste Korrekturzeilen in Planung | aus dem Kontostand und dem Zinssatz |
| 6 | Fenster und Verfahren | sechs Monate, Median je Konto mit Mindestzahl | zwölf Monate, Summe je Kategorie |

Daraus spart das Monatsmodell 2027 deutlich weniger. Der größte Posten ist 1,
dann 2, 6 und 4.

- **Ein zweiter Befund auf `/ziele`:**
  - Balken und Rate messen nur den heutigen Bestand.
  - „Hochgerechnet“ kennt nur Jahresenden, die linear verbunden werden.
  - Die Kaskade füllt den Notgroschen zuerst auf.

  Eine Klammer wie ein Autokauf bewegt deshalb die Karte eines kurzfristigen
  Ziels nicht, obwohl `/konten` sie sieht.

## Entscheidungen (mit dem Haushalt abgestimmt)

1. **Objektprognose** (08.10.2026):
   - Sie bleibt beim Objekt unter Immobilien. Sie ist eine Eigenschaft des
     Objekts und kein Schalter in Planung.
   - Das Monatsmodell liest sie von dort. Es bucht sie je Monat auf das Konto,
     auf dem die Miete landet.
   - Die gemessenen Buchungen des Objekts zählen dann nicht mehr. Die
     Jahresrechnung hält es schon so.
   - Eine zweite Eingabe in Planung zählte das Objekt in der Jahresrechnung
     doppelt.
2. **Gehalt** (08.10.2026):
   - Beide Modelle rechnen mit der Untergrenze (`salary_floor_cents`), nicht
     mit dem Median. „Zu vorsichtig“ ist gewollt.
   - Die Untergrenze wächst in beiden mit `gehalt_steigerung_pa` aus den
     Annahmen.
   - Der Median bleibt höchstens als Vergleichszahl.
   - Teilzeit und Ruhestand rechnen auf dieser Basis weiter wie heute.
3. **Schenkung und Nebentätigkeit** (08.10.2026):
   - Beide stehen in Planung, als erwartete Einnahme mit Betrag und Monat.
   - Die bisherigen Buchungen werden der Zeile zugeordnet. So ersetzt die
     Zeile die Messung, statt neben ihr zu stehen.
   - Beide Modelle messen sie danach nicht mehr.
4. **Zinsen** (09.10.2026): Beide Modelle rechnen sie aus dem Kontostand.
   - Das Monatsmodell rechnet Monat für Monat aus dem vorausgerechneten Stand
     des Kontos und dem Satz aus den Zinssätzen (`forecast/zinsen.py`).
   - Die Steuer folgt derselben Regel wie in der Jahresrechnung: erst der
     Freibetrag, dann der Satz.
   - Gemessene Zinsen zählen nicht mehr.
   - Die festen Korrekturzeilen in Planung werden überflüssig. Die Sitzung
     nennt sie, der Haushalt löscht sie.
   - Folge: Leert eine Klammer das Konto, sinkt der Zins von selbst.
5. **Messfenster** (09.10.2026): zwölf Monate in beiden Modellen.
   - Zwölf Monate sehen jede Jahresprämie und glätten einzelne große
     Buchungen.
   - Sechs Monate galten, damit ein beendetes Muster schnell herausfällt. Das
     leisten inzwischen Wegfall-Zeilen, `enden` und Reihen mit Vertragsende.
6. **Verfahren** (Vorschlag Opus, 09.10.2026; vom Haushalt bestätigt am
   25.10.2026): Für alles, was nicht als Reihe mit Takt oder als Planzeile
   steht, ist die Monatsrate in beiden Modellen die Zwölfmonatssumme durch
   zwölf.
   - Das Monatsmodell bucht sie je Monat auf das Konto, auf dem gemessen
     wurde.
   - Der Median mit Mindestzahl entfällt. Er lässt seltene Ausgaben
     (Arzt, Reparatur) ganz weg und ist darum für Ausgaben zu optimistisch.
   - Der Schnitt summiert sich über die Konten genau zur Summe des
     Haushalts. Nur so kann ein Test beide Modelle Posten für Posten
     vergleichen.
   - Folge, mit dem Haushalt besprochen: `/konten` wird pessimistischer,
     weil seltene Ausgaben mitzählen, und warnt bei einem knapp geführten
     Girokonto öfter. Das ist gewollt. Einzelne Ausreißer nimmt der Haushalt
     als „einmalig“ oder als Planzeile heraus.
7. **Kurzfristige Ziele:**
   - Ein Ziel, dessen Stichtag im Horizont von `/konten` liegt, misst
     „hochgerechnet“ mit dem Monatsmodell. Das ist der Stand seiner
     Basiskonten zum Stichtag, mit den aktiven Klammern.
   - Ein Ziel mit späterem Stichtag misst weiter mit der Jahresrechnung.
   - Balken und Rate bleiben beim heutigen Bestand.
8. **Notgroschen:**
   - Die Grenze des Notgroschens (`puffer_grenze`) wird Untergrenze seines
     Kontos im Monatsmodell. `/konten` warnt dann, wenn eine Klammer den
     Notgroschen angreift.
   - Die Kaskade der Jahresrechnung bleibt, wie sie ist.

## Was „gleich“ und was „gewollt“ heißt

5b ist **gewollt**: Zahlen ändern sich mit Absicht. Damit jede Änderung einen
Grund hat, gilt:
- Jeder Teilschritt ändert **eine** Eingabe, in beiden Modellen zugleich.
- Vorher misst `pruefen --nur-zahlen` gegen die Referenz. Jede geänderte Zahl
  muss sich aus dieser einen Eingabe erklären. Der Bericht nennt die Seiten
  und je Seite die Größenordnung.
- Der **Paritätstest** (E.1) führt eine Liste der bekannten Unterschiede je
  Jahr und Block. Sie darf nur kürzer werden, wie `ZU_VERZWEIGT` in
  `tests/test_lint.py`. Jeder Teilschritt streicht seinen Block.
- Opus schreibt die Referenz nach jedem Teilschritt neu, in einem eigenen
  Schritt.
- Geprüft wird an der Entwicklungskopie. Vor E.0 zieht Opus sie aus dem
  umgestellten echten Datenordner neu, damit sie den Stand nach dem Umstieg
  hat.
- Die echten Beträge stehen nur in `notizen/`.
- Werte, die der Haushalt eintragen muss (Zeilen für Schenkung und
  Nebentätigkeit), trägt in der Entwicklungskopie Opus ein, nach seiner
  Angabe. Im echten Ordner trägt der Haushalt sie über die Seite ein.

## Die Teilschritte

### E.0 Bestandsaufnahme (nur lesen)

- Jede Eingabe beider Modelle, mit Datei, Funktion und wer sie liest:
  - Fenster und Verfahren, Gehalt, Objekte, Planzeilen, Zinsen, Wegfall-Zeilen;
  - `nicht_fortschreiben` (`forecast/prognosebasis.py`);
  - Einmaliges und Verträge.
  Was Schritt 2 schon teilt (`fortschreibung.Vorschau`), steht getrennt von
  dem, was jedes Modell selbst misst. Schritt 2 nannte als offen: Gehalt,
  `szenarien.messung`, `jahre._vertragsenden` und `jahre.verkaeufe`.
- Welche Mechanismen es schon gibt, bevor etwas Neues gebaut wird:
  - Planzeilen mit zugeordneten Buchungen (`szenarien.messung`,
    `einmalig_zugeordnet`).
  - Die Abgrenzung des Objekts (`forecast/ohne_objekt.py`).
  - Die Zinsmischung (`forecast/zinsen.py`).
  - Die Steuer auf Erträge (`jahre._steuer_auf`).
- Auf welches Konto die Miete eines Objekts mit Prognose landet: Steht es am
  Objekt, an seinem Kredit oder nirgends?
- Der Anfangsstand eines Kontos ohne Auszug. Das Monatsmodell nimmt ihn aus
  `balance_snapshots` (`source='manual'`). Die Zeilen schreibt `finctl init`
  aus `balances.yaml`, und zwar nur Positionen mit dem Datum der Datei oder
  ohne eigenes (Schritt 5, Abnahme N.3d). Ein Stand, den die Seite später
  einträgt, kommt dort nicht an. Woher nimmt das Jahresmodell denselben
  Stand? Ob jede Position unter ihrem eigenen Datum in die Tabelle gehört,
  entscheidet dieser Schritt.
- Die Blöcke für den Paritätstest. Welche Größe des Monatsmodells, über alle
  Konten summiert, entspricht welchem Block der Jahresrechnung vor der
  Kaskade? Umbuchungen zwischen eigenen Konten heben sich auf.
- Welche Seiten Zahlen zeigen, die sich in E.2 bis E.7 ändern werden, je
  Teilschritt.
- Ergebnis als Abschnitt in diesem Plan, mit Abweichungen unter „Gefundene
  Abweichungen“. Die echten Beträge kommen nach
  `notizen/E.0_bestand.md`.

### E.1 Paritätstest (gleich)

- Ein Test vergleicht je Kalenderjahr im Horizont von `/konten` und je Block
  die externen Flüsse des Monatsmodells mit der Jahresrechnung vor der
  Kaskade.
- Die heutigen Unterschiede stehen in einer Liste bekannter Unterschiede, je
  Block mit Grund und Teilschritt. Die Liste darf nur kürzer werden.
- Die Toleranz deckt Rundung ab. Den Zeitpunkt deckt sie nicht ab: Über ein
  volles Kalenderjahr gleichen sich Termine aus.
- Er läuft auf beiden Datensätzen, also braucht der Musterhaushalt jede Art
  Eingabe.
- Keine Zahl ändert sich: `pruefen` meldet „Gleich“.

### E.2 Fenster und Verfahren (gewollt)

- Zwölf Monate und die Zwölfmonatssumme durch zwölf im Monatsmodell, nach
  den Entscheidungen 5 und 6.
- `window_months` in `forecast.yaml` entfällt oder gilt für beide. E.0
  schlägt vor, was davon bleibt.
- `/prognosebasis` zeigt danach eine Basis statt zwei.

### E.3 Gehalt (gewollt)

- Die Untergrenze in beiden Modellen, wachsend mit `gehalt_steigerung_pa` ab
  dem Basisjahr. In welchem Monat sie steigt, gilt in beiden gleich.
- Der Median steht nur noch als Vergleich, wo eine Seite ihn heute nennt.
- Die Jahresrechnung spart danach weniger. `/ziele` und `/hochrechnung`
  zeigen das, und der Bericht nennt es je Ziel.

### E.4 Objektprognose im Monatsmodell (gewollt)

- Die Prognose eines Objekts wird im Monatsmodell zu datierten Posten je
  Monat, auf dem Konto aus E.0, mit Inflation und Saisonfaktoren wie in der
  Jahresrechnung.
- Die gemessenen Buchungen des Objekts zählen im Monatsmodell nicht mehr,
  dieselbe Abgrenzung wie in der Jahresrechnung.
- Ein Objekt ohne Prognose rechnet weiter gemessen.
- Fehlt das Konto am Objekt, braucht es ein Feld. Das entscheidet Opus nach
  E.0.

### E.5 Schenkung und Nebentätigkeit (gewollt)

- Die Planzeile „erwartete Einnahme“ mit Betrag, Monat und Takt, falls es
  sie noch nicht gibt. E.0 sagt, ob eine bestehende Zeile das schon kann.
- Zugeordnete Buchungen zählen in keiner Messung.
- Opus trägt die Zeilen in der Entwicklungskopie nach Angabe des Haushalts
  ein.
- Der Paritätstest zeigt, dass nichts doppelt zählt.

### E.6 Zinsen aus dem Kontostand (gewollt)

- Das Monatsmodell rechnet Zins und Steuer je Monat aus dem
  vorausgerechneten Stand, nach Entscheidung 4.
- Die gemessene Zinskategorie zählt nicht mehr.
- Der Bericht nennt die Korrekturzeilen in Planung, die überflüssig werden.

### E.7 Kurzfristige Ziele und Notgroschen (gewollt)

- „Hochgerechnet“ auf `/ziele` für Ziele im Horizont von `/konten` aus dem
  Monatsmodell, nach Entscheidung 7.
- Die Grenze des Notgroschens wird Untergrenze seines Kontos, nach
  Entscheidung 8.
- Ein Browsertest: Eine Klammer mit einer Ausgabe vor dem Stichtag
  verschiebt die Karte eines kurzfristigen Ziels.

### E.8 Abschluss (gleich)

- Die Liste bekannter Unterschiede im Paritätstest ist leer, bis auf die
  Kaskade.
- Seiten, die erklärten, warum `/konten` und `/hochrechnung`
  auseinanderlaufen, verlieren diese Erklärung. Zuerst
  `/prognosebasis`; den Text erneuert Schritt 6.
- `CONTEXT.md` bekommt die Begriffe, die sich geklärt haben (etwa „erwartete
  Einnahme“).

**Fertig wenn** (je Teilschritt E.2 bis E.7):
- Der Paritätstest ist grün, und seine Liste ist um den Block des
  Teilschritts kürzer.
- `pruefen --nur-zahlen` zeigt Unterschiede nur dort, wo die eine Eingabe
  wirkt. Der Bericht erklärt sie und legt die Unterschiede als Datei in
  `notizen/`.
- Beide Läufe der Suite und die Browsertests, wenn Vorlagen, Routen oder
  Skripte sich ändern.

## Gefundene Abweichungen

(Hier trägt jede Sitzung ein, was nicht in den Plan passt.)

# Schritt 5: Notiz statt Kommentar

Arbeitsplan für die Umsetzung, geschrieben für ein Modell, das ihn Teil für
Teil abarbeitet (Claude Sonnet). Gesamtplan: `docs/Neufassung_plan.md`, dort
als Schritt 5. Entscheidung: `docs/adr/0001-notiz-statt-kommentar.md`.
Begriffe: `CONTEXT.md` (Notiz). Kommt nach Schritt 4c
(`docs/schritt_teilzeit_bav.md`). Nach diesem Schritt steigt der Alltag auf
`main` um.

## Ziel in einem Satz

Was heute als Kommentar in einer Datei steht, steht danach als Notiz am
Eintrag, und jede Sache hat genau eine Datei, die die Oberfläche ganz
schreiben darf.

## Befund (Opus, 07.10.2026)

- **Zwei Dateien je Sache.** Die Basisdatei ist von Hand geschrieben und
  trägt die Begründungen als Kommentare. Die Oberfläche schreibt deshalb nur
  in eine zweite Datei (`*_custom.yaml`), die beim Lesen gewinnt
  (`finctl/overlays.py` erklärt das Muster). Paare: `abos`, `versicherungen`,
  `balances`, `goals`/`ziele_custom`, `loans`, `properties`, `forecast`,
  `taxonomy`, `renten`, `accounts`, `lebensplan`. Dazu kommt
  `settings_custom.yaml`: Es überschreibt Werte aus `assumptions.yaml` und
  `forecast.yaml`. Rund 35 Module lesen oder schreiben eine `_custom`-Datei.
- **Nicht jedes Paar liegt in der Entwicklungskopie.** Der Code kennt auch
  `accounts_custom`, `lebensplan_custom`, `backup_custom`, `reihen_custom`,
  `zinssaetze_custom` und `module_custom`. In der Entwicklungskopie fehlen
  sie, im echten Datenordner können sie stehen. Die Umwandlung muss jedes
  Paar können, das der Code kennt, nicht nur die der Kopie.
- **Wo die Kommentare stehen.** In der Entwicklungskopie sind es rund 1.700
  Kommentarzeilen in fünf Lagen:
  - **Kopf der Datei:** vor dem ersten Schlüssel. Er erklärt die Datei und
    begründet oft alles darin.
  - **Abschnitt:** Ein Block durch eine Leerzeile vom nächsten Eintrag
    getrennt, oft mit einer Linie aus Strichen. Er gilt für die folgenden
    Einträge bis zum nächsten Abschnitt (etwa in `rules.yaml`).
  - **Eintrag:** Ein Block direkt über einem Eintrag oder innerhalb von ihm
    zwischen zwei Feldern.
  - **Feld:** Ein Kommentar hinter dem Wert in derselben Zeile, manchmal über
    mehrere Zeilen fortgesetzt. Ein Teil wiederholt nur den Wert in Euro.
  - **Einstellung:** Ein Kommentar an einem Schlüssel ohne Kennung, in
    `assumptions.yaml`, `lebensplan.yaml` und `forecast.yaml`.
  Die meisten Kommentare stehen in `rules.yaml`, `properties.yaml`,
  `forecast.yaml`, `taxonomy.yaml`, `loans.yaml` und `assumptions.yaml`.
- **Notizen gibt es schon an manchen Stellen:**
  - Reihen tragen `notiz` und `notiz_vom` (`finctl/reihen.py`, `_notiz`).
    Das Datum bleibt, solange der Text derselbe ist.
  - Renten, Ziele und Bestände tragen `notiz` ohne Datum.
  - Renten haben daneben ein Freitextfeld `herleitung`, und `/renten` zeigt
    `notiz or herleitung`. Das ist eine Notiz unter anderem Namen.
  - Das Feld `note` in `set:` einer Kategorisierungsregel ist keine Notiz des
    Eintrags. Es ist der Text, den die Regel an eine Buchung schreibt, und
    bleibt, wie es ist.
- **Köpfe, die die App schreibt.** Die App setzt ihren Text über jede
  `_custom`-Datei, die sie schreibt (`EINSTELLUNGEN_KOPF` und Verwandte). Das
  ist Text der App, keine Begründung des Haushalts.
- **Dateien ohne Seite.** Ein paar Dateien bearbeitet keine Seite:
  `server.yaml`, `backup.yaml`, `verbotene_namen.yaml`,
  `taxonomy_migrations.yaml` und `accounts.example.yaml`. Ihre Kommentare
  beschreiben vor allem die Form der Datei.

## Entscheidungen (mit dem Haushalt abgestimmt, 07.10.2026)

1. **Wo eine Notiz steht.**
   - Ein Eintrag mit Kennung (Konto, Kredit, Objekt, Ziel, Rente, Abo,
     Regel, Kategorie, Bestand, Klammer) trägt `notiz` und `notiz_vom` direkt
     am Eintrag, wie heute die Reihen.
   - Eine Einstellung ohne Kennung bekommt ihre Notiz in der Datei unter
     `notizen:`, mit dem Schlüsselpfad als Ort (etwa `kapital.rendite_depot`).
   - Was für eine ganze Datei gilt, steht dort als **Notiz des Bereichs**
     unter `notizen: {bereich: …}`.
   - Alle Notizen haben dieselbe Form und lesen und schreiben sich über ein
     Modul (`finctl/notizen.py`).
2. **Zuordnung der Kommentare:**
   - Der Kopf geht in die Notiz des Bereichs.
   - Ein Abschnitt geht ebenfalls in die Notiz des Bereichs, mit dem Hinweis,
     vor welchem Eintrag er stand. Er wird nicht in jeden Eintrag des
     Abschnitts kopiert, weil eine Begründung nur einen Ort haben soll.
   - Ein Block an einem Eintrag geht in dessen Notiz, in der Reihenfolge der
     Datei.
   - Ein Kommentar an einem Feld geht in die Notiz des Eintrags, eingeleitet
     mit dem Feldnamen („`payment_cents`: …“).
   - Ein Kommentar an einer Einstellung geht in die Notiz unter ihrem Pfad.
   - Ein auskommentierter Wert bleibt Text in der Notiz.
3. **Nichts geht verloren.** Jede Kommentarzeile landet in genau einer
   Notiz. Wegfallen dürfen nur zwei Arten:
   - die Köpfe, die die App selbst geschrieben hat, wenn ihr Text mit einer
     Konstante des Codes übereinstimmt;
   - Feldkommentare, die nur den Wert des Feldes in Euro wiederholen.
   Beide stehen im Bericht der Umwandlung, und die alten Dateien bleiben in
   einer Sicherung.
4. **Datum.** Eine übernommene Notiz hat **kein Datum**, denn wann der
   Kommentar entstand, weiß niemand. Ohne Datum heißt: aus der Zeit vor den
   Notizen. Das Datum bekommt sie, wenn der Haushalt ihren Text ändert. Eine
   unveränderte Notiz behält ihr Datum, auch ein fehlendes. Später kann der
   Monatsabschluss nach Notizen ohne Datum fragen (ADR 0001).
5. **Ein Ort je Sache.**
   - Jedes Paar wird zu einer Datei unter dem Namen der Basisdatei
     (`loans.yaml`, nicht `loans_custom.yaml`).
   - Eine Datei, die es nur als `_custom` gibt, behält ihren Namen. Die
     Dateinamen räumt Schritt 8 in einem Zug auf.
   - Die Werte aus `settings_custom.yaml` gehen in die Datei, aus der der Code
     sie heute überschreibt.
   - Gelesen wird danach genau, was vorher galt. Der Code liest keine
     `_custom`-Datei mehr, wo ein Paar zusammengelegt ist.
   - Schreiben darf die Oberfläche jetzt die ganze Datei, über
     `finctl/dateien.py`, Notizen eingeschlossen.
6. **Ausdrücklich umstellen, nicht still.**
   - `finctl umstellen` wandelt einen Datenordner um. Davor sichert es
     `config/` nach `archiv/vor_umstellung_<Datum>/`, danach schreibt es einen
     Bericht nach `notizen/umstellung_<Datum>.md`: jeder Kommentar und wo er
     steht, dazu was weggefallen ist.
   - Ein zweiter Lauf ändert nichts.
   - `finctl umstellen --probe` schreibt nur den Bericht und eine umgewandelte
     Kopie in einen Ordner außerhalb des Datenordners. So sieht der Haushalt
     vor dem Umstieg, wo seine Kommentare landen.
   - Findet die App eine Datei in alter Form, die sie nicht mehr liest, hält
     sie an und nennt den Befehl. Sie liest dann nicht still nur die halben
     Werte.
7. **Dateien ohne Seite behalten ihre Kommentare:** `server.yaml`,
   `backup.yaml`, `verbotene_namen.yaml`, `taxonomy_migrations.yaml`,
   `accounts.example.yaml`. Sie beschreiben die Form der Datei, und niemand
   bearbeitet sie in der Oberfläche.
8. **Die Startvorlagen (`finctl/vorgaben/`) und der Musterhaushalt** werden
   mit umgestellt. Was ihre Kommentare über die Form sagen, gehört ins
   Handbuch, nicht in eine Notiz. Die Notizen des Musterhaushalts sind
   erfunden.
9. **Zeigen ist Schritt 6.** Notizen erscheinen in Schritt 5 nur dort, wo eine
   Seite heute schon eine zeigt (`/renten`, `/ziele`, `/reihen`,
   Monatsabschluss). Notizen überall sichtbar und datiert macht Schritt 6.

## Was „gleich“ und was „gewollt“ heißt

Wie in `docs/schritt4_reihe_takt.md`. Vor jedem Befehl gilt:

```bash
export FINCTL_DATEN="$HOME/Library/Application Support/Finance OS Entwicklung"
```

Schritt 5 ist **gleich**: Kein Betrag, kein Datum und keine Buchung ändert
sich. Nur der Text kann sich ändern, und zwar auf Seiten, die schon eine
Notiz zeigen: Dort steht dann der übernommene Kommentar.

**Geprüft wird an einer umgewandelten Kopie.** Jeder Teilschritt, der die
Form der Dateien ändert, wird so geprüft:
1. Die Entwicklungskopie in einen Ordner im Scratchpad kopieren, samt
   `data/referenz/`.
2. Dort `finctl umstellen` laufen lassen.
3. Mit `FINCTL_DATEN` auf diese Kopie `tests/referenz.py pruefen`
   (bei N.2 `--nur-zahlen`).

So probt jeder Teilschritt den Umstieg im Kleinen. Die Entwicklungskopie
selbst wandelt Opus in einem eigenen Datenschritt um (N.2), oder die Sitzung
am Ende ihres Teilschritts, wenn er es ausdrücklich sagt (N.3).

**Sicherung vor Schritt 5** (angelegt am 07.10.2026):
`sicherung_vor_schritt5/config/` in der Entwicklungskopie. Sie ist der
Stand, den N.4 in einem Lauf umwandelt. Sie wird nicht verändert.

## Die Teilschritte

### N.0 Bestandsaufnahme (nur lesen)

Kein Code, keine Datei in `config/`. Für die Entwicklungskopie, den
Musterhaushalt und `finctl/vorgaben/` wird erfasst:
- **Je Datei:**
  - welche Eintragsart sie hält und woran ein Eintrag erkannt wird
    (Kennung oder Schlüsselpfad);
  - welche Module sie lesen und schreiben, und welche Funktion ein Paar
    zusammenlegt;
  - wie viele Kommentarzeilen in welcher der fünf Lagen stehen.
- **Je Leser:** ob er an einem zusätzlichen Schlüssel `notiz`, `notiz_vom`
  oder `notizen` scheitert oder ihn als Wert nimmt (etwa ein Leser, der über
  alle Schlüssel einer Datei läuft).
- **Freitextfelder, die Notizen unter anderem Namen sind:** etwa `herleitung`
  bei den Renten. Sie werden nicht verwechselt mit Feldern, die eine Buchung
  beschreiben, wie `note` in einer Regel.
- **Köpfe, die die App schreibt:** die Konstanten und welche Datei sie
  tragen.
- **Paare, die der Code kennt und die in der Entwicklungskopie fehlen.**

Ergebnis: eine Tabelle in diesem Plan unter N.0, nur mit Dateinamen,
Modulen und Zahlen, ohne einen Kommentartext. Einzelheiten mit echtem Text
gehören nach `notizen/N.0_bestand.md` der Entwicklungskopie. Daraus legt
Opus die Reihenfolge der Bereiche für N.3 fest.

**Fertig wenn:** die Tabelle steht, und der Bericht nennt jede Stelle, die
nicht in die fünf Lagen passt.

### N.1 Notizen lesen und schreiben (gleich, streng)

- `finctl/notizen.py`: die Form einer Notiz (Text, Datum oder keins), lesen
  am Eintrag und unter `notizen:` und die Datumsregel aus Entscheidung 4. Die
  Reihen nutzen danach dasselbe Modul (`reihen._notiz`).
- Jeder Leser verträgt `notiz`, `notiz_vom` und `notizen`, und keiner nimmt
  sie als Wert.
- Jede Seite, die einen Eintrag schreibt, behält seine Notiz. Speichern ohne
  Änderung ändert nichts, auch nicht das Datum.
- Keine Datenänderung, keine neue Anzeige.
- Tests je Eintragsart: Eine Notiz übersteht Lesen und Schreiben über die
  Seite, und eine Notiz ohne Datum bleibt ohne Datum, solange ihr Text
  bleibt.

**Fertig wenn:** `pruefen` meldet „Gleich“ auf der Entwicklungskopie selbst.

### N.2 Kommentare werden Notizen (gleich in den Zahlen)

- `finctl/umstellen.py` und `finctl umstellen` mit `--probe`, nach
  Entscheidung 6, zunächst nur für die Kommentare. Die Paare bleiben, wie sie
  sind.
- Die Zuordnung folgt Entscheidung 2. Die Umwandlung schreibt die Datei neu,
  ohne Kommentare und mit Notizen. Reihenfolge der Einträge und Schlüssel
  bleibt.
- `herleitung` der Renten und jedes andere Freitextfeld aus N.0 wird zur
  Notiz.
- Die Umwandlung prüft sich selbst und schreibt nichts, wenn eine Prüfung
  scheitert:
  - Jede Kommentarzeile steht in genau einer Notiz oder im Bericht unter
    „weggefallen“.
  - Jede Datei liefert ohne ihre Notizen dieselben Werte wie vorher
    (geparst verglichen).
- Tests mit erfundenen Dateien für jede der fünf Lagen, für Blöcke über
  mehreren Zeilen und für eine Datei ohne Kommentar. Zweiter Lauf: keine
  Änderung.
- Der Musterhaushalt und `finctl/vorgaben/` werden umgestellt (Entscheidung
  8).

**Fertig wenn:** An der umgewandelten Kopie meldet `pruefen --nur-zahlen`
„Gleich“. Ein Textunterschied darf nur dort stehen, wo eine Seite schon eine
Notiz zeigt. Der Bericht legt alle Textunterschiede bei, und den Bericht der
Umwandlung als Datei in `notizen/` der Entwicklungskopie. Die
Entwicklungskopie selbst bleibt unverändert.

**Danach, als eigener Schritt (Opus):** die Entwicklungskopie umstellen und
die Referenz neu schreiben.

### N.3 Ein Ort je Sache (gleich, streng, je Bereich)

Ein Teilschritt je Bereich (N.3a, N.3b, …), in der Reihenfolge, die Opus nach
N.0 festlegt. `settings_custom.yaml` kommt zuletzt, weil seine Werte in zwei
fremde Dateien gehen.

Je Bereich:
- `finctl umstellen` legt das Paar zusammen. Die `_custom`-Datei geht in die
  Sicherung und verschwindet aus `config/`.
- Der Leser liest nur noch die eine Datei, und der Schreiber schreibt den
  ganzen Eintrag dorthin.
- Der Kopf, den die App über die `_custom`-Datei schrieb, fällt weg.
- Ein Paar, das die App nicht mehr liest, hält sie an und nennt den Befehl
  (Entscheidung 6).
- Der Musterhaushalt wird mit umgestellt.
- Tests:
  - Ein Datenordner mit nur der Basisdatei, nur der `_custom`-Datei oder
    beiden wird richtig zusammengelegt.
  - Speichern ohne Änderung ändert nichts.
  - Ein Feld, das nur in der `_custom`-Datei stand, gewinnt wie vorher.

**Fertig wenn:** An der umgewandelten Kopie meldet `pruefen` „Gleich“,
streng. Danach stellt die Sitzung die Entwicklungskopie selbst mit
`finctl umstellen` um, und `pruefen` meldet dort „Gleich“. Das ist der
einzige Teilschritt, in dem eine Sitzung `config/` der Entwicklungskopie
ändert, und nur über den Befehl.

### N.4 Den Umstieg proben (gleich)

- Eine frische Kopie aus `sicherung_vor_schritt5/` wird mit einem einzigen
  `finctl umstellen` umgewandelt. Das Ergebnis gleicht der schrittweise
  umgestellten Entwicklungskopie Datei für Datei.
- `pruefen` meldet auf dieser Kopie „Gleich“.
- Ein zweiter Lauf ändert nichts.
- `--probe` lässt den Datenordner unberührt (Prüfsumme vorher und nachher).
- `overlays.py` und alles, was nur dem Zusammenlegen diente, ist entfernt.
  Die alten Leser leben nur noch in `finctl/umstellen.py`.
- Handbuch und `CHANGELOG.md` nennen, was der Haushalt beim Umstieg tut.

**Fertig wenn:** Alles oben gilt, und beide Läufe der Suite und die
Browsertests sind grün.

## Gefundene Abweichungen

(Hier trägt jede Sitzung ein, was nicht in den Plan passt.)

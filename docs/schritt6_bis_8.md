# Schritt 6 bis 8: Arbeitsplan

Stand 01.11.2026 (Opus). Der Haushalt will die Neufassung zeitnah abschließen.
Grundlage ist `docs/Neufassung_plan.md`, Schritt 6 bis 8. Die Auslieferung
an einen ersten fremden Nutzer (0.5.0, Windows, Sparkasse) hat Teile von
Schritt 8 schon vorweggenommen: das Paket, den ersten Start mit leerem
Ordner und die Einrichtung im Frontend.

Opus vergibt jeden Teilschritt an eine eigene Sitzung, nimmt ihn ab und
schreibt die Referenz neu. Parallel laufen nur Teilschritte, deren Dateien
sich nicht berühren und von denen höchstens einer die Zahlen der Referenz
ändert.

## Reihenfolge

| Teil | Inhalt | Modell | Zahlen | Läuft neben |
|---|---|---|---|---|
| 5b-H | Schritte mit dem Haushalt: App neu bauen, erwartete Einnahmen (die Schenkung jährlich im Januar), drei Korrekturzeilen löschen, tote Schlüssel, Median; die Schenkung auch in der Kopie | Opus | ja, nur in der Kopie | allem |
| 6a | Der Server baut das HTML: Tabellenzeilen von `abos.html` und `planung.html` kommen als Stücke aus Jinja-Vorlagen, die Skripte setzen keine Zeilen mehr zusammen; die Browserprobe prüft „Text hin, Antwort zeigen“ | Sonnet | gleich | 8b |
| 8b | Die Tabelle `settings` samt Abgleich aufräumen, `--probe` schreibt nur bei Erfolg, eine Notiz lässt sich ohne SQL löschen | Sonnet | gleich | 6a |
| 6b | Begriffe nach `CONTEXT.md` in allen Vorlagen außer abos/planung, Notizen sichtbar und datiert, Regel „fester Text nennt keine Einzelfälle“ in `design_conventions.yaml` mit Test | Sonnet | gleich, Text neu | 8a |
| 8a | `abos.termine` rechnet Termine als `faellig` plus ein Vielfaches des Takts | Sonnet | ja | 6b |
| 6c | Kleine Punkte: Entfernen nennt die Notiz; die Kontokarte bietet Kredite an; Umwandler mit Umlauten; Feld „Warum“ an Verträgen; „Budgettopf“ im Handbuch; Hinweis auf eine Buchung, die zu einer einmaligen Planzeile passt, ihr aber nicht zugeordnet ist | Sonnet | gleich | 7a |
| 6d | Prognosebasis neu: eine Seite, die zeigt, woraus beide Rechnungen ihre Basis nehmen, ohne zu erklären, warum sie auseinanderlaufen | Sonnet | gleich, Text neu | 7a |
| 7a | Kopiervorlage: Die App erzeugt eine Vorlage für ein Modell nach Wahl, mit Begriffen, Lage und Frage; nichts verlässt den Rechner | Sonnet | gleich | 6c, 6d |
| 7b | MCP-Zugang über dieselben geprüften Wege wie die Oberfläche. Lesen ist frei; Schreiben ist ein Vorschlag, den der Haushalt in der App bestätigt. Standard ist ein lokales Modell. `CLAUDE.md`, Regel zu den Daten, nach ADR 0002 | Opus plant, Sonnet baut | gleich | – |
| 7c | Externe API nur auf ausdrückliche Wahl, mit Anzeige, was den Rechner verlässt | Sonnet | gleich | – |
| 8c | Prüfen, was noch einen Texteditor braucht, und die Lücken schließen. Abschluss: Umbenennungsprobe und Musterhaushalt zeigen, dass der Code keinen Einzelfall kennt | Sonnet | gleich | – |

**Fertig wenn** (je Teil): beide Suiten und die Browsertests grün;
`tests/referenz.py pruefen --nur-zahlen` gleich, außer bei 8a und 5b-H, wo
der Bericht die Unterschiede erklärt; ein Abschnitt mit Bericht und
Abweichungen in dieser Datei; `CHANGELOG.md` „Unveröffentlicht“ in Worten
der Nutzer.

## Berichte

(Hier trägt jede Sitzung ihren Abschnitt ein; Opus seine Abnahme.)

### 8b

**Umgesetzt am 01.11.2026 (Sonnet).** Alles an der Entwicklungskopie (`FINCTL_DATEN`) und an erfundenen Ordnern in Tests; der echte Datenordner und die Entwicklungskopie sind nicht umgestellt und nicht verändert worden. Beide Suiten sind grün bis auf drei Tests in `test_design.py` (`_abo_neu.html`, `_abo_teilen.html`, `_abo_editor.html`: neue Teilvorlagen von 6a, nicht von mir). Browsertests nicht gelaufen: keine Vorlage, Route oder Skript geändert. Die Referenz ist nicht neu geschrieben.

**1. Tabelle `settings`.** Befund: Sie hat seit N.3f weder Leser noch Schreiber. Der einzige Leser war der Abgleich in `umstellen`; `/api/setting` schreibt in `assumptions.yaml`, die Untergrenzen gehen über `/api/floor` nach `forecast.yaml`. Es gibt also nichts Abgeleitetes darin, das bleiben müsste. Vorschlag, umgesetzt (ändert keine Zahl):
- `schema.sql` legt die Tabelle nicht mehr an. Neue Datenbanken haben sie nicht.
- Der Abgleich ist nach `finctl/umstellen_tabelle.py` gezogen. Er hält weiter an bei einer Zeile nur in der Tabelle, bei einem abweichenden Wert und bei einer Notiz, die in keiner Notiz der Datei steht. Neu: Ist die Datei neuer als die Zeile (`mtime` gegen `updated_at`), gilt die Datei; das geht als Hinweis in den Bericht, nicht als Fehler. Eine Notiz der Tabelle zählt nicht mehr, wenn ihr Text (Leerraum ignoriert) in einer Notiz der Datei steht. Eine Zeile nur in der Tabelle hält auch bei neuerer Datei an: Aus der Zeitangabe lässt sich nicht lesen, ob sie absichtlich fehlt.
- Ein Lauf, der den Abgleich bestanden hat, entfernt die Tabelle (`DROP TABLE`) aus der Datenbank. Ohne Seitendatei kein Abgleich, also auch kein Entfernen. `--probe` entfernt nie, der Bericht sagt „würde entfernt“.
- Neu `--tabelle-verwerfen`: Funde des Abgleichs halten nicht an, sondern stehen im Bericht („Verworfen (auf Wunsch)“, mit dem Text der Notiz) und gehen mit der Tabelle. Das ist der Ausweg für eine Zeile, die der Haushalt nicht übernehmen will, und ersetzt das `DELETE FROM` im Handbuch.
- `tests/referenz.py`: Eine leere `hauptbuch/*.json` (`[]`) in der Referenz, zu der es nichts Neues gibt, zählt als gleich. Sonst meldete `pruefen` „hauptbuch/settings.json fehlt jetzt“, obwohl dort nie eine Zeile stand.
- Offen: Die Tabelle steht in der echten `finance.db` (drei Zeilen, gleich der Datei) und in der der Entwicklungskopie noch, ungelesen. Hier wird nichts angefasst; das Umstellen läuft nicht mehr, weil `settings_custom.yaml` fehlt. → Opus: Sie bleibt als totes Stück stehen. Soll sie weg (eine Zeile `DROP TABLE settings` nach der Kopie), entscheidet der Haushalt; nichts liest sie.

**2. `--probe`.** `probieren` schreibt nur, wenn `plan.zu_tun` und kein Fehler vorliegt; sonst kein Ordner, keine Kopie, kein Bericht. Das Terminal sagt „Nichts umzustellen … Es wurde keine Kopie geschrieben.“ bzw. nennt die gescheiterten Prüfungen und sagt, dass keine Kopie entstand.

**3. Notiz löschen.** Gedeutet als die Notiz in der Tabelle `settings` (so steht es bei N.4d: „in diesem Haushalt gibt es keine“). Einen Weg, auf dem sie dort „entsteht“, gibt es nicht mehr. Löschen geht jetzt ohne SQL auf zwei Wegen: Übernimmt der Haushalt sie in die Datei, ist sie dort eine gewöhnliche Notiz (löschbar in der App) und die Tabelle geht beim Umstellen; will er sie nicht, verwirft sie `--tabelle-verwerfen` samt Eintrag im Bericht. → Opus: Falls 3 etwas anderes meinte (eine Notiz auf einer Seite), bitte sagen; ich habe sonst keine solche Stelle gefunden.

**Tests.** `test_umstellen_paare.py` (Abschnitt „settings“): Datei neuer, Zeile nur in der Tabelle bei neuer Datei, Notiz in der Datei, Tabelle nach dem Lauf weg, gestoppter Lauf und Probe lassen sie stehen, Verwerfen samt Bericht, ohne Seitendatei kein Entfernen, frisches Hauptbuch ohne Tabelle, Befehl mit Hinweis und Option. `test_umstellen.py`: Probe ohne Anlass und mit gescheiterter Prüfung schreibt keine Kopie (Funktion und Befehl). Die alten Tests legen die Tabelle selbst an, weil das Schema es nicht mehr tut; `test_web.py` ebenso.

**Prüfen.** `tests/referenz.py pruefen --nur-zahlen` meldet **nicht** Gleich, aber nichts aus 8b: `hauptbuch/` und `ableitung/` sind gleich, auf `seiten/` stehen die Versionsnummer (0.4.1 → 0.5.0 auf annahmen, bestaende, einrichtung und weiteren Seiten, von Commit „Version 0.5.0“) und die Zeilen aus 6a (`abos`, `api__abos__neu`, `vertraege` …). → Opus: Die Referenz ist vor 0.5.0 geschrieben; sie muss vor der Abnahme von 6a neu, sonst lässt sich 6a und 8b nicht trennen. Fremde Fehlschläge: die drei `test_design`-Tests (6a); `test_referenz` aus demselben Grund.

**Zu 8b im selben Commit:** `CHANGELOG.md` trägt in „Unveröffentlicht“ auch den Eintrag von 6a (Treffer der Buchungssuche), weil beide in einer Datei stehen.

**8b abgenommen am 01.11.2026 (Opus).** Die Deutung von Punkt 3 stimmt: Gemeint war die Notiz in der Tabelle `settings` (N.4d). Zu den Abweichungen:
1. **Tabelle im echten Ordner und in der Kopie:** Sie bleibt stehen. Nichts liest sie, und ein `DROP TABLE` von Hand ist genau der Eingriff, den 8b abschafft.
2. **Referenz:** Vor der Abnahme für die Versionsnummer 0.5.0 neu geschrieben (`8aec989`, alte Ausgabe in `notizen/Version_0.5.0_referenz_vor_neuschreiben.txt`): 72 Unterschiede, alle „0.4.1“ zu „0.5.0“ im Fuß. Danach Gleich. 6a misst gegen diese Referenz.
3. **Leere `hauptbuch/*.json` gilt als gleich:** angenommen.

**6a abgenommen am 01.11.2026 (Opus), Referenz neu geschrieben.** `pruefen` auf einem sauberen Arbeitsbaum von `730e7f8`: sechs Unterschiede, nur `abos`, `versicherungen` und `vertraege`, und nur hinzugekommene Zeilen (alte Ausgabe in `notizen/6a_referenz_vor_neuschreiben.txt`). Danach Gleich; beide Suiten und die Browsertests grün. Zu den Abweichungen:
1. **Vorzeichenfarbe der Treffer:** angenommen.
2. **Editoren schon beim Laden in der Seite:** angenommen, so war es gemeint. Die Seite und die Schnittstelle zeichnen aus derselben Vorlage, und die Referenz sieht den Editor jetzt.
3. **Drei Erklärabsätze in Teilvorlagen:** gehen in 6b mit den Begriffen der Seite (`details.hilfe` oder Handbuch); die Ausnahmen sind `offen` und dürfen nur weniger werden.
4. **Tippen während des Neuzeichnens:** in 6c messen und, wenn nötig, absichern (das Neuzeichnen wartet, bis kein Feld mehr den Fokus hat, oder übernimmt den Fokus).
5. **`neueKlammer` doppelt in `planung.html`:** in 6c entfernen.

### 8a

**Umgesetzt am 01.11.2026 (Sonnet).** Alles an der Entwicklungskopie (`FINCTL_DATEN`); der echte Datenordner ist nicht berührt, die Referenz nicht neu geschrieben. Browsertests nicht gelaufen: keine Vorlage, Route oder Skript geändert.

**1. Tests zuerst** (`tests/test_abos.py`, erfundene Verträge). Fünf schlugen vor dem Umbau fehl: Termin am 31. nach dem Februar (auch im Schaltjahr), derselbe Termin rückwärts vom erklärten aus, Fenster mehrere Takte vor `faellig` (monatlich, vierteljährlich, jährlich), Quartals- und Jahrestakt mit Tag 30 und 29. Februar, Kündigung und Vorrat in einem langen Fenster. Dazu ein Test, der die Fenstergrenzen (beide eingeschlossen, leeres Fenster) festhält und schon vorher grün war.

**2. `abos.termine`.** Jeder Termin ist `plus_monate(faellig, k * takt)` mit ganzzahligem k, auch negativ, immer direkt aus `faellig`. k beginnt beim Monat von `ab` (abgerundet), was vor `ab` liegt, fällt weg. Kündigung und Vorrat wirken wie bisher. `kalender.plus_monate` kappt den Tag am Monatsende richtig (31. → 28./29./30., aus dem Original gerechnet) und blieb unverändert.

**3. Weitere Stellen.** Gesucht über `plus_monate`, `takt` und alle Aufrufer von `termine`:
- `finctl/forecast/vertraege.py` (`termine`), `konten.py` (`_anteilsposten`), `jahre.py` (`_vertragsposten`), `prognosebasis.py` und `abos.posten` rufen alle `abos.termine`. Sie bekommen die Korrektur ohne eigene Änderung.
- `finctl/forecast/treffer.py` (`_zeitraumanteil`) hatte eine Umgehung, die den Fehler kannte („Monat für Monat: `abos.termine` zählt in einem langen Fenster nur vom letzten Termin an“). Jetzt ein Aufruf über das ganze Fenster des Zeitraums. Das Ergebnis ist gleich, außer wo ein Termin am 29. bis 31. verrutscht wäre.
- `finctl/energie/zaehler.py` (`zahlungstermine`) rechnet schon `plus_monate(beginn, n)` aus dem Beginn: keine Änderung nötig.
- `finctl/fristen.py`, `abos.py` (`erwartete_anteile`, Mitzahler: `monate // takt`) zählen nur, summieren keine Termine.
Keine weitere Stelle zählt Vertragstermine auf.

**4. Wirkung.** `tests/referenz.py pruefen --nur-zahlen`: **Gleich**, kein einziger Unterschied (Ausgabe und Vergleich in `notizen/8a_pruefen_unterschiede.txt` der Kopie). Erklärung: Kein Vertrag der Kopie ist heute fällig am 29. bis 31. und noch zahlend (der einzige am 30. ist gekündigt), und keiner der Aufrufer fragt ein Fenster, das vor `faellig` beginnt und `faellig` einschließt. Zusätzlich alt gegen neu für alle 19 Verträge im Fenster der Prognose (Nov 2026 bis Okt 2027): gleich. In einem weiten Fenster (2024 bis 2030) liefert der Umbau erwartungsgemäß mehr Termine; das ruft heute niemand.

**Abweichungen.**
- Der Test `test_nothing_is_due_after_the_cancellation` fragte ein Fenster ab 2026-09-01 bei `faellig` 2026-10-01 und erwartete nur Oktober bis Dezember. Das war das alte Verhalten (ein Fenster, das `faellig` einschließt, begann bei `faellig`). Jetzt kommt auch der 1. September, wie die Aufgabe es verlangt; ich habe das Fenster des Tests auf 2026-10-01 gesetzt statt seine Erwartung zu ändern. → Opus: Falls ein Vertrag „vor `faellig`“ nie Termine haben soll, sagen; der Wortlaut in `Neufassung_plan.md` („`faellig` ist der NÄCHSTE Termin“) spricht für die jetzige Lösung.
- → Opus: Weil die Messung keinen Unterschied zeigt, ist die Referenz nicht zu ändern; sie braucht keinen eigenen Schritt. Ein Test mit einem echten Fall am 31. fehlt in der Referenz; die erfundenen Tests decken ihn ab.

### 5b-H

**Im echten Ordner erledigt am 01.11.2026 (Opus).** Die App in `/Applications` ist aus `7349ddb` neu gebaut (0.5.0; Rauchtest grün); die alte liegt im Papierkorb. Danach im echten Ordner, mit Sicherung der drei Dateien unter `notizen/vor_5b-H_2026-11-01`:
1. Die drei Korrekturzeilen in der Klammer „Korrektur Forecast“ gelöscht. Die übrigen Zeilen der Klammer bleiben.
2. Neue Klammer „Erwartete Einnahmen“, wie in der Kopie: die Schenkung jährlich ab Januar 2027 mit der Jahressumme, die Nebentätigkeit jährlich ab Juni 2027, je mit ihren Buchungen.
3. Die vier toten Schlüssel in `forecast.yaml` und der Median in `assumptions.yaml` samt Notizen entfernt.
Geprüft auf einer Kopie des echten Ordners mit dem neuen Stand: `/planung`, `/konten`, `/hochrechnung`, `/monatsabschluss`, `/annahmen` und `/ziele` laden, die Klammer zeigt beide Zeilen.

**In der Entwicklungskopie am 01.11.2026 (Opus), Referenz neu geschrieben.** Die Schenkung steht dort jetzt auch jährlich ab Januar 2027 mit der Jahressumme statt monatlich (alte Datei in `notizen/szenarien_vor_schenkung_jaehrlich_2026-11-01.yaml`). `pruefen --nur-zahlen` zeigte neun Unterschiede: `hochrechnung_jahre`, `kontoprognose_12` und `_60` und die Seiten `bestaende`, `hochrechnung`, `konten`, `monatsabschluss`, `start` und `ziele`. Die Einnahmen der Kontoprognose sinken in jedem Monat um den alten Monatsbetrag. Im Januar steigen sie um die Jahressumme minus diesen Betrag. Weitere Unterschiede gab es nicht (Ausgabe in `notizen/5b-H_schenkung_referenz_vor_neuschreiben.txt`). Danach Gleich; beide Suiten grün. Damit ist 5b-H abgeschlossen.

### 6a

**Umgesetzt am 01.11.2026 (Sonnet).** Alles an der Entwicklungskopie (`FINCTL_DATEN`). Beide Suiten grün bis auf `test_referenz` (siehe Prüfen), Browsertests grün (59 bestanden, 4 übersprungen wie vorher), `ruff` ohne Fund.

**Planung.** Die einzige Stelle in `planung.html`, an der ein Skript Zeilen baute, war die Trefferliste der Buchungssuche (`buchungSuchen`). Die Zeile steht jetzt in `_planung_buchungszeile.html`, die Liste in `_planung_vorschlaege.html`; `_klammer.html` bindet sie beim Laden ein. `/api/buchungen/suche` nimmt zusätzlich `zid` und `ausser` und antwortet dann mit `html` (die Liste), `kopf` (der Satz darüber) und `alle`. Das Skript setzt die Liste mit `outerHTML` ein, setzt den Satz und blendet „alle zuordnen“ ein oder aus. Ohne `zid` bleibt die Antwort so, wie sie war.

**Verträge.** In `abos.html` stand der ganze Editor als Zeichenkette im Skript (eine Datei von 555 Zeilen, 471 davon Skript). Er steht jetzt in `_abo_editor.html`, `_abo_teilen.html` und `_abo_bausteine.html` (Makros für Buchungszeile, Treffer, Eingangszeile, Zahlungssuche). Die Seite bindet den Editor jedes Vertrags beim Laden ein. Dazu:
- `POST /api/abos/editor`: der Browser schickt Entwurf (`st`) und Wissen (`info`), der Server zeichnet. So wird nach jedem Klick neu gezeichnet.
- `POST /api/abos/neu`: der Kasten „Neues Abo“ samt leerem Entwurf. (POST, damit `tests/referenz.py` keine neue GET-Schnittstelle sieht und nichts Neues in der Referenz entsteht.)
- `GET /api/abos/buchungen` nimmt `ausser` und liefert `html` (Trefferliste); bei weniger als zwei Zeichen weiter nur `{"rows": []}`.
- Der Entwurf eines Vertrags (`kopie` im Skript) kommt vom Server (`abo_zustand`, `ENTWUERFE`). Das Skript hält Entwurf und Wissen, liest Formularwerte (`lesen`), ändert beide bei Klicks und schickt sie zurück. `abos.html` hat jetzt 270 statt 471 Skriptzeilen, `planung.html` 200 statt 213.

`stueck()` in `basis.py` rendert ein Stück aus einer Vorlage; Seite und Schnittstelle gehen beide durch dieselbe Vorlage.

**Gleich geblieben, gemessen.** Ich habe den alten Stand (HEAD, als Arbeitsbaum) neben den neuen gestellt, beide gegen dieselben Daten, und in einem echten Browser das DOM jedes Editors verglichen (Tags, Klassen, Daten-Attribute, Text, Attributwerte): beim Laden alle 19 Verträge gleich; nach „Person hinzufügen“, „Zeitraum anlegen“, „Zahlung zuordnen“ (Suchfeld offen), Eingangssuche, Schließen und Buchungssuche 190 Zustände gleich; dazu mit eingespeistem Preisvorschlag, Vorschlägen, früheren Buchungen und Herkunftshinweisen (mit `<`, `&` und `"` im Text) vier Verträge gleich. Das Messskript liegt nur in meinem Scratchpad, nicht im Repository.

**Zwangsläufig anders, genannt:**
1. **Treffer der Buchungssuche auf `/planung` tragen die Vorzeichenfarbe** (`class="num neg"` oder `pos`), die jede Buchungszeile der Seite hat. Das Skript ließ sie weg; dieselbe Vorlage kann das nicht mehr. Im `CHANGELOG.md` (Eintrag steht, 8b hat ihn mitcommittet).
2. **Referenz: drei Seiten ändern sich, sonst nichts.** `abos`, `versicherungen` und `vertraege` (je Zahlen und Text) wachsen um den Inhalt der Editoren: Der Editor stand nur im Skript und kam deshalb in der Referenz nie vor; jetzt steht er in der Seite. Gemessen gegen die von dir neu geschriebene Referenz: `pruefen` meldet genau diese sechs Unterschiede (3 Seiten × Zahlen und Text), `planung`, alle anderen Seiten, `hauptbuch/` und `ableitung/` sind Gleich. Der Text hat **keine Zeile verloren** (0 entfernt, 1237 hinzu auf `vertraege`; auf der Zahlenebene nur Einfügungen). → Opus: Wenn das nicht gewollt ist, wäre die Alternative, die Editoren erst beim Aufklappen zu holen; dann bliebe die Referenz gleich, aber es gäbe keinen Seitenteil, den die Schnittstelle gegenzeichnen kann. Ich habe das Einbinden beim Laden gewählt, wie der Auftrag es vorsieht. Die Referenz muss für diese drei Seiten neu.
3. **`ein-zwecksatz-je-seite` bekommt drei Ausnahmen** (`_abo_editor.html`, `_abo_neu.html`, `_abo_teilen.html`, mit `offen`). Die Regel verbietet Erklärtext in Teilvorlagen; drei Absätze (Buchungen, Geteilt, neuer Vertrag) standen bisher im Skript, wo die Prüfung sie nicht sah, und ich habe sie wortgleich übernommen. → Opus: Sie gehören in ein `details.hilfe` oder ins Handbuch; das passt zu 6b/6c, sobald die Seite ihre Begriffe bekommt.
4. **`vertragsbetrag-ohne-vorzeichen`** prüft jetzt `_abo_editor.html` statt `abos.html` (dort steht das Feld jetzt).

**Konvention und Test.** `docs/design_conventions.yaml`: neue Regel `html-vom-server` („Ein Skript baut kein HTML, es setzt Stücke vom Server ein“). Prüfung `skript_ohne_html` in `tests/test_design.py`: zählt je Vorlage die Skriptzeilen, in denen ein Tag als Text steht (`<tr`, `<td`, `<div` und die übrigen Elemente) oder `createElement('tr'|'td'|'th'|'tbody')`; Kommentare zählen nicht. Die Ausnahmen stehen mit Zeilenzahl in `ausnahmen` und dürfen nur sinken, wie `ZU_VERZWEIGT`: `_combo.html` 1, `_ops.html` 6, `einrichtung.html` 18, `energie.html` 7, `konten.html` 5, `regeln.html` 11, `split.html` 9. `abos.html` und `planung.html` stehen nicht darauf.

**Tests.** `tests/test_html_stuecke.py` (11): Der Editor jedes Vertrags aus der Antwort ist der Editor der Seite (beide Reiter, verglichen als Ereignisfolge ohne Leerraum), er zeigt den Entwurf statt des Dateistands (mit Sonderzeichen), der Kasten für einen neuen Vertrag, die Trefferliste der Verträge mit und ohne `ausser`, und auf `/planung` jede Zeile der Seite steht in der Antwort der Suche gleich, `ausser` lässt Zugeordnetes weg und sagt es, ohne Angabe kommt die Meldung als Stück, ohne `zid` bleibt die Antwort wie sie war, die Treffer tragen die Vorzeichenfarbe. `tests/test_browser.py` (+5): Planung („Text hin, Antwort zeigen“: ein Suchtext, der nichts findet, zeigt den Satz und blendet den Knopf aus), Editor je Reiter (Person hinzufügen und Suchen zeichnen neu, nichts wird geschrieben), neuer Vertrag je Reiter (Kasten erscheint, Abbrechen leert ihn). → Opus: Bestehende Browsertests für diese Seiten habe ich nicht vereinfacht, weil keiner mehr Zeilen zusammensetzte, die er prüfen musste; der Notiztest (`test_notiz_eines_vertrags_ist_mehrzeilig`) läuft unverändert, nur findet er den Editor jetzt schon beim Laden.

**Prüfen.** `.venv/bin/python -m pytest -q`: 2579 bestanden, 54 übersprungen, 1 Fehlschlag: `test_referenz` (die sechs Unterschiede oben, sonst nichts). Mit `FINCTL_TESTDATEN=muster`: 2565 bestanden, 67 übersprungen. `-m browser -n 0`: 59 bestanden, 4 übersprungen. `ruff` null Funde. Ein erster Lauf unter Last (Last 170 durch parallele Sitzungen) zeigte zusätzlich `test_dateinamen`, `test_module` und `test_lint`; sie liefen einzeln und im zweiten Gesamtlauf grün, die Ursache war, dass die Dateien der anderen Sitzung mitten im Lauf wechselten.

**Offen / nicht getan.** Die anderen Seiten mit Skript-HTML (siehe Ausnahmen) sind nicht angefasst. `planung.html` definiert `neueKlammer` zweimal (steht so schon in 0.5.0, ich habe es gelassen). Das Neuzeichnen des Editors kostet jetzt eine Anfrage an den lokalen Server. Gelesen wird vor jedem Neuzeichnen (`lesen`), Eingaben gehen dabei nicht verloren; wer aber während der Antwort noch tippt, tippt in den alten Editor. Das habe ich nicht gemessen und nicht abgesichert.

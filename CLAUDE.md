# finance

Lokales Finanzwerkzeug: Python 3.12, SQLite, Typer-CLI `finos`, FastAPI-Dashboard.
Bis 0.6 hieß das Werkzeug `finctl`; `finctl …` und die Einstellungen `FINCTL_…`
gelten noch eine Weile, mit Hinweis (`finos/umgebung.py`, `alter_name` in `finos/cli.py`).
Start: `.venv/bin/finos serve`, dann http://127.0.0.1:8765.

## Feste Rahmen

- Alles bleibt lokal. Daten verlassen den Rechner nur auf ausdrückliche Wahl
  des Haushalts (ADR 0002): Er fügt eine Vorlage selbst in ein Modell ein oder
  bindet `finos mcp` an ein Modell seiner Wahl. Die App selbst sendet nichts.
  Was ein Modell schreiben will, ist ein Vorschlag, den der Haushalt in der App
  übernimmt. Eine Ausnahme ist die Erinnerung zum Monatsabschluss: sie schickt nur einen
  generischen Text, ohne Beträge und Namen, über den Push-Dienst des Browserherstellers (ADR 0003).
- Parser und Betrieb laufen ohne KI. KI schreibt nur Regeln und Code.
- Geld in Cent, negativ = raus, positiv = rein.
- Handentscheidungen leben in `config/*_custom.yaml` und `config/overrides.yaml`,
  nie nur in der Datenbank.
- Persönliches steht nur in `config/`: keine echten Namen, Verträge, Anbieter
  oder Beträge in Code, Tests, Kommentaren und Vorlagen. Testdaten sind erfunden.
  Grund: Das Werkzeug soll später anderen dienen, und alles, was jetzt im Code
  landet, muss dann einzeln wieder heraus.
- Module bauen Pfade nicht selbst, sondern nehmen sie aus `finos/pfade.py`:
  `CONFIG_DIR`, `DATA_DIR`, `STATEMENTS_DIR`, `DB_PATH`. Dort hängt alles an
  einer Wurzel, dem Datenordner (`finos ort` sagt, welcher und warum).
  `config/` und `data/` liegen nicht im Repository. Ohne Angabe gilt die Vorgabe des
  Systems; `FINOS_DATEN` stellt sie um. Wo der Alltag liegt, steht unter
  „Betrieb und Datenordner“. `tests/test_pfade.py` hält die Zahl der eigenen Pfade auf null.
- Beide Regeln gehören zum Plan, das Werkzeug später weiterzugeben:
  `docs/Generalization_plan.md`.

## Nutzer, Zugang und Eigentum (Regel für alle Apps)

Seit dem 01.12.2026 gilt für Nutzer, Zugang zu Apps und Eigentum an Daten
eine gemeinsame Regel für rezepte, Rezeptologie, Bindung und finos:
`../homeserver/docs/access.md` (Repository `homeserver`). Kurz: ein
Anmeldedienst für alle Apps (OIDC), Gruppen `app-finos-user`,
`-superuser`, `-admin`, Rechte addieren sich, jeder Datensatz gehört einem
Nutzer oder einer Gruppe (z. B. dem Haushalt), nichts ist sichtbar, was
nicht freigegeben ist. Admin betreibt die App, liest aber keine fremden
Finanzdaten.

Für finos gilt seit dem 02.12.2026 (Schritt 4b, Zweig `zugang-anbindung`):
- Die Anmeldung kommt vom gemeinsamen Baustein `zugang` (Rad in `vendor/`, mit
  `SHA256SUMS`, geprüft von `tests/test_vendor.py` und beim Bau des Images). Drei Arten:
  kein Login, eigene Passwörter (beides wählt der Startbildschirm beim ersten Start eines
  leeren Ordners), Pocket ID (nur per Einstellung `FINOS_LOGIN=pocket-id`, `FINOS_OIDC_*`,
  `FINOS_PUBLIC_URL`). Die Tabellen `zugang_*` liegen im Hauptbuch (`finos/anmeldung.py`).
- Das alte Haushaltspasswort wandert beim ersten Start in einen lokalen Nutzer („Ich“, alle
  Rollen) und gilt weiter; `server.yaml` behält nur `host` und `port` (Kopie:
  `server.yaml.vor-zugang`). Ein Ordner mit Daten und ohne Passwort bekommt „kein Login“.
- **Kein Besitzer je Zeile, keine Gruppe `household`:** wer die Rolle `user` hat, sieht den
  ganzen Datenordner. Nach `../homeserver/docs/adr/0007-finos-zeilenrechte.md` soll jede
  Person eine eigene Instanz bekommen; das ist nicht gebaut, bis dahin hat nur eine Person
  Zugang. Kommt eine Sicht je Person, wird das Datenmodell
  gesamt umgebaut und migriert (Entscheidung vom 02.12.2026).
- Die eine Zugriffsfunktion ist `finos/zugriff.py`: `lesen`/`aendern` (user, superuser),
  `verwalten` (superuser), `betrieb` (admin, nie Finanzdaten), `angemeldet`, `offen`. Eine neue
  Route ist ohne Eintrag eine Finanzseite; Pflege und Betrieb stehen dort in der Tabelle, und
  `tests/test_zugriff.py` prüft jede Route gegen jede Rolle.
- Hinter dem Proxy zusätzlich `FINOS_ONLY_THIS_COMPUTER=1` nur, wenn der Container „kein
  Login“ hat; sonst verweigert `finos serve` 0.0.0.0 ohne Anmeldung.

## Betrieb und Datenordner

Seit dem 04.12.2026 läuft der Alltag als Container im Repository `homeserver`
(`../homeserver/docker-compose.yml`, Dienst `finos`), Anmeldung über Pocket ID.
Die echten Daten liegen in `../homeserver/data/finos`. Neuer Stand nach einem
Merge auf `main`: dort `docker compose up -d --build finos`.

Die Push-Erinnerung liest zwei Umgebungsvariablen: `FINOS_PUSH_KONTAKT` setzt den Kontakt im
VAPID-Schlüssel, sonst gilt `FINOS_PUBLIC_URL`; ohne eines von beiden wird nichts gesendet
(nie an localhost). `FINOS_ERINNERUNG=0` schaltet die Schleife aus, etwa für Tests und eine
zweite Instanz. Schlüssel, Abos und der Block kommen aus dem Paket `melden` (ADR 0003).

Dieser Checkout findet die echten Daten nicht von selbst: Ohne `FINOS_DATEN`
laufen die Tests auf dem Musterhaushalt, und `tests/test_leck.py` wie die
Namensprüfung werden übersprungen. Vor einem Push deshalb einmal auf einer
**Kopie** (nie auf dem Ordner des Containers) prüfen:

```bash
K=$(mktemp -d) && cp -R ../homeserver/data/finos/config ../homeserver/data/finos/data "$K"/ && FINOS_DATEN="$K" .venv/bin/python -m pytest -q tests/test_leck.py tests/test_namen.py; rm -rf "$K"
```

Scheitert der Test, nennt seine Ausgabe echte Werte.

## Oberfläche

**Vor jeder Änderung an `finos/web/templates/` `docs/design_conventions.yaml` lesen.**
Dort steht, wie Datumsfelder, Beträge, Farben, Konten, Überschriften, Hinweise,
Suchfelder, Speichern und Texte in dieser App aussehen — mit Begründung.
Eine neue Konvention wird dort eingetragen, nicht nur im Code.
`tests/test_design.py` prüft, was sich maschinell prüfen lässt.

Die Seiten liegen in `finos/web/routen/`, je Seitengruppe ein Modul mit
eigenem `APIRouter`. `finos/web/server.py` hält nur noch App, Anmeldung und
das Zusammenhängen; geteilte Bausteine stehen in `finos/web/basis.py`.

## Tests

`zugang`, `gefuehl` und `melden` liegen nur in `vendor/`. Frische Umgebung:
`pip install vendor/*.whl -e ".[dev]"`.

`.venv/bin/python -m pytest -q` — alle grün, vor jedem Commit. Zwischendurch
`-m "not langsam"`: Sekunden statt Minuten. Die Tests laufen parallel und in einer
Kopie der Daten (`tests/conftest.py`); nichts davon schreibt in `config/` oder `data/`.

Die Browsertests (`tests/test_browser.py`) laufen nicht mit, sondern allein:
`.venv/bin/python -m pytest -m browser -n 0`, vor jedem Commit, der Vorlagen,
Routen oder Skripte ändert. Im parallelen Lauf hingen sie.

`FINOS_TESTDATEN=muster` laesst dieselbe Suite auf dem erfundenen Haushalt in
`tests/musterhaushalt/` laufen; ohne `config/` im Projekt geschieht das von
selbst. Beide Laeufe muessen gruen sein. Ein Test nennt deshalb kein Konto,
keinen Kredit und keinen Betrag, sondern liest sie aus `config/` -- Muster:
`_rolle` und `_bindung_im_abschnitt` in `tests/test_web.py`. Braucht ein Test
etwas, das der Musterhaushalt nicht hat, gehoert es dorthin.

`tests/referenz.py pruefen` baut aus `config/` und den Auszuegen neu und vergleicht
Hauptbuch und Seiten mit `data/referenz/`. Ein Umbau darf daran nichts aendern.
Aendert sich ein Ergebnis mit Absicht, wird die Referenz in einem EIGENEN Schritt
neu geschrieben (`schreiben`, die alte wandert nach `data/referenz_archiv/`).

Die Referenz vergleicht jede Seite zweimal: ihre **Zahlen** streng, ihren
**Text** getrennt (`ZAHLEN …` und `TEXT …` in der Ausgabe). Ein Umbau, der Text
mit Absicht ändert, wird mit `tests/referenz.py pruefen --nur-zahlen` gegen die
alte Referenz gemessen, bevor die Textebene neu geschrieben wird.

`tests/test_umbenennung.py` benennt in einer Kopie jedes Konto, Objekt und jeden
Kredit um und baut neu: alle Zahlen müssen gleich bleiben. Dazu ein Test, dass
keine Kennung aus `config/` als Text in `finos/` steht (ohne `ingest/`, dessen
Leser nach Banken heißen); `BEKANNT` dort darf nur kürzer werden.

`tests/test_browser.py` führt die Skripte der Vorlagen in einem echten Browser
aus (Playwright, das Chrome des Systems; ohne `pytest-playwright` wird die Datei
übersprungen). Sie sichert `config/` und das Hauptbuch und stellt sie zurück.
Skripte rechnen nichts: `tests/test_rechnen_im_browser.py` verbietet `parseFloat`,
`toFixed` und `* 100`; Beträge gehen als Text (`<feld>_text`) an den Server, der
sie mit `parse_eingabe_betrag` liest. Dateien in `config/` schreibt eine Seite nur
über `finos/dateien.py`, damit Speichern ohne Änderung nichts verändert.

Darin läuft `ruff` mit (`tests/test_lint.py`): null Funde, nicht „wenige".
Was geduldet wird, gehört mit Begründung in `[tool.ruff.lint]` in
`pyproject.toml`, nicht in eine Ausnahmeliste im Test.

`tests/test_namen.py` steht seit dem 23.09.2026 bei **null Fundstellen** und
ist damit eine Sperre, keine Ratsche: Jede neue Stelle mit einem echten Namen
lässt ihn umfallen, es gibt keinen Restposten mehr, in dem sie untergeht.
Braucht ein Test eine Kennung, liest er sie zur Laufzeit aus `config/` --
Muster: `_ein_objekt` in `tests/test_web.py`, `_geteilte_regeln` in
`tests/test_rules.py`.

Die Liste der Namen steht in `config/verbotene_namen.yaml` im Datenordner,
nicht im Repository -- sie besteht aus genau den Namen, die sie verbietet.
`tests/test_leck.py` nimmt das Hauptbuch selbst als Liste: keine Gegenpartei,
kein Betrag mit Cent, keine lange Nummer aus `config/` und niemand, der einen
Anteil traegt, darf im Code, in Tests oder Doku stehen -- und auch kein Stand
und keine Monats- oder Jahressumme, die aus dem Hauptbuch folgt, und kein
Verwandter. Beispiele sind erfunden und rund, und das ist geprueft: In Code und
Doku haben Betraege ab 10 Euro glatte Cent und ab 1.000 glatte Hunderter.
Befunde und Notizen mit echten Zahlen gehoeren nach `notizen/` im Datenordner,
nicht in einen Kommentar -- dort fallen sie beim Weitergeben mit raus.

`ZU_VERZWEIGT` in `tests/test_lint.py` führt die Funktionen mit einem
Verzweigungsgrad über 10. Die Liste darf kürzer werden und nichts
dazubekommen — wie `ausnahmen`/`offen` in `docs/design_conventions.yaml`.

## Parallele Sessions
- Memory-Repo: `~/dev/_memory/finos` (tasks/, decisions/, alerts/, LIMITS.md, lessons.md; Board: `head -2 tasks/T-*.md`).
- Rollen: `/parallel-sessions plan|dispatch|work|integrate`.
- Der Haupt-Checkout wird nicht von Hand bearbeitet (muss für `merge --ff-only` sauber bleiben).
- `main` ist immer grün; der Gesamttest steht in `LIMITS.md`.

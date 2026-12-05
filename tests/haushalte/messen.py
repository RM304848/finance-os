"""Was die App fuer einen Haushalt ohne Ueberblick von selbst schafft.

Je Haushalt aus `lagen.py`: ein leerer Datenordner, `finos init` wie beim
ersten Start, dann die Konten und zwei Jahre Auszuege, dann einlesen. Keine
eigene Regel -- nur, was mitgeliefert wird. Gemessen wird:

1. **Zuordnung:** wie viele Buchungen offen bleiben, und welche Gegenparteien
   dahinter stehen.
2. **Fremde Woerter:** welche Seite Begriffe zeigt, die zu diesem Haushalt
   nicht passen -- einmal mit der Basis allein (wie nach dem ersten Start),
   einmal mit allen Modulen.

    python tests/haushalte/messen.py                  # alle drei
    python tests/haushalte/messen.py familie rentner  # nur diese

Jeder Haushalt laeuft im eigenen Prozess: finos liest FINOS_DATEN beim Import.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

HIER = Path(__file__).resolve().parent
PROJEKT = HIER.parent.parent
MONATE = 24

#: Begriffe, die eine Lebenslage voraussetzen. Gezaehlt wird, wo sie stehen.
FREMD = ("FIRE", "Barista", "Teilzeit", "Anlage V", "Vermiet", "Mieteinnahme", "Objekt",
         "PKV", "Privatversichert", "Wendepunkt", "Partner", "Depot", "Rentenlücke",
         "Gehalt", "Anschlussfinanzierung", "Kredit")


# ------------------------------------------------------------------ Auszuege

def _monat(heute: date, verschiebung: int) -> date:
    n = heute.year * 12 + heute.month - 1 + verschiebung
    return date(n // 12, n % 12 + 1, 1)


def _tag(monat: date, tag: int) -> date:
    import calendar
    return monat.replace(day=min(tag, calendar.monthrange(monat.year, monat.month)[1]))


def _de(cents: int) -> str:
    vor = "-" if cents < 0 else ""
    euro, cent = divmod(abs(cents), 100)
    return f"{vor}{euro:,}".replace(",", ".") + f",{cent:02d}"


def _ing(konto, inhaber: str, zeilen, saldo: int, von: date, bis: date) -> tuple[str, int]:
    kopf = ["Umsatzanzeige;Datei erstellt am: 01.01.2000 08:00", "",
            f"IBAN;{konto.iban}", f"Kontoname;{konto.name}", "Bank;Beispielbank",
            f"Kunde;{inhaber}", f"Zeitraum;{von:%d.%m.%Y} - {bis:%d.%m.%Y}", "",
            ("Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;"
             "Buchungstext;Verwendungszweck;Saldo;Währung;Betrag;Währung")]
    rumpf = []
    for tag, gegen, art, zweck, betrag, _iban in zeilen:
        saldo += betrag
        d = tag.strftime("%d.%m.%Y")
        rumpf.append(f"{d};{d};{gegen};{art};{zweck};{_de(saldo)};EUR;{_de(betrag)};EUR")
    return "\n".join(kopf + rumpf) + "\n", saldo


def _volksbank(konto, zeilen, saldo: int) -> tuple[str, int]:
    kopf = ("Bezeichnung Auftragskonto;IBAN Auftragskonto;BIC Auftragskonto;"
            "Bankname Auftragskonto;Buchungstag;Valutadatum;Name Zahlungsbeteiligter;"
            "IBAN Zahlungsbeteiligter;BIC (SWIFT-Code) Zahlungsbeteiligter;Buchungstext;"
            "Verwendungszweck;Betrag;Waehrung;Saldo nach Buchung;Bemerkung;Kategorie;"
            "Steuerrelevant;Glaeubiger ID;Mandatsreferenz")
    rumpf = []
    for tag, gegen, art, zweck, betrag, iban in zeilen:
        saldo += betrag
        d = tag.strftime("%d.%m.%Y")
        rumpf.append(f"{konto.name};{konto.iban};GENODEF1XXX;Musterbank eG;{d};{d};{gegen};"
                     f"{iban};;{art};{zweck};{_de(betrag)};EUR;{_de(saldo)};;;;;")
    return "\n".join([kopf, *rumpf]) + "\n", saldo


def auszuege(haushalt, ordner: Path, heute: date) -> None:
    saldo = {k.id: k.anfang for k in haushalt.konten}
    for n in range(-MONATE, 1):
        monat = _monat(heute, n)
        roh = haushalt.buchungen(monat, heute, random.Random(monat.toordinal()))
        for konto in haushalt.konten:
            zeilen = sorted(((_tag(monat, z[0]), *z[1:]) for z in roh.get(konto.id, [])),
                            key=lambda z: z[0])
            zeilen = [z for z in zeilen if z[0] < heute]
            if not zeilen:
                continue
            if konto.profil == "ing_csv":
                bis = min(_tag(monat, 31), date.fromordinal(heute.toordinal() - 1))
                text, saldo[konto.id] = _ing(konto, haushalt.inhaber, zeilen, saldo[konto.id],
                                             monat, bis)
            else:
                text, saldo[konto.id] = _volksbank(konto, zeilen, saldo[konto.id])
            ziel = ordner / konto.id
            ziel.mkdir(parents=True, exist_ok=True)
            (ziel / f"{monat:%Y-%m}.csv").write_text(text, encoding="utf-8")




# ------------------------------------------------------------------ Messen

def _sichtbar(html: str) -> str:
    html = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _seiten(cl, module) -> dict[str, dict[str, int]]:
    """Je Seite der Navigation: Status und welche fremden Woerter wie oft."""
    from finos.web import rahmen

    ziele = ["/"] + [link["href"] for g in rahmen.gruppen(module.aktive())
                     for link in g["links"]]
    aus: dict[str, dict] = {}
    for ziel in dict.fromkeys(ziele):
        antwort = cl.get(ziel)
        text = _sichtbar(antwort.text)
        woerter = {w: text.count(w) for w in FREMD if w in text}
        aus[ziel] = {"status": antwort.status_code, "woerter": woerter}
    return aus


def einer(name: str, ziel: Path) -> dict:
    """Im eigenen Prozess, FINOS_DATEN steht schon auf `ziel`."""
    sys.path.insert(0, str(HIER))
    from lagen import ALLE

    haushalt = ALLE[name]
    heute = date.today()

    from typer.testing import CliRunner

    from finos.cli import app

    lauf = CliRunner().invoke(app, ["init", "--json"])
    if lauf.exit_code:
        raise SystemExit(f"init scheiterte:\n{lauf.output}")
    from finos import konten, ops
    from finos.ledger import db as ledger
    from finos.pfade import DB_PATH

    conn = ledger.connect(DB_PATH)
    try:
        # Wie in der Einrichtung: erst die Konten, dann die Auszuege in ihre Ordner.
        for k in haushalt.konten:
            konten.anlegen(conn, {"id": k.id, "display_name": k.name,
                                  "institution": "Beispielbank", "account_type": k.art,
                                  "iban": k.iban, "ingest_mode": "parsed",
                                  "parser_profile": k.profil,
                                  "dispo_threshold_cents": k.dispo})
        auszuege(haushalt, ziel / "data" / "statements", heute)
        bericht = ops.update(conn)
        conn.commit()
        gesamt = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        offen = conn.execute(
            "SELECT counterparty, amount_cents FROM v_review_queue").fetchall()
        kategorien = conn.execute(
            "SELECT s.mgmt_category_id, COUNT(*) FROM splits s "
            "WHERE s.mgmt_category_id IS NOT NULL GROUP BY 1 ORDER BY 2 DESC").fetchall()
    finally:
        conn.close()
    je_gegen = Counter(str(g) for g, _ in offen)
    summe_offen = sum(abs(b) for _, b in offen)

    import tempfile as _t

    from fastapi.testclient import TestClient

    from finos import anmeldung, module
    from finos.web import auth
    auth.PFAD = Path(_t.mkdtemp()) / "server.yaml"
    from finos.web.server import app as web

    anmeldung.zugang().set_mode("none", name="Probe")
    cl = TestClient(web, raise_server_exceptions=False)
    basis = _seiten(cl, module)
    module.setzen({m.id: True for m in module.MODULE})
    alle = _seiten(cl, module)
    return {"haushalt": name, "ok": bericht["ok"], "probleme": bericht.get("problems"),
            "buchungen": gesamt, "offen": len(offen), "offen_euro": summe_offen // 100,
            "offen_nach_gegenpartei": je_gegen.most_common(),
            "kategorien": [tuple(k) for k in kategorien], "basis": basis, "alle_module": alle}


def bericht(e: dict) -> str:
    z = [f"## {e['haushalt']}", "",
         f"{e['buchungen']} Buchungen, **{e['offen']} offen** "
         f"({100 * e['offen'] // max(e['buchungen'], 1)} %, "
         f"{e['offen_euro']:_} Euro bewegt)".replace("_", "."), ""]
    if not e["ok"]:
        z += [f"Einlesen nicht sauber: {e['probleme']}", ""]
    z += ["Offen nach Gegenpartei:", ""]
    z += [f"- {g} ({n})" for g, n in e["offen_nach_gegenpartei"]]
    for stufe, titel in (("basis", "Basis allein"), ("alle_module", "alle Module")):
        z += ["", f"Seiten, {titel}:", ""]
        for seite, s in e[stufe].items():
            if s["status"] != 200 or s["woerter"]:
                w = ", ".join(f"{k} {v}" for k, v in s["woerter"].items())
                z.append(f"- `{seite}` {s['status']}: {w}")
    return "\n".join(z) + "\n"


def main() -> None:
    if sys.argv[1:2] == ["--einer"]:
        print("###" + json.dumps(einer(sys.argv[2], Path(sys.argv[3])), ensure_ascii=False))
        return
    sys.path.insert(0, str(HIER))
    from lagen import ALLE

    namen = sys.argv[1:] or list(ALLE)
    for name in namen:
        ziel = Path(tempfile.mkdtemp(prefix=f"finos-{name}-"))
        umgebung = {**{k: v for k, v in os.environ.items() if not k.startswith("FINOS_")},
                    "FINOS_DATEN": str(ziel), "FINOS_KEIN_BROWSER": "1"}
        lauf = subprocess.run([sys.executable, __file__, "--einer", name, str(ziel)],
                              cwd=PROJEKT, env=umgebung, capture_output=True, text=True,
                              check=False)
        if lauf.returncode:
            print(f"## {name}\n\nFEHLER\n{lauf.stdout[-3000:]}\n{lauf.stderr[-3000:]}")
            continue
        ergebnis = json.loads(lauf.stdout.split("###", 1)[1])
        (ziel / "messung.json").write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
        print(bericht(ergebnis))
        print(f"(Datenordner: {ziel})\n")


if __name__ == "__main__":
    main()

"""Ziele: anlegen, messen, umbenennen, sortieren."""

from __future__ import annotations

from datetime import date

import yaml
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from finctl import bestaende
from finctl import notizen as _notizen
from finctl import person as _person
from finctl.dateien import schreiben_wenn_geaendert, yaml_lesen
from finctl.forecast import jahre as _jm
from finctl.forecast import rentenluecke as _rl
from finctl.forecast import ziele as _ziele
from finctl.web.basis import (
    CONFIG_DIR,
    TEMPLATES,
    _slug,
    conn,
)

router = APIRouter()


def _lesen(name: str) -> dict:
    """Eine Datei aus `config/`, leer wenn es sie nicht gibt."""
    pfad = CONFIG_DIR / name
    return (yaml_lesen(pfad) or {}) if pfad.exists() else {}


@router.get("/ziele", response_class=HTMLResponse)
def ziele(request: Request):
    """Declared targets and what is actually saved against them.

    The editable limits that used to sit below are gone. Every one of them was
    either a second way to say something a goal already says, or an editor
    that wrote to the wrong place:

    * Tagesgeld target and money owed to others are goals now, with a
      progress bar each. Keeping a second numeric field for them meant two
      sources for one figure and a silent drift between them.
    * The two percentage targets drove a SECOND Barista FIRE definition that
      never touched the bar.
    * The Dispo fields wrote accounts.dispo_threshold_cents, which
      `_floor_for` consults LAST and `finctl init` overwrites. Typing a number
      there did nothing visible and was gone by the next import. Konten writes
      the same limit to `settings`, where it survives, and shows it back.
    * The salary floor is a planning input, not a target, and now lives with
      the scenarios.
    """
    goals = _ziele.merge_edits(_lesen("goals.yaml"), _lesen("ziele_custom.yaml"))
    today = date.today()
    c = conn()
    try:
        merged = bestaende.zusammenfuehren(
            c, _lesen("balances.yaml"), _lesen("balances_custom.yaml").get("overrides"))
        # Der Horizont folgt dem spaetesten Stichtag, statt die Ziele auf ihn
        # zurechtzustutzen -- und reicht bis ins erste volle Rentenjahr, aus
        # dem die Rentenluecke ihren Bedarf nimmt.
        #
        # Beide Tempi aus EINEM Einlesen: sie unterscheiden sich nur in der
        # Basis, und jedes weitere Lesen kostete ein Vielfaches einer Rechnung.
        je_tempo = _jm.eingaben_je_tempo(
            c, opening_cents=_ziele.liquid_cents(merged),
            toepfe=_ziele.toepfe(merged),
            depot_gewinn_cents=_ziele.depot_gewinn(merged),
            puffer_cents=_ziele.puffer_cents(goals),
            policen_je_konto=_ziele.policen_je_konto(merged),
            tagesgeld_je_konto=_ziele.tagesgeld_je_konto(merged))
        ende = max([2045, *_ziel_jahre(goals), *_rentenjahr()])
        lauf = _jm.rechnen(je_tempo["schnitt"], end_year=ende)
        lauf_juengst = _jm.rechnen(je_tempo["juengst"], end_year=ende)
        goals, luecke = _rl.mit_ziel(goals, lauf, je_tempo["schnitt"])
        fortschritt = _ziele.progress(goals, merged, today=today)
        schnitt = je_tempo["schnitt"]
        saetze = _ziele.saetze_aus(schnitt.annahmen, schnitt.policen)
        targets = [_karte(prog, goals, luecke, today,
                          _ziele.rate_mit_rendite(prog, merged, saetze, today))
                   for prog in fortschritt]
        _hochrechnung_anhaengen(targets, fortschritt, lauf, lauf_juengst)
        # Der Crossing Point: ab wann laufendes Einkommen OHNE Gehalt den
        # laufenden Bedarf deckt.
        #
        # Eine andere Frage als die Ziele darueber, und keine ersetzt die
        # andere: ein Zielbetrag sagt, ob man aufhoeren KANN -- Kapital, das
        # sich verzehren laesst --, der Crossing Point sagt, ab wann man nicht
        # mehr MUSS. Man kann das eine erreichen und das andere nie.
        naechstes = lauf.years[1].year if len(lauf.years) > 1 else lauf.base_year
        kreuzung = {
            "jahr": lauf.crossing_year,
            "jetzt": lauf.coverage_pct(naechstes),
            "jetzt_jahr": naechstes,
            "ende": lauf.coverage_pct(lauf.years[-1].year),
            "endjahr": lauf.years[-1].year,
        }
        kontenamen = {r["id"]: (r["display_name"] or r["id"]) for r in c.execute(
            "SELECT id, display_name FROM accounts")}
    finally:
        c.close()
    arten = _basis_arten(merged)
    _basis_beschriften(targets, merged, arten, kontenamen)
    fenster = je_tempo["schnitt"].monat.fenster
    return TEMPLATES.TemplateResponse(request, "ziele.html",
                                      {"targets": targets, "kreuzung": kreuzung,
                                       "horizont_jahr": lauf.years[-1].year,
                                       "basis_arten": arten,
                                       "tempo_schnitt": _jm.tempo_text("schnitt", fenster),
                                       "tempo_juengst": _jm.tempo_text("juengst", fenster),
                                       # Die Rentenluecke ist immer ein Ziel;
                                       # ohne Geburtsdatum sagt die Seite, was fehlt.
                                       "rentenluecke_fehlt": luecke is None})


def _karte(prog, goals: dict, luecke, today: date, zweite) -> dict:
    """Die Zeile eines Ziels: was es ist und wie weit der Balken ist.

    `zweite` ist die Rate mit Rendite oder None. Ihre Herleitung bleibt leer,
    wo es keine zweite Rate gibt -- daran erkennt die Vorlage, dass sie fehlt,
    und von "der Bestand reicht" (Rate None, Herleitung da) unterscheidet sie sich.
    """
    declared = next((g for g in (goals.get("ziele") or [])
                     if g.get("id") == prog.goal_id), {})
    return {
        "id": prog.goal_id, "notiz": declared.get("notiz") or "",
        "eigen": bool(declared.get("eigen")), "fest": bool(declared.get("fest")),
        "rechenweg": luecke.rechenweg if declared.get("fest") and luecke else [],
        "name": prog.name, "have": prog.have_cents,
        "basis": prog.basis, "basis_text": prog.basis_text,
        "ohne_wert": list(prog.ohne_wert), "abzug": prog.abzug_cents,
        "covered": prog.covered_cents, "uncovered": prog.uncovered_cents,
        "target": prog.target_cents, "pct": prog.pct,
        "due": prog.due.isoformat() if prog.due else None,
        "monthly": prog.monthly_needed_cents(today),
        "mit_rendite": zweite.cents if zweite else None,
        "mit_rendite_satz": zweite.satz if zweite else None,
        "mit_rendite_herleitung": list(zweite.herleitung) if zweite else [],
    }


def _hochrechnung_anhaengen(targets: list[dict], fortschritt: list, lauf, lauf_juengst) -> None:
    """Die Hochrechnung neben den Fortschritt. ZWEI Fragen, zwei Zahlen:
    der Balken sagt, was heute da ist, die Hochrechnung, wo es am
    Stichtag steht, wenn die Regeln halten.

    Beide zu zeigen ist der Punkt. Nur der Balken beantwortet nicht, ob
    man ankommt -- 11,6 % bei neunzehn Jahren Laufzeit sagt fuer sich
    genommen nichts. Nur die Hochrechnung verleitet dazu, ein kaum
    begonnenes Depot fuer halb fertig zu halten. Welches Ziel eine
    Hochrechnung bekommt und wie sie gemessen wird, steht bei
    `ziele.hochgerechnet`.
    """
    for t, prog in zip(targets, fortschritt, strict=True):
        h = _ziele.hochgerechnet(lauf, prog)
        if h is None:
            t["projiziert"] = t["projiziert_jahr"] = t["juengst"] = None
            t["projiziert_pct"] = 0.0
            continue
        t["projiziert"], t["projiziert_jahr"], t["projiziert_pct"] = h.cents, h.jahr, h.pct
        # Gegen denselben Zielbetrag: auch der der Rentenluecke, die ihr
        # Kapital aus dem Bedarf der Schnitt-Rechnung nimmt.
        hj = _ziele.hochgerechnet(lauf_juengst, prog)
        t["juengst"] = {"projiziert": hj.cents, "pct": hj.pct} if hj else None


def _basis_arten(merged: dict) -> list[dict]:
    """Woraus eine Basis bestehen KANN: die Arten, die der Haushalt hat."""
    arten, gesehen = [], set()
    for row in merged["balances"]:
        art = _ziele.art(row.get("kind"))
        if art and art not in gesehen:
            gesehen.add(art)
            arten.append({"id": art,
                          "label": "alle " + _ziele.BASIS_LABEL.get(art, art)})
    return arten


def _basis_beschriften(targets: list[dict], merged: dict, arten: list[dict],
                       kontenamen: dict[str, str]) -> None:
    """Statt der Kennungen die Namen, die die Seite sonst zeigt.

    Die Konten heissen im Dashboard anders als in balances.yaml -- dort
    steht die Kennung, hier soll der Anzeigename stehen. Ein Haken, den man
    setzt, muss so heissen wie das, was man meint.

    Einzelne Positionen bleiben in goals.yaml moeglich und werden richtig
    gerechnet -- die SEITE bietet sie nur nicht an. Zwoelf Haken fuer eine
    Frage, die mit fuenf beantwortet ist, sind keine bessere Bedienung.
    Und ein Notgroschen ist oft "diese vier Konten" und nicht "alles
    Tagesgeld": die Basis darf aus beidem bestehen.
    """
    beschriftung = {
        str(row.get("account_id") or row.get("name") or "").lower():
        (kontenamen.get(str(row.get("account_id") or "").lower())
         or row.get("name") or row.get("account_id"))
        for row in merged["balances"] if row.get("account_id") or row.get("name")}
    beschriftung.update({a["id"]: a["label"].removeprefix("alle ") for a in arten})
    for t in targets:
        if t["basis"]:
            t["basis_text"] = " + ".join(beschriftung.get(k, k) for k in t["basis"])


#: Kennungen, die /api/ziel nicht bearbeitet: keine -- oder die gerechnete
#: Rentenluecke, die sonst als eigenes Ziel ein zweites Mal entstuende.
_ID_FEHLER = {"": "id fehlt",
              "rentenluecke": "Die Rentenlücke wird gerechnet, nicht eingetragen"}


def _ziel_jahre(goals: dict) -> list[int]:
    return [int(str(g["stichtag"])[:4]) for g in goals.get("ziele") or []
            if g.get("stichtag")]


def _rentenjahr() -> list[int]:
    """Das erste volle Rentenjahr -- bis dorthin muss die Rechnung reichen."""
    beginn = _person.rentenbeginn()
    return [beginn.year + 1] if beginn else []


@router.post("/api/ziel")
async def api_ziel(request: Request):
    """Edit a declared goal: amount, date and the reasoning beside it.

    The reasoning is a first-class field rather than a comment in the YAML,
    because it is the part that decays fastest. A target of 1.100.000 with no
    note is unauditable in a year -- nobody will remember it came from yearly
    spending times 25, inflated to the target year, and the number will get "corrected"
    by someone who cannot reconstruct it.
    """
    body = await request.json()
    path = CONFIG_DIR / "ziele_custom.yaml"
    spec = _lesen("ziele_custom.yaml")
    edits = spec.get("ziele") or {}
    basis_ids = {g.get("id") for g in (_lesen("goals.yaml").get("ziele") or [])}

    # Ein neues Ziel: nur hier angelegt, in ziele_custom.yaml. Betrag und
    # Herleitung werden eingetragen, nicht berechnet.
    neu = bool(body.get("neu"))
    name = str(body.get("name") or "").strip()
    if neu:
        if not name:
            return JSONResponse({"error": "Name fehlt"}, status_code=400)
        if body.get("cents") in (None, ""):
            return JSONResponse({"error": "Betrag fehlt"}, status_code=400)
        gid = _slug(name)
        if gid in basis_ids or gid in edits or gid in _notizen.RESERVIERT:
            return JSONResponse({"error": f"„{gid}“ ist schon vergeben oder für Notizen "
                                          "reserviert"}, status_code=400)
    else:
        gid = (body.get("id") or "").strip()
        fehler = _ID_FEHLER.get(gid)
        if fehler:
            return JSONResponse({"error": fehler}, status_code=400)
        if gid not in basis_ids and gid not in edits:
            return JSONResponse({"error": f"unbekanntes Ziel {gid}"}, status_code=404)
    when = str(body.get("stichtag") or "").strip()
    if when:
        try:
            date.fromisoformat(when)
        except ValueError:
            return JSONResponse({"error": f"Stichtag {when}: bitte als 2035-12-31"},
                                status_code=400)

    if body.get("loeschen"):
        # Ein Ziel aus goals.yaml wird ausgeblendet, nicht aus der Datei
        # geloescht -- dort steht seine Herleitung. Ein eigenes faellt ganz weg.
        if gid in basis_ids:
            edits[gid] = {"entfernt": True}
        else:
            edits.pop(gid, None)
    elif body.get("zuruecksetzen"):
        if gid not in basis_ids:
            return JSONResponse({"error": "Ein eigenes Ziel wird gelöscht, nicht zurückgesetzt."},
                                status_code=400)
        edits.pop(gid, None)
    else:
        entry = dict(edits.get(gid) or ({"name": name} if neu else {}))
        if body.get("cents") not in (None, ""):
            entry["cents"] = int(body["cents"])
        if "basis" in body:
            # Leere Auswahl heisst "gegen alles Liquide", also faellt der
            # Eintrag weg statt als leere Liste stehenzubleiben -- sonst
            # zaehlte das Ziel gegen nichts.
            roh = body.get("basis") or []
            gewaehlt = [str(x).strip().lower() for x in roh if str(x).strip()]
            if gewaehlt:
                entry["basis"] = gewaehlt
            else:
                entry.pop("basis", None)
        if "stichtag" in body:
            when = (body.get("stichtag") or "").strip()
            if when:
                entry["stichtag"] = when
            else:
                entry.pop("stichtag", None)
        if "notiz" in body:
            # Leer blendet die Notiz in goals.yaml aus; dieselbe Notiz wie dort ist
            # keine Aenderung, und eine unveraenderte behaelt ihr Datum.
            grund = next((g for g in _lesen("goals.yaml").get("ziele") or []
                          if g.get("id") == gid), {})
            _notizen.setzen(entry, str(body.get("notiz") or ""), basis=grund, ausblenden=True)
        # Umbenennen aendert die Beschriftung, nicht die Kennung: an der
        # haengen das Overlay, die Reihenfolge und die Stellen, die ein Ziel
        # im Code suchen. Ein leeres Feld loescht den Namen nicht -- sonst
        # stuende ein Ziel ohne Bezeichnung in der Liste.
        if "name" in body and str(body["name"]).strip():
            entry["name"] = str(body["name"]).strip()[:80]
        if not entry:
            return JSONResponse({"error": "nichts zu speichern"}, status_code=400)
        edits[gid] = entry

    _ziele_custom_schreiben(path, edits, spec.get("reihenfolge"))
    return {"ok": True, "id": gid}


#: Der Text, den die App ueber `ziele_custom.yaml` schreibt (`finctl/umstellen.py` kennt ihn).
ZIELE_KOPF = (
    "# Im Dashboard bearbeitete Ziele.\n"
    "#\n"
    "# Überschreibt goals.yaml je Ziel. Die Basisdatei bleibt unangetastet,\n"
    "# weil dort die Herleitung jeder Zahl steht -- und die Herleitung ist\n"
    "# das, was am schnellsten verfällt. Ein Ziel von 1.100.000 ohne Notiz\n"
    "# ist in einem Jahr nicht mehr nachvollziehbar.\n"
    "#\n"
    "# Ziele, die es in goals.yaml nicht gibt, wurden hier angelegt;\n"
    "# `entfernt: true` blendet eines aus goals.yaml aus. `reihenfolge` ist\n"
    "# die auf der Seite gezogene Anordnung.\n\n")


def _ziele_custom_schreiben(path, edits: dict, reihenfolge: list | None) -> None:
    inhalt = {"ziele": edits}
    if reihenfolge:
        inhalt["reihenfolge"] = list(reihenfolge)
    inhalt = _notizen.mit_bereichen(inhalt, path)
    schreiben_wenn_geaendert(path, ZIELE_KOPF
        + yaml.safe_dump(inhalt, allow_unicode=True, sort_keys=True))


@router.post("/api/ziele/reihenfolge")
async def api_ziele_reihenfolge(request: Request):
    """Die auf /ziele gezogene Reihenfolge."""
    body = await request.json()
    ids = [str(x).strip() for x in (body.get("ids") or []) if str(x).strip()]
    if not ids or len(ids) != len(set(ids)):
        return JSONResponse({"error": "Reihenfolge ohne Ziele oder mit Doppelten"},
                            status_code=400)
    _ziele_custom_schreiben(CONFIG_DIR / "ziele_custom.yaml",
                            _lesen("ziele_custom.yaml").get("ziele") or {}, ids)
    return {"ok": True}

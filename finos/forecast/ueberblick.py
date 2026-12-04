"""Die Uebersicht oben auf /ziele: FIRE-Ziele und Rentenluecke nebeneinander.

Welche Ziele dazugehoeren, sagt das Merkmal `fire: true` in `goals.yaml`, wie
`im_monatsabschluss` beim Monatsabschluss: weder der Name noch die Reihenfolge
waehlen still aus. Die gerechnete Rentenluecke gehoert immer dazu.

Heute und am Stichtag stehen mit den Werten der Zielkarten da. Neu ist allein
"erreicht ab": das erste Jahr, ab dem die Jahresrechnung den Zielbetrag bis zu
ihrem Ende haelt, wie beim Wendepunkt (`Projection.crossing_year`).

Alles hier sind reine Funktionen ueber schon Gelesenem und schon Gerechnetem.
Die Messung (`ziele.hochgerechnet`) reicht die Route als `messen` herein: Diese
Datei zaehlt zur Prognose, und die kennt das Modul Ziele nicht
(`finos/module.py`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date

from finos.forecast import rentenluecke as _rl


def ausgewaehlt(goals: dict) -> set[str]:
    """Die Kennungen der Uebersicht: markierte Ziele und die Rentenluecke."""
    return {g["id"] for g in goals.get("ziele") or []
            if g.get("fire") is True or g.get("id") == _rl.ZIEL_ID}


def erreicht_ab(lauf, prog, messen: Callable) -> int | None:
    """Das erste Jahr, ab dem jedes Jahresende bis zum Ende der Rechnung den
    Zielbetrag erreicht, oder None.

    `messen(lauf, prog)` misst wie die Karte (dieselben Toepfe, derselbe
    Notgroschen): Der 1. Januar des Folgejahres ist der Stand am Ende
    eines Jahres.
    """
    ab = None
    for zeile in reversed(lauf.years):
        h = messen(lauf, replace(prog, due=date(zeile.year + 1, 1, 1)))
        if h is None or h.cents < prog.target_cents:
            break
        ab = zeile.year
    return ab


def messbar(lauf, prog, messen: Callable) -> bool:
    """Kann die Jahresrechnung dieses Ziel Jahr fuer Jahr messen? Ohne Stichtag,
    ohne Zielbetrag und mit einer Basis quer zu den Toepfen nicht."""
    return messen(lauf, prog) is not None


def zeilen(goals: dict, karten: list[dict], fortschritt: list, lauf,
           messen: Callable) -> list[dict]:
    """Je ausgewaehltem Ziel eine Zeile, in der Reihenfolge der Karten.

    `karten` sind die Karten der Seite, mit angehaengter Hochrechnung, und
    gehoeren Platz fuer Platz zu `fortschritt`. `nur_heute` heisst: ohne
    Stichtag. `messbar` heisst: "erreicht ab" laesst sich beantworten, auch mit
    "nicht".
    """
    dabei = ausgewaehlt(goals)
    out = []
    for karte, prog in zip(karten, fortschritt, strict=True):
        if prog.goal_id not in dabei:
            continue
        geht = prog.due is not None and messbar(lauf, prog, messen)
        out.append({
            "id": prog.goal_id, "name": karte["name"], "target": karte["target"],
            "pct": karte["pct"], "nur_heute": prog.due is None,
            "due": karte["due"],
            "projiziert_pct": (karte["projiziert_pct"]
                               if karte["projiziert_jahr"] else None),
            "messbar": geht,
            "erreicht_ab": erreicht_ab(lauf, prog, messen) if geht else None,
        })
    return out

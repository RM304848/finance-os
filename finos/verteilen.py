"""Einen Betrag in ganze Cent aufteilen."""

from __future__ import annotations


def groesster_rest(gesamt: int, gewichte: dict[str, float]) -> dict[str, int]:
    """`gesamt` Cent nach Gewichten verteilt, ohne einen Cent zu verlieren."""
    summe = sum(gewichte.values())
    if summe <= 0:
        raise ValueError("Die Gewichte ergeben zusammen null.")
    roh = {k: gesamt * g / summe for k, g in gewichte.items()}
    out = {k: int(v) for k, v in roh.items()}
    rest = gesamt - sum(out.values())
    for k in sorted(roh, key=lambda k: roh[k] - out[k], reverse=True)[:rest]:
        out[k] += 1
    return out

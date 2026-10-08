"""Basisdatei und Seitendatei zu einer Datei zusammenlegen -- fuer `finctl umstellen`.

Schritt 5, N.3 (`docs/schritt5_notizen.md`). Bis hierhin hatte jede Sache zwei Dateien: die
Basisdatei von Hand und eine `_custom`-Datei, die die Oberflaeche schrieb und die beim
Lesen gewann. Danach gibt es eine Datei je Sache, und die Oberflaeche darf sie ganz
schreiben (Entscheidung 5). Hier steht, wie ein Paar zusammengelegt wird.

Das Zusammenlegen ist ein Schritt hinter dem Umwandeln der Kommentare: Beide Dateien
liegen schon in Notizform vor, wenn sie hier ankommen (`umstellen.planen`).

WAS DAS ERGEBNIS TRAEGT, fuer jedes Paar:

* Es gilt genau, was vorher galt. `ALT_LESER` ist der Leser, wie er vor dem
  Zusammenlegen las; das Ergebnis wird mit dem neuen Leser gelesen, und beide muessen
  dieselben Werte liefern. Scheitert das, wird nichts geschrieben.
* Trafen zwei Notizen zusammen, steht die der Basis zuerst, dann die der Seite.
* Ein Wert der Basis, den die Seite ueberschrieben hatte, geht nicht verloren: Der alte
  Wert steht in der Notiz des Eintrags (N.0, Nummer 7).
* Was die alten Leser nie lasen (ein Feld, das es nicht gibt), wird nicht in die neue
  Datei uebernommen, aber im Bericht genannt. Die Sicherung haelt die alte Datei.

Die alten Leser leben nur hier. Sie duerfen aus den Modulen verschwinden, in denen sie
standen (N.4).
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from finctl import notizen as _n

#: Der Text, mit dem eine Notiz einen ueberschriebenen Wert der Basis festhaelt.
STAND_VORHER = "Bis zur Umstellung stand in der Datei"

#: Die Namen einer Notiz in einer Zeile fuer eine Seite; die Pruefung vergleicht ohne sie.
_NOTIZ_NAMEN = (_n.NOTIZ, _n.VOM, "note")


@dataclass(slots=True)
class Zusammenlegung:
    """Was beim Zusammenlegen eines Paars geschah -- fuer den Bericht."""

    basis: str
    seite: str
    #: Der Text der neuen Basisdatei, oder `None`, wenn die Seite nichts anderes sagt.
    neu: str | None = None
    #: Orte, an denen die Seite einen Wert der Basis ueberschrieb; der alte Wert steht in
    #: einer Notiz. `(Ort, alter Wert)`.
    ueberschrieben: list[tuple[str, str]] = field(default_factory=list)
    #: Orte, an denen zwei Notizen zusammentrafen.
    notizen: list[str] = field(default_factory=list)
    #: Budgets, die aus der Seite kamen oder von ihr entfernt wurden.
    budgets: list[str] = field(default_factory=list)
    #: Was die Seitendatei brachte, mit der Art: Oberbegriffe, Blaetter, Konten.
    aus_seite: list[str] = field(default_factory=list)
    #: Felder der Seitendatei, die kein Leser je las; sie kommen nicht in die neue Datei.
    ungelesen: list[str] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)


Legen = Callable[[dict, dict, Zusammenlegung], dict]
Lesen = Callable[[dict], Any]


@dataclass(frozen=True, slots=True)
class Paar:
    """Eine Basisdatei und ihre Seitendatei, und wie beide zu einer werden."""

    basis: str
    seite: str
    legen: Legen
    #: Der Leser, wie er vor dem Zusammenlegen las: (Basis, Seite) -> Werte ohne Notizen.
    alt: Callable[[dict, dict], Any]
    #: Der Leser, der nur die eine Datei liest: Datei -> Werte ohne Notizen.
    neu: Lesen
    #: Die Schluessel oben in der Datei, unter denen Eintraege mit Notiz stehen.
    wurzeln: tuple[str, ...] = ()
    #: Wo die Basisdatei fehlt, gilt diese Datei der Startvorlagen (`finctl/vorgaben/`) als
    #: Basis, denn so liest es die App: `init` legt sie an, wenn sie fehlt.
    vorlage: str = ""


# ------------------------------------------------------------------ Notizen legen


def _wert(wert: Any) -> str:
    """Ein Wert als Text fuer eine Notiz: Skalare, wie sie in der Datei stuenden."""
    if isinstance(wert, (dict, list)):
        return yaml.safe_dump(wert, default_flow_style=True, allow_unicode=True,
                              width=1000).strip()
    return "" if wert is None else str(wert)


def _stand_vorher(posten: list[tuple[str, Any]]) -> str:
    """Der Satz, der festhaelt, was bis zur Umstellung in der Basisdatei stand."""
    return f"{STAND_VORHER}: " + "; ".join(f"{ort}: {_wert(w)}" for ort, w in posten) + "."


def _notizen_legen(basis: dict, seite: Mapping | None, ort: str, bericht: Zusammenlegung,
                   danach: list[str] | None = None) -> None:
    """Die Notiz in `basis` ist danach die beider Eintraege: Basis zuerst, dann die Seite.

    Das Datum ist das spaetere der beiden, denn der Text enthaelt auch den juengeren. Fehlt
    es beiden, fehlt es. `danach` sind Saetze, die der Umwandler selbst anfuegt.
    """
    n_basis = _n.lesen(basis)
    n_seite = _n.lesen(seite)
    texte = [n_basis.text]
    if n_seite.text and n_seite.text != n_basis.text:
        texte.append(n_seite.text)
        if n_basis.text:
            bericht.notizen.append(ort)
    texte += danach or []
    texte = [t for t in texte if t]
    if not texte:
        return
    daten = [d for d in (n_basis.vom if n_basis.text else "",
                         n_seite.vom if n_seite.text else "") if d]
    neu = _n.Notiz("\n\n".join(texte), max(daten) if daten else "")
    for name in (_n.NOTIZ, _n.VOM):
        basis.pop(name, None)
    basis.update(neu.als_dict())


def _bereiche_legen(neu: dict, seite: Mapping, bericht: Zusammenlegung,
                    zusatz: dict[str, list[str]] | None = None) -> None:
    """Die Bloecke `notizen:` beider Dateien. `zusatz` sind Saetze fuer die Notiz des Bereichs."""
    zusatz = zusatz or {}
    block = seite.get(_n.BEREICHE)
    block = block if isinstance(block, Mapping) else {}
    orte = [*block, *(o for o in zusatz if o not in block)]
    if not orte:
        return
    ziel = neu.get(_n.BEREICHE)
    ziel = dict(ziel) if isinstance(ziel, Mapping) else {}
    for ort in orte:
        stelle = dict(ziel.get(ort) or {})
        eintrag = block.get(ort)
        _notizen_legen(stelle, eintrag if isinstance(eintrag, Mapping) else None,
                       f"{_n.BEREICHE}.{ort}", bericht, zusatz.get(ort))
        if stelle:
            ziel[ort] = stelle
    if ziel:
        neu[_n.BEREICHE] = ziel


# ------------------------------------------------------------ forecast <-> forecast_custom


def _feld_namen() -> tuple[str, ...]:
    """Die Felder einer Kontenregel, die der alte Leser aus der Seite nahm -- ohne die Notiz."""
    from finctl import kontenregeln

    return tuple(f for f in kontenregeln.FELDER if f != "note")


def _ohne_notiz(zeile: Any) -> Any:
    if not isinstance(zeile, dict):
        return zeile
    return {k: v for k, v in zeile.items() if k not in _NOTIZ_NAMEN}


def _rollen_legen(neu: dict, seite: dict, bericht: Zusammenlegung) -> dict:
    """Die Konto-Regeln: Konto fuer Konto, Feld fuer Feld ersetzt die Seite, was sie nennt."""
    from finctl import kontenregeln

    felder = _feld_namen()
    rollen = dict(neu.get("account_roles") or {})
    for konto, s_rolle in _n.ohne(seite.get("account_roles")).items():
        s_rolle = s_rolle if isinstance(s_rolle, dict) else {}
        rolle = dict(rollen.get(konto) or {})
        alt: list[tuple[str, Any]] = []
        for feld in felder:
            if feld not in s_rolle:
                continue
            if feld in rolle and rolle[feld] != s_rolle[feld]:
                alt.append((f"`{feld}`", rolle[feld]))
                bericht.ueberschrieben.append((f"{konto}.{feld}", _wert(rolle[feld])))
            rolle[feld] = s_rolle[feld]
        bericht.ungelesen += [f"account_roles.{konto}.{feld}" for feld in s_rolle
                              if feld not in kontenregeln.FELDER and feld not in _NOTIZ_NAMEN]
        if konto not in rollen:
            bericht.aus_seite.append(f"account_roles.{konto} (Konto, neu)")
        _notizen_legen(rolle, s_rolle, konto, bericht, [_stand_vorher(alt)] if alt else None)
        rollen[konto] = rolle
    return rollen


def _budgets_legen(neu: dict, seite: dict, bericht: Zusammenlegung) -> tuple[dict, dict]:
    """Das Budget je Konto: die Seite ersetzt, ein leeres entfernt es.

    Gibt die Budgets zurueck und je Konto, dessen Budget die Seite aenderte, den Satz fuer
    die Notiz.
    """
    budgets = dict(neu.get("account_budgets") or {})
    hinweise: dict[str, str] = {}
    for konto, cents in _n.ohne(seite.get("account_budgets")).items():
        wert = None if cents in (None, "") else int(cents)
        if konto in budgets and budgets[konto] != wert:
            entfernt = "; die Seite hatte es entfernt" if wert is None else ""
            hinweise[konto] = f"Budget: {STAND_VORHER}: {_wert(budgets[konto])}{entfernt}."
            bericht.ueberschrieben.append((f"{konto}.budget", _wert(budgets[konto])))
        if wert is None:
            budgets.pop(konto, None)
        else:
            budgets[konto] = wert
        bericht.budgets.append(konto)
    return budgets, hinweise


def _forecast_legen(basis: dict, seite: dict, bericht: Zusammenlegung) -> dict:
    """Konto-Regeln und Budgets; die Notiz zum Budget geht in die Notiz der Konto-Regel."""
    neu = copy.deepcopy(basis)
    rollen = _rollen_legen(neu, seite, bericht)
    budgets, hinweise = _budgets_legen(neu, seite, bericht)
    zusatz: dict[str, list[str]] = {}
    for konto, satz in hinweise.items():
        if isinstance(rollen.get(konto), dict) and rollen[konto]:
            _notizen_legen(rollen[konto], None, konto, bericht, [satz])
        else:
            # Ein Konto nur mit Budget hat keine Regel, an der eine Notiz stehen koennte.
            zusatz.setdefault(_n.BEREICH, []).append(f"Zu `account_budgets.{konto}`: {satz}")
    if rollen or "account_roles" in neu:
        neu["account_roles"] = rollen
    if budgets or "account_budgets" in neu:
        neu["account_budgets"] = budgets
    _bereiche_legen(neu, seite, bericht, zusatz)
    return neu


def _forecast_alt(basis: dict, seite: dict) -> dict:
    """`kontenregeln.zusammenfuehren`, wie es vor dem Zusammenlegen las, ohne Notizen."""
    felder = _feld_namen()
    rollen = {k: dict(v or {}) for k, v in _n.ohne(basis.get("account_roles")).items()}
    for konto, s_rolle in _n.ohne(seite.get("account_roles")).items():
        rolle = rollen.setdefault(konto, {})
        rolle.update({k: v for k, v in (s_rolle or {}).items() if k in felder})
    budgets = dict(_n.ohne(basis.get("account_budgets")))
    for konto, cents in _n.ohne(seite.get("account_budgets")).items():
        if cents in (None, ""):
            budgets.pop(konto, None)
        else:
            budgets[konto] = int(cents)
    rest = {k: v for k, v in basis.items() if k not in (_n.BEREICHE, "account_roles",
                                                        "account_budgets")}
    return {**rest, "account_roles": {k: _ohne_notiz(v) for k, v in rollen.items()},
            "account_budgets": budgets}


def _forecast_neu(spec: dict) -> dict:
    from finctl import kontenregeln

    gelesen = kontenregeln.aus_spec(spec)
    rest = {k: v for k, v in gelesen.items() if k not in (_n.BEREICHE, "account_roles",
                                                          "account_budgets")}
    return {**rest, "account_roles": {k: _ohne_notiz(v)
                                      for k, v in gelesen["account_roles"].items()},
            "account_budgets": gelesen["account_budgets"]}


# --------------------------------------------------------- taxonomy <-> taxonomy_custom

ACHSEN = ("management", "tax")


def _taxonomie_legen(basis: dict, seite: dict, bericht: Zusammenlegung) -> dict:
    """Je Blatt: das Blatt der Seite ersetzt das der Basis; der Name des Oberbegriffs ebenso.

    Ein Oberbegriff, den es in der Basis nicht gibt, bringt Name, Art und Blaetter mit;
    seine uebrigen Merkmale las der alte Leser nie.
    """
    neu = copy.deepcopy(basis)
    for achse in ACHSEN:
        for ober, s_knoten in (seite.get(achse) or {}).items():
            s_knoten = s_knoten if isinstance(s_knoten, dict) else {}
            ort = f"{achse}.{ober}"
            baum = neu.setdefault(achse, {})
            alt: list[tuple[str, Any]] = []
            if ober not in baum:
                baum[ober] = {"name": s_knoten.get("name", ober),
                              "kind": s_knoten.get("kind", "expense"), "children": {}}
                bericht.aus_seite.append(f"{ort} (Oberbegriff, neu)")
                gelesen = {"name", "kind", "children"}
            else:
                bericht.aus_seite.append(f"{ort} (Oberbegriff, schon in der Basis)")
                gelesen = {"name", "children"}
            knoten = baum[ober]
            if s_knoten.get("name"):
                if knoten.get("name") != s_knoten["name"]:
                    alt.append(("`name`", knoten.get("name")))
                    bericht.ueberschrieben.append((f"{ort}.name", _wert(knoten.get("name"))))
                knoten["name"] = s_knoten["name"]
            bericht.ungelesen += [f"{ort}.{feld}" for feld in s_knoten
                                  if feld not in gelesen and feld not in _NOTIZ_NAMEN]
            blaetter = knoten.get("children")
            if not isinstance(blaetter, dict):
                blaetter = knoten["children"] = {}
            for blatt, wert in _n.ohne(s_knoten.get("children")).items():
                if blatt in blaetter and blaetter[blatt] != wert:
                    alt.append((f"Blatt `{blatt}`", blaetter[blatt]))
                    bericht.ueberschrieben.append((f"{ort}/{blatt}", _wert(blaetter[blatt])))
                    bericht.aus_seite.append(f"{ort}/{blatt} (Blatt, ersetzt)")
                elif blatt not in blaetter:
                    bericht.aus_seite.append(f"{ort}/{blatt} (Blatt, neu)")
                else:
                    bericht.aus_seite.append(f"{ort}/{blatt} (Blatt, gleich der Basis)")
                blaetter[blatt] = wert
            _notizen_legen(knoten, s_knoten, ort, bericht, [_stand_vorher(alt)] if alt else None)
    _bereiche_legen(neu, seite, bericht)
    return neu


def _taxonomie_ohne_notizen(spec: dict) -> dict:
    """Die Taxonomie ohne Notizen: an den Oberbegriffen und in den Blaettern."""
    kopie = {k: v for k, v in copy.deepcopy(spec).items() if k != _n.BEREICHE}
    for achse in ACHSEN:
        for knoten in (kopie.get(achse) or {}).values():
            if isinstance(knoten, dict):
                for name in _NOTIZ_NAMEN:
                    knoten.pop(name, None)
                if isinstance(knoten.get("children"), dict):
                    knoten["children"] = _n.ohne(knoten["children"])
    return kopie


def _taxonomie_alt(basis: dict, seite: dict) -> dict:
    """`tax.taxonomy.load_spec`, wie es vor dem Zusammenlegen las, ohne Notizen."""
    spec = copy.deepcopy(basis)
    for achse in ACHSEN:
        for ober, knoten in (seite.get(achse) or {}).items():
            knoten = knoten if isinstance(knoten, dict) else {}
            ziel = spec.setdefault(achse, {}).setdefault(
                ober, {"name": knoten.get("name", ober), "kind": knoten.get("kind", "expense"),
                       "children": {}})
            if knoten.get("name"):
                ziel["name"] = knoten["name"]
            ziel.setdefault("children", {}).update(knoten.get("children") or {})
    return _taxonomie_ohne_notizen(spec)


def _taxonomie_neu(spec: dict) -> dict:
    from finctl.tax import taxonomy

    return _taxonomie_ohne_notizen(taxonomy.aus_spec(spec))


# --------------------------------------------------------------------- die Paare

#: Die Paare, die `finctl umstellen` zusammenlegt. Jeder Teilschritt von N.3 nimmt seine
#: Bereiche dazu.
PAARE: tuple[Paar, ...] = (
    Paar("forecast.yaml", "forecast_custom.yaml", _forecast_legen, _forecast_alt, _forecast_neu,
         wurzeln=("account_roles",)),
    Paar("taxonomy.yaml", "taxonomy_custom.yaml", _taxonomie_legen, _taxonomie_alt,
         _taxonomie_neu, wurzeln=ACHSEN, vorlage="taxonomy.yaml"),
)


def paar_der_seite(name: str) -> Paar | None:
    return next((p for p in PAARE if p.seite == name), None)


def vorlage_lesen(paar: Paar) -> dict:
    """Die Startvorlage, die `init` als Basisdatei anlegte, wenn sie fehlt (sonst leer)."""
    if not paar.vorlage:
        return {}
    from finctl import vorgaben

    pfad = vorgaben.ORDNER / paar.vorlage
    return (yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}) if pfad.exists() else {}


# ------------------------------------------------------------------ zusammenlegen


def _notizen_pruefen(paar: Paar, basis: dict, seite: dict, neu: dict) -> list[str]:
    """Steht der Text beider Notizen in der Notiz, die danach gilt?"""
    fehler = []
    for wurzel in paar.wurzeln:
        for key, s_eintrag in _n.ohne(seite.get(wurzel)).items():
            gilt = _n.lesen((neu.get(wurzel) or {}).get(key)).text
            for woher, eintrag in (("Basis", (basis.get(wurzel) or {}).get(key)),
                                   ("Seite", s_eintrag)):
                text = _n.lesen(eintrag).text
                if text and text not in gilt:
                    fehler.append(f"{paar.basis}: die Notiz der {woher} zu {wurzel}.{key} "
                                  "steht nicht in der zusammengelegten")
    return fehler


def zusammenlegen(paar: Paar, basis: dict, seite: dict, *,
                  basis_text: str | None = None) -> Zusammenlegung:
    """Das Paar zu einer Datei: das Ergebnis, was geschah und was die Pruefungen sagen.

    `basis` und `seite` sind die Dateien in Notizform, gelesen. `basis_text` ist der Text
    der Basisdatei, wie sie jetzt ist; sagt die Seite nichts anderes, bleibt er und
    `Zusammenlegung.neu` ist `None`.
    """
    from finctl import dateien

    bericht = Zusammenlegung(paar.basis, paar.seite)
    try:
        neu = paar.legen(basis, seite, bericht)
    except (ValueError, TypeError) as fehler:
        bericht.fehler.append(f"{paar.seite}: {fehler}")
        return bericht
    if paar.alt(basis, seite) != paar.neu(neu):
        bericht.fehler.append(f"{paar.basis}: die zusammengelegte Datei liest sich nicht "
                              "wie Basis und Seite zusammen")
    bericht.fehler += _notizen_pruefen(paar, basis, seite, neu)
    text = dateien.yaml_text(neu)
    if yaml.safe_load(text) != neu:
        bericht.fehler.append(f"{paar.basis}: die geschriebene Datei sagt nicht, was sie soll")
    if not bericht.fehler and (neu != basis or basis_text is None):
        bericht.neu = text
    return bericht


def seite_lesen(text: str) -> dict:
    """Die Seitendatei als Zuordnung; leer, wenn sie nichts sagt."""
    gelesen = yaml.safe_load(text)
    return gelesen if isinstance(gelesen, dict) else {}

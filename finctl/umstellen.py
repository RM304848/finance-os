"""Einen Datenordner umstellen: aus Kommentaren werden Notizen.

`finctl umstellen` (Schritt 5, `docs/schritt5_notizen.md`, N.2). Bis jetzt trugen die
Dateien in `config/` die Begruendungen als Kommentare. Danach steht jede als Notiz am
Eintrag oder unter `notizen:` (`finctl/notizen.py`), und die Oberflaeche darf die ganze
Datei schreiben (`finctl/dateien.py`), ohne etwas zu verlieren.

WAS GESCHIEHT, in dieser Reihenfolge:

1. Jede Datei wird im Speicher umgewandelt und geprueft (`umwandeln`). Scheitert eine
   Pruefung, wird NICHTS geschrieben.
2. `config/` wird nach `archiv/vor_umstellung_<Datum>/` gesichert.
3. Die umgewandelten Dateien werden geschrieben.
4. Der Bericht kommt nach `notizen/umstellung_<Datum>.md`: jeder Kommentar und wo er jetzt
   steht, dazu was weggefallen ist.

`--probe <Ordner>` macht nur 1 und 4 und legt die umgewandelte Kopie in den Ordner. Der
Datenordner bleibt unberuehrt.

Ein zweiter Lauf aendert nichts: Eine Datei ohne Kommentar und ohne Notiz unter einem alten
Namen ist schon umgestellt.

DIE PRUEFUNGEN, jede einzeln und vor dem Schreiben:

* Jede Kommentarzeile steht in genau einem Stueck, und jedes Stueck in der Notiz, in die es
  gehoert -- oder im Bericht unter "weggefallen".
* Die Datei hat danach keinen Kommentar mehr.
* Ohne ihre Notizen liefert die Datei dieselben Werte wie vorher (geparst verglichen).
* Eine zweite Umwandlung der neuen Datei findet nichts mehr zu tun.

WAS WEGFALLEN DARF (Entscheidung 3): der Kopf, den die App selbst schrieb, wenn er
wortlich stimmt (`umstellen_form.KOEPFE`), und ein Feldkommentar, der nur den Wert des
Feldes in Euro wiederholt.
"""

from __future__ import annotations

import copy
import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from finctl import dateien as _dateien
from finctl.notizen import BEREICH, BEREICHE, NOTIZ, VOM
from finctl.umstellen_form import OHNE_SEITE, Behaelter, Datei, datei
from finctl.umstellen_lagen import (
    LAGEN,
    Geruest,
    NichtUmwandelbarError,
    Stueck,
    einordnen,
    lesen,
)

NOTIZEN_ORDNER = "notizen"
ARCHIV_ORDNER = "archiv"


class AlteFormError(RuntimeError):
    """Eine Datei traegt noch Kommentare statt Notizen, und etwas wollte sie neu schreiben."""


# ----------------------------------------------------------------- Ergebnis


@dataclass(slots=True)
class Umwandlung:
    """Das Ergebnis fuer eine Datei. `neu` ist `None`, wenn nichts zu tun ist."""

    name: str
    neu: str | None = None
    stuecke: list[Stueck] = field(default_factory=list)
    #: Alte Namen, die `notiz` wurden, und wie oft.
    umbenannt: dict[str, int] = field(default_factory=dict)
    #: Fehler der Pruefungen. Mit Fehlern wird nichts geschrieben.
    fehler: list[str] = field(default_factory=list)
    zeilen_vorher: int = 0

    @property
    def weggefallen(self) -> list[Stueck]:
        return [s for s in self.stuecke if s.weg]

    def zaehlung(self) -> dict[str, int]:
        """Kommentarzeilen je Lage, ohne die weggefallenen."""
        z = dict.fromkeys(LAGEN, 0)
        for s in self.stuecke:
            if not s.weg:
                z[s.lage] += s.zeilen
        return z


# ------------------------------------------------------------- anwenden


def _stuecke_nach_ziel(stuecke: list[Stueck]) -> dict[tuple, list[Stueck]]:
    aus: dict[tuple, list[Stueck]] = {}
    for s in sorted(stuecke, key=lambda s: s.von):
        if not s.weg:
            aus.setdefault(s.ziel, []).append(s)
    return aus


def _stueck_text(s: Stueck) -> str:
    if s.ziel[0] == "bereich" and s.hinweis:
        return f"{s.hinweis}:\n{s.text}"
    return f"{s.mit}{s.text}"


def _text_von(wert: Any) -> str:
    return "" if wert is None else str(wert).strip()


def _eintrag_umbauen(eintrag: dict, teile: list[tuple[int, str]], zeilen: dict[str, int],
                     b: Behaelter) -> dict:
    """Der Eintrag mit seiner Notiz: Kommentare, Freitext und alte Namen in einem Text.

    Die Reihenfolge ist die der Datei. Die Notiz steht dort, wo das erste Feld stand, das
    sie ersetzt (`notiz` oder ein alter Name), sonst am Ende; ein Datum bleibt, wo es war.
    """
    namen = (NOTIZ, *b.alt)
    vorhanden = [n for n in namen if n in eintrag]
    teile = list(teile)
    for n in vorhanden:
        text = _text_von(eintrag[n])
        if text and not any(t == text for _, t in teile):
            teile.append((zeilen.get(n, 0), text))
    text = "\n\n".join(t for _, t in sorted(teile, key=lambda p: p[0]))
    neu: dict = {}
    gesetzt = False
    for schluessel, wert in eintrag.items():
        if schluessel in namen:
            if not gesetzt:
                neu[NOTIZ] = text
                if VOM in eintrag:
                    neu[VOM] = eintrag[VOM]
                gesetzt = True
        elif schluessel != VOM:
            neu[schluessel] = wert
    if not gesetzt and text:
        neu[NOTIZ] = text
        if VOM in eintrag:
            neu[VOM] = eintrag[VOM]
    return neu


def _element_teile(eintrag: dict, geruest: Geruest, b: Behaelter,
                   pos: int) -> list[tuple[int, str]]:
    """Die Freitexte der Listen im Eintrag, mit Einleitung; sie werden dem Element genommen."""
    teile: list[tuple[int, str]] = []
    for e in _elemente(geruest, b, pos):
        liste = eintrag.get(e.liste)
        if not isinstance(liste, list) or e.index >= len(liste):
            continue
        element = liste[e.index]
        if not isinstance(element, dict) or e.feld not in element:
            continue
        text = _text_von(element.pop(e.feld))
        if text:
            teile.append((e.zeile, f"{e.wort} {e.name}: {text}"))
    return teile


def _elemente(geruest: Geruest, b: Behaelter, pos: int) -> list:
    for bereich in geruest.bereiche:
        if bereich.behaelter is b:
            return bereich.eintraege[pos].elemente if pos < len(bereich.eintraege) else []
    return []


def _eintrag_paare(inhalt: Any) -> list[tuple[int, Any, Any]]:
    """(Position, Platz, Eintrag) eines Behaelters; der Platz ist Index oder Schluessel."""
    if isinstance(inhalt, list):
        return [(i, i, e) for i, e in enumerate(inhalt)]
    if isinstance(inhalt, dict):
        return [(i, k, v) for i, (k, v) in enumerate(inhalt.items())]
    return []


def _zeilen_der_felder(geruest: Geruest, b: Behaelter, pos: int) -> dict[str, int]:
    for bereich in geruest.bereiche:
        if bereich.behaelter is b and pos < len(bereich.eintraege):
            return {f.name: f.zeile for f in bereich.eintraege[pos].felder}
    return {}


def _eintraege_anwenden(daten: dict, geruest: Geruest, datei_: Datei,
                        nach_ziel: dict[tuple, list[Stueck]]) -> dict[str, int]:
    """Notizen in die Eintraege. Gibt zurueck, wie oft ein alter Name `notiz` wurde."""
    umbenannt: dict[str, int] = {}
    for b in datei_.behaelter:
        if b.form == "budgets":
            continue
        for pos, platz, eintrag in _eintrag_paare(daten.get(b.schluessel)):
            if not isinstance(eintrag, dict):
                continue
            stuecke = nach_ziel.get(("eintrag", b.schluessel, pos), [])
            teile = [(s.von, _stueck_text(s)) for s in stuecke]
            teile += _element_teile(eintrag, geruest, b, pos)
            alt = [n for n in b.alt if n in eintrag]
            if not (teile or alt):
                continue
            for n in alt:
                umbenannt[n] = umbenannt.get(n, 0) + 1
            zeilen = _zeilen_der_felder(geruest, b, pos)
            neu = _eintrag_umbauen(eintrag, teile, zeilen, b)
            daten[b.schluessel][platz] = neu
    return umbenannt


def _bereiche_anwenden(daten: dict, nach_ziel: dict[tuple, list[Stueck]], datei_: Datei) -> None:
    """Die Notizen ohne Eintrag: unter `notizen:`, der Ort ist `bereich` oder ein Pfad."""
    orte = {z: s for z, s in nach_ziel.items() if z[0] in ("bereich", "einstellung")}
    if not orte:
        return
    bisher = daten.get(BEREICHE)
    if bisher is not None and not isinstance(bisher, dict):
        raise NichtUmwandelbarError(f"`{BEREICHE}` ist keine Zuordnung")
    block = dict(bisher or {})
    for ziel, stuecke in sorted(orte.items(), key=lambda p: p[1][0].von):
        ort = BEREICH if ziel[0] == "bereich" else ziel[1]
        vorher = block.get(ort)
        if vorher is not None and not isinstance(vorher, dict):
            raise NichtUmwandelbarError(f"{BEREICHE}.{ort} ist keine Zuordnung")
        alt = dict(vorher or {})
        texte = [t for t in (_text_von(alt.get(NOTIZ)),) if t]
        texte += [_stueck_text(s) for s in stuecke]
        neu = {NOTIZ: "\n\n".join(texte)}
        if alt.get(VOM):
            neu[VOM] = alt[VOM]
        block[ort] = neu
    if datei_.notizen_zuerst:
        daten_neu = {BEREICHE: block, **{k: v for k, v in daten.items() if k != BEREICHE}}
    else:
        daten_neu = {**{k: v for k, v in daten.items() if k != BEREICHE}, BEREICHE: block}
    daten.clear()
    daten.update(daten_neu)


def anwenden(daten: dict, geruest: Geruest, datei_: Datei,
             stuecke: list[Stueck]) -> tuple[dict, dict[str, int]]:
    """Die Daten mit den Notizen. Die Eingabe bleibt unveraendert."""
    neu = copy.deepcopy(daten)
    nach_ziel = _stuecke_nach_ziel(stuecke)
    umbenannt = _eintraege_anwenden(neu, geruest, datei_, nach_ziel)
    _bereiche_anwenden(neu, nach_ziel, datei_)
    return neu, umbenannt


# --------------------------------------------------------------- pruefen


def ohne_notizen(daten: Any, datei_: Datei) -> Any:
    """Die Daten ohne alles, was eine Notiz ist -- auch unter einem alten Namen.

    Damit vergleicht die Pruefung vorher und nachher: Alles andere muss gleich sein.
    """
    kopie = copy.deepcopy(daten) if isinstance(daten, dict) else daten
    if not isinstance(kopie, dict):
        return kopie
    kopie.pop(BEREICHE, None)
    for b in datei_.behaelter:
        inhalt = kopie.get(b.schluessel)
        eintraege = list(inhalt.values()) if isinstance(inhalt, dict) else inhalt
        for eintrag in eintraege if isinstance(eintraege, list) else []:
            if isinstance(eintrag, dict):
                for n in (NOTIZ, VOM, *b.alt):
                    eintrag.pop(n, None)
                _elemente_leeren(eintrag, b)
    return kopie


def _elemente_leeren(eintrag: dict, b: Behaelter) -> None:
    for liste, feld, _name, _wort in b.elemente:
        for element in eintrag.get(liste) or []:
            if isinstance(element, dict):
                element.pop(feld, None)


def _pruefen(name: str, text: str, neu: str, daten: dict, neu_daten: Any,
             stuecke: list[Stueck], datei_: Datei) -> list[str]:
    fehler = []
    if neu_daten is None:
        neu_daten = {}
    vorher = lesen(text)
    gezaehlt = sum(s.zeilen for s in stuecke)
    if gezaehlt != len(vorher):
        fehler.append(f"{name}: {len(vorher)} Kommentarzeilen, aber {gezaehlt} in Stuecken")
    belegt = [z for s in stuecke for z in range(s.von, s.bis + 1)]
    if sorted(belegt) != sorted(k.zeile for k in vorher):
        fehler.append(f"{name}: nicht jede Kommentarzeile steht in genau einem Stueck")
    if lesen(neu):
        fehler.append(f"{name}: die neue Datei hat noch Kommentare")
    if ohne_notizen(daten, datei_) != ohne_notizen(neu_daten, datei_):
        fehler.append(f"{name}: ohne ihre Notizen hat die Datei nicht dieselben Werte")
    fehler += _notizen_pruefen(name, neu_daten, stuecke)
    return fehler


def _notizen_pruefen(name: str, neu_daten: Any, stuecke: list[Stueck]) -> list[str]:
    """Steht der Text jedes Stuecks in der Notiz, in die er gehoert?"""
    fehler = []
    for s in stuecke:
        if s.weg:
            continue
        gefunden = _notiz_zu(neu_daten, s.ziel)
        if _stueck_text(s) not in gefunden:
            fehler.append(f"{name}: Zeilen {s.von + 1}-{s.bis + 1} stehen nicht in ihrer Notiz")
    return fehler


def _notiz_zu(daten: Any, ziel: tuple) -> str:
    if ziel[0] == "eintrag":
        inhalt = daten.get(ziel[1])
        if isinstance(inhalt, list):
            eintrag = inhalt[ziel[2]] if ziel[2] < len(inhalt) else {}
        elif isinstance(inhalt, dict):
            schluessel = list(inhalt)
            eintrag = inhalt[schluessel[ziel[2]]] if ziel[2] < len(schluessel) else {}
        else:
            eintrag = {}
        return _text_von(eintrag.get(NOTIZ)) if isinstance(eintrag, dict) else ""
    ort = BEREICH if ziel[0] == "bereich" else ziel[1]
    block = (daten.get(BEREICHE) or {}).get(ort) or {}
    return _text_von(block.get(NOTIZ))


# ----------------------------------------------------------- umwandeln


def _umleiten(stuecke: list[Stueck], daten: dict, spec: Datei) -> None:
    """Ein Kommentar an einem Eintrag, der keine Zuordnung ist, geht in die Notiz des Bereichs.

    Ein Eintrag, der nur ein Wert ist (`id:` ohne Felder), hat keinen Platz fuer eine Notiz.
    """
    for s in stuecke:
        if s.ziel[0] != "eintrag":
            continue
        b = next(b for b in spec.behaelter if b.schluessel == s.ziel[1])
        paare = _eintrag_paare(daten.get(b.schluessel))
        if s.ziel[2] < len(paare) and isinstance(paare[s.ziel[2]][2], dict):
            continue
        s.ziel = ("bereich",)
        s.hinweis = s.hinweis or f"Zu `{s.ort or b.schluessel}`"
        s.mit = ""


def _ohne_kommentarzeilen(text: str, stuecke: list[Stueck]) -> str | None:
    """Der Text ohne die ganzen Kommentarzeilen, wenn das alles ist, was zu tun ist.

    Fuer Dateien, die nur den Kopf der App tragen: Sie bleiben, wie sie sind (eine
    Datei mit tausend Handentscheidungen wird nicht neu gesetzt, um einen Kopf
    loszuwerden). `None`, wenn mehr zu tun ist.
    """
    if not stuecke or any(not s.weg or s.lage in ("F", "S") for s in stuecke):
        return None
    weg = {z for s in stuecke for z in range(s.von, s.bis + 1)}
    zeilen = text.split("\n")
    rest = [z for i, z in enumerate(zeilen) if i not in weg]
    while rest and not rest[0].strip():
        rest.pop(0)
    return "\n".join(rest)


def umwandeln(name: str, text: str, *, nochmal: bool = True) -> Umwandlung:
    """Eine Datei umwandeln, im Speicher. Geschrieben wird hier nichts.

    `nochmal` laesst die Pruefung zu, dass eine zweite Umwandlung der neuen Datei nichts
    mehr findet.
    """
    ergebnis = Umwandlung(name)
    if name in OHNE_SEITE:
        return ergebnis
    spec = datei(name)
    try:
        daten = yaml.safe_load(text)
        if daten is None:
            daten = {}
        if not isinstance(daten, dict):
            raise NichtUmwandelbarError("an der Wurzel steht keine Zuordnung")
        ergebnis.stuecke = einordnen(name, text, spec)
        _umleiten(ergebnis.stuecke, daten, spec)
        geruest = Geruest(text, spec)
        neu_daten, ergebnis.umbenannt = anwenden(daten, geruest, spec, ergebnis.stuecke)
    except (NichtUmwandelbarError, yaml.YAMLError) as fehler:
        ergebnis.fehler.append(f"{name}: {fehler}")
        return ergebnis
    ergebnis.zeilen_vorher = len(lesen(text))
    if not ergebnis.stuecke and not ergebnis.umbenannt:
        return ergebnis
    neu = _ohne_kommentarzeilen(text, ergebnis.stuecke) if neu_daten == daten else None
    if neu is None:
        neu = _dateien.yaml_text(neu_daten)
    ergebnis.neu = neu
    ergebnis.fehler += _pruefen(name, text, neu, daten, yaml.safe_load(neu), ergebnis.stuecke, spec)
    if nochmal and not ergebnis.fehler:
        zweite = umwandeln(name, neu, nochmal=False)
        if zweite.neu is not None or zweite.fehler:
            ergebnis.fehler.append(f"{name}: eine zweite Umwandlung fand noch etwas zu tun")
    return ergebnis


def alte_form(pfad: Path) -> bool:
    """Traegt die Datei Kommentare, die eine Umwandlung zu Notizen machen wuerde?

    Der Kopf der App zaehlt nicht: Den schreibt die App selbst wieder.
    """
    if pfad.name in OHNE_SEITE or not pfad.exists():
        return False
    try:
        u = umwandeln(pfad.name, pfad.read_text(encoding="utf-8"))
    except OSError:
        return False
    return u.neu is not None and (bool(u.umbenannt) or any(not s.weg for s in u.stuecke))


def pruefen_neu_schreiben(pfad: Path) -> None:
    """`AlteFormError`, wenn die Datei noch Kommentare traegt, die ein Neuschreiben verwuerfe."""
    if alte_form(pfad):
        raise AlteFormError(
            f"{pfad.name} traegt noch Kommentare statt Notizen. Die App aendert sie erst, "
            "wenn sie umgestellt ist: `finctl umstellen` (mit `--probe <ordner>` zum Ansehen).")


# --------------------------------------------------------------- Lauf


@dataclass(slots=True)
class Plan:
    """Was `finctl umstellen` in einem Datenordner tun wuerde."""

    config: Path
    umwandlungen: list[Umwandlung] = field(default_factory=list)
    unberuehrt: list[str] = field(default_factory=list)

    @property
    def zu_tun(self) -> list[Umwandlung]:
        return [u for u in self.umwandlungen if u.neu is not None]

    @property
    def fehler(self) -> list[str]:
        return [f for u in self.umwandlungen for f in u.fehler]


def planen(config: Path) -> Plan:
    """Jede Datei in `config/` umwandeln, im Speicher."""
    plan = Plan(config)
    for pfad in sorted(config.glob("*.y*ml")):
        if pfad.suffix not in (".yaml", ".yml"):
            continue
        if pfad.name in OHNE_SEITE:
            plan.unberuehrt.append(pfad.name)
            continue
        plan.umwandlungen.append(umwandeln(pfad.name, pfad.read_text(encoding="utf-8")))
    return plan


def _nummeriert(basis: Path) -> Path:
    if not basis.exists():
        return basis
    n = 2
    while (ziel := basis.with_name(f"{basis.name}_{n}")).exists():
        n += 1
    return ziel


def _kopieren(quelle: Path, ziel: Path) -> None:
    shutil.copytree(quelle, ziel, ignore=shutil.ignore_patterns("*.lock", ".DS_Store"))


def _schreiben(pfad: Path, text: str) -> None:
    neu = pfad.with_name(pfad.name + ".neu")
    neu.write_text(text, encoding="utf-8")
    neu.replace(pfad)


def ausfuehren(wurzel: Path, *, heute: date | None = None) -> tuple[Plan, Path | None, Path | None]:
    """Den Datenordner umstellen. Gibt Plan, Sicherung und Bericht zurueck.

    Mit Fehlern in einer Pruefung geschieht nichts: Der Plan kommt zurueck, alles andere ist
    `None`. Ohne etwas zu tun ebenso.
    """
    heute = heute or date.today()
    config = wurzel / "config"
    plan = planen(config)
    if plan.fehler or not plan.zu_tun:
        return plan, None, None
    sicherung = _nummeriert(wurzel / ARCHIV_ORDNER / f"vor_umstellung_{heute.isoformat()}")
    sicherung.parent.mkdir(parents=True, exist_ok=True)
    _kopieren(config, sicherung / "config")
    for u in plan.zu_tun:
        _schreiben(config / u.name, u.neu)
        _dateien.vergessen(config / u.name)
    bericht = _bericht_schreiben(plan, wurzel / NOTIZEN_ORDNER, heute, sicherung)
    return plan, sicherung, bericht


def probieren(wurzel: Path, ziel: Path, *, heute: date | None = None) -> tuple[Plan, Path | None]:
    """Nur ansehen: die umgewandelte Kopie und der Bericht kommen nach `ziel`.

    `ziel` darf nicht im Datenordner liegen. Der Datenordner wird nicht geschrieben.
    """
    heute = heute or date.today()
    if wurzel.resolve() in (ziel.resolve(), *ziel.resolve().parents):
        raise ValueError("Der Probeordner muss ausserhalb des Datenordners liegen.")
    plan = planen(wurzel / "config")
    ziel.mkdir(parents=True, exist_ok=True)
    kopie = ziel / "config"
    if kopie.exists():
        shutil.rmtree(kopie)
    _kopieren(wurzel / "config", kopie)
    if plan.fehler:
        return plan, None
    for u in plan.zu_tun:
        _schreiben(kopie / u.name, u.neu)
    return plan, _bericht_schreiben(plan, ziel, heute, None)


def zusammenfassung(plan: Plan, sicherung: Path | None, bericht: Path | None,
                    probe: Path | None = None) -> dict:
    """Was ein Lauf ergab, als Daten: fuer die Ausgabe von `finctl umstellen`."""
    dateien = []
    for u in plan.zu_tun:
        weg = sum(s.zeilen for s in u.weggefallen)
        dateien.append({"name": u.name, "kommentare": u.zeilen_vorher, "weggefallen": weg,
                        "in_notizen": u.zeilen_vorher - weg, "umbenannt": u.umbenannt,
                        "lagen": u.zaehlung()})
    return {"dateien": dateien, "fehler": plan.fehler, "probe": str(probe) if probe else None,
            "sicherung": str(sicherung) if sicherung else None,
            "bericht": str(bericht) if bericht else None,
            "unberuehrt": plan.unberuehrt}


# ------------------------------------------------------------- Bericht


def _zitat(text: str) -> list[str]:
    return ["    " + z if z else "" for z in text.split("\n")]


def _ort(s: Stueck) -> str:
    if s.weg:
        return f"weggefallen ({s.weg})"
    if s.ziel[0] == "eintrag":
        return f"Notiz von `{s.ort or s.ziel[1]}`"
    if s.ziel[0] == "einstellung":
        return f"Notiz der Einstellung `{s.ziel[1]}`"
    return "Notiz des Bereichs" + (f" ({s.hinweis})" if s.hinweis else "")


def bericht_text(plan: Plan, heute: date, sicherung: Path | None) -> str:
    """Der Bericht als Markdown: jeder Kommentar und wo er jetzt steht."""
    z = ["# Umstellung: Kommentare werden Notizen", "",
         f"Stand {heute.isoformat()}. Datenordner: `{plan.config.parent}`.", ""]
    if sicherung is not None:
        z += [f"Gesichert vor der Umstellung: `{sicherung}`.", ""]
    zu_tun = plan.zu_tun
    z += [f"- umgewandelt: {len(zu_tun)} Dateien",
          f"- unveraendert: {len(plan.umwandlungen) - len(zu_tun)} Dateien",
          f"- ohne Seite, nicht angefasst: {', '.join(plan.unberuehrt) or '–'}", ""]
    z += ["## Kommentarzeilen je Datei und Lage", "",
          "| Datei | Zeilen | " + " | ".join(LAGEN) + " | in Notizen | weggefallen | umbenannt |",
          "|---|---:|" + "---:|" * len(LAGEN) + "---:|---:|---|"]
    summe = dict.fromkeys(LAGEN, 0)
    weg_gesamt = 0
    for u in zu_tun:
        zaehl = u.zaehlung()
        weg = sum(s.zeilen for s in u.weggefallen)
        weg_gesamt += weg
        for lage in LAGEN:
            summe[lage] += zaehl[lage]
        umb = ", ".join(f"`{n}` {c}" for n, c in sorted(u.umbenannt.items())) or ""
        z.append(f"| `{u.name}` | {u.zeilen_vorher} | "
                 + " | ".join(str(zaehl[lage] or "") for lage in LAGEN)
                 + f" | {sum(zaehl.values())} | {weg or ''} | {umb} |")
    z.append(f"| **Summe** | {sum(u.zeilen_vorher for u in zu_tun)} | "
             + " | ".join(str(summe[lage]) for lage in LAGEN)
             + f" | {sum(summe.values())} | {weg_gesamt} | |")
    z += ["", "## Weggefallen", ""]
    z += _weggefallen_text(zu_tun)
    z += ["", "## Jeder Kommentar und wo er jetzt steht", ""]
    for u in zu_tun:
        z += [f"### `{u.name}`", ""]
        for s in u.stuecke:
            bis = f"–{s.bis + 1}" if s.bis != s.von else ""
            z.append(f"- Zeile {s.von + 1}{bis} · Lage {s.lage} · {_ort(s)}")
            z += _zitat(s.text)
        z.append("")
    return "\n".join(z).rstrip() + "\n"


def _weggefallen_text(zu_tun: list[Umwandlung]) -> list[str]:
    z = []
    for u in zu_tun:
        weg = u.weggefallen
        if not weg:
            continue
        je_grund: dict[str, int] = {}
        for s in weg:
            je_grund[s.weg] = je_grund.get(s.weg, 0) + s.zeilen
        grund = ", ".join(f"{n} Zeilen: {g}" for g, n in sorted(je_grund.items()))
        z.append(f"- `{u.name}`: {grund}")
    return z or ["Nichts."]


def _bericht_schreiben(plan: Plan, ordner: Path, heute: date, sicherung: Path | None) -> Path:
    ordner.mkdir(parents=True, exist_ok=True)
    pfad = ordner / f"umstellung_{heute.isoformat()}.md"
    pfad.write_text(bericht_text(plan, heute, sicherung), encoding="utf-8")
    return pfad


__all__ = ["AlteFormError", "Plan", "Umwandlung", "alte_form", "ausfuehren", "planen",
           "probieren", "pruefen_neu_schreiben", "umwandeln", "zusammenfassung"]

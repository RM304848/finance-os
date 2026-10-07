"""Was im Ruhestand hereinkommt: gesetzliche Rente, Fondsrenten, Policen.

Jede Quelle steht in `config/renten.yaml` mit ihrer Herleitung. Betrag und
Stand kommen aus einem Schreiben, das jedes Jahr neu kommt -- Renteninformation,
Standmitteilung --, und werden im Monatsabschluss eingetragen. Das landet in
`renten_custom.yaml` und gewinnt beim Lesen; nur was abweicht, steht dort.

KAUFKRAFT. Die DRV nennt ihre Zahl in heutiger Kaufkraft ("ohne
Rentenanpassungen"), eine Standmitteilung meist nominal. Beides wird so
eingetragen, wie es im Schreiben steht, und erst beim Rechnen nominal gemacht
(`nominal_cents`). Eine Inflationsannahme in die Quelle zu schreiben hiesse,
eine Unterlage zu verfaelschen.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from finctl import notizen as _notizen
from finctl.dateien import schreiben_wenn_geaendert, yaml_lesen
from finctl.pfade import CONFIG_DIR

BASIS = "renten.yaml"
EIGEN = "renten_custom.yaml"
ARTEN = {"rente": "Monatsrente", "kapital": "Kapital"}
#: Wie die Notiz einer Quelle bisher hiess; `notiz` gilt vor ihm (`finctl/notizen.py`).
NOTIZ_ALT = ("herleitung",)
KAUFKRAFT = ("heute", "nominal")

KOPF = """# Im Monatsabschluss eingetragen: Betrag und Stand je Rentenquelle.
#
# `renten:` ueberschreibt config/renten.yaml je Quelle, wo die Herleitung
# steht -- nur was davon abweicht. `neu:` sind Quellen, die im
# Monatsabschluss angelegt wurden, immer nominal.

"""


@dataclass(frozen=True, slots=True)
class Pruefwert:
    """Eine Spalte aus der Mitteilung einer Police, an der das Modell sich misst.

    Nominal, mit weiterlaufendem Beitrag: `cents` stehen zum Monat `zum`, wenn
    die Police mit `satz` waechst (Fondsrendite der Mitteilung, vor Kosten).
    Nennt die Mitteilung keinen Satz, ist er None: Dann gibt es nichts zu
    vergleichen, und der Wert steht nur als Zahl der Mitteilung da.
    """

    satz: float | None
    cents: int
    zum: date


@dataclass(frozen=True, slots=True)
class Quelle:
    id: str
    name: str
    art: str                      # "rente" oder "kapital"
    cents: int                    # je Monat bzw. einmalig, wie im Schreiben
    kaufkraft: str = "heute"
    #: Bezug ab: ab wann gezahlt wird -- bei einer Police oft waehlbar (62
    #: oder 67). None heisst Rentenbeginn aus der Einrichtung.
    ab: date | None = None
    basis_ab: date | None = None
    konto: str | None = None
    stand: date | None = None     # Datum des Schreibens
    #: Was die Basisdatei dazu sagt: ihre `notiz`, sonst ihre `herleitung`. Die Belege auf
    #: /annahmen zeigen es neben dem Betrag -- ohne die Notiz, die der Monatsabschluss traegt.
    herleitung: str = ""
    #: Die Notiz, die gilt: `notiz` aus renten_custom.yaml, sonst aus renten.yaml, sonst
    #: die Herleitung dort. Das Datum gehoert zu dem Text, der gilt.
    notiz: str = ""
    notiz_vom: str = ""
    eigen: bool = False           # im Monatsabschluss geaendert
    basis_cents: int | None = None
    #: Effektivkosten der Police je Jahr, 0,013 fuer 1,3 % -- aus
    #: Standmitteilung oder Produktinformationsblatt. None: nicht bekannt.
    kosten_pa: float | None = None
    #: Im Monatsabschluss angelegt, nicht in renten.yaml -- und deshalb dort
    #: auch loeschbar.
    angelegt: bool = False
    #: Kennung des Vertrags (abos*.yaml, versicherungen*.yaml), der die Police
    #: speist: Betrag und Takt stehen dort, nicht noch einmal hier.
    beitrag: str | None = None
    #: Eine Spalte der Mitteilung als Gegenprobe zum Modell; nur bei Kapital.
    pruefwert: Pruefwert | None = None
    #: Betriebliche Altersvorsorge, die nur der Arbeitgeber zahlt: Wert laut
    #: Mitteilung (`stand_cents` zum Datum `stand_wert`) und sein Beitrag je Jahr,
    #: nominal fest. Alle drei stehen zusammen oder gar nicht, und nur bei einem
    #: Kapital ohne `konto`; `cents` ist dann der Betrag zu `ab`, den der Haushalt
    #: ansetzt (`satz`, `auszahlung_cents`).
    stand_cents: int | None = None
    stand_wert: date | None = None
    beitrag_ag_cents: int | None = None

    @property
    def hat_modell(self) -> bool:
        return self.stand_cents is not None

    def aktuell(self, heute: date) -> bool:
        """Ein Schreiben kommt einmal im Jahr: aktuell, wenn aus diesem Jahr."""
        return bool(self.stand and self.stand.year == heute.year)


def _yaml(pfad: Path) -> dict:
    if not pfad.exists():
        return {}
    return yaml_lesen(pfad) or {}


def _datum(wert) -> date | None:
    if not wert:
        return None
    if isinstance(wert, date):
        return wert
    text = str(wert)
    return date.fromisoformat(text + "-01" if len(text) == 7 else text[:10])


def quellen(config_dir: Path | None = None) -> list[Quelle]:
    """Alle Quellen, das Overlay Feld fuer Feld ueber der Basisdatei.

    Dazu die im Monatsabschluss angelegten (`neu:` in renten_custom.yaml):
    ein neuer Nutzer hat kein renten.yaml, und seine gesetzliche Rente muss
    er trotzdem eintragen koennen.
    """
    config_dir = config_dir or CONFIG_DIR
    datei = _yaml(config_dir / EIGEN)
    eigen = datei.get("renten") or {}
    basis = [(roh, False) for roh in _yaml(config_dir / BASIS).get("renten") or []]
    angelegt = [(roh, True) for roh in datei.get("neu") or []]
    aus = []
    for roh, neu in basis + angelegt:
        kennung = str(roh.get("id") or "")
        if not kennung:
            continue
        ueber = eigen.get(kennung) or {}
        notiz = _notizen.lesen(ueber, roh, alt=NOTIZ_ALT)
        art = str(roh.get("art") or "rente")
        kaufkraft = str(roh.get("kaufkraft") or "heute")
        if art not in ARTEN or kaufkraft not in KAUFKRAFT:
            raise ValueError(f"renten.yaml, {kennung}: art {ARTEN.keys()}, "
                             f"kaufkraft {KAUFKRAFT}")
        aus.append(Quelle(
            id=kennung, name=str(roh.get("name") or kennung), art=art,
            cents=int(ueber.get("cents", roh.get("cents")) or 0),
            kaufkraft=kaufkraft, ab=_datum(ueber.get("ab", roh.get("ab"))),
            konto=roh.get("konto") or None,
            stand=_datum(ueber.get("stand", roh.get("stand"))),
            herleitung=_notizen.lesen(roh, alt=NOTIZ_ALT).text,
            notiz=notiz.text, notiz_vom=notiz.vom,
            eigen=bool(ueber) and not neu, basis_cents=roh.get("cents"),
            basis_ab=_datum(roh.get("ab")),
            kosten_pa=_zahl(ueber.get("kosten_pa", roh.get("kosten_pa"))),
            angelegt=neu,
            beitrag=str(ueber.get("beitrag", roh.get("beitrag")) or "").strip() or None,
            pruefwert=_pruefwert(ueber.get("pruefwert", roh.get("pruefwert")), kennung),
            **_modell({f: ueber.get(f, roh.get(f)) for f in MODELLFELDER}, roh, art,
                      kaufkraft, int(ueber.get("cents", roh.get("cents")) or 0), kennung)))
    _vertraege_pruefen(aus, config_dir)
    return aus


MODELLFELDER = ("stand_cents", "stand_wert", "beitrag_ag_cents")


def _modell(felder: dict, roh: dict, art: str, kaufkraft: str, cents: int,
            kennung: str) -> dict:
    """`stand_cents`, `stand_wert`, `beitrag_ag_cents` aus der Datei; leer heisst keins.

    Die drei gehoeren zusammen und tragen nur ein nominales Kapital ohne `konto`
    mit einem Betrag: sonst waere der Satz, den sie festlegen, nicht eindeutig.
    """
    if all(w in (None, "") for w in felder.values()):
        return {}
    fehlt = (f"renten.yaml, {kennung}: {', '.join(MODELLFELDER)} stehen zusammen "
             "(Betrag nicht negativ, Datum JJJJ-MM-TT) und nur bei art kapital ohne konto, "
             "kaufkraft nominal, mit cents")
    if any(w in (None, "") for w in felder.values()) or art != "kapital" \
            or roh.get("konto") or kaufkraft != "nominal" or cents <= 0:
        raise ValueError(fehlt)
    try:
        stand, wert, beitrag = (int(felder["stand_cents"]), _datum(felder["stand_wert"]),
                                int(felder["beitrag_ag_cents"]))
    except (TypeError, ValueError):
        raise ValueError(fehlt) from None
    if stand < 0 or beitrag < 0:
        raise ValueError(fehlt)
    return {"stand_cents": stand, "stand_wert": wert, "beitrag_ag_cents": beitrag}


def _pruefwert(roh, kennung: str) -> Pruefwert | None:
    """`pruefwert: {satz, cents, zum}` aus der Datei; leer heisst keiner.

    `satz` darf fehlen (die Mitteilung nennt ihn nicht), `cents` und `zum` nicht.
    """
    if not roh:
        return None
    fehlt = (f"renten.yaml, {kennung}: pruefwert braucht cents (nicht negativ) und "
             "zum (JJJJ-MM), dazu optional satz")
    if not isinstance(roh, dict) or any(roh.get(f) in (None, "") for f in ("cents", "zum")):
        raise ValueError(fehlt)
    try:
        satz, cents, zum = _zahl(roh.get("satz")), int(roh["cents"]), _datum(roh["zum"])
    except (TypeError, ValueError):
        raise ValueError(fehlt) from None
    if cents < 0 or (satz is not None and not -0.5 < satz < 0.5):
        raise ValueError(fehlt)
    return Pruefwert(satz=satz, cents=cents, zum=zum)


def _vertraege_pruefen(quellen_: list[Quelle], config_dir: Path) -> None:
    """Jeder `beitrag` zeigt auf einen Vertrag, sonst ist es ein Fehler beim Lesen.

    Die Vertragsdateien werden nur gelesen, wenn eine Quelle einen Beitrag nennt.
    """
    if not any(q.beitrag for q in quellen_):
        return
    from finctl import abos

    bekannt = {v["id"] for art, (basis, eigen, _) in abos.ARTEN.items()
               for v in abos.laden(config_dir / basis, config_dir / eigen, art)}
    for q in quellen_:
        if q.beitrag and q.beitrag not in bekannt:
            raise ValueError(f"renten.yaml, {q.id}: beitrag „{q.beitrag}“ ist kein Vertrag "
                             "in abos*.yaml oder versicherungen*.yaml")


def _zahl(wert) -> float | None:
    return None if wert in (None, "") else float(wert)


_UNGELESEN: Any = object()


def beginn(q: Quelle, rentenbeginn: date | None = _UNGELESEN) -> date | None:
    """Ab wann die Quelle zahlt -- ohne eigenes Datum ab dem Rentenbeginn.

    Wer mehrere Quellen fragt, liest den Rentenbeginn einmal und reicht ihn
    herein: Er kommt aus zwei Dateien, und `None` (kein Geburtsdatum) ist
    eine gueltige Antwort, deshalb steht der Marker `_UNGELESEN` fuer "lies es".
    """
    if q.ab:
        return q.ab
    if rentenbeginn is not _UNGELESEN:
        return rentenbeginn
    from finctl import person

    return person.rentenbeginn()


def nominal_cents(q: Quelle, im_jahr: int, inflation_pa: float,
                  basis_jahr: int | None = None) -> int:
    """Der Betrag in Geld des Jahres `im_jahr`.

    Heutige Kaufkraft wird mit der Inflation fortgeschrieben, vom Jahr des
    Schreibens an; eine nominale Zahl bleibt, wie sie ist. 2.000 heute werden
    bei 2 % und Rentenbeginn in 35 Jahren rund 4.000.
    """
    if q.kaufkraft == "nominal":
        return q.cents
    basis = basis_jahr or (q.stand.year if q.stand else date.today().year)
    return int(round(q.cents * (1.0 + inflation_pa) ** (im_jahr - basis)))


#: Der Satz der betrieblichen Altersvorsorge wird zwischen diesen Grenzen gesucht.
_SATZ_GRENZEN = (-0.5, 0.5)


def _endwert(q: Quelle, beginn: date, satz: float,
             anteil_im_monat: Callable[[date], float | None] | None = None,
             gehalt_bis: date | None = None) -> float:
    """Der Wert zu `beginn`: Stand zum Monat des Schreibens, je Monat verzinst und
    um den Beitrag des Arbeitgebers erhoeht (ein Zwoelftel, am Monatsende).

    `anteil_im_monat` sagt je Monat, welcher Teil des Beitrags noch fliesst (None:
    alles) -- die Teilzeit. Ab `gehalt_bis` endet er ganz: ohne Gehalt zahlt
    der Arbeitgeber nicht.
    """
    monatlich = (1.0 + satz) ** (1 / 12)
    je_monat = q.beitrag_ag_cents / 12
    wert = float(q.stand_cents)
    monat = date(q.stand_wert.year, q.stand_wert.month, 1)
    while monat < beginn:
        beitrag = je_monat
        if anteil_im_monat is not None:
            anteil = anteil_im_monat(monat)
            beitrag = 0.0 if gehalt_bis is not None and monat >= gehalt_bis \
                else je_monat * (1.0 if anteil is None else anteil)
        wert = wert * monatlich + beitrag
        monat = date(monat.year + monat.month // 12, monat.month % 12 + 1, 1)
    return wert


@lru_cache(maxsize=64)
def satz_zu(q: Quelle, beginn: date, ziel_cents: int) -> float | None:
    """Der Jahressatz, mit dem Stand plus Beitrag zu `beginn` genau `ziel_cents` ergeben.

    None ohne Modell, wenn `beginn` nicht nach dem Monat des Stands liegt (dann gibt
    es nichts zu verzinsen) und wenn kein Satz zwischen -50 und +50 % den Betrag
    erreicht.
    """
    if not q.hat_modell or beginn <= date(q.stand_wert.year, q.stand_wert.month, 1):
        return None
    unten, oben = _SATZ_GRENZEN
    if not _endwert(q, beginn, unten) <= ziel_cents <= _endwert(q, beginn, oben):
        return None
    for _ in range(200):
        mitte = (unten + oben) / 2
        if _endwert(q, beginn, mitte) < ziel_cents:
            unten = mitte
        else:
            oben = mitte
    return (unten + oben) / 2


def satz(q: Quelle, beginn: date) -> float | None:
    """Der Jahressatz, mit dem Stand plus Beitrag zu `beginn` genau `cents` ergeben.

    Er steht in keiner Datei: Die Mitteilung nennt ihn nicht, und der Haushalt
    tippt keinen. None ohne Modell oder wenn `beginn` nicht nach dem Monat des
    Stands liegt. Einen Betrag, den kein Satz zwischen -50 und +50 % erreicht,
    kann das Modell nicht tragen: Fehler.
    """
    s = satz_zu(q, beginn, q.cents)
    if s is None and q.hat_modell and beginn > date(q.stand_wert.year, q.stand_wert.month, 1):
        unten, oben = _SATZ_GRENZEN
        raise ValueError(f"renten.yaml, {q.id}: kein Satz zwischen {unten:.0%} und "
                         f"{oben:.0%} fuehrt von Stand und Beitrag zu {q.cents / 100:,.2f} "
                         f"zum {beginn:%Y-%m}")
    return s


def teilzeit_ab(anteil: float, ab: date) -> Callable[[date], float | None]:
    """Der Anteil je Monat bei einer Teilzeit mit `anteil` ab `ab` (davor: voll)."""
    return lambda monat: anteil if monat >= ab else None


def auszahlung_cents(q: Quelle, beginn: date,
                     anteil_im_monat: Callable[[date], float | None] | None = None,
                     gehalt_bis: date | None = None) -> int:
    """Was die Quelle zu `beginn` auszahlt, nominal und vor Abzug.

    Ohne Modell, ohne Teilzeit (`anteil_im_monat` None) oder ohne Monate zum
    Verzinsen ist es `cents`, wie im Schreiben. Mit Teilzeit rechnet derselbe
    Satz mit dem Beitrag, der noch fliesst (`_endwert`).
    """
    s = satz(q, beginn)
    if s is None or anteil_im_monat is None:
        return q.cents
    return round(_endwert(q, beginn, s, anteil_im_monat, gehalt_bis))


def _betrag(wert, q: Quelle):
    cents = int(wert)
    if cents < 0:
        raise ValueError("Betrag ohne Vorzeichen")
    return None if cents == q.basis_cents else cents


def _bezug_ab(wert, q: Quelle):
    ab = str(wert or "").strip()
    if ab and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", ab):
        raise ValueError("Bezug ab als JJJJ-MM")
    # Leer heisst: zurueck auf die Basisdatei -- dort leer bedeutet
    # Rentenbeginn.
    if not ab or (q.basis_ab and ab == q.basis_ab.strftime("%Y-%m")):
        return None
    return ab


def _stand(wert, _q: Quelle):
    if not wert:
        return None
    stand = _datum(wert)
    if stand > date.today():
        raise ValueError("Stand liegt in der Zukunft")
    return stand.isoformat()


def _notiz(wert, _q: Quelle):
    return str(wert or "").strip()[:2000] or None


def _kosten(wert, q: Quelle):
    """Effektivkosten als Anteil, 0 bis 10 %. Leer: nicht bekannt."""
    if wert in (None, ""):
        return None
    kosten = float(wert)
    if not 0 <= kosten <= 0.1:
        raise ValueError("Effektivkosten zwischen 0 und 10 %")
    return round(kosten, 5)


#: Je Feld: wie es geprueft wird. None heisst "wie die Basisdatei" und nimmt
#: das Feld aus dem Overlay (nur-abweichungen-speichern). Die Notiz folgt der
#: Datumsregel und steht deshalb nicht hier (`setzen`).
_FELDER = {"cents": _betrag, "ab": _bezug_ab, "stand": _stand, "kosten_pa": _kosten}


def setzen(kennung: str, felder: dict, config_dir: Path | None = None) -> None:
    """Aus dem Monatsabschluss: Betrag, Bezug ab, Stand und Notiz einer Quelle.

    `entfernen` nimmt die Quelle aus dem Overlay -- dann gilt wieder die
    Basisdatei. Ein leerer Stand laesst den gespeicherten stehen.
    """
    config_dir = config_dir or CONFIG_DIR
    basis = {q.id: q for q in quellen(config_dir)}
    if kennung not in basis:
        raise ValueError(f"Keine Rentenquelle „{kennung}“")
    roh = _yaml(config_dir / EIGEN)
    eigen = dict(roh.get("renten") or {})
    eintrag = {} if felder.get("entfernen") else dict(eigen.get(kennung) or {})
    for feld, pruefen in _FELDER.items():
        if feld not in felder or (feld == "stand" and not felder[feld]):
            continue
        wert = pruefen(felder[feld], basis[kennung])
        if wert is None:
            eintrag.pop(feld, None)
        else:
            eintrag[feld] = wert
    if "notiz" in felder:
        roh_quellen = [*(_yaml(config_dir / BASIS).get("renten") or []),
                       *(roh.get("neu") or [])]
        grund = next((e for e in roh_quellen if str(e.get("id")) == kennung), {})
        _notizen.setzen(eintrag, _notiz(felder["notiz"], basis[kennung]) or "",
                        basis=grund, alt=NOTIZ_ALT)
    if eintrag:
        eigen[kennung] = eintrag
    else:
        eigen.pop(kennung, None)
    roh["renten"] = eigen
    _schreiben(config_dir, roh)


def _kennung(name: str, vergeben: set[str]) -> str:
    stamm = re.sub(r"[^a-z0-9]+", "-", name.lower()
                   .translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})))
    stamm = stamm.strip("-")[:40] or "rente"
    kennung, n = stamm, 2
    while kennung in vergeben:
        kennung, n = f"{stamm}-{n}", n + 1
    return kennung


def anlegen(felder: dict, config_dir: Path | None = None) -> str:
    """Eine Rente oder Police aus dem Monatsabschluss anlegen.

    Immer NOMINAL, wie sie im Schreiben steht: nach heutiger Kaufkraft zu
    fragen hiesse, eine Zahl zu verlangen, die in keinem Schreiben steht --
    die DRV nennt ihre ohne Anpassungen, eine Police in Euro des Auszahlungs-
    jahres. Nominal ohne Anpassung ist die vorsichtige Lesart.
    """
    config_dir = config_dir or CONFIG_DIR
    name = str(felder.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("Name fehlt")
    art = str(felder.get("art") or "rente")
    if art not in ARTEN:
        raise ValueError(f"Art {', '.join(ARTEN)}")
    if felder.get("cents") in (None, ""):
        raise ValueError("Betrag fehlt")
    vorlage = Quelle(id="", name=name, art=art, cents=0)
    eintrag = {"id": _kennung(name, {q.id for q in quellen(config_dir)}),
               "name": name, "art": art, "kaufkraft": "nominal",
               "cents": _betrag(felder["cents"], vorlage)}
    for feld, pruefen in (("ab", _bezug_ab), ("kosten_pa", _kosten)):
        wert = pruefen(felder.get(feld), vorlage)
        if wert is not None:
            eintrag[feld] = wert
    roh = _yaml(config_dir / EIGEN)
    roh["neu"] = [*(roh.get("neu") or []), eintrag]
    _schreiben(config_dir, roh)
    return eintrag["id"]


def loeschen(kennung: str, config_dir: Path | None = None) -> None:
    """Eine hier angelegte Quelle entfernen. Was in renten.yaml steht, bleibt."""
    config_dir = config_dir or CONFIG_DIR
    roh = _yaml(config_dir / EIGEN)
    neu = roh.get("neu") or []
    if not any(str(e.get("id")) == kennung for e in neu):
        raise ValueError(f"„{kennung}“ steht in renten.yaml und bleibt dort")
    roh["neu"] = [e for e in neu if str(e.get("id")) != kennung]
    (roh.get("renten") or {}).pop(kennung, None)
    _schreiben(config_dir, roh)


def _schreiben(config_dir: Path, roh: dict) -> None:
    schreiben_wenn_geaendert(
        config_dir / EIGEN, KOPF + yaml.safe_dump(roh, allow_unicode=True, sort_keys=True))

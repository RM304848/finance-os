"""Die Erinnerung zum Monatsabschluss (ADR 0003): wann sie geht, an wen, und nur einmal im Monat.

Der Abschluss und das Senden sind hier ersetzt: die Regel (Tag, Uhrzeit, Anspruch, Empfaenger)
wird ohne Hauptbuch geprueft. Die Zahlen kommen aus einer Attrappe, damit kein Test an den
erfundenen Haushalt gebunden ist.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
import sqlite3
from zoneinfo import ZoneInfo

import pytest
from melden import abos as melden_abos

from finos import anmeldung, erinnerung, push
from finos import monatsabschluss as ma
from finos.ledger import db as ledger
from finos.web import basis

BERLIN = ZoneInfo("Europe/Berlin")
ENDPUNKT = "https://push.example.org/v1/geraet-{}"


def um(lokal: str) -> dt.datetime:
    """Eine Uhrzeit in Berlin, als Zeitpunkt mit Zeitzone."""
    return dt.datetime.fromisoformat(lokal).replace(tzinfo=BERLIN)


def abschluss_mit(konten: int, stande: int) -> ma.Abschluss:
    """Offene Kontoauszuege (`konten`) und andere offene Staende (`stande`)."""
    posten = [ma.Posten(id=f"k{i}", name=f"Konto Muster {i}", gruppe="konten",
                        periode="2026-12") for i in range(konten)]
    posten += [ma.Posten(id=f"s{i}", name=f"Stand Muster {i}", gruppe="vermoegen",
                         periode="2026-12") for i in range(stande)]
    return ma.Abschluss("2026-12", "2026", posten)


@pytest.fixture
def hauptbuch(tmp_path, monkeypatch):
    """Ein Hauptbuch mit Zugangstabellen und Push-Tabellen, ein Zugang darauf, und die Sendung
    protokolliert statt gesendet."""
    pfad = tmp_path / "hauptbuch.sqlite"
    z = anmeldung.neu(env={}, store=pfad)
    con = ledger.connect(pfad)
    gesendet: list[tuple[str, dict]] = []

    def senden(con_, abo, nutzlast):
        gesendet.append((abo["endpunkt"], nutzlast))
        return True

    monkeypatch.setattr(push, "senden", senden)
    anzahl = {"konten": 0, "stande": 0, "aufrufe": 0}

    def abschluss(conn, heute):
        anzahl["aufrufe"] += 1
        return abschluss_mit(anzahl["konten"], anzahl["stande"])

    monkeypatch.setattr(ma, "abschluss", abschluss)
    return {"z": z, "con": con, "gesendet": gesendet, "anzahl": anzahl}


def _nutzer(h, name: str, *rollen: str) -> str:
    return h["z"].store.add_user(name, None, rollen)


def _abo(h, nutzer_id: str, nummer: int) -> None:
    melden_abos.speichern(h["con"], nutzer_id, ENDPUNKT.format(nummer), "AAAA", "BBBB")


def _claims(h) -> int:
    return h["con"].execute("SELECT COUNT(*) FROM push_erinnerung").fetchone()[0]


def test_am_vierten_passiert_nichts(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 3
    assert erinnerung.tick(h["con"], um("2026-12-04 10:00")) is None
    assert h["gesendet"] == [] and _claims(h) == 0


def test_vor_neun_uhr_passiert_nichts(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 3
    assert erinnerung.tick(h["con"], um("2026-12-05 08:59")) is None
    assert h["gesendet"] == [] and _claims(h) == 0


def test_am_fuenften_ab_neun_eine_meldung_mit_den_auszuegen(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 3
    ergebnis = erinnerung.tick(h["con"], um("2026-12-05 09:00"))
    assert ergebnis == erinnerung.Ergebnis("2026-12", 3, 1, 1)
    [(endpunkt, nutzlast)] = h["gesendet"]
    assert endpunkt == ENDPUNKT.format(1)
    assert nutzlast["text"] == "3 Kontoauszüge fehlen."
    assert nutzlast["titel"] == "Monatsabschluss"
    assert nutzlast["url"].endswith("/monatsabschluss")


def test_die_meldung_nennt_keine_konten_und_nur_anzahlen(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"].update(konten=7, stande=2)
    erinnerung.tick(h["con"], um("2026-12-05 09:00"))
    [(_, nutzlast)] = h["gesendet"]
    roh = json.dumps(nutzlast, ensure_ascii=False)
    assert re.findall(r"\d+", nutzlast["text"]) == ["7", "2"]
    assert "Konto Muster" not in roh and "Stand Muster" not in roh and "€" not in roh


@pytest.mark.parametrize(("k", "o", "text"), [
    (1, 0, "1 Kontoauszug fehlt."),
    (2, 0, "2 Kontoauszüge fehlen."),
    (0, 1, "1 Stand ist noch offen."),
    (0, 3, "3 Stände sind noch offen."),
    (1, 1, "1 Kontoauszug fehlt, dazu 1 weiterer Stand."),
    (1, 2, "1 Kontoauszug fehlt, dazu 2 weitere Stände."),
    (2, 1, "2 Kontoauszüge fehlen, dazu 1 weiterer Stand."),
    (3, 4, "3 Kontoauszüge fehlen, dazu 4 weitere Stände."),
])
def test_der_text_zaehlt_auszuege_zuerst_und_unterscheidet_ein_und_mehrere(k, o, text):
    assert erinnerung.nutzlast(k, o)["text"] == text


def test_nur_andere_staende_sprechen_nicht_von_auszuegen(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"].update(konten=0, stande=2)
    ergebnis = erinnerung.tick(h["con"], um("2026-12-05 09:00"))
    assert ergebnis == erinnerung.Ergebnis("2026-12", 2, 1, 1)
    assert h["gesendet"][0][1]["text"] == "2 Stände sind noch offen."


def test_erledigte_positionen_zaehlen_nicht(hauptbuch, monkeypatch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    erledigt = ma.Abschluss("2026-12", "2026", [
        ma.Posten(id="a", name="A", gruppe="konten", periode="2026-12", erledigt=True),
        ma.Posten(id="b", name="B", gruppe="vermoegen", periode="2026-12", erledigt=False)])
    monkeypatch.setattr(ma, "abschluss", lambda conn, heute: erledigt)
    assert erinnerung.tick(h["con"], um("2026-12-05 09:00")) == erinnerung.Ergebnis(
        "2026-12", 1, 1, 1)
    assert h["gesendet"][0][1]["text"] == "1 Stand ist noch offen."


def test_zweiter_lauf_am_selben_tag_sendet_nicht_noch_einmal(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 2
    assert erinnerung.tick(h["con"], um("2026-12-05 09:00")) is not None
    assert erinnerung.tick(h["con"], um("2026-12-05 09:01")) is None
    assert erinnerung.tick(h["con"], um("2026-12-05 17:30")) is None
    assert len(h["gesendet"]) == 1


def test_am_sechsten_wird_nicht_nachgeholt(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 2
    assert erinnerung.tick(h["con"], um("2026-12-06 09:30")) is None
    assert h["gesendet"] == [] and _claims(h) == 0


def test_nichts_offen_beansprucht_den_monat_trotzdem(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    assert erinnerung.tick(h["con"], um("2026-12-05 09:00")) == erinnerung.Ergebnis(
        "2026-12", 0, 0, 0)
    assert h["gesendet"] == [] and _claims(h) == 1
    # Der zweite Lauf rechnet den Abschluss nicht noch einmal aus.
    assert erinnerung.tick(h["con"], um("2026-12-05 09:01")) is None
    assert h["anzahl"]["aufrufe"] == 1


def test_ohne_abo_keine_meldung_aber_der_monat_ist_verbraucht(hauptbuch):
    h = hauptbuch
    h["anzahl"]["konten"] = 2
    assert erinnerung.tick(h["con"], um("2026-12-05 09:00")) == erinnerung.Ergebnis(
        "2026-12", 2, 0, 0)
    assert h["gesendet"] == [] and _claims(h) == 1


def test_neuer_monat_sendet_wieder(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 1
    assert erinnerung.tick(h["con"], um("2026-12-05 09:00")) is not None
    assert erinnerung.tick(h["con"], um("2027-01-05 09:00")) is not None
    assert len(h["gesendet"]) == 2 and _claims(h) == 2


def test_nur_wer_den_abschluss_sieht_bekommt_die_meldung(hauptbuch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    _abo(h, _nutzer(h, "Cem", "superuser"), 2)
    _abo(h, _nutzer(h, "Ben", "admin"), 3)          # der Betreiber sieht keine Finanzseite
    h["anzahl"]["konten"] = 1
    ergebnis = erinnerung.tick(h["con"], um("2026-12-05 09:00"))
    assert (ergebnis.abos, ergebnis.gesendet) == (2, 2)
    assert {endpunkt for endpunkt, _ in h["gesendet"]} == {ENDPUNKT.format(1), ENDPUNKT.format(2)}


@pytest.mark.parametrize(("utc", "gesendet"), [("2026-12-05T07:59:00+00:00", 0),
                                                ("2026-12-05T08:00:00+00:00", 1)])
def test_die_uhr_ist_berlin_und_nicht_utc(hauptbuch, utc, gesendet):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)
    h["anzahl"]["konten"] = 1
    erinnerung.tick(h["con"], dt.datetime.fromisoformat(utc))
    assert len(h["gesendet"]) == gesendet


def test_ein_fehler_nach_dem_anspruch_sperrt_den_monat(hauptbuch, monkeypatch):
    h = hauptbuch
    _abo(h, _nutzer(h, "Anna", "user"), 1)

    def kaputt(conn, heute):
        raise sqlite3.OperationalError("boom")

    monkeypatch.setattr(ma, "abschluss", kaputt)
    with pytest.raises(sqlite3.OperationalError):
        erinnerung.tick(h["con"], um("2026-12-05 09:00"))
    # `tick` wirft; die Schleife faengt es. Der Monat ist beansprucht, also kommt nichts doppelt.
    assert _claims(h) == 1


def test_die_schleife_ist_mit_umgebung_abschaltbar(monkeypatch):
    monkeypatch.setenv("FINOS_ERINNERUNG", "0")
    assert not erinnerung.aktiv()

    async def lebt():
        async with erinnerung.laufen() as aufgabe:
            return aufgabe

    assert asyncio.run(lebt()) is None


def test_die_schleife_stirbt_nicht_an_einem_durchlauf(monkeypatch, caplog):
    def kaputt():
        raise RuntimeError("Netz weg")

    schritte = []

    async def schlaf(_sekunden):
        schritte.append(_sekunden)
        if len(schritte) >= 2:
            raise asyncio.CancelledError()

    monkeypatch.setattr(erinnerung, "_durchlauf", kaputt)
    monkeypatch.setattr(erinnerung.asyncio, "sleep", schlaf)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(erinnerung.schleife())
    assert len(schritte) == 2
    assert "verloren" in caplog.text


def test_der_echte_abschluss_laeuft_durch(tmp_path, monkeypatch):
    """Ohne Attrappe: der Weg, den auch die Seite geht, auf einer Kopie des Hauptbuchs der
    Testkopie. Die Kopie haelt den Anspruch fest, nicht die gemeinsame Testdatenbank."""
    quelle = sqlite3.connect(basis.DB_PATH)
    kopie = tmp_path / "hauptbuch.sqlite"
    ziel = sqlite3.connect(kopie)
    quelle.backup(ziel)
    ziel.close()
    quelle.close()
    monkeypatch.setattr(basis, "DB_PATH", kopie)
    monkeypatch.setattr(push, "senden", lambda *a, **k: True)
    con = basis.conn()
    try:
        ergebnis = erinnerung.tick(con, um("2026-12-05 09:00"))
    finally:
        con.close()
    assert ergebnis is None or ergebnis.offen >= 0

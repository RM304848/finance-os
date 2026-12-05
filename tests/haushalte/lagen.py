"""Drei erfundene Haushalte, die nicht wie der Musterhaushalt leben.

Der Musterhaushalt benutzt jede Funktion der App. Diese hier tun das nicht: Sie
haben, was jemand ohne Ueberblick nach der Einrichtung hat -- Konten und zwei
Jahre Auszuege, keine eigene Regel, keinen Kredit, kein Objekt, keinen Plan.
Gemessen wird daran, was die App von selbst schafft (`messen.py`).

- **familie:** zwei Gehaelter, zwei Kinder (Kita und Hort), Hund, selbst bewohntes
  Haus mit Baufinanzierung, geleastes Auto. Ein Girokonto und ein Tagesgeld.
- **alleinerziehend:** ein Gehalt in Teilzeit, ein Kind, Miete, Unterhalt,
  Wohngeld, Ratenkauf, am Monatsende im Dispo. Nur ein Girokonto.
- **rentner:** zwei gesetzliche Renten und eine Betriebsrente, abbezahlte Wohnung
  mit Hausgeld, viel Bargeld, Spenden, Geschenke an Enkel, Steuernachzahlung.

Alles erfunden, alle Betraege rund. Eine Zeile ist
(Tag, Gegenpartei, Buchungstext, Verwendungszweck, Betrag in Cent, IBAN der Gegenseite).
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

Zeile = tuple[int, str, str, str, int, str]


@dataclass(frozen=True)
class Konto:
    id: str
    name: str
    art: str
    iban: str
    profil: str
    anfang: int
    dispo: int = 0


@dataclass(frozen=True)
class Haushalt:
    id: str
    inhaber: str
    konten: tuple[Konto, ...]
    #: (Monat, heute, Zufall) -> {Konto-ID: Zeilen}
    buchungen: Callable[[date, date, random.Random], dict[str, list[Zeile]]]


def _euro(zufall: random.Random, von: int, bis: int) -> int:
    """Ein zufaelliger Betrag in ganzen Euro, als Cent."""
    return zufall.randint(von, bis) * 100


# ------------------------------------------------------------------ Familie

FAM_GIRO = "DE30300000000000000301"
FAM_TAGESGELD = "DE30300000000000000302"


def _familie(monat: date, heute: date, z: random.Random) -> dict[str, list[Zeile]]:
    m = monat.strftime("%m/%Y")
    ich = "Alex Beispiel"
    giro: list[Zeile] = [
        (1, "Bausparkasse Beispiel", "Lastschrift", "Darlehen 9000001 Rate", -140000, ""),
        (1, ich, "Dauerauftrag", "Sparen", -30000, FAM_TAGESGELD),
        (2, "Autoleasing Muster GmbH", "Lastschrift", "Leasingrate Vertrag 5500", -33000, ""),
        (3, "Kita Sonnenschein e.V.", "Lastschrift", f"Elternbeitrag {m}", -28000, ""),
        (3, "Stadt Musterort", "Lastschrift", f"Hortgebuehr {m}", -9000, ""),
        (4, "Stadtwerke Musterort", "Lastschrift", "Abschlag Strom", -11000, ""),
        (4, "Stadtwerke Musterort", "Lastschrift", "Abschlag Gas", -14000, ""),
        (5, "Muster Versicherung AG", "Lastschrift", "Wohngebaeudeversicherung", -4500, ""),
        (6, "Mobilfunk GmbH", "Lastschrift", "Rechnung", -3500, ""),
        (6, "Telefon Muster AG", "Lastschrift", "Festnetz und Internet", -4500, ""),
        (7, "Familienkasse", "Gutschrift", "Kindergeld KG-Nr 123FK000", 50000, ""),
        (10, "Fressnapf", "Kartenzahlung", "Futter", -_euro(z, 40, 70), ""),
        (15, "Netflix International", "Lastschrift", "Abo", -1800, ""),
        (25, "Beispiel GmbH", "Gehalt/Rente", f"Lohn/Gehalt {m}", 420000, ""),
        (25, "Pflegedienst Muster", "Gutschrift", f"Entgelt {m}", 160000, ""),
    ]
    for tag, markt in ((5, "REWE Markt"), (12, "ALDI SUED"), (19, "REWE Markt"),
                       (26, "Lidl"), (29, "ALDI SUED")):
        giro.append((tag, markt, "Kartenzahlung", "Einkauf", -_euro(z, 60, 140), ""))
    giro += [
        (9, "dm-drogerie markt", "Kartenzahlung", "Einkauf", -_euro(z, 20, 50), ""),
        (14, "AMAZON EU", "Lastschrift", "Bestellung", -_euro(z, 20, 80), ""),
        (17, "Geldautomat Volksbank", "Auszahlung", "Bargeld", -10000, ""),
        (21, "Spielwaren Muster", "Kartenzahlung", "Einkauf", -_euro(z, 15, 40), ""),
        (23, "H&M", "Kartenzahlung", "Kinderkleidung", -_euro(z, 30, 80), ""),
        (24, "Baumarkt Muster", "Kartenzahlung", "Einkauf", -_euro(z, 20, 120), ""),
        (27, "Tankstelle Nord", "Kartenzahlung", "Kraftstoff", -_euro(z, 60, 90), ""),
    ]
    if monat.month % 3 == 1:
        giro.append((12, "Schwimmverein Musterort", "Lastschrift", "Beitrag Quartal", -4500, ""))
    if monat.month % 3 == 2:
        giro.append((15, "Stadt Musterort", "Lastschrift", "Grundsteuer", -15000, ""))
    if z.random() < 0.3:
        giro.append((8, "Tierarztpraxis Pfote", "Kartenzahlung", "Behandlung", -_euro(z, 50, 200),
                     ""))
    giro += {
        1: [(15, "HUK Muster", "Lastschrift", "Kfz-Versicherung", -60000, ""),
            (20, "Stadt Musterort", "Lastschrift", "Hundesteuer", -12000, "")],
        3: [(10, "Stadt Musterort", "Lastschrift", "Abfallgebuehren", -30000, ""),
            (12, "Tierversicherung AG", "Lastschrift", "Tierhalterhaftpflicht", -7000, "")],
        4: [(10, "Bundeskasse", "Lastschrift", "Kfz-Steuer", -14000, "")],
        7: [(12, "Stadtwerke Musterort", "Lastschrift", "Jahresabrechnung Nachzahlung",
             -20000, "")],
        8: [(2, "TUI Deutschland", "Lastschrift", "Reise", -280000, ""),
            (20, "Schulbedarf Muster", "Kartenzahlung", "Schulranzen und Hefte", -18000, "")],
        10: [(5, "Finanzamt Musterort", "Gutschrift", "Erstattung ESt", 110000, "")],
        12: [(10, "AMAZON EU", "Lastschrift", "Bestellung", -40000, "")],
    }.get(monat.month, [])
    tagesgeld: list[Zeile] = [(1, ich, "Gutschrift", "Sparen", 30000, FAM_GIRO),
                              (31, "Volksbank", "Abschluss", "Zinsgutschrift", 1000, "")]
    return {"giro": giro, "tagesgeld": tagesgeld}


FAMILIE = Haushalt("familie", "Alex Beispiel", (
    Konto("giro", "Girokonto", "giro", FAM_GIRO, "volksbank_csv", 300000, 200000),
    Konto("tagesgeld", "Tagesgeld", "tagesgeld", FAM_TAGESGELD, "volksbank_csv", 800000),
), _familie)


# ------------------------------------------------------------------ Alleinerziehend

ALL_GIRO = "DE40400000000000000401"


def _alleinerziehend(monat: date, heute: date, z: random.Random) -> dict[str, list[Zeile]]:
    m = monat.strftime("%m/%Y")
    giro: list[Zeile] = [
        (1, "Wohnbau Musterstadt eG", "Dauerauftrag", f"Miete {m}", -85000, ""),
        (2, "Stadtwerke Musterstadt", "Lastschrift", "Abschlag Strom", -6000, ""),
        (3, "Kita Regenbogen", "Lastschrift", "Essensgeld und Beitrag", -12000, ""),
        (4, "Mobilfunk GmbH", "Lastschrift", "Rechnung", -2000, ""),
        (6, "Stadt Musterstadt", "Gutschrift", "Wohngeld", 12000, ""),
        (7, "Familienkasse", "Gutschrift", "Kindergeld KG-Nr 456FK000", 25000, ""),
        (15, "Klarna", "Lastschrift", "Ratenkauf Waschmaschine", -4900, ""),
        (18, "Tanzschule Muster", "Lastschrift", "Kinderkurs", -3500, ""),
        (27, "Pflegeheim Muster gGmbH", "Gehalt/Rente", f"Lohn/Gehalt {m}", 185000, ""),
    ]
    # Der Unterhalt kommt meist, aber nicht immer, und nicht immer am selben Tag.
    if z.random() < 0.8:
        giro.append((z.randint(3, 12), "Sam Beispiel", "Gutschrift", "Unterhalt Kind",
                     30000, ""))
    for tag, markt in ((4, "Lidl"), (11, "ALDI NORD"), (18, "Penny Filiale Muster"),
                       (25, "Lidl")):
        giro.append((tag, markt, "Kartenzahlung", "Einkauf", -_euro(z, 35, 80), ""))
    giro += [
        (9, "Rossmann", "Kartenzahlung", "Einkauf", -_euro(z, 10, 30), ""),
        (13, "KiK Textilien", "Kartenzahlung", "Kleidung", -_euro(z, 15, 40), ""),
        (20, "Geldautomat Sparkasse", "Auszahlung", "Bargeld", -5000, ""),
        (22, "PayPal Europe", "Lastschrift", "Einkauf", -_euro(z, 10, 40), ""),
    ]
    if monat.month % 3 == 0:
        giro.append((30, "Musterbank", "Abschluss", "Sollzinsen Dispositionskredit",
                     -_euro(z, 10, 25), ""))
    giro += {
        2: [(10, "Haftpflicht Versicherung", "Lastschrift", "Jahresbeitrag", -6000, "")],
        6: [(15, "Grundschule Musterstadt", "Ueberweisung", "Klassenfahrt", -15000, "")],
        8: [(20, "Schulbedarf Muster", "Kartenzahlung", "Schulranzen", -12000, "")],
        11: [(10, "Stadtwerke Musterstadt", "Lastschrift", "Nachzahlung Jahresabrechnung",
              -15000, "")],
        12: [(12, "Spielwaren Muster", "Kartenzahlung", "Geschenk", -8000, "")],
    }.get(monat.month, [])
    return {"giro": giro}


ALLEINERZIEHEND = Haushalt("alleinerziehend", "Robin Beispiel", (
    Konto("giro", "Girokonto", "giro", ALL_GIRO, "ing_csv", 20000, 100000),
), _alleinerziehend)


# ------------------------------------------------------------------ Rentner

REN_GIRO = "DE50500000000000000501"
REN_TAGESGELD = "DE50500000000000000502"


def _rentner(monat: date, heute: date, z: random.Random) -> dict[str, list[Zeile]]:
    m = monat.strftime("%m/%Y")
    ich = "Erika und Hans Beispiel"
    giro: list[Zeile] = [
        (1, "Hausverwaltung Muster", "Lastschrift", "Hausgeld", -35000, ""),
        (3, "Stadtwerke Musterdorf", "Lastschrift", "Abschlag Strom", -7000, ""),
        (5, "Telefon Muster AG", "Lastschrift", "Festnetz und Internet", -4000, ""),
        (5, "Tageszeitung Musterdorf", "Lastschrift", "Abo", -4500, ""),
        (8, "Sterbekasse Muster VVaG", "Lastschrift", "Beitrag", -2500, ""),
        (10, "Deutsches Rotes Kreuz", "Lastschrift", "Spende", -2000, ""),
        (15, ich, "Dauerauftrag", "Uebertrag", -20000, REN_TAGESGELD),
        (30, "Deutsche Rentenversicherung", "Gutschrift", f"Rente {m} RV-Nr 00000000",
         165000, ""),
        (30, "Deutsche Rentenversicherung", "Gutschrift", f"Rente {m} RV-Nr 00000001",
         95000, ""),
        (30, "Beispiel Werke Pensionskasse", "Gutschrift", f"Betriebsrente {m}", 30000, ""),
    ]
    for tag in (2, 9, 16, 23):
        giro.append((tag, "Geldautomat Sparkasse", "Auszahlung", "Bargeld", -10000, ""))
    for tag, markt in ((6, "EDEKA Center"), (13, "Kaufland"), (20, "EDEKA Center"),
                       (27, "Kaufland")):
        giro.append((tag, markt, "Kartenzahlung", "Einkauf", -_euro(z, 40, 90), ""))
    giro += [
        (11, "Apotheke am Markt", "Kartenzahlung", "Zuzahlung", -_euro(z, 10, 30), ""),
        (18, "Physiotherapie Muster", "Ueberweisung", "Rechnung", -_euro(z, 20, 60), ""),
        (24, "Hausmeisterservice Muster", "Ueberweisung", "Gartenpflege", -8000, ""),
    ]
    giro += {
        1: [(20, "Auto Versicherung AG", "Lastschrift", "Kfz-Versicherung", -40000, "")],
        3: [(14, "Lena Beispiel", "Ueberweisung", "Geburtstag Enkelin", -10000, "")],
        5: [(2, "Busreisen Muster", "Ueberweisung", "Reise", -150000, "")],
        6: [(10, "Bundeskasse", "Lastschrift", "Kfz-Steuer", -9000, "")],
        9: [(12, "Finanzamt Musterdorf", "Lastschrift", "Nachzahlung ESt", -60000, ""),
            (20, "Jonas Beispiel", "Ueberweisung", "Geburtstag Enkel", -10000, "")],
        10: [(8, "Hoergeraete Muster", "Kartenzahlung", "Eigenanteil", -60000, "")],
        12: [(15, "Lena Beispiel", "Ueberweisung", "Weihnachten", -20000, ""),
             (15, "Jonas Beispiel", "Ueberweisung", "Weihnachten", -20000, "")],
    }.get(monat.month, [])
    tagesgeld: list[Zeile] = [(15, ich, "Gutschrift", "Uebertrag", 20000, REN_GIRO),
                              (31, "Musterbank", "Abschluss", "Zinsgutschrift", 4000, "")]
    return {"giro": giro, "tagesgeld": tagesgeld}


RENTNER = Haushalt("rentner", "Erika und Hans Beispiel", (
    Konto("giro", "Girokonto", "giro", REN_GIRO, "ing_csv", 500000, 0),
    Konto("tagesgeld", "Tagesgeld", "tagesgeld", REN_TAGESGELD, "ing_csv", 4000000),
), _rentner)


ALLE = {h.id: h for h in (FAMILIE, ALLEINERZIEHEND, RENTNER)}

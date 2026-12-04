"""Das europaeische Datumsformat an der Grenze zum Menschen.

Innen -- Hauptbuch, `config/`, Rechnungen, Adressen der Links -- bleibt alles ISO. Beim
Ausgeben einer Seite wird `2026-09-04` zu `04.09.2026` und `2026-09` zu `09.2026`; was in
dieser Form ankommt (Feld, Formular, JSON), wird vor der Route wieder ISO. Eine Stelle statt
hundert Vorlagen (docs/design_conventions.yaml, datum-deutsch).

Nicht angefasst: Skripte, Stile, Code, der Verwendungszweck der Bank (`.raw`) und Notizen
(`.notiztext`, `textarea`) -- das ist fremder oder eigener Wortlaut.
"""

from __future__ import annotations

import json
import re

from starlette.datastructures import QueryParams

_JAHR = r"(?:19|20|21)\d{2}"
_MONAT = r"(?:0[1-9]|1[0-2])"
_TAG = r"(?:0[1-9]|[12]\d|3[01])"
#: Nicht mitten in einem Wort, Pfad oder Dateinamen (`x_2026-10-25.md`, `vertrag-2026-01`).
_VOR = r"(?<![\w./\\=-])"
_NACH = r"(?![\w-]|\.\w)"

_ISO_ZEIT = re.compile(rf"{_VOR}({_JAHR})-({_MONAT})-({_TAG})[T ](\d{{2}}:\d{{2}})"
                       r"(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?")
_ISO_TAG = re.compile(rf"{_VOR}({_JAHR})-({_MONAT})-({_TAG}){_NACH}")
_ISO_MONAT = re.compile(rf"{_VOR}({_JAHR})-({_MONAT}){_NACH}")

_DE_TAG = re.compile(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\s*")
_DE_MONAT = re.compile(r"\s*(\d{2})\.(\d{4})\s*")


def deutsch(text: str) -> str:
    """Alle ISO-Daten und -Monate in `text` als TT.MM.JJJJ und MM.JJJJ."""
    text = _ISO_ZEIT.sub(r"\3.\2.\1, \4", text)
    text = _ISO_TAG.sub(r"\3.\2.\1", text)
    return _ISO_MONAT.sub(r"\2.\1", text)


def iso(wert: str) -> str:
    """Ein ganzes Datum oder ein ganzer Monat in deutscher Form als ISO; alles andere bleibt."""
    if m := _DE_TAG.fullmatch(wert):
        tag, monat, jahr = int(m[1]), int(m[2]), m[3]
        if 1 <= tag <= 31 and 1 <= monat <= 12:
            return f"{jahr}-{monat:02d}-{tag:02d}"
    if (m := _DE_MONAT.fullmatch(wert)) and 1 <= int(m[1]) <= 12:
        return f"{m[2]}-{m[1]}"
    return wert


def meldung(text: str) -> str:
    """Eine Fehlermeldung an das Formular: Daten und verlangte Form wie auf der Seite.

    Meldungen ueber eine YAML-Datei bleiben, wie sie sind: dort steht ISO."""
    if ".yaml" in text:
        return text
    return deutsch(text.replace("JJJJ-MM-TT", "TT.MM.JJJJ").replace("JJJJ-MM", "MM.JJJJ"))


# ------------------------------------------------------------------- Seiten

#: Kommentar, ein Block mit fremdem Inhalt als Ganzes, oder ein einzelnes Tag.
_TEILE = re.compile(r"""(<!--.*?-->"""
                    r"""|<(script|style|textarea|code|pre)\b.*?</\2\s*>"""
                    r"""|<[a-zA-Z/!](?:"[^"]*"|'[^']*'|[^<>"'])*>)""", re.S | re.I)
_FREMD = re.compile(r"""class=["'](?:[^"']*\s)?(?:raw|notiztext)(?:\s[^"']*)?["']""")
_SICHTBAR = re.compile(r"""(\s(?:placeholder|title|aria-label)=")([^"]*)(")""")
_WERT = re.compile(rf"""(\svalue=")((?:{_JAHR})-{_MONAT}(?:-{_TAG})?)(")""")
_TEXTAREA = re.compile(r"(<textarea\b[^>]*>)", re.I)


def _tag_deutsch(tag: str) -> str:
    tag = _SICHTBAR.sub(lambda m: m[1] + deutsch(m[2]) + m[3], tag)
    if tag[:6].lower() == "<input" and 'type="hidden"' not in tag:
        tag = _WERT.sub(lambda m: m[1] + deutsch(m[2]) + m[3], tag)
    return tag


def html_deutsch(html: str) -> str:
    """Eine Seite oder ein Stueck davon, mit Daten in deutscher Form."""
    out, ende, fremd = [], 0, False
    for m in _TEILE.finditer(html):
        text = html[ende:m.start()]
        out.append(text if fremd else deutsch(text))
        teil, block, ende = m[0], (m[2] or "").lower(), m.end()
        fremd = False
        if teil.startswith("<!--") or block in ("script", "style", "code", "pre"):
            out.append(teil)
        elif block == "textarea":
            kopf = _TEXTAREA.match(teil)[1]
            out.append(_tag_deutsch(kopf) + teil[len(kopf):])
        else:
            fremd = bool(_FREMD.search(teil))
            out.append(_tag_deutsch(teil))
    out.append(deutsch(html[ende:]))
    return "".join(out)


# ------------------------------------------------------------------- Eingaben

#: Felder mit eigenem Wortlaut: dort bleibt, was getippt wurde.
_WORTLAUT = ("notiz", "note", "warum", "name", "label", "titel", "pattern", "muster", "enthaelt",
             "contains", "regex", "text_raw", "passwort", "password")


def _eingabe(wert, schluessel: str = ""):
    if isinstance(wert, dict):
        return {k: _eingabe(v, str(k)) for k, v in wert.items()}
    if isinstance(wert, list):
        return [_eingabe(v, schluessel) for v in wert]
    if isinstance(wert, str) and schluessel not in _WORTLAUT:
        return iso(wert)
    return wert


def _paare(roh: bytes) -> bytes:
    paare = QueryParams(roh.decode("latin-1")).multi_items()
    neu = [(k, _eingabe(v, k)) for k, v in paare]
    return str(QueryParams(neu)).encode("ascii") if neu != paare else roh


def _rumpf(art: bytes, body: bytes) -> bytes:
    """Der Rumpf einer Anfrage mit ISO-Daten; unveraendert, wenn nichts umzuschreiben ist."""
    if art == b"application/x-www-form-urlencoded":
        return _paare(body)
    try:
        daten = json.loads(body)
    except ValueError:
        return body
    geaendert = _eingabe(daten)
    return body if geaendert == daten else json.dumps(geaendert).encode()


async def _alles(receive) -> bytes | None:
    """Der ganze Rumpf, oder None, wenn die Verbindung vorher abbricht."""
    body, mehr = b"", True
    while mehr:
        nachricht = await receive()
        if nachricht["type"] != "http.request":
            return None
        body += nachricht.get("body", b"")
        mehr = nachricht.get("more_body", False)
    return body


def _einmal(body: bytes, receive):
    """Ein `receive`, das zuerst `body` liefert und danach wie das echte weitermacht."""
    offen = [{"type": "http.request", "body": body, "more_body": False}]

    async def wieder():
        return offen.pop() if offen else await receive()

    return wieder


class Datumsformat:
    """ASGI-Schicht: deutsche Daten kommen als ISO an. (Raus: `html_deutsch`, server.py.)"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            if scope.get("query_string"):
                scope = {**scope, "query_string": _paare(scope["query_string"])}
            art = dict(scope.get("headers") or []).get(b"content-type", b"").split(b";")[0]
            if scope["method"] not in ("GET", "HEAD") and art.strip() in (
                    b"application/json", b"application/x-www-form-urlencoded"):
                body = await _alles(receive)
                if body is None:
                    return
                neu = _rumpf(art.strip(), body)
                if neu != body:
                    headers = [(k, v) for k, v in scope["headers"] if k != b"content-length"]
                    laenge = (b"content-length", str(len(neu)).encode())
                    scope = {**scope, "headers": [*headers, laenge]}
                receive = _einmal(neu, receive)
        await self.app(scope, receive, send)

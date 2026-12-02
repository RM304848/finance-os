"""Finance OS auf dem Telefon: installierbar, ohne Anmeldung fuer Manifest und Symbole,
und der Service Worker cacht nichts als die Seite "nicht erreichbar".

docs/design_conventions.yaml: `telefon-als-app`. Was sich am Markup pruefen laesst,
prueft dort `datei_enthaelt`; hier steht, was der Server liefert.
"""

from __future__ import annotations

import re
import struct

from fastapi.testclient import TestClient

import finos.web.server as srv
from finos.web import basis


def _png_groesse(inhalt: bytes) -> tuple[int, int]:
    assert inhalt[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", inhalt[16:24])


def test_manifest_macht_eine_eigenstaendige_app():
    antwort = TestClient(srv.app).get("/manifest.webmanifest")
    assert antwort.status_code == 200
    assert antwort.headers["content-type"].startswith("application/manifest+json")
    m = antwort.json()
    assert m["display"] == "standalone" and m["scope"] == "/"
    assert m["background_color"] == m["theme_color"] == basis.grundfarbe()
    assert re.fullmatch(r"#[0-9a-f]{6}", basis.grundfarbe())
    arten = {(i["sizes"], i["purpose"]) for i in m["icons"]}
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= arten


def test_symbole_sind_da_und_so_gross_wie_angegeben():
    client = TestClient(srv.app)
    for symbol in client.get("/manifest.webmanifest").json()["icons"]:
        antwort = client.get(symbol["src"])
        assert antwort.status_code == 200, symbol["src"]
        if symbol["type"] == "image/png":
            n = int(symbol["sizes"].split("x")[0])
            assert _png_groesse(antwort.content) == (n, n), symbol["src"]
    assert _png_groesse(client.get("/statisch/symbol-180.png").content) == (180, 180)


def test_service_worker_cacht_nur_die_offline_seite():
    client = TestClient(srv.app)
    antwort = client.get("/sw.js")
    assert antwort.status_code == 200 and "javascript" in antwort.headers["content-type"]
    assert antwort.headers["cache-control"] == "no-cache"
    sw = antwort.text
    assert re.findall(r"\.add(?:All)?\(([^)]*)\)", sw) == ["OFFLINE"]
    assert 'const OFFLINE = "/statisch/offline.html";' in sw
    assert 'if (ereignis.request.mode !== "navigate") return;' in sw
    assert ".put(" not in sw
    assert "nicht erreichbar" in client.get("/statisch/offline.html").text



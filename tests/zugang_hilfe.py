"""Bausteine fuer die Tests der Anmeldung: ein Zugang auf eigener Datei, in jedem Modus."""

from __future__ import annotations

from fastapi.testclient import TestClient

from finos import anmeldung

PASSWORT = "pytest-geheim-1"

POCKET = {
    "FINOS_LOGIN": "pocket-id",
    "FINOS_OIDC_ISSUER": "https://id.example.test",
    "FINOS_OIDC_CLIENT_ID": "client-finos",
    "FINOS_OIDC_CLIENT_SECRET": "geheim",
    "FINOS_PUBLIC_URL": "https://finos.example.test",
}


def zugang_einsetzen(monkeypatch, tmp_path, env=None):
    """Ein frisches `Zugang` auf einer Wegwerfdatei; die App fragt ab jetzt dieses."""
    z = anmeldung.neu(env=env if env is not None else {}, store=tmp_path / "zugang.sqlite")
    monkeypatch.setattr(anmeldung, "zugang", lambda: z)
    return z


def client(**kwargs) -> TestClient:
    from finos.web.server import app

    return TestClient(app, follow_redirects=False, raise_server_exceptions=False, **kwargs)


def anmelden(c: TestClient, name: str, passwort: str = PASSWORT) -> None:
    antwort = c.post("/anmeldung", data={"name": name, "password": passwort})
    assert antwort.status_code == 303, antwort.text


def routen():
    """Jede Route der App als (Methode, Pfadvorlage); `/statisch` zaehlt als eine."""
    from finos.web.server import app

    for r in app.routes:
        for x in (r.original_router.routes if hasattr(r, "original_router") else [r]):
            for m in sorted(set(getattr(x, "methods", None) or ()) - {"HEAD", "OPTIONS"}):
                yield m, x.path


def konkret(vorlage: str) -> str:
    import re

    return re.sub(r"\{[^}]+\}", "1", vorlage)

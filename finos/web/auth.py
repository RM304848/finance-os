"""Wo der Server hoert (`config/server.yaml`) und woher ein schreibender Aufruf kommt.

Wer sich anmelden darf, regelt seit der Anbindung an zugang `finos/konten.py`, wer was darf
`finos/zugriff.py`. Hier bleiben `host` und `port` und die Herkunftspruefung.

KEIN TLS. Auf dem Weg Telefon -> Router verschluesselt das VPN des Besitzers, der Rest ist
sein eigenes Heimnetz (auf dem Heimserver davor ein Proxy mit HTTPS). Ein selbstsigniertes
Zertifikat, das jeder Browser anmeckert, kostet mehr Vertrauen als es schafft -- und ein
Nutzer, der gelernt hat, Zertifikatswarnungen wegzuklicken, ist schlechter dran als vorher.
"""

from __future__ import annotations

from finos.pfade import CONFIG_DIR

PFAD = CONFIG_DIR / "server.yaml"
KOPF = """# Wie der Server erreichbar ist.
#
# `host` steht bewusst hier und nicht nur als Kommandozeilenschalter: ein
# Schalter wird vergessen, eine Datei nicht. 127.0.0.1 heisst "nur dieser
# Rechner"; 0.0.0.0 heisst "jedes Geraet im Netz", und dann MUSS eine Anmeldung
# gewaehlt sein -- `finos serve` verweigert sonst den Start. Wer sich anmelden
# darf, steht nicht hier, sondern im Hauptbuch (Seite "Zugang").

"""


def laden() -> dict:
    import yaml

    if not PFAD.exists():
        return {}
    return yaml.safe_load(PFAD.read_text(encoding="utf-8")) or {}


def _schreiben(spec: dict) -> None:
    import yaml

    PFAD.write_text(KOPF + yaml.safe_dump(spec, allow_unicode=True, sort_keys=True),
                    encoding="utf-8")


def bindung() -> tuple[str, int]:
    spec = laden()
    return str(spec.get("host") or "127.0.0.1"), int(spec.get("port") or 8765)


def herkunft_passt(origin: str | None, host: str | None) -> bool:
    """Kommt der schreibende Aufruf von dieser Seite?

    Ohne diese Pruefung kann eine beliebige Webseite, die im selben Browser
    offen ist, einen POST auf /api/categorize schicken -- Formulardaten loesen
    keine Vorabanfrage aus. Lesen kann sie die Antwort nicht, eine Kategorie
    umbiegen schon.

    FEHLT der Origin-Kopf, wird durchgelassen: Aufrufe aus der Kommandozeile
    und aus Tests haben keinen. Der Angriff, um den es geht, kommt aus einem
    Browser, und der setzt ihn immer.
    """
    if not origin:
        return True
    if not host:
        return False
    return origin.split("//", 1)[-1].rstrip("/") == host

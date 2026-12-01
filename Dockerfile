# finos als Container fuer den Heimserver (../homeserver/docker-compose.yml).
# Offizielles schlankes Python-Image in genauer Version: fuer arm64 (Mac mini) und amd64.
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Erst die Abhaengigkeiten: diese Schicht wird nur neu gebaut, wenn sich die Sperrliste aendert.
COPY requirements.lock ./
RUN pip install --no-deps -r requirements.lock

# Dann die App selbst, ohne etwas ausserhalb der Sperrliste nachzuladen.
COPY pyproject.toml LICENSE.md ./
COPY finos ./finos
RUN pip install --no-deps . && pip check

# Laeuft als gewoehnlicher Nutzer, nicht als root.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /daten /home/app/Downloads \
    && chown app:app /daten /home/app/Downloads
USER app

# Alle Daten (config/, data/, notizen/) liegen in /daten, einem Bind-Mount.
ENV FINOS_DATEN=/daten \
    FINOS_KEINE_MENUELEISTE=1 \
    FINOS_KEIN_BROWSER=1

EXPOSE 8765
# 0.0.0.0 im Container; compose veroeffentlicht den Port nur auf 127.0.0.1.
# finos verweigert 0.0.0.0 ohne Passwort (`finos passwort`): diese Sperre bleibt.
CMD ["finos", "serve", "--host", "0.0.0.0", "--port", "8765", "--no-reload"]

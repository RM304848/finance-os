"""Finance OS -- lokales Finanzwerkzeug.

`__version__` ist die EINE Stelle fuer die Versionsnummer: pyproject.toml
liest sie von hier, die App zeigt sie an, und `werkzeuge/release.py`
schreibt sie. Zwei Stellen liefen auseinander, sobald eine vergessen wird.
"""

from finos import umgebung as _umgebung

__version__ = "0.6.0"

# Bis 0.6 hiess das Werkzeug finctl. Alte Einstellungen `FINCTL_…` gelten noch,
# bevor irgendein Modul die Umgebung liest (finos/umgebung.py).
_umgebung.uebernehmen()

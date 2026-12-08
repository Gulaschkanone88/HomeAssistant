"""Tests der HA-Integration gegen echten Home-Assistant-Code (pytest-homeassistant-custom-component).

Die Integration liegt im Add-on unter integration/vermoegen. Für die Tests wird sie in ein eigenes
custom_components-Verzeichnis kopiert, damit verbindung.json nie im Quellbaum entsteht.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

QUELLE = Path(__file__).resolve().parents[1] / "integration" / "vermoegen"
_BASIS = Path(tempfile.mkdtemp(prefix="vermoegen-ha-"))
(_BASIS / "custom_components").mkdir()
(_BASIS / "custom_components" / "__init__.py").write_text("")
shutil.copytree(QUELLE, _BASIS / "custom_components" / "vermoegen")
sys.path.insert(0, str(_BASIS))
for name in [m for m in sys.modules if m == "custom_components" or m.startswith("custom_components.")]:
    del sys.modules[name]

ADRESSE = "http://local-vermoegen:8099"
SCHLUESSEL = "geheimer-schluessel"
VERBINDUNG = _BASIS / "custom_components" / "vermoegen" / "verbindung.json"


@pytest.fixture(autouse=True)
def eigene_integration(enable_custom_integrations):
    # HA hängt das Konfigurationsverzeichnis der Testumgebung ein; unser Verzeichnis kommt dazu.
    import custom_components
    if str(_BASIS / "custom_components") not in list(custom_components.__path__):
        custom_components.__path__.append(str(_BASIS / "custom_components"))
    yield


@pytest.fixture
def verbindung():
    VERBINDUNG.write_text(json.dumps({"adresse": ADRESSE, "schluessel": SCHLUESSEL}))
    yield VERBINDUNG
    VERBINDUNG.unlink(missing_ok=True)

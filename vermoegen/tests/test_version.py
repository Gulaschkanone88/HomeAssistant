"""Version: Jahr.Kalenderwoche.Laufnummer, überall gleich."""

import json
import re
from datetime import date
from pathlib import Path

from app import __version__

WURZEL = Path(__file__).resolve().parents[1]
SCHEMA = re.compile(r"^(\d{4})\.([1-9]\d?)\.(0|[1-9]\d*)$")


def test_schema_jahr_kalenderwoche_laufnummer():
    treffer = SCHEMA.match(__version__)
    assert treffer, __version__
    jahr, woche = int(treffer[1]), int(treffer[2])
    # die Woche muss es im ISO-Jahr geben (52 oder 53 Wochen)
    assert 1 <= woche <= date(jahr, 12, 28).isocalendar().week


def test_ueberall_dieselbe_version():
    config = re.search(r'^version: "([^"]+)"', (WURZEL / "config.yaml").read_text(), re.M)[1]
    manifest = json.loads((WURZEL / "integration" / "vermoegen" / "manifest.json").read_text())["version"]
    changelog = re.search(r"^## (\S+)", (WURZEL / "CHANGELOG.md").read_text(), re.M)[1]
    assert config == manifest == changelog == __version__

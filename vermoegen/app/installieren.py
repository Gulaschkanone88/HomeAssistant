"""Installiert die Home-Assistant-Integration `vermoegen` aus dem Add-on in die HA-Konfiguration.

Die Integration meldet die MCP-Werkzeuge bei der LLM-Schnittstelle von Home Assistant an. Sie liegt im
Image unter /opt/vermoegen/integration/vermoegen und wird beim Start nach
<HA-Konfiguration>/custom_components/vermoegen kopiert, wenn dort keine oder eine andere Version liegt.
Daneben schreibt das Add-on verbindung.json mit Adresse und Schlüssel der internen Schnittstelle.
Nach einer neuen Version muss Home Assistant neu starten; darauf weist eine Benachrichtigung hin.
"""

import json
import logging
import os
import shutil
import socket
import threading
import time
import urllib.request
from pathlib import Path

log = logging.getLogger(__name__)

QUELLE = Path(__file__).resolve().parent.parent / "integration" / "vermoegen"
KANDIDATEN = ("/homeassistant", "/config")


def ha_konfiguration() -> Path | None:
    vorgabe = os.environ.get("VERMOEGEN_HA_CONFIG")
    for pfad in ([vorgabe] if vorgabe else KANDIDATEN):
        if pfad and (Path(pfad) / "configuration.yaml").exists():
            return Path(pfad)
    return None


def _version(pfad: Path) -> str | None:
    try:
        return json.loads((pfad / "manifest.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return None


def installieren(schluessel: str, adresse: str | None = None, ziel_basis: Path | None = None) -> str:
    """Gibt 'neu', 'aktualisiert', 'aktuell' oder 'kein_ziel' zurück."""
    basis = ziel_basis or ha_konfiguration()
    if basis is None:
        log.warning("HA-Konfiguration nicht gefunden; die Integration für die MCP-Werkzeuge wird nicht installiert")
        return "kein_ziel"
    ziel = basis / "custom_components" / "vermoegen"
    vorher = _version(ziel)
    ergebnis = "aktuell"
    if vorher != _version(QUELLE):
        if ziel.exists():
            shutil.rmtree(ziel)
        shutil.copytree(QUELLE, ziel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        ergebnis = "neu" if vorher is None else "aktualisiert"
        log.info("Integration vermoegen %s (%s -> %s)", ergebnis, vorher, _version(QUELLE))
    adresse = adresse or f"http://{socket.gethostname()}:8099"
    verbindung = ziel / "verbindung.json"
    inhalt = json.dumps({"adresse": adresse, "schluessel": schluessel}, indent=2)
    if not verbindung.exists() or verbindung.read_text() != inhalt:
        verbindung.write_text(inhalt)
        verbindung.chmod(0o600)
    return ergebnis


def benachrichtigen(ergebnis: str) -> None:
    """Persistente Benachrichtigung in HA über die Supervisor-API (homeassistant_api: true)."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token or ergebnis not in ("neu", "aktualisiert"):
        return
    text = ("Die Integration **Vermögen** für die MCP-Werkzeuge wurde "
            + ("installiert. Home Assistant neu starten, dann unter Einstellungen → Geräte & Dienste → "
               "Integration hinzufügen „Vermögen“ einrichten und in der MCP-Server-Integration die "
               "Schnittstelle „Vermögen“ freigeben." if ergebnis == "neu"
               else "aktualisiert. Home Assistant neu starten, damit die neue Version geladen wird."))
    daten = json.dumps({"title": "Vermögen", "message": text, "notification_id": "vermoegen_integration"}).encode()

    def senden():
        for _ in range(30):
            try:
                anfrage = urllib.request.Request(
                    "http://supervisor/core/api/services/persistent_notification/create", data=daten, method="POST",
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
                with urllib.request.urlopen(anfrage, timeout=10):
                    return
            except Exception:
                time.sleep(20)  # Home Assistant startet vielleicht noch
        log.warning("Benachrichtigung an Home Assistant nicht zugestellt")

    threading.Thread(target=senden, name="benachrichtigung", daemon=True).start()

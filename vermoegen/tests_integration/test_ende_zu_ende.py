"""Integration und Add-on zusammen: zwei HA-Benutzer, jeder sieht über die Werkzeuge nur seine Daten."""

import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DOMAIN = "vermoegen"


ADDON = Path(__file__).resolve().parents[1]


@pytest.fixture
def addon(tmp_path, monkeypatch, verbindung, socket_enabled):
    """Das Add-on als eigener Prozess (wie im Container), die Integration spricht es über HTTP an."""
    pytest.importorskip("waitress")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    start = (
        "import sys; from waitress import serve; from app import create_app; "
        f"serve(create_app({{'DB_PFAD': {str(tmp_path / 'e2e.db')!r}, 'ERLAUBTE_IP': '', 'API_SCHLUESSEL': 'e2e'}}),"
        f" host='127.0.0.1', port={port}, threads=2)"
    )
    prozess = subprocess.Popen([sys.executable, "-c", start], cwd=ADDON, env={"VERMOEGEN_DATEN": str(tmp_path),
                                                                              "PATH": "/usr/bin:/bin"})
    adresse = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(urllib.request.Request(f"{adresse}/api/v1/status",
                                                          headers={"Authorization": "Bearer e2e"}), timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    verbindung.write_text(json.dumps({"adresse": adresse, "schluessel": "e2e"}))
    monkeypatch.setenv("VERMOEGEN_DATEN", str(tmp_path))
    from app import create_app  # nur für den Weg über die Weboberfläche (gleiche Datenbank)
    yield create_app({"DB_PFAD": str(tmp_path / "e2e.db"), "ERLAUBTE_IP": ""})
    prozess.terminate()
    prozess.wait(10)


def _kontext(user_id):
    return llm.LLMContext(platform="mcp_server", context=Context(user_id=user_id), language="de",
                          assistant=None, device_id=None)


async def test_zwei_benutzer_ueber_mcp(hass: HomeAssistant, addon):
    eintrag = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={})
    eintrag.add_to_hass(hass)
    assert await hass.config_entries.async_setup(eintrag.entry_id)
    await hass.async_block_till_done()

    # Konto für Benutzer A über die Weboberfläche (wie im Panel)
    web = addon.test_client()
    web.environ_base["HTTP_X_REMOTE_USER_ID"] = "benutzera"
    r = web.post("/konten/neu", data={"csrf": addon.config["CSRF"], "name": "Giro A", "art": "giro",
                                      "anfangsdatum": "2025-01-31", "anfangssaldo": "1000", "aktiv": "1"})
    assert r.status_code == 302

    a = await llm.async_get_api(hass, DOMAIN, _kontext("benutzera"))
    b = await llm.async_get_api(hass, DOMAIN, _kontext("benutzerb"))

    antwort = await a.async_call_tool(llm.ToolInput("vermoegen_umsatz_eintragen",
                                                    {"betrag": -50, "datum": "2025-02-03", "text": "Tanken"}))
    assert antwort["gespeichert"] is True and antwort["saldo_heute"] == 950
    antwort = await a.async_call_tool(llm.ToolInput("vermoegen_regelmaessig_anlegen", {
        "name": "Gehalt", "art": "einnahme", "betrag": 3000, "erste": "2025-01-28", "kategorie": "gehalt",
        "konto": "Giro A"}))
    assert antwort["gespeichert"] is True and antwort["posten"]["konto"] == "Giro A"
    antwort = await a.async_call_tool(llm.ToolInput("vermoegen_regelmaessig_aendern",
                                                    {"posten": "Gehalt", "betrag": 3100}))
    assert antwort["geaendert"] == ["betrag"]
    uebersicht = await a.async_call_tool(llm.ToolInput("vermoegen_uebersicht", {}))
    assert [k["name"] for k in uebersicht["konten"]] == ["Giro A"]

    # Benutzer B sieht nichts und kann nicht in A's Konto schreiben
    uebersicht = await b.async_call_tool(llm.ToolInput("vermoegen_uebersicht", {}))
    assert uebersicht["konten"] == [] and uebersicht["nettovermoegen"] == 0
    antwort = await b.async_call_tool(llm.ToolInput("vermoegen_umsatz_eintragen", {"konto": "Giro A", "betrag": 1}))
    assert "fehler" in antwort
    regel = await b.async_call_tool(llm.ToolInput("vermoegen_regelmaessig", {}))
    assert regel["posten"] == [] and regel["auswertung"]["einnahmen_je_monat"] == 0
    antwort = await b.async_call_tool(llm.ToolInput("vermoegen_regelmaessig_aendern",
                                                    {"posten": "Gehalt", "betrag": 1}))
    assert "fehler" in antwort

    # und A's Daten sind unverändert
    regel = await a.async_call_tool(llm.ToolInput("vermoegen_regelmaessig", {}))
    assert regel["auswertung"]["einnahmen_je_monat"] == 3100

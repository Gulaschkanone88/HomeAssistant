import json

from homeassistant import config_entries
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from conftest import ADRESSE, SCHLUESSEL

DOMAIN = "vermoegen"


async def test_config_flow_prueft_erreichbarkeit(hass: HomeAssistant, aioclient_mock, verbindung):
    aioclient_mock.get(f"{ADRESSE}/api/v1/status", json={"version": "2026.50.0"})
    ergebnis = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert ergebnis["type"] is FlowResultType.FORM
    ergebnis = await hass.config_entries.flow.async_configure(ergebnis["flow_id"], {})
    assert ergebnis["type"] is FlowResultType.CREATE_ENTRY
    assert ergebnis["data"] == {"addon_version": "2026.50.0"}
    _, _, _, kopf = aioclient_mock.mock_calls[0]
    assert kopf["Authorization"] == f"Bearer {SCHLUESSEL}" and "X-Vermoegen-Benutzer" not in kopf


async def test_config_flow_ohne_addon(hass: HomeAssistant, aioclient_mock):
    ergebnis = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    ergebnis = await hass.config_entries.flow.async_configure(ergebnis["flow_id"], {})
    assert ergebnis["type"] is FlowResultType.FORM and ergebnis["errors"] == {"base": "nicht_erreichbar"}


async def _einrichten(hass):
    eintrag = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={})
    eintrag.add_to_hass(hass)
    assert await hass.config_entries.async_setup(eintrag.entry_id)
    await hass.async_block_till_done()
    return eintrag


def _kontext(user_id):
    return llm.LLMContext(platform="mcp_server", context=Context(user_id=user_id), language="de",
                          assistant=None, device_id=None)


async def test_llm_api_registriert_und_wieder_entfernt(hass: HomeAssistant, verbindung):
    eintrag = await _einrichten(hass)
    assert DOMAIN in {api.id for api in llm.async_get_apis(hass)}
    instanz = await llm.async_get_api(hass, DOMAIN, _kontext("u1"))
    namen = {t.name for t in instanz.tools}
    assert len(namen) == 15
    assert {"vermoegen_uebersicht", "vermoegen_regelmaessig", "vermoegen_regelmaessig_anlegen",
            "vermoegen_regelmaessig_aendern", "vermoegen_umsatz_eintragen"} <= namen
    assert "angemeldeten Home-Assistant-Benutzers" in instanz.api_prompt
    assert await hass.config_entries.async_unload(eintrag.entry_id)
    assert DOMAIN not in {api.id for api in llm.async_get_apis(hass)}


async def test_werkzeug_schickt_benutzer_des_gespraechs(hass: HomeAssistant, aioclient_mock, verbindung):
    await _einrichten(hass)
    aioclient_mock.get(f"{ADRESSE}/api/v1/uebersicht", json={"nettovermoegen": 1.0})
    aioclient_mock.post(f"{ADRESSE}/api/v1/regelmaessig", json={"gespeichert": True}, status=201)
    instanz = await llm.async_get_api(hass, DOMAIN, _kontext("benutzer-a"))
    antwort = await instanz.async_call_tool(llm.ToolInput("vermoegen_uebersicht", {}))
    assert antwort == {"nettovermoegen": 1.0}
    antwort = await instanz.async_call_tool(llm.ToolInput(
        "vermoegen_regelmaessig_anlegen", {"name": "Miete", "art": "ausgabe", "betrag": 900, "rhythmus": 1}))
    assert antwort == {"gespeichert": True}
    (m1, _, _, kopf1), (m2, _, daten2, kopf2) = aioclient_mock.mock_calls
    assert m1 == "GET" and kopf1["X-Vermoegen-Benutzer"] == "benutzer-a"
    assert m2 == "POST" and kopf2["X-Vermoegen-Benutzer"] == "benutzer-a"
    assert daten2 == {"name": "Miete", "art": "ausgabe", "betrag": 900, "rhythmus": 1}


async def test_ohne_benutzer_kein_zugriff(hass: HomeAssistant, aioclient_mock, verbindung):
    await _einrichten(hass)
    instanz = await llm.async_get_api(hass, DOMAIN, _kontext(None))
    antwort = await instanz.async_call_tool(llm.ToolInput("vermoegen_uebersicht", {}))
    assert "Kein Home-Assistant-Benutzer" in antwort["fehler"]
    assert aioclient_mock.call_count == 0


async def test_fehler_des_addons_kommt_als_text(hass: HomeAssistant, aioclient_mock, verbindung):
    await _einrichten(hass)
    aioclient_mock.post(f"{ADRESSE}/api/v1/umsatz", json={"fehler": "Konto „x“ nicht gefunden"}, status=400)
    instanz = await llm.async_get_api(hass, DOMAIN, _kontext("u1"))
    antwort = await instanz.async_call_tool(llm.ToolInput("vermoegen_umsatz_eintragen", {"konto": "x", "betrag": 1}))
    assert antwort == {"fehler": "Konto „x“ nicht gefunden"}


async def test_neuer_schluessel_nach_401(hass: HomeAssistant, aioclient_mock, verbindung):
    """Nach einer Neuinstallation des Add-ons liest die Integration verbindung.json neu."""
    await _einrichten(hass)
    instanz = await llm.async_get_api(hass, DOMAIN, _kontext("u1"))
    aioclient_mock.get(f"{ADRESSE}/api/v1/posten", status=401, json={"fehler": "Schlüssel"})
    verbindung.write_text(json.dumps({"adresse": ADRESSE, "schluessel": "neu"}))
    antwort = await instanz.async_call_tool(llm.ToolInput("vermoegen_sachwerte_und_schulden", {}))
    assert aioclient_mock.call_count == 2
    assert aioclient_mock.mock_calls[1][3]["Authorization"] == "Bearer neu"
    assert "fehler" in antwort


async def test_ungueltige_argumente_werden_abgewiesen(hass: HomeAssistant, aioclient_mock, verbindung):
    await _einrichten(hass)
    instanz = await llm.async_get_api(hass, DOMAIN, _kontext("u1"))
    antwort = await instanz.async_call_tool(llm.ToolInput("vermoegen_regelmaessig_anlegen",
                                                          {"name": "x", "art": "geschenk", "betrag": 1}))
    assert antwort["fehler"].startswith("Ungültige Angabe")
    antwort = await instanz.async_call_tool(llm.ToolInput("vermoegen_konto", {"unbekannt": 1}))
    assert antwort["fehler"].startswith("Ungültige Angabe")
    assert aioclient_mock.call_count == 0

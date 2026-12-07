"""Vermögen: stellt die Daten des gleichnamigen Add-ons als Werkzeuge für Assist und den MCP-Server bereit."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from .client import VermoegenClient
from .llm_api import VermoegenLLMAPI


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = VermoegenClient(hass)
    entry.runtime_data = client
    entry.async_on_unload(llm.async_register_api(hass, VermoegenLLMAPI(hass, client)))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True

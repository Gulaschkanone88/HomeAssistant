"""Einrichtung: prüft nur, ob das Add-on erreichbar ist. Adresse und Schlüssel legt das Add-on selbst ab."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .client import VermoegenClient, VermoegenFehler
from .const import DOMAIN


class VermoegenConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        fehler: dict[str, str] = {}
        if user_input is not None:
            try:
                status = await VermoegenClient(self.hass).status()
            except VermoegenFehler:
                fehler["base"] = "nicht_erreichbar"
            else:
                return self.async_create_entry(title="Vermögen", data={"addon_version": status.get("version")})
        return self.async_show_form(step_id="user", errors=fehler)

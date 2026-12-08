"""Zugriff auf die interne Schnittstelle des Add-ons Vermögen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import VERBINDUNG


class VermoegenFehler(HomeAssistantError):
    """Das Add-on hat eine Anfrage abgelehnt oder ist nicht erreichbar."""


def _verbindung_lesen() -> dict[str, str]:
    pfad = Path(__file__).parent / VERBINDUNG
    try:
        daten = json.loads(pfad.read_text())
        return {"adresse": daten["adresse"].rstrip("/"), "schluessel": daten["schluessel"]}
    except (OSError, ValueError, KeyError) as err:
        raise VermoegenFehler(
            "verbindung.json fehlt oder ist unvollständig. Das Add-on Vermögen starten; es legt sie an."
        ) from err


class VermoegenClient:
    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._verbindung: dict[str, str] | None = None

    async def _laden(self, neu: bool = False) -> dict[str, str]:
        if self._verbindung is None or neu:
            self._verbindung = await self._hass.async_add_executor_job(_verbindung_lesen)
        return self._verbindung

    async def anfrage(self, methode: str, pfad: str, *, benutzer: str | None, params: dict | None = None,
                      daten: dict | None = None, _wiederholt: bool = False) -> dict[str, Any]:
        """benutzer: HA-Benutzer-ID, für die das Add-on liest und schreibt (nur /status kommt ohne aus)."""
        verbindung = await self._laden(neu=_wiederholt)
        sitzung = async_get_clientsession(self._hass)
        params = {k: str(v) for k, v in (params or {}).items() if v is not None and v != ""}
        kopf = {"Authorization": f"Bearer {verbindung['schluessel']}"}
        if benutzer:
            kopf["X-Vermoegen-Benutzer"] = benutzer
        try:
            async with sitzung.request(
                methode, f"{verbindung['adresse']}/api/v1/{pfad}", params=params, json=daten, headers=kopf,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as antwort:
                if antwort.status == 401 and not _wiederholt:
                    # Add-on neu installiert: Schlüssel in verbindung.json hat sich geändert
                    return await self.anfrage(methode, pfad, benutzer=benutzer, params=params, daten=daten,
                                              _wiederholt=True)
                try:
                    inhalt = await antwort.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError):
                    inhalt = {}
                if antwort.status >= 400:
                    raise VermoegenFehler(inhalt.get("fehler") or f"Add-on antwortet mit HTTP {antwort.status}")
                return inhalt
        except (aiohttp.ClientError, TimeoutError) as err:
            raise VermoegenFehler(f"Add-on Vermögen nicht erreichbar ({err}). Läuft es?") from err

    async def status(self) -> dict[str, Any]:
        return await self.anfrage("GET", "status", benutzer=None)

    async def lesen(self, pfad: str, benutzer: str, **params: Any) -> dict[str, Any]:
        return await self.anfrage("GET", pfad, benutzer=benutzer, params=params)

    async def schreiben(self, pfad: str, benutzer: str, daten: dict[str, Any]) -> dict[str, Any]:
        return await self.anfrage("POST", pfad, benutzer=benutzer,
                                  daten={k: v for k, v in daten.items() if v is not None})

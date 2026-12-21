"""Denon AVR Extended integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DenonAvrApi
from .cleanup import async_remove_stale_entities
from .const import CONF_HOST, CONF_PID, DOMAIN
from .coordinator import DenonAvrCoordinator
from .host import normalize_denon_host

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.SWITCH,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from config entry."""
    host = normalize_denon_host(entry.data[CONF_HOST])
    if host and host != entry.data.get(CONF_HOST):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_HOST: host}
        )
    session = async_get_clientsession(hass)
    api = DenonAvrApi(
        host or entry.data[CONF_HOST],
        session,
        pid=entry.data.get(CONF_PID),
        name=entry.data.get(CONF_NAME),
    )
    coordinator = DenonAvrCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()

    await async_remove_stale_entities(hass, entry)

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        coordinator = entry.runtime_data
        await coordinator.api.close()
    return unload_ok
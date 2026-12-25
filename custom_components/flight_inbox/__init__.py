"""Flight Inbox integration for Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import (
    CARD_URL_PATH,
    CONF_MAIL_FOLDER,
    CONF_MAIL_FOLDERS,
    DOMAIN,
)
from .coordinator import FlightInboxCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register Lovelace card static path."""
    card_path = Path(__file__).parent / "www" / "flight-inbox-card.js"
    if card_path.is_file():
        try:
            hass.http.register_static_path(CARD_URL_PATH, str(card_path))
        except ValueError:
            _LOGGER.debug("flight_inbox card path already registered")
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate config entry."""
    if entry.version == 1:
        data = dict(entry.data)
        if CONF_MAIL_FOLDERS not in data and CONF_MAIL_FOLDER in data:
            data[CONF_MAIL_FOLDERS] = [data.pop(CONF_MAIL_FOLDER)]
        elif CONF_MAIL_FOLDERS not in data:
            data[CONF_MAIL_FOLDERS] = ["INBOX"]
        hass.config_entries.async_update_entry(entry, data=data, version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Flight Inbox from config entry."""
    coordinator = FlightInboxCoordinator(hass, entry)
    await coordinator.async_setup()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def handle_scan(call: ServiceCall) -> None:
        await coordinator.async_force_mail_scan()

    async def handle_refresh(call: ServiceCall) -> None:
        await coordinator.async_refresh_flights()

    hass.services.async_register(
        DOMAIN, "scan_mailbox", handle_scan, schema=cv.empty_service_schema
    )
    hass.services.async_register(
        DOMAIN, "refresh_flights", handle_refresh, schema=cv.empty_service_schema
    )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Flight Inbox."""
    hass.services.async_remove(DOMAIN, "scan_mailbox")
    hass.services.async_remove(DOMAIN, "refresh_flights")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
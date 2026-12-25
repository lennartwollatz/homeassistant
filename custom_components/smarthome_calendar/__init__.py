"""Smarthome Calendar integration for Home Assistant."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SmarthomeCalendarApi
from .caldav_client import AppleCaldavClient
from .const import (
    CONF_API_TOKEN,
    CONF_BASE_URL,
    CONF_CALENDAR_ID,
    CONF_ICAL_URL,
    CONF_PASSWORD,
    CONF_SERVER,
    CONF_SOURCE,
    CONF_USERNAME,
    DOMAIN,
    SOURCE_APPLE_CALDAV,
    SOURCE_ICAL,
    SOURCE_SMARTHOME,
)
from .coordinator import SmarthomeCalendarCoordinator
from .ical_fetch import IcalCalendarClient

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CALENDAR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Smarthome Calendar from a config entry."""
    session = async_get_clientsession(hass)
    source = entry.data[CONF_SOURCE]
    api: SmarthomeCalendarApi | None = None
    ical: IcalCalendarClient | None = None
    caldav: AppleCaldavClient | None = None
    calendar_id: str | None = entry.data.get(CONF_CALENDAR_ID)

    if source == SOURCE_SMARTHOME:
        api = SmarthomeCalendarApi(
            session,
            entry.data[CONF_BASE_URL],
            api_token=entry.data.get(CONF_API_TOKEN),
        )
    elif source == SOURCE_ICAL:
        ical = IcalCalendarClient(session, entry.data[CONF_ICAL_URL])
    elif source == SOURCE_APPLE_CALDAV:
        caldav = AppleCaldavClient(
            hass,
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            server=entry.data.get(CONF_SERVER),
            calendar_url=calendar_id,
        )

    coordinator = SmarthomeCalendarCoordinator(
        hass,
        entry,
        api=api,
        ical=ical,
        caldav=caldav,
        calendar_id=calendar_id,
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Smarthome Calendar."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
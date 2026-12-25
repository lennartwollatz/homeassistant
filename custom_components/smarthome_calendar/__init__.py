"""Smarthome Calendar integration for Home Assistant."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SmarthomeCalendarApi
from .caldav_client import AppleCaldavClient
from .const import (
    CONF_API_TOKEN,
    CONF_BASE_URL,
    CONF_CALENDAR_ID,
    CONF_CALENDARS,
    CONF_ICAL_URL,
    CONF_PASSWORD,
    CONF_PERSONS,
    CONF_SERVER,
    CONF_SOURCE,
    CONF_USERNAME,
    DEFAULT_NAME,
    DOMAIN,
    SOURCE_APPLE_CALDAV,
    SOURCE_ICAL,
    SOURCE_SMARTHOME,
)
from .coordinator import SmarthomeCalendarCoordinator
from .ical_fetch import IcalCalendarClient

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CALENDAR]


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate v1 single-calendar entries to v2 multi-calendar format."""
    if entry.version != 1:
        return True

    new_data = dict(entry.data)
    if CONF_CALENDARS not in new_data:
        calendars: list[dict[str, Any]] = []
        source = new_data.get(CONF_SOURCE)
        if source == SOURCE_ICAL and new_data.get(CONF_ICAL_URL):
            calendars.append(
                {
                    "id": new_data[CONF_ICAL_URL],
                    "name": new_data.get(CONF_NAME, DEFAULT_NAME),
                    CONF_PERSONS: [],
                }
            )
        elif new_data.get(CONF_CALENDAR_ID):
            calendars.append(
                {
                    "id": new_data[CONF_CALENDAR_ID],
                    "name": new_data.get(CONF_NAME, DEFAULT_NAME),
                    CONF_PERSONS: [],
                }
            )
        new_data[CONF_CALENDARS] = calendars

    for key in (CONF_CALENDAR_ID, CONF_NAME):
        new_data.pop(key, None)

    if new_data.get(CONF_SOURCE) == SOURCE_APPLE_CALDAV and new_data.get(CONF_USERNAME):
        title = f"iCloud ({new_data[CONF_USERNAME]})"
    else:
        title = entry.title

    hass.config_entries.async_update_entry(
        entry, data=new_data, title=title, version=2
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Smarthome Calendar from a config entry."""
    session = async_get_clientsession(hass)
    source = entry.data[CONF_SOURCE]
    api: SmarthomeCalendarApi | None = None
    ical: IcalCalendarClient | None = None
    caldav: AppleCaldavClient | None = None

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
        )

    coordinator = SmarthomeCalendarCoordinator(
        hass,
        entry,
        api=api,
        ical=ical,
        caldav=caldav,
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Smarthome Calendar."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
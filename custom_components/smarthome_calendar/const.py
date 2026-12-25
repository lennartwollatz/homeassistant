"""Constants for Smarthome Calendar integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry

DOMAIN = "smarthome_calendar"

CONF_SOURCE = "source"
CONF_BASE_URL = "base_url"
CONF_API_TOKEN = "api_token"
CONF_CALENDAR_ID = "calendar_id"
CONF_CALENDAR_IDS = "calendar_ids"
CONF_CALENDARS = "calendars"
CONF_ICAL_URL = "ical_url"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SERVER = "server"
CONF_PERSONS = "persons"

SOURCE_SMARTHOME = "smarthome"
SOURCE_ICAL = "ical"
SOURCE_APPLE_CALDAV = "apple_caldav"

DEFAULT_NAME = "Kalender"

SCAN_INTERVAL = 300

DEFAULT_APPLE_CALDAV_SERVER = "https://caldav.icloud.com"

SMARTHOME_CALENDARS_PATH = "/modules/calendar/calendars"
SMARTHOME_EVENTS_PATH = "/modules/calendar/events"

PERSON_FIELD_PREFIX = "persons_"


def get_configured_calendars(entry: ConfigEntry) -> list[dict[str, Any]]:
    """Return normalized calendar configs from a config entry."""
    stored = entry.data.get(CONF_CALENDARS)
    if isinstance(stored, list) and stored:
        return [
            {
                "id": str(item.get("id", "")).strip(),
                "name": str(item.get("name") or item.get("id", "")).strip(),
                "persons": list(item.get(CONF_PERSONS) or []),
            }
            for item in stored
            if isinstance(item, dict) and str(item.get("id", "")).strip()
        ]

    source = entry.data.get(CONF_SOURCE)
    if source == SOURCE_ICAL and entry.data.get(CONF_ICAL_URL):
        return [
            {
                "id": entry.data[CONF_ICAL_URL],
                "name": entry.data.get(CONF_NAME, DEFAULT_NAME),
                "persons": [],
            }
        ]

    calendar_id = entry.data.get(CONF_CALENDAR_ID)
    if calendar_id:
        return [
            {
                "id": str(calendar_id),
                "name": entry.data.get(CONF_NAME, DEFAULT_NAME),
                "persons": [],
            }
        ]

    return []


def calendar_unique_id(entry_id: str, calendar_id: str) -> str:
    """Stable unique id for a calendar entity."""
    import hashlib

    digest = hashlib.sha256(calendar_id.encode()).hexdigest()[:16]
    return f"{entry_id}_{digest}"
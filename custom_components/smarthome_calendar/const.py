"""Constants for Smarthome Calendar integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry

DOMAIN = "smarthome_calendar"

CONF_SOURCE = "source"
CONF_BASE_URL = "base_url"
CONF_API_TOKEN = "api_token"
CONF_CALENDAR_ID = "calendar_id"
CONF_CALENDARS = "calendars"
CONF_ICAL_URL = "ical_url"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SERVER = "server"
CONF_PERSONS = "persons"
CONF_SHOW = "show"

SOURCE_SMARTHOME = "smarthome"
SOURCE_ICAL = "ical"
SOURCE_APPLE_CALDAV = "apple_caldav"

DEFAULT_NAME = "Kalender"

SCAN_INTERVAL = 300

DEFAULT_APPLE_CALDAV_SERVER = "https://caldav.icloud.com"

SMARTHOME_CALENDARS_PATH = "/modules/calendar/calendars"
SMARTHOME_EVENTS_PATH = "/modules/calendar/events"


def normalize_calendar_config(item: dict[str, Any]) -> dict[str, Any] | None:
    calendar_id = str(item.get("id", "")).strip()
    if not calendar_id:
        return None
    return {
        "id": calendar_id,
        "name": str(item.get("name") or calendar_id).strip(),
        CONF_PERSONS: list(item.get(CONF_PERSONS) or []),
        CONF_SHOW: item.get(CONF_SHOW, True) is not False,
    }


def get_configured_calendars(entry: ConfigEntry) -> list[dict[str, Any]]:
    """All calendars stored for this account (inkl. ausgeblendete)."""
    stored = entry.data.get(CONF_CALENDARS)
    if isinstance(stored, list) and stored:
        result: list[dict[str, Any]] = []
        for item in stored:
            if isinstance(item, dict):
                normalized = normalize_calendar_config(item)
                if normalized:
                    result.append(normalized)
        if result:
            return result

    source = entry.data.get(CONF_SOURCE)
    if source == SOURCE_ICAL and entry.data.get(CONF_ICAL_URL):
        return [
            {
                "id": entry.data[CONF_ICAL_URL],
                "name": entry.data.get("name", DEFAULT_NAME),
                CONF_PERSONS: [],
                CONF_SHOW: True,
            }
        ]

    calendar_id = entry.data.get(CONF_CALENDAR_ID)
    if calendar_id:
        return [
            {
                "id": str(calendar_id),
                "name": entry.data.get("name", DEFAULT_NAME),
                CONF_PERSONS: [],
                CONF_SHOW: True,
            }
        ]

    return []


def get_visible_calendars(entry: ConfigEntry) -> list[dict[str, Any]]:
    """Kalender mit show=True — daraus werden HA calendar-Entitäten erzeugt."""
    return [c for c in get_configured_calendars(entry) if c.get(CONF_SHOW, True)]


def calendar_unique_id(entry_id: str, calendar_id: str) -> str:
    import hashlib

    digest = hashlib.sha256(calendar_id.encode()).hexdigest()[:16]
    return f"{entry_id}_{digest}"
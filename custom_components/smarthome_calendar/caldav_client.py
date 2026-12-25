"""CalDAV client (Apple/iCloud), aligned with Smarthome calendar-apple module."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

import caldav
from icalendar import Calendar

from homeassistant.components.calendar import CalendarEvent
from homeassistant.util import dt as dt_util

from .const import DEFAULT_APPLE_CALDAV_SERVER
from .ical_fetch import events_from_ics_bytes, filter_events_in_range

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


def _is_event_calendar(name: str, url: str) -> bool:
    """Skip iCloud Reminders/VTODO collections – they break VEVENT reads."""
    combined = f"{name} {url}".lower()
    return "reminder" in combined or "/calendars/reminders" in combined


class AppleCaldavClient:
    """Read-only CalDAV access for a single calendar."""

    def __init__(
        self,
        hass: HomeAssistant,
        username: str,
        password: str,
        *,
        server: str | None = None,
        calendar_url: str | None = None,
    ) -> None:
        self._hass = hass
        self._username = username.strip()
        self._password = password
        self._server = (server or DEFAULT_APPLE_CALDAV_SERVER).strip()
        self._calendar_url = calendar_url
        self._client: caldav.DAVClient | None = None

    @property
    def calendar_url(self) -> str | None:
        return self._calendar_url

    def _dav_client(self) -> caldav.DAVClient:
        if self._client is None:
            self._client = caldav.DAVClient(
                url=self._server,
                username=self._username,
                password=self._password,
            )
        return self._client

    def _list_calendars_sync(self) -> list[dict[str, str]]:
        principal = self._dav_client().principal()
        items: list[dict[str, str]] = []
        for calendar in principal.calendars():
            url = str(calendar.url)
            name = str(calendar.name or url).strip() or url
            if _is_event_calendar(name, url):
                items.append({"id": url, "name": name})
        return sorted(items, key=lambda item: item["name"].lower())

    def _calendar_for_url(self, url: str) -> Any:
        principal = self._dav_client().principal()
        for calendar in principal.calendars():
            if str(calendar.url) == url:
                return calendar
        raise LookupError(f"CalDAV-Kalender nicht gefunden: {url}")

    def _fetch_events_sync(
        self, start: datetime, end: datetime, calendar_url: str
    ) -> list[CalendarEvent]:
        calendar = self._calendar_for_url(calendar_url)
        start_utc = dt_util.as_utc(start)
        end_utc = dt_util.as_utc(end)
        results = calendar.date_search(start=start_utc, end=end_utc, expand=True)
        events: list[CalendarEvent] = []
        for obj in results:
            raw = getattr(obj, "data", None)
            if not raw:
                continue
            if isinstance(raw, str):
                body = raw.encode()
            else:
                body = raw
            try:
                parsed = events_from_ics_bytes(body)
            except (TypeError, ValueError):
                _LOGGER.debug("ICS parse failed for CalDAV object", exc_info=True)
                continue
            events.extend(parsed)
        return filter_events_in_range(events, start, end)

    async def async_list_calendars(self) -> list[dict[str, str]]:
        return await self._hass.async_add_executor_job(self._list_calendars_sync)

    async def async_validate_credentials(self) -> bool:
        try:
            calendars = await self.async_list_calendars()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("CalDAV credential check failed", exc_info=True)
            return False
        return bool(calendars)

    async def async_get_events(
        self,
        start: datetime,
        end: datetime,
        calendar_url: str | None = None,
    ) -> list[CalendarEvent]:
        url = calendar_url or self._calendar_url
        if not url:
            return []
        return await self._hass.async_add_executor_job(
            self._fetch_events_sync, start, end, url
        )
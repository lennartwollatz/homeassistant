"""Coordinator for next-event polling."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.calendar import CalendarEvent
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    SCAN_INTERVAL,
    SOURCE_APPLE_CALDAV,
    SOURCE_ICAL,
    SOURCE_SMARTHOME,
    get_configured_calendars,
)
from .ical_fetch import (
    IcalCalendarClient,
    smarthome_entry_to_calendar_event,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .api import SmarthomeCalendarApi
    from .caldav_client import AppleCaldavClient

_LOGGER = logging.getLogger(__name__)


class SmarthomeCalendarCoordinator(
    DataUpdateCoordinator[dict[str, CalendarEvent | None]]
):
    """Poll next events for all configured calendars."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        api: SmarthomeCalendarApi | None = None,
        ical: IcalCalendarClient | None = None,
        caldav: AppleCaldavClient | None = None,
    ) -> None:
        super().__init__(
            hass,
            logger=_LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=SCAN_INTERVAL),
        )
        self.entry = entry
        self._api = api
        self._ical = ical
        self._caldav = caldav
        self._calendars = get_configured_calendars(entry)

    @property
    def calendars(self) -> list[dict[str, Any]]:
        return self._calendars

    async def _async_update_data(self) -> dict[str, CalendarEvent | None]:
        now = dt_util.now()
        window_end = now + timedelta(days=30)
        result: dict[str, CalendarEvent | None] = {}
        for calendar in self._calendars:
            calendar_id = calendar["id"]
            events = await self._fetch_events(calendar_id, now, window_end)
            result[calendar_id] = _pick_next_event(events, now)
        return result

    async def async_get_events_in_range(
        self, calendar_id: str, start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        return await self._fetch_events(calendar_id, start, end)

    async def _fetch_events(
        self, calendar_id: str, start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        source = self.entry.data.get("source")
        if source == SOURCE_ICAL and self._ical:
            return await self._ical.async_get_events(start, end)

        if source == SOURCE_APPLE_CALDAV and self._caldav:
            try:
                return await self._caldav.async_get_events(
                    start, end, calendar_url=calendar_id
                )
            except Exception as err:
                raise UpdateFailed(f"Apple CalDAV nicht erreichbar: {err}") from err

        if source == SOURCE_SMARTHOME and self._api:
            try:
                raw = await self._api.async_get_events(
                    time_from=start.isoformat(),
                    time_to=end.isoformat(),
                )
            except Exception as err:
                raise UpdateFailed(f"Smarthome-Kalender nicht erreichbar: {err}") from err

            events: list[CalendarEvent] = []
            for entry in raw:
                if str(entry.get("calendarId", "")).strip() != calendar_id:
                    continue
                event = smarthome_entry_to_calendar_event(entry)
                if event is not None and _event_overlaps(event, start, end):
                    events.append(event)
            events.sort(key=lambda e: _event_start_local(e) or start)
            return events

        raise UpdateFailed("Kalenderquelle ist nicht konfiguriert")


def _pick_next_event(
    events: list[CalendarEvent], now: datetime
) -> CalendarEvent | None:
    for event in events:
        start = _event_start_local(event)
        end = _event_end_local(event)
        if start is None or end is None:
            continue
        if end > now:
            return event
    return None


def _event_start_local(event: CalendarEvent) -> datetime | None:
    value = event.start
    if isinstance(value, datetime):
        return dt_util.as_local(value)
    if hasattr(value, "year"):
        return dt_util.start_of_local_day(
            datetime(value.year, value.month, value.day)  # type: ignore[union-attr]
        )
    return None


def _event_end_local(event: CalendarEvent) -> datetime | None:
    value = event.end
    if isinstance(value, datetime):
        return dt_util.as_local(value)
    if hasattr(value, "year"):
        return dt_util.start_of_local_day(
            datetime(value.year, value.month, value.day)  # type: ignore[union-attr]
        ) + timedelta(days=1)
    return None


def _event_overlaps(
    event: CalendarEvent, start_date: datetime, end_date: datetime
) -> bool:
    start = _event_start_local(event)
    end = _event_end_local(event)
    if start is None or end is None:
        return False
    return end > start_date and start < end_date
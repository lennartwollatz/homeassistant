"""Fetch and parse ICS calendar feeds."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any
import aiohttp
from icalendar import Calendar
from icalendar.prop import vDDDTypes

from homeassistant.components.calendar import CalendarEvent
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)


def normalize_ical_url(raw: str) -> str:
    """Accept webcal:// and ensure a fetchable http(s) URL."""
    url = (raw or "").strip()
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://") :]
    return url


class IcalCalendarClient:
    """Download ICS data and convert VEVENTs to Home Assistant calendar events."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        self._session = session
        self._url = normalize_ical_url(url)
        self._auth: aiohttp.BasicAuth | None = None
        if username:
            self._auth = aiohttp.BasicAuth(username, password or "")

    @property
    def url(self) -> str:
        return self._url

    async def async_fetch_ics(self) -> bytes:
        async with self._session.get(
            self._url, auth=self._auth, timeout=60
        ) as resp:
            resp.raise_for_status()
            return await resp.read()

    async def async_validate(self) -> bool:
        if not self._url.startswith(("http://", "https://")):
            return False
        try:
            body = await self.async_fetch_ics()
            Calendar.from_ical(body)
        except (TimeoutError, aiohttp.ClientError, ValueError):
            return False
        return True

    async def async_get_events(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        body = await self.async_fetch_ics()
        cal = Calendar.from_ical(body)
        events: list[CalendarEvent] = []
        for component in cal.walk("VEVENT"):
            event = _component_to_calendar_event(component)
            if event is None:
                continue
            if _event_overlaps(event, start_date, end_date):
                events.append(event)
        events.sort(key=_sort_key)
        return events


def _event_overlaps(
    event: CalendarEvent, start_date: datetime, end_date: datetime
) -> bool:
    start_local = _as_local_datetime(event.start)
    end_local = _as_local_datetime(event.end, end_is_exclusive=True)
    if start_local is None or end_local is None:
        return False
    return end_local > start_date and start_local < end_date


def _sort_key(event: CalendarEvent) -> datetime:
    start = _as_local_datetime(event.start)
    return start or dt_util.utcnow()


def _as_local_datetime(
    value: date | datetime, *, end_is_exclusive: bool = False
) -> datetime | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return dt_util.as_local(value.replace(tzinfo=timezone.utc))
        return dt_util.as_local(value)
    if isinstance(value, date):
        local = dt_util.start_of_local_day(
            datetime(value.year, value.month, value.day)
        )
        if end_is_exclusive:
            return local + timedelta(days=1)
        return local
    return None


def _component_to_calendar_event(component: Any) -> CalendarEvent | None:
    status = str(component.get("STATUS", "")).upper()
    if status == "CANCELLED":
        return None

    summary = str(component.get("SUMMARY", "")).strip() or "(ohne Titel)"
    uid = str(component.get("UID", "")).strip() or None
    description = _optional_str(component.get("DESCRIPTION"))
    location = _optional_str(component.get("LOCATION"))

    dtstart = component.get("DTSTART")
    dtend = component.get("DTEND")
    if dtstart is None:
        return None

    start_val, all_day = _decode_ical_dt(dtstart)
    if start_val is None:
        return None

    if dtend is not None:
        end_val, end_all_day = _decode_ical_dt(dtend)
        if end_val is not None:
            all_day = all_day or end_all_day
    else:
        end_val = None

    if all_day:
        start_date = start_val.date() if isinstance(start_val, datetime) else start_val
        if end_val is None:
            end_date = start_date + timedelta(days=1)
        elif isinstance(end_val, datetime):
            end_date = end_val.date()
            if end_date <= start_date:
                end_date = start_date + timedelta(days=1)
        else:
            end_date = end_val
            if end_date <= start_date:
                end_date = start_date + timedelta(days=1)
        return CalendarEvent(
            summary=summary,
            start=start_date,
            end=end_date,
            description=description,
            location=location,
            uid=uid,
        )

    start_dt = start_val if isinstance(start_val, datetime) else dt_util.now()
    if end_val is None:
        end_dt = start_dt + timedelta(hours=1)
    elif isinstance(end_val, datetime):
        end_dt = end_val
    else:
        end_dt = dt_util.start_of_local_day(
            datetime(end_val.year, end_val.month, end_val.day)
        )
    if end_dt <= start_dt:
        end_dt = start_dt + timedelta(minutes=30)

    return CalendarEvent(
        summary=summary,
        start=dt_util.as_local(start_dt),
        end=dt_util.as_local(end_dt),
        description=description,
        location=location,
        uid=uid,
    )


def _decode_ical_dt(prop: vDDDTypes | None) -> tuple[date | datetime | None, bool]:
    if prop is None:
        return None, False
    value = prop.dt
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, True
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc), False
        return value, False
    return None, False


def _optional_str(prop: Any) -> str | None:
    if prop is None:
        return None
    text = str(prop).strip()
    return text or None


def events_from_ics_bytes(body: bytes) -> list[CalendarEvent]:
    """Parse all VEVENT components from raw ICS data."""
    cal = Calendar.from_ical(body)
    events: list[CalendarEvent] = []
    for component in cal.walk("VEVENT"):
        event = _component_to_calendar_event(component)
        if event is not None:
            events.append(event)
    return events


def filter_events_in_range(
    events: list[CalendarEvent],
    start_date: datetime,
    end_date: datetime,
) -> list[CalendarEvent]:
    """Keep events overlapping [start_date, end_date) per HA calendar rules."""
    filtered = [
        event
        for event in events
        if _event_overlaps(event, start_date, end_date)
    ]
    filtered.sort(key=_sort_key)
    return filtered


def smarthome_entry_to_calendar_event(entry: dict[str, Any]) -> CalendarEvent | None:
    """Map Smarthome DeviceCalendarEntry JSON to CalendarEvent."""
    title = str(entry.get("title", "")).strip() or "(ohne Titel)"
    uid = str(entry.get("id", "")).strip() or None
    description = _optional_str(entry.get("description"))
    location = _optional_str(entry.get("location"))
    all_day = bool(entry.get("allDay"))

    start_raw = entry.get("start")
    end_raw = entry.get("end")
    if not start_raw or not end_raw:
        return None

    try:
        start_parsed = dt_util.parse_datetime(str(start_raw))
        end_parsed = dt_util.parse_datetime(str(end_raw))
    except (TypeError, ValueError):
        start_parsed = None
        end_parsed = None

    if start_parsed is None or end_parsed is None:
        return None

    if all_day:
        start_d = start_parsed.date()
        end_d = end_parsed.date()
        if end_d <= start_d:
            end_d = start_d + timedelta(days=1)
        return CalendarEvent(
            summary=title,
            start=start_d,
            end=end_d,
            description=description,
            location=location,
            uid=uid,
        )

    start_local = dt_util.as_local(start_parsed)
    end_local = dt_util.as_local(end_parsed)
    if end_local <= start_local:
        end_local = start_local + timedelta(minutes=30)

    return CalendarEvent(
        summary=title,
        start=start_local,
        end=end_local,
        description=description,
        location=location,
        uid=uid,
    )
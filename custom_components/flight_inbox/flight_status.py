"""AeroDataBox flight status client (RapidAPI)."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import aiohttp
from homeassistant.util import dt as dt_util

from .const import RAPIDAPI_HOST
from .models import FlightLiveState

_LOGGER = logging.getLogger(__name__)

STATUS_MAP = {
    "expected": "scheduled",
    "scheduled": "scheduled",
    "checkin": "boarding",
    "boarding": "boarding",
    "gateclosed": "boarding",
    "departed": "departed",
    "enroute": "en_route",
    "en-route": "en_route",
    "approaching": "en_route",
    "landed": "landed",
    "arrived": "landed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "diverted": "cancelled",
    "unknown": "unknown",
}


class AeroDataBoxClient:
    """Fetch flight status by flight number and local date."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_key: str,
    ) -> None:
        self._session = session
        self._api_key = api_key

    async def async_validate(self) -> bool:
        """Lightweight API check."""
        try:
            await self.async_get_flight_status("LH400", date.today(), with_location=False)
            return True
        except AeroDataBoxError as err:
            if err.code == "not_found":
                return True
            if err.code == "auth":
                return False
            return True

    async def async_get_flight_status(
        self,
        flight_number: str,
        flight_date: date,
        *,
        with_location: bool = False,
    ) -> FlightLiveState | None:
        number = flight_number.upper().replace(" ", "")
        date_str = flight_date.isoformat()
        url = f"https://{RAPIDAPI_HOST}/flights/Number/{number}/{date_str}"
        params = {
            "dateLocalRole": "Both",
            "withLocation": "true" if with_location else "false",
        }
        headers = {
            "X-RapidAPI-Key": self._api_key,
            "X-RapidAPI-Host": RAPIDAPI_HOST,
        }

        async with self._session.get(
            url, headers=headers, params=params, timeout=aiohttp.ClientTimeout(total=25)
        ) as resp:
            if resp.status in (401, 403):
                raise AeroDataBoxError("auth", f"HTTP {resp.status}")
            if resp.status == 404:
                raise AeroDataBoxError("not_found", "Flight not found")
            if resp.status != 200:
                body = await resp.text()
                _LOGGER.debug("AeroDataBox %s: %s", resp.status, body[:500])
                raise AeroDataBoxError("http", f"HTTP {resp.status}")
            data = await resp.json()
        raw = _pick_flight_payload(data)
        if not raw:
            return None
        return _map_flight(raw)


class AeroDataBoxError(Exception):
    """API error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _pick_flight_payload(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        return data[0] if data else None
    if isinstance(data, dict):
        if "flights" in data and isinstance(data["flights"], list) and data["flights"]:
            return data["flights"][0]
        return data
    return None


def _parse_time(block: dict[str, Any] | None) -> datetime | None:
    if not block:
        return None
    for key in ("utc", "local"):
        nested = block.get(key)
        if isinstance(nested, str) and nested:
            try:
                parsed = dt_util.parse_datetime(nested)
                if parsed:
                    return dt_util.as_local(parsed)
            except (ValueError, TypeError):
                continue
        if isinstance(block.get(key), dict):
            inner = block[key]
            for sub in ("utc", "local"):
                if isinstance(inner.get(sub), str):
                    parsed = dt_util.parse_datetime(inner[sub])
                    if parsed:
                        return dt_util.as_local(parsed)
    if isinstance(block.get("utc"), str):
        parsed = dt_util.parse_datetime(block["utc"])
        if parsed:
            return dt_util.as_local(parsed)
    if isinstance(block.get("local"), str):
        parsed = dt_util.parse_datetime(block["local"])
        if parsed:
            return dt_util.as_local(parsed)
    return None


def _delay_minutes(scheduled: datetime | None, estimated: datetime | None) -> int | None:
    if not scheduled or not estimated:
        return None
    delta = int((estimated - scheduled).total_seconds() // 60)
    return delta


def _map_flight(raw: dict[str, Any]) -> FlightLiveState:
    dep = raw.get("departure") or {}
    arr = raw.get("arrival") or {}
    dep_airport = dep.get("airport") or {}
    arr_airport = arr.get("airport") or {}
    airline = raw.get("airline") or {}

    dep_scheduled = _parse_time(dep.get("scheduledTime"))
    dep_estimated = _parse_time(dep.get("revisedTime")) or _parse_time(
        dep.get("predictedTime")
    ) or _parse_time(dep.get("actualTime")) or dep_scheduled

    arr_scheduled = _parse_time(arr.get("scheduledTime"))
    arr_estimated = _parse_time(arr.get("revisedTime")) or _parse_time(
        arr.get("predictedTime")
    ) or _parse_time(arr.get("actualTime")) or arr_scheduled

    status_raw = str(raw.get("status") or "unknown").lower().replace(" ", "")
    status = STATUS_MAP.get(status_raw, "unknown")
    if status == "unknown" and status_raw:
        for key, val in STATUS_MAP.items():
            if key in status_raw:
                status = val
                break

    dep_delay = _delay_minutes(dep_scheduled, dep_estimated)
    arr_delay = _delay_minutes(arr_scheduled, arr_estimated)

    now = dt_util.now()
    in_air = status in ("departed", "en_route")
    progress = _compute_progress(
        status, now, dep_scheduled, dep_estimated, arr_scheduled, arr_estimated
    )

    return FlightLiveState(
        status=status,
        airline=str(airline.get("name") or "") or None,
        origin=str(dep_airport.get("iata") or dep_airport.get("icao") or "") or None,
        destination=str(arr_airport.get("iata") or arr_airport.get("icao") or "") or None,
        origin_name=str(dep_airport.get("name") or "") or None,
        destination_name=str(arr_airport.get("name") or "") or None,
        dep_scheduled=dep_scheduled,
        dep_estimated=dep_estimated,
        arr_scheduled=arr_scheduled,
        arr_estimated=arr_estimated,
        dep_delay_min=dep_delay,
        arr_delay_min=arr_delay,
        dep_terminal=str(dep.get("terminal") or "") or None,
        dep_gate=str(dep.get("gate") or "") or None,
        arr_terminal=str(arr.get("terminal") or "") or None,
        arr_gate=str(arr.get("gate") or "") or None,
        progress=progress,
        in_air=in_air,
    )


def _compute_progress(
    status: str,
    now: datetime,
    dep_scheduled: datetime | None,
    dep_estimated: datetime | None,
    arr_scheduled: datetime | None,
    arr_estimated: datetime | None,
) -> int:
    if status in ("landed", "cancelled"):
        return 100 if status == "landed" else 0

    dep_eff = dep_estimated or dep_scheduled
    arr_eff = arr_estimated or arr_scheduled
    if not dep_eff or not arr_eff or arr_eff <= dep_eff:
        if status in ("departed", "en_route"):
            return 50
        return 0

    if now < dep_eff:
        return 0
    if now >= arr_eff:
        return 100

    ratio = (now - dep_eff).total_seconds() / (arr_eff - dep_eff).total_seconds()
    return max(0, min(100, int(ratio * 100)))
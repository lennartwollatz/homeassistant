"""REST client for the Smarthome calendar module API."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin, urlparse

import aiohttp

from .const import SMARTHOME_CALENDARS_PATH, SMARTHOME_EVENTS_PATH

_LOGGER = logging.getLogger(__name__)


def normalize_api_base_url(raw: str) -> str:
    """Ensure base URL points at the API root (…/api) without trailing slash."""
    base = (raw or "").strip()
    if not base:
        return ""
    if not base.startswith(("http://", "https://")):
        base = f"http://{base}"
    parsed = urlparse(base)
    path = (parsed.path or "").rstrip("/")
    if not path.endswith("/api"):
        if path in ("", "/"):
            path = "/api"
        else:
            path = f"{path}/api"
    return f"{parsed.scheme}://{parsed.netloc}{path}"


class SmarthomeCalendarApi:
    """Fetch calendars and events from the Smarthome backend."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str,
        api_token: str | None = None,
    ) -> None:
        self._session = session
        self._base_url = normalize_api_base_url(base_url)
        self._api_token = (api_token or "").strip() or None

    @property
    def base_url(self) -> str:
        return self._base_url

    def _headers(self) -> dict[str, str]:
        if not self._api_token:
            return {}
        return {"Authorization": f"Bearer {self._api_token}"}

    def _url(self, path: str) -> str:
        return urljoin(f"{self._base_url}/", path.lstrip("/"))

    async def async_get_calendars(self) -> list[dict[str, Any]]:
        """Return calendar definitions from GET /modules/calendar/calendars."""
        url = self._url(SMARTHOME_CALENDARS_PATH)
        async with self._session.get(url, headers=self._headers(), timeout=30) as resp:
            resp.raise_for_status()
            data = await resp.json()
        if not isinstance(data, list):
            _LOGGER.warning("Unexpected calendars response: %s", type(data))
            return []
        return [c for c in data if isinstance(c, dict)]

    async def async_get_events(
        self,
        time_from: str | None = None,
        time_to: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return events; optional ISO range query params like the Smarthome frontend."""
        params: dict[str, str] = {}
        if time_from:
            params["from"] = time_from
        if time_to:
            params["to"] = time_to
        url = self._url(SMARTHOME_EVENTS_PATH)
        async with self._session.get(
            url, headers=self._headers(), params=params or None, timeout=60
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()
        if not isinstance(data, list):
            _LOGGER.warning("Unexpected events response: %s", type(data))
            return []
        return [e for e in data if isinstance(e, dict)]

    async def async_validate(self) -> bool:
        """Check reachability and auth by loading the calendar list."""
        if not self._base_url:
            return False
        try:
            await self.async_get_calendars()
        except (TimeoutError, aiohttp.ClientError, ValueError):
            return False
        return True
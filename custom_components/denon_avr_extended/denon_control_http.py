"""Denon AVR control API (HTTP port 8080/80) – MS surround commands."""

from __future__ import annotations

import logging
import re
from urllib.parse import quote

import aiohttp

from .const import DEFAULT_PORT_AVR_HTTP, DEFAULT_PORT_AVR_HTTP_ALT, HTTP_TIMEOUT

_LOGGER = logging.getLogger(__name__)

_APPCOMMAND_GET_SURROUND = (
    '<?xml version="1.0" encoding="utf-8"?>'
    "<tx><cmd id=\"1\">GetSurroundModeStatus</cmd></tx>"
)


class DenonControlHttpClient:
    """formiPhoneAppDirect.xml and AppCommand.xml on port 8080 (fallback 80)."""

    def __init__(self, host: str, session: aiohttp.ClientSession) -> None:
        self._host = host
        self._session = session
        self._ports = (DEFAULT_PORT_AVR_HTTP, DEFAULT_PORT_AVR_HTTP_ALT)

    async def set_sound_mode(self, ms_token: str) -> None:
        """Send MS<token> via GET (spaces URL-encoded)."""
        command = f"MS{quote(ms_token, safe='')}"
        last_error: Exception | None = None
        for port in self._ports:
            url = (
                f"http://{self._host}:{port}"
                f"/goform/formiPhoneAppDirect.xml?{command}"
            )
            try:
                async with self._session.get(
                    url,
                    timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT),
                ) as response:
                    if response.status < 400:
                        _LOGGER.debug("Sound mode set via port %s: %s", port, ms_token)
                        return
                    last_error = RuntimeError(f"HTTP {response.status} on port {port}")
            except (TimeoutError, aiohttp.ClientError, OSError) as err:
                last_error = err
                _LOGGER.debug("Sound mode set failed port %s: %s", port, err)
        raise RuntimeError(
            f"Sound-Modus konnte nicht gesetzt werden ({ms_token})"
        ) from last_error

    async def get_surround_mode_status(self) -> str | None:
        """Read current surround mode from AppCommand.xml."""
        headers = {"Content-Type": 'text/xml; charset="utf-8"'}
        last_error: Exception | None = None
        for port in self._ports:
            url = f"http://{self._host}:{port}/goform/AppCommand.xml"
            try:
                async with self._session.post(
                    url,
                    data=_APPCOMMAND_GET_SURROUND.encode("utf-8"),
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT),
                ) as response:
                    if response.status >= 400:
                        last_error = RuntimeError(f"HTTP {response.status}")
                        continue
                    body = await response.text()
                    mode = _parse_surround_mode(body)
                    if mode:
                        return mode
            except (TimeoutError, aiohttp.ClientError, OSError) as err:
                last_error = err
                _LOGGER.debug("Surround status failed port %s: %s", port, err)
        if last_error:
            _LOGGER.debug("Surround mode read failed on %s: %s", self._host, last_error)
        return None


def _parse_surround_mode(xml: str) -> str | None:
    match = re.search(r"<SurroundMode>([^<]+)</SurroundMode>", xml, re.IGNORECASE)
    if not match:
        return None
    value = match.group(1).strip()
    return value or None
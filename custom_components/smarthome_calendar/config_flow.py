"""Config flow for Smarthome Calendar (direct CalDAV / ICS, no Smarthome backend)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .caldav_client import AppleCaldavClient
from .const import (
    CONF_CALENDAR_ID,
    CONF_ICAL_URL,
    CONF_SERVER,
    CONF_SOURCE,
    DEFAULT_APPLE_CALDAV_SERVER,
    DEFAULT_NAME,
    DOMAIN,
    SOURCE_APPLE_CALDAV,
    SOURCE_ICAL,
)
from .ical_fetch import IcalCalendarClient, normalize_ical_url

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:  # Home Assistant < 2024.11
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult


@config_entries.HANDLERS.register(DOMAIN)
class SmarthomeCalendarConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Smarthome Calendar."""

    VERSION = 1

    def __init__(self) -> None:
        self._calendars: list[dict[str, Any]] = []
        self._apple_username: str = ""
        self._apple_password: str = ""
        self._apple_server: str = DEFAULT_APPLE_CALDAV_SERVER

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose Apple CalDAV (default path) or ICS feed."""
        return self.async_show_menu(
            step_id="user",
            menu_options={
                "apple": "Apple / iCloud (CalDAV)",
                "ical": "ICS-URL (optional)",
            },
        )

    async def async_step_pick_calendar(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        options = sorted(
            self._calendars,
            key=lambda c: str(c.get("name") or c.get("id", "")).lower(),
        )
        calendar_selector = SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(
                        value=str(cal["id"]),
                        label=str(cal.get("name") or cal["id"]),
                    )
                    for cal in options
                    if cal.get("id")
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_CALENDAR_ID): calendar_selector,
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
            }
        )

        if user_input is not None:
            calendar_id = user_input[CONF_CALENDAR_ID]
            selected = next(
                (c for c in self._calendars if str(c.get("id")) == calendar_id),
                None,
            )
            display_name = user_input.get(CONF_NAME) or (
                str(selected.get("name")) if selected else DEFAULT_NAME
            )
            unique = f"{self._apple_username}|{calendar_id}".lower()
            await self.async_set_unique_id(unique)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=display_name,
                data={
                    CONF_SOURCE: SOURCE_APPLE_CALDAV,
                    CONF_USERNAME: self._apple_username,
                    CONF_PASSWORD: self._apple_password,
                    CONF_SERVER: self._apple_server,
                    CONF_CALENDAR_ID: calendar_id,
                    CONF_NAME: display_name,
                },
            )

        return self.async_show_form(step_id="pick_calendar", data_schema=schema)

    async def async_step_apple(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): str,
                vol.Optional(CONF_SERVER, default=DEFAULT_APPLE_CALDAV_SERVER): str,
            }
        )

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            server = (user_input.get(CONF_SERVER) or DEFAULT_APPLE_CALDAV_SERVER).strip()
            if not username or not password:
                errors["base"] = "invalid_auth"
            else:
                client = AppleCaldavClient(
                    self.hass, username, password, server=server
                )
                if not await client.async_validate_credentials():
                    errors["base"] = "invalid_auth"
                else:
                    self._apple_username = username
                    self._apple_password = password
                    self._apple_server = server
                    self._calendars = await client.async_list_calendars()
                    if not self._calendars:
                        errors["base"] = "no_calendars"
                    else:
                        return await self.async_step_pick_calendar()

        return self.async_show_form(
            step_id="apple",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_ical(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Required(CONF_ICAL_URL): str,
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
            }
        )

        if user_input is not None:
            url = normalize_ical_url(user_input[CONF_ICAL_URL])
            session = async_get_clientsession(self.hass)
            client = IcalCalendarClient(session, url)
            if not await client.async_validate():
                errors["base"] = "cannot_connect"
            else:
                unique = url.lower()
                await self.async_set_unique_id(unique)
                self._abort_if_unique_id_configured()
                name = user_input.get(CONF_NAME) or DEFAULT_NAME
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_SOURCE: SOURCE_ICAL,
                        CONF_ICAL_URL: url,
                        CONF_NAME: name,
                    },
                )

        return self.async_show_form(
            step_id="ical",
            data_schema=schema,
            errors=errors,
        )
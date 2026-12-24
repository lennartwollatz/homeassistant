"""Config flow for Smarthome Calendar."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import SmarthomeCalendarApi, normalize_api_base_url
from .const import (
    CONF_API_TOKEN,
    CONF_BASE_URL,
    CONF_CALENDAR_ID,
    CONF_ICAL_URL,
    CONF_SOURCE,
    DEFAULT_NAME,
    DOMAIN,
    SOURCE_ICAL,
    SOURCE_SMARTHOME,
)
from .ical_fetch import IcalCalendarClient, normalize_ical_url

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:  # Home Assistant < 2024.11
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult

SOURCE_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=[
            SelectOptionDict(
                value=SOURCE_SMARTHOME,
                label="Smarthome-Backend (REST API)",
            ),
            SelectOptionDict(
                value=SOURCE_ICAL,
                label="ICS-URL (öffentlicher/privater Feed)",
            ),
        ],
        mode=SelectSelectorMode.DROPDOWN,
    )
)


@config_entries.HANDLERS.register(DOMAIN)
class SmarthomeCalendarConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Smarthome Calendar."""

    VERSION = 1

    def __init__(self) -> None:
        self._source: str | None = None
        self._calendars: list[dict[str, Any]] = []
        self._base_url: str = ""
        self._api_token: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            source = user_input[CONF_SOURCE]
            self._source = source
            if source == SOURCE_SMARTHOME:
                return await self.async_step_smarthome()
            return await self.async_step_ical()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_SOURCE): SOURCE_SELECTOR}),
        )

    async def async_step_smarthome(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Required(CONF_BASE_URL): str,
                vol.Optional(CONF_API_TOKEN): str,
            }
        )

        if user_input is not None:
            base = normalize_api_base_url(user_input[CONF_BASE_URL])
            if not base:
                errors["base"] = "cannot_connect"
            else:
                session = async_get_clientsession(self.hass)
                api = SmarthomeCalendarApi(
                    session,
                    base,
                    api_token=user_input.get(CONF_API_TOKEN),
                )
                try:
                    calendars = await api.async_get_calendars()
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Smarthome calendar list failed")
                    errors["base"] = "cannot_connect"
                else:
                    visible = [
                        c
                        for c in calendars
                        if c.get("show", True) is not False
                    ]
                    if not visible:
                        errors["base"] = "no_calendars"
                    else:
                        self._calendars = visible
                        self._base_url = base
                        self._api_token = user_input.get(CONF_API_TOKEN)
                        return await self.async_step_pick_calendar()

        return self.async_show_form(
            step_id="smarthome",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "hint": "API-Basis z. B. http://192.168.1.10:3000/api – wie im Smarthome-Frontend."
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
            unique = f"{self._base_url}|{calendar_id}".lower()
            await self.async_set_unique_id(unique)
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=display_name,
                data={
                    CONF_SOURCE: SOURCE_SMARTHOME,
                    CONF_BASE_URL: self._base_url,
                    CONF_API_TOKEN: self._api_token or "",
                    CONF_CALENDAR_ID: calendar_id,
                    CONF_NAME: display_name,
                },
            )

        return self.async_show_form(step_id="pick_calendar", data_schema=schema)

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
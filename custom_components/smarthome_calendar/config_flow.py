"""Config flow for Smarthome Calendar (direct CalDAV / ICS)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .caldav_client import AppleCaldavClient
from .const import (
    CONF_CALENDARS,
    CONF_CALENDAR_IDS,
    CONF_ICAL_URL,
    CONF_PERSONS,
    CONF_SERVER,
    CONF_SOURCE,
    DEFAULT_APPLE_CALDAV_SERVER,
    DEFAULT_NAME,
    DOMAIN,
    PERSON_FIELD_PREFIX,
    SOURCE_APPLE_CALDAV,
    SOURCE_ICAL,
)
from .ical_fetch import IcalCalendarClient, normalize_ical_url

_LOGGER = logging.getLogger(__name__)

PERSON_SELECTOR = EntitySelector(
    EntitySelectorConfig(domain="person", multiple=True)
)

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:  # Home Assistant < 2024.11
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult


def _calendar_options(
    calendars: list[dict[str, Any]],
) -> list[SelectOptionDict]:
    options = sorted(
        calendars,
        key=lambda c: str(c.get("name") or c.get("id", "")).lower(),
    )
    return [
        SelectOptionDict(
            value=str(cal["id"]),
            label=str(cal.get("name") or cal["id"]),
        )
        for cal in options
        if cal.get("id")
    ]


def _build_assign_persons_schema(
    selected: list[dict[str, Any]],
    defaults: dict[str, list[str]] | None = None,
) -> vol.Schema:
    defaults = defaults or {}
    fields: dict[Any, Any] = {}
    for index, calendar in enumerate(selected):
        field_key = f"{PERSON_FIELD_PREFIX}{index}"
        calendar_id = str(calendar["id"])
        fields[vol.Optional(field_key, default=defaults.get(calendar_id, []))] = (
            PERSON_SELECTOR
        )
    return vol.Schema(fields)


def _person_field_descriptions(
    selected: list[dict[str, Any]],
) -> dict[str, str]:
    return {
        f"{PERSON_FIELD_PREFIX}{index}": str(
            calendar.get("name") or calendar.get("id", "")
        )
        for index, calendar in enumerate(selected)
    }


def _calendars_from_assign_step(
    selected: list[dict[str, Any]], user_input: dict[str, Any]
) -> list[dict[str, Any]]:
    configured: list[dict[str, Any]] = []
    for index, calendar in enumerate(selected):
        field_key = f"{PERSON_FIELD_PREFIX}{index}"
        persons = user_input.get(field_key) or []
        configured.append(
            {
                "id": str(calendar["id"]),
                "name": str(calendar.get("name") or calendar["id"]),
                CONF_PERSONS: list(persons),
            }
        )
    return configured


@config_entries.HANDLERS.register(DOMAIN)
class SmarthomeCalendarConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Smarthome Calendar."""

    VERSION = 2

    def __init__(self) -> None:
        self._calendars: list[dict[str, Any]] = []
        self._selected_calendars: list[dict[str, Any]] = []
        self._apple_username: str = ""
        self._apple_password: str = ""
        self._apple_server: str = DEFAULT_APPLE_CALDAV_SERVER

    @staticmethod
    @config_entries.callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> SmarthomeCalendarOptionsFlowHandler:
        return SmarthomeCalendarOptionsFlowHandler(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user",
            menu_options={
                "apple": "Apple / iCloud (CalDAV)",
                "ical": "ICS-URL (optional)",
            },
        )

    async def async_step_pick_calendars(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        calendar_selector = SelectSelector(
            SelectSelectorConfig(
                options=_calendar_options(self._calendars),
                mode=SelectSelectorMode.DROPDOWN,
                multiple=True,
            )
        )
        schema = vol.Schema({vol.Required(CONF_CALENDAR_IDS): calendar_selector})

        if user_input is not None:
            chosen_ids = user_input.get(CONF_CALENDAR_IDS) or []
            if not isinstance(chosen_ids, list):
                chosen_ids = [chosen_ids]
            self._selected_calendars = [
                cal
                for cal in self._calendars
                if str(cal.get("id")) in chosen_ids
            ]
            if not self._selected_calendars:
                errors["base"] = "no_calendars"
            else:
                return await self.async_step_assign_persons()

        return self.async_show_form(
            step_id="pick_calendars",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_assign_persons(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        schema = _build_assign_persons_schema(self._selected_calendars)

        if user_input is not None:
            calendars = _calendars_from_assign_step(self._selected_calendars, user_input)
            unique = self._apple_username.lower()
            await self.async_set_unique_id(unique)
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=f"iCloud ({self._apple_username})",
                data={
                    CONF_SOURCE: SOURCE_APPLE_CALDAV,
                    CONF_USERNAME: self._apple_username,
                    CONF_PASSWORD: self._apple_password,
                    CONF_SERVER: self._apple_server,
                    CONF_CALENDARS: calendars,
                },
            )

        return self.async_show_form(
            step_id="assign_persons",
            data_schema=schema,
            description_placeholders={
                "count": str(len(self._selected_calendars)),
            },
            data_description=_person_field_descriptions(self._selected_calendars),
        )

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
                        return await self.async_step_pick_calendars()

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
                vol.Optional("display_name", default=DEFAULT_NAME): str,
                vol.Optional("ical_persons", default=[]): PERSON_SELECTOR,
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
                name = user_input.get("display_name") or DEFAULT_NAME
                persons = user_input.get("ical_persons") or []
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_SOURCE: SOURCE_ICAL,
                        CONF_ICAL_URL: url,
                        CONF_CALENDARS: [
                            {
                                "id": url,
                                "name": name,
                                CONF_PERSONS: list(persons),
                            }
                        ],
                    },
                )

        return self.async_show_form(
            step_id="ical",
            data_schema=schema,
            errors=errors,
        )


class SmarthomeCalendarOptionsFlowHandler(config_entries.OptionsFlow):
    """Options to change calendars and person assignments."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry
        self._calendars: list[dict[str, Any]] = []
        self._selected_calendars: list[dict[str, Any]] = []

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._config_entry
        if entry.data.get(CONF_SOURCE) != SOURCE_APPLE_CALDAV:
            return self.async_abort(reason="not_apple")

        username = entry.data[CONF_USERNAME]
        password = entry.data[CONF_PASSWORD]
        client = AppleCaldavClient(
            self.hass,
            username,
            password,
            server=entry.data.get(CONF_SERVER),
        )
        if not await client.async_validate_credentials():
            return self.async_abort(reason="invalid_auth")

        self._calendars = await client.async_list_calendars()
        if user_input is not None:
            return await self.async_step_pick_calendars(user_input)

        current_ids = {
            str(item["id"])
            for item in entry.data.get(CONF_CALENDARS, [])
            if isinstance(item, dict)
        }
        calendar_selector = SelectSelector(
            SelectSelectorConfig(
                options=_calendar_options(self._calendars),
                mode=SelectSelectorMode.DROPDOWN,
                multiple=True,
            )
        )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_CALENDAR_IDS, default=list(current_ids)
                ): calendar_selector,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_pick_calendars(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return await self.async_step_init()

        chosen_ids = user_input.get(CONF_CALENDAR_IDS) or []
        if not isinstance(chosen_ids, list):
            chosen_ids = [chosen_ids]
        self._selected_calendars = [
            cal for cal in self._calendars if str(cal.get("id")) in chosen_ids
        ]
        if not self._selected_calendars:
            return await self.async_step_init()

        existing_persons = {
            str(item["id"]): list(item.get(CONF_PERSONS) or [])
            for item in self._config_entry.data.get(CONF_CALENDARS, [])
            if isinstance(item, dict) and item.get("id")
        }
        return await self.async_step_assign_persons(
            defaults_map=existing_persons
        )

    async def async_step_assign_persons(
        self,
        user_input: dict[str, Any] | None = None,
        *,
        defaults_map: dict[str, list[str]] | None = None,
    ) -> ConfigFlowResult:
        defaults_by_index: dict[str, list[str]] = {}
        if defaults_map:
            for index, calendar in enumerate(self._selected_calendars):
                defaults_by_index[str(calendar["id"])] = defaults_map.get(
                    str(calendar["id"]), []
                )
        schema = _build_assign_persons_schema(
            self._selected_calendars,
            defaults=defaults_by_index if defaults_map else None,
        )

        if user_input is not None:
            calendars = _calendars_from_assign_step(self._selected_calendars, user_input)
            new_data = {**self._config_entry.data, CONF_CALENDARS: calendars}
            self.hass.config_entries.async_update_entry(
                self._config_entry, data=new_data
            )
            await self.hass.config_entries.async_reload(self._config_entry.entry_id)
            return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="assign_persons",
            data_schema=schema,
            description_placeholders={
                "count": str(len(self._selected_calendars)),
            },
            data_description=_person_field_descriptions(self._selected_calendars),
        )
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


def _calendar_select_options(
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


def _all_calendar_ids(calendars: list[dict[str, Any]]) -> list[str]:
    return [str(cal["id"]) for cal in calendars if cal.get("id")]


def _chosen_as_list(chosen: Any) -> list[str]:
    if chosen is None:
        return []
    if isinstance(chosen, list):
        return [str(item).strip() for item in chosen if str(item).strip()]
    return [str(chosen).strip()] if str(chosen).strip() else []


def _match_selected_calendars(
    all_calendars: list[dict[str, Any]], chosen: list[str]
) -> list[dict[str, Any]]:
    """Match by CalDAV-URL; falls die UI Anzeigenamen liefert, auch darüber."""
    by_id = {str(cal["id"]): cal for cal in all_calendars if cal.get("id")}
    by_name = {
        str(cal.get("name", "")): cal for cal in all_calendars if cal.get("name")
    }
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in _chosen_as_list(chosen):
        cal = by_id.get(item) or by_name.get(item)
        if cal is None:
            continue
        cal_id = str(cal["id"])
        if cal_id in seen:
            continue
        selected.append(cal)
        seen.add(cal_id)
    return selected


def _calendars_without_persons(
    selected: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(cal["id"]),
            "name": str(cal.get("name") or cal["id"]),
            CONF_PERSONS: [],
        }
        for cal in selected
    ]


class _PersonWizardMixin:
    _selected_calendars: list[dict[str, Any]]
    _configured_calendars: list[dict[str, Any]]
    _person_step_index: int
    _person_defaults: dict[str, list[str]]

    def _person_wizard_reset(self, defaults: dict[str, list[str]] | None = None) -> None:
        self._configured_calendars = []
        self._person_step_index = 0
        self._person_defaults = defaults or {}

    async def _async_person_wizard_step(
        self,
        user_input: dict[str, Any] | None,
        *,
        on_finished: Any,
    ) -> ConfigFlowResult:
        total = len(self._selected_calendars)
        if total == 0:
            return await on_finished([])

        if user_input is not None:
            cal = self._selected_calendars[self._person_step_index]
            self._configured_calendars.append(
                {
                    "id": str(cal["id"]),
                    "name": str(cal.get("name") or cal["id"]),
                    CONF_PERSONS: list(user_input.get(CONF_PERSONS) or []),
                }
            )
            self._person_step_index += 1

        if self._person_step_index >= total:
            return await on_finished(self._configured_calendars)

        cal = self._selected_calendars[self._person_step_index]
        cal_id = str(cal["id"])
        schema = vol.Schema({vol.Optional(CONF_PERSONS): PERSON_SELECTOR})
        form_kwargs: dict[str, Any] = {
            "step_id": "assign_persons",
            "data_schema": schema,
            "description_placeholders": {
                "calendar": str(cal.get("name") or cal_id),
                "index": str(self._person_step_index + 1),
                "count": str(total),
            },
        }
        defaults = list(self._person_defaults.get(cal_id, []))
        if defaults:
            form_kwargs["suggested_values"] = {CONF_PERSONS: defaults}
        return self.async_show_form(**form_kwargs)


@config_entries.HANDLERS.register(DOMAIN)
class SmarthomeCalendarConfigFlow(
    config_entries.ConfigFlow, _PersonWizardMixin, domain=DOMAIN
):
    """Handle a config flow for Smarthome Calendar."""

    VERSION = 2

    def __init__(self) -> None:
        self._calendars: list[dict[str, Any]] = []
        self._selected_calendars: list[dict[str, Any]] = []
        self._configured_calendars: list[dict[str, Any]] = []
        self._person_step_index = 0
        self._person_defaults: dict[str, list[str]] = {}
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
                options=_calendar_select_options(self._calendars),
                mode=SelectSelectorMode.DROPDOWN,
                multiple=True,
            )
        )
        schema = vol.Schema({vol.Required(CONF_CALENDAR_IDS): calendar_selector})

        if user_input is not None:
            try:
                chosen = _chosen_as_list(user_input.get(CONF_CALENDAR_IDS))
                self._selected_calendars = _match_selected_calendars(
                    self._calendars, chosen
                )
                if not self._selected_calendars:
                    errors["base"] = "no_calendars"
                self._person_wizard_reset()
                return await self.async_step_assign_persons()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Kalenderauswahl fehlgeschlagen")
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="pick_calendars",
            data_schema=schema,
            errors=errors,
            suggested_values={
                CONF_CALENDAR_IDS: _all_calendar_ids(self._calendars),
            },
        )

    async def async_step_assign_persons(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        try:
            return await self._async_person_wizard_step(
                user_input, on_finished=self._async_finish_apple_config
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Personen-Zuordnung fehlgeschlagen")
            return await self._async_finish_apple_config(
                _calendars_without_persons(self._selected_calendars)
            )

    async def _async_finish_apple_config(
        self, calendars: list[dict[str, Any]]
    ) -> ConfigFlowResult:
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
                vol.Optional(CONF_PERSONS): PERSON_SELECTOR,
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
                persons = user_input.get(CONF_PERSONS) or []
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


class SmarthomeCalendarOptionsFlowHandler(
    config_entries.OptionsFlow, _PersonWizardMixin
):
    """Options to change calendars and person assignments."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry
        self._calendars: list[dict[str, Any]] = []
        self._selected_calendars: list[dict[str, Any]] = []
        self._configured_calendars: list[dict[str, Any]] = []
        self._person_step_index = 0
        self._person_defaults: dict[str, list[str]] = {}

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
        calendar_selector = SelectSelector(
            SelectSelectorConfig(
                options=_calendar_select_options(self._calendars),
                mode=SelectSelectorMode.DROPDOWN,
                multiple=True,
            )
        )
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                chosen = _chosen_as_list(user_input.get(CONF_CALENDAR_IDS))
                self._selected_calendars = _match_selected_calendars(
                    self._calendars, chosen
                )
                if not self._selected_calendars:
                    errors["base"] = "no_calendars"
                else:
                    existing_persons = {
                        str(item["id"]): list(item.get(CONF_PERSONS) or [])
                        for item in entry.data.get(CONF_CALENDARS, [])
                        if isinstance(item, dict) and item.get("id")
                    }
                    self._person_wizard_reset(existing_persons)
                    return await self.async_step_assign_persons()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Kalender-Optionen fehlgeschlagen")
                errors["base"] = "unknown"

        known_ids = set(_all_calendar_ids(self._calendars))
        current_ids = [
            str(item["id"])
            for item in entry.data.get(CONF_CALENDARS, [])
            if isinstance(item, dict) and str(item.get("id", "")) in known_ids
        ]
        if not current_ids:
            current_ids = _all_calendar_ids(self._calendars)

        schema = vol.Schema({vol.Required(CONF_CALENDAR_IDS): calendar_selector})
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
            suggested_values={CONF_CALENDAR_IDS: current_ids},
        )

    async def async_step_assign_persons(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        try:
            return await self._async_person_wizard_step(
                user_input, on_finished=self._async_finish_options
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Personen-Optionen fehlgeschlagen")
            return await self._async_finish_options(
                _calendars_without_persons(self._selected_calendars)
            )

    async def _async_finish_options(
        self, calendars: list[dict[str, Any]]
    ) -> ConfigFlowResult:
        new_data = {**self._config_entry.data, CONF_CALENDARS: calendars}
        self.hass.config_entries.async_update_entry(self._config_entry, data=new_data)
        await self.hass.config_entries.async_reload(self._config_entry.entry_id)
        return self.async_create_entry(title="", data={})
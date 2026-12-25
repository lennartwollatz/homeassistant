"""Config flow: iCloud-Anmeldung → alle Kalender → je Personen + Sichtbarkeit."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .caldav_client import AppleCaldavClient
from .const import (
    CONF_CALENDARS,
    CONF_ICAL_URL,
    CONF_PERSONS,
    CONF_SERVER,
    CONF_SHOW,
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
except ImportError:
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult


def _calendar_config(
    cal: dict[str, Any],
    *,
    persons: list[str] | None = None,
    show: bool = True,
) -> dict[str, Any]:
    return {
        "id": str(cal["id"]),
        "name": str(cal.get("name") or cal["id"]),
        CONF_PERSONS: list(persons or []),
        CONF_SHOW: show,
    }


class _CalendarSetupWizard:
    """Schrittweise: je erkanntem Kalender Personen + Sichtbarkeit."""

    _discovered: list[dict[str, Any]]
    _configured: list[dict[str, Any]]
    _step_index: int
    _defaults_by_id: dict[str, dict[str, Any]]

    def _wizard_reset(
        self,
        discovered: list[dict[str, Any]],
        defaults: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._discovered = discovered
        self._configured = []
        self._step_index = 0
        self._defaults_by_id = defaults or {}

    def _defaults_for(self, cal_id: str) -> dict[str, Any]:
        return self._defaults_by_id.get(
            cal_id,
            {CONF_PERSONS: [], CONF_SHOW: True},
        )

    async def _async_calendar_setup_step(
        self,
        user_input: dict[str, Any] | None,
        *,
        on_finished: Any,
    ) -> ConfigFlowResult:
        total = len(self._discovered)
        if total == 0:
            return await on_finished([])

        if user_input is not None:
            cal = self._discovered[self._step_index]
            persons = list(user_input.get(CONF_PERSONS) or [])
            show = bool(user_input.get(CONF_SHOW, True))
            self._configured.append(
                _calendar_config(cal, persons=persons, show=show)
            )
            self._step_index += 1

            if user_input.get("finish_rest_with_defaults"):
                while self._step_index < total:
                    rest = self._discovered[self._step_index]
                    self._configured.append(
                        _calendar_config(rest, persons=persons, show=show)
                    )
                    self._step_index += 1

        if self._step_index >= total:
            return await on_finished(self._configured)

        cal = self._discovered[self._step_index]
        cal_id = str(cal["id"])
        defaults = self._defaults_for(cal_id)
        schema = vol.Schema(
            {
                vol.Optional(CONF_PERSONS, default=list(defaults.get(CONF_PERSONS) or [])): (
                    PERSON_SELECTOR
                ),
                vol.Required(CONF_SHOW, default=defaults.get(CONF_SHOW, True)): bool,
                vol.Optional("finish_rest_with_defaults", default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="calendar_setup",
            data_schema=schema,
            description_placeholders={
                "calendar": str(cal.get("name") or cal_id),
                "index": str(self._step_index + 1),
                "count": str(total),
            },
        )


@config_entries.HANDLERS.register(DOMAIN)
class SmarthomeCalendarConfigFlow(
    config_entries.ConfigFlow, _CalendarSetupWizard, domain=DOMAIN
):
    VERSION = 3

    def __init__(self) -> None:
        self._discovered: list[dict[str, Any]] = []
        self._configured: list[dict[str, Any]] = []
        self._step_index = 0
        self._defaults_by_id: dict[str, dict[str, Any]] = {}
        self._apple_username = ""
        self._apple_password = ""
        self._apple_server = DEFAULT_APPLE_CALDAV_SERVER

    @staticmethod
    @config_entries.callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> SmarthomeCalendarOptionsFlowHandler:
        return SmarthomeCalendarOptionsFlowHandler(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_apple()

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
                try:
                    if not await client.async_validate_credentials():
                        errors["base"] = "invalid_auth"
                    else:
                        discovered = await client.async_list_calendars()
                        if not discovered:
                            errors["base"] = "no_calendars"
                        else:
                            self._apple_username = username
                            self._apple_password = password
                            self._apple_server = server
                            self._wizard_reset(discovered)
                            return await self.async_step_calendar_setup()
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("iCloud-Anmeldung fehlgeschlagen")
                    errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="apple",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_calendar_setup(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_calendar_setup_step(
            user_input, on_finished=self._async_finish_apple
        )

    async def _async_finish_apple(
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

    async def async_step_ical(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Legacy-Pfad (Menü nur noch Apple); Schritt bleibt für Abwärtskompatibilität."""
        return self.async_abort(reason="not_apple")


class SmarthomeCalendarOptionsFlowHandler(
    config_entries.OptionsFlow, _CalendarSetupWizard
):
    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry
        self._discovered = []
        self._configured = []
        self._step_index = 0
        self._defaults_by_id = {}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._config_entry
        if entry.data.get(CONF_SOURCE) != SOURCE_APPLE_CALDAV:
            return self.async_abort(reason="not_apple")

        client = AppleCaldavClient(
            self.hass,
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            server=entry.data.get(CONF_SERVER),
        )
        try:
            if not await client.async_validate_credentials():
                return self.async_abort(reason="invalid_auth")
            discovered = await client.async_list_calendars()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("iCloud-Optionen: Kalenderliste fehlgeschlagen")
            return self.async_abort(reason="invalid_auth")

        if not discovered:
            return self.async_abort(reason="no_calendars")

        defaults: dict[str, dict[str, Any]] = {}
        for item in entry.data.get(CONF_CALENDARS, []):
            if isinstance(item, dict) and item.get("id"):
                defaults[str(item["id"])] = {
                    CONF_PERSONS: list(item.get(CONF_PERSONS) or []),
                    CONF_SHOW: item.get(CONF_SHOW, True) is not False,
                }

        self._wizard_reset(discovered, defaults)
        return await self.async_step_calendar_setup()

    async def async_step_calendar_setup(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_calendar_setup_step(
            user_input, on_finished=self._async_finish_options
        )

    async def _async_finish_options(
        self, calendars: list[dict[str, Any]]
    ) -> ConfigFlowResult:
        new_data = {**self._config_entry.data, CONF_CALENDARS: calendars}
        self.hass.config_entries.async_update_entry(self._config_entry, data=new_data)
        await self.hass.config_entries.async_reload(self._config_entry.entry_id)
        return self.async_create_entry(title="", data={})
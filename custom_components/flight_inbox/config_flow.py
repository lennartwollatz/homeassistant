"""Config flow for Flight Inbox."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_EXTRA_SENDER_DOMAINS,
    CONF_IMAP_HOST,
    CONF_IMAP_PASSWORD,
    CONF_IMAP_PORT,
    CONF_IMAP_SSL,
    CONF_IMAP_USERNAME,
    CONF_LANDED_VISIBLE_HOURS,
    CONF_MAIL_FOLDER,
    CONF_MAIL_SCAN_DAYS,
    CONF_MAIL_SCAN_INTERVAL,
    CONF_PARSER_LANGUAGE,
    CONF_RAPIDAPI_KEY,
    DEFAULT_IMAP_PORT_SSL,
    DEFAULT_IMAP_PORT_PLAIN,
    DEFAULT_LANDED_VISIBLE_HOURS,
    DEFAULT_MAIL_FOLDER,
    DEFAULT_MAIL_SCAN_DAYS,
    DEFAULT_MAIL_SCAN_INTERVAL_MIN,
    DEFAULT_NAME,
    DOMAIN,
)
from .flight_status import AeroDataBoxClient, AeroDataBoxError
from .imap_reader import async_validate_imap

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult


@config_entries.HANDLERS.register(DOMAIN)
class FlightInboxConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._imap: dict[str, Any] = {}
        self._api_key: str = ""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Required(CONF_IMAP_HOST): str,
                vol.Required(CONF_IMAP_PORT, default=DEFAULT_IMAP_PORT_SSL): NumberSelector(
                    NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
                ),
                vol.Required(CONF_IMAP_SSL, default=True): BooleanSelector(),
                vol.Required(CONF_IMAP_USERNAME): str,
                vol.Required(CONF_IMAP_PASSWORD): str,
                vol.Optional(CONF_MAIL_FOLDER, default=DEFAULT_MAIL_FOLDER): str,
            }
        )

        if user_input is not None:
            host = user_input[CONF_IMAP_HOST].strip()
            port = int(user_input[CONF_IMAP_PORT])
            use_ssl = bool(user_input[CONF_IMAP_SSL])
            username = user_input[CONF_IMAP_USERNAME].strip()
            password = user_input[CONF_IMAP_PASSWORD]
            folder = (user_input.get(CONF_MAIL_FOLDER) or DEFAULT_MAIL_FOLDER).strip()

            if not host or not username or not password:
                errors["base"] = "invalid_auth"
            else:
                ok = await async_validate_imap(
                    self.hass,
                    host=host,
                    port=port,
                    use_ssl=use_ssl,
                    username=username,
                    password=password,
                    folder=folder,
                )
                if not ok:
                    errors["base"] = "cannot_connect"
                else:
                    self._imap = {
                        CONF_IMAP_HOST: host,
                        CONF_IMAP_PORT: port,
                        CONF_IMAP_SSL: use_ssl,
                        CONF_IMAP_USERNAME: username,
                        CONF_IMAP_PASSWORD: password,
                        CONF_MAIL_FOLDER: folder,
                    }
                    return await self.async_step_api()

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_api(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Required(CONF_RAPIDAPI_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )

        if user_input is not None:
            api_key = (user_input.get(CONF_RAPIDAPI_KEY) or "").strip()
            if not api_key:
                errors["base"] = "invalid_api_key"
            else:
                session = async_get_clientsession(self.hass)
                client = AeroDataBoxClient(session, api_key)
                try:
                    valid = await client.async_validate()
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("AeroDataBox validation failed")
                    errors["base"] = "cannot_connect"
                else:
                    if not valid:
                        errors["base"] = "invalid_api_key"
                    else:
                        self._api_key = api_key
                        return await self.async_step_options()

        return self.async_show_form(step_id="api", data_schema=schema, errors=errors)

    async def async_step_options(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Optional(
                    CONF_MAIL_SCAN_DAYS, default=DEFAULT_MAIL_SCAN_DAYS
                ): NumberSelector(
                    NumberSelectorConfig(min=1, max=90, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(
                    CONF_MAIL_SCAN_INTERVAL,
                    default=DEFAULT_MAIL_SCAN_INTERVAL_MIN,
                ): NumberSelector(
                    NumberSelectorConfig(min=5, max=120, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_EXTRA_SENDER_DOMAINS, default=""): str,
                vol.Optional(CONF_PARSER_LANGUAGE, default="de"): vol.In(["de", "en"]),
                vol.Optional(
                    CONF_LANDED_VISIBLE_HOURS, default=DEFAULT_LANDED_VISIBLE_HOURS
                ): NumberSelector(
                    NumberSelectorConfig(min=0, max=168, mode=NumberSelectorMode.BOX)
                ),
            }
        )

        if user_input is not None:
            username = self._imap[CONF_IMAP_USERNAME]
            host = self._imap[CONF_IMAP_HOST]
            unique = f"{username}@{host}".lower()
            await self.async_set_unique_id(unique)
            self._abort_if_unique_id_configured()

            extra = [
                d.strip()
                for d in str(user_input.get(CONF_EXTRA_SENDER_DOMAINS) or "").split(",")
                if d.strip()
            ]

            title = user_input.get(CONF_NAME) or DEFAULT_NAME
            data = {
                **self._imap,
                CONF_RAPIDAPI_KEY: getattr(self, "_api_key", ""),
                CONF_MAIL_SCAN_DAYS: int(user_input.get(CONF_MAIL_SCAN_DAYS)),
                CONF_MAIL_SCAN_INTERVAL: int(
                    user_input.get(CONF_MAIL_SCAN_INTERVAL)
                ),
                CONF_EXTRA_SENDER_DOMAINS: extra,
                CONF_PARSER_LANGUAGE: user_input.get(CONF_PARSER_LANGUAGE) or "de",
                CONF_LANDED_VISIBLE_HOURS: int(
                    user_input.get(CONF_LANDED_VISIBLE_HOURS)
                ),
                CONF_NAME: title,
            }
            return self.async_create_entry(title=title, data=data)

        return self.async_show_form(step_id="options", data_schema=schema, errors=errors)
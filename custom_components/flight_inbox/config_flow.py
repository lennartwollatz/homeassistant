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
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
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
    CONF_MAIL_FOLDERS,
    CONF_MAIL_SCAN_DAYS,
    CONF_MAIL_SCAN_INTERVAL,
    CONF_PARSER_LANGUAGE,
    CONF_RAPIDAPI_KEY,
    CONFIG_ENTRY_VERSION,
    DEFAULT_IMAP_PORT_SSL,
    DEFAULT_LANDED_VISIBLE_HOURS,
    DEFAULT_MAIL_FOLDER,
    DEFAULT_MAIL_SCAN_DAYS,
    DEFAULT_MAIL_SCAN_INTERVAL_MIN,
    DEFAULT_NAME,
    DOMAIN,
)
from .flight_status import AeroDataBoxClient
from .imap_reader import ImapConnectionError, async_list_imap_folders, async_test_imap_login

_LOGGER = logging.getLogger(__name__)

_IMAP_ERROR_CODES = frozenset(
    {
        "invalid_auth",
        "cannot_connect",
        "cannot_connect_folders",
        "no_folders",
        "no_folders_selected",
    }
)


def _imap_kwargs(imap: dict[str, Any]) -> dict[str, Any]:
    return {
        "host": imap[CONF_IMAP_HOST],
        "port": int(imap[CONF_IMAP_PORT]),
        "use_ssl": bool(imap[CONF_IMAP_SSL]),
        "username": imap[CONF_IMAP_USERNAME],
        "password": imap[CONF_IMAP_PASSWORD],
    }


def _coerce_port(value: object) -> int:
    if isinstance(value, bool):
        raise TypeError("port")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise TypeError(f"invalid port: {value!r}")


def _user_data_schema() -> vol.Schema:
    """Schema without vol.Required(..., default=...) — that breaks the config flow."""
    return vol.Schema(
        {
            vol.Required(CONF_IMAP_HOST): str,
            vol.Optional(CONF_IMAP_PORT, default=DEFAULT_IMAP_PORT_SSL): NumberSelector(
                NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
            ),
            vol.Optional(CONF_IMAP_SSL, default=True): BooleanSelector(),
            vol.Required(CONF_IMAP_USERNAME): str,
            vol.Required(CONF_IMAP_PASSWORD): str,
        }
    )


def _default_user_suggested() -> dict[str, Any]:
    return {
        CONF_IMAP_PORT: DEFAULT_IMAP_PORT_SSL,
        CONF_IMAP_SSL: True,
    }


try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult


@config_entries.HANDLERS.register(DOMAIN)
class FlightInboxConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow."""

    VERSION = CONFIG_ENTRY_VERSION

    def __init__(self) -> None:
        self._imap: dict[str, Any] = {}
        self._api_key: str = ""
        self._folder_names: list[str] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        schema = _user_data_schema()

        if user_input is not None:
            try:
                host = str(user_input[CONF_IMAP_HOST]).strip()
                port = _coerce_port(user_input[CONF_IMAP_PORT])
                use_ssl = bool(user_input[CONF_IMAP_SSL])
                username = str(user_input[CONF_IMAP_USERNAME]).strip()
                password = str(user_input[CONF_IMAP_PASSWORD])
            except (TypeError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                if not host or not username or not password:
                    errors["base"] = "invalid_auth"
                else:
                    try:
                        await async_test_imap_login(
                            self.hass,
                            host=host,
                            port=port,
                            use_ssl=use_ssl,
                            username=username,
                            password=password,
                        )
                    except ImapConnectionError as err:
                        code = (
                            err.code
                            if err.code in _IMAP_ERROR_CODES
                            else "cannot_connect"
                        )
                        errors["base"] = code
                    except Exception:  # noqa: BLE001
                        _LOGGER.exception("IMAP login failed")
                        errors["base"] = "cannot_connect"
                    else:
                        self._imap = {
                            CONF_IMAP_HOST: host,
                            CONF_IMAP_PORT: port,
                            CONF_IMAP_SSL: use_ssl,
                            CONF_IMAP_USERNAME: username,
                            CONF_IMAP_PASSWORD: password,
                        }
                        self._folder_names = []
                        return await self.async_step_folders()

        if user_input is not None and errors:
            suggested = {**_default_user_suggested(), **dict(user_input)}
        else:
            suggested = _default_user_suggested()

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            suggested_values=suggested,
        )

    async def async_step_folders(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if not self._imap:
            return await self.async_step_user()

        errors: dict[str, str] = {}
        if not self._folder_names:
            try:
                self._folder_names = await async_list_imap_folders(
                    self.hass, **_imap_kwargs(self._imap)
                )
            except ImapConnectionError as err:
                code = (
                    err.code if err.code in _IMAP_ERROR_CODES else "cannot_connect_folders"
                )
                errors["base"] = code
            except Exception:  # noqa: BLE001
                _LOGGER.exception("IMAP folder list failed")
                errors["base"] = "cannot_connect_folders"
            else:
                if not self._folder_names:
                    errors["base"] = "no_folders"

        if errors and not self._folder_names:
            folder_error = errors.get("base", "cannot_connect_folders")
            imap_snapshot = dict(self._imap)
            self._imap = {}
            self._folder_names = []
            return self.async_show_form(
                step_id="user",
                data_schema=_user_data_schema(),
                errors={"base": folder_error},
                suggested_values={
                    **_default_user_suggested(),
                    CONF_IMAP_HOST: imap_snapshot.get(CONF_IMAP_HOST, ""),
                    CONF_IMAP_PORT: imap_snapshot.get(CONF_IMAP_PORT, DEFAULT_IMAP_PORT_SSL),
                    CONF_IMAP_SSL: imap_snapshot.get(CONF_IMAP_SSL, True),
                    CONF_IMAP_USERNAME: imap_snapshot.get(CONF_IMAP_USERNAME, ""),
                },
            )

        options = [
            SelectOptionDict(value=name, label=name) for name in self._folder_names
        ]
        default_folders = (
            [DEFAULT_MAIL_FOLDER]
            if DEFAULT_MAIL_FOLDER in self._folder_names
            else [self._folder_names[0]]
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_MAIL_FOLDERS): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                        multiple=True,
                    )
                ),
            }
        )

        if user_input is not None:
            selected = user_input.get(CONF_MAIL_FOLDERS) or []
            if not selected:
                errors["base"] = "no_folders_selected"
            else:
                self._imap[CONF_MAIL_FOLDERS] = list(selected)
                return await self.async_step_api()

        return self.async_show_form(
            step_id="folders",
            data_schema=schema,
            errors=errors,
            suggested_values={CONF_MAIL_FOLDERS: default_folders},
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
                CONF_RAPIDAPI_KEY: self._api_key,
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
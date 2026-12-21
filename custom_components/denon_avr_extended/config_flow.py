"""Config flow for Denon AVR Extended."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DEFAULT_HEOS_PID, DenonAvrApi
from .const import CONF_PID, DEFAULT_NAME, DOMAIN
from .host import normalize_denon_host

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.config_entries import ConfigFlowResult
except ImportError:  # Home Assistant < 2024.11
    from homeassistant.data_entry_flow import FlowResult as ConfigFlowResult

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
        vol.Optional(CONF_PID): int,
    }
)


@config_entries.HANDLERS.register(DOMAIN)
class DenonAvrExtendedConfigFlow(config_entries.ConfigFlow):
    """Handle a config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_denon_host(user_input[CONF_HOST])
            if not host:
                errors["base"] = "cannot_connect"
                return self.async_show_form(
                    step_id="user",
                    data_schema=STEP_USER_DATA_SCHEMA,
                    errors=errors,
                )
            await self.async_set_unique_id(host.lower())
            self._abort_if_unique_id_configured()

            session = async_get_clientsession(self.hass)
            api = DenonAvrApi(
                host,
                session,
                pid=user_input.get(CONF_PID),
                name=user_input.get(CONF_NAME),
            )
            try:
                if not await api.validate():
                    errors["base"] = "cannot_connect"
                else:
                    pid = await api.ensure_pid()
                    if pid <= 0:
                        pid = DEFAULT_HEOS_PID
                    return self.async_create_entry(
                        title=user_input.get(CONF_NAME) or host,
                        data={
                            CONF_HOST: host,
                            CONF_NAME: user_input.get(CONF_NAME, DEFAULT_NAME),
                            CONF_PID: pid,
                        },
                    )
            except (TimeoutError, OSError):
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during config flow")
                errors["base"] = "cannot_connect"
            finally:
                await api.close()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )
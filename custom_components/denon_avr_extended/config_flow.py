"""Config flow for Denon AVR Extended."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DenonAvrApi
from .const import CONF_PID, DEFAULT_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
        vol.Optional(CONF_PID): int,
    }
)


class DenonAvrExtendedConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1
    MINOR_VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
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
                    return self.async_create_entry(
                        title=user_input.get(CONF_NAME) or host,
                        data={
                            CONF_HOST: host,
                            CONF_NAME: user_input.get(CONF_NAME, DEFAULT_NAME),
                            CONF_PID: pid,
                        },
                    )
            except (TimeoutError, OSError, aiohttp.ClientError):
                errors["base"] = "cannot_connect"
            finally:
                await api.close()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )
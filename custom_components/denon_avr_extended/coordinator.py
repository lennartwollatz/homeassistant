"""Data update coordinator."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DenonAvrApi, ReceiverState
from .const import CONF_PID, DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


class DenonAvrCoordinator(DataUpdateCoordinator[ReceiverState]):
    """Poll receiver state."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: DenonAvrApi) -> None:
        super().__init__(
            hass,
            logger=_LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=SCAN_INTERVAL),
        )
        self.entry = entry
        self.api = api

    async def _async_update_data(self) -> ReceiverState:
        data = await self.api.update()
        if not data.available:
            raise UpdateFailed(f"Receiver {self.api.host} nicht erreichbar")
        pid = self.api.pid
        if pid > 0 and self.entry.data.get(CONF_PID) != pid:
            self.hass.config_entries.async_update_entry(
                self.entry,
                data={**self.entry.data, CONF_PID: pid},
            )
        return data
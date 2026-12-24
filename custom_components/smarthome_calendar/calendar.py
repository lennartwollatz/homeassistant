"""Calendar platform for Smarthome Calendar."""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SmarthomeCalendarCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SmarthomeCalendarCoordinator = entry.runtime_data
    async_add_entities([SmarthomeCalendarEntity(coordinator, entry)])


class SmarthomeCalendarEntity(CoordinatorEntity[SmarthomeCalendarCoordinator], CalendarEntity):
    """A calendar fed from Smarthome or an ICS URL."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        coordinator: SmarthomeCalendarCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": entry.title,
            "manufacturer": "Smarthome",
        }

    @property
    def event(self) -> CalendarEvent | None:
        return self.coordinator.data

    @callback
    def _handle_coordinator_update(self) -> None:
        super()._handle_coordinator_update()
        self.async_update_event_listeners()

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        start_date = dt_util.as_local(start_date)
        end_date = dt_util.as_local(end_date)
        return await self.coordinator.async_get_events_in_range(start_date, end_date)
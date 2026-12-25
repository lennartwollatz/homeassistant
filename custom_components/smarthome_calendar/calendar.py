"""Calendar platform for Smarthome Calendar."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_PERSONS, CONF_SHOW, DOMAIN, SOURCE_APPLE_CALDAV, calendar_unique_id
from .coordinator import SmarthomeCalendarCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SmarthomeCalendarCoordinator = entry.runtime_data
    async_add_entities(
        [
            SmarthomeCalendarEntity(coordinator, entry, calendar)
            for calendar in coordinator.calendars
        ]
    )


class SmarthomeCalendarEntity(
    CoordinatorEntity[SmarthomeCalendarCoordinator], CalendarEntity
):
    """One calendar (with optional person assignment)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmarthomeCalendarCoordinator,
        entry: ConfigEntry,
        calendar: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._calendar_id: str = calendar["id"]
        self._persons: list[str] = list(calendar.get(CONF_PERSONS) or [])
        self._show: bool = calendar.get(CONF_SHOW, True) is not False
        self._attr_unique_id = calendar_unique_id(entry.entry_id, self._calendar_id)
        self._attr_name = calendar.get("name") or self._calendar_id

        device_name = entry.title
        if entry.data.get("source") == SOURCE_APPLE_CALDAV and entry.data.get("username"):
            device_name = f"iCloud ({entry.data['username']})"

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=device_name,
            manufacturer="Apple",
        )

    @property
    def event(self) -> CalendarEvent | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._calendar_id)

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        return {CONF_PERSONS: self._persons, CONF_SHOW: self._show}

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
        return await self.coordinator.async_get_events_in_range(
            self._calendar_id, start_date, end_date
        )
"""Select platform for input sources."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DenonAvrCoordinator
from .media_player import coordinator_entry_id


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data
    async_add_entities([DenonSourceSelect(coordinator)])


class DenonSourceSelect(CoordinatorEntity[DenonAvrCoordinator], SelectEntity):
    """Active input source for main zone."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_source"
        self._attr_name = "Eingang"
        self._attr_has_entity_name = True
        self._attr_icon = "mdi:hdmi-port"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator_entry_id(self.coordinator))},
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and bool(
            self.coordinator.data.sources
        )

    @property
    def options(self) -> list[str]:
        return [s.name for s in self.coordinator.data.sources]

    @property
    def current_option(self) -> str | None:
        for source in self.coordinator.data.sources:
            if source.selected:
                return source.name
        return self.options[0] if self.options else None

    async def async_select_option(self, option: str) -> None:
        source = next(
            (s for s in self.coordinator.data.sources if s.name == option),
            None,
        )
        if not source:
            return
        await self.coordinator.api.set_source(source.index)
        await self.coordinator.async_request_refresh()
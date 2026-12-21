"""Switch platform (zones, subwoofer power)."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DenonAvrCoordinator
from .discovery import DynamicEntityController
from .media_player import coordinator_entry_id


def _zone_entities(coordinator: DenonAvrCoordinator) -> list[SwitchEntity]:
    return [
        DenonZoneSwitch(coordinator, zone.tag, zone.display_name)
        for zone in coordinator.data.zones
    ]


def _subwoofer_switch(coordinator: DenonAvrCoordinator) -> list[SwitchEntity]:
    if not coordinator.data.subwoofers:
        return []
    return [DenonSubwooferPowerSwitch(coordinator)]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data

    zone_discovery = DynamicEntityController(hass, coordinator, async_add_entities)
    zone_discovery.start(_zone_entities)

    sub_discovery = DynamicEntityController(hass, coordinator, async_add_entities)
    sub_discovery.start(_subwoofer_switch)


class DenonAvrSwitchBase(CoordinatorEntity[DenonAvrCoordinator], SwitchEntity):
    """Base switch."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator_entry_id(self.coordinator))},
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class DenonZoneSwitch(DenonAvrSwitchBase):
    """Zone power switch."""

    def __init__(self, coordinator: DenonAvrCoordinator, tag: str, display_name: str) -> None:
        super().__init__(coordinator)
        self._tag = tag
        label = display_name or tag
        self._attr_unique_id = f"{coordinator.entry.entry_id}_zone_{tag.lower()}"
        self._attr_name = f"Zone {label}"
        self._attr_icon = "mdi:speaker-multiple"

    @property
    def is_on(self) -> bool:
        zone = next(
            (z for z in self.coordinator.data.zones if z.tag == self._tag),
            None,
        )
        return zone.power if zone else False

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.api.set_zone_power(self._tag, True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.api.set_zone_power(self._tag, False)
        await self.coordinator.async_request_refresh()


class DenonSubwooferPowerSwitch(DenonAvrSwitchBase):
    """Global subwoofer enable (wie im Smarthome-Backend)."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_subwoofer_power"
        self._attr_name = "Subwoofer aktiv"
        self._attr_icon = "mdi:speaker"
        self._attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        subs = self.coordinator.data.subwoofers
        return subs[0].power if subs else False

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.api.set_subwoofer_power(True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.api.set_subwoofer_power(False)
        await self.coordinator.async_request_refresh()
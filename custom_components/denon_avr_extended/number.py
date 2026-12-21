"""Number platform: volume, limits, subwoofer levels (slider controls)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DenonAvrCoordinator
from .discovery import DynamicEntityController
from .media_player import coordinator_entry_id


def _subwoofer_entities(coordinator: DenonAvrCoordinator) -> list[NumberEntity]:
    entities: list[NumberEntity] = []
    for sub in coordinator.data.subwoofers:
        entities.append(
            DenonSubwooferLevelNumber(
                coordinator,
                sub_id=sub.id,
                sub_name=sub.name,
            )
        )
    return entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data

    static_entities: list[NumberEntity] = [
        DenonMainVolumeNumber(coordinator),
        DenonVolumeStartNumber(coordinator),
        DenonVolumeMaxNumber(coordinator),
    ]
    async_add_entities(static_entities)

    sub_discovery = DynamicEntityController(hass, coordinator, async_add_entities)
    sub_discovery.start(_subwoofer_entities)


class DenonNumberBase(CoordinatorEntity[DenonAvrCoordinator], NumberEntity):
    """Base number entity."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator_entry_id(self.coordinator))},
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class DenonMainVolumeNumber(DenonNumberBase):
    """Haupt-Lautstärke (HEOS) als Slider in den Steuerelementen."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_main_volume"
        self._attr_name = "Lautstärke"
        self._attr_icon = "mdi:volume-high"
        self._attr_mode = NumberMode.SLIDER
        self._attr_native_min_value = 0
        self._attr_native_max_value = 100
        self._attr_native_step = 1
        self._attr_native_unit_of_measurement = "%"

    @property
    def native_value(self) -> float | None:
        vol = self.coordinator.data.volume
        return float(vol) if vol is not None else None

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.coordinator.api.set_volume(int(round(value)))
        except RuntimeError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class DenonVolumeMaxNumber(DenonNumberBase):
    """Maximum volume limit."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_volume_max"
        self._attr_name = "Lautstärke-Maximum"
        self._attr_icon = "mdi:volume-vibrate"
        self._attr_mode = NumberMode.SLIDER
        self._attr_entity_category = EntityCategory.CONFIG
        self._attr_native_min_value = 0
        self._attr_native_max_value = 98
        self._attr_native_step = 1

    @property
    def native_value(self) -> float | None:
        return float(self.coordinator.data.volume_max)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.api.set_volume_max(int(value))
        await self.coordinator.async_request_refresh()


class DenonVolumeStartNumber(DenonNumberBase):
    """Power-on volume level."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_volume_start"
        self._attr_name = "Einschalt-Lautstärke"
        self._attr_icon = "mdi:volume-medium"
        self._attr_mode = NumberMode.SLIDER
        self._attr_entity_category = EntityCategory.CONFIG
        self._attr_native_min_value = 0
        self._attr_native_max_value = 98
        self._attr_native_step = 1

    @property
    def native_value(self) -> float | None:
        return float(self.coordinator.data.volume_start)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.api.set_volume_start(int(value))
        await self.coordinator.async_request_refresh()


class DenonSubwooferLevelNumber(DenonNumberBase):
    """Subwoofer level in dB (pro Kanal)."""

    def __init__(
        self,
        coordinator: DenonAvrCoordinator,
        sub_id: str,
        sub_name: str,
    ) -> None:
        super().__init__(coordinator)
        self._sub_id = sub_id
        self._sub_name = sub_name
        self._attr_unique_id = f"{coordinator.entry.entry_id}_sub_level_{sub_id}"
        self._attr_name = f"{sub_name} Pegel"
        self._attr_icon = "mdi:speaker-wireless"
        self._attr_mode = NumberMode.SLIDER
        self._attr_entity_category = EntityCategory.CONFIG
        self._attr_native_min_value = -12
        self._attr_native_max_value = 12
        self._attr_native_step = 0.5
        self._attr_native_unit_of_measurement = "dB"

    @property
    def native_value(self) -> float | None:
        sub = next(
            (
                s
                for s in self.coordinator.data.subwoofers
                if s.id == self._sub_id or s.name == self._sub_name
            ),
            None,
        )
        return sub.db if sub else None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.api.set_subwoofer_level(
            self._sub_name, value, self.coordinator.data.subwoofers
        )
        await self.coordinator.async_request_refresh()
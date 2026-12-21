"""Sensor platform: status and counts (read-only)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DenonAvrCoordinator
from .discovery import DynamicEntityController
from .media_player import coordinator_entry_id


def _subwoofer_level_sensors(coordinator: DenonAvrCoordinator) -> list[SensorEntity]:
    return [
        DenonSubwooferLevelSensor(coordinator, sub.id, sub.name)
        for sub in coordinator.data.subwoofers
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data
    async_add_entities(
        [
            DenonSubwooferCountSensor(coordinator),
            DenonZoneCountSensor(coordinator),
            DenonPlayStateSensor(coordinator),
            DenonActiveSourceSensor(coordinator),
        ]
    )
    level_discovery = DynamicEntityController(hass, coordinator, async_add_entities)
    level_discovery.start(_subwoofer_level_sensors)


class DenonSensorBase(CoordinatorEntity[DenonAvrCoordinator], SensorEntity):
    """Base sensor."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator_entry_id(self.coordinator))},
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class DenonSubwooferCountSensor(DenonSensorBase):
    """Anzahl erkannter Subwoofer-Kanäle."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_subwoofer_count"
        self._attr_name = "Anzahl Subwoofer"
        self._attr_icon = "mdi:counter"
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        return len(self.coordinator.data.subwoofers)


class DenonZoneCountSensor(DenonSensorBase):
    """Anzahl Zonen."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_zone_count"
        self._attr_name = "Anzahl Zonen"
        self._attr_icon = "mdi:home-sound-in"
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        return len(self.coordinator.data.zones)


class DenonPlayStateSensor(DenonSensorBase):
    """HEOS Wiedergabestatus."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_play_state"
        self._attr_name = "Wiedergabestatus"
        self._attr_icon = "mdi:play-circle-outline"

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.play_state


class DenonActiveSourceSensor(DenonSensorBase):
    """Name der aktiven Quelle."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_active_source"
        self._attr_name = "Aktive Quelle"
        self._attr_icon = "mdi:audio-input-rca"

    @property
    def native_value(self) -> str | None:
        for source in self.coordinator.data.sources:
            if source.selected:
                return source.name
        return None


class DenonSubwooferLevelSensor(DenonSensorBase):
    """Aktueller Pegel pro Subwoofer (Anzeige)."""

    def __init__(
        self,
        coordinator: DenonAvrCoordinator,
        sub_id: str,
        sub_name: str,
    ) -> None:
        super().__init__(coordinator)
        self._sub_id = sub_id
        self._sub_name = sub_name
        self._attr_unique_id = f"{coordinator.entry.entry_id}_sub_db_{sub_id}"
        self._attr_name = f"{sub_name} aktuell"
        self._attr_icon = "mdi:gauge"
        self._attr_state_class = SensorStateClass.MEASUREMENT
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
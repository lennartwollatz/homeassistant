"""Switch platform (zones, subwoofer power)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data

    zone_discovery = DynamicEntityController(hass, coordinator, async_add_entities)
    zone_discovery.start(_zone_entities)

    async_add_entities([DenonSubwooferPowerSwitch(coordinator)])


class _OptimisticSwitchMixin:
    """UI bleibt auf Zielzustand, bis der Coordinator denselben Wert meldet."""

    _pending_on: bool | None = None

    def _clear_pending_if_matched(self, actual: bool) -> None:
        if self._pending_on is not None and actual == self._pending_on:
            self._pending_on = None

    def _effective_on(self, actual: bool) -> bool:
        if self._pending_on is not None:
            return self._pending_on
        return actual

    async def _async_set_switch_state(
        self,
        target_on: bool,
        apply: Callable[[], Awaitable[None]],
    ) -> None:
        self._pending_on = target_on
        self.async_write_ha_state()
        try:
            await apply()
            await self.coordinator.async_request_refresh()  # type: ignore[attr-defined]
        except Exception:
            self._pending_on = None
            self.async_write_ha_state()
            raise
        self._clear_pending_if_matched(self._read_coordinator_on())  # type: ignore[attr-defined]
        self.async_write_ha_state()

    def _handle_coordinator_update(self) -> None:
        self._clear_pending_if_matched(self._read_coordinator_on())  # type: ignore[attr-defined]
        super()._handle_coordinator_update()  # type: ignore[misc]

    def _read_coordinator_on(self) -> bool:
        raise NotImplementedError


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


class DenonZoneSwitch(_OptimisticSwitchMixin, DenonAvrSwitchBase):
    """Zone power switch."""

    def __init__(self, coordinator: DenonAvrCoordinator, tag: str, display_name: str) -> None:
        super().__init__(coordinator)
        self._tag = tag
        label = display_name or tag
        self._attr_unique_id = f"{coordinator.entry.entry_id}_zone_{tag.lower()}"
        self._attr_name = f"Zone {label}"
        self._attr_icon = "mdi:speaker-multiple"

    def _read_coordinator_on(self) -> bool:
        zone = next(
            (z for z in self.coordinator.data.zones if z.tag == self._tag),
            None,
        )
        return zone.power if zone else False

    @property
    def is_on(self) -> bool:
        return self._effective_on(self._read_coordinator_on())

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_set_switch_state(
            True,
            self._apply_turn_on,
        )

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_set_switch_state(
            False,
            self._apply_turn_off,
        )

    async def _apply_turn_on(self) -> None:
        await self.coordinator.api.set_zone_power(self._tag, True)

    async def _apply_turn_off(self) -> None:
        await self.coordinator.api.set_zone_power(self._tag, False)


class DenonSubwooferPowerSwitch(_OptimisticSwitchMixin, DenonAvrSwitchBase):
    """Global subwoofer enable (wie im Smarthome-Backend)."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_subwoofer_power"
        self._attr_name = "Subwoofer aktiv"
        self._attr_icon = "mdi:speaker"
        self._attr_entity_category = EntityCategory.CONFIG

    def _read_coordinator_on(self) -> bool:
        return self.coordinator.data.subwoofer_power

    @property
    def is_on(self) -> bool:
        return self._effective_on(self._read_coordinator_on())

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_set_switch_state(True, self._apply_turn_on)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_set_switch_state(False, self._apply_turn_off)

    async def _apply_turn_on(self) -> None:
        await self.coordinator.api.set_subwoofer_power(True)

    async def _apply_turn_off(self) -> None:
        await self.coordinator.api.set_subwoofer_power(False)
"""Select platform: input source and surround modes."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DenonAvrCoordinator
from .entity import coordinator_entry_id
from .sound_modes import (
    CATEGORY_ENTITY_NAMES,
    SOUND_MODE_CATEGORY_IDS,
    SOUND_MODES_BY_CATEGORY,
    match_label_for_status,
    ms_token_for_label,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data
    sound_entities = [
        DenonSoundModeCategorySelect(coordinator, category_id)
        for category_id in SOUND_MODE_CATEGORY_IDS
    ]
    async_add_entities([DenonSourceSelect(coordinator), *sound_entities])


class DenonSelectBase(CoordinatorEntity[DenonAvrCoordinator], SelectEntity):
    """Base select."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator_entry_id(self.coordinator))},
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class DenonSourceSelect(DenonSelectBase):
    """Active input source for main zone."""

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_source"
        self._attr_name = "Eingang"
        self._attr_icon = "mdi:hdmi-port"

    @property
    def available(self) -> bool:
        return super().available and bool(self.coordinator.data.sources)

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


class DenonSoundModeCategorySelect(DenonSelectBase):
    """Surround mode dropdown for one category (Film / Musik / Spiel / Direkt)."""

    def __init__(self, coordinator: DenonAvrCoordinator, category_id: str) -> None:
        super().__init__(coordinator)
        self._category_id = category_id
        self._mode_options = SOUND_MODES_BY_CATEGORY[category_id]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_sound_{category_id}"
        self._attr_name = CATEGORY_ENTITY_NAMES[category_id]
        self._attr_icon = "mdi:surround-sound"
        self._pending_option: str | None = None

    @property
    def options(self) -> list[str]:
        return [opt.label for opt in self._mode_options]

    def _active_label(self) -> str | None:
        if self._pending_option is not None:
            return self._pending_option
        status = self.coordinator.data.surround_mode
        matched = match_label_for_status(self._category_id, status)
        if matched:
            return matched
        return None

    @property
    def current_option(self) -> str | None:
        active = self._active_label()
        if active and active in self.options:
            return active
        return self.options[0] if self.options else None

    def _clear_pending_if_matched(self) -> None:
        if self._pending_option is None:
            return
        status = self.coordinator.data.surround_mode
        matched = match_label_for_status(self._category_id, status)
        if matched == self._pending_option:
            self._pending_option = None

    def _handle_coordinator_update(self) -> None:
        self._clear_pending_if_matched()
        super()._handle_coordinator_update()

    async def async_select_option(self, option: str) -> None:
        token = ms_token_for_label(self._category_id, option)
        if not token:
            return
        self._pending_option = option
        self.async_write_ha_state()
        try:
            await self.coordinator.api.set_sound_mode(token)
            await self.coordinator.async_request_refresh()
        except Exception:
            self._pending_option = None
            self.async_write_ha_state()
            raise
        self._clear_pending_if_matched()
        self.async_write_ha_state()
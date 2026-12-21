"""Media player platform."""

from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DenonAvrCoordinator
from .entity import DOMAIN_ICON


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DenonAvrCoordinator = entry.runtime_data
    async_add_entities([DenonAvrMediaPlayer(coordinator)])


class DenonAvrMediaPlayer(CoordinatorEntity[DenonAvrCoordinator], MediaPlayerEntity):
    """HEOS media player for main zone playback."""

    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.PREVIOUS_TRACK
        | MediaPlayerEntityFeature.PLAY_MEDIA
    )

    def __init__(self, coordinator: DenonAvrCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id_prefix(coordinator)}_media"
        self._attr_name = coordinator.api.name
        self._attr_has_entity_name = True
        self._attr_icon = DOMAIN_ICON

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator_entry_id(self.coordinator))},
            manufacturer="Denon",
            model="VSX AVR",
            name=self.coordinator.api.name,
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def volume_level(self) -> float | None:
        vol = self.coordinator.data.volume
        if vol is None:
            return None
        return vol / 100.0

    @property
    def is_volume_muted(self) -> bool | None:
        return self.coordinator.data.muted

    @property
    def extra_state_attributes(self) -> dict[str, int | str | None]:
        return {
            "heos_pid": self.coordinator.data.heos_pid or None,
        }

    @property
    def state(self) -> MediaPlayerState:
        raw = self.coordinator.data.play_state
        if raw is None:
            return MediaPlayerState.IDLE
        mapping = {
            "play": MediaPlayerState.PLAYING,
            "pause": MediaPlayerState.PAUSED,
            "stop": MediaPlayerState.IDLE,
        }
        return mapping.get(raw.lower(), MediaPlayerState.IDLE)

    async def async_set_volume_level(self, volume: float) -> None:
        await self.coordinator.api.set_volume(int(round(volume * 100)))
        await self.coordinator.async_request_refresh()

    async def async_mute_volume(self, mute: bool) -> None:
        await self.coordinator.api.set_mute(mute)
        await self.coordinator.async_request_refresh()

    async def async_media_play(self) -> None:
        await self.coordinator.api.set_play_state("play")
        await self.coordinator.async_request_refresh()

    async def async_media_pause(self) -> None:
        await self.coordinator.api.set_play_state("pause")
        await self.coordinator.async_request_refresh()

    async def async_media_stop(self) -> None:
        await self.coordinator.api.set_play_state("stop")
        await self.coordinator.async_request_refresh()

    async def async_media_next_track(self) -> None:
        await self.coordinator.api.play_next()
        await self.coordinator.async_request_refresh()

    async def async_media_previous_track(self) -> None:
        await self.coordinator.api.play_previous()
        await self.coordinator.async_request_refresh()

    async def async_play_media(self, media_type: str, media_id: str, **kwargs) -> None:
        """Play stream URL via HEOS browse/play_stream."""
        await self.coordinator.api.play_url(media_id)
        await self.coordinator.async_request_refresh()


def coordinator_entry_id(coordinator: DenonAvrCoordinator) -> str:
    return coordinator.entry.entry_id


def entry_id_prefix(coordinator: DenonAvrCoordinator) -> str:
    return coordinator_entry_id(coordinator)
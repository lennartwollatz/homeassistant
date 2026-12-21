"""Media player platform."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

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
    """HEOS media player for main zone playback (wie HeosSpeaker / DenonReceiver)."""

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
        self._pending_volume: int | None = None
        self._pending_muted: bool | None = None
        self._pending_play_state: str | None = None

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

    def _coordinator_volume(self) -> int | None:
        return self.coordinator.data.volume

    def _coordinator_muted(self) -> bool | None:
        return self.coordinator.data.muted

    def _coordinator_play_state(self) -> str | None:
        return self.coordinator.data.play_state

    def _clear_pending_if_matched(self) -> None:
        vol = self._coordinator_volume()
        if self._pending_volume is not None and vol is not None and vol == self._pending_volume:
            self._pending_volume = None
        muted = self._coordinator_muted()
        if self._pending_muted is not None and muted is not None and muted == self._pending_muted:
            self._pending_muted = None
        play = self._coordinator_play_state()
        if (
            self._pending_play_state is not None
            and play is not None
            and play == self._pending_play_state
        ):
            self._pending_play_state = None

    def _handle_coordinator_update(self) -> None:
        self._clear_pending_if_matched()
        super()._handle_coordinator_update()

    @property
    def volume_level(self) -> float | None:
        if self._pending_volume is not None:
            return self._pending_volume / 100.0
        vol = self._coordinator_volume()
        if vol is None:
            return None
        return vol / 100.0

    @property
    def is_volume_muted(self) -> bool | None:
        if self._pending_muted is not None:
            return self._pending_muted
        return self._coordinator_muted()

    @property
    def extra_state_attributes(self) -> dict[str, int | str | None]:
        return {
            "heos_pid": self.coordinator.data.heos_pid or None,
        }

    @property
    def state(self) -> MediaPlayerState:
        raw = self._pending_play_state or self._coordinator_play_state()
        if raw is None:
            return MediaPlayerState.IDLE
        mapping = {
            "play": MediaPlayerState.PLAYING,
            "pause": MediaPlayerState.PAUSED,
            "stop": MediaPlayerState.IDLE,
        }
        return mapping.get(raw.lower(), MediaPlayerState.IDLE)

    async def _run_media_action(
        self,
        apply: Callable[[], Awaitable[None]],
    ) -> None:
        try:
            await apply()
            await self.coordinator.async_request_refresh()
        except Exception:
            self._pending_volume = None
            self._pending_muted = None
            self._pending_play_state = None
            self.async_write_ha_state()
            raise
        self._clear_pending_if_matched()
        self.async_write_ha_state()

    async def async_set_volume_level(self, volume: float) -> None:
        level = int(round(volume * 100))
        self._pending_volume = level
        self.async_write_ha_state()
        await self._run_media_action(
            lambda: self.coordinator.api.set_volume(level)
        )

    async def async_mute_volume(self, mute: bool) -> None:
        self._pending_muted = mute
        self.async_write_ha_state()
        await self._run_media_action(lambda: self.coordinator.api.set_mute(mute))

    async def async_media_play(self) -> None:
        self._pending_play_state = "play"
        self.async_write_ha_state()
        await self._run_media_action(
            lambda: self.coordinator.api.set_play_state("play")
        )

    async def async_media_pause(self) -> None:
        self._pending_play_state = "pause"
        self.async_write_ha_state()
        await self._run_media_action(
            lambda: self.coordinator.api.set_play_state("pause")
        )

    async def async_media_stop(self) -> None:
        self._pending_play_state = "stop"
        self.async_write_ha_state()
        await self._run_media_action(
            lambda: self.coordinator.api.set_play_state("stop")
        )

    async def async_media_next_track(self) -> None:
        await self._run_media_action(self.coordinator.api.play_next)

    async def async_media_previous_track(self) -> None:
        await self._run_media_action(self.coordinator.api.play_previous)

    async def async_play_media(self, media_type: str, media_id: str, **kwargs) -> None:
        """Play stream URL via HEOS browse/play_stream."""
        self._pending_play_state = "play"
        self.async_write_ha_state()
        await self._run_media_action(
            lambda: self.coordinator.api.play_url(media_id)
        )


def coordinator_entry_id(coordinator: DenonAvrCoordinator) -> str:
    return coordinator.entry.entry_id


def entry_id_prefix(coordinator: DenonAvrCoordinator) -> str:
    return coordinator_entry_id(coordinator)
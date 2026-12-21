"""Combined Denon HTTP + HEOS API for one receiver."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import aiohttp

from .denon_http import (
    DenonHttpClient,
    DenonSource,
    DenonSubwoofer,
    DenonZone,
    map_zone_tag,
)
from .heos_client import HeosClient

_LOGGER = logging.getLogger(__name__)

PID_CACHE_SECONDS = 60


def play_state_from_heos(value: str | None) -> str:
    """Wie DeviceSpeaker.playStateFromHeos im Smarthome-Backend."""
    normalized = (value or "").strip().lower()
    if normalized in ("play", "playing"):
        return "play"
    if normalized in ("pause", "paused"):
        return "pause"
    return "stop"


@dataclass
class ReceiverState:
    """Cached state for coordinator."""

    volume: int | None = None
    muted: bool | None = None
    play_state: str | None = None
    zones: list[DenonZone] = field(default_factory=list)
    sources: list[DenonSource] = field(default_factory=list)
    subwoofers: list[DenonSubwoofer] = field(default_factory=list)
    subwoofer_power: bool = False
    volume_max: int = 0
    volume_start: int = 0
    heos_pid: int = 0
    available: bool = True


class DenonAvrApi:
    """Facade matching smarthome DenonReceiver capabilities."""

    def __init__(
        self,
        host: str,
        session: aiohttp.ClientSession,
        pid: int | None = None,
        name: str | None = None,
    ) -> None:
        self.host = host
        self.name = name or host
        self._pid = pid or 0
        self._http = DenonHttpClient(host, session)
        self._heos = HeosClient(host)
        self._pid_resolved_at = 0.0
        self._selected_source_index: str | None = None

    async def close(self) -> None:
        await self._heos.disconnect()

    @property
    def pid(self) -> int:
        return self._pid

    async def validate(self) -> bool:
        return await self._http.is_receiver()

    async def ensure_pid(self) -> int:
        if (
            self._pid > 0
            and time.monotonic() - self._pid_resolved_at < PID_CACHE_SECONDS
        ):
            return self._pid

        def read_pid(player: dict) -> int:
            raw = player.get("pid")
            try:
                return int(raw)
            except (TypeError, ValueError):
                return 0

        players = await self._heos.get_players()
        device_name = self.name.strip().lower()
        match = None

        if self._pid > 0 and any(read_pid(p) == self._pid for p in players):
            self._pid_resolved_at = time.monotonic()
            return self._pid

        if device_name:
            match = next(
                (
                    p
                    for p in players
                    if str(p.get("name", "")).strip().lower() == device_name
                ),
                None,
            )
        if not match and device_name:
            match = next(
                (
                    p
                    for p in players
                    if device_name in str(p.get("name", "")).strip().lower()
                    or str(p.get("name", "")).strip().lower() in device_name
                ),
                None,
            )
        if not match:
            host = self.host.replace("[", "").replace("]", "")
            match = next(
                (
                    p
                    for p in players
                    if str(p.get("ip", "")).replace("[", "").replace("]", "") == host
                ),
                None,
            )
        if not match and players:
            match = players[0]

        candidates: list[int] = []
        if match:
            pid = read_pid(match)
            if pid > 0:
                candidates.append(pid)
        for player in players:
            pid = read_pid(player)
            if pid > 0 and pid not in candidates:
                candidates.append(pid)
        if not candidates and await self.validate():
            # Wie im Smarthome-Backend: Default pid=1 für AVR/HEOS-Host
            candidates.append(1)

        for pid in candidates:
            if await self._heos.ping_player(pid):
                self._pid = pid
                self._pid_resolved_at = time.monotonic()
                if pid != candidates[0]:
                    _LOGGER.info(
                        "HEOS Player-ID %s für %s ermittelt", pid, self.host
                    )
                return self._pid

        _LOGGER.warning(
            "Keine gültige HEOS Player-ID für %s (Kandidaten: %s)",
            self.host,
            candidates,
        )
        return self._pid

    async def require_pid(self) -> int:
        pid = await self.ensure_pid()
        if pid <= 0:
            raise RuntimeError(
                "Keine gültige HEOS Player-ID. "
                "Integration neu einrichten und optional Player-ID (pid) angeben."
            )
        return pid

    async def _update_heos(self, state: ReceiverState) -> bool:
        """Lautstärke & Wiedergabe per HEOS player/get_* (pid)."""
        try:
            pid = await self.ensure_pid()
            state.heos_pid = pid
            if pid <= 0:
                return False
            volume = await self._heos.get_volume(pid)
            muted = await self._heos.get_mute(pid)
            play_raw = await self._heos.get_play_state(pid)
            if volume is not None:
                state.volume = volume
            if muted is not None:
                state.muted = muted
            if play_raw is not None:
                state.play_state = play_state_from_heos(play_raw)
            return True
        except (TimeoutError, ConnectionError, RuntimeError, OSError) as err:
            _LOGGER.debug("HEOS update failed %s: %s", self.host, err)
            return False

    async def _update_http(self, state: ReceiverState) -> bool:
        """Zonen, Quellen, Subwoofer per Denon HTTPS."""
        try:
            state.zones = await self._http.get_zones()
            state.volume_max, state.volume_start = await self._http.get_volume_config()
            state.sources = await self._http.get_sources(self._selected_source_index)
            for src in state.sources:
                if src.selected:
                    self._selected_source_index = src.index
            state.subwoofer_power = await self._http.get_subwoofer_power()
            state.subwoofers = await self._http.get_subwoofers()
            for sub in state.subwoofers:
                sub.power = state.subwoofer_power
            return True
        except (TimeoutError, ConnectionError, RuntimeError, OSError) as err:
            _LOGGER.debug("HTTP update failed %s: %s", self.host, err)
            return False

    async def update(self) -> ReceiverState:
        state = ReceiverState()
        heos_ok = await self._update_heos(state)
        http_ok = await self._update_http(state)
        state.available = heos_ok or http_ok
        return state

    async def set_volume(self, level: int) -> None:
        pid = await self.require_pid()
        await self._heos.set_volume(pid, level)

    async def set_mute(self, mute: bool) -> None:
        pid = await self.require_pid()
        await self._heos.set_mute(pid, mute)

    async def set_play_state(self, state: str) -> None:
        pid = await self.require_pid()
        await self._heos.set_play_state(pid, state)

    async def play_next(self) -> None:
        pid = await self.require_pid()
        await self._heos.play_next(pid)

    async def play_previous(self) -> None:
        pid = await self.require_pid()
        await self._heos.play_previous(pid)

    async def play_url(self, url: str) -> None:
        pid = await self.require_pid()
        await self._heos.play_stream(pid, url)

    async def set_zone_power(self, zone_tag: str, power: bool) -> None:
        """zone_tag: MainZone, Zone2, Zone3 (oder lesbarer Name)."""
        tag = map_zone_tag(zone_tag)
        await self._http.set_zone_power(tag, power)

    async def set_source(self, source_index: str) -> None:
        await self._http.set_source(source_index)
        self._selected_source_index = source_index

    async def set_volume_max(self, value: int) -> None:
        await self._http.set_volume_max(value)

    async def set_volume_start(self, value: int) -> None:
        await self._http.set_volume_start(value)

    async def set_subwoofer_power(self, power: bool) -> None:
        await self._http.set_subwoofer_power(power)

    async def set_subwoofer_level(
        self, subwoofer_name: str, level: float, subwoofers: list[DenonSubwoofer]
    ) -> None:
        sub = next(
            (
                s
                for s in subwoofers
                if s.name == subwoofer_name or s.id == subwoofer_name
            ),
            None,
        )
        speaker_index = sub.speaker_index if sub else "30"  # Denon Subwoofer-Kanal
        await self._http.set_subwoofer_level(speaker_index, level)
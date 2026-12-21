"""Denon receiver HTTP API (port 10443) – ported from smarthome HeosDeviceController."""

from __future__ import annotations

import logging
import re
import ssl
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import (
    DEFAULT_PORT_HTTP,
    DEFAULT_SUBWOOFER_SPEAKER_INDICES,
    HTTP_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class DenonSource:
    """Input source on the AVR."""

    index: str
    name: str
    selected: bool = False


@dataclass
class DenonZone:
    """AVR zone (Main / Zone2 / Zone3)."""

    tag: str
    display_name: str
    power: bool = False


@dataclass
class DenonSubwoofer:
    """Subwoofer level entry."""

    id: str
    name: str
    power: bool
    db: float
    speaker_index: str = "30"


class DenonHttpClient:
    """HTTPS client for Denon AJAX endpoints."""

    def __init__(self, host: str, session: aiohttp.ClientSession) -> None:
        self._host = host
        self._session = session
        self._ssl = ssl.create_default_context()
        self._ssl.check_hostname = False
        self._ssl.verify_mode = ssl.CERT_NONE

    async def get(self, path_and_query: str) -> str:
        url = f"https://{self._host}:{DEFAULT_PORT_HTTP}{path_and_query}"
        try:
            async with self._session.get(
                url,
                ssl=self._ssl,
                timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT),
            ) as response:
                body = await response.text()
                _LOGGER.debug("Denon GET %s -> %s", url, response.status)
                return body
        except TimeoutError as err:
            raise TimeoutError(f"Denon GET timeout: {url}") from err
        except aiohttp.ClientError as err:
            _LOGGER.error("Denon GET failed %s: %s", url, err)
            raise

    async def is_receiver(self) -> bool:
        try:
            xml = await self.get("/ajax/globals/get_config?type=7")
            return bool(xml and "SourceList" in xml)
        except (TimeoutError, aiohttp.ClientError, OSError):
            return False

    def _set_config_path(
        self, section: str, xml_body: str, config_type: int = 7
    ) -> str:
        """Denon-Web-UI: GET …/ajax/{section}/set_config?type=…&data=…&_=timestamp"""
        encoded = quote(xml_body, safe="")
        cache_bust = int(time.time() * 1000)
        return (
            f"/ajax/{section}/set_config?type={config_type}"
            f"&data={encoded}&_={cache_bust}"
        )

    def _audio_set_config_path(self, xml_body: str, config_type: int = 7) -> str:
        return self._set_config_path("audio", xml_body, config_type)

    def _speakers_set_config_path(self, xml_body: str, config_type: int = 7) -> str:
        return self._set_config_path("speakers", xml_body, config_type)

    async def set_volume_start(self, volume_start: int) -> None:
        data = f"<PowerOnLevel>{int(volume_start)}</PowerOnLevel>"
        await self.get(self._audio_set_config_path(data))

    async def set_volume_max(self, volume_max: int) -> None:
        data = f"<Limit>{int(volume_max)}</Limit>"
        await self.get(self._audio_set_config_path(data))

    async def set_zone_power(self, zone_tag: str, power: bool) -> None:
        data = f"<{zone_tag}><Power>{1 if power else 0}</Power></{zone_tag}>"
        path = f"/ajax/globals/set_config?type=4&data={quote(data)}"
        await self.get(path)

    async def set_source(self, source_index: str, zone_index: str = "1") -> None:
        data = f'<Source zone="{zone_index}" index="{source_index}"></Source>'
        path = f"/ajax/globals/set_config?type=7&data={quote(data)}"
        await self.get(path)

    async def get_subwoofer_power(self) -> bool:
        xml = await self.get("/ajax/speakers/get_config?type=7")
        return _parse_subwoofer_mode(xml)

    async def set_subwoofer_power(self, power: bool) -> None:
        # SubwooferMode: 1 = aus, 2 = an (Denon-Web-UI)
        mode = 2 if power else 1
        data = f"<SubwooferMode>{mode}</SubwooferMode>"
        await self.get(self._speakers_set_config_path(data))

    async def set_subwoofer_level(self, speaker_index: str, level_db: float) -> None:
        """dB -12…+12 → XML-Wert -120…+120 (Zehntel-dB)."""
        raw = int(round(float(level_db) * 10))
        data = f'<List><Speaker index="{speaker_index}">{raw}</Speaker></List>'
        await self.get(self._speakers_set_config_path(data, config_type=5))

    async def get_volume_config(self) -> tuple[int, int]:
        xml = await self.get("/ajax/audio/get_config?type=7")
        limit = _parse_tag_value(xml, "Limit")
        power_on = _parse_tag_value(xml, "PowerOnLevel")
        vol_max = int(limit) if limit.isdigit() else 0
        vol_start = int(power_on) if power_on.isdigit() else 0
        return vol_max, vol_start

    async def get_sources(self, selected_index: str | None) -> list[DenonSource]:
        xml = await self.get("/ajax/globals/get_config?type=7")
        detected = _parse_current_source_index(xml)
        effective = selected_index or detected
        return _parse_sources(xml, effective)

    async def get_zones(self) -> list[DenonZone]:
        power_xml, rename_xml = await self._gather(
            self.get("/ajax/globals/get_config?type=4"),
            self.get("/ajax/globals/get_config?type=6"),
        )
        power_map = _parse_zone_power(power_xml)
        rename_map = _parse_zone_rename(rename_xml)
        tags = set(power_map) | set(rename_map)
        return [
            DenonZone(
                tag=tag,
                display_name=rename_map.get(tag, tag),
                power=power_map.get(tag, False),
            )
            for tag in sorted(tags)
        ]

    async def get_subwoofers(
        self,
        subwoofer_speaker_indices: frozenset[str] | None = None,
    ) -> list[DenonSubwoofer]:
        allowed = subwoofer_speaker_indices or DEFAULT_SUBWOOFER_SPEAKER_INDICES
        mode_xml, levels_xml = await self._gather(
            self.get("/ajax/speakers/get_config?type=7"),
            self.get("/ajax/speakers/get_config?type=5"),
        )
        global_power = _parse_subwoofer_mode(mode_xml)
        speaker_levels = _parse_speaker_list_levels(levels_xml)
        result: list[DenonSubwoofer] = []

        audio_level_map: dict[int, float] = {}
        for spk_index in sorted(
            allowed,
            key=lambda value: int(value) if str(value).isdigit() else 0,
        ):
            db = speaker_levels.get(spk_index)
            if db is None:
                if not audio_level_map:
                    level_xml = await self.get("/ajax/audio/get_config?type=3")
                    audio_level_map = _parse_subwoofer_levels(level_xml)
                if audio_level_map:
                    db = next(iter(audio_level_map.values()))
            if db is None:
                continue
            result.append(
                DenonSubwoofer(
                    id=str(spk_index),
                    name="Subwoofer",
                    power=global_power,
                    db=db,
                    speaker_index=str(spk_index),
                )
            )

        if not result and _parse_tag_value(mode_xml, "SubwooferMode"):
            for spk_index in sorted(
                allowed,
                key=lambda value: int(value) if str(value).isdigit() else 0,
            ):
                result.append(
                    DenonSubwoofer(
                        id=str(spk_index),
                        name="Subwoofer",
                        power=global_power,
                        db=0.0,
                        speaker_index=str(spk_index),
                    )
                )
        return result

    @staticmethod
    async def _gather(*coros: Any) -> tuple[Any, ...]:
        import asyncio

        return tuple(await asyncio.gather(*coros))


def map_zone_tag(zone_name: str) -> str:
    normalized = zone_name.lower().strip()
    if normalized in ("zone2", "zone 2"):
        return "Zone2"
    if normalized in ("zone3", "zone 3"):
        return "Zone3"
    return "MainZone"


def resolve_subwoofer_tag(name: str, subwoofers: list[DenonSubwoofer]) -> str:
    if not subwoofers:
        return "SubwooferLevel1"
    for i, sw in enumerate(subwoofers):
        if sw.name.lower() == name.lower():
            return "SubwooferLevel1" if i == 0 else "SubwooferLevel2"
    return "SubwooferLevel1"


def _parse_tag_value(xml: str, tag: str) -> str:
    match = re.search(
        rf"<{tag}\b[^>]*>(.*?)</{tag}>",
        xml,
        re.IGNORECASE | re.DOTALL,
    )
    return (match.group(1) if match else "").strip()


def _parse_subwoofer_levels(xml: str) -> dict[int, float]:
    result: dict[int, float] = {}
    for idx in (1, 2):
        value = _parse_tag_value(xml, f"SubwooferLevel{idx}")
        if value:
            try:
                result[idx] = float(value.strip())
            except ValueError:
                pass
    return result


def _parse_subwoofer_power_flag(xml: str) -> bool:
    return _parse_tag_value(xml, "Subwoofer") == "1"


def _parse_subwoofer_mode(xml: str) -> bool:
    """SubwooferMode 2 = an, 1 = aus."""
    return _parse_tag_value(xml, "SubwooferMode") == "2"


def _parse_speaker_list_levels(xml: str) -> dict[str, float]:
    """Speaker index → dB aus speakers/get_config?type=5."""
    result: dict[str, float] = {}
    for match in re.finditer(
        r'<Speaker[^>]*index="([^"]+)"[^>]*>(-?\d+)</Speaker>',
        xml,
        re.IGNORECASE,
    ):
        spk_index, raw = match.group(1), match.group(2)
        try:
            result[spk_index] = int(raw) / 10.0
        except ValueError:
            continue
    return result


def _parse_zone_power(xml: str) -> dict[str, bool]:
    result: dict[str, bool] = {}
    list_match = re.search(
        r"<listGlobals>([\s\S]*?)</listGlobals>", xml, re.IGNORECASE
    )
    if not list_match:
        return result
    zone_block = list_match.group(1)
    for match in re.finditer(r"<([A-Za-z0-9]+)>([\s\S]*?)</\1>", zone_block):
        tag, block = match.group(1), match.group(2)
        power = _parse_tag_value(block, "Power")
        if power:
            result[tag] = power == "1"
    return result


def _parse_zone_rename(xml: str) -> dict[str, str]:
    result: dict[str, str] = {}
    root_match = re.search(r"<ZoneRename>([\s\S]*?)</ZoneRename>", xml, re.IGNORECASE)
    if not root_match:
        return result
    for match in re.finditer(r"<([A-Za-z0-9]+)>([\s\S]*?)</\1>", root_match.group(1)):
        tag, value = match.group(1), match.group(2).strip()
        if value:
            result[tag] = value
    return result


def _parse_current_source_index(xml: str) -> str | None:
    source_list = re.search(r"<SourceList>([\s\S]*?)</SourceList>", xml, re.IGNORECASE)
    if not source_list:
        return None
    zone_open = re.search(r"<Zone([^>]*)>", source_list.group(1), re.IGNORECASE)
    if zone_open:
        attrs = zone_open.group(1)
        for pattern in (
            r'current="([^"]+)"',
            r'selected="([^"]+)"',
            r'sourceindex="([^"]+)"',
            r'index="([^"]+)"',
        ):
            match = re.search(pattern, attrs, re.IGNORECASE)
            if match and match.group(1) not in ("0", ""):
                return match.group(1)
    return None


def _parse_sources(xml: str, selected_index: str | None) -> list[DenonSource]:
    result: list[DenonSource] = []
    source_list = re.search(r"<SourceList>([\s\S]*?)</SourceList>", xml, re.IGNORECASE)
    if not source_list:
        return result
    zone_match = re.search(
        r"<Zone[^>]*>([\s\S]*?)</Zone>", source_list.group(1), re.IGNORECASE
    )
    if not zone_match:
        return result
    xml_selected: str | None = None
    for match in re.finditer(
        r'<Source([^>]*)index="([^"]+)"([^>]*)>([\s\S]*?)</Source>',
        zone_match.group(1),
        re.IGNORECASE,
    ):
        attrs_before, index, attrs_after, block = match.groups()
        attrs = f"{attrs_before}{attrs_after}"
        name = _parse_tag_value(block, "Name") or index
        if re.search(r'(?:selected|current)="1"', attrs, re.IGNORECASE):
            xml_selected = index
        result.append(DenonSource(index=index, name=name, selected=False))
    effective = xml_selected or selected_index
    if effective:
        for source in result:
            source.selected = source.index == effective
    return result
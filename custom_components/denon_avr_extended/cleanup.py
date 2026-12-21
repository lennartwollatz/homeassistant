"""Remove obsolete entities from the entity registry."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DEFAULT_SUBWOOFER_SPEAKER_INDICES


async def async_remove_stale_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Drop entities that are no longer provided by this integration."""
    registry = er.async_get(hass)
    entry_id = entry.entry_id
    sub_level_prefix = f"{entry_id}_sub_level_"
    sub_db_prefix = f"{entry_id}_sub_db_"

    for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        unique_id = entity_entry.unique_id or ""

        if unique_id.endswith("_main_volume") or unique_id.endswith("_media"):
            registry.async_remove(entity_entry.entity_id)
            continue

        if unique_id in {
            f"{entry_id}_subwoofer_count",
            f"{entry_id}_zone_count",
        }:
            registry.async_remove(entity_entry.entity_id)
            continue

        if unique_id.startswith(sub_level_prefix):
            speaker_id = unique_id[len(sub_level_prefix) :]
            if speaker_id not in DEFAULT_SUBWOOFER_SPEAKER_INDICES:
                registry.async_remove(entity_entry.entity_id)
            continue

        if unique_id.startswith(sub_db_prefix):
            speaker_id = unique_id[len(sub_db_prefix) :]
            if speaker_id not in DEFAULT_SUBWOOFER_SPEAKER_INDICES:
                registry.async_remove(entity_entry.entity_id)
            continue

        # Alte Benennung: sub_1, sub_2, … (alle Lautsprecher-Kanäle)
        if unique_id.startswith(f"{entry_id}_sub_") and not unique_id.startswith(
            sub_level_prefix
        ):
            registry.async_remove(entity_entry.entity_id)
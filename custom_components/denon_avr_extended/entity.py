"""Shared entity helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

DOMAIN_ICON = "mdi:amplifier"

if TYPE_CHECKING:
    from .coordinator import DenonAvrCoordinator


def coordinator_entry_id(coordinator: DenonAvrCoordinator) -> str:
    return coordinator.entry.entry_id
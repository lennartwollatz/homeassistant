"""Shared entity helpers."""

from .coordinator import DenonAvrCoordinator

DOMAIN_ICON = "mdi:amplifier"


def coordinator_entry_id(coordinator: DenonAvrCoordinator) -> str:
    return coordinator.entry.entry_id
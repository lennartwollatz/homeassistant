"""Dynamically add entities when coordinator data grows (zones, subwoofers)."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DenonAvrCoordinator


class DynamicEntityController:
    """Track which dynamic entities were already added per config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: DenonAvrCoordinator,
        async_add_entities: AddEntitiesCallback,
    ) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.async_add_entities = async_add_entities
        self.known: set[str] = set()
        self._unsub: Callable[[], None] | None = None

    def start(self, factory: Callable[[DenonAvrCoordinator], list[Entity]]) -> None:
        """Register coordinator listener and run an initial sync."""

        @callback
        def _on_update() -> None:
            self._sync(factory)

        self._sync(factory)
        self._unsub = self.coordinator.async_add_listener(_on_update)

    def stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    def _sync(self, factory: Callable[[DenonAvrCoordinator], list[Entity]]) -> None:
        new_entities: list[Entity] = []
        for entity in factory(self.coordinator):
            if entity.unique_id in self.known:
                continue
            self.known.add(entity.unique_id)
            new_entities.append(entity)
        if new_entities:
            self.async_add_entities(new_entities)
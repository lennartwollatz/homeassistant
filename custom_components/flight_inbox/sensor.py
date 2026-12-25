"""Sensor platform for Flight Inbox."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_NAME, DOMAIN
from .coordinator import FlightInboxCoordinator
from .models import FlightView


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: FlightInboxCoordinator = entry.runtime_data
    known_keys: set[str] = set()

    overview = FlightInboxOverviewSensor(coordinator, entry)
    initial_flights = coordinator.data or []
    flight_entities = [
        FlightSensor(coordinator, entry, flight.key) for flight in initial_flights
    ]
    known_keys.update(flight.key for flight in initial_flights)
    async_add_entities([overview, *flight_entities])

    @callback
    def _handle_coordinator_update() -> None:
        flights = coordinator.data or []
        new_entities: list[FlightSensor] = []
        for flight in flights:
            if flight.key in known_keys:
                continue
            known_keys.add(flight.key)
            new_entities.append(FlightSensor(coordinator, entry, flight.key))
        if new_entities:
            async_add_entities(new_entities)

    coordinator.async_add_listener(_handle_coordinator_update)


def _flight_unique_id(entry_id: str, key: str) -> str:
    return f"{entry_id}_flight_{_slug(key)}"


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", value.lower())
    return slug.strip("_")[:48]


class FlightInboxEntity(CoordinatorEntity[FlightInboxCoordinator], SensorEntity):
    """Base entity."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: FlightInboxCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry

    @property
    def device_info(self) -> DeviceInfo:
        name = self._entry.data.get(CONF_NAME) or "Flight Inbox"
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=name,
            manufacturer="Flight Inbox",
            model="IMAP + AeroDataBox",
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class FlightInboxOverviewSensor(FlightInboxEntity):
    """Overview of upcoming flights."""

    _attr_icon = "mdi:airplane"

    def __init__(self, coordinator: FlightInboxCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_overview"
        self._attr_name = "Nächste Flüge"

    @property
    def native_value(self) -> str:
        flights = self.coordinator.data or []
        if not flights:
            return "Keine Flüge"
        next_f = flights[0]
        origin = next_f.live.origin or next_f.origin_iata or "?"
        dest = next_f.live.destination or next_f.destination_iata or "?"
        return f"{next_f.flight_number} {origin}→{dest}"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        flights = self.coordinator.data or []
        return {
            "count": len(flights),
            "flights": [f.as_dict() for f in flights],
        }


class FlightSensor(FlightInboxEntity):
    """Single flight sensor for automations."""

    def __init__(
        self,
        coordinator: FlightInboxCoordinator,
        entry: ConfigEntry,
        flight_key: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._flight_key = flight_key
        self._attr_unique_id = _flight_unique_id(entry.entry_id, flight_key)
        self._attr_icon = "mdi:airplane-takeoff"

    @property
    def name(self) -> str | None:
        flight = self._flight
        if not flight:
            return self._flight_key
        return flight.flight_number

    @property
    def _flight(self) -> FlightView | None:
        for item in self.coordinator.data or []:
            if item.key == self._flight_key:
                return item
        return None

    @property
    def native_value(self) -> str | None:
        flight = self._flight
        if not flight:
            return None
        return flight.live.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        flight = self._flight
        if not flight:
            return {}
        return flight.as_dict()

    @property
    def device_info(self) -> DeviceInfo:
        flight = self._flight
        if not flight:
            return super().device_info
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id, flight.key)},
            name=f"{flight.flight_number} ({flight.departure_date_local})",
            via_device=(DOMAIN, self._entry.entry_id),
            manufacturer="Flight Inbox",
            model=flight.airline_hint or "Flight",
        )
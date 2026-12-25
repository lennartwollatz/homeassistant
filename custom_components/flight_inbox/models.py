"""Data models for Flight Inbox."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class ParsedBooking:
    """Flight booking extracted from an email."""

    flight_number: str
    departure_date_local: date
    origin_iata: str | None = None
    destination_iata: str | None = None
    passengers: tuple[str, ...] = ()
    raw_subject: str = ""
    email_uid: str = ""
    message_id: str = ""
    airline_hint: str | None = None


@dataclass(slots=True)
class StoredBooking:
    """Persisted booking merged from emails."""

    key: str
    flight_number: str
    departure_date_local: str  # ISO date YYYY-MM-DD
    origin_iata: str | None = None
    destination_iata: str | None = None
    passengers: list[str] = field(default_factory=list)
    message_ids: list[str] = field(default_factory=list)
    airline_hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "flight_number": self.flight_number,
            "departure_date_local": self.departure_date_local,
            "origin_iata": self.origin_iata,
            "destination_iata": self.destination_iata,
            "passengers": self.passengers,
            "message_ids": self.message_ids,
            "airline_hint": self.airline_hint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StoredBooking:
        return cls(
            key=str(data["key"]),
            flight_number=str(data["flight_number"]),
            departure_date_local=str(data["departure_date_local"]),
            origin_iata=data.get("origin_iata"),
            destination_iata=data.get("destination_iata"),
            passengers=list(data.get("passengers") or []),
            message_ids=list(data.get("message_ids") or []),
            airline_hint=data.get("airline_hint"),
        )


@dataclass(slots=True)
class FlightLiveState:
    """Live flight status from AeroDataBox."""

    status: str = "unknown"
    airline: str | None = None
    origin: str | None = None
    destination: str | None = None
    origin_name: str | None = None
    destination_name: str | None = None
    dep_scheduled: datetime | None = None
    dep_estimated: datetime | None = None
    arr_scheduled: datetime | None = None
    arr_estimated: datetime | None = None
    dep_delay_min: int | None = None
    arr_delay_min: int | None = None
    dep_terminal: str | None = None
    dep_gate: str | None = None
    arr_terminal: str | None = None
    arr_gate: str | None = None
    progress: int = 0
    in_air: bool = False


@dataclass(slots=True)
class FlightView:
    """Merged booking + live state for entities/UI."""

    key: str
    flight_number: str
    departure_date_local: str
    passengers: list[str] = field(default_factory=list)
    origin_iata: str | None = None
    destination_iata: str | None = None
    airline_hint: str | None = None
    live: FlightLiveState = field(default_factory=FlightLiveState)
    api_error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        live = self.live
        return {
            "key": self.key,
            "flight_number": self.flight_number,
            "departure_date_local": self.departure_date_local,
            "passengers": self.passengers,
            "airline": live.airline or self.airline_hint,
            "origin": live.origin or self.origin_iata,
            "destination": live.destination or self.destination_iata,
            "origin_name": live.origin_name,
            "destination_name": live.destination_name,
            "dep_scheduled": _iso(live.dep_scheduled),
            "dep_estimated": _iso(live.dep_estimated),
            "dep_delay_min": live.dep_delay_min,
            "arr_scheduled": _iso(live.arr_scheduled),
            "arr_estimated": _iso(live.arr_estimated),
            "arr_delay_min": live.arr_delay_min,
            "dep_terminal": live.dep_terminal,
            "dep_gate": live.dep_gate,
            "arr_terminal": live.arr_terminal,
            "arr_gate": live.arr_gate,
            "status": live.status,
            "progress": live.progress,
            "in_air": live.in_air,
            "api_error": self.api_error,
        }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def booking_key(
    flight_number: str,
    departure_date_local: date | str,
    origin_iata: str | None,
) -> str:
    """Unique key for a booking."""
    date_str = (
        departure_date_local.isoformat()
        if isinstance(departure_date_local, date)
        else str(departure_date_local)
    )
    origin = (origin_iata or "").upper()
    return f"{flight_number.upper().replace(' ', '')}_{date_str}_{origin}"
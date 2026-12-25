"""Persistent storage for bookings."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORAGE_KEY, STORAGE_VERSION
from .models import ParsedBooking, StoredBooking, booking_key

_LOGGER = logging.getLogger(__name__)


class FlightInboxStorage:
    """Store processed message IDs and flight bookings."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = Store[dict[str, Any]](
            hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry_id}"
        )
        self._data: dict[str, Any] | None = None

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if not data:
            self._data = {
                "processed_message_ids": [],
                "last_imap_uid": None,
                "last_imap_uids": {},
                "bookings": {},
            }
            return
        self._data = data
        if "bookings" not in self._data:
            self._data["bookings"] = {}
        if "processed_message_ids" not in self._data:
            self._data["processed_message_ids"] = []
        if "last_imap_uids" not in self._data:
            self._data["last_imap_uids"] = {}

    async def async_save(self) -> None:
        if self._data is not None:
            await self._store.async_save(self._data)

    def last_imap_uid_for_folder(self, folder: str) -> int | None:
        if not self._data:
            return None
        uids: dict[str, Any] = self._data.get("last_imap_uids") or {}
        val = uids.get(folder)
        if val is not None:
            return int(val)
        legacy = self._data.get("last_imap_uid")
        if legacy is not None and folder.upper() == "INBOX":
            return int(legacy)
        return None

    def set_last_imap_uid_for_folder(self, folder: str, uid: int) -> None:
        assert self._data is not None
        uids: dict[str, int] = self._data.setdefault("last_imap_uids", {})
        current = uids.get(folder)
        if current is None or uid > int(current):
            uids[folder] = uid

    def is_message_processed(self, message_id: str) -> bool:
        assert self._data is not None
        if not message_id:
            return False
        return message_id in self._data["processed_message_ids"]

    def mark_message_processed(self, message_id: str) -> None:
        assert self._data is not None
        if not message_id:
            return
        ids: list[str] = self._data["processed_message_ids"]
        if message_id not in ids:
            ids.append(message_id)
            if len(ids) > 2000:
                self._data["processed_message_ids"] = ids[-1500:]

    def list_bookings(self) -> list[StoredBooking]:
        assert self._data is not None
        raw = self._data.get("bookings") or {}
        return [StoredBooking.from_dict(v) for v in raw.values()]

    def upsert_parsed(self, parsed: ParsedBooking) -> StoredBooking:
        assert self._data is not None
        key = booking_key(
            parsed.flight_number,
            parsed.departure_date_local,
            parsed.origin_iata,
        )
        bookings: dict[str, Any] = self._data["bookings"]
        if key in bookings:
            stored = StoredBooking.from_dict(bookings[key])
        else:
            stored = StoredBooking(
                key=key,
                flight_number=parsed.flight_number.upper().replace(" ", ""),
                departure_date_local=parsed.departure_date_local.isoformat(),
                origin_iata=parsed.origin_iata,
                destination_iata=parsed.destination_iata,
                airline_hint=parsed.airline_hint,
            )
        if parsed.origin_iata and not stored.origin_iata:
            stored.origin_iata = parsed.origin_iata
        if parsed.destination_iata and not stored.destination_iata:
            stored.destination_iata = parsed.destination_iata
        if parsed.airline_hint and not stored.airline_hint:
            stored.airline_hint = parsed.airline_hint
        for name in parsed.passengers:
            if name not in stored.passengers:
                stored.passengers.append(name)
        if parsed.message_id and parsed.message_id not in stored.message_ids:
            stored.message_ids.append(parsed.message_id)
        bookings[key] = stored.to_dict()
        return stored
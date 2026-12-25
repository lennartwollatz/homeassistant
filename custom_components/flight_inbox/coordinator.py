"""Coordinator: mailbox scan + flight status."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    ACTIVE_HOURS_BEFORE_DEP,
    CONF_EXTRA_SENDER_DOMAINS,
    CONF_IMAP_HOST,
    CONF_IMAP_PASSWORD,
    CONF_IMAP_PORT,
    CONF_IMAP_SSL,
    CONF_IMAP_USERNAME,
    CONF_LANDED_VISIBLE_HOURS,
    mail_folders_from_entry_data,
    CONF_MAIL_SCAN_DAYS,
    CONF_MAIL_SCAN_INTERVAL,
    CONF_RAPIDAPI_KEY,
    DOMAIN,
    SCAN_INTERVAL_ACTIVE,
    SCAN_INTERVAL_IDLE,
)
from .email_parser import parse_flight_email
from .flight_status import AeroDataBoxClient, AeroDataBoxError
from .imap_reader import async_fetch_messages
from .models import FlightLiveState, FlightView, StoredBooking
from .storage import FlightInboxStorage

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class FlightInboxCoordinator(DataUpdateCoordinator[list[FlightView]]):
    """Merge email bookings with live AeroDataBox data."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            logger=_LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=SCAN_INTERVAL_IDLE),
        )
        self.entry = entry
        self.storage = FlightInboxStorage(hass, entry.entry_id)
        self._api = AeroDataBoxClient(
            async_get_clientsession(hass), entry.data[CONF_RAPIDAPI_KEY]
        )
        self._last_mail_scan: datetime | None = None
        self._live_cache: dict[str, FlightLiveState] = {}

    async def async_setup(self) -> None:
        await self.storage.async_load()

    async def _async_update_data(self) -> list[FlightView]:
        await self._maybe_scan_mailbox()
        bookings = self._filter_bookings(self.storage.list_bookings())
        views: list[FlightView] = []

        needs_fast_poll = False
        now = dt_util.now()

        for booking in bookings:
            dep_date = date.fromisoformat(booking.departure_date_local)
            live, err = await self._fetch_live(booking, dep_date)
            if live:
                self._live_cache[booking.key] = live
                if _needs_active_poll(live, now):
                    needs_fast_poll = True
            elif booking.key in self._live_cache:
                live = self._live_cache[booking.key]
            else:
                live = FlightLiveState()

            view = FlightView(
                key=booking.key,
                flight_number=booking.flight_number,
                departure_date_local=booking.departure_date_local,
                passengers=list(booking.passengers),
                origin_iata=booking.origin_iata,
                destination_iata=booking.destination_iata,
                airline_hint=booking.airline_hint,
                live=live,
                api_error=err,
            )
            views.append(view)

            if live.dep_scheduled:
                hours_until = (live.dep_scheduled - now).total_seconds() / 3600
                if 0 < hours_until < ACTIVE_HOURS_BEFORE_DEP:
                    needs_fast_poll = True

        views.sort(key=lambda v: _sort_key(v, now))
        self._adjust_update_interval(needs_fast_poll)
        return views

    async def async_force_mail_scan(self) -> None:
        """Service: scan mailbox immediately."""
        self._last_mail_scan = None
        await self._maybe_scan_mailbox(force=True)
        await self.storage.async_save()
        await self.async_request_refresh()

    async def async_refresh_flights(self) -> None:
        """Service: refresh API data only."""
        await self.async_request_refresh()

    async def _maybe_scan_mailbox(self, *, force: bool = False) -> None:
        interval_min = int(
            self.entry.data.get(CONF_MAIL_SCAN_INTERVAL, 15)
        )
        now = dt_util.utcnow()
        if not force and self._last_mail_scan:
            if now - self._last_mail_scan < timedelta(minutes=interval_min):
                return

        since_days = int(self.entry.data.get(CONF_MAIL_SCAN_DAYS, 14))
        extra = self.entry.data.get(CONF_EXTRA_SENDER_DOMAINS) or []

        folders = mail_folders_from_entry_data(self.entry.data)
        try:
            for folder in folders:
                messages = await async_fetch_messages(
                    self.hass,
                    host=self.entry.data[CONF_IMAP_HOST],
                    port=int(self.entry.data[CONF_IMAP_PORT]),
                    use_ssl=bool(self.entry.data[CONF_IMAP_SSL]),
                    username=self.entry.data[CONF_IMAP_USERNAME],
                    password=self.entry.data[CONF_IMAP_PASSWORD],
                    folder=folder,
                    since_days=since_days,
                    min_uid=self.storage.last_imap_uid_for_folder(folder),
                )
                for msg in messages:
                    self.storage.set_last_imap_uid_for_folder(folder, msg.uid)
                    if self.storage.is_message_processed(msg.message_id):
                        continue
                    if not msg.message_id:
                        continue
                    parsed_list = parse_flight_email(msg, extra)
                    if parsed_list:
                        for parsed in parsed_list:
                            self.storage.upsert_parsed(parsed)
                    self.storage.mark_message_processed(msg.message_id)
        except OSError as err:
            raise UpdateFailed(f"IMAP: {err}") from err

        self._last_mail_scan = now
        await self.storage.async_save()

    def _filter_bookings(self, bookings: list[StoredBooking]) -> list[StoredBooking]:
        today = dt_util.now().date()
        min_date = today - timedelta(days=1)
        landed_hours = int(
            self.entry.data.get(CONF_LANDED_VISIBLE_HOURS, 24)
        )
        out: list[StoredBooking] = []
        for b in bookings:
            try:
                dep = date.fromisoformat(b.departure_date_local)
            except ValueError:
                continue
            if dep < min_date:
                continue
            live = self._live_cache.get(b.key)
            if live and live.status == "landed" and live.arr_estimated:
                if dt_util.now() - live.arr_estimated > timedelta(hours=landed_hours):
                    continue
            out.append(b)
        return out

    async def _fetch_live(
        self, booking: StoredBooking, dep_date: date
    ) -> tuple[FlightLiveState | None, str | None]:
        cached = self._live_cache.get(booking.key)
        with_location = bool(cached and cached.in_air)
        try:
            live = await self._api.async_get_flight_status(
                booking.flight_number,
                dep_date,
                with_location=with_location,
            )
        except AeroDataBoxError as err:
            if err.code == "not_found":
                return None, "not_found"
            return None, str(err)
        except OSError as err:
            return None, str(err)
        return live, None

    def _adjust_update_interval(self, fast: bool) -> None:
        interval = SCAN_INTERVAL_ACTIVE if fast else SCAN_INTERVAL_IDLE
        if self.update_interval.total_seconds() != interval:
            self.update_interval = timedelta(seconds=interval)


def _needs_active_poll(live: FlightLiveState, now: datetime) -> bool:
    if live.in_air or live.status in ("boarding", "departed", "en_route"):
        return True
    if live.dep_scheduled:
        delta = (live.dep_scheduled - now).total_seconds() / 3600
        return 0 < delta < ACTIVE_HOURS_BEFORE_DEP
    return False


def _sort_key(view: FlightView, now: datetime) -> tuple[int, datetime]:
    live = view.live
    dep = live.dep_estimated or live.dep_scheduled
    if dep is None:
        return (2, now + timedelta(days=365))
    if live.status == "landed":
        return (1, dep)
    return (0, dep)
"""Parse airline confirmation emails."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import TYPE_CHECKING

from dateutil import parser as date_parser

from .imap_reader import MailMessage
from .models import ParsedBooking

if TYPE_CHECKING:
    pass

AIRLINE_SENDER_DOMAINS = (
    "lufthansa.com",
    "lh.com",
    "eurowings.com",
    "swiss.com",
    "austrian.com",
    "ryanair.com",
    "easyjet.com",
    "condor.com",
    "turkishairlines.com",
    "britishairways.com",
    "airfrance.com",
    "klm.com",
    "emirates.com",
    "vueling.com",
    "sunexpress.com",
    "flyniki.com",
    "edelweissair.ch",
)

FLIGHT_HINT_KEYWORDS = (
    "buchungsbestätigung",
    "booking confirmation",
    "boarding pass",
    "bordkarte",
    "flugbestätigung",
    "flight confirmation",
    "itinerary",
    "reiseplan",
    "flugnummer",
    "flight number",
    "pnr",
    "buchungscode",
    "booking reference",
    "e-ticket",
    "eticket",
)

FLIGHT_NUMBER_RE = re.compile(
    r"\b([A-Z]{2,3})\s*(\d{1,4})\b",
    re.IGNORECASE,
)

ROUTE_IATA_RE = re.compile(
    r"\b([A-Z]{3})\s*(?:-|–|—>|→|to|nach)\s*([A-Z]{3})\b",
    re.IGNORECASE,
)

DATE_DMY_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
DATE_YMD_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

PASSENGER_PATTERNS = (
  re.compile(
      r"(?:Passenger|Passengers|Reisende\(?r\)?|Reisender)\s*[:\s]+([A-ZÀ-Ö][\wà-öü\-]+(?:\s+[A-ZÀ-Ö][\wà-öü\-]+)+)",
      re.IGNORECASE | re.MULTILINE,
  ),
  re.compile(
      r"Dear\s+([A-ZÀ-Ö][\wà-öü\-]+(?:\s+[A-ZÀ-Ö][\wà-öü\-]+)?)",
      re.IGNORECASE,
  ),
  re.compile(
      r"Hallo\s+([A-ZÀ-Ö][\wà-öü\-]+(?:\s+[A-ZÀ-Ö][\wà-öü\-]+)?)",
      re.IGNORECASE,
  ),
)

FALSE_POSITIVE_FLIGHT_PREFIX = frozenset(
    {"PN", "REF", "VAT", "FAQ", "COM", "MSG", "UID"}
)


def is_airline_flight_email(
    msg: MailMessage,
    extra_domains: list[str] | None = None,
) -> bool:
    """Heuristic: airline sender or flight keywords in subject/body."""
    sender_lower = msg.sender.lower()
    domains = list(AIRLINE_SENDER_DOMAINS)
    if extra_domains:
        domains.extend(d.lower().strip() for d in extra_domains if d.strip())

    if any(d in sender_lower for d in domains):
        return _has_flight_number(msg.subject + "\n" + msg.body_text)

    combined = f"{msg.subject}\n{msg.body_text}".lower()
    if not any(kw in combined for kw in FLIGHT_HINT_KEYWORDS):
        return False
    return _has_flight_number(msg.subject + "\n" + msg.body_text)


def _has_flight_number(text: str) -> bool:
    for match in FLIGHT_NUMBER_RE.finditer(text):
        prefix = match.group(1).upper()
        if prefix in FALSE_POSITIVE_FLIGHT_PREFIX:
            continue
        return True
    return False


def parse_flight_email(
    msg: MailMessage,
    extra_domains: list[str] | None = None,
) -> list[ParsedBooking]:
    """Extract zero or more bookings from a single email."""
    if not is_airline_flight_email(msg, extra_domains):
        return []

    text = f"{msg.subject}\n{msg.body_text}"
    flight_numbers = _extract_flight_numbers(text)
    if not flight_numbers:
        return []

    route = _extract_route(text)
    departure_date = _extract_departure_date(text, msg.date)
    passengers = _extract_passengers(text)
    airline_hint = _airline_from_sender(msg.sender)

    results: list[ParsedBooking] = []
    for fn in flight_numbers:
        results.append(
            ParsedBooking(
                flight_number=fn,
                departure_date_local=departure_date,
                origin_iata=route[0] if route else None,
                destination_iata=route[1] if route else None,
                passengers=tuple(passengers),
                raw_subject=msg.subject,
                email_uid=str(msg.uid),
                message_id=msg.message_id,
                airline_hint=airline_hint,
            )
        )
    return results


def _normalize_flight_number(prefix: str, number: str) -> str:
    return f"{prefix.upper()}{number}"


def _extract_flight_numbers(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for match in FLIGHT_NUMBER_RE.finditer(text):
        prefix = match.group(1).upper()
        if prefix in FALSE_POSITIVE_FLIGHT_PREFIX:
            continue
        num = _normalize_flight_number(prefix, match.group(2))
        if num not in seen:
            seen.add(num)
            out.append(num)
    return out[:8]


def _extract_route(text: str) -> tuple[str, str] | None:
    match = ROUTE_IATA_RE.search(text)
    if not match:
        return None
    return match.group(1).upper(), match.group(2).upper()


def _extract_departure_date(text: str, email_date: datetime | None) -> date:
    for pattern in (DATE_DMY_RE, DATE_YMD_RE):
        for match in pattern.finditer(text):
            try:
                if pattern is DATE_DMY_RE:
                    d = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
                else:
                    d = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
                if d.year >= 2000:
                    return d
            except ValueError:
                continue

    en_dates = re.findall(
        r"\b(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b",
        text,
    )
    for token in en_dates:
        try:
            parsed = date_parser.parse(token, dayfirst=True)
            return parsed.date()
        except (ValueError, OverflowError):
            continue

    if email_date:
        return email_date.date()
    return date.today()


def _extract_passengers(text: str) -> list[str]:
    names: list[str] = []
    for pattern in PASSENGER_PATTERNS:
        for match in pattern.finditer(text):
            name = " ".join(match.group(1).split())
            if name and name not in names and len(name) < 80:
                names.append(name)
    return names[:6]


def _airline_from_sender(sender: str) -> str | None:
    sender_lower = sender.lower()
    mapping = (
        ("lufthansa", "Lufthansa"),
        ("eurowings", "Eurowings"),
        ("swiss", "SWISS"),
        ("austrian", "Austrian"),
        ("ryanair", "Ryanair"),
        ("easyjet", "easyJet"),
        ("condor", "Condor"),
        ("turkish", "Turkish Airlines"),
        ("britishairways", "British Airways"),
        ("airfrance", "Air France"),
        ("klm", "KLM"),
        ("emirates", "Emirates"),
    )
    for key, label in mapping:
        if key in sender_lower:
            return label
    return None
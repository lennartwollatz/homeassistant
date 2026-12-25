"""IMAP mailbox reader (sync imaplib in executor)."""

from __future__ import annotations

import email
import imaplib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.header import decode_header
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class MailMessage:
    """Fetched email for parsing."""

    uid: int
    message_id: str
    subject: str
    sender: str
    date: datetime | None
    body_text: str


def _decode_header_value(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    chunks: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            chunks.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            chunks.append(chunk)
    return "".join(chunks)


def _extract_body(msg: email.message.Message) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition", ""))
            if "attachment" in disp:
                continue
            try:
                payload = part.get_payload(decode=True)
            except (TypeError, ValueError):
                continue
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            text = payload.decode(charset, errors="replace")
            if ctype == "text/plain":
                plain_parts.append(text)
            elif ctype == "text/html":
                html_parts.append(text)
    else:
        try:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                text = payload.decode(charset, errors="replace")
                if msg.get_content_type() == "text/html":
                    html_parts.append(text)
                else:
                    plain_parts.append(text)
        except (TypeError, ValueError):
            pass

    if plain_parts:
        return "\n".join(plain_parts)
    if html_parts:
        return _html_to_text("\n".join(html_parts))
    return ""


def _html_to_text(html: str) -> str:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        return soup.get_text("\n", strip=True)
    except ImportError:
        return html


def _fetch_messages_sync(
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
    folder: str,
    since_days: int,
    min_uid: int | None,
) -> list[MailMessage]:
    messages: list[MailMessage] = []
    if use_ssl:
        client: imaplib.IMAP4 = imaplib.IMAP4_SSL(host, port)
    else:
        client = imaplib.IMAP4(host, port)
        client.starttls()

    try:
        client.login(username, password)
        status, _ = client.select(folder, readonly=True)
        if status != "OK":
            raise OSError(f"IMAP Ordner '{folder}' nicht verfügbar")

        since_date = (datetime.utcnow() - timedelta(days=since_days)).strftime(
            "%d-%b-%Y"
        )
        search_criteria = f'(SINCE "{since_date}")'
        if min_uid is not None:
            search_criteria = f"(UID {min_uid + 1}:*)"

        status, data = client.uid("search", None, search_criteria)
        if status != "OK" or not data or not data[0]:
            return messages

        uids = sorted(int(x) for x in data[0].split())
        for uid in uids:
            status, msg_data = client.uid("fetch", str(uid), "(RFC822)")
            if status != "OK" or not msg_data or not msg_data[0]:
                continue
            raw = msg_data[0][1]
            if not isinstance(raw, (bytes, bytearray)):
                continue
            msg = email.message_from_bytes(raw)
            message_id = (msg.get("Message-ID") or "").strip()
            subject = _decode_header_value(msg.get("Subject"))
            sender = _decode_header_value(msg.get("From"))
            msg_date: datetime | None = None
            try:
                if msg.get("Date"):
                    msg_date = parsedate_to_datetime(msg.get("Date", ""))
            except (TypeError, ValueError):
                msg_date = None
            body = _extract_body(msg)
            messages.append(
                MailMessage(
                    uid=uid,
                    message_id=message_id,
                    subject=subject,
                    sender=sender,
                    date=msg_date,
                    body_text=body,
                )
            )
    finally:
        try:
            client.logout()
        except imaplib.IMAP4.error:
            pass

    return messages


async def async_validate_imap(
    hass: HomeAssistant,
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
    folder: str,
) -> bool:
    """Test IMAP login and folder access."""

    def _test() -> bool:
        if use_ssl:
            client = imaplib.IMAP4_SSL(host, port)
        else:
            client = imaplib.IMAP4(host, port)
            client.starttls()
        try:
            client.login(username, password)
            status, _ = client.select(folder, readonly=True)
            return status == "OK"
        finally:
            try:
                client.logout()
            except imaplib.IMAP4.error:
                pass

    return await hass.async_add_executor_job(_test)


async def async_fetch_messages(
    hass: HomeAssistant,
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
    folder: str,
    since_days: int,
    min_uid: int | None,
) -> list[MailMessage]:
    """Fetch messages since date or after min_uid."""
    return await hass.async_add_executor_job(
        _fetch_messages_sync,
        host=host,
        port=port,
        use_ssl=use_ssl,
        username=username,
        password=password,
        folder=folder,
        since_days=since_days,
        min_uid=min_uid,
    )
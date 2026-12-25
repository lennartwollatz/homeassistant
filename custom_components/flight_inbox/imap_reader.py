"""IMAP mailbox reader (sync imaplib in executor)."""

from __future__ import annotations

import email
import imaplib
import logging
import re
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.header import decode_header
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

_IMAP_TIMEOUT = 30


class ImapConnectionError(Exception):
    """IMAP failure with a config-flow error code."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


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
        from bs4 import BeautifulSoup  # noqa: PLC0415 — optional, wenn HA bs4 mitliefert

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        return soup.get_text("\n", strip=True)
    except ImportError:
        text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
        text = re.sub(r"(?i)<br\s*/?>", "\n", text)
        text = re.sub(r"(?i)</p\s*>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"[ \t]+\n", "\n", text)
        return re.sub(r" +", " ", text).strip()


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
    client = _imap_client(host, port, use_ssl)

    try:
        _imap_login(client, username, password)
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


def _ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def _imap_client(host: str, port: int, use_ssl: bool) -> imaplib.IMAP4:
    try:
        if use_ssl:
            try:
                return imaplib.IMAP4_SSL(
                    host,
                    port,
                    timeout=_IMAP_TIMEOUT,
                    ssl_context=_ssl_context(),
                )
            except TypeError:
                return imaplib.IMAP4_SSL(host, port)
        try:
            client = imaplib.IMAP4(host, port, timeout=_IMAP_TIMEOUT)
        except TypeError:
            client = imaplib.IMAP4(host, port)
        try:
            client.starttls(ssl_context=_ssl_context())
        except TypeError:
            client.starttls()
        return client
    except (OSError, ssl.SSLError) as err:
        _LOGGER.warning("IMAP connect failed (%s:%s ssl=%s): %s", host, port, use_ssl, err)
        raise ImapConnectionError("cannot_connect", str(err)) from err


_MAILBOX_LINE_RE = re.compile(r' "([^"]+)"\s*$')


def _parse_mailbox_list_line(line: bytes | None) -> str | None:
    if not line:
        return None
    try:
        decoded = line.decode("utf-8", errors="replace")
    except (UnicodeDecodeError, AttributeError):
        return None
    if "\\Noselect" in decoded or "\\NoSelect" in decoded:
        return None
    match = _MAILBOX_LINE_RE.search(decoded)
    if match:
        return match.group(1)
    parts = decoded.rsplit(" ", 1)
    if len(parts) == 2:
        return parts[1].strip('"')
    return None


def _imap_login(client: imaplib.IMAP4, username: str, password: str) -> None:
    try:
        client.login(username, password)
    except imaplib.IMAP4.error as err:
        _LOGGER.debug("IMAP login failed: %s", err)
        raise ImapConnectionError("invalid_auth", str(err)) from err


def _list_folders_on_client(client: imaplib.IMAP4) -> list[str]:
    status, mailbox_lines = client.list()
    if status != "OK" or not mailbox_lines:
        return []
    names: list[str] = []
    for line in mailbox_lines:
        if not isinstance(line, (bytes, bytearray)):
            continue
        name = _parse_mailbox_list_line(line)
        if name and name not in names:
            names.append(name)
    return sorted(names, key=lambda x: (x.upper() != "INBOX", x.lower()))


def _login_and_list_folders_sync(
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
) -> list[str]:
    """Connect, log in once, return mailbox names."""
    client = _imap_client(host, port, use_ssl)
    try:
        _imap_login(client, username, password)
        folders = _list_folders_on_client(client)
        if not folders:
            raise ImapConnectionError("no_folders")
        return folders
    finally:
        try:
            client.logout()
        except imaplib.IMAP4.error:
            pass


def _login_only_sync(
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
) -> None:
    """Connect and authenticate only (no folder listing)."""
    client = _imap_client(host, port, use_ssl)
    try:
        _imap_login(client, username, password)
    finally:
        try:
            client.logout()
        except imaplib.IMAP4.error:
            pass


async def async_test_imap_login(
    hass: HomeAssistant,
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
) -> None:
    """Validate credentials; raises ImapConnectionError on failure."""
    try:
        await hass.async_add_executor_job(
            _login_only_sync,
            host=host,
            port=port,
            use_ssl=use_ssl,
            username=username,
            password=password,
        )
    except ImapConnectionError:
        raise
    except Exception as err:
        _LOGGER.exception("Unexpected IMAP login error")
        raise ImapConnectionError("cannot_connect", str(err)) from err


async def async_list_imap_folders(
    hass: HomeAssistant,
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
) -> list[str]:
    """Log in and return selectable IMAP mailbox names."""
    try:
        return await hass.async_add_executor_job(
            _login_and_list_folders_sync,
            host=host,
            port=port,
            use_ssl=use_ssl,
            username=username,
            password=password,
        )
    except ImapConnectionError:
        raise
    except Exception as err:
        _LOGGER.exception("Unexpected IMAP folder list error")
        raise ImapConnectionError("cannot_connect_folders", str(err)) from err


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
        client = _imap_client(host, port, use_ssl)
        try:
            client.login(username, password)
            status, _ = client.select(folder, readonly=True)
            return status == "OK"
        except imaplib.IMAP4.error:
            return False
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
"""Constants for Flight Inbox."""

from __future__ import annotations

DOMAIN = "flight_inbox"

CONF_IMAP_HOST = "imap_host"
CONF_IMAP_PORT = "imap_port"
CONF_IMAP_SSL = "imap_ssl"
CONF_IMAP_USERNAME = "imap_username"
CONF_IMAP_PASSWORD = "imap_password"
CONF_MAIL_FOLDER = "mail_folder"
CONF_MAIL_FOLDERS = "mail_folders"
CONF_MAIL_SCAN_DAYS = "mail_scan_days"
CONF_MAIL_SCAN_INTERVAL = "mail_scan_interval_min"
CONF_RAPIDAPI_KEY = "rapidapi_key"
CONF_EXTRA_SENDER_DOMAINS = "extra_sender_domains"
CONF_PARSER_LANGUAGE = "parser_language"
CONF_LANDED_VISIBLE_HOURS = "landed_visible_hours"
CONF_NAME = "name"

DEFAULT_MAIL_FOLDER = "INBOX"
DEFAULT_MAIL_SCAN_DAYS = 14
DEFAULT_MAIL_SCAN_INTERVAL_MIN = 15
DEFAULT_IMAP_PORT_SSL = 993
DEFAULT_IMAP_PORT_PLAIN = 143
DEFAULT_LANDED_VISIBLE_HOURS = 24
DEFAULT_NAME = "Flight Inbox"

SCAN_INTERVAL_IDLE = 900  # 15 min
SCAN_INTERVAL_ACTIVE = 180  # 3 min
ACTIVE_HOURS_BEFORE_DEP = 6

RAPIDAPI_HOST = "aerodatabox.p.rapidapi.com"
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.bookings"

CARD_URL_PATH = "/flight_inbox/flight-inbox-card.js"

CONFIG_ENTRY_VERSION = 2


def mail_folders_from_entry_data(data: dict[str, object]) -> list[str]:
    """Return configured mailbox folders (with legacy single-folder support)."""
    folders = data.get(CONF_MAIL_FOLDERS)
    if isinstance(folders, list) and folders:
        return [str(f) for f in folders]
    legacy = data.get(CONF_MAIL_FOLDER)
    if legacy:
        return [str(legacy)]
    return [DEFAULT_MAIL_FOLDER]
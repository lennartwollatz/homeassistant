"""Constants for Smarthome Calendar integration."""

DOMAIN = "smarthome_calendar"

CONF_SOURCE = "source"
CONF_BASE_URL = "base_url"
CONF_API_TOKEN = "api_token"
CONF_CALENDAR_ID = "calendar_id"
CONF_ICAL_URL = "ical_url"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SERVER = "server"

SOURCE_SMARTHOME = "smarthome"
SOURCE_ICAL = "ical"
SOURCE_APPLE_CALDAV = "apple_caldav"

DEFAULT_NAME = "Kalender"
DEFAULT_APPLE_CALDAV_SERVER = "https://caldav.icloud.com"

SCAN_INTERVAL = 300

SMARTHOME_CALENDARS_PATH = "/modules/calendar/calendars"
SMARTHOME_EVENTS_PATH = "/modules/calendar/events"
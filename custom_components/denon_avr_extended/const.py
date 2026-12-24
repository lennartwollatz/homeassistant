"""Constants for Denon AVR Extended."""

DOMAIN = "denon_avr_extended"

CONF_HOST = "host"
CONF_PID = "pid"

DEFAULT_NAME = "Denon AVR"
DEFAULT_PORT_HEOS = 1255
DEFAULT_PORT_HTTP = 10443
DEFAULT_PORT_AVR_HTTP = 8080
DEFAULT_PORT_AVR_HTTP_ALT = 80

HEOS_CONNECT_TIMEOUT = 10
HEOS_COMMAND_TIMEOUT = 10
HTTP_TIMEOUT = 15

SCAN_INTERVAL = 30

ATTR_ZONE_TAG = "zone_tag"
ATTR_SOURCE_INDEX = "source_index"

# Speaker-Index in speakers/get_config?type=5 (Subwoofer = index 30).
DEFAULT_SUBWOOFER_SPEAKER_INDICES: frozenset[str] = frozenset({"30"})
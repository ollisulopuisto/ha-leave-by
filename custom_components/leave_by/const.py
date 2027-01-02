"""Constants for the Leave-by integration."""

from __future__ import annotations

DOMAIN = "leave_by"

# Config entry data / options keys
CONF_API_KEY = "api_key"
CONF_CALENDARS = "calendars"
CONF_PERSON = "person"
CONF_REQUIRE_HOME = "require_home"
CONF_NOTIFY_SERVICE = "notify_service"
CONF_PHONE_LEAD_MIN = "phone_lead_min"
CONF_PHONE_LEAD_ENTITY = "phone_lead_entity"
CONF_SPEECH_ACTION = "speech_action"
CONF_SPEECH_LEAD_MIN = "speech_lead_min"
CONF_SPEECH_LEAD_ENTITY = "speech_lead_entity"
CONF_BUFFER_MIN = "buffer_min"
CONF_BUFFER_ENTITY = "buffer_entity"
CONF_BIKE_FACTOR = "bike_factor"
CONF_BIKE_FACTOR_ENTITY = "bike_factor_entity"
CONF_HORIZON_MIN = "horizon_min"
CONF_HORIZON_ENTITY = "horizon_entity"
CONF_ROUTER = "router"
CONF_LANGUAGE = "language"
CONF_IGNORE_LOCATIONS = "ignore_locations"
CONF_IGNORE_ENTITY = "ignore_entity"
CONF_EXCLUDE_KEYWORDS = "exclude_keywords"
CONF_EXCLUDE_EXACT = "exclude_exact"
CONF_ALWAYS_BIKE_KEYWORDS = "always_bike_keywords"
CONF_ALWAYS_BIKE_ENTITY = "always_bike_entity"
CONF_NEVER_BIKE_KEYWORDS = "never_bike_keywords"
CONF_NEVER_BIKE_ENTITY = "never_bike_entity"
CONF_TAG_BIKE = "tag_bike"
CONF_TAG_TRANSIT = "tag_transit"

# Defaults
DEFAULT_NAME = "Leave-by"
DEFAULT_ROUTER = "hsl"
DEFAULT_LANGUAGE = "en"
DEFAULT_REQUIRE_HOME = True
DEFAULT_PHONE_LEAD_MIN = 15
DEFAULT_SPEECH_LEAD_MIN = 15
DEFAULT_BIKE_FACTOR = 1.0
DEFAULT_BUFFER_MIN = 10
DEFAULT_HORIZON_MIN = 120
DEFAULT_IGNORE_LOCATIONS = "zoom, teams, meet.google, skype, online, remote"
DEFAULT_TAG_BIKE = "#bike"
DEFAULT_TAG_TRANSIT = "#transit"

# Options
ROUTER_OPTIONS = ["hsl", "waltti", "finland"]
LANGUAGE_OPTIONS = ["en", "fi"]
PREFER_OPTIONS = ["auto", "bike", "transit"]

# Digitransit API endpoints
DIGITRANSIT_DEVELOPER_URL = "https://digitransit.fi/en/developers/"
DIGITRANSIT_GEOCODE_URL = "https://api.digitransit.fi/geocoding/v1/search"
DIGITRANSIT_ROUTE_URL_TEMPLATE = "https://api.digitransit.fi/routing/v2/{router}/gtfs/v1"

# Memory storage
STORAGE_VERSION = 1
MEMORY_RETENTION_HOURS = 24

# A sequence can fail after part of it was already heard, so do not repeat it until the event.
MAX_SPEECH_ATTEMPTS = 3

# Service constants
SERVICE_TRAVEL_TIME = "travel_time"
SERVICE_TEST_NOTIFICATION = "test_notification"
SERVICE_CHECK_NOW = "check_now"
ATTR_ADDRESS = "address"
ATTR_ARRIVAL = "arrival"
ATTR_PREFER = "prefer"
ATTR_ROUTER = "router"
ATTR_ENTRY_ID = "entry_id"
ATTR_CHANNEL = "channel"
ATTR_DRY_RUN = "dry_run"
TEST_CHANNEL_OPTIONS = ["all", "phone", "speech"]

# Error codes returned by DigitransitClient / travel_time lookup
ERROR_ADDRESS_NOT_FOUND = "address_not_found"
ERROR_NO_ROUTE = "no_route"
ERROR_API_ERROR = "api_error"
ERROR_NO_HOME_ZONE = "no_home_zone"

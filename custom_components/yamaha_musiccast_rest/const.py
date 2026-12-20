"""Constants for the Yamaha MusicCast REST extension."""
from __future__ import annotations

DOMAIN = "yamaha_musiccast_rest"
MUSICCAST_DOMAIN = "yamaha_musiccast"

# Config entry data / options keys
CONF_DEVICE_ID = "device_id"  # Home Assistant device registry id of the MusicCast device
CONF_HOST = "host"
CONF_DEFAULT_ZONE = "default_zone"
CONF_DEFAULT_BAND = "default_band"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SWITCH_TO_TUNER = "switch_to_tuner"

# Defaults
DEFAULT_ZONE = "main"
DEFAULT_BAND = "dab"
DEFAULT_SCAN_INTERVAL = 30  # seconds
DEFAULT_SWITCH_TO_TUNER = True
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 3600

ZONES = ["main", "zone2", "zone3", "zone4"]
BANDS = ["dab", "fm", "am", "common"]
TUNER_PRESET_BANDS = ("dab", "fm")  # bands that get a preset select
DIRECTIONS = ["next", "previous"]
PLAYBACK_COMMANDS = ["play", "stop", "pause", "play_pause", "previous", "next"]
POWER_STATES = ["on", "standby", "toggle"]

API_BASE_PATH = "/YamahaExtendedControl/v1/"
REQUEST_TIMEOUT = 10  # seconds
PRESET_REFRESH_SECONDS = 600  # how often the preset list is re-read from the receiver

# Service / field names
ATTR_DEVICE_ID = "device_id"
ATTR_ENTITY_ID = "entity_id"
ATTR_ZONE = "zone"
ATTR_BAND = "band"
ATTR_NUM = "num"
ATTR_DIRECTION = "direction"
ATTR_POWER = "power"
ATTR_INPUT = "input"
ATTR_VOLUME = "volume"
ATTR_STEP = "step"
ATTR_ENABLE = "enable"
ATTR_PLAYBACK = "playback"
ATTR_PATH = "path"
ATTR_PARAMS = "params"
ATTR_SWITCH_TO_TUNER = "switch_to_tuner"

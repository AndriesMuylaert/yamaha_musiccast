"""Shared fixtures: fake core MusicCast devices and fake receivers."""
from __future__ import annotations

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

pytest_plugins = "pytest_homeassistant_custom_component"

HOST = "192.168.129.58"  # RX-D485 style receiver (tuner + network)
SPEAKER_HOST = "192.168.129.222"  # MusicCast 20 style speaker (network only)


def base(host: str) -> str:
    return f"http://{host}/YamahaExtendedControl/v1/"


BASE = base(HOST)

# ------------------------------------------------------------ receiver payloads
RECEIVER_FEATURES = {
    "response_code": 0,
    "system": {
        "input_list": [
            {"id": "tuner", "play_info_type": "tuner"},
            {"id": "net_radio", "play_info_type": "netusb"},
            {"id": "hdmi1", "play_info_type": "none"},
        ]
    },
    "zone": [
        {
            "id": "main",
            "input_list": ["tuner", "net_radio", "hdmi1"],
            "range_step": [{"id": "volume", "min": 0, "max": 60, "step": 1}],
        }
    ],
    "tuner": {"preset": {"type": "separate", "num": 40}},
    "netusb": {"preset": {"num": 40}},
}
RECEIVER_STATUS = {
    "response_code": 0,
    "power": "on",
    "volume": 40,
    "max_volume": 60,
    "mute": False,
    "input": "tuner",
    "sound_program": "straight",
}
DEVICE_INFO = {
    "response_code": 0,
    "model_name": "RX-D485",
    "system_version": 3.30,
    "api_version": 2.08,
}
PLAY_INFO = {
    "response_code": 0,
    "band": "dab",
    "dab": {
        "preset": 1,
        "service_label": "Joe",
        "ensemble_label": "DAB Vlaanderen",
        "dls": "Now playing something",
        "bit_rate": 128,
    },
}
DAB_PRESET_INFO = {
    "response_code": 0,
    "preset_info": [
        {"band": "dab", "number": 105, "hd_program": 0, "text": "Joe"},
        {"band": "dab", "number": 3, "hd_program": 0, "text": "Joe Easy"},
        {"band": "dab", "number": 4, "hd_program": 0, "text": "Joe Lage Landen"},
        {"band": "unknown", "number": 0, "hd_program": 0, "text": ""},
    ],
}
FM_PRESET_INFO = {
    "response_code": 0,
    "preset_info": [
        {"band": "fm", "number": 0, "text": "Radio 2"},
        {"band": "unknown", "number": 0, "text": ""},
    ],
}

# ------------------------------------------------------------- speaker payloads
SPEAKER_FEATURES = {
    "response_code": 0,
    "system": {
        "zone_num": 1,
        "input_list": [
            {"id": "spotify", "play_info_type": "netusb"},
            {"id": "net_radio", "play_info_type": "netusb"},
            {"id": "bluetooth", "play_info_type": "netusb"},
        ],
    },
    "zone": [{"id": "main"}],
    "netusb": {"preset": {"num": 40}},
}
SPEAKER_STATUS = {
    "response_code": 0,
    "power": "on",
    "volume": 20,
    "max_volume": 60,
    "mute": False,
    "input": "net_radio",
    "sound_program": "standard",
}
SPEAKER_DEVICE_INFO = {"response_code": 0, "model_name": "WX-021", "system_version": 2.4}
# What the real MusicCast 20 answered while playing JOE
NETUSB_PLAY_INFO = {
    "response_code": 0,
    "input": "net_radio",
    "playback": "play",
    "repeat": "off",
    "shuffle": "off",
    "play_time": 350,
    "total_time": 0,
    "artist": "JOE België (Vilvoorde/Dutch)",
    "album": "",
    "track": "adbreak",
    "albumart_url": "/YamahaRemoteControl/AlbumART/AlbumART3967.png",
}
NETUSB_PRESET_INFO = {
    "response_code": 0,
    "preset_info": [
        {"input": "net_radio", "text": "JOE België (Vilvoorde/Dutch)", "attribute": 0},
        {"input": "unknown", "text": ""},
        {"input": "unknown", "text": ""},
    ],
}


def mock_receiver(mock, host: str = HOST) -> None:
    """Receiver with DAB + FM tuner and network sources."""
    b = base(host)
    mock.get(f"{b}system/getDeviceInfo", json=DEVICE_INFO)
    mock.get(f"{b}system/getFeatures", json=RECEIVER_FEATURES)
    mock.get(f"{b}main/getStatus", json=RECEIVER_STATUS)
    mock.get(f"{b}tuner/getPlayInfo", json=PLAY_INFO)
    mock.get(f"{b}tuner/getPresetInfo?band=fm", json=FM_PRESET_INFO)
    mock.get(f"{b}tuner/getPresetInfo", json=DAB_PRESET_INFO)
    mock.get(f"{b}netusb/getPlayInfo", json={"response_code": 0, "input": "net_radio", "playback": "stop"})
    mock.get(f"{b}netusb/getPresetInfo", json={"response_code": 0, "preset_info": []})
    for endpoint in (
        "tuner/recallPreset",
        "main/setInput",
        "main/setVolume",
        "main/setPower",
        "main/setMute",
        "tuner/switchPreset",
        "tuner/setDabService",
        "netusb/recallPreset",
        "netusb/setPlayback",
    ):
        mock.get(f"{b}{endpoint}", json={"response_code": 0})


def mock_speaker(mock, host: str = HOST) -> None:
    """Speaker without a tuner; unknown (tuner) endpoints answer HTTP 404."""
    b = base(host)
    mock.get(f"{b}system/getDeviceInfo", json=SPEAKER_DEVICE_INFO)
    mock.get(f"{b}system/getFeatures", json=SPEAKER_FEATURES)
    mock.get(f"{b}main/getStatus", json=SPEAKER_STATUS)
    mock.get(f"{b}netusb/getPlayInfo", json=NETUSB_PLAY_INFO)
    mock.get(f"{b}netusb/getPresetInfo", json=NETUSB_PRESET_INFO)
    mock.get(f"{b}netusb/recallPreset", json={"response_code": 0})
    mock.get(f"{b}main/setPower", json={"response_code": 0})
    mock.get(f"{b}netusb/setPlayback", json={"response_code": 0})
    mock.get(f"{b}tuner/getPlayInfo", status=404)
    mock.get(f"{b}tuner/getPresetInfo", status=404)
    mock.get(f"{b}tuner/recallPreset", status=404)


def calls_to(mock, endpoint: str, host: str = HOST) -> list[dict[str, str]]:
    """Query parameters of every request made to ``endpoint`` on ``host``."""
    return [
        dict(call[1].query)
        for call in mock.mock_calls
        if str(call[1]).split("?")[0] == f"{base(host)}{endpoint}"
    ]


# ------------------------------------------------------------------ fixtures
@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load custom_components in the tests."""
    yield


def _core_device(hass, name: str, host: str, ident: str, mac: str):
    """A device + media_player created by the core Yamaha MusicCast integration."""
    core_entry = MockConfigEntry(
        domain="yamaha_musiccast", data={"host": host}, title=name
    )
    core_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=core_entry.entry_id,
        identifiers={("yamaha_musiccast", ident)},
        connections={(dr.CONNECTION_NETWORK_MAC, mac)},
        name=name,
    )
    er.async_get(hass).async_get_or_create(
        "media_player",
        "yamaha_musiccast",
        ident,
        config_entry=core_entry,
        device_id=device.id,
        suggested_object_id=name.lower(),
    )
    return device


@pytest.fixture
def musiccast_device(hass):
    """The receiver device ('Living'), IP 192.168.129.58."""
    return _core_device(hass, "Living", HOST, "AABBCCDDEEFF", "aa:bb:cc:dd:ee:ff")


@pytest.fixture
def speaker_device(hass):
    """The speaker device ('Office'), IP 192.168.129.222."""
    return _core_device(hass, "Office", SPEAKER_HOST, "112233445566", "11:22:33:44:55:66")


@pytest.fixture
def receiver(aioclient_mock):
    mock_receiver(aioclient_mock)
    return aioclient_mock


@pytest.fixture
def speaker(aioclient_mock):
    """The *same* IP/device as the receiver fixture, but answering like a speaker."""
    mock_speaker(aioclient_mock)
    return aioclient_mock

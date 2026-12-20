"""Shared fixtures: a fake core MusicCast entry/device and a fake receiver."""
from __future__ import annotations

import pytest
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

pytest_plugins = "pytest_homeassistant_custom_component"

HOST = "192.168.129.58"
BASE = f"http://{HOST}/YamahaExtendedControl/v1/"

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

PRESET_INFO = {
    "response_code": 0,
    "preset_info": [
        {"band": "dab", "number": 105, "hd_program": 0, "text": "Joe"},
        {"band": "dab", "number": 3, "hd_program": 0, "text": "Joe Easy"},
        {"band": "dab", "number": 4, "hd_program": 0, "text": "Joe Lage Landen"},
        {"band": "unknown", "number": 0, "hd_program": 0, "text": ""},
    ],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load custom_components in the tests."""
    yield


@pytest.fixture
def musiccast_device(hass):
    """The 'existing' device created by the core Yamaha MusicCast integration."""
    core_entry = MockConfigEntry(
        domain="yamaha_musiccast", data={"host": HOST}, title="Living"
    )
    core_entry.add_to_hass(hass)
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=core_entry.entry_id,
        identifiers={("yamaha_musiccast", "AABBCCDDEEFF")},
        connections={(dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff")},
        name="Living",
    )


NETUSB_PLAY_INFO = {
    "response_code": 0,
    "input": "net_radio",
    "playback": "play",
    "artist": "",
    "album": "Qmusic",
    "track": "Some song",
}

NETUSB_PRESET_INFO = {
    "response_code": 0,
    "preset_info": [
        {"input": "net_radio", "text": "Studio Brussel"},
        {"input": "net_radio", "text": "Qmusic"},
        {"input": "unknown", "text": ""},
    ],
}

# MusicCast 20 (no tuner): features without a "tuner" section
SPEAKER_FEATURES = {
    "response_code": 0,
    "system": {"zone_num": 1},
    "zone": [{"id": "main"}],
    "netusb": {"preset": {"num": 40}},
}


@pytest.fixture
def receiver(aioclient_mock):
    """Fake receiver (tuner + network sources) answering what the integration polls."""
    aioclient_mock.get(f"{BASE}system/getDeviceInfo", json={"response_code": 0, "model_name": "RX-A"})
    aioclient_mock.get(
        f"{BASE}system/getFeatures",
        json={"response_code": 0, "tuner": {"preset": {"num": 40}}, "netusb": {"preset": {"num": 40}}},
    )
    aioclient_mock.get(f"{BASE}netusb/getPlayInfo", json=NETUSB_PLAY_INFO)
    aioclient_mock.get(f"{BASE}netusb/getPresetInfo", json=NETUSB_PRESET_INFO)
    aioclient_mock.get(f"{BASE}netusb/recallPreset", json={"response_code": 0})
    aioclient_mock.get(f"{BASE}tuner/getPlayInfo", json=PLAY_INFO)
    aioclient_mock.get(f"{BASE}tuner/getPresetInfo", json=PRESET_INFO)
    aioclient_mock.get(f"{BASE}tuner/recallPreset", json={"response_code": 0})
    aioclient_mock.get(f"{BASE}main/setInput", json={"response_code": 0})
    aioclient_mock.get(f"{BASE}main/setVolume", json={"response_code": 0})
    aioclient_mock.get(f"{BASE}main/getStatus", json={"response_code": 0, "power": "on", "volume": 40})
    return aioclient_mock


def calls_to(mock, endpoint: str) -> list[dict[str, str]]:
    """Query parameters of every request made to ``endpoint``."""
    return [
        dict(call[1].query)
        for call in mock.mock_calls
        if str(call[1]).split("?")[0].endswith(endpoint)
    ]


@pytest.fixture
def speaker(aioclient_mock):
    """Fake MusicCast 20: no tuner. Tuner endpoints answer 'invalid request'."""
    aioclient_mock.get(f"{BASE}system/getDeviceInfo", json={"response_code": 0, "model_name": "WX-021"})
    aioclient_mock.get(f"{BASE}system/getFeatures", json=SPEAKER_FEATURES)
    aioclient_mock.get(f"{BASE}netusb/getPlayInfo", json=NETUSB_PLAY_INFO)
    aioclient_mock.get(f"{BASE}netusb/getPresetInfo", json=NETUSB_PRESET_INFO)
    aioclient_mock.get(f"{BASE}netusb/recallPreset", json={"response_code": 0})
    aioclient_mock.get(f"{BASE}tuner/getPlayInfo", json={"response_code": 3})
    aioclient_mock.get(f"{BASE}tuner/getPresetInfo", json={"response_code": 3})
    return aioclient_mock

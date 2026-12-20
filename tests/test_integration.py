"""End-to-end tests against a mocked receiver."""
from __future__ import annotations

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yamaha_musiccast_rest.const import DOMAIN

from .conftest import BASE, HOST, calls_to


async def _setup(hass, device) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Living REST extension",
        unique_id=device.id,
        data={"device_id": device.id, "host": HOST},
        options={
            "host": HOST,
            "default_zone": "main",
            "default_band": "dab",
            "scan_interval": 30,
            "switch_to_tuner": True,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


# ----------------------------------------------------------------- config flow
async def test_flow_aborts_without_musiccast(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_musiccast"


async def test_flow_creates_entry_with_defaults(hass, musiccast_device, receiver):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": musiccast_device.id}
    )
    assert result["step_id"] == "connection"
    # IP address is pre-filled from the core MusicCast entry
    host_key = next(k for k in result["data_schema"].schema if k == "host")
    assert host_key.default() == HOST

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "host": HOST,
            "default_zone": "main",
            "default_band": "dab",
            "scan_interval": 30,
            "switch_to_tuner": True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Living REST extension"
    assert result["data"] == {"device_id": musiccast_device.id, "host": HOST}
    assert result["options"]["default_zone"] == "main"
    assert result["options"]["default_band"] == "dab"
    assert result["options"]["scan_interval"] == 30
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_flow_cannot_connect(hass, musiccast_device, aioclient_mock):
    aioclient_mock.get(f"{BASE}system/getDeviceInfo", exc=TimeoutError)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": musiccast_device.id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "host": HOST,
            "default_zone": "main",
            "default_band": "dab",
            "scan_interval": 30,
            "switch_to_tuner": True,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_flow_rejects_url_as_host(hass, musiccast_device, receiver):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": musiccast_device.id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "host": f"http://{HOST}/",
            "default_zone": "main",
            "default_band": "dab",
            "scan_interval": 30,
            "switch_to_tuner": True,
        },
    )
    assert result["errors"] == {"base": "invalid_host"}


# -------------------------------------------------------------------- entities
async def test_entities_share_the_musiccast_device(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    station = hass.states.get("sensor.living_tuner_station")
    assert station.state == "Joe"
    assert station.attributes["ensemble_label"] == "DAB Vlaanderen"
    assert hass.states.get("sensor.living_tuner_band").state == "dab"
    preset = hass.states.get("sensor.living_tuner_preset")
    assert preset.state == "1"
    assert preset.attributes["presets"] == {1: "Joe", 2: "Joe Easy", 3: "Joe Lage Landen"}

    select = hass.states.get("select.living_radio_preset")
    assert select.attributes["options"] == ["1: Joe", "2: Joe Easy", "3: Joe Lage Landen"]
    assert select.state == "1: Joe"

    # Same device as the core MusicCast integration (=> same name prefix)
    ent_reg = er.async_get(hass)
    for entity_id in (
        "sensor.living_tuner_station",
        "sensor.living_tuner_preset",
        "select.living_radio_preset",
    ):
        assert ent_reg.async_get(entity_id).device_id == musiccast_device.id
    assert len(dr.async_get(hass).devices) == 1

    await hass.config_entries.async_unload(entry.entry_id)


async def test_select_recalls_preset(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_radio_preset", "option": "2: Joe Easy"},
        blocking=True,
    )
    assert calls_to(receiver, "main/setInput") == [{"input": "tuner"}]
    assert calls_to(receiver, "tuner/recallPreset") == [
        {"zone": "main", "band": "dab", "num": "2"}
    ]
    await hass.config_entries.async_unload(entry.entry_id)


# -------------------------------------------------------------------- actions
async def test_recall_preset_uses_defaults_and_overrides(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    result = await hass.services.async_call(
        DOMAIN,
        "tuner_recall_preset",
        {"device_id": [musiccast_device.id], "num": 1},
        blocking=True,
        return_response=True,
    )
    assert result == {"response_code": 0}
    assert calls_to(receiver, "tuner/recallPreset")[-1] == {
        "zone": "main", "band": "dab", "num": "1",
    }
    assert calls_to(receiver, "main/setInput") == []  # switch_to_tuner defaults to off

    await hass.services.async_call(
        DOMAIN,
        "tuner_recall_preset",
        {"device_id": [musiccast_device.id], "num": 3, "band": "fm", "switch_to_tuner": True},
        blocking=True,
    )
    assert calls_to(receiver, "main/setInput") == [{"input": "tuner"}]
    assert calls_to(receiver, "tuner/recallPreset")[-1] == {
        "zone": "main", "band": "fm", "num": "3",
    }
    await hass.config_entries.async_unload(entry.entry_id)


async def test_target_can_be_omitted_with_one_device(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    result = await hass.services.async_call(
        DOMAIN, "get_status", {}, blocking=True, return_response=True
    )
    assert result["volume"] == 40
    await hass.config_entries.async_unload(entry.entry_id)


async def test_set_volume_validation(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    await hass.services.async_call(DOMAIN, "set_volume", {"volume": 42}, blocking=True)
    assert calls_to(receiver, "main/setVolume") == [{"volume": "42"}]

    await hass.services.async_call(
        DOMAIN, "set_volume", {"direction": "up", "step": 2}, blocking=True
    )
    assert calls_to(receiver, "main/setVolume")[-1] == {"volume": "up", "step": "2"}

    with pytest.raises(Exception):  # vol.Invalid: neither volume nor direction
        await hass.services.async_call(DOMAIN, "set_volume", {}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)


async def test_call_api_returns_raw_answer_and_rejects_bad_paths(
    hass, musiccast_device, receiver
):
    entry = await _setup(hass, musiccast_device)
    receiver.get(f"{BASE}tuner/setBand", json={"response_code": 4})

    result = await hass.services.async_call(
        DOMAIN,
        "call_api",
        {"path": "tuner/setBand", "params": {"band": "xx"}},
        blocking=True,
        return_response=True,
    )
    assert result == {"response_code": 4}  # not checked for call_api

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "call_api", {"path": "../../etc/passwd"}, blocking=True
        )
    await hass.config_entries.async_unload(entry.entry_id)


async def test_api_error_becomes_ha_error(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    receiver.get(f"{BASE}tuner/storePreset", json={"response_code": 4})
    with pytest.raises(HomeAssistantError, match="response_code 4"):
        await hass.services.async_call(
            DOMAIN, "tuner_store_preset", {"num": 5}, blocking=True
        )
    await hass.config_entries.async_unload(entry.entry_id)


async def test_unknown_device_target(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "get_status", {"device_id": ["nope"]}, blocking=True
        )
    await hass.config_entries.async_unload(entry.entry_id)


# ------------------------------------------------- device without a tuner (MusicCast 20)
async def test_speaker_without_tuner_gets_only_netusb_entities(
    hass, musiccast_device, speaker
):
    entry = await _setup(hass, musiccast_device)

    # No tuner entities at all ...
    assert hass.states.get("sensor.living_tuner_station") is None
    assert hass.states.get("sensor.living_tuner_preset") is None
    assert hass.states.get("select.living_radio_preset") is None
    # ... and the tuner endpoints are never polled
    assert calls_to(speaker, "tuner/getPlayInfo") == []

    select = hass.states.get("select.living_net_radio_preset")
    assert select.attributes["options"] == ["1: Studio Brussel", "2: Qmusic"]
    assert select.state == "2: Qmusic"  # album of the playing stream matches slot 2

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_net_radio_preset", "option": "1: Studio Brussel"},
        blocking=True,
    )
    assert calls_to(speaker, "netusb/recallPreset") == [{"zone": "main", "num": "1"}]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_tuner_action_on_speaker_gives_clear_error(hass, musiccast_device, speaker):
    entry = await _setup(hass, musiccast_device)
    with pytest.raises(ServiceValidationError, match="has no tuner"):
        await hass.services.async_call(
            DOMAIN, "tuner_recall_preset", {"num": 1}, blocking=True
        )
    assert calls_to(speaker, "tuner/recallPreset") == []

    result = await hass.services.async_call(
        DOMAIN, "netusb_get_preset_info", {}, blocking=True, return_response=True
    )
    assert result["preset_info"][1]["text"] == "Qmusic"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_receiver_has_both_selects(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    assert hass.states.get("select.living_radio_preset") is not None
    assert hass.states.get("select.living_net_radio_preset") is not None
    await hass.config_entries.async_unload(entry.entry_id)

"""End-to-end tests against mocked receivers."""
from __future__ import annotations

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yamaha_musiccast_rest.const import DOMAIN

from .conftest import (
    BASE,
    HOST,
    RECEIVER_STATUS,
    SPEAKER_HOST,
    calls_to,
    mock_receiver,
    mock_speaker,
)

FORM = {
    "default_zone": "main",
    "default_band": "dab",
    "scan_interval": 30,
    "switch_to_tuner": True,
}


async def _setup(hass, device, host: str = HOST) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=f"{device.name} REST extension",
        unique_id=device.id,
        data={"device_id": device.id, "host": host},
        options={"host": host, **FORM},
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
    host_key = next(k for k in result["data_schema"].schema if k == "host")
    assert host_key.default() == HOST  # pre-filled from the core MusicCast entry

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, **FORM}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Living REST extension"
    assert result["data"] == {"device_id": musiccast_device.id, "host": HOST}
    assert result["options"]["default_zone"] == "main"
    assert result["options"]["default_band"] == "dab"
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
        result["flow_id"], {"host": HOST, **FORM}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_flow_rejects_url_as_host(hass, musiccast_device, receiver):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": musiccast_device.id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": f"http://{HOST}/", **FORM}
    )
    assert result["errors"] == {"base": "invalid_host"}


# ------------------------------------------------- receiver (tuner + network)
async def test_receiver_entities(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    # tuner
    assert hass.states.get("sensor.living_tuner_station").state == "Joe"
    assert hass.states.get("sensor.living_tuner_station").attributes["ensemble_label"] == "DAB Vlaanderen"
    assert hass.states.get("sensor.living_tuner_band").state == "dab"
    preset = hass.states.get("sensor.living_tuner_preset")
    assert preset.state == "1"
    assert preset.attributes["presets"] == {1: "Joe", 2: "Joe Easy", 3: "Joe Lage Landen"}

    # one preset select per supported band
    dab = hass.states.get("select.living_dab_radio_preset")
    assert dab.attributes["options"] == ["1: Joe", "2: Joe Easy", "3: Joe Lage Landen"]
    assert dab.state == "1: Joe"
    fm = hass.states.get("select.living_fm_radio_preset")
    assert fm.attributes["options"] == ["1: Radio 2"]
    assert fm.state == "unknown"  # a DAB station is playing

    # device info + status + now playing (input is the tuner => station name)
    assert hass.states.get("sensor.living_model").state == "RX-D485"
    assert hass.states.get("sensor.living_firmware_version").state == "3.3"
    assert hass.states.get("sensor.living_power_state").state == "on"
    assert hass.states.get("sensor.living_input").state == "tuner"
    volume = hass.states.get("sensor.living_volume_level")
    assert volume.state == "40" and volume.attributes["max_volume"] == 60
    assert hass.states.get("sensor.living_sound_program").state == "straight"
    now = hass.states.get("sensor.living_now_playing")
    assert now.state == "Joe"
    assert now.attributes["source_type"] == "tuner"

    # entities live on the existing MusicCast device (=> same name prefix)
    ent_reg = er.async_get(hass)
    for entity_id in (
        "sensor.living_tuner_station",
        "sensor.living_now_playing",
        "select.living_dab_radio_preset",
        "select.living_fm_radio_preset",
    ):
        assert ent_reg.async_get(entity_id).device_id == musiccast_device.id
    assert len(dr.async_get(hass).devices) == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_select_recalls_dab_and_fm_preset(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_dab_radio_preset", "option": "2: Joe Easy"},
        blocking=True,
    )
    assert calls_to(receiver, "main/setInput") == [{"input": "tuner"}]
    assert calls_to(receiver, "tuner/recallPreset") == [{"zone": "main", "band": "dab", "num": "2"}]

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_fm_radio_preset", "option": "1: Radio 2"},
        blocking=True,
    )
    assert calls_to(receiver, "tuner/recallPreset")[-1] == {"zone": "main", "band": "fm", "num": "1"}
    await hass.config_entries.async_unload(entry.entry_id)


async def test_unsupported_band_gets_no_select(hass, musiccast_device, aioclient_mock):
    """A receiver that answers 'invalid parameter' for FM gets no FM select."""
    aioclient_mock.get(f"{BASE}tuner/getPresetInfo?band=fm", json={"response_code": 4})  # first match wins
    mock_receiver(aioclient_mock)
    entry = await _setup(hass, musiccast_device)
    assert hass.states.get("select.living_dab_radio_preset") is not None
    assert hass.states.get("select.living_fm_radio_preset") is None
    await hass.config_entries.async_unload(entry.entry_id)


# --------------------------------------------- speaker without tuner (MusicCast 20)
async def test_speaker_net_radio(hass, musiccast_device, speaker):
    entry = await _setup(hass, musiccast_device)

    # no tuner entities, and the tuner endpoints (HTTP 404) are never polled
    for entity_id in (
        "sensor.living_tuner_station",
        "sensor.living_tuner_preset",
        "select.living_dab_radio_preset",
        "select.living_fm_radio_preset",
    ):
        assert hass.states.get(entity_id) is None
    assert calls_to(speaker, "tuner/getPlayInfo") == []

    # now playing follows the input (net radio => artist - track)
    now = hass.states.get("sensor.living_now_playing")
    assert now.state == "JOE België (Vilvoorde/Dutch) - adbreak"
    assert now.attributes["source_type"] == "netusb"
    assert now.attributes["albumart_url"] == f"http://{HOST}/YamahaRemoteControl/AlbumART/AlbumART3967.png"
    assert hass.states.get("sensor.living_net_playback").state == "play"
    assert hass.states.get("sensor.living_net_artist").state == "JOE België (Vilvoorde/Dutch)"
    assert hass.states.get("sensor.living_net_track").state == "adbreak"
    assert hass.states.get("sensor.living_net_album").state == "unknown"  # empty string
    assert hass.states.get("sensor.living_model").state == "WX-021"

    select = hass.states.get("select.living_net_radio_preset")
    assert select.attributes["options"] == ["1: JOE België (Vilvoorde/Dutch)"]
    assert select.state == "1: JOE België (Vilvoorde/Dutch)"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_net_radio_preset", "option": "1: JOE België (Vilvoorde/Dutch)"},
        blocking=True,
    )
    assert calls_to(speaker, "netusb/recallPreset") == [{"zone": "main", "num": "1"}]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_http_errors_do_not_make_entities_unavailable(
    hass, musiccast_device, aioclient_mock
):
    """Regression: a device answering HTTP 404 to endpoints it lacks stayed 'unavailable'."""
    b = BASE
    aioclient_mock.get(f"{b}system/getDeviceInfo", json={"response_code": 0, "model_name": "WX-021"})
    aioclient_mock.get(f"{b}system/getFeatures", status=404)  # unknown features => try everything
    for endpoint in ("main/getStatus", "tuner/getPlayInfo", "tuner/getPresetInfo",
                     "netusb/getPlayInfo", "netusb/getPresetInfo"):
        aioclient_mock.get(f"{b}{endpoint}", status=404)

    entry = await _setup(hass, musiccast_device)
    for entity_id in ("sensor.living_model", "sensor.living_tuner_station", "sensor.living_input"):
        assert hass.states.get(entity_id).state != "unavailable", entity_id
    assert hass.states.get("sensor.living_model").state == "WX-021"
    assert hass.states.get("select.living_dab_radio_preset") is None  # 404 => band unsupported
    await hass.config_entries.async_unload(entry.entry_id)


async def test_unreachable_device_is_unavailable(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    assert hass.states.get("sensor.living_input").state == "tuner"

    receiver.clear_requests()
    receiver.get(f"{BASE}system/getFeatures", exc=TimeoutError)
    for endpoint in ("main/getStatus", "tuner/getPlayInfo", "netusb/getPlayInfo"):
        receiver.get(f"{BASE}{endpoint}", exc=TimeoutError)
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.living_input").state == "unavailable"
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
    assert calls_to(receiver, "tuner/recallPreset")[-1] == {"zone": "main", "band": "dab", "num": "1"}
    assert calls_to(receiver, "main/setInput") == []  # switch_to_tuner defaults to off

    await hass.services.async_call(
        DOMAIN,
        "tuner_recall_preset",
        {"device_id": [musiccast_device.id], "num": 3, "band": "fm", "switch_to_tuner": True},
        blocking=True,
    )
    assert calls_to(receiver, "main/setInput") == [{"input": "tuner"}]
    assert calls_to(receiver, "tuner/recallPreset")[-1] == {"zone": "main", "band": "fm", "num": "3"}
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
    await hass.services.async_call(DOMAIN, "set_volume", {"direction": "up", "step": 2}, blocking=True)
    assert calls_to(receiver, "main/setVolume")[-1] == {"volume": "up", "step": "2"}
    with pytest.raises(Exception):  # neither volume nor direction
        await hass.services.async_call(DOMAIN, "set_volume", {}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)


async def test_call_api_returns_raw_answer_and_rejects_bad_paths(hass, musiccast_device, receiver):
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
        await hass.services.async_call(DOMAIN, "call_api", {"path": "../../etc/passwd"}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)


async def test_api_error_becomes_ha_error(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    receiver.get(f"{BASE}tuner/storePreset", json={"response_code": 4})
    with pytest.raises(HomeAssistantError, match="response_code 4"):
        await hass.services.async_call(DOMAIN, "tuner_store_preset", {"num": 5}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)


async def test_unknown_device_target(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "get_status", {"device_id": ["nope"]}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)


# ------------------------------------------------ two devices: target by entity
async def test_two_devices_target_by_media_player(
    hass, musiccast_device, speaker_device, aioclient_mock
):
    mock_receiver(aioclient_mock, HOST)
    mock_speaker(aioclient_mock, SPEAKER_HOST)
    rx = await _setup(hass, musiccast_device, HOST)
    sp = await _setup(hass, speaker_device, SPEAKER_HOST)

    # without a target the choice is ambiguous
    with pytest.raises(ServiceValidationError, match="More than one"):
        await hass.services.async_call(DOMAIN, "get_status", {}, blocking=True)

    # the familiar core media_player is a valid target
    await hass.services.async_call(
        DOMAIN, "tuner_recall_preset", {"entity_id": ["media_player.living"], "num": 1}, blocking=True
    )
    assert calls_to(aioclient_mock, "tuner/recallPreset", HOST) == [
        {"zone": "main", "band": "dab", "num": "1"}
    ]
    assert calls_to(aioclient_mock, "tuner/recallPreset", SPEAKER_HOST) == []

    # ... and the speaker answers with a clear message instead of a receiver error
    with pytest.raises(ServiceValidationError, match="has no tuner"):
        await hass.services.async_call(
            DOMAIN, "tuner_recall_preset", {"entity_id": ["media_player.office"], "num": 1}, blocking=True
        )
    await hass.services.async_call(
        DOMAIN, "netusb_recall_preset", {"entity_id": ["media_player.office"], "num": 1}, blocking=True
    )
    assert calls_to(aioclient_mock, "netusb/recallPreset", SPEAKER_HOST) == [{"zone": "main", "num": "1"}]

    result = await hass.services.async_call(
        DOMAIN, "netusb_get_preset_info", {"device_id": [speaker_device.id]},
        blocking=True, return_response=True,
    )
    assert result["preset_info"][0]["text"] == "JOE België (Vilvoorde/Dutch)"
    await hass.config_entries.async_unload(rx.entry_id)
    await hass.config_entries.async_unload(sp.entry_id)


# ------------------------------------------------------------------ migration
async def test_old_radio_preset_entity_is_migrated(hass, musiccast_device, receiver):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Living REST extension",
        unique_id=musiccast_device.id,
        data={"device_id": musiccast_device.id, "host": HOST},
        options={"host": HOST, **FORM},
    )
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "select", DOMAIN, f"{entry.entry_id}_radio_preset",
        config_entry=entry, device_id=musiccast_device.id,
        suggested_object_id="living_radio_preset",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # the id is free again for the combined "Radio preset" select (a different entity)
    assert ent_reg.async_get("select.living_radio_preset").unique_id == f"{entry.entry_id}_active_radio_preset"
    migrated = ent_reg.async_get("select.living_dab_radio_preset")
    assert migrated.unique_id == f"{entry.entry_id}_dab_preset"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_area_target_selects_only_the_devices_in_it(
    hass, musiccast_device, speaker_device, aioclient_mock
):
    from homeassistant.helpers import area_registry as ar

    mock_receiver(aioclient_mock, HOST)
    mock_speaker(aioclient_mock, SPEAKER_HOST)
    rx = await _setup(hass, musiccast_device, HOST)
    sp = await _setup(hass, speaker_device, SPEAKER_HOST)

    living_room = ar.async_get(hass).async_create("Living room")
    dr.async_get(hass).async_update_device(musiccast_device.id, area_id=living_room.id)

    await hass.services.async_call(
        DOMAIN, "tuner_recall_preset", {"area_id": [living_room.id], "num": 2}, blocking=True
    )
    assert calls_to(aioclient_mock, "tuner/recallPreset", HOST) == [
        {"zone": "main", "band": "dab", "num": "2"}
    ]
    assert calls_to(aioclient_mock, "tuner/recallPreset", SPEAKER_HOST) == []
    await hass.config_entries.async_unload(rx.entry_id)
    await hass.config_entries.async_unload(sp.entry_id)


# ------------------------------------------------------------------- controls
async def test_controls_power_mute_volume_input(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)

    assert hass.states.get("switch.living_power") is None  # power is a button now
    assert hass.states.get("button.living_power") is not None
    assert hass.states.get("switch.living_mute") is None  # mute is a button now
    assert hass.states.get("button.living_mute") is not None
    volume = hass.states.get("number.living_volume")
    assert volume.state == "40.0"
    assert (volume.attributes["min"], volume.attributes["max"], volume.attributes["step"]) == (0, 60, 1)
    source = hass.states.get("select.living_input_source")
    assert source.state == "tuner"
    assert source.attributes["options"] == ["tuner", "net_radio", "hdmi1"]

    await hass.services.async_call("button", "press", {"entity_id": "button.living_power"}, blocking=True)
    assert calls_to(receiver, "main/setPower") == [{"power": "toggle"}]

    # the mock receiver reports mute=off, so the button switches it on
    await hass.services.async_call("button", "press", {"entity_id": "button.living_mute"}, blocking=True)
    assert calls_to(receiver, "main/setMute") == [{"enable": "true"}]

    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.living_volume", "value": 25}, blocking=True
    )
    assert calls_to(receiver, "main/setVolume") == [{"volume": "25"}]

    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.living_input_source", "option": "hdmi1"}, blocking=True
    )
    assert calls_to(receiver, "main/setInput") == [{"input": "hdmi1"}]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_speaker_controls_fall_back_to_status_and_system_inputs(hass, musiccast_device, speaker):
    """No per-zone input list / volume range in the features: use system inputs and max_volume."""
    entry = await _setup(hass, musiccast_device)
    source = hass.states.get("select.living_input_source")
    assert source.attributes["options"] == ["spotify", "net_radio", "bluetooth"]
    assert source.state == "net_radio"
    assert hass.states.get("number.living_volume").attributes["max"] == 60
    await hass.config_entries.async_unload(entry.entry_id)


async def test_control_error_is_reported(hass, musiccast_device, aioclient_mock):
    aioclient_mock.get(f"{BASE}main/setMute", json={"response_code": 5})  # first match wins
    mock_receiver(aioclient_mock)
    entry = await _setup(hass, musiccast_device)
    with pytest.raises(HomeAssistantError, match="response_code 5"):
        await hass.services.async_call("button", "press", {"entity_id": "button.living_mute"}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)


async def test_commands_are_shown_before_the_next_poll(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    entry.runtime_data.coordinator.apply_status(volume=12, input="hdmi1")
    assert hass.states.get("number.living_volume").state == "12.0"
    assert hass.states.get("select.living_input_source").state == "hdmi1"
    await hass.config_entries.async_unload(entry.entry_id)


# ----------------------------------------------------------- buttons and ordering
async def test_tuner_buttons(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    for entity_id, endpoint, query in (
        ("button.living_next_tuner_preset", "tuner/switchPreset", {"dir": "next"}),
        ("button.living_previous_tuner_preset", "tuner/switchPreset", {"dir": "previous"}),
        ("button.living_next_dab_station", "tuner/setDabService", {"dir": "next"}),
        ("button.living_previous_dab_station", "tuner/setDabService", {"dir": "previous"}),
    ):
        await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)
        assert calls_to(receiver, endpoint)[-1] == query, entity_id
    await hass.config_entries.async_unload(entry.entry_id)


async def test_speaker_gets_power_mute_play_and_stop_buttons_only(hass, musiccast_device, speaker):
    entry = await _setup(hass, musiccast_device)
    buttons = sorted(s.entity_id for s in hass.states.async_all("button"))
    assert buttons == [
        "button.living_mute",
        "button.living_net_play",
        "button.living_net_stop",
        "button.living_power",
    ]

    for entity_id, command in (("button.living_net_play", "play"), ("button.living_net_stop", "stop")):
        await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)
        assert calls_to(speaker, "netusb/setPlayback")[-1] == {"playback": command}, entity_id
    await hass.config_entries.async_unload(entry.entry_id)


async def test_buttons_left_by_0_6_0_are_cleaned_up(hass, musiccast_device, speaker):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Living REST extension", unique_id=musiccast_device.id,
        data={"device_id": musiccast_device.id, "host": HOST}, options={"host": HOST, **FORM},
    )
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    for key, disabled in (
        ("netusb_previous", None),
        ("netusb_play_pause", None),
        ("netusb_next", None),
        ("netusb_pause", er.RegistryEntryDisabler.INTEGRATION),
        ("netusb_play", er.RegistryEntryDisabler.INTEGRATION),  # 0.6.0 created it disabled
    ):
        ent_reg.async_get_or_create(
            "button", DOMAIN, f"{entry.entry_id}_{key}_button", config_entry=entry,
            device_id=musiccast_device.id, suggested_object_id="living_" + key.replace("netusb_", "net_"),
            disabled_by=disabled,
        )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    for key in ("netusb_previous", "netusb_play_pause", "netusb_next", "netusb_pause"):
        assert ent_reg.async_get_entity_id("button", DOMAIN, f"{entry.entry_id}_{key}_button") is None
    play = ent_reg.async_get("button.living_net_play")  # switched on
    assert play is not None and play.disabled_by is None
    assert hass.states.get("button.living_net_play") is not None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_no_dab_buttons_without_dab(hass, musiccast_device, aioclient_mock):
    aioclient_mock.get(f"{BASE}tuner/getPresetInfo?band=dab", json={"response_code": 4})
    mock_receiver(aioclient_mock)
    entry = await _setup(hass, musiccast_device)
    assert hass.states.get("button.living_next_tuner_preset") is not None
    assert hass.states.get("button.living_next_dab_station") is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_old_power_switch_is_removed(hass, musiccast_device, receiver):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Living REST extension", unique_id=musiccast_device.id,
        data={"device_id": musiccast_device.id, "host": HOST}, options={"host": HOST, **FORM},
    )
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "switch", DOMAIN, f"{entry.entry_id}_power_switch", config_entry=entry,
        device_id=musiccast_device.id, suggested_object_id="living_power",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert ent_reg.async_get("switch.living_power") is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_old_mute_switch_is_removed(hass, musiccast_device, receiver):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Living REST extension", unique_id=musiccast_device.id,
        data={"device_id": musiccast_device.id, "host": HOST}, options={"host": HOST, **FORM},
    )
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "switch", DOMAIN, f"{entry.entry_id}_mute_switch", config_entry=entry,
        device_id=musiccast_device.id, suggested_object_id="living_mute",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert ent_reg.async_get("switch.living_mute") is None
    assert hass.states.get("button.living_mute") is not None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_mute_button_unmutes_when_muted(hass, musiccast_device, aioclient_mock):
    aioclient_mock.get(f"{BASE}main/getStatus", json={**RECEIVER_STATUS, "mute": True})
    mock_receiver(aioclient_mock)
    entry = await _setup(hass, musiccast_device)
    await hass.services.async_call("button", "press", {"entity_id": "button.living_mute"}, blocking=True)
    assert calls_to(aioclient_mock, "main/setMute") == [{"enable": "false"}]
    await hass.config_entries.async_unload(entry.entry_id)


def test_service_targets_use_only_an_entity_filter():
    """A 'device' filter in a target selector is no longer valid in Home Assistant."""
    import pathlib

    import yaml

    path = pathlib.Path(__file__).parent.parent / "custom_components" / DOMAIN / "services.yaml"
    for name, service in yaml.safe_load(path.read_text()).items():
        assert service["target"] == {
            "entity": {"integration": "yamaha_musiccast", "domain": "media_player"}
        }, name


# ----------------------------------- selecting a preset while the device is still tuning
async def test_select_keeps_the_choice_while_the_device_catches_up(hass, musiccast_device, receiver):
    """The mock keeps reporting 'Joe' (slot 1), like a receiver that is still tuning."""
    entry = await _setup(hass, musiccast_device)
    assert hass.states.get("select.living_dab_radio_preset").state == "1: Joe"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_dab_radio_preset", "option": "2: Joe Easy"},
        blocking=True,
    )
    # the immediate refresh still reads station 'Joe', yet the select shows the choice
    assert hass.states.get("select.living_dab_radio_preset").state == "2: Joe Easy"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_follow_up_refreshes_after_a_preset_change(hass, musiccast_device, receiver):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup(hass, musiccast_device)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.living_next_tuner_preset"}, blocking=True
    )
    polls = len(calls_to(receiver, "tuner/getPlayInfo"))

    for seconds in (3, 6, 11):  # follow-ups are scheduled at 2, 5 and 10 s
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done()
        polls += 1
        assert len(calls_to(receiver, "tuner/getPlayInfo")) == polls, seconds
    await hass.config_entries.async_unload(entry.entry_id)


async def test_pending_choice_expires(hass, musiccast_device, receiver, monkeypatch):
    from custom_components.yamaha_musiccast_rest import select as select_module

    entry = await _setup(hass, musiccast_device)
    now = [1000.0]
    monkeypatch.setattr(select_module.time, "monotonic", lambda: now[0])

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.living_dab_radio_preset", "option": "2: Joe Easy"},
        blocking=True,
    )
    assert hass.states.get("select.living_dab_radio_preset").state == "2: Joe Easy"

    now[0] += select_module.PENDING_SECONDS + 1  # device never confirmed: show the truth
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("select.living_dab_radio_preset").state == "1: Joe"
    await hass.config_entries.async_unload(entry.entry_id)


# -------------------------------------------------------- combined radio preset
async def test_radio_preset_follows_the_active_input(hass, musiccast_device, receiver):
    entry = await _setup(hass, musiccast_device)
    radio = "select.living_radio_preset"

    # tuner input, DAB band tuned: the DAB presets
    state = hass.states.get(radio)
    assert state.attributes["options"] == ["1: Joe", "2: Joe Easy", "3: Joe Lage Landen"]
    assert state.state == "1: Joe"
    assert state.attributes["preset_source"] == "dab"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": radio, "option": "2: Joe Easy"}, blocking=True
    )
    assert calls_to(receiver, "main/setInput") == [{"input": "tuner"}]
    assert calls_to(receiver, "tuner/recallPreset") == [{"zone": "main", "band": "dab", "num": "2"}]

    # network input: the NetUSB presets, recalled with netusb/recallPreset
    coordinator = entry.runtime_data.coordinator
    preset = {"slot": 1, "text": "JOE België (Vilvoorde/Dutch)", "band": "net_radio", "number": None}
    coordinator.async_set_updated_data({**coordinator.data, "netusb_presets": [preset]})
    coordinator.apply_status(input="net_radio")
    await hass.async_block_till_done()
    state = hass.states.get(radio)
    assert state.attributes["options"] == ["1: JOE België (Vilvoorde/Dutch)"]
    assert state.attributes["preset_source"] == "net_radio"
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": radio, "option": "1: JOE België (Vilvoorde/Dutch)"},
        blocking=True,
    )
    assert calls_to(receiver, "netusb/recallPreset") == [{"zone": "main", "num": "1"}]
    assert len(calls_to(receiver, "tuner/recallPreset")) == 1  # still only the DAB one
    await hass.config_entries.async_unload(entry.entry_id)


async def test_radio_preset_on_a_speaker_without_tuner(hass, musiccast_device, speaker):
    entry = await _setup(hass, musiccast_device)
    state = hass.states.get("select.living_radio_preset")
    assert state.attributes["options"] == ["1: JOE België (Vilvoorde/Dutch)"]
    assert state.state == "1: JOE België (Vilvoorde/Dutch)"
    # an input without presets (bluetooth): still the only presets the speaker has
    entry.runtime_data.coordinator.apply_status(input="bluetooth")
    await hass.async_block_till_done()
    assert hass.states.get("select.living_radio_preset").attributes["options"] == [
        "1: JOE België (Vilvoorde/Dutch)"
    ]
    await hass.config_entries.async_unload(entry.entry_id)


def test_radio_source_resolution():
    from custom_components.yamaha_musiccast_rest.coordinator import radio_source

    types = {"tuner": "tuner", "net_radio": "netusb", "hdmi1": "none"}
    data = {"status": {"input": "tuner"}, "input_types": types, "play": {"band": "fm"}, "presets": {"fm": [], "dab": []}}
    both = {"has_tuner": True, "has_netusb": True, "default_band": "dab"}
    assert radio_source(data, **both) == ("tuner", "fm")
    assert radio_source({**data, "play": {}}, **both) == ("tuner", "dab")  # not tuned: default band
    assert radio_source({**data, "status": {"input": "net_radio"}}, **both) == ("netusb", None)
    assert radio_source({**data, "status": {"input": "hdmi1"}}, **both) == ("tuner", "dab")
    assert radio_source({**data, "status": {"input": "hdmi1"}}, has_tuner=False, has_netusb=True, default_band="dab") == ("netusb", None)
    assert radio_source(None, has_tuner=False, has_netusb=False, default_band="dab") is None


async def test_old_dab_migration_does_not_touch_the_radio_preset(hass, musiccast_device, receiver):
    """The combined select must survive restarts (its id must not match the pre-0.3 migration)."""
    entry = await _setup(hass, musiccast_device)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("select.living_radio_preset") is not None
    assert hass.states.get("select.living_dab_radio_preset") is not None
    await hass.config_entries.async_unload(entry.entry_id)

"""Actions (services) exposing the Yamaha Extended Control REST calls.

Every action targets one or more MusicCast devices that have this extension set
up. ``zone`` and ``band`` are optional and fall back to the defaults chosen in the
config flow (``main`` and ``dab``). All actions return the receiver's JSON
answer, so they can be used with ``response_variable``.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import target as target_helpers

from .api import MusicCastApiError
from .const import (
    ATTR_BAND,
    ATTR_DIRECTION,
    ATTR_ENABLE,
    ATTR_INPUT,
    ATTR_NUM,
    ATTR_PARAMS,
    ATTR_PATH,
    ATTR_PLAYBACK,
    ATTR_POWER,
    ATTR_STEP,
    ATTR_SWITCH_TO_TUNER,
    ATTR_VOLUME,
    ATTR_ZONE,
    BANDS,
    CONF_DEVICE_ID,
    DIRECTIONS,
    DOMAIN,
    PLAYBACK_COMMANDS,
    POWER_STATES,
    ZONES,
)

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry, MusicCastRestData

Handler = Callable[["MusicCastRestData", dict[str, Any]], Awaitable[dict[str, Any]]]

_ZONE = {vol.Optional(ATTR_ZONE): vol.In(ZONES)}
_BAND = {vol.Optional(ATTR_BAND): vol.In(BANDS)}
_NUM = {vol.Required(ATTR_NUM): vol.All(vol.Coerce(int), vol.Range(min=1, max=999))}
_DIRECTION = {vol.Required(ATTR_DIRECTION): vol.In(DIRECTIONS)}
_TARGET = dict(cv.TARGET_SERVICE_FIELDS)


def _zone(d: MusicCastRestData, data: dict[str, Any]) -> str:
    return data.get(ATTR_ZONE) or d.default_zone


def _band(d: MusicCastRestData, data: dict[str, Any]) -> str:
    return data.get(ATTR_BAND) or d.default_band


# ---------------------------------------------------------------- handlers
async def _call_api(d: MusicCastRestData, data: dict[str, Any]) -> dict[str, Any]:
    return await d.client.async_request(
        data[ATTR_PATH], data.get(ATTR_PARAMS) or {}, check=False
    )


async def _get_device_info(d, data):
    return await d.client.get_device_info()


async def _get_features(d, data):
    return await d.client.get_features()


async def _get_status(d, data):
    return await d.client.get_status(_zone(d, data))


async def _set_power(d, data):
    return await d.client.set_power(_zone(d, data), data[ATTR_POWER])


async def _set_input(d, data):
    return await d.client.set_input(_zone(d, data), data[ATTR_INPUT])


async def _set_volume(d, data):
    if ATTR_VOLUME in data:
        value: int | str = data[ATTR_VOLUME]
    else:
        value = data[ATTR_DIRECTION]
    return await d.client.set_volume(_zone(d, data), value, data.get(ATTR_STEP))


async def _set_mute(d, data):
    return await d.client.set_mute(_zone(d, data), data[ATTR_ENABLE])


async def _tuner_get_play_info(d, data):
    return await d.client.tuner_get_play_info()


async def _tuner_get_preset_info(d, data):
    return await d.client.tuner_get_preset_info(_band(d, data))


async def _tuner_recall_preset(d, data):
    zone = _zone(d, data)
    if data.get(ATTR_SWITCH_TO_TUNER):
        await d.client.set_input(zone, "tuner")
    return await d.client.tuner_recall_preset(zone, _band(d, data), data[ATTR_NUM])


async def _tuner_switch_preset(d, data):
    return await d.client.tuner_switch_preset(data[ATTR_DIRECTION])


async def _tuner_store_preset(d, data):
    return await d.client.tuner_store_preset(data[ATTR_NUM])


async def _tuner_set_band(d, data):
    return await d.client.tuner_set_band(_band(d, data))


async def _tuner_set_dab_service(d, data):
    return await d.client.tuner_set_dab_service(data[ATTR_DIRECTION])


async def _netusb_get_play_info(d, data):
    return await d.client.netusb_get_play_info()


async def _netusb_get_preset_info(d, data):
    return await d.client.netusb_get_preset_info()


async def _netusb_set_playback(d, data):
    return await d.client.netusb_set_playback(data[ATTR_PLAYBACK])


async def _netusb_recall_preset(d, data):
    return await d.client.netusb_recall_preset(_zone(d, data), data[ATTR_NUM])


def _volume_schema(data: dict[str, Any]) -> dict[str, Any]:
    if (ATTR_VOLUME in data) == (ATTR_DIRECTION in data):
        raise vol.Invalid("Give either 'volume' or 'direction' (not both, not neither)")
    return data


# name -> (extra schema fields, handler, read-only?)
SERVICES: dict[str, tuple[Any, Handler, bool]] = {
    "call_api": (
        {
            vol.Required(ATTR_PATH): cv.string,
            vol.Optional(ATTR_PARAMS): dict,
        },
        _call_api,
        False,
    ),
    "get_device_info": ({}, _get_device_info, True),
    "get_features": ({}, _get_features, True),
    "get_status": ({**_ZONE}, _get_status, True),
    "set_power": ({**_ZONE, vol.Required(ATTR_POWER): vol.In(POWER_STATES)}, _set_power, False),
    "set_input": ({**_ZONE, vol.Required(ATTR_INPUT): cv.string}, _set_input, False),
    "set_volume": (
        vol.All(
            vol.Schema(
                {
                    **_TARGET,
                    **_ZONE,
                    vol.Optional(ATTR_VOLUME): vol.All(vol.Coerce(int), vol.Range(min=0)),
                    vol.Optional(ATTR_DIRECTION): vol.In(["up", "down"]),
                    vol.Optional(ATTR_STEP): vol.All(vol.Coerce(int), vol.Range(min=1)),
                }
            ),
            _volume_schema,
        ),
        _set_volume,
        False,
    ),
    "set_mute": ({**_ZONE, vol.Required(ATTR_ENABLE): cv.boolean}, _set_mute, False),
    "tuner_get_play_info": ({}, _tuner_get_play_info, True),
    "tuner_get_preset_info": ({**_BAND}, _tuner_get_preset_info, True),
    "tuner_recall_preset": (
        {**_ZONE, **_BAND, **_NUM, vol.Optional(ATTR_SWITCH_TO_TUNER, default=False): cv.boolean},
        _tuner_recall_preset,
        False,
    ),
    "tuner_switch_preset": ({**_DIRECTION}, _tuner_switch_preset, False),
    "tuner_store_preset": ({**_NUM}, _tuner_store_preset, False),
    "tuner_set_band": ({**_BAND}, _tuner_set_band, False),
    "tuner_set_dab_service": ({**_DIRECTION}, _tuner_set_dab_service, False),
    "netusb_get_play_info": ({}, _netusb_get_play_info, True),
    "netusb_get_preset_info": ({}, _netusb_get_preset_info, True),
    "netusb_set_playback": (
        {vol.Required(ATTR_PLAYBACK): vol.In(PLAYBACK_COMMANDS)},
        _netusb_set_playback,
        False,
    ),
    "netusb_recall_preset": ({**_ZONE, **_NUM}, _netusb_recall_preset, False),
}


def _targets(hass: HomeAssistant, call: ServiceCall) -> list[MusicCastRestConfigEntry]:
    entries: list[MusicCastRestConfigEntry] = [
        e
        for e in hass.config_entries.async_loaded_entries(DOMAIN)
        if hasattr(e, "runtime_data")
    ]
    # Targets may be devices, entities, areas, floors or labels; reduce them all to devices.
    referenced = target_helpers.async_extract_referenced_entity_ids(
        hass, target_helpers.TargetSelection(call.data), False
    )
    wanted = set(referenced.referenced_devices)
    ent_reg = er.async_get(hass)
    for entity_id in referenced.referenced | referenced.indirectly_referenced:
        if (item := ent_reg.async_get(entity_id)) and item.device_id:
            wanted.add(item.device_id)
    if wanted:
        selected = [e for e in entries if e.data[CONF_DEVICE_ID] in wanted]
        if not selected:
            raise ServiceValidationError(
                "None of the selected devices or entities has the Yamaha MusicCast REST extension set up"
            )
        return selected
    if len(entries) == 1:
        return entries
    if not entries:
        raise ServiceValidationError(
            "No Yamaha MusicCast REST extension is set up (or it is not loaded)"
        )
    raise ServiceValidationError(
        "More than one MusicCast device is configured; choose a target device"
    )


def _check_supported(entry: MusicCastRestConfigEntry, name: str) -> None:
    """Give a clear error when an action needs a feature the device lacks."""
    data = entry.runtime_data
    if name.startswith("tuner_") and not data.has_tuner:
        raise ServiceValidationError(
            f"'{entry.title}' has no tuner (DAB/FM/AM), so {name} is not available. "
            "Use the netusb_* actions for network sources such as net radio."
        )
    if name.startswith("netusb_") and not data.has_netusb:
        raise ServiceValidationError(
            f"'{entry.title}' has no network (NetUSB) sources, so {name} is not available."
        )


def async_register_services(hass: HomeAssistant) -> None:
    """Register all actions (idempotent)."""
    for name, (fields, handler, read_only) in SERVICES.items():
        if hass.services.has_service(DOMAIN, name):
            continue

        if isinstance(fields, dict):
            schema: Any = vol.Schema({**_TARGET, **fields})
        else:
            schema = fields

        async def _handle(
            call: ServiceCall,
            name: str = name,
            _handler: Handler = handler,
            _ro: bool = read_only,
        ) -> dict[str, Any]:
            results: dict[str, dict[str, Any]] = {}
            for entry in _targets(hass, call):
                data = entry.runtime_data
                _check_supported(entry, name)
                try:
                    results[entry.data[CONF_DEVICE_ID]] = await _handler(
                        data, dict(call.data)
                    )
                except MusicCastApiError as err:
                    raise HomeAssistantError(str(err)) from err
                if not _ro:
                    await data.coordinator.async_request_refresh()
            # One target: return its answer directly; several: keyed by device id.
            if len(results) == 1:
                return next(iter(results.values()))
            return results

        hass.services.async_register(
            DOMAIN,
            name,
            _handle,
            schema=schema,
            supports_response=SupportsResponse.OPTIONAL,
        )

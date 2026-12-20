"""Yamaha MusicCast REST extension.

Adds the receiver's native REST (Yamaha Extended Control) calls to an existing
Yamaha MusicCast device: tuner/DAB presets, input, power, volume, NetUSB, plus
a generic ``call_api`` action. Entities and actions are attached to the same
Home Assistant device as the core MusicCast integration, so they share its name.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.typing import ConfigType

from .api import MusicCastApiError, MusicCastConnectionError, MusicCastRestClient
from .const import (
    CONF_DEFAULT_BAND,
    CONF_DEFAULT_ZONE,
    CONF_DEVICE_ID,
    CONF_HOST,
    DEFAULT_BAND,
    DEFAULT_ZONE,
    DOMAIN,
)
from .coordinator import MusicCastRestCoordinator
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class MusicCastRestData:
    """Runtime data stored on the config entry."""

    client: MusicCastRestClient
    coordinator: MusicCastRestCoordinator
    device_info: DeviceInfo
    device_id: str

    # Live defaults (options can change without recreating the object).
    entry: ConfigEntry

    # Capabilities reported by system/getFeatures
    has_tuner: bool = True
    has_netusb: bool = True
    inputs: list[str] = field(default_factory=list)  # inputs of the default zone
    volume_range: tuple[float, float, float] | None = None  # min, max, step

    @property
    def default_zone(self) -> str:
        return self.entry.options.get(CONF_DEFAULT_ZONE, DEFAULT_ZONE)

    @property
    def default_band(self) -> str:
        return self.entry.options.get(CONF_DEFAULT_BAND, DEFAULT_BAND)


type MusicCastRestConfigEntry = ConfigEntry[MusicCastRestData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions once, independent of config entries."""
    async_register_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: MusicCastRestConfigEntry
) -> bool:
    """Set up the extension for one MusicCast device."""
    device_reg = dr.async_get(hass)
    device = device_reg.async_get(entry.data[CONF_DEVICE_ID])
    if device is None:
        raise ConfigEntryError(
            "The Yamaha MusicCast device this extension belongs to no longer exists"
        )

    host = entry.options.get(CONF_HOST, entry.data[CONF_HOST])
    client = MusicCastRestClient(async_get_clientsession(hass), host)

    # Ask the receiver what it can do: a tuner (DAB/FM/AM) and/or network sources.
    # Speakers such as the MusicCast 20 have no tuner, only NetUSB presets.
    features: dict | None
    try:
        features = await client.get_features()
    except MusicCastConnectionError as err:
        raise ConfigEntryNotReady(str(err)) from err
    except MusicCastApiError as err:
        _LOGGER.debug("system/getFeatures failed, assuming all features: %s", err)
        features = None
    has_tuner = features is None or "tuner" in features
    has_netusb = features is None or "netusb" in features
    # input id -> "tuner" | "netusb" | "none": tells what kind of play info an input has
    input_types = {
        item["id"]: item.get("play_info_type", "none")
        for item in ((features or {}).get("system") or {}).get("input_list", [])
        if isinstance(item, dict) and "id" in item
    }

    zone = entry.options.get(CONF_DEFAULT_ZONE, DEFAULT_ZONE)
    zone_info = next(
        (z for z in (features or {}).get("zone", []) if z.get("id") == zone), {}
    )
    inputs = list(zone_info.get("input_list") or input_types)
    volume_range = None
    for item in zone_info.get("range_step", []):
        if item.get("id") == "volume":
            volume_range = (
                float(item.get("min", 0)),
                float(item.get("max", 100)),
                float(item.get("step", 1)),
            )

    coordinator = MusicCastRestCoordinator(
        hass,
        entry,
        client,
        has_tuner=has_tuner,
        has_netusb=has_netusb,
        input_types=input_types,
    )
    await coordinator.async_config_entry_first_refresh()

    # Attach to the existing MusicCast device => same name prefix, same device page.
    device_reg.async_update_device(device.id, add_config_entry_id=entry.entry_id)

    entry.runtime_data = MusicCastRestData(
        client=client,
        coordinator=coordinator,
        device_info=DeviceInfo(
            identifiers=set(device.identifiers),
            connections=set(device.connections),
        ),
        device_id=device.id,
        entry=entry,
        has_tuner=has_tuner,
        has_netusb=has_netusb,
        inputs=inputs,
        volume_range=volume_range,
    )

    await _async_migrate_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_migrate_entities(
    hass: HomeAssistant, entry: MusicCastRestConfigEntry
) -> None:
    """Entity changes between versions.

    * 0.3: 'Radio preset' became 'DAB radio preset' (new unique id and entity id).
    * 0.5: the Power switch became a Power button; the old switch is removed.
    * 0.6.1: only Net play and Net stop remain; the other net buttons are removed, and
      the 'Net play' that 0.6.0 created disabled by default is switched on.
      (Removing and recreating would not help: the registry restores the disabled state.)
    * 0.7: Mute became a button; the old mute switch is removed.
    """
    registry = er.async_get(hass)
    for key in ("netusb_previous", "netusb_play_pause", "netusb_next", "netusb_pause"):
        if old := registry.async_get_entity_id(
            "button", DOMAIN, f"{entry.entry_id}_{key}_button"
        ):
            registry.async_remove(old)
    play_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_netusb_play_button"
    )
    if (
        play_id
        and (play := registry.async_get(play_id))
        and play.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    ):
        registry.async_update_entity(play_id, disabled_by=None)
    for old_key in ("power_switch", "mute_switch"):
        if old_switch := registry.async_get_entity_id(
            "switch", DOMAIN, f"{entry.entry_id}_{old_key}"
        ):
            registry.async_remove(old_switch)

    @callback
    def _migrate(item: er.RegistryEntry) -> dict[str, str] | None:
        if item.unique_id != f"{entry.entry_id}_radio_preset":
            return None
        update = {"new_unique_id": f"{entry.entry_id}_dab_preset"}
        new_id = item.entity_id.replace("_radio_preset", "_dab_radio_preset")
        if new_id != item.entity_id and registry.async_get(new_id) is None:
            update["new_entity_id"] = new_id
        return update

    await er.async_migrate_entries(hass, entry.entry_id, _migrate)


async def async_unload_entry(
    hass: HomeAssistant, entry: MusicCastRestConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_options_updated(
    hass: HomeAssistant, entry: MusicCastRestConfigEntry
) -> None:
    """Reload when the options (host, defaults, interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)

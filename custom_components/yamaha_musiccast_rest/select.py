"""Select entities that list the receiver's presets and recall one.

* *DAB radio preset* / *FM radio preset*: tuner presets of each band the device supports.
* *Net radio preset*: NetUSB presets (net radio favourites, ...), on devices with
  network sources. This is the one to use on speakers without a tuner.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MusicCastApiError
from .const import CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER, TUNER_PRESET_BANDS
from .coordinator import current_netusb_preset, current_preset
from .entity import MusicCastRestEntity

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MusicCastRestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    entities: list[SelectEntity] = []
    data = entry.runtime_data
    # order: input source, FM presets, DAB presets, net radio presets
    if data.inputs:
        entities.append(MusicCastRestInputSelect(entry))
    if data.has_tuner:
        # bands that answered getPresetInfo; if that could not be probed yet, offer both
        bands = data.coordinator.tuner_bands
        supported = bands if bands is not None else TUNER_PRESET_BANDS
        for band in ("fm", "dab"):
            if band in supported:
                entities.append(MusicCastRestPresetSelect(entry, band))
    if data.has_netusb:
        entities.append(MusicCastRestNetUsbPresetSelect(entry))
    async_add_entities(entities)


def _label(preset: dict[str, Any]) -> str:
    return f"{preset['slot']}: {preset['text']}"


def _slot(option: str) -> int:
    try:
        return int(option.split(":", 1)[0])
    except ValueError as err:
        raise HomeAssistantError(f"Unknown preset: {option}") from err


class MusicCastRestPresetSelect(MusicCastRestEntity, SelectEntity):
    """Tuner presets of one band. Options look like ``1: Joe`` (slot, station name)."""

    def __init__(self, entry: MusicCastRestConfigEntry, band: str) -> None:
        super().__init__(entry, f"{band}_preset")
        self._band = band
        self._attr_translation_key = f"{band}_preset"

    @property
    def _presets(self) -> list[dict[str, Any]]:
        return ((self.coordinator.data or {}).get("presets") or {}).get(self._band, [])

    @property
    def options(self) -> list[str]:
        return [_label(p) for p in self._presets]

    @property
    def current_option(self) -> str | None:
        slot = current_preset(self.coordinator.data, self._band)
        return next((_label(p) for p in self._presets if p["slot"] == slot), None)

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        slot = _slot(option)
        try:
            if self._entry.options.get(CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER):
                await data.client.set_input(data.default_zone, "tuner")
            await data.client.tuner_recall_preset(data.default_zone, self._band, slot)
        except MusicCastApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class MusicCastRestNetUsbPresetSelect(MusicCastRestEntity, SelectEntity):
    """NetUSB presets (net radio favourites, ...)."""

    _attr_translation_key = "netusb_preset"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "netusb_preset")

    @property
    def _presets(self) -> list[dict[str, Any]]:
        return (self.coordinator.data or {}).get("netusb_presets", [])

    @property
    def options(self) -> list[str]:
        return [_label(p) for p in self._presets]

    @property
    def current_option(self) -> str | None:
        slot = current_netusb_preset(self.coordinator.data)
        return next((_label(p) for p in self._presets if p["slot"] == slot), None)

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        try:
            await data.client.netusb_recall_preset(data.default_zone, _slot(option))
        except MusicCastApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class MusicCastRestInputSelect(MusicCastRestEntity, SelectEntity):
    """Input of the default zone (``<zone>/setInput``); options are the receiver's input IDs."""

    _attr_translation_key = "input_source"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "input_select")
        self._attr_options = list(entry.runtime_data.inputs)

    @property
    def current_option(self) -> str | None:
        current = ((self.coordinator.data or {}).get("status") or {}).get("input")
        return current if current in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        await self.async_command(
            data.client.set_input(data.default_zone, option), input=option
        )

"""Select entities that list the receiver's presets and recall one.

* *DAB radio preset* / *FM radio preset*: tuner presets of each band the device supports.
* *Radio preset*: one select for all of them; it follows the active input (tuner -> the
  presets of the tuned band, network input -> the NetUSB presets).
* *Net radio preset*: NetUSB presets (net radio favourites, ...), on devices with
  network sources. This is the one to use on speakers without a tuner.
"""
from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER, TUNER_PRESET_BANDS
from .coordinator import current_netusb_preset, current_preset, radio_source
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
    # order: input source, radio preset, FM presets, DAB presets, net radio presets
    if data.inputs:
        entities.append(MusicCastRestInputSelect(entry))
    if data.has_tuner or data.has_netusb:
        entities.append(MusicCastRestRadioPresetSelect(entry))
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


PENDING_SECONDS = 20  # how long a just-selected option is shown while the device catches up


class _PendingOptionMixin:
    """Show the option the user just picked until the device reports it (or 20 s pass).

    Tuning a station takes a few seconds; without this the select would flip to
    'unknown' until the device has caught up.
    """

    _pending: str | None = None
    _pending_at: float = 0.0

    def _actual_option(self) -> str | None:
        raise NotImplementedError

    @property
    def current_option(self) -> str | None:
        actual = self._actual_option()
        if self._pending is not None:
            if actual == self._pending or time.monotonic() - self._pending_at > PENDING_SECONDS:
                self._pending = None
            else:
                return self._pending
        return actual

    def _set_pending(self, option: str) -> None:
        self._pending = option
        self._pending_at = time.monotonic()
        self.async_write_ha_state()  # type: ignore[attr-defined]


def _label(preset: dict[str, Any]) -> str:
    return f"{preset['slot']}: {preset['text']}"


def _slot(option: str) -> int:
    try:
        return int(option.split(":", 1)[0])
    except ValueError as err:
        raise HomeAssistantError(f"Unknown preset: {option}") from err


class MusicCastRestPresetSelect(_PendingOptionMixin, MusicCastRestEntity, SelectEntity):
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

    def _actual_option(self) -> str | None:
        slot = current_preset(self.coordinator.data, self._band)
        return next((_label(p) for p in self._presets if p["slot"] == slot), None)

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        slot = _slot(option)

        async def _recall() -> dict[str, Any]:
            if self._entry.options.get(CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER):
                await data.client.set_input(data.default_zone, "tuner")
            return await data.client.tuner_recall_preset(data.default_zone, self._band, slot)

        await self.async_command(_recall(), follow_up=True)
        self._set_pending(option)


class MusicCastRestNetUsbPresetSelect(_PendingOptionMixin, MusicCastRestEntity, SelectEntity):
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

    def _actual_option(self) -> str | None:
        slot = current_netusb_preset(self.coordinator.data)
        return next((_label(p) for p in self._presets if p["slot"] == slot), None)

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        await self.async_command(
            data.client.netusb_recall_preset(data.default_zone, _slot(option)),
            follow_up=True,
        )
        self._set_pending(option)


class MusicCastRestRadioPresetSelect(_PendingOptionMixin, MusicCastRestEntity, SelectEntity):
    """One preset select for FM, DAB and net radio, depending on the active input."""

    _attr_translation_key = "radio_preset"
    _pending_source: tuple[str, str | None] | None = None

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "active_radio_preset")  # not "radio_preset": that was the pre-0.3 DAB select

    @property
    def _source(self) -> tuple[str, str | None] | None:
        data = self._entry.runtime_data
        return radio_source(
            self.coordinator.data,
            has_tuner=data.has_tuner,
            has_netusb=data.has_netusb,
            default_band=data.default_band,
        )

    @property
    def _presets(self) -> list[dict[str, Any]]:
        source = self._source
        data = self.coordinator.data or {}
        if source is None:
            return []
        kind, band = source
        if kind == "netusb":
            return data.get("netusb_presets", [])
        return (data.get("presets") or {}).get(band, [])

    @property
    def options(self) -> list[str]:
        return [_label(p) for p in self._presets]

    @property
    def current_option(self) -> str | None:
        # a pick only counts for the presets it was made on (not after the input changed)
        if self._pending is not None and self._pending_source != self._source:
            self._pending = None
        return super().current_option

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        source = self._source
        if source is None:
            return {}
        kind, band = source
        return {"preset_source": band if kind == "tuner" else "net_radio"}

    def _actual_option(self) -> str | None:
        source = self._source
        if source is None:
            return None
        kind, band = source
        data = self.coordinator.data
        slot = current_netusb_preset(data) if kind == "netusb" else current_preset(data, band)
        return next((_label(p) for p in self._presets if p["slot"] == slot), None)

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        source = self._source
        if source is None:
            raise HomeAssistantError("This device has no presets")
        kind, band = source
        slot = _slot(option)

        async def _recall() -> dict[str, Any]:
            if kind == "netusb":
                return await data.client.netusb_recall_preset(data.default_zone, slot)
            if self._entry.options.get(CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER):
                await data.client.set_input(data.default_zone, "tuner")
            return await data.client.tuner_recall_preset(data.default_zone, band, slot)

        await self.async_command(_recall(), follow_up=True)
        self._pending_source = source
        self._set_pending(option)


class MusicCastRestInputSelect(_PendingOptionMixin, MusicCastRestEntity, SelectEntity):
    """Input of the default zone (``<zone>/setInput``); options are the receiver's input IDs."""

    _attr_translation_key = "input_source"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "input_select")
        self._attr_options = list(entry.runtime_data.inputs)

    def _actual_option(self) -> str | None:
        current = ((self.coordinator.data or {}).get("status") or {}).get("input")
        return current if current in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        await self.async_command(
            data.client.set_input(data.default_zone, option), follow_up=True, input=option
        )
        self._set_pending(option)

"""Buttons: power, tuner preset and DAB station next/previous, network playback."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import TUNER_PRESET_BANDS
from .entity import MusicCastRestEntity

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry, MusicCastRestData


@dataclass(frozen=True, kw_only=True)
class MusicCastRestButtonDescription(ButtonEntityDescription):
    press_fn: Callable[[MusicCastRestData], Awaitable[dict[str, Any]]]
    requires: str | None = None  # "tuner" | "dab" | "netusb" | None
    follow_up: bool = False  # re-read the device a few times (tuning takes seconds)


# Order = order in which the entities are created.
BUTTONS: tuple[MusicCastRestButtonDescription, ...] = (
    # <zone>/setPower?power=toggle
    MusicCastRestButtonDescription(
        key="power",
        translation_key="power",
        press_fn=lambda d: d.client.set_power(d.default_zone, "toggle"),
    ),
    # tuner/switchPreset
    MusicCastRestButtonDescription(
        key="tuner_previous_preset",
        follow_up=True,
        translation_key="tuner_previous_preset",
        requires="tuner",
        press_fn=lambda d: d.client.tuner_switch_preset("previous"),
    ),
    MusicCastRestButtonDescription(
        key="tuner_next_preset",
        follow_up=True,
        translation_key="tuner_next_preset",
        requires="tuner",
        press_fn=lambda d: d.client.tuner_switch_preset("next"),
    ),
    # tuner/setDabService (steps through all DAB stations, not only the presets)
    MusicCastRestButtonDescription(
        key="dab_previous_station",
        follow_up=True,
        translation_key="dab_previous_station",
        requires="dab",
        press_fn=lambda d: d.client.tuner_set_dab_service("previous"),
    ),
    MusicCastRestButtonDescription(
        key="dab_next_station",
        follow_up=True,
        translation_key="dab_next_station",
        requires="dab",
        press_fn=lambda d: d.client.tuner_set_dab_service("next"),
    ),
    # netusb/setPlayback (net radio, Spotify, ... : whatever the network source is playing)
    MusicCastRestButtonDescription(
        key="netusb_previous",
        translation_key="netusb_previous",
        requires="netusb",
        follow_up=True,
        press_fn=lambda d: d.client.netusb_set_playback("previous"),
    ),
    MusicCastRestButtonDescription(
        key="netusb_play_pause",
        translation_key="netusb_play_pause",
        requires="netusb",
        follow_up=True,
        press_fn=lambda d: d.client.netusb_set_playback("play_pause"),
    ),
    MusicCastRestButtonDescription(
        key="netusb_stop",
        translation_key="netusb_stop",
        requires="netusb",
        press_fn=lambda d: d.client.netusb_set_playback("stop"),
    ),
    MusicCastRestButtonDescription(
        key="netusb_next",
        translation_key="netusb_next",
        requires="netusb",
        follow_up=True,
        press_fn=lambda d: d.client.netusb_set_playback("next"),
    ),
    # separate play / pause: disabled by default, enable them in the entity settings
    MusicCastRestButtonDescription(
        key="netusb_play",
        translation_key="netusb_play",
        requires="netusb",
        follow_up=True,
        entity_registry_enabled_default=False,
        press_fn=lambda d: d.client.netusb_set_playback("play"),
    ),
    MusicCastRestButtonDescription(
        key="netusb_pause",
        translation_key="netusb_pause",
        requires="netusb",
        entity_registry_enabled_default=False,
        press_fn=lambda d: d.client.netusb_set_playback("pause"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MusicCastRestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = entry.runtime_data
    allowed: set[str | None] = {None}
    if data.has_netusb:
        allowed.add("netusb")
    if data.has_tuner:
        allowed.add("tuner")
        bands = data.coordinator.tuner_bands
        if "dab" in (bands if bands is not None else TUNER_PRESET_BANDS):
            allowed.add("dab")
    async_add_entities(
        MusicCastRestButton(entry, desc) for desc in BUTTONS if desc.requires in allowed
    )


class MusicCastRestButton(MusicCastRestEntity, ButtonEntity):
    entity_description: MusicCastRestButtonDescription

    def __init__(
        self,
        entry: MusicCastRestConfigEntry,
        description: MusicCastRestButtonDescription,
    ) -> None:
        super().__init__(entry, f"{description.key}_button")
        self.entity_description = description

    async def async_press(self) -> None:
        await self.async_command(
            self.entity_description.press_fn(self._entry.runtime_data),
            follow_up=self.entity_description.follow_up,
        )

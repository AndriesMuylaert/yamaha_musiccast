"""Switches: power and mute of the default zone."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import MusicCastRestEntity

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MusicCastRestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([MusicCastRestPowerSwitch(entry), MusicCastRestMuteSwitch(entry)])


class MusicCastRestPowerSwitch(MusicCastRestEntity, SwitchEntity):
    """On = powered on, off = standby (``<zone>/setPower``)."""

    _attr_translation_key = "power"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "power_switch")

    @property
    def is_on(self) -> bool | None:
        power = ((self.coordinator.data or {}).get("status") or {}).get("power")
        return None if power is None else power == "on"

    async def async_turn_on(self, **kwargs: Any) -> None:
        data = self._entry.runtime_data
        await self.async_command(data.client.set_power(data.default_zone, "on"), power="on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        data = self._entry.runtime_data
        await self.async_command(
            data.client.set_power(data.default_zone, "standby"), power="standby"
        )


class MusicCastRestMuteSwitch(MusicCastRestEntity, SwitchEntity):
    """``<zone>/setMute``."""

    _attr_translation_key = "mute"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "mute_switch")

    @property
    def is_on(self) -> bool | None:
        muted = ((self.coordinator.data or {}).get("status") or {}).get("mute")
        return muted if isinstance(muted, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        data = self._entry.runtime_data
        await self.async_command(data.client.set_mute(data.default_zone, True), mute=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        data = self._entry.runtime_data
        await self.async_command(data.client.set_mute(data.default_zone, False), mute=False)

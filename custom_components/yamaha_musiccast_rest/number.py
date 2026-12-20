"""Volume of the default zone (``<zone>/setVolume``), in the receiver's own steps."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberEntity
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
    async_add_entities([MusicCastRestVolume(entry)])


class MusicCastRestVolume(MusicCastRestEntity, NumberEntity):
    _attr_translation_key = "volume"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "volume_number")

    @property
    def _status(self) -> dict:
        return (self.coordinator.data or {}).get("status") or {}

    @property
    def native_min_value(self) -> float:
        rng = self._entry.runtime_data.volume_range
        return rng[0] if rng else 0.0

    @property
    def native_max_value(self) -> float:
        rng = self._entry.runtime_data.volume_range
        if rng:
            return rng[1]
        max_volume = self._status.get("max_volume")
        return float(max_volume) if isinstance(max_volume, (int, float)) else 100.0

    @property
    def native_step(self) -> float:
        rng = self._entry.runtime_data.volume_range
        return rng[2] if rng else 1.0

    @property
    def native_value(self) -> float | None:
        volume = self._status.get("volume")
        return float(volume) if isinstance(volume, (int, float)) else None

    async def async_set_native_value(self, value: float) -> None:
        data = self._entry.runtime_data
        await self.async_command(
            data.client.set_volume(data.default_zone, int(value)), volume=int(value)
        )

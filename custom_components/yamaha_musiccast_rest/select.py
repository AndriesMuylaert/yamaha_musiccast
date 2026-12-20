"""Select entity that lists the receiver's tuner presets and recalls one."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MusicCastApiError
from .const import CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER
from .coordinator import current_preset
from .entity import MusicCastRestEntity

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MusicCastRestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([MusicCastRestPresetSelect(entry)])


class MusicCastRestPresetSelect(MusicCastRestEntity, SelectEntity):
    """Options look like ``1: Joe`` (slot number and the receiver's station name)."""

    _attr_translation_key = "radio_preset"

    def __init__(self, entry: MusicCastRestConfigEntry) -> None:
        super().__init__(entry, "radio_preset")

    @property
    def _presets(self) -> list[dict]:
        return (self.coordinator.data or {}).get("presets", [])

    @property
    def options(self) -> list[str]:
        return [f"{p['slot']}: {p['text']}" for p in self._presets]

    @property
    def current_option(self) -> str | None:
        slot = current_preset(self.coordinator.data)
        for preset in self._presets:
            if preset["slot"] == slot:
                return f"{preset['slot']}: {preset['text']}"
        return None

    async def async_select_option(self, option: str) -> None:
        data = self._entry.runtime_data
        try:
            slot = int(option.split(":", 1)[0])
        except ValueError as err:
            raise HomeAssistantError(f"Unknown preset: {option}") from err

        band = (self.coordinator.data or {}).get("preset_band") or data.default_band
        try:
            if self._entry.options.get(CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER):
                await data.client.set_input(data.default_zone, "tuner")
            await data.client.tuner_recall_preset(data.default_zone, band, slot)
        except MusicCastApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

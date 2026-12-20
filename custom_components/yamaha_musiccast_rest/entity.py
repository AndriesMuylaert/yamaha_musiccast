"""Shared base entity."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import MusicCastRestCoordinator

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry


class MusicCastRestEntity(CoordinatorEntity[MusicCastRestCoordinator]):
    """Entity on the *existing* MusicCast device (same device name prefix)."""

    _attr_has_entity_name = True

    def __init__(self, entry: MusicCastRestConfigEntry, key: str) -> None:
        super().__init__(entry.runtime_data.coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = entry.runtime_data.device_info

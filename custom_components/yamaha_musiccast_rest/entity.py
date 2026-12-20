"""Shared base entity."""
from __future__ import annotations

from collections.abc import Awaitable
from typing import TYPE_CHECKING, Any

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import MusicCastApiError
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

    async def async_command(
        self,
        call: Awaitable[dict[str, Any]],
        *,
        follow_up: bool = False,
        **status_changes: Any,
    ) -> None:
        """Send a command, show its effect at once, then confirm with a refresh."""
        try:
            await call
        except MusicCastApiError as err:
            raise HomeAssistantError(str(err)) from err
        if status_changes:
            self.coordinator.apply_status(**status_changes)
        await self.coordinator.async_request_refresh()
        if follow_up:
            self.coordinator.schedule_follow_up_refreshes()

"""Data coordinator: polls the tuner state and the preset list."""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MusicCastApiError, MusicCastConnectionError, MusicCastRestClient
from .const import (
    CONF_DEFAULT_BAND,
    CONF_SCAN_INTERVAL,
    DEFAULT_BAND,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    PRESET_REFRESH_SECONDS,
)

_LOGGER = logging.getLogger(__name__)


def parse_presets(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn ``tuner/getPresetInfo`` into ``[{slot, text, band, number}]``.

    The slot is the 1-based position in the receiver's list, which is the value
    ``tuner/recallPreset`` expects as ``num``. Empty slots are skipped.
    """
    presets: list[dict[str, Any]] = []
    for slot, item in enumerate(info.get("preset_info", []), start=1):
        text = (item.get("text") or "").strip()
        band = item.get("band")
        if not text or band in (None, "unknown"):
            continue
        presets.append(
            {"slot": slot, "text": text, "band": band, "number": item.get("number")}
        )
    return presets


def current_preset(data: dict[str, Any] | None) -> int | None:
    """Best guess of the preset slot that is playing right now."""
    if not data:
        return None
    play = data.get("play") or {}
    band = play.get("band")
    if not band or band != data.get("preset_band"):
        return None
    block = play.get(band) if isinstance(play.get(band), dict) else {}

    label = (block.get("service_label") or "").strip().casefold()
    if label:
        for preset in data.get("presets", []):
            if preset["text"].casefold() == label:
                return preset["slot"]

    reported = block.get("preset")
    if isinstance(reported, int) and reported > 0:
        return reported
    return None


class MusicCastRestCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls ``tuner/getPlayInfo`` (and the preset list now and then)."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: MusicCastRestClient
    ) -> None:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self._presets: list[dict[str, Any]] = []
        self._presets_band: str | None = None
        self._presets_read_at: float | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        band = self.config_entry.options.get(CONF_DEFAULT_BAND, DEFAULT_BAND)

        try:
            play = await self.client.tuner_get_play_info()
        except MusicCastConnectionError as err:
            raise UpdateFailed(str(err)) from err
        except MusicCastApiError as err:
            # Receiver reachable but no tuner state (e.g. no tuner, or guarded).
            _LOGGER.debug("tuner/getPlayInfo failed: %s", err)
            play = {}

        stale = (
            self._presets_read_at is None
            or self._presets_band != band
            or time.monotonic() - self._presets_read_at > PRESET_REFRESH_SECONDS
        )
        if stale:
            try:
                info = await self.client.tuner_get_preset_info(band)
                self._presets = parse_presets(info)
                self._presets_band = band
                self._presets_read_at = time.monotonic()
            except MusicCastConnectionError as err:
                raise UpdateFailed(str(err)) from err
            except MusicCastApiError as err:
                _LOGGER.debug("tuner/getPresetInfo(%s) failed: %s", band, err)
                self._presets_read_at = time.monotonic()  # do not hammer the receiver

        return {
            "play": play,
            "presets": self._presets,
            "preset_band": self._presets_band,
        }

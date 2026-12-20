"""Data coordinator: polls the tuner / NetUSB state and the preset lists."""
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
    """Turn ``getPresetInfo`` (tuner or netusb) into ``[{slot, text, band, number}]``.

    The slot is the 1-based position in the receiver's list, which is the value
    ``recallPreset`` expects as ``num``. Empty slots are skipped.
    """
    presets: list[dict[str, Any]] = []
    for slot, item in enumerate(info.get("preset_info", []), start=1):
        text = (item.get("text") or "").strip()
        # tuner presets carry a "band", netusb presets an "input"
        kind = item.get("band") or item.get("input")
        if not text or kind in (None, "unknown"):
            continue
        presets.append(
            {"slot": slot, "text": text, "band": kind, "number": item.get("number")}
        )
    return presets


def current_preset(data: dict[str, Any] | None) -> int | None:
    """Best guess of the tuner preset slot that is playing right now."""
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


def current_netusb_preset(data: dict[str, Any] | None) -> int | None:
    """Preset slot whose name equals the playing track, album or artist."""
    if not data:
        return None
    play = data.get("netusb_play") or {}
    names = {
        str(play.get(key)).strip().casefold()
        for key in ("track", "album", "artist")
        if play.get(key)
    }
    if not names:
        return None
    for preset in data.get("netusb_presets", []):
        if preset["text"].casefold() in names:
            return preset["slot"]
    return None


class MusicCastRestCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the tuner and/or NetUSB state, depending on what the device has."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: MusicCastRestClient,
        *,
        has_tuner: bool,
        has_netusb: bool,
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
        self.has_tuner = has_tuner
        self.has_netusb = has_netusb
        self._presets: list[dict[str, Any]] = []
        self._presets_band: str | None = None
        self._presets_read_at: float | None = None
        self._netusb_presets: list[dict[str, Any]] = []
        self._netusb_presets_read_at: float | None = None

    @staticmethod
    def _stale(read_at: float | None) -> bool:
        return read_at is None or time.monotonic() - read_at > PRESET_REFRESH_SECONDS

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            play = await self._async_update_tuner() if self.has_tuner else {}
            netusb_play = await self._async_update_netusb() if self.has_netusb else {}
        except MusicCastConnectionError as err:
            raise UpdateFailed(str(err)) from err

        return {
            "play": play,
            "presets": self._presets,
            "preset_band": self._presets_band,
            "netusb_play": netusb_play,
            "netusb_presets": self._netusb_presets,
        }

    async def _async_update_tuner(self) -> dict[str, Any]:
        band = self.config_entry.options.get(CONF_DEFAULT_BAND, DEFAULT_BAND)
        try:
            play = await self.client.tuner_get_play_info()
        except MusicCastConnectionError:
            raise
        except MusicCastApiError as err:
            _LOGGER.debug("tuner/getPlayInfo failed: %s", err)
            play = {}

        if self._stale(self._presets_read_at) or self._presets_band != band:
            try:
                info = await self.client.tuner_get_preset_info(band)
                self._presets = parse_presets(info)
                self._presets_band = band
            except MusicCastConnectionError:
                raise
            except MusicCastApiError as err:
                _LOGGER.debug("tuner/getPresetInfo(%s) failed: %s", band, err)
            self._presets_read_at = time.monotonic()  # also after errors: no hammering
        return play

    async def _async_update_netusb(self) -> dict[str, Any]:
        try:
            play = await self.client.netusb_get_play_info()
        except MusicCastConnectionError:
            raise
        except MusicCastApiError as err:
            _LOGGER.debug("netusb/getPlayInfo failed: %s", err)
            play = {}

        if self._stale(self._netusb_presets_read_at):
            try:
                info = await self.client.netusb_get_preset_info()
                self._netusb_presets = parse_presets(info)
            except MusicCastConnectionError:
                raise
            except MusicCastApiError as err:
                _LOGGER.debug("netusb/getPresetInfo failed: %s", err)
            self._netusb_presets_read_at = time.monotonic()
        return play

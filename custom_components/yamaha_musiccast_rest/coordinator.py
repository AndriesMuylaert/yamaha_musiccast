"""Data coordinator: status, tuner / NetUSB play info and the preset lists."""
from __future__ import annotations

import logging
import time
from collections.abc import Awaitable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MusicCastApiError, MusicCastConnectionError, MusicCastRestClient
from .const import (
    CONF_DEFAULT_ZONE,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_ZONE,
    DOMAIN,
    PRESET_REFRESH_SECONDS,
    TUNER_PRESET_BANDS,
)

_LOGGER = logging.getLogger(__name__)

# response_code 3/4 or HTTP 400/404: the device does not know that call/parameter.
UNSUPPORTED_CODES = {3, 4, 400, 404}

# seconds after a command at which the state is read again
FOLLOW_UP_DELAYS = (2, 5, 10)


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


def active_block(data: dict[str, Any]) -> dict[str, Any]:
    """The part of ``tuner/getPlayInfo`` for the active band (``dab``/``fm``/...)."""
    play = data.get("play") or {}
    block = play.get(play.get("band"))
    return block if isinstance(block, dict) else {}


def current_preset(data: dict[str, Any] | None, band: str | None = None) -> int | None:
    """Best guess of the tuner preset slot that is playing now (for ``band``)."""
    if not data:
        return None
    play = data.get("play") or {}
    band = band or play.get("band")
    if not band or play.get("band") != band:
        return None
    block = play.get(band) if isinstance(play.get(band), dict) else {}

    # Names first: DAB presets carry the station name, so this is reliable.
    labels = {
        str(value).strip().casefold()
        for value in (
            block.get("service_label"),
            (play.get("rds") or {}).get("program_service") if band == "fm" else None,
        )
        if value
    }
    for preset in (data.get("presets") or {}).get(band, []):
        if preset["text"].casefold() in labels:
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


def radio_source(
    data: dict[str, Any] | None, *, has_tuner: bool, has_netusb: bool, default_band: str
) -> tuple[str, str | None] | None:
    """Which presets the combined *Radio preset* select shows: ``("tuner", band)`` or ``("netusb", None)``.

    It follows the active input: a tuner input shows the presets of the band that is
    tuned (``default_band`` when the tuner is not playing), a network input the NetUSB
    presets. On any other input (HDMI, ...) it shows what the device can recall: the
    tuner presets of the default band, or the NetUSB presets on a device without tuner.
    """
    data = data or {}
    current = (data.get("status") or {}).get("input")
    kind = (data.get("input_types") or {}).get(current)
    if kind == "tuner" and has_tuner:
        play_band = (data.get("play") or {}).get("band")
        presets = data.get("presets") or {}
        return "tuner", play_band if play_band in presets else default_band
    if kind == "netusb" and has_netusb:
        return "netusb", None
    if has_tuner:
        return "tuner", default_band
    if has_netusb:
        return "netusb", None
    return None


class MusicCastRestCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls what the device supports; one failing endpoint never marks it offline."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: MusicCastRestClient,
        *,
        has_tuner: bool,
        has_netusb: bool,
        input_types: dict[str, str],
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
        self.input_types = input_types
        # Tuner bands that answer getPresetInfo; None until probed successfully.
        self.tuner_bands: list[str] | None = None
        self._presets: dict[str, list[dict[str, Any]]] = {}
        self._presets_read_at: dict[str, float] = {}
        self._netusb_presets: list[dict[str, Any]] = []
        self._netusb_presets_read_at: float | None = None
        self._device_info: dict[str, Any] = {}
        self._follow_ups: list[CALLBACK_TYPE] = []

    def schedule_follow_up_refreshes(self, delays: tuple[float, ...] = FOLLOW_UP_DELAYS) -> None:
        """Re-read the device a few times after a command that takes a while.

        Tuning a DAB station or switching input takes seconds, so the answer right after
        the command is still the old state. ``async_refresh`` is used on purpose: the
        debounced ``async_request_refresh`` would merge these calls into one late one.
        """
        for handle in self._follow_ups:
            handle()
        self._follow_ups = [
            async_call_later(self.hass, delay, self._async_follow_up) for delay in delays
        ]

    async def _async_follow_up(self, _now: Any) -> None:
        await self.async_refresh()

    async def async_shutdown(self) -> None:
        for handle in self._follow_ups:
            handle()
        self._follow_ups = []
        await super().async_shutdown()

    def apply_status(self, **changes: Any) -> None:
        """Show a just-sent command right away (the next poll confirms it)."""
        if not self.data:
            return
        status = {**(self.data.get("status") or {}), **changes}
        self.async_set_updated_data({**self.data, "status": status})

    @staticmethod
    def _stale(read_at: float | None) -> bool:
        return read_at is None or time.monotonic() - read_at > PRESET_REFRESH_SECONDS

    @staticmethod
    async def _optional(call: Awaitable[dict[str, Any]], what: str) -> dict[str, Any]:
        """Await ``call``; an error *answer* from the device gives ``{}``."""
        try:
            return await call
        except MusicCastConnectionError:
            raise
        except MusicCastApiError as err:
            _LOGGER.debug("%s failed: %s", what, err)
            return {}

    async def _async_update_data(self) -> dict[str, Any]:
        zone = self.config_entry.options.get(CONF_DEFAULT_ZONE, DEFAULT_ZONE)
        try:
            if not self._device_info:
                self._device_info = await self._optional(
                    self.client.get_device_info(), "system/getDeviceInfo"
                )
            status = await self._optional(
                self.client.get_status(zone), f"{zone}/getStatus"
            )
            play = await self._async_update_tuner() if self.has_tuner else {}
            netusb_play = await self._async_update_netusb() if self.has_netusb else {}
        except MusicCastConnectionError as err:
            raise UpdateFailed(str(err)) from err

        return {
            "device_info": self._device_info,
            "status": status,
            "play": play,
            "presets": {band: list(items) for band, items in self._presets.items()},
            "netusb_play": netusb_play,
            "netusb_presets": self._netusb_presets,
            "input_types": self.input_types,
        }

    async def _async_update_tuner(self) -> dict[str, Any]:
        play = await self._optional(self.client.tuner_get_play_info(), "tuner/getPlayInfo")

        probing = self.tuner_bands is None
        bands = list(TUNER_PRESET_BANDS) if probing else self.tuner_bands
        supported: list[str] = []
        transient_error = False
        for band in bands:
            if not probing and not self._stale(self._presets_read_at.get(band)):
                continue
            try:
                info = await self.client.tuner_get_preset_info(band)
            except MusicCastConnectionError:
                raise
            except MusicCastApiError as err:
                if err.code in UNSUPPORTED_CODES:
                    _LOGGER.debug("Tuner band %s not supported: %s", band, err)
                else:
                    transient_error = True
                    _LOGGER.debug("tuner/getPresetInfo(%s) failed: %s", band, err)
                continue
            self._presets[band] = parse_presets(info)
            self._presets_read_at[band] = time.monotonic()
            supported.append(band)

        # Only remember the probe result when no band failed for a transient reason
        # (e.g. receiver busy), otherwise probe again at the next refresh.
        if probing and not transient_error:
            self.tuner_bands = supported
        return play

    async def _async_update_netusb(self) -> dict[str, Any]:
        play = await self._optional(
            self.client.netusb_get_play_info(), "netusb/getPlayInfo"
        )
        if self._stale(self._netusb_presets_read_at):
            info = await self._optional(
                self.client.netusb_get_preset_info(), "netusb/getPresetInfo"
            )
            if info:
                self._netusb_presets = parse_presets(info)
            self._netusb_presets_read_at = time.monotonic()
        return play

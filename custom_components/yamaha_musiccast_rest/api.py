"""Small async client for the Yamaha Extended Control (MusicCast) REST API."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import aiohttp

from .const import API_BASE_PATH, REQUEST_TIMEOUT

_LOGGER = logging.getLogger(__name__)

# Only plain API paths such as "tuner/getPlayInfo" are accepted.
_PATH_RE = re.compile(r"^[A-Za-z0-9_]+(/[A-Za-z0-9_]+)*$")

RESPONSE_CODES: dict[int, str] = {
    1: "initializing",
    2: "internal error",
    3: "invalid request (unknown command)",
    4: "invalid parameter (out of range, invalid characters, ...)",
    5: "guarded (unable to setup in current status)",
    6: "time out",
    99: "firmware updating",
}


class MusicCastApiError(Exception):
    """The receiver answered, but with an error (or with something unexpected)."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class MusicCastConnectionError(MusicCastApiError):
    """The receiver could not be reached."""


def _format(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class MusicCastRestClient:
    """Thin wrapper around ``http://<host>/YamahaExtendedControl/v1/...``."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        self._session = session
        self.host = host
        self._base = f"http://{host}{API_BASE_PATH}"

    # ------------------------------------------------------------------ core
    async def async_request(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        check: bool = True,
    ) -> dict[str, Any]:
        """GET ``path`` and return the decoded JSON.

        With ``check`` (default) a non-zero ``response_code`` raises
        :class:`MusicCastApiError`.
        """
        path = path.strip().strip("/")
        if not _PATH_RE.match(path):
            raise MusicCastApiError(f"Invalid API path: {path!r}")

        query = {k: _format(v) for k, v in (params or {}).items() if v is not None}
        url = f"{self._base}{path}"
        _LOGGER.debug("GET %s %s", url, query)

        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self._session.get(url, params=query) as resp:
                    resp.raise_for_status()
                    data = await resp.json(content_type=None)
        except aiohttp.ClientResponseError as err:
            # The device is reachable but refuses the call (e.g. HTTP 404 for an
            # endpoint it does not have). That is *not* "device offline".
            raise MusicCastApiError(
                f"{self.host} answered HTTP {err.status} for {path}", err.status
            ) from err
        except (TimeoutError, aiohttp.ClientError) as err:
            raise MusicCastConnectionError(
                f"Cannot reach {self.host}: {err}"
            ) from err
        except ValueError as err:
            raise MusicCastApiError(f"{self.host} returned invalid JSON") from err

        if not isinstance(data, dict):
            raise MusicCastApiError(f"{self.host} returned an unexpected response")

        code = data.get("response_code", 0)
        if check and code != 0:
            meaning = RESPONSE_CODES.get(code, "unknown error")
            raise MusicCastApiError(
                f"{path} failed with response_code {code} ({meaning})", code
            )
        return data

    # ---------------------------------------------------------------- system
    async def get_device_info(self) -> dict[str, Any]:
        return await self.async_request("system/getDeviceInfo")

    async def get_features(self) -> dict[str, Any]:
        return await self.async_request("system/getFeatures")

    # ------------------------------------------------------------- main zone
    async def get_status(self, zone: str) -> dict[str, Any]:
        return await self.async_request(f"{zone}/getStatus")

    async def set_power(self, zone: str, power: str) -> dict[str, Any]:
        return await self.async_request(f"{zone}/setPower", {"power": power})

    async def set_input(self, zone: str, input_id: str) -> dict[str, Any]:
        return await self.async_request(f"{zone}/setInput", {"input": input_id})

    async def set_volume(
        self, zone: str, volume: int | str, step: int | None = None
    ) -> dict[str, Any]:
        return await self.async_request(
            f"{zone}/setVolume", {"volume": volume, "step": step}
        )

    async def set_mute(self, zone: str, enable: bool) -> dict[str, Any]:
        return await self.async_request(f"{zone}/setMute", {"enable": enable})

    # ----------------------------------------------------------------- tuner
    async def tuner_get_play_info(self) -> dict[str, Any]:
        return await self.async_request("tuner/getPlayInfo")

    async def tuner_get_preset_info(self, band: str) -> dict[str, Any]:
        return await self.async_request("tuner/getPresetInfo", {"band": band})

    async def tuner_recall_preset(
        self, zone: str, band: str, num: int
    ) -> dict[str, Any]:
        return await self.async_request(
            "tuner/recallPreset", {"zone": zone, "band": band, "num": num}
        )

    async def tuner_switch_preset(self, direction: str) -> dict[str, Any]:
        return await self.async_request("tuner/switchPreset", {"dir": direction})

    async def tuner_store_preset(self, num: int) -> dict[str, Any]:
        return await self.async_request("tuner/storePreset", {"num": num})

    async def tuner_set_band(self, band: str) -> dict[str, Any]:
        return await self.async_request("tuner/setBand", {"band": band})

    async def tuner_set_dab_service(self, direction: str) -> dict[str, Any]:
        return await self.async_request("tuner/setDabService", {"dir": direction})

    # ---------------------------------------------------------------- netusb
    async def netusb_get_play_info(self) -> dict[str, Any]:
        return await self.async_request("netusb/getPlayInfo")

    async def netusb_get_preset_info(self) -> dict[str, Any]:
        return await self.async_request("netusb/getPresetInfo")

    async def netusb_set_playback(self, playback: str) -> dict[str, Any]:
        return await self.async_request("netusb/setPlayback", {"playback": playback})

    async def netusb_recall_preset(self, zone: str, num: int) -> dict[str, Any]:
        return await self.async_request(
            "netusb/recallPreset", {"zone": zone, "num": num}
        )

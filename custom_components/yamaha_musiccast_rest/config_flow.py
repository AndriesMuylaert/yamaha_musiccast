"""Config flow: pick an existing MusicCast device, then the receiver's IP address."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MusicCastApiError, MusicCastRestClient
from .const import (
    BANDS,
    CONF_DEFAULT_BAND,
    CONF_DEFAULT_ZONE,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_SCAN_INTERVAL,
    CONF_SWITCH_TO_TUNER,
    DEFAULT_BAND,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SWITCH_TO_TUNER,
    DEFAULT_ZONE,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    MUSICCAST_DOMAIN,
    ZONES,
)

_LOGGER = logging.getLogger(__name__)


def _dropdown(options: list[str]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options, mode=selector.SelectSelectorMode.DROPDOWN
        )
    )


def _connection_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
            vol.Required(
                CONF_DEFAULT_ZONE, default=defaults.get(CONF_DEFAULT_ZONE, DEFAULT_ZONE)
            ): _dropdown(ZONES),
            vol.Required(
                CONF_DEFAULT_BAND, default=defaults.get(CONF_DEFAULT_BAND, DEFAULT_BAND)
            ): _dropdown(BANDS),
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_SWITCH_TO_TUNER,
                default=defaults.get(CONF_SWITCH_TO_TUNER, DEFAULT_SWITCH_TO_TUNER),
            ): bool,
        }
    )


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    """Normalise the form values (selectors return floats for numbers)."""
    cleaned = dict(user_input)
    cleaned[CONF_HOST] = str(cleaned[CONF_HOST]).strip()
    cleaned[CONF_SCAN_INTERVAL] = int(cleaned[CONF_SCAN_INTERVAL])
    return cleaned


async def _validate(hass, host: str) -> str | None:
    """Return an error key, or None when the receiver answers."""
    if not host or "/" in host or " " in host:
        return "invalid_host"
    try:
        await MusicCastRestClient(async_get_clientsession(hass), host).get_device_info()
    except MusicCastApiError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error while contacting %s", host)
        return "unknown"
    return None


class MusicCastRestConfigFlow(ConfigFlow, domain=DOMAIN):
    """Two steps: choose the MusicCast device, then host and defaults."""

    VERSION = 1

    def __init__(self) -> None:
        self._device_id: str | None = None
        self._device_name: str = ""
        self._default_host: str = ""

    def _musiccast_host(self, device: dr.DeviceEntry) -> str:
        """IP address already configured in the core MusicCast integration."""
        for entry_id in device.config_entries:
            entry = self.hass.config_entries.async_get_entry(entry_id)
            if entry and entry.domain == MUSICCAST_DOMAIN:
                return str(entry.data.get(CONF_HOST, ""))
        return ""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if not self.hass.config_entries.async_entries(MUSICCAST_DOMAIN):
            return self.async_abort(reason="no_musiccast")

        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            await self.async_set_unique_id(device_id)
            self._abort_if_unique_id_configured()

            device = dr.async_get(self.hass).async_get(device_id)
            if device is None:
                return self.async_abort(reason="unknown_device")
            self._device_id = device_id
            self._device_name = device.name_by_user or device.name or "MusicCast"
            self._default_host = self._musiccast_host(device)
            return await self.async_step_connection()

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): selector.DeviceSelector(
                    selector.DeviceSelectorConfig(integration=MUSICCAST_DOMAIN)
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            error = await _validate(self.hass, data[CONF_HOST])
            if error is None:
                return self.async_create_entry(
                    title=f"{self._device_name} REST extension",
                    data={CONF_DEVICE_ID: self._device_id, CONF_HOST: data[CONF_HOST]},
                    options=data,
                )
            errors["base"] = error

        defaults = user_input or {CONF_HOST: self._default_host}
        return self.async_show_form(
            step_id="connection",
            data_schema=_connection_schema(defaults),
            description_placeholders={"device": self._device_name},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MusicCastRestOptionsFlow()


class MusicCastRestOptionsFlow(OptionsFlow):
    """Change the IP address, the defaults and the poll interval later on."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            error = await _validate(self.hass, data[CONF_HOST])
            if error is None:
                return self.async_create_entry(data=data)
            errors["base"] = error

        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_connection_schema(user_input or current),
            errors=errors,
        )

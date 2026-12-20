"""Sensors: device info, zone status, now playing, tuner and NetUSB play info."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import active_block, current_preset
from .entity import MusicCastRestEntity

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry


def _clean(value: Any) -> Any:
    """Empty strings (the device's way of saying 'nothing') become None."""
    if isinstance(value, str):
        value = value.strip()
    return value or None if not isinstance(value, (int, float)) else value


# --------------------------------------------------------------------- tuner
def _station(data: dict[str, Any]) -> str | None:
    play = data.get("play") or {}
    block = active_block(data)
    if label := block.get("service_label"):
        return str(label).strip()
    if ps := (play.get("rds") or {}).get("program_service"):
        return str(ps).strip()
    if (freq := block.get("freq")) is not None:
        return str(freq)
    return None


def _station_attrs(data: dict[str, Any], host: str) -> dict[str, Any]:
    block = active_block(data)
    keys = (
        "ensemble_label",
        "dls",
        "freq",
        "bit_rate",
        "quality",
        "audio_mode",
        "category",
        "status",
    )
    attrs = {k: block[k] for k in keys if k in block}
    if rds := (data.get("play") or {}).get("rds"):
        attrs["rds"] = rds
    return attrs


def _preset_attrs(data: dict[str, Any], host: str) -> dict[str, Any]:
    band = (data.get("play") or {}).get("band")
    return {
        "reported_by_receiver": active_block(data).get("preset"),
        "preset_band": band,
        "presets": {
            p["slot"]: p["text"] for p in (data.get("presets") or {}).get(band, [])
        },
    }


# ----------------------------------------------------------------- now playing
def _source_type(data: dict[str, Any]) -> str | None:
    """'tuner', 'netusb' or 'none' for the input that is selected right now."""
    status_input = (data.get("status") or {}).get("input")
    types = data.get("input_types") or {}
    if status_input in types:
        return types[status_input]
    if not types and status_input:  # features unknown: best guess
        return "tuner" if status_input == "tuner" else "netusb"
    return None


def _now_playing(data: dict[str, Any]) -> str | None:
    kind = _source_type(data)
    if kind == "tuner":
        return _station(data)
    if kind == "netusb":
        play = data.get("netusb_play") or {}
        parts = [_clean(play.get("artist")), _clean(play.get("track"))]
        text = " - ".join(str(p) for p in parts if p)
        return text or _clean(play.get("album"))
    return None


def _now_playing_attrs(data: dict[str, Any], host: str) -> dict[str, Any]:
    kind = _source_type(data)
    attrs: dict[str, Any] = {
        "source": (data.get("status") or {}).get("input"),
        "source_type": kind,
    }
    if kind == "tuner":
        attrs["band"] = (data.get("play") or {}).get("band")
        attrs.update(_station_attrs(data, host))
    elif kind == "netusb":
        play = data.get("netusb_play") or {}
        for key in ("artist", "album", "track", "playback", "play_time", "total_time"):
            if key in play:
                attrs[key] = play[key]
        if art := play.get("albumart_url"):
            attrs["albumart_url"] = f"http://{host}{art}" if art.startswith("/") else art
    return attrs


@dataclass(frozen=True, kw_only=True)
class MusicCastRestSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any], str], dict[str, Any]] | None = None
    requires: str | None = None  # "tuner" | "netusb" | None


def _status(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda d: _clean((d.get("status") or {}).get(key))


def _netusb(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda d: _clean((d.get("netusb_play") or {}).get(key))


SENSORS: tuple[MusicCastRestSensorDescription, ...] = (
    # --- system/getDeviceInfo (static) -------------------------------------
    MusicCastRestSensorDescription(
        key="model",
        translation_key="model",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _clean((d.get("device_info") or {}).get("model_name")),
        attrs_fn=lambda d, h: {
            k: v for k, v in (d.get("device_info") or {}).items() if k != "model_name"
        },
    ),
    MusicCastRestSensorDescription(
        key="firmware_version",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _clean((d.get("device_info") or {}).get("system_version")),
    ),
    MusicCastRestSensorDescription(
        key="api_version",
        translation_key="api_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _clean((d.get("device_info") or {}).get("api_version")),
    ),
    # --- <zone>/getStatus --------------------------------------------------
    MusicCastRestSensorDescription(
        key="power",
        translation_key="power",
        value_fn=_status("power"),
    ),
    MusicCastRestSensorDescription(
        key="input",
        translation_key="input",
        value_fn=_status("input"),
        attrs_fn=lambda d, h: dict(d.get("status") or {}),
    ),
    MusicCastRestSensorDescription(
        key="volume_level",
        translation_key="volume_level",
        value_fn=_status("volume"),
        attrs_fn=lambda d, h: {
            k: (d.get("status") or {}).get(k)
            for k in ("max_volume", "mute", "actual_volume")
            if k in (d.get("status") or {})
        },
    ),
    MusicCastRestSensorDescription(
        key="sound_program",
        translation_key="sound_program",
        value_fn=_status("sound_program"),
    ),
    # --- what is playing now (tuner or network, depending on the input) ----
    MusicCastRestSensorDescription(
        key="now_playing",
        translation_key="now_playing",
        value_fn=_now_playing,
        attrs_fn=_now_playing_attrs,
    ),
    # --- tuner/getPlayInfo -------------------------------------------------
    MusicCastRestSensorDescription(
        key="tuner_band",
        translation_key="tuner_band",
        requires="tuner",
        value_fn=lambda d: (d.get("play") or {}).get("band"),
    ),
    MusicCastRestSensorDescription(
        key="tuner_station",
        translation_key="tuner_station",
        requires="tuner",
        value_fn=_station,
        attrs_fn=_station_attrs,
    ),
    MusicCastRestSensorDescription(
        key="tuner_preset",
        translation_key="tuner_preset",
        requires="tuner",
        value_fn=current_preset,
        attrs_fn=_preset_attrs,
    ),
    # --- netusb/getPlayInfo ------------------------------------------------
    MusicCastRestSensorDescription(
        key="netusb_playback",
        translation_key="netusb_playback",
        requires="netusb",
        value_fn=_netusb("playback"),
        attrs_fn=lambda d, h: {
            k: v
            for k, v in (d.get("netusb_play") or {}).items()
            if k in ("input", "repeat", "shuffle", "play_time", "total_time")
        },
    ),
    MusicCastRestSensorDescription(
        key="netusb_artist",
        translation_key="netusb_artist",
        requires="netusb",
        value_fn=_netusb("artist"),
    ),
    MusicCastRestSensorDescription(
        key="netusb_album",
        translation_key="netusb_album",
        requires="netusb",
        value_fn=_netusb("album"),
    ),
    MusicCastRestSensorDescription(
        key="netusb_track",
        translation_key="netusb_track",
        requires="netusb",
        value_fn=_netusb("track"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MusicCastRestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = entry.runtime_data
    allowed = {None}
    if data.has_tuner:
        allowed.add("tuner")
    if data.has_netusb:
        allowed.add("netusb")
    async_add_entities(
        MusicCastRestSensor(entry, desc) for desc in SENSORS if desc.requires in allowed
    )


class MusicCastRestSensor(MusicCastRestEntity, SensorEntity):
    entity_description: MusicCastRestSensorDescription

    def __init__(
        self,
        entry: MusicCastRestConfigEntry,
        description: MusicCastRestSensorDescription,
    ) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data or {})

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(
            self.coordinator.data or {}, self._entry.runtime_data.client.host
        )

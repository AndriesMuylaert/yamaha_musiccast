"""Sensors: current tuner band, station and preset."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import current_preset
from .entity import MusicCastRestEntity

if TYPE_CHECKING:
    from . import MusicCastRestConfigEntry


def _block(data: dict[str, Any]) -> dict[str, Any]:
    """The sub-object of getPlayInfo for the active band (``dab``/``fm``/``am``)."""
    play = data.get("play") or {}
    block = play.get(play.get("band"))
    return block if isinstance(block, dict) else {}


def _station(data: dict[str, Any]) -> str | None:
    play = data.get("play") or {}
    block = _block(data)
    if label := block.get("service_label"):
        return str(label).strip()
    if rds := (play.get("rds") or {}).get("program_service"):
        return str(rds).strip()
    if (freq := block.get("freq")) is not None:
        return str(freq)
    return None


def _station_attrs(data: dict[str, Any]) -> dict[str, Any]:
    block = _block(data)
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
    play = data.get("play") or {}
    if rds := play.get("rds"):
        attrs["rds"] = rds
    return attrs


def _preset_attrs(data: dict[str, Any]) -> dict[str, Any]:
    reported = _block(data).get("preset")
    return {
        "reported_by_receiver": reported,
        "preset_band": data.get("preset_band"),
        "presets": {p["slot"]: p["text"] for p in data.get("presets", [])},
    }


@dataclass(frozen=True, kw_only=True)
class MusicCastRestSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


SENSORS: tuple[MusicCastRestSensorDescription, ...] = (
    MusicCastRestSensorDescription(
        key="tuner_band",
        translation_key="tuner_band",
        value_fn=lambda d: (d.get("play") or {}).get("band"),
    ),
    MusicCastRestSensorDescription(
        key="tuner_station",
        translation_key="tuner_station",
        value_fn=_station,
        attrs_fn=_station_attrs,
    ),
    MusicCastRestSensorDescription(
        key="tuner_preset",
        translation_key="tuner_preset",
        value_fn=current_preset,
        attrs_fn=_preset_attrs,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MusicCastRestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    # Devices without a tuner (e.g. MusicCast 20) get no tuner sensors.
    if not entry.runtime_data.has_tuner:
        return
    async_add_entities(MusicCastRestSensor(entry, desc) for desc in SENSORS)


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
        return self.entity_description.attrs_fn(self.coordinator.data or {})

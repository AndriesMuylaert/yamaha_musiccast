# Yamaha MusicCast REST extension – Home Assistant Integration

[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge&logo=homeassistantcommunitystore&logoColor=white)](https://github.com/hacs/integration)
[![Default](https://img.shields.io/badge/Default-Integration-blue.svg?style=for-the-badge&logo=homeassistant&logoColor=white)](https://www.home-assistant.io)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-Andries%20Muylaert-ffdd00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://www.buymeacoffee.com/AndriesMuylaert)

> **This integration was fully generated with [Claude](https://claude.ai) by Anthropic.**

A HACS custom integration that **extends an existing Yamaha MusicCast device** with the receiver's native REST API (*Yamaha Extended Control*). The core MusicCast integration cannot select a **DAB/FM tuner station**; this extension can: recall tuner presets, read the current station and preset, and call every other REST endpoint from automations.

It attaches to the device you already have, so entities and actions share its name (for example `sensor.living_tuner_station`).

> Not affiliated with Yamaha. *Yamaha* and *MusicCast* are trademarks of Yamaha Corporation. The icon in this repository is an original, generic image.

## Features

| Feature | HA Platform | Description |
|---|---|---|
| **Tuner band** | `sensor` | Active band (`dab`, `fm`, `am`) |
| **Tuner station** | `sensor` | Station name (DAB service label, or RDS / frequency on FM). Attributes: ensemble, radio text (DLS), bit rate, quality, … |
| **Tuner preset** | `sensor` | Preset slot that is playing now (attributes list all presets) |
| **Radio preset** | `select` | Lists the tuner presets (`1: Joe`, `2: Joe Easy`, …); picking one recalls it |
| **Net radio preset** | `select` | Lists the NetUSB presets (net radio favourites, …); picking one recalls it |
| **REST actions** | `action` | 19 actions covering the calls below, plus a generic `call_api` |

The extension reads `system/getFeatures` at start-up and only creates what the device supports:

| Device | Example | Tuner sensors + *Radio preset* | *Net radio preset* |
|---|---|:---:|:---:|
| Receiver with DAB/FM tuner | RX-D485 | ✅ | ✅ |
| Streaming speaker without tuner | MusicCast 20 | – | ✅ |

All actions return the receiver's JSON, so they can be used with `response_variable`.

### Actions

`zone` (default `main`) and `band` (default `dab`) are optional in every action that has them. The defaults are set during configuration and can be changed later.

| Action | REST endpoint | Fields |
|---|---|---|
| `tuner_get_play_info` | `tuner/getPlayInfo` | – |
| `tuner_get_preset_info` | `tuner/getPresetInfo` | `band` |
| `tuner_recall_preset` | `tuner/recallPreset` | `num`, `zone`, `band`, `switch_to_tuner` |
| `tuner_switch_preset` | `tuner/switchPreset` | `direction` (`next`/`previous`) |
| `tuner_store_preset` | `tuner/storePreset` | `num` |
| `tuner_set_band` | `tuner/setBand` | `band` |
| `tuner_set_dab_service` | `tuner/setDabService` | `direction` (`next`/`previous`) |
| `set_power` | `<zone>/setPower` | `power` (`on`/`standby`/`toggle`), `zone` |
| `set_input` | `<zone>/setInput` | `input` (e.g. `tuner`), `zone` |
| `set_volume` | `<zone>/setVolume` | `volume` **or** `direction` (`up`/`down`) + `step`, `zone` |
| `set_mute` | `<zone>/setMute` | `enable`, `zone` |
| `get_status` | `<zone>/getStatus` | `zone` |
| `netusb_get_play_info` | `netusb/getPlayInfo` | – |
| `netusb_get_preset_info` | `netusb/getPresetInfo` | – |
| `netusb_set_playback` | `netusb/setPlayback` | `playback` (`play`, `pause`, `stop`, `play_pause`, `previous`, `next`) |
| `netusb_recall_preset` | `netusb/recallPreset` | `num`, `zone` |
| `get_device_info` | `system/getDeviceInfo` | – |
| `get_features` | `system/getFeatures` | – |
| `call_api` | *any* | `path`, `params` |

Every action is targeted at the MusicCast **device**. If only one MusicCast device has this extension, the target can be left out.

`tuner_*` actions on a device without a tuner (and `netusb_*` actions on a device without network sources) are refused with a clear message instead of a receiver error.

### Preset numbers

`num` is the **position in the receiver's preset list, counted from 1** – not the station number shown in `getPresetInfo`. Example from a Belgian DAB receiver:

| Slot | Station |
|---|---|
| 1 | Joe |
| 2 | Joe Easy |
| 3 | Joe Lage Landen |
| … | … |

Run `tuner_get_preset_info` (or look at the attributes of *Tuner preset*) to see your own list.

## Requirements

- Home Assistant **Core 2025.1+**
- The core **Yamaha MusicCast** integration set up for the receiver
- A MusicCast receiver reachable on your network (HTTP, port 80)

## Installation via HACS

1. Open HACS → **Integrations** → ⋮ menu → *Custom repositories*
2. Add `https://github.com/AndriesMuylaert/yamaha_musiccast` as **Integration**
3. Search for *Yamaha MusicCast REST extension* and install
4. Restart Home Assistant

## Configuration

Go to **Settings → Devices & Services → Add Integration** and search for *Yamaha MusicCast REST extension*.

**Step 1** – choose the existing MusicCast device to extend.

**Step 2** – connection and defaults (the IP address is pre-filled from the MusicCast integration):

| Setting | Default | Range | Description |
|---|---|---|---|
| IP address | *(from MusicCast)* | IP / host name | Receiver address |
| Default zone | `main` | `main`, `zone2`, `zone3`, `zone4` | Used when an action has no `zone` |
| Default tuner band | `dab` | `dab`, `fm`, `am`, `common` | Used when an action has no `band`, and for the preset list |
| Refresh interval | `30` s | 5–3600 s | How often the station and preset sensors are read |
| Switch to tuner when selecting a preset | on | on/off | The *Radio preset* select first sets the input to `tuner` |

All settings can be changed later via **Configure** in the integration card.

## Examples

### Start JOE on the receiver (preset 1)

```yaml
- action: yamaha_musiccast_rest.tuner_recall_preset
  target:
    device_id: <your MusicCast device>
  data:
    num: 1
    switch_to_tuner: true
```

### Use a different zone or band

```yaml
- action: yamaha_musiccast_rest.tuner_recall_preset
  target:
    device_id: <your MusicCast device>
  data:
    zone: zone2
    band: fm
    num: 3
```

### Read the station name in a template

```yaml
- action: yamaha_musiccast_rest.tuner_get_play_info
  target:
    device_id: <your MusicCast device>
  response_variable: radio
- action: notify.notify
  data:
    message: "Now playing {{ radio.dab.service_label }}"
```

### Call an endpoint that has no dedicated action

```yaml
- action: yamaha_musiccast_rest.call_api
  target:
    device_id: <your MusicCast device>
  data:
    path: tuner/recallPreset
    params:
      zone: main
      band: dab
      num: 2
```

`call_api` returns the raw answer without checking `response_code`, so you can inspect it yourself.

## Devices without a tuner (e.g. MusicCast 20)

A MusicCast 20 / WX-series speaker has no DAB or FM, so it cannot play a tuner preset itself. Two ways to get a DAB station on it:

1. **Group it with a receiver that has a tuner** and recall the tuner preset on the receiver; the grouped speaker follows.
2. **Use its own net radio presets**: store the station as a preset in the MusicCast app, then use the *Net radio preset* select or `netusb_recall_preset`.

## Notes

- The REST API is the receiver's own; available endpoints, bands and the number of presets depend on the model and region. Use `get_features` to see what yours supports.
- Responses with a non-zero `response_code` are reported as errors (`3` unknown command, `4` invalid parameter, `5` receiver is guarded in its current state, …).
- The *Tuner preset* sensor matches the station name against the preset list; if that fails it falls back to the preset number the receiver reports.
- The extension only talks to the IP address you configure, over plain HTTP on your local network, like the MusicCast app does.

## HACS Icon Note

The icon displayed in HACS is fetched directly from GitHub. It will appear once the repository is pushed to GitHub — local installations will show "icon not available" in HACS until then.

## Credits

**Author:** [Andries Muylaert](https://github.com/AndriesMuylaert)

**Generated with:** [Claude](https://claude.ai) by [Anthropic](https://www.anthropic.com)

---

*© Andries Muylaert – MIT License*

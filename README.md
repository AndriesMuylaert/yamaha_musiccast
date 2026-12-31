# Yamaha MusicCast REST extension – Home Assistant Integration

[![Open your Home Assistant instance and add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=AndriesMuylaert&repository=yamaha_musiccast&category=integration)

[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge&logo=homeassistantcommunitystore&logoColor=white)](https://hacs.xyz/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Custom%20Integration-blue.svg?style=for-the-badge&logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-Andries%20Muylaert-ffdd00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://www.buymeacoffee.com/AndriesMuylaert)

> **This integration was made possible with the help of [Claude](https://claude.ai) from Anthropic.**

A HACS custom integration that **extends an existing Yamaha MusicCast device** with the receiver's native REST API (*Yamaha Extended Control*). The core MusicCast integration cannot select a **DAB/FM tuner station**; this extension can: recall tuner and net radio presets, show what is playing, and call every other REST endpoint from automations.

It attaches to the device you already have, so entities share its name (for example `sensor.living_tuner_station`).

> *Yamaha* and *MusicCast* are trademarks or registered trademarks of Yamaha Corporation. This integration is an independent project and is not affiliated with or endorsed by Yamaha. Use it at your own risk. The icon in this repository is an original, generic image.

## Features

The extension reads `system/getFeatures` when it starts and only creates what the device supports.

| Device | Example | Tuner sensors, *DAB* / *FM radio preset* | Net sensors, *Net radio preset* |
|---|---|:---:|:---:|
| Receiver with DAB/FM tuner | RX-D485 | ✅ | ✅ |
| Streaming speaker without tuner | MusicCast 20 | – | ✅ |

### Entities

| Entity | Platform | Needs | Description |
|---|---|---|---|
| **Radio preset** | `select` | tuner or network sources | One select for all presets. It follows the active input: on the tuner it lists the presets of the tuned band (DAB or FM, the default band when nothing is tuned), on a network input the NetUSB presets, and on any other input the presets the device can recall. Picking one recalls it (`preset_source` attribute: `dab`, `fm` or `net_radio`) |
| **DAB radio preset** | `select` | tuner (DAB) | Lists the DAB presets (`1: Joe`, `2: Joe Easy`, …); picking one recalls it |
| **FM radio preset** | `select` | tuner (FM) | Same for the FM presets. Only created when the receiver answers for the FM band |
| **Net radio preset** | `select` | network sources | Lists the NetUSB presets (net radio favourites, …); picking one recalls it |
| **Power** | `button` | – | Toggles power of the default zone (`<zone>/setPower`, `toggle`) |
| **Previous / Next tuner preset** | `button` | tuner | Steps through the tuner presets (`tuner/switchPreset`) |
| **Previous / Next DAB station** | `button` | tuner (DAB) | Steps through all DAB stations of the ensemble, not only the presets (`tuner/setDabService`) |
| **Net play**, **Net stop** | `button` | network sources | Start or stop the network source (`netusb/setPlayback`). Pause, next and previous are not offered: a live radio stream cannot be paused or skipped. The `netusb_set_playback` action still accepts every command |
| **Mute** | `button` | – | Toggles mute of the default zone (reads the current state, then `<zone>/setMute`) |
| **Volume** | `number` | – | Volume of the default zone in the receiver's own steps; the range comes from the receiver (`system/getFeatures`, or `max_volume` as fallback) |
| **Input source** | `select` | – | Input of the default zone; the options are the receiver's input IDs (`tuner`, `net_radio`, `hdmi1`, …) |
| **Now playing** | `sensor` | – | What is playing, whatever the input: station name for the tuner, *artist - track* for network sources. Attributes: source, band/ensemble/radio text (tuner) or album, playback state, album art URL (network) |
| **Power state**, **Input**, **Volume level**, **Sound program** | `sensor` | – | From `<zone>/getStatus` of the default zone (the *Input* attributes hold the full status, *Volume level* has `max_volume` and `mute`) |
| **Model**, **Firmware version**, **API version** | `sensor` (diagnostic) | – | From `system/getDeviceInfo` |
| **Tuner band**, **Tuner station**, **Tuner preset** | `sensor` | tuner | From `tuner/getPlayInfo`. *Tuner preset* is the preset slot that is playing; its attributes list the presets of the active band |
| **Net playback**, **Net artist**, **Net album**, **Net track** | `sensor` | network sources | From `netusb/getPlayInfo` |

Sensors are never *unavailable* just because one endpoint is missing; only an unreachable device (timeout, no connection) makes them unavailable.

The controls act on the **default zone** chosen in the configuration (`main`). Use the `set_power`, `set_input`, `set_volume` and `set_mute` actions with `zone` for another zone. A command is shown in Home Assistant at once and confirmed by an immediate refresh; preset, station and input changes are read again after 2, 5 and 10 seconds because tuning takes a moment.

### Controls in your preferred order

Home Assistant decides the order of entities on the device page, so a dashboard card is the way to get a fixed order. Replace `living` with your device name:

```yaml
type: entities
title: Living
entities:
  - button.living_power
  - select.living_input_source
  - select.living_radio_preset
  - select.living_fm_radio_preset
  - select.living_dab_radio_preset
  - type: buttons
    entities:
      - button.living_previous_tuner_preset
      - button.living_next_tuner_preset
  - select.living_net_radio_preset
  - type: buttons
    entities:
      - button.living_net_play
      - button.living_net_stop
  - type: buttons
    entities:
      - button.living_previous_dab_station
      - button.living_next_dab_station
  - button.living_mute
  - number.living_volume
```

Entities that a device does not support (for example the tuner ones on a MusicCast 20) do not exist; remove those rows.

In an *entities* card a button entity is shown as a "Press" text button. For a large icon-only power button (the `mdi:power` symbol) use a button card:

```yaml
type: button
entity: button.living_power
icon: mdi:power
show_name: false
show_state: false
tap_action:
  action: perform-action
  perform_action: button.press
  target:
    entity_id: button.living_power
```

### Preset numbers

`num` is the **position in the receiver's preset list, counted from 1** – not the station number that `getPresetInfo` shows. Example from a Belgian DAB receiver:

| Slot | Station |
|---|---|
| 1 | Joe |
| 2 | Joe Easy |
| 3 | Joe Lage Landen |
| … | … |

Run `tuner_get_preset_info` or `netusb_get_preset_info` (or look at the attributes of *Tuner preset*) to see your own list.

## Actions

18 actions plus a generic `call_api`. `zone` (default `main`) and `band` (default `dab`) are optional in every action that has them; the defaults are set during configuration and can be changed later. All actions return the receiver's JSON, so they can be used with `response_variable`.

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

`tuner_*` actions on a device without a tuner (and `netusb_*` actions on a device without network sources) are refused with a clear message instead of a receiver error.

### Choosing the device (target)

Home Assistant registers an integration's actions once, under one name, for **all** its devices. That is why an action needs a target when you have more than one MusicCast device. You can target:

- the **`media_player`** of the core MusicCast integration (`media_player.living`),
- the **device** it belongs to, or
- an **area, floor or label**: every extended MusicCast device in it is used.

The picker is filtered on MusicCast media players, and Home Assistant applies that filter to devices and areas as well. If you pick a MusicCast device that has no extension set up, the action tells you so.

The target can be left out when only one MusicCast device has this extension.

For the everyday "play this station" case you do not need an action at all: the preset selects belong to their device, so the standard `select.select_option` action on `select.living_dab_radio_preset` is enough:

```yaml
- action: select.select_option
  target:
    entity_id: select.living_dab_radio_preset
  data:
    option: "1: Joe"
```

## Requirements

- Home Assistant **Core 2025.1+**
- The core **Yamaha MusicCast** integration set up for the device
- A MusicCast device reachable on your network (HTTP, port 80)

## Installation via HACS

### One-click installation

Click the button below:

[![Open your Home Assistant instance and add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=AndriesMuylaert&repository=yamaha_musiccast&category=integration)

Then install **Yamaha MusicCast REST extension** from HACS and restart Home Assistant.

### Manual HACS installation

1. Open HACS → **Integrations** → ⋮ menu → *Custom repositories*
2. Add `https://github.com/AndriesMuylaert/yamaha_musiccast` as **Integration**
3. Search for *Yamaha MusicCast REST extension* and install
4. Restart Home Assistant

## Configuration

Go to **Settings → Devices & Services → Add Integration** and search for *Yamaha MusicCast REST extension*. Repeat for every MusicCast device you want to extend.

**Step 1** – choose the existing MusicCast device to extend.

**Step 2** – connection and defaults (the IP address is pre-filled from the MusicCast integration):

| Setting | Default | Range | Description |
|---|---|---|---|
| IP address | *(from MusicCast)* | IP / host name | Address of this device |
| Default zone | `main` | `main`, `zone2`, `zone3`, `zone4` | Used when an action has no `zone`, and for the status sensors |
| Default tuner band | `dab` | `dab`, `fm`, `am`, `common` | Used when an action has no `band` |
| Refresh interval | `30` s | 5–3600 s | How often the sensors are read |
| Switch to tuner when selecting a preset | on | on/off | The DAB/FM radio preset selects first set the input to `tuner` |

All settings can be changed later via **Configure** in the integration card.

## Examples

### Start JOE on the receiver (DAB preset 1)

```yaml
- action: yamaha_musiccast_rest.tuner_recall_preset
  target:
    entity_id: media_player.living
  data:
    num: 1
    switch_to_tuner: true
```

### Start JOE on a speaker without tuner (net radio preset 1)

```yaml
- action: yamaha_musiccast_rest.netusb_recall_preset
  target:
    entity_id: media_player.office
  data:
    num: 1
```

### Use a different zone or band

```yaml
- action: yamaha_musiccast_rest.tuner_recall_preset
  target:
    entity_id: media_player.living
  data:
    zone: zone2
    band: fm
    num: 3
```

### Read the station name in a template

```yaml
- action: yamaha_musiccast_rest.tuner_get_play_info
  target:
    entity_id: media_player.living
  response_variable: radio
- action: notify.notify
  data:
    message: "Now playing {{ radio.dab.service_label }}"
```

### Call an endpoint that has no dedicated action

```yaml
- action: yamaha_musiccast_rest.call_api
  target:
    entity_id: media_player.living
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
2. **Use its own net radio presets**: store the station as a preset in the MusicCast app, then use the *Net radio preset* select or `netusb_recall_preset`. This is the same station, but a different stream, so it can run a few seconds behind the receiver's DAB feed.

## Upgrading

- **0.8.0:** new **Radio preset** select (`select.<name>_radio_preset`) that follows the active input and shows the DAB, FM or net radio presets. The separate DAB, FM and Net radio preset selects stay available.
- **0.7.0:** *Mute* is now a **button** that toggles mute (the receiver has no toggle command, so the integration reads the current state first); the old `switch.<name>_mute` is removed automatically.
- **0.6.1:** the network buttons are reduced to **Net play** and **Net stop**; pause, next and previous did not work on a live radio stream and the disabled duplicates are gone. Leftovers from 0.6.0 are cleaned up automatically, and *Net play* is switched on.
- **0.5.1:** picking a preset, input or station no longer flips to *unknown* for up to 30 seconds. The select shows your choice at once (for at most 20 s, until the device reports it), and the device is read again 2, 5 and 10 seconds after the command.
- **0.5.0:** *Power* is now a **button** (toggle) instead of a switch; the old `switch.<name>_power` is removed automatically. New buttons for next/previous tuner preset and next/previous DAB station. The action target picker is now filtered on MusicCast media players (the previous `device` filter in the target is no longer supported by Home Assistant).
- **0.4.0:** new controls: *Power* and *Mute* switches (both buttons since 0.5.0/0.7.0), *Volume* number and *Input source* select.
- **0.3.1:** the target picker of the actions lists only MusicCast devices and their `media_player` (not every sensor of the extension), and area/floor/label targets work.
- **0.3.0:** *Radio preset* was renamed to **DAB radio preset**. The existing entity is migrated automatically (`select.<name>_radio_preset` becomes `select.<name>_dab_radio_preset`); update automations or dashboards that refer to the old entity id.
- Devices that answered HTTP errors for endpoints they do not have used to show *unavailable*; they now keep working.

## Versions and releases

HACS shows the tag of the latest **GitHub release** as the version, in the format `v0.5.0`. The *Release* workflow publishes it for you: raise `version` in `custom_components/yamaha_musiccast_rest/manifest.json`, commit and push to `main`. If release `v<version>` does not exist yet, the workflow creates it (tag and release notes). You can also start the workflow by hand from the **Actions** tab.

## Notes

- The REST API is the receiver's own; available endpoints, bands and the number of presets depend on the model and region. Use `get_features` to see what yours supports.
- Responses with a non-zero `response_code` are reported as errors (`3` unknown command, `4` invalid parameter, `5` receiver is guarded in its current state, …).
- The *Tuner preset* sensor matches the station name against the preset list; if that fails it falls back to the preset number the receiver reports. The *Net radio preset* select matches the playing artist, album or track against the preset names.
- The extension only talks to the IP address you configure, over plain HTTP on your local network, like the MusicCast app does.

## HACS Icon Note

The icon displayed in HACS is fetched directly from GitHub. It will appear once the repository is pushed to GitHub — local installations will show "icon not available" in HACS until then.

## Credits

**Author:** [Andries Muylaert](https://github.com/AndriesMuylaert)

This integration was made possible with the help of **[Claude](https://claude.ai)** from [Anthropic](https://www.anthropic.com).

## Support

Do you enjoy this project? You can support me by buying me a coffee ☕ Scan the QR code or click it. Thank you!

[![QR code to buy Andries Muylaert a coffee](docs/buymeacoffee-qr.png)](https://www.buymeacoffee.com/AndriesMuylaert)

---

*© Andries Muylaert – MIT License*

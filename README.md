<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/dark_logo.svg">
    <img src="docs/images/logo.svg" alt="ChargePro MPPT" height="96">
  </picture>
</p>

# BougeRV MPPT (ChargePro) for Home Assistant

Read-only Home Assistant integration for BougeRV MPPT solar charge controllers that use
the **ChargePro+ 2.0** app (built for the BougeRV 40A MPPT). It talks to the controller
directly over Bluetooth LE, through a local adapter or an ESPHome Bluetooth proxy. No
cloud, no account.

> **Status: v0.1.0.** The protocol was worked out by statically analyzing
> ChargePro+ 2.0 version 3.0.0, and has been checked on one controller (MS-4840N,
> firmware 1.01) through an ESPHome Bluetooth proxy. Other single-battery ChargePro
> models should work; reports from them are welcome. See
> [docs/protocol-chargepro-3.0.0.md](docs/protocol-chargepro-3.0.0.md) for the protocol
> and the open questions that still need a real controller to answer, and
> [docs/HARDWARE_TEST.md](docs/HARDWARE_TEST.md) for how to capture the data that answers
> them.

## What you get

| Group | Entities |
|---|---|
| Battery | state of charge, voltage, charge current, charge power, battery temperature |
| Solar | solar (PV) voltage, charge stage (not charging / starting / MPPT / equalize / boost / float / current limiting) |
| Load | load voltage, current, power, load output on/off, load mode (diagnostic) |
| Controller | controller temperature, faults (text, with `fault_code` and `faults` attributes), fault (problem binary sensor), running days (diagnostic) |
| Today | energy charged, energy discharged, peak charge power, highest and lowest battery voltage |
| Lifetime | total energy charged, total energy discharged |
| Diagnostics | raw registers 0x010A–0x010C (disabled by default; on hardware they mirror today's peak power and energy, so they add nothing) |

The device page shows the model and firmware read from the controller. It also offers
automation triggers and conditions for charge-stage changes and individual faults (see
[Automation triggers and conditions](#automation-triggers-and-conditions)).

Nothing is written to the controller. The app's write commands (load on/off, settings,
factory reset) are documented but not implemented.

## Use cases

- Watch an off-grid, van, RV or cabin solar system from Home Assistant without the phone
  app: battery state of charge and voltage, solar input and charge stage at a glance.
- Track daily and lifetime solar harvest in the
  [Energy dashboard](#energy-dashboard).
- Get notified when the battery runs low, when the controller reports a fault, or when
  the panels stop charging during the day.
- Switch other loads (through other integrations) based on battery state, for example a
  fridge or heater only when there's surplus solar.

## Supported devices

| Device | Status |
|---|---|
| BougeRV 40A MPPT controllers that use the **ChargePro+ 2.0** app, single-battery layout | Supported. Tested on an MS-4840N, firmware 1.01 |
| Other controllers that use the ChargePro+ 2.0 app and report the single-battery layout | Expected to work (same protocol); untested |
| ChargePro controllers that report the **dual-battery** or **DC-DC** layout | Not supported yet. Setup says "unsupported model"; see [Adding models](#adding-models) |
| BougeRV controllers that use a different app | Not supported |

## Install

**Prerequisites**

- Home Assistant 2024.11 or later, with the Bluetooth integration set up.
- A Bluetooth adapter within range of the controller, or an ESPHome Bluetooth proxy with
  `bluetooth_proxy: active: true` (a passive proxy can see the controller but can't connect).
- On Home Assistant before 2025.10, a proxy running ESPHome 2025.9.x or earlier. Newer
  ESPHome firmware can't finish connecting to those Home Assistant versions; see
  [Troubleshooting](#troubleshooting).

### HACS (custom repository)

1. HACS → ⋮ → *Custom repositories* → add this repository's URL, category *Integration*.
2. Install **BougeRV MPPT (ChargePro)** and restart Home Assistant.

### Manual

Copy `custom_components/bougerv_mppt` into `<config>/custom_components/` and restart.

## Set up

Close the ChargePro app first: the controller accepts only one Bluetooth connection, and
stops advertising while a phone is connected.

- **Discovery:** controllers advertise the name `ChargePro`, and Home Assistant offers
  those, plus devices that advertise the `FFE0` service. That's a generic BLE serial
  service also used by other gadgets, so setup connects and reads the controller's device
  info before adding it. Devices that don't answer like a ChargePro controller are
  dropped.
- **Manual:** *Settings → Devices & services → Add integration → BougeRV MPPT* lists every
  connectable Bluetooth device nearby (likely controllers marked ★ and listed first), or
  lets you type an address. The address form also shows how many Bluetooth adapters and
  devices Home Assistant hears right now.

Setup fields:

| Field | Where | Meaning |
|---|---|---|
| Device | Device list | The controller to add. Pick *Enter an address manually* if it isn't listed |
| Bluetooth address | Manual step | The controller's address, as shown by your adapter, ESPHome proxy logs or *Settings → Bluetooth → Advertisement monitor* |
| Force single-battery layout | Manual step, Reconfigure | Testing only: read a controller that reports the dual-battery layout with the single-battery layout. Leave it off unless setup said "unsupported model" |

There is no options flow. To change **Force single-battery layout** later, open the entry
and choose **Reconfigure**; the controller is contacted again before the change is saved.

## How data updates

The integration keeps one Bluetooth connection open and polls the controller every
**10 seconds**. Each poll reads three register blocks (real-time values, today's
counters, load state), which takes well under a second. The ChargePro app polls about
every 5 seconds, so this is gentler on the link.

If a poll fails, the connection is dropped and the next poll reconnects. While the
controller can't be reached, its entities show as *unavailable*, and the log notes once
when it goes away and once when it's back.

"Today" values come from the controller's own counters, which reset when the controller's
day starts. The controller has no clock: it starts a new day at **dawn**, when the panel
voltage rises, not at midnight. For midnight-based daily totals, add a
[Utility Meter](https://www.home-assistant.io/integrations/utility_meter/) helper with a
daily cycle on **Total energy charged**.

## Actions

### `bougerv_mppt.read_registers`

Reads holding registers from the controller (Modbus function 0x03, read-only) and returns
them. It's for checking the protocol on real hardware; normal use doesn't need it.

| Field | Required | Meaning |
|---|---|---|
| `config_entry_id` | Yes | The controller to read from |
| `address` | Yes | First register, as a decimal number (0x0101 = 257) |
| `count` | No (default 1) | Number of registers, 1 to 64 |

Run it from *Developer tools → Actions* with *Return response* ticked. The response maps
each register (`0x0101`, …) to its hex and decimal value.

## Automation triggers and conditions

When you build an automation from the device page (**Settings > Devices & services >
BougeRV MPPT >** your controller **> Automations**), the controller offers these.

**Added by this integration**, for what the built-in ones can't express:

| Kind | Name in the editor | Options |
|---|---|---|
| Trigger | *Charge stage* changed | **From** and **To** a stage (Not charging, Starting, MPPT, Equalize, Boost, Float, Current limiting), and **For** a duration. Leave both stages empty to fire on any stage change. |
| Trigger | *Faults*: a fault was raised | **Fault**: one fault, or empty for any. |
| Trigger | *Faults*: a fault cleared | **Fault**: one fault, or empty for any. |
| Condition | *Charge stage* is | **Stage** (required) and **For** a duration. |
| Condition | *Faults*: a fault is active | **Fault**: one fault, or empty for any. |

The faults you can pick are battery over-discharge, battery over-voltage, battery
under-voltage warning, battery reverse polarity, load short circuit, load overload,
controller over-temperature, ambient over-temperature, PV overload, PV short circuit,
PV over-voltage and PV reverse polarity.

How they behave:

- **Losing the connection isn't an event.** A stage trigger doesn't fire when the sensor
  goes unavailable or comes back. A fault trigger doesn't count unavailable as the fault
  clearing, or the next reading as the fault being raised again.
- **A fault already present when Home Assistant starts doesn't fire "raised"**: nothing
  changed. Use the *a fault is active* condition, for example in an automation that runs
  at startup, to catch it.
- Fault triggers set `trigger.faults` to the list of faults that were raised or cleared,
  so a message can name them.

**Built into Home Assistant** for the other entities, so this integration doesn't repeat
them: thresholds (above/below) on battery level, voltages, currents, power, temperatures
and energy; and on/off for the *Fault* and *Load output* binary sensors. They're in the
same device-page list.

## Examples

Notify when a specific fault appears, naming it (built in the editor as above; the IDs
come from your device):

```yaml
automation:
  - alias: "PV wired backwards"
    triggers:
      - trigger: device
        domain: bougerv_mppt
        device_id: YOUR_DEVICE_ID
        entity_id: YOUR_FAULTS_ENTITY_ID
        type: fault_raised
        fault: pv_reverse_polarity
    actions:
      - action: notify.notify
        data:
          message: "Charge controller fault: {{ trigger.faults | join(', ') }}"
```

Notify when the battery is full, after the controller has been in Float for 10 minutes:

```yaml
automation:
  - alias: "Solar battery full"
    triggers:
      - trigger: device
        domain: bougerv_mppt
        device_id: YOUR_DEVICE_ID
        entity_id: YOUR_CHARGE_STAGE_ENTITY_ID
        type: charge_stage_changed
        to: float
        for:
          minutes: 10
    actions:
      - action: notify.notify
        data:
          message: "The solar battery is full."
```

Notify when the battery is low:

```yaml
automation:
  - alias: "Solar battery low"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.chargepro_mppt_battery_state_of_charge
        below: 30
    actions:
      - action: notify.notify
        data:
          message: "Solar battery at {{ states('sensor.chargepro_mppt_battery_state_of_charge') }}%"
```

Notify when the controller reports a fault:

```yaml
automation:
  - alias: "Charge controller fault"
    triggers:
      - trigger: state
        entity_id: binary_sensor.chargepro_mppt_fault
        to: "on"
    actions:
      - action: notify.notify
        data:
          message: "Charge controller fault: {{ states('sensor.chargepro_mppt_faults') }}"
```

Warn when it's midday and nothing is charging (panels covered or disconnected):

```yaml
automation:
  - alias: "No solar charging at midday"
    triggers:
      - trigger: time
        at: "13:00:00"
    conditions:
      - condition: state
        entity_id: sensor.chargepro_mppt_charge_stage
        state: "off"
    actions:
      - action: notify.notify
        data:
          message: "The solar controller isn't charging."
```

Entity IDs depend on the name you gave the device; check yours on the device page.

## Known limitations

- **Read-only.** The load output, charge settings and timers can be read but not changed.
  The app's write commands are documented in the protocol notes but not implemented.
- **One connection at a time.** While Home Assistant is connected, the ChargePro app can't
  connect, and the other way round. Disable the config entry to use the app.
- **Dual-battery and DC-DC layouts** aren't decoded yet.
- **"Today" counters roll over at dawn**, not midnight (see
  [How data updates](#how-data-updates)).
- **Temperatures below 0 °C** haven't been checked on hardware; they may read wrong.
- **Lifetime totals:** which register is "charged" and which is "discharged" was inferred
  from the app. If they look swapped, please open an issue.
- The connection stays open, so it uses one of an ESPHome proxy's connection slots (about
  three in total, shared with other Bluetooth integrations) all the time.

## Troubleshooting

**Home Assistant can't see the controller**

1. Force-quit the ChargePro app (or turn the phone's Bluetooth off). The controller stops
   advertising while a phone is connected.
2. Don't pair the controller from the phone's or the host's Bluetooth settings. It never
   pairs (system pairing fails with an invalid-PIN error), and Home Assistant doesn't
   pair either.
3. Open the manual address form and read the Bluetooth line. **0 connectable adapters**
   means Home Assistant has no adapter or active proxy at all; fix that first.
4. Check *Settings → Bluetooth → Advertisement monitor* for `ChargePro`. If it's listed
   but only through a passive scanner, Home Assistant raises a repair issue: enable
   `bluetooth_proxy: active: true` on the proxy, or add a local adapter.

**The ESPHome proxy keeps disconnecting**

If the Home Assistant log shows `Timeout waiting for HelloResponse, ConnectResponse after
30.0s` every 30 seconds, the proxy's firmware is newer than your Home Assistant can talk
to: Home Assistant before 2025.10 can't log in to ESPHome 2025.10 or later unless the
device has an API password. The web installer always ships the newest firmware. Upgrade
Home Assistant, or build the proxy with ESPHome 2025.9.x (`pip install esphome==2025.9.3`,
then `esphome run`) and hold firmware updates until Home Assistant is upgraded.

**Entities are unavailable**

The controller is out of range, the app is connected, or the proxy is down. Move the
proxy closer (signal better than about −85 dBm), close the app, and check the proxy is
online. Entities come back on their own once a poll succeeds.

**"Unsupported model"**

The controller reports the dual-battery or DC-DC layout. A repair issue explains how to
reconfigure the entry with **Force single-battery layout** to test it anyway. Please open
an issue with a diagnostics download so the layout can be added.

**Values look wrong**

Compare with the ChargePro app's home and history screens. If a value is off by 10× or
100×, note the entity and both values, and open an issue.

**Reporting a problem**

- **Diagnostics** (device page → ⋮ → Download diagnostics): the advertisement, device
  info, a fresh read of every documented read-only register block, and the last ~15
  minutes of raw polls. The Bluetooth addresses are redacted.
- **Debug logging** shows every frame sent and received:

  ```yaml
  logger:
    logs:
      custom_components.bougerv_mppt: debug
  ```

- [docs/HARDWARE_TEST.md](docs/HARDWARE_TEST.md) has a fuller checklist.

## Energy dashboard

The energy sensors use `device_class: energy` and `state_class: total_increasing` in Wh
(displayed in kWh), as the
[Energy dashboard](https://www.home-assistant.io/docs/energy/) requires. Power sensors use
`state_class: measurement`, and state of charge is a `battery` sensor.

A suggested mapping for an off-grid 12 V system:

| Energy dashboard | Sensor |
|---|---|
| Solar production | **Total energy charged** (energy the controller put into the battery from solar) |
| Individual device | **Total energy discharged** (energy delivered to the controller's DC load output) |

Notes:

- Use the **lifetime** totals in the dashboard, not the "today" counters. Both work as
  `total_increasing` (the daily reset to 0 is fine), but adding both double-counts.
- Charged energy is measured at the battery side, so it is slightly lower than the panel's
  raw output.
- Discharged energy covers only the controller's own load terminals. Loads wired straight
  to the battery (an inverter, for example) aren't included.
- Which lifetime register is "charged" and which is "discharged" was inferred from the app
  and still needs confirming on hardware. If the numbers look swapped, please open an
  issue.

## Removing the integration

1. *Settings → Devices & services → BougeRV MPPT*, open the controller's entry, ⋮ →
   **Delete**. Its device, entities and any repair issues are removed.
2. To remove the code too: HACS → BougeRV MPPT (ChargePro) → ⋮ → **Remove**, or delete
   `<config>/custom_components/bougerv_mppt` for a manual install. Restart Home Assistant.
3. Remove the `custom_components.bougerv_mppt` logger line if you added one.

Nothing is stored on the controller, so there's nothing to undo there.

## Command-line tool

The Python package includes a read-only CLI for checking a controller from a laptop:

```bash
uv venv && uv pip install -e '.[test]'
.venv/bin/bougerv-mppt scan                         # FFE0 marks likely controllers
.venv/bin/bougerv-mppt read AA:BB:CC:DD:EE:FF --raw  # all values + raw registers
.venv/bin/bougerv-mppt regs AA:BB:CC:DD:EE:FF 0x0101 22
```

Disable the Home Assistant config entry while you use it, or the two will fight over the
single connection. On macOS, use the CoreBluetooth UUID that `scan` prints instead of a MAC
address.

## How it works

Modbus-RTU over BLE: requests go to characteristic `FFE1` on service `FFE0` (slave
`0x01`, function `0x03`, CRC-16/MODBUS), and replies come back as notifications on the
same characteristic. Each poll reads three blocks: real-time `0x0101` × 22, today
`0x0400` × 5, load `0x0121` × 1. Full details, with app class/method references, are in
[docs/protocol-chargepro-3.0.0.md](docs/protocol-chargepro-3.0.0.md).

## Adding models

`custom_components/bougerv_mppt/core/` has no Home Assistant dependency.

- `core/models.py` holds a `Profile` per register layout: the blocks to read and a parser.
  `select_profile()` picks one from the device-info block, using the same rule as the
  app.
- To add the ChargePro dual-battery layout (`0x0100` × 23), write its parser, add a
  profile, and return it from `select_profile()` instead of raising `UnsupportedDevice`.
  New `ControllerData` fields then need entity descriptions in `sensor.py`.

## Development

```bash
uv venv && uv pip install -e '.[test]'
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest                    # protocol, client and static scaffold tests
```

Tests that run inside a real Home Assistant core (config flow, setup, entity states):

```bash
uv venv --python 3.13 .venv-ha
uv pip install --python .venv-ha/bin/python pytest-homeassistant-custom-component -e .
uv pip install --python .venv-ha/bin/python mypy
.venv-ha/bin/pytest tests_ha tests --cov=custom_components/bougerv_mppt --cov-fail-under=100
.venv-ha/bin/mypy                   # --strict, configured in pyproject.toml
```

The integration meets every
[Integration Quality Scale](https://www.home-assistant.io/docs/quality_scale/) rule up to
Platinum (self-assessed; the HA project grades only core integrations). See
[quality_scale.yaml](custom_components/bougerv_mppt/quality_scale.yaml) for each rule and
the reasons for the exemptions.

## Disclaimer

Not affiliated with BougeRV or the ChargePro app's developers. Protocol details come from
interoperability analysis of the publicly distributed Android app.

## License

MIT

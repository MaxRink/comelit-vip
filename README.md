# Comelit ViP Intercom for Home Assistant

Local control of a Comelit ViP video door entry monitor, and through it of
the door entry system it is wired to. It speaks the native ViP protocol to
the monitor on your own network, TCP port 64100. No cloud, no Comelit
account, no polling. A device on a two-wire Simplebus2 bus has no network
side and is never spoken to directly; see [Hardware](#hardware).

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/MaxRink/comelit-vip/ci.yml?label=CI)](https://github.com/MaxRink/comelit-vip/actions/workflows/ci.yml)
[![HACS: custom](https://img.shields.io/badge/HACS-custom-orange.svg)](https://hacs.xyz)

This is a fork of [jfmlima/comelit-vip](https://github.com/jfmlima/comelit-vip).
It adds answering, two-way sound, the picture of a ring, door release during a
ring, a guard for the shared bus, and handling of a monitor that sleeps. The
domain is still `comelit_vip`, so an existing entry keeps working. See the
[changelog](CHANGELOG.md), the [feature matrix](docs/feature-matrix.md), the
guide to [two-way talk](docs/two-way-talk.md), the
[architecture](docs/architecture.md) with state and sequence diagrams of every
flow, the [protocol reference](docs/protocol.md), the
[hardware and firmware matrix](docs/hardware-matrix.md), the
[video settings](docs/video-settings.md) as measured on a 6741W, and the
[live test plan](docs/live-test-plan.md).

Upgrade notes: [from upstream 0.1.0](docs/upgrade-from-upstream.md),
[0.3.0](docs/upgrade-0.3.0.md), [0.3.1](docs/upgrade-0.3.1.md),
[0.3.2](docs/upgrade-0.3.2.md), [0.3.3](docs/upgrade-0.3.3.md),
[0.3.5](docs/upgrade-0.3.5.md), [0.3.6](docs/upgrade-0.3.6.md),
[0.3.7](docs/upgrade-0.3.7.md), [0.3.8](docs/upgrade-0.3.8.md),
[0.3.9](docs/upgrade-0.3.9.md), [0.3.11](docs/upgrade-0.3.11.md),
[0.3.12](docs/upgrade-0.3.12.md), [0.3.13](docs/upgrade-0.3.13.md). There is no
note for 0.3.4 on purpose: it only fixed the start on Home Assistant 2026.11,
nor for 0.3.10: it only declares two-way audio on the camera.

The additions are tested against a fake panel. On real hardware one
combination was tried: a 6741W in Kit mode. See [Hardware](#hardware).

## Entities

| Entity | What it does |
|---|---|
| `button.*` | One per entry in the panel's door and actuator address books. Fires the relay. Reconnects first if the link is down. A door button pressed during a ring answers it, releases inside the call and hangs up. |
| `button.*_answer` | Answers the ring from an entrance. |
| `assist_satellite.*_entrance` | The entrance as an Assist satellite: announce, start a conversation, ask a question. |
| `select.*_assistant`, `select.*_finished_speaking_detection` | The satellite's pipeline, and how long a pause ends a sentence. |
| `switch.*_responder_mode` | Lets the satellite answer a ring for a conversation. Off by default. |
| `button.*` (quick replies) | One per quick reply, named after its text, so its entity id comes from the text. Says it at the entrance during a ring or call. |
| `button.*_hang_up` | Hangs up the call Home Assistant answered or placed. |
| `event.*_doorbell` | `ring` for a visitor at an entrance panel, `floor_call` for the bell at your flat door, `switchboard_call` for the porter's switchboard (an address of the switchboard address book), `internal_call` for any other call. Then `answered` if Home Assistant took it. At the end `missed_call` or `answered_elsewhere` if it did not, and always `call_ended`. Also on the bus as `comelit_vip_event`. |
| `sensor.*_call` | `idle`, `ringing`, `answered` or `live_view`. Its attribute `recent_calls` holds the last 20 calls. |
| `sensor.*_last_ring`, `sensor.*_last_missed_call` | When a visitor last rang, and when a call was last missed. |
| `camera.*_entrance` | One per entrance panel. Shows the last still, or a grey placeholder. Its stream works during a ring, and after **Start live view**. |
| `switch.*_live_view`, `number.*_live_view_timeout`, `sensor.*_live_view_ends` | Camera on and off outside a ring, its timeout, and when it ends. The entities always exist. The call is refused, with the reason in words, unless the option **Live view without a ring** is on and the monitor is in Kit mode. |
| `sensor.*_live_view_possible_again` | Until when the next call of our own is refused: the pause after the last one. |
| `sensor.*_last_door_release` | When a release was last sent from here, with result, door, path, who and how long; the last 20 as an attribute. Kept across restarts. |
| `number.*_hold_the_door_open`, `button.*_stop_holding_the_door` | See [Holding the door open](#holding-the-door-open). |
| `switch.*_debug_capture`, `sensor.*_debug_capture_size` | See [The long debug capture](#the-long-debug-capture). Both are disabled by default on a new installation. |
| `sensor.*_last_live_view` | When the last call of our own started. Its attributes are the measured times and figures of that call. Diagnostic. |
| `sensor.*_live_transcript`, `sensor.*_last_transcript` | See [Live transcript](#live-transcript). |
| `button.*_start_live_view` | One per entrance panel. Allows one call to the entrance for the next 20 seconds. The button always exists; the press is refused unless the option **Live view without a ring** is on. |
| `button.*_update_snapshot` | One per entrance panel. Takes a fresh still. This places a call, which is refused unless the option **Live view without a ring** is on. |
| `button.*_grab_video` | Records a 10 second clip and a still. This places a call, which is refused unless the option **Live view without a ring** is on. |
| `event.*_video_grabbed` | Fires when a clip was grabbed. Carries its paths. |
| `event.*_panel_woke` | Fires when the monitor is back on the network after being off it. |
| `event.*_panel_message` | From 0.3.8. Fires when the panel sends a message that belongs to no call: `door_status`, `fire_alert`, `virtual_input`, `open_door_request`, `output_set`, `capture`, `other_message`. The bodies are not decoded, nobody has recorded one yet: the event carries the opcode, the two addresses and the body in hex. Also on the bus as `comelit_vip_event`. |
| `select.*_entrance` | From 0.3.8, only with more than one entrance: the entrance the live view and a call of our own go to. Without a choice it is the first, as before. |
| `binary_sensor.*_connection` | The link to the monitor. Diagnostic. |
| `binary_sensor.*_power_management_always_on` | The monitor's `pm-always-on` flag. Off means it sleeps between calls. Diagnostic. |
| `sensor.*_last_connected` | When the link last came up. Diagnostic. |
| `number.*_speaking_volume` | Volume of everything said at the entrance, 0 to 200 %. |
| `button.*_reconnect` | Reconnects now. Diagnostic. |
| `select.*_log_level`, `switch.*_protocol_trace`, `button.*_capture_debug_bundle` | See [Debugging](#debugging). All three are disabled by default on a new installation. |
| `binary_sensor.*_bus_guard` | On while calls to the entrance are refused to spare the shared bus. Diagnostic. |

Five debug entities are created disabled on a new installation: the log
level select, the protocol trace switch, the debug capture switch, the debug
capture size sensor and the debug bundle button. Enable them on the device
page when you need them. An installation that had them before 0.3.6 keeps
them enabled.

It can also record a clip on each ring. The panel's own stored recordings
cannot be read over the protocol.

### Which calls count as somebody at the door

`ring` is a visitor at an entrance panel. `floor_call` is the bell outside your
flat door. Any other call, for example from another flat, is `internal_call`.

On a two wire system bridged by the monitor, a floor call and a visitor arrive
with the same addresses, both naming the entrance panel as their origin. They
differ by a two byte tag in the call setup: `PP` for an entrance panel, `FF`
for the floor call (*fuoriporta*). The tag is on every event as `kind`, and an
entrance call also carries the panel's name in `entrance`.

### How a call ended

| Event | Meaning |
|---|---|
| `answered` | Home Assistant answered: the **Answer** button, or a door button pressed during the ring. |
| `answered_elsewhere` | The call ended with cause 10: the wall monitor or a phone took the call. Seen on a wired monitor and on a 6741W (2026-12, firmware 2.1.3, Kit mode). |
| `missed_call` | The call ended and Home Assistant did not answer it, with any other cause. A call somebody took at the wall monitor shows up here if the panel does not say so. |
| `call_ended` | Always, last. With `answered`, `duration` and `cause`. |

The panel keeps no call log that can be read. `recent_calls` is what this
session saw since Home Assistant started.

### Safety of the door buttons

- Doors and actuators are buttons. A button needs a press. They are not locks:
  an "unlock everything" automation or voice command does not reach them.
- They carry the entity category *configuration*. Home Assistant does not
  expose such entities to Assist, Google Assistant or Alexa by default, and
  leaves them out of automatically generated dashboards. Put them on a
  dashboard yourself, best with a confirmation.
- Do not expose them to a voice assistant. Anyone who can be heard through a
  window could open your door.
- Nothing in this integration opens a door or answers a call by itself.

## Not included

**Releases of the entrance door by other flats.** Nothing known says the
monitor passes them on. On a Simplebus2 system a release is a command from a
flat's unit to the entrance panel, and it travels on the two wires. Those
units are not peers of this integration: they have no network side. The only
peer is the monitor, and its network side carries the calls addressed to its
own flat. No published protocol note and no trace so
far shows a frame for another flat, and the frame some notes call "door
opened" is the end of the flat's own call. It is not ruled out either. The
diagnostics count traffic nobody asked for (`history.unsolicited`), and the
long debug capture with `tools/capture_summary.py` shows frames not addressed
to this flat. If a few days with known releases by neighbours show none,
it cannot be done. If it can, it would be built as a count with a time only:
which neighbour opens when is their data, not yours.

- **The panel's stored video messages.** No known way to read them.
- **Calling another flat's monitor.** Not documented anywhere.
- **Do not disturb, mute, ringtones.** The app protocol does not show them.
- **Face recognition events.** Documented, not implemented.
- **Creating app users.** On purpose: it writes to the panel.

## Hardware

One combination is tested by this fork: a **Comelit 6741W** Mini hands-free
Wi-Fi monitor, model id `MSVF`, firmware 2.1.3, in Kit mode (S3-1 ON), on a
Simplebus2 system with one entrance panel. Everything else is untested here.
The vendor's app uses one engine for all the models below, so the same
protocol is expected, but firmware decides behaviour as much as the model
does.

| Model id | Product | Connectivity | Firmware tested | Status |
|---|---|---|---|---|
| `MSVF` | 6741W Mini hands-free Wi-Fi | Wi-Fi only, 2.4 GHz | 2.1.3 | tested, Kit mode |
| `MSVU` | 6741W, second id | as `MSVF` | none | untested |
| `MnWi` | 6742W Mini ViP Wi-Fi | Wi-Fi, RJ45, PoE | none | untested |
| `MxWi` | 6842W Maxi ViP 7 inch Wi-Fi | Wi-Fi, RJ45, PoE | none | untested |
| `Vist` | Visto Wi-Fi ViP | Wi-Fi | none | untested |
| `VstE`, `VSSE` | Visto Ethernet ViP | Ethernet | none | untested |
| not read | LS8741, PL6741, PL6741BM, CR7741, TP6842 | not checked | none | untested |
| `Extd`, `ExBM` | 1456 gateway | not checked | none | untested |
| `ExtS`, `ExBS` | 1456S gateway | not checked | none | untested |
| none | 1456B | not established | none | hearsay: the app cannot identify it |
| none | 1469 Simplebus interface for ViP | not checked | none | untested, not supported directly |
| `HSrv` | Comelit Hub | not checked | none | out of scope |
| none | 6701W | two-wire only, no IP interface | does not apply | out of scope |

The [hardware and firmware matrix](docs/hardware-matrix.md) has the full
table with its sources, the two community reports that depend on the
firmware (a 6742W on 2.4.1 and a 1456S on 1.6.2), and how to report a
device.

Three corrections to what this section said before:

- **6701W.** The claim that rings and video were "confirmed on the Mini and
  6701W" is withdrawn. The 6701W datasheet describes a two-wire monitor
  without any IP interface. Either the unit tested back then was a 6741W or
  6742W under the wrong name, or a 6701W sat behind a gateway and the
  gateway was the peer. Which, is not known.
- **1456, 1456S, 1456B.** These are three devices. The app knows the first
  two and has no name for a 1456B. A gateway answers registration and door
  commands; it is not a monitor, and a 1456S on firmware 1.6.2 was reported
  not to deliver rings to a local client.
- **6742W and 6842W.** Named by the app, never run with this integration.

### Two-wire systems

A two-wire Simplebus2 endpoint, a phone, a monitor such as the 6701W, or an
entrance panel, has no IP stack. It cannot be a peer on port 64100, and
nothing in this integration can address it. It is reached only through a
device with a network side in front of it:

- a monitor such as the 6741W, which carries the calls of its own flat (the
  tested case);
- a riser port of a 1456 gateway (untested);
- the 1469, the one bridge Comelit publishes between ViP and Simplebus. The
  1469 is not in the app's model list, so it never appears as a model id.
  It is untested and not supported directly.

If your home has two-wire units only and none of these, this integration has
nothing to connect to. Two community projects work on the bus itself:
[Elektroarzt/simplebus2-mqtt-bridge](https://github.com/Elektroarzt/simplebus2-mqtt-bridge),
an ESP32 bridge from Simplebus2 to MQTT with bell, door opening and Home
Assistant discovery, and
[andrea-zanetti/comeunlit](https://github.com/andrea-zanetti/comeunlit), a
Simplebus protocol reference from bus captures. Neither is part of this
project.

### Firmware

There is no local firmware update for a 6741W and no public image. Updates
come through the Comelit Cloud only. This integration has no updater and
stores no Comelit cloud credentials. See
[Firmware reality](docs/hardware-matrix.md#firmware-reality).

## Network requirements

- **The 6741W is Wi-Fi only.** Its datasheet lists IEEE 802.11 b/g/n at
  2.4 GHz on 13 channels and no Ethernet. Every statement here about reaching
  a 6741W on the network is a statement about that Wi-Fi link. The 6742W and
  the 6842W list RJ45 and PoE as well.
- **Give it a stable 2.4 GHz network.** A dedicated 2.4 GHz SSID or a fixed
  channel is recommended. Band steering, a crowded channel and roaming
  between access points all show here as disconnects and late rings.
- **Ports the integration uses.** TCP 64100 to the monitor for everything:
  commands, calls, video and sound. UDP 24199 to the monitor's address, for
  the discovery request that returns model, firmware and MAC; without an
  answer the integration still works and shows no model. TCP 8080 at setup,
  to read the tokens from the panel's web interface, unless you paste a
  token. Nothing is opened from the monitor to Home Assistant.
- **Other ports the panel answers.** An independent teardown of a 6741W
  found 53, 8080 and 8443 open next to 64100. The integration uses none of
  them besides 8080 at setup.
- **Across VLANs.** Nothing is broadcast: every packet goes to the address
  you entered. Allow TCP 64100 and UDP 24199 to the monitor, and TCP 8080
  for setup.
- **Building mode.** A monitor in Building mode switches its radio off
  between calls. It then disappears from the network entirely: no ping, no
  port. That is not a fault of the Wi-Fi. See
  [Kit mode and Building mode](#kit-mode-and-building-mode).
- **Signal quality.** The integration cannot read the panel's signal
  strength (RSSI), its channel or the access point it is joined to (BSSID).
  No message the integration uses carries them; only your access point
  knows them. Look there when the link drops, and compare with
  `history.link_events` in the diagnostics.

## Give Home Assistant its own user

The panel keeps a list of app users, one per device, each with its own 32
character token. **Home Assistant needs a slot of its own.** If it shares the
token your phone uses, the panel delivers each call to only one of them, and
the phone may get no notification and be unable to answer.

Add a user from the panel's web interface at `http://<panel>:8080/`:

1. Log in with the installer password, `comelit` from the factory.
   **Change it if it still is `comelit`.** With it, anyone on your network can
   download every user's token, and a token opens the door.
2. Open the **Users** page. Slot 1 is usually your phone, marked `Apps` and
   `Activated`. The rest are `Not Activated`. A 6741W has fifteen.
3. Press the activation code button on an empty slot. A six character code
   appears.
4. Redeem it with the Comelit app on a spare phone or tablet, then point this
   integration at that slot.

To list the users, setup downloads the panel's configuration backup with the
installer password; that archive holds every slot's token. Only the token for
the slot you pick is stored. Nothing is written back to the panel: this
integration adds, deletes and disables nothing.

**Undoing it.** The Users page deletes a pending activation code, and the
panel's Setup menu has *User management* to delete or disable a registered
device. Two actions there cannot be undone and this integration never performs
them: *reset user*, which removes a device's activation, and *unlink device* on
the Device Info page, which cuts the panel off from your Comelit cloud account.

### Why the FACT shortcut is not used

The protocol's `FACT` channel has an undocumented, unauthenticated command that
issues a token for an email address. What it does to an occupied slot is not
known, and in the one public implementation it originally ran right after a
command that deletes every registered user.

## Install

1. In HACS, add this repository as a custom repository of type **Integration**:
   `https://github.com/MaxRink/comelit-vip`
2. Install **Comelit ViP Intercom** and restart Home Assistant.
3. **Settings > Devices & services > Add integration > Comelit ViP Intercom**.

You need the panel's address and its installer password. Setup lists the app
users it finds and asks which one to use, even when it finds only one (on a
fresh panel that one is your phone). If you already hold a token for a spare
slot, paste it and leave the password empty.

If the intercom rejects the token three times in a row, Home Assistant asks
for a new one. The first refusals are logged with the panel's response code,
because a refusal can also mean another client holds the same slot. The
reauthentication prompt changes only the token; the address stays as it is.

## During a ring

Opening the door while a visitor rings is what a door button is mostly for.
The panel does not take a plain door release then. Some panels refuse it as
busy. A 6741W on firmware 2.1.3 in Kit mode closed the whole connection.

So a press on a door button during a ring from an entrance does what the
Comelit app does:

1. it answers the ring,
2. it releases the door inside that call,
3. it hangs up about two seconds later.

Answering makes Home Assistant the station that took the call: the wall
monitor and the phones stop ringing. That happens only on your press. Nothing
in this integration answers a ring by itself, and nothing opens a door by
itself.

What is refused during a ring, with an error and nothing sent:

- an actuator button. An actuator has a command of its own that cannot go
  inside the call.
- a door button during a floor call or another call that is not from an
  entrance.

Press again when the call is over.

### The record of door releases

The panel does not say whether a door opened. It also tells this integration
nothing about releases from the wall monitor, the app or other flats. What
can be recorded is every release sent from Home Assistant:

- `sensor.*_last_door_release`: the time of the last one. Attributes:
  `result` (`ok`, `refused` by the panel, or `failed`), `door`, `path`
  (`idle`, `in-ring`, `in-call`), `by` (the user's name, `user` or
  `automation`), `latency_ms`, and `releases`, the last 20.
- One logbook entry a press: "Entrance lock opened by Max (in-ring, 820 ms)".
- The same in the bus event `door_released`, and kept across restarts.

### Holding the door open

One release drives the lock for the lock-release time that is set at the
entrance panel, usually about two seconds. The release command has no field
for a duration. So to keep the door released for longer, the release is
sent again and again.

- Option **Hold the door open**, or `number.*_hold_the_door_open`: 0 to 30
  seconds. 0, the default, is one release.
- A press sends the first release as always and is done. Further releases
  follow every 3 seconds (option **Time between the releases of a hold**)
  until the time is up. 15 seconds are five releases.
- A press while the door is held makes the time start again. It sends no
  release of its own, and never more than one row runs for a door.
- `button.*_stop_holding_the_door` ends it at once. The lock still finishes
  the release it has.
- Each further release takes the cheapest path that is valid then: inside
  the call if you answered one, on a connection of its own otherwise. A ring
  that comes meanwhile is never answered for a release; those releases are
  skipped. A link that went down is not raised for one. A refusal by the
  panel, which is what a call of another flat on the bus looks like, ends
  the hold. With the bus guard tripped a press is one release and no hold.
- One logbook entry a press, written when the hold is over: how long, how
  many releases, and what ended it.

**Duty cycle.** These are pulses, not a held relay. With a lock-release time
of 2 s and a release every 3 s the strike is powered two thirds of the time.
An ordinary strike is made for short pulses and gets warm when driven for
long. That is why 30 seconds is the limit. Set the time between releases to
the lock-release time of your panel; shorter gains nothing.

**The hardware way.** If the door should always stay released for 15 seconds,
do it at the door, not here. An installer can raise the lock-release time at
the entrance panel; the range depends on the panel. For more than the panel
allows, a time relay between the panel's lock output and the strike holds it
for a set time, and a strike rated for continuous duty is then needed. A
strike with a mechanical day latch keeps a door open without power.

### How long a press takes

A press is done when the command is out. Pressing again while it is on its way
sends nothing more: the second press joins the first.

| When | What a press does | What it waits for |
|---|---|---|
| Nobody rings | one command on a connection of its own | the panel's answer to it |
| During a ring | answer, then release inside the call | the panel confirming the answer, at most 1.5 s, then 0.4 s for a refusal |
| In a call you answered | release inside the call | 0.4 s for a refusal |
| Link down | reconnect, then as above | the reconnect |

The integration replies to a ring the moment it arrives, without answering,
so that a press does not have to start there. Each press fires
`comelit_vip_event` with `type: door_released`, `ok`, `path` and `ms`, and
`steps_ms` with the time of each step. The diagnostics list the last 20
presses under `door_presses`.

About every 50 minutes the integration replaces its connection to take a
fresh registration lease. That shows as a reconnect without a disconnect, and
is counted as `planned_recycles`. It takes a second or two. A press in that
moment waits for it. It is skipped while a call is up.

The buttons **Answer** and **Hang up** do just that. An answered call in which
you press a door button stays up until you hang up or the panel ends it. A
ring that nobody here answered cannot be hung up from here: it belongs to the
other stations too.

When the panel closes the connection, the log names the last command sent
before it and whether a call was up. The same is in the diagnostics.

## Kit mode and Building mode

A 6741W runs in one of two modes. The mode is set with **DIP switch 1 of
block S3** on the back of the monitor (manual MT_6741): **ON is Kit mode,
OFF is Building mode**. It decides whether Home Assistant can reach the
monitor at all.

| | Building mode (S3-1 OFF) | Kit mode (S3-1 ON) |
|---|---|---|
| Standby power | 0.1 W | 1.9 W |
| Wi-Fi between calls | off | on |
| Answering calls, door release during a call | yes | yes |
| Self activation (video without a ring) | no | yes |
| Actuator control | no | yes |
| WiFree "Link" key programming | no | yes |

- **Building mode.** The monitor switches its Wi-Fi off between calls. A call
  on the bus or a touch on its screen wakes it. Nothing sent over the network
  wakes it. Door release and video work only during a call or right after
  it. A monitor in Building mode cannot call the entrance by itself. That is
  how the monitor is made, not a limit of this integration, and it is why
  the integration refuses a live view, a snapshot and a grabbed video in
  Building mode with an error instead of trying.
- **Kit mode.** The monitor stays on the network. Kit mode does everything
  Building mode does and adds self activation and actuator control.

**Kit mode has limits.** It needs one of these controllers, and the system
has to stay within the unit counts of the manual:

| Controller | Internal units at most | Of them 6741W at most |
|---|---|---|
| 1210 or 1210A | 20 | 10 |
| 1209 | 16 | 4 |
| 4888C | revision 053 or later; counts as in the manual | |

Beyond these limits the manual says the 6741W must be set to Building mode.
So a monitor in a larger building is in Building mode for a reason, and its
owner cannot simply switch it. Ask the installer before you move the switch.
The manual also reserves the code `*240` for the concierge switchboard.

**A kit is not Kit mode.** Comelit sells bundles called "KIT RANGE", for
example an entrance panel, a 1209 controller and a 6741W in one box, and a
product family called "SimpleKit". Those are catalogue names. A monitor
bought in a bundle is the same monitor, speaks the same protocol, and is in
whatever mode its switch S3-1 says. In this documentation "Kit mode" always
means the switch position, written "Kit mode (S3-1 ON)" where it could be
mistaken.

**How the integration knows the mode.** It cannot see the switch. It reads
the flag `sbc.pm-always-on` from the monitor's configuration and shows it as
the binary sensor **Power management always on**. Off is taken as Building
mode, on as Kit mode. This is an inference from the flag's name, from the
vendor's app, which shows the same flag as a kit or building label, and from
one monitor. That the flag follows the switch one to one is not proven. The
option **Monitor mode (DIP switch S3-1)** overrides it; set it if the sensor
and your switch disagree.

What the integration does about it:

| | Building mode, or unknown | Kit mode |
|---|---|---|
| Keep-awake probe | after 240 s of silence, as upstream. No traffic keeps a sleeping monitor awake. | after 30 s of silence |
| While the link is down | the port is tried every 3 s (option **Wake probe interval**) | reconnect after 5, 10, 20, then every 30 s |
| Door or actuator press with the link down | one quick attempt, then the error "The panel is asleep (Building mode). Opening works only during a call." | reconnects at once and retries for 20 s |

### Building mode: events are best effort

In Building mode Home Assistant is not connected when somebody rings. The
ring wakes the monitor, the monitor joins the Wi-Fi, and only then can Home
Assistant connect. This integration makes that as short as it can:

- While the link is down it tries the monitor's port every 3 seconds. A try
  is a plain TCP connect. The token is sent only once the port answers.
- When the port answers it authenticates and registers for calls first, and
  reads the configuration after that. The call is delivered to whoever is
  registered.
- A call reported within 10 seconds of such a wake carries `late: true`.
- The event entity **Panel woke**, and `comelit_vip_event` with
  `type: panel_woke`, fire on every wake. A touch on the monitor's screen
  wakes it too, so this event does not mean that somebody rang.
- The diagnostics show how long the last connect took, from the port
  answering to the registration.

Whether the panel hands a ring that is already under way to a client that
registers late is not documented. The Comelit app works that way after a
push, so it is likely. Expect ring events to be late or, at times, missing.
**For reliable events use Kit mode.**

None of this touches the bus.

The keep-awake probe is a `server-info` request. The monitor answers it by
itself. It starts nothing on the shared bus.

A press on a door or actuator button is never lost in silence and never kept
for later. It is sent now, or it fails with an error in the UI and a persistent
notification. The buttons stay available while the link is down for this
reason: Home Assistant drops a press on an unavailable entity without a word.

Home Assistant can start while the monitor is asleep. The integration keeps
the address books of the last connection in its config entry, without the
monitor's cloud settings, and creates the entities from them. The very first
setup needs the monitor awake: tap its screen, then add the integration.

The **Connection** binary sensor and the **Last connected** sensor show the
link. The diagnostics download adds the time since the last word from the
monitor and the counts of disconnects, reconnects and keep-awake probes.

If the panel closes the connection three times within two minutes, the log
says so. That is not a rejected token. The usual cause is a second client on
the same app user.

The **Reconnect** button reconnects at once. An automation can press it when
your access point reports that the monitor joined the Wi-Fi.

## Options

The options form is in groups; only **Live view** is open when the form
opens. The labels below are the ones of the form. The options are stored
flat, under the key in the last column.

| Group | Option | Default | Meaning | Key |
|---|---|---|---|---|
| Live view | Live view without a ring (calls the entrance on the shared bus) | off | Allows calls of Home Assistant's own to the entrance. Kit mode (S3-1 ON) only. | `live_view` |
| Live view | Longest call to the entrance in seconds | 30 | A live view lasts this long from its start, 10 to 120. The slider `number.*_live_view_timeout` sets it too, also for a live view that is up. One call carries at most the seconds of call per minute below; `sensor.*_live_view_ends` says what was granted and why. | `live_view_seconds` |
| Live view | Sound in the live view | on | The call of the **Live view** switch opens the sound: you hear the entrance and can talk. Off: picture only. A snapshot and a grabbed video are always silent. | `live_view_sound` |
| Picture | Picture size to ask for | 320x240 | A 6741W has 320x240 and 640x240; larger gives 640x240. See [video settings](docs/video-settings.md). | `video_size` |
| Picture | Frame rate to ask for | 16 | 1 to 30. A 6741W sends 15.5 at most and does not honour 5. | `video_fps` |
| Picture | Rate field of the video request | auto | 0, 512, 1000 or 1024. Auto is 0 for 320x240 and 1000 for larger. | `video_bitrate` |
| Advanced: picture | Ask for a key frame every | 0 s | 0 leaves it to the panel: one every four seconds. 1 or 2 gives a viewer that joins late its picture sooner. 0 to 10. | `video_key_frame_seconds` |
| Talking and speech | Quick replies, one per line | three German sentences | At most eight. Each becomes a button. A single `-` means none. | `quick_replies` |
| Talking and speech | Volume of spoken text and sounds | 100 % | 0 to 200. Not for the live microphone. | `talk_gain` |
| Talking and speech | Saying something answers the ring | on | Off: replies are refused until the ring was answered. | `speak_auto_answer` |
| Talking and speech | Longest conversation of the satellite in seconds | 60 | 10 to 85. | `conversation_seconds` |
| Talking and speech | Live transcript of what the visitor says | off | See [Live transcript](#live-transcript). | `live_transcript` |
| Talking and speech | Speech-to-text engine for the live transcript | the pipeline's | An `stt.*` entity. | `transcript_stt` |
| Talking and speech | Allow a speech-to-text engine that is not local | off | Without it a cloud engine is refused. | `transcript_cloud_ok` |
| Talking and speech | Keep transcripts of the satellite's conversations | off | Save the satellite's conversations as text. | `transcripts` |
| Talking and speech | Keep a transcript file of each call | off | With the live transcript on: save each call's transcript as a file. See [Recording a ring](#recording-a-ring). | `call_transcripts` |
| Talking and speech | Days to keep transcripts | 30 | 1 to 365. | `transcript_days` |
| Advanced: talking and speech | Pause that ends an utterance | 500 ms | 300 to 1500. | `transcript_vad_ms` |
| Advanced: talking and speech | Show interim text while somebody is still speaking | on | Transcribes a long utterance again every 1.5 s. | `transcript_interim` |
| Advanced: talking and speech | Tell a voice from noise with the voice detector of Assist | on | Off: the sound level decides where an utterance starts. | `transcript_voice_detector` |
| Advanced: talking and speech | Speaker identification service (experimental, local only) | empty | A local address only. | `speaker_id_url` |
| Door | Hold the door open | 0 s | See [Holding the door open](#holding-the-door-open). 0 to 30. | `door_hold_seconds` |
| Door | Time between the releases of a hold | 3 s | 1 to 10. | `door_hold_interval` |
| Ring | Preview on ring | on | Join a ring from an entrance without answering; keep its first picture. Also replies to the ring at once, which makes a door press quicker. | `preview_on_ring` |
| Ring | Preview clip in seconds (0: no clip) | 5 | Longest clip of a ring, 0 to 90. The clip ends with the ring. 0: picture only. | `preview_clip_seconds` |
| Ring | Record a ring answered here, with sound | off | Picture and sound of a ring that Home Assistant answers, until the call ends, at most 3 minutes. See [Recording a ring](#recording-a-ring). | `record_answered` |
| Ring | Days to keep pictures, clips and recordings (0: the last 40 ring files) | 0 | 0 to 365. Deletes older files of the clip folder, checked every hour. 0: the last 40 ring files are kept, as before. | `media_days` |
| Ring | Answer a ring nobody took after (0: never) | 0 s | 0 to 60. Answers a ring from an entrance that no other station took in this time. Not while the responder mode is on. | `auto_answer_seconds` |
| Ring | Take a picture when somebody rings | off | Capture a still after the ring so the camera card shows the last visitor. Places a call; needs **Live view without a ring**. | `snapshot_on_ring` |
| Ring | Record a clip when someone rings | off | Save a clip after the ring. Places a call; needs **Live view without a ring**. | `record_on_ring` |
| Ring | Clip length in seconds | 15 | How long that clip runs, 5 to 120. | `record_seconds` |
| Ring | Folder for clips | `comelit_vip` inside Home Assistant's media folder | Where clips are written. Must be a media folder or an allowed path. On Home Assistant OS and in Docker that is `/media/comelit_vip`; in a venv it is `media/comelit_vip` under the configuration directory. | `record_path` |
| Recording and troubleshooting | Debug capture (days) | 0 | See [The long debug capture](#the-long-debug-capture). 0 to 14. | `capture_days` |
| Recording and troubleshooting | Parts the log level applies to (none: all) | none | Narrows the level of `select.*_log_level` to the chosen loggers; the others stay at info. See [Debugging](#debugging). | `log_subsystems` |
| Advanced: troubleshooting and experiments | Protocol trace switches itself off after | 30 min | 1 to 240. | `trace_minutes` |
| Advanced: troubleshooting and experiments | Protocol trace also to a file | off | Also writes `comelit_vip/trace-<time>.log` in the configuration folder. | `trace_file` |
| Advanced: troubleshooting and experiments | Debug capture: largest size on disk | 2048 MB | The oldest hours go first. 50 to 20000. | `capture_max_mb` |
| Advanced: troubleshooting and experiments | Debug bundle: hours of capture to include | 24 | 0 leaves it out. Up to 168. | `capture_bundle_hours` |
| Advanced: troubleshooting and experiments | Experiment switches for calls of our own | empty | One line of switches that changes how every call of our own is set up. Empty is the call of 0.3.5. From 0.3.7 also the talk buffer (`talk_200`), which holds on an answered ring too. From 0.3.9 also noise suppression and gain before speech-to-text (`stt_noise`, `stt_gain`) and `building_no_actuators`. See [the experiment plan](docs/experiment-plan-audio-start.md) and the upgrade notes of [0.3.7](docs/upgrade-0.3.7.md) and [0.3.9](docs/upgrade-0.3.9.md). | `experiment` |
| Connection | RTSP port | 8554 | Port the built in relay listens on. | `rtsp_port` |
| Connection | Let other devices reach the stream | off | Bind every interface instead of loopback. | `expose_stream` |
| Connection | Address other devices should use (for example for Frigate) | detected | Host to advertise in `camera.attributes.stream_url`. | `rtsp_host` |
| Connection | Monitor mode (DIP switch S3-1) | automatic | Building or Kit. Automatic infers it from `pm-always-on`. | `monitor_mode` |
| Advanced: connection and bus | Keep-awake interval in seconds (empty: by mode) | by mode | Seconds of silence before a `server-info` probe, 10 to 240. Empty: 30 in Kit mode, 240 otherwise. | `keepalive_interval` |
| Advanced: connection and bus | Kit mode: longest wait between reconnect attempts in seconds (empty: 30) | 30 | Kit mode. 5 to 600 seconds. | `reconnect_max` |
| Advanced: connection and bus | Wake probe interval in seconds | 3 | How often the monitor's port is tried while the link is down, unless the monitor is in Kit mode. 1 to 30. | `probe_interval` |
| Advanced: connection and bus | Seconds of call per minute on the shared bus | 45 | How long the relay's own calls may hold the bus within a minute, 5 to 60. | `call_budget` |
| Advanced: connection and bus | Pause after a call of our own | 20 s | The longest the next one is refused. 0 to 120. | `call_cooldown` |
| Advanced: connection and bus | Pause once the panel has closed the call | 5 s | The panel closes its side of a call a moment after the hang-up. The next live view waits this long from then, not the whole pause; busy is tried again after 2 s and 4 s. 0: always the whole pause. | `call_cooldown_min` |

The log level itself is not in the form. It is set with `select.*_log_level`
and stored as the option `log_level`.

## Video

The panel sends video only inside a call. A call holds the Simplebus riser,
which all flats share. So this integration is careful with calls.

There are two kinds of call:

- **A ring.** Somebody rang. The bus is in use anyway.
- **A call of Home Assistant's own** to the entrance, when nobody rang. Comelit
  calls it self activation. It works in Kit mode (S3-1 ON) only.

### Picture and sound of a ring

While a visitor rings, the camera stream works without any option and without
a button. The relay joins the ring's own call. The bus is in use anyway.

- Before an answer: video only. Watching does not answer. The wall monitor
  and the phones keep ringing.
- After **Answer**: video, the sound of the entrance, and talk-back. See
  [docs/two-way-talk.md](docs/two-way-talk.md) for go2rtc, WebRTC and the
  microphone.
- When the last viewer of an answered call leaves, the call is hung up.
- **Preview on ring** (on by default) joins every ring from an entrance by
  itself, without answering, and keeps the first picture and a short clip.

### Preview on ring: what happens when

Times are from the moment the ring reaches Home Assistant. The panel's own
times are from other people's measurements on a 6741W; yours may differ.

| When | What |
|---|---|
| 0 s | `ring` event. The integration replies to the ring without answering. |
| 1 s | It joins the ring's call and asks for video. An ffmpeg starts reading the relay. |
| 2 to 4 s | The first key frame. The picture is saved as `ring-<time>.jpg` in the clip folder and becomes the camera's still. Event `ring_preview` with `stage: picture`, `snapshot`, `snapshot_url`, `first_frame_ms`. |
| 7 to 9 s | With the default of 5 s the clip is done: `ring-<time>.mp4`, H.264 baseline, index in front, no sound. Event `ring_preview` with `stage: clip`, `video`, `video_url`. A longer clip (up to 90 s) ends with the ring. |
| any time | **Answer**: the sound opens on the channels the preview already has. Nothing is set up again. If no sound comes within 4 s, the call is joined once more on fresh channels. |
| end of the ring | The preview ends with it. A clip that was cut short is still a valid file. |

`snapshot_url` and `video_url` are paths under `/media/local/`, as phone
notifications take them. They are empty if the clip folder is not inside Home
Assistant's local media folder.

The preview never answers and never places a call. It does not count against
the bus guard. The last 40 ring files are kept and older ones deleted, unless
**Days to keep pictures, clips and recordings** is set: then the age decides.

### Who holds the call, and what happened

Only one station holds a call: Home Assistant, the wall monitor, or another
app. `sensor.*_call_holder` says which, as far as the panel tells:

| State | Meaning |
|---|---|
| `nobody` | No call. |
| `ringing` | A visitor rings and nobody has answered. |
| `home_assistant` | Home Assistant answered (button, notification, quick reply, responder, auto-answer). |
| `elsewhere` | The wall monitor or another app took the ring, or took over a call Home Assistant had. Home Assistant gets no sound now; a live view shows a picture only, and a door release can be refused as busy. |
| `live_view` | A live view of Home Assistant's own. |

The panel does not say when another station hangs up, so `elsewhere` is
kept for 90 s, or until the next ring, or until a live view of Home
Assistant's own gets sound: then the other station is done and the holder is
`live_view` (`taken_over_here`). A door release refused as busy sets it
again, unless a live view of our own is up (then the panel is busy with us).
An answer that loses the ring to another station in the same moment fails
with a reason instead of looking answered. Attributes: `since`, `reason`,
`until`, `ring_id`, and `recent`, the last 30 entries of the timeline, newest
first. The timeline is kept across restarts.

`event.*_call_activity` fires for each entry of the timeline, and the bus
gets `comelit_vip_activity` with the same data (plus `call_holder` when the
holder changes). The types:

| Type | When |
|---|---|
| `ring`, `floor_call` | A ring at the entrance, the bell at the flat door. |
| `answered` | Home Assistant answered; `by` says who or what. |
| `answered_elsewhere` | Another station took the ring (cause 10). |
| `taken_over` | Another station took over a call Home Assistant had answered (cause 10). |
| `taken_over_here` | A live view of our own got sound while another station was taken to hold the entrance: that station is done, the live view has it. |
| `hung_up` | A call answered here ended; `side` is `home_assistant` (with `by`) or `other`. |
| `ended_elsewhere` | A ring ended before an answer here, with cause 0, sooner than the panel gives up: another station or the entrance ended it. |
| `missed` | Nobody answered; the panel gave up. |
| `live_view_started`, `live_view_ended` | A live view of our own. Started while another station holds the entrance, it carries a `reason`: picture only. |
| `no_sound` | A call that should have sound has none 10 s after the answer or the start. |
| `door_opened`, `door_refused` | A door release from Home Assistant, with `by`; refused with the panel's reason. |
| `door_elsewhere` | A door message the panel sent about another station, when it sends one. Display only. |
| `action_failed` | An answer, hang-up, quick reply, live view or action that failed, with `reason` and `by`. |

The dashboard views in `docs/` show the holder in the status line, and a
"Verlauf" card renders `recent`. The HA logbook lists the event entity.

### Recording a ring

Three options, each off by default, keep more of a ring. Each of them
records or stores personal data of the people at the entrance: their
picture, what they say, or both. Whether you may do that, for how long, and
what you must tell them depends on the law where you live, and at a shared
entrance on the other residents too. Check it before you switch anything on.

- **Preview clip in seconds**: the clip of the preview runs until the ring
  ends, at most this long (up to 90 s). Picture only. A 6741W sends no sound
  before an answer.
- **Record a ring answered here, with sound**: when Home Assistant answers a
  ring (the answer button, a notification, the talk card, the responder,
  the answer after a wait), an ffmpeg on the relay records picture and sound
  until the call ends, at most 3 minutes, as `ring-<time>-call.mp4` next to
  the ring's picture and clip. Event `call_recording` with `ring_id`,
  `video` and `video_url`. The recording keeps the answered call up as a
  viewer would, until the panel or a hang-up ends it.
- **Keep a transcript file of each call** (with the live transcript on):
  when a call ends, its turns are written to `transcripts/<date>/` in the
  clip folder as `.txt` and `.json`. The file of a ring is named like the
  ring's picture and clip (`ring-<time>.txt`) and lists the picture, the
  clip and the recording. Event `call_transcript` with `ring_id`, `json`,
  `text_file`. They are deleted after **Days to keep transcripts**.

A ring taken at the wall monitor or in the Comelit app is never recorded
with sound: the panel ends Home Assistant's part of it with cause 10
(answered elsewhere), and the sound never starts. Only a ring answered in
Home Assistant has sound. **Answer a ring nobody took after** answers a
ring that nobody took in the time set, for example to record or transcribe
it; the visitor hears nothing unless somebody talks. The other stations stop
ringing once it answers. It does nothing while the responder mode is on.
It is meant for use with the recording or the live transcript: on its own it
takes the ring from the other stations and nobody is on the call.

**Days to keep pictures, clips and recordings** deletes the stills, clips,
recordings and grabbed videos in the clip folder that are older than that,
at the start and every hour. Transcripts follow **Days to keep
transcripts**. To keep the files on a NAS, add a network storage with the
usage "Media" in Home Assistant (Settings > System > Storage) and set
**Folder for clips** to a folder on it, for example
`/media/<storage name>/comelit_vip`.

The attribute `last_ring_timing` of `sensor.*_call`, and the diagnostics, hold
the measured times of the last ring: `first_frame_ms`, `snapshot_ms`,
`clip_ms`, and after an answer `answer_ms` and `answer_to_audio_ms`.

After an explicit answer the call is kept for 30 seconds even if nobody
watches yet, so that a view opened from a notification still finds it.

The sound is G.711 A-law. The relay offers it as a second RTSP track to a
client that asks for the ONVIF backchannel, as go2rtc does, and to any client
while a call has its sound open. A third track takes the viewer's microphone.

### Speaking and listening at the entrance

The entrance panel is an **Assist satellite**, `assist_satellite.*_entrance`:
Home Assistant's own model of a device that speaks and listens. It works
inside the call of a ring from an entrance, and nowhere else. It never places
a call.

- `assist_satellite.announce` says a text or plays a sound at the entrance.
- `assist_satellite.start_conversation` says an opening line, then listens to
  the visitor and lets the satellite's Assist pipeline answer, turn by turn:
  speech-to-text, the conversation agent or LLM, text-to-speech.
- `assist_satellite.ask_question` asks and returns what the visitor said.

The pipeline is chosen with `select.*_assistant`, as for any satellite. Its
text-to-speech engine, language and voice are what the visitor hears. Nothing
about voices is configured in this integration.

What the integration adds is the conversion. Sound for the visitor becomes
G.711 A-law at 8 kHz and goes to the panel in 20 ms frames. Speech that
arrives as 16 bit WAV is converted piece by piece while the engine is still
making it, so with an engine that streams the first words go out before the
last are rendered. Anything else goes through ffmpeg as a whole. The
visitor's sound is decoded to 16 bit PCM at 16 kHz for speech-to-text. It is
telephone sound, 300 to 3400 Hz: use a speech-to-text model that copes with
that. Whisper models do; models trained on wide-band close-up speech only may
not. The chime Home Assistant plays before an announcement is left out.

A conversation ends when the visitor says nothing for one turn, when the call
ends, or after the time limit in the options (60 s by default; the panel ends
a call about 90 s after the sound opened).

A quick reply is rendered once and then kept in memory, by text, volume and
pipeline; all of them are rendered ahead shortly after the start. From then
on a press has nothing to wait for: the first frame goes out within one
20 ms step. `last_said.latency_ms`, and `history.latency` in the
diagnostics, give the time from the request to the first frame.

**Quick replies** are a list of short texts in the options, one per line.
Each is a button and can be said with `comelit_vip.quick_reply` (`reply`: its
number from 1, or its exact text). `comelit_vip.speak` (`text` or `media`) is
a thin wrapper over the satellite's announcement. `comelit_vip.answer` and
`comelit_vip.hangup` do what the buttons do.

If the ring was not answered yet, speaking answers it first. The option
**Saying something answers the ring** turns that off. Either way it happens
only on an action of yours.

After a reply the call stays up for 30 seconds, then it is hung up unless
somebody watches or listens.

### Responder mode: the satellite answers for you

For when nobody is home. With the switch **Responder mode** on, the Assist
satellite may answer a ring by itself and talk with the visitor through its
pipeline, for example an LLM that knows what to tell a courier.

The flow is an automation, not part of the integration, so that you can read
and change it: the blueprint
[`responder.yaml`](blueprints/automation/comelit_vip/responder.yaml). It waits
a while so that somebody at home can answer first, optionally asks an AI task
who is at the door from the preview picture, and then calls
`assist_satellite.start_conversation` with your instructions.

What the integration itself enforces, whatever an automation or a model does:

- **The responder never opens anything.** While the satellite converses, a
  door or actuator command is refused unless a person pressed the button in
  Home Assistant. An automation, a notification action, an agent and a tool
  call of a language model are all refused. The door buttons are not exposed
  to Assist, and the satellite has no intent for them.
- **Off unless you switch it on.** With the switch off, a conversation needs a
  ring that somebody answered.
- **A resident comes first.** A ring taken at the wall monitor or in the app
  is gone for the responder, and a conversation ends with its call.
- **Time limit.** A conversation ends after the time in the options, 60 s by
  default, and the panel ends any call after about 90 s.
- **It never places a call.**

What you have to mind yourself:

- **Do not announce that you are away.** A responder that says "we are on
  holiday" tells every stranger that the flat is empty. The blueprint's
  default instructions forbid it. Change that only if you mean to.
- **Privacy.** The visitor's voice, and the picture if you use the
  classification, go to whatever your pipeline and AI task use, which may be
  a cloud service. At a shared building entrance other people's visitors ring
  too. You are responsible for what the law asks there: telling people, and
  a reason to process their data at all. Nothing is recorded or written down
  by default.

**Transcripts** are off by default. With the option on, each conversation of
the satellite is saved under `transcripts/<date>/` in the clip folder, as
`.json` and `.txt`: time, entrance, call type, what an automation noted about
the visitor, and each turn. They are deleted after 30 days (option). The
action `comelit_vip.delete_transcripts` deletes all of them. The bus event
`conversation_transcript` is fired after every conversation; it carries the
text only if transcripts are on. Calls that you take yourself are kept as
files only with **Keep a transcript file of each call**; calls taken at the
wall monitor are never transcribed.

**Who is speaking** (experimental, off by default). Home Assistant has nothing
for telling voices apart, so the integration can ask a small service on your
own network: see [contrib/speaker-id](contrib/speaker-id). Set its address in
the options; an address outside the local network is refused.

- A visitor's first words are compared once and then dropped. Nothing of an
  unknown voice is stored, here or in the reference service.
- Nobody is enrolled automatically. `comelit_vip.enroll_voice` adds a sample:
  `name` and a `file`, or `record_seconds` from the answered call that is up.
- `comelit_vip.delete_voices` deletes one name or everything.
- The result is on the bus as `speaker_identified`, in the attributes of the
  responder switch, and it is told to the agent before its next turn.

A voice print is biometric data (GDPR Art. 9). Enroll only people who agreed.
You are responsible for their consent and for informing visitors.

### Live transcript

Off by default. With the option **Live transcript of what the visitor says**
on, whatever a visitor says while a call has its sound open is turned into
text: an answered ring, a live view with sound, a conversation of the
responder.

- `sensor.*_live_transcript`: the latest utterance. Attributes: `turns`, a
  list of `{t, who, text}` with `who` being `visitor` or `wir`; `partial`,
  the text of an utterance that is still being spoken; `call_id`; `active`.
- `sensor.*_last_transcript`: the last call that had a transcript, with its
  `turns`, and `recent`, a line for each of the ten calls before it.
- Bus event `comelit_vip_event` with `type: transcript_segment` for every turn.
- What Home Assistant says, quick replies and announcements, is added as
  `wir` from the known text. Only the visitor's side goes to the engine.
- The transcripts of the last 50 calls are kept with the history, for the
  days set in **Days to keep transcripts**. `comelit_vip.delete_transcripts`
  and `comelit_vip.clear_history` delete them.
- A card for the dashboard is in
  [`docs/intercom-view-generic.yaml`](docs/intercom-view-generic.yaml).

**How it is made fast.** The entrance's sound is decoded and doubled to 16 kHz
in one step on the event loop. The voice detector of Home Assistant's Assist
pipeline (microVAD) finds where an utterance starts and ends; a pause of
500 ms ends it (option, 300 to 1500). The sound is streamed to the engine
while it is still being spoken, with 500 ms from before the detector heard
the voice, so that after the pause only the engine's own time is left. The engine is woken with a moment of silence when a ring or
a live view starts. An utterance is cut after 10 seconds. The diagnostics
give the time from the end of speech to the text, as p50 and p95, under
`history.live_transcript`; against the test engine the integration adds less
than 50 ms.

**Noise is not speech.** An entrance hisses, and a speech-to-text engine
makes words of noise: "Yeah.", "Thank you.", "Untertitel der
Amara.org-Community". Three things keep them out. An utterance starts only
after 100 ms of voice in a row. Its text is dropped if it had less than
200 ms of voice in it. And a text that is one of those filler words alone is
dropped, so a visitor who says nothing but "Ja" is not written down either.
The debug log of `satellite` has one line an utterance, with the milliseconds
of voice, the detector's highest answer, and `kept` or why it was dropped;
and one line a call, which tells a detector that heard nothing from an
entrance where nobody spoke. The detector listens to telephone sound, 8 kHz,
which is less than it was made for: a clear voice at the door is heard, a
quiet one further away may not be. If a visitor who speaks is not written
down, turn **Tell a voice from noise with the voice detector of Assist** off;
then the sound level decides, as up to 0.3.4, with the three rules above.

**Interim text.** Home Assistant's speech-to-text interface returns one result
per utterance and has no partial results. So an utterance that goes on is
transcribed again every second and a half, and that text is shown as
`partial` until the final one replaces it. This costs the engine extra work
and can be turned off.

**Which engine.** A local one. The integration uses the engine of the
entrance's Assist pipeline, or the one chosen in the options. An engine that
is not known to run locally is refused unless you tick the box that allows
it. The sound is telephone sound, 8 kHz, doubled.

- Fastest for whole utterances: a Wyoming server with Parakeet TDT, which
  transcribes a five second utterance in about half a second on modest
  hardware. With a 500 ms pause that is text about one second after the
  visitor stops.
- Whisper models also cope with telephone sound, and are slower. Use a small
  or distilled model.
- Real partial text needs an engine that streams, such as a sherpa-onnx
  streaming zipformer, and an interface that passes partial results on. Home
  Assistant's does not yet, so such an engine would not show text sooner here.

**Privacy.** This turns the speech of people at a shared entrance into text
and keeps it. That is personal data. You are responsible for telling visitors
and for a reason to do it at all. The text is never written to a log; logs
and diagnostics hold lengths and times only. The sensors' `turns` and
`partial` are kept out of Home Assistant's recorder, but the sensor's state,
the latest utterance, is recorded like any state: exclude the two sensors in
the recorder if you do not want that.

### Calls of our own in Kit mode (S3-1 ON), bus-friendly

Calls of Home Assistant's own are **off by default**. The option **Live view
without a ring** switches them on. Even then:

- Only an explicit action starts one: the button **Start live view**, the
  button **Update snapshot**, the button or action **Grab video**, and the two
  ring options if you turned them on.
- Opening the camera never starts one. Dashboards, still pictures, stream
  preloading and the stream keep-alive all open the camera without anybody
  asking. The stream answers `503` unless a button allowed a call in the last
  20 seconds.
- A call is hung up after 30 seconds, whoever is still watching. The option
  **Longest call to the entrance** allows 10 to 120.
- A call is hung up within 2 seconds after the last viewer left.
- A ring ends a call of our own at once. No call is placed while a ring or
  another call is up, and none is placed again after the panel said "busy".
- The camera's still picture is the last snapshot, or a grey placeholder. A
  still never places a call.

**The switch Live view** (`switch.*_live_view`) is the simplest way. On calls
the entrance, off hangs up. It goes off by itself: at the timeout, when
somebody rings, when the panel ends the call, and when the bus guard steps
in. Its state is the real state of the call.

- `number.*_live_view_timeout` sets how long the next call may last, 10 to
  120 s. It starts at the option **Longest call to the entrance** (30 s). A
  call never lasts longer than the bus guard still allows in that minute
  (45 s by default), whatever the slider says.
- `sensor.*_live_view_ends` is the time the call ends, for a countdown. The
  switch has `remaining_seconds` and `until` as attributes.
- **Sound.** The switch opens the sound with the call, as the talk key of a
  monitor does after a self activation: you hear the entrance, and the card's
  microphone, the quick replies, `comelit_vip.speak` and
  `assist_satellite.announce` are heard there. The option **Sound in the live
  view** turns it off. This opens a microphone and a speaker at an entrance
  where nobody rang, in a building you share. It happens only on your switch,
  and each call is logged with who started it. A conversation of the
  satellite, and so the responder, is never held on a live view. A snapshot
  and a grabbed video are silent.
- **The pause after a call.** A 6741W needs a while to end a call: it was
  seen to send frames on it for a minute and to refuse a new call as busy
  meanwhile. So the release now closes the connection from our side as well,
  the panel's last frames are answered, and for 20 seconds (option **Pause
  after a call of our own**) the next call is refused here, in words, with
  the seconds left, instead of being sent. A frame that still comes on the
  old call puts the next one off by another 5 seconds. A "busy" within 90
  seconds of our own call is taken as that, starts the pause again, and is
  no strike for the bus guard. `sensor.*_live_view_possible_again` and the
  switch's `cooldown_until` and `cooldown_seconds` show it.
- **When the sound comes.** On a 6741W the first sound of a call of our own
  came 5.5 to 6.2 s after the setup, the picture after 1 to 2 s. Since 0.3.3
  the setup sends the audio request once before the voice status, as on an
  answered ring, and asks again after 0.5 s, 1.5 s and 3.5 s while no sound
  has come. `first_audio_ms`, `first_video_ms` and `audio_nudges` in the
  diagnostics tell whether that helps; the delay may be the panel's own.
- A card that opens the stream while the switch is on joins the call. It
  cannot start one while the switch is off, and it cannot keep the call past
  the timeout.
- The switch needs the option **Live view without a ring**, as every call of
  our own does, and Kit mode. Two steps on purpose: the option says that this
  installation may use the shared bus for looking, the switch says when.

Or, without the switch: press **Start live view**, then open the camera within
20 seconds. One press allows one call, which ends when the viewer leaves.

The diagnostics count these calls and their seconds, and list the last 20 with
who or what started each.

What stays off the bus: the keep-awake probe, the registration, reading the
configuration. The monitor answers those by itself. A door release and an
actuator are one short command each, sent only on a button press.

### Grab a video on demand

The action `comelit_vip.grab_video` calls the entrance, records a clip, hangs
up as soon as the clip is done, and returns the paths. Kit mode only. It needs
**Live view without a ring**.

| Field | Default | Meaning |
|---|---|---|
| `duration` | 10 | Seconds, at most 60, and never above the longest call to the entrance. |
| `filename` | `grab-<time>.mp4` in the clip folder | Has to end in `.mp4` and lie in a media folder or an allowed path. |
| `snapshot` | false | Also save the first picture as a JPEG next to the clip. |
| `device_id` or `entry_id` | the only intercom | Which intercom, if there are several. |

It answers with `video`, `snapshot`, `duration`, `frames` and `entrance`, and
with `cut_short_by` if a ring or the time limit ended the call early. It also
fires `comelit_vip_event` with `type: video_grabbed` and the same fields.

It is refused, and never queued, in Building mode, while a ring or call is up,
while the bus guard is tripped, and within 30 seconds of the last grab.

The button **Grab video** does the same with the defaults and a snapshot.

Grab ten seconds and send them to the phones:

```yaml
automation:
  - alias: Entrance clip to the phones
    triggers:
      - trigger: state
        entity_id: input_button.look_at_the_entrance
    actions:
      - action: comelit_vip.grab_video
        data:
          duration: 10
          snapshot: true
        response_variable: clip
      - action: notify.mobile_app_phone
        data:
          title: Entrance
          message: "{{ clip.duration }} s, {{ clip.frames }} pictures"
          data:
            video: "{{ clip.video | replace('/media/', '/media/local/') }}"
            image: "{{ clip.snapshot | replace('/media/', '/media/local/') }}"
```

### What a call gives

### Picture quality

The panel's picture is small: 320x240 at about 16 frames a second, a key
frame every four seconds. It will never look like a modern camera.
Grey or coloured blocks and smeared areas are something else, though: that is
a decoder fed with video it cannot follow. Since 0.3.2 the relay passes on
only what decodes:

- **One stream.** The call takes video on whatever channel the panel uses. If
  two streams arrive side by side, only the first is shown. Mixed together
  they are rubble.
- **From a key frame.** A stream, and every viewer that joins, starts at a
  key frame, with the parameter sets in front of it. When a viewer joins, the
  video request is sent again, which a 6741W answers with a key frame about
  half a second later. The protocol has no request for a key frame as such.
  See [video settings](docs/video-settings.md).
- **Not after a loss.** If a packet is missing or out of order, the rest of
  that group of pictures is held back until the next key frame. The picture
  stands still for up to three seconds instead of breaking up.

Video comes inside the TCP connection, so nothing is lost on the way. A gap
can only come from the panel or from a viewer that does not keep up.

After a call the diagnostics say which it was, under
`bus_guard.last_call.video` and in each entry of `calls_of_our_own.recent`:

| Field | Reading |
|---|---|
| `width`, `height`, `profile`, `fields` | what the panel encodes. `fields: true` is an interlaced picture, which looks squashed or combed in a browser. |
| `fps`, `kbps`, `key_frame_interval_s` | the source. A few hundred kbit/s at this size is all there is. |
| `sequence_gaps`, `packets_lost`, `dropped_until_key_frame`, `resyncs` | loss. All zero and still blocky means the source, or the player. |
| `packets_of_other_streams`, `sources` | more than one source means the panel sent two streams. Before 0.3.2 they were mixed. |
| `queue_drops` | the relay could not hand the video on fast enough. |

**Asking for a better picture.** Three options go into the video request:
the picture size, the frame rate and the rate field. The panel rounds them to
what it has. The diagnostics show both: `requested`, and next to it what
came, `width`, `height`, `fps`, `kbps`, with `granted_as_requested`.

What is known for a 6741W on Simplebus2:

| Asked for | Came |
|---|---|
| 320x240, rate 0 (the default) | 320x240, baseline, 16 fps, about 230 kbit/s |
| 800x480, rate 1000 | 640x240, 15 fps, about 1080 kbit/s, a key frame every 2.7 s |

640x480, other frame rates and other rates are untried; the test plan has
the steps. Do not expect more than 640x480: on Simplebus2 the entrance
camera's picture travels as an analogue signal on the two wires, and the
monitor digitises it. A camera module with more pixels at the entrance does
not change that. `camera-address-book` in the configuration lists further
cameras if the installer set any up; the diagnostics show it under
`raw_configuration`.

**Half-height pictures.** 640x240 is one field of an interlaced picture: all
the columns, half the lines. Shown as it is, it is squashed to half its
height. `half_height_fields` in the diagnostics says so. The stream is passed
on untouched, so the fix is in the player: in the WebRTC Camera card,
`style: "video {aspect-ratio: 4/3; object-fit: fill}"`. Nothing is
re-encoded for this; that would cost the delay of an encoder and a good part
of a small computer's processor for no more detail.

After a lost packet the stream is held back until the next key frame.
`dropped_until_key_frame` counts packets, and a picture of the larger stream
is six or seven packets: 266 packets there are 2.7 s, one key frame interval.
`withheld_after_loss_s` gives the time directly.

In the WebRTC Camera card use `mode: webrtc`. `mse` adds seconds of delay and
carries no microphone. The card scales the small picture up to its width; a
narrower card, or `style: "video {max-width: 640px; margin: auto}"`, looks
sharper than a full-width one.

### The bus guard

The Simplebus riser is shared with the other flats, and a call holds it. So
the relay does not call at will:

- A call that brings no video within 5 seconds is hung up. Its viewers are
  disconnected. It is not repeated.
- A call that ended while somebody still watches is started again at most
  twice.
- The relay's calls may hold the bus 45 seconds within any minute. The option
  **Seconds of call per minute on the shared bus** changes that.
- A call that fails, or cannot be placed because the panel is busy, starts a
  cool-down of 30 seconds. It doubles with every failure in a row, up to 10
  minutes. A call with video ends the row.

While the guard is tripped the stream answers `503` at once and no call is
placed. The **Bus guard** binary sensor is on, the log has a warning with the
reason, and the diagnostics hold the counts and the details of the last call.

A call held by this integration does not stop the doorbell: the wall monitor
still rings, can answer, and can open the door. The panel refuses a new call
from a second client while one is up. While a ring is in progress it refuses
both a call and a door release from this integration (cause 8, "busy"); the
wall monitor and the app are not affected, because they answer the ring. An
unanswered ring keeps the panel busy for about a minute. The panel releases
an answered call when it ends; an unanswered ring it never releases, so the
doorbell reports "call ended" with no cause two minutes after such a ring.

Two options place a call on their own: taking a still after a ring and
recording a clip after a ring. Both are off by default, and both also need
**Live view without a ring**. Because the panel refuses an outbound call during
a ring, both wait for the ring to end and then call the entrance that rang.
Only a visitor's ring counts; a floor call takes no picture.

Expect the first frame two to three seconds after the stream opens, at 320x240
and roughly 12 fps.

### Frigate and other consumers

The relay binds loopback, so out of the box only Home Assistant can open the
stream. Turn on **Let other devices reach the stream** and it binds every
interface instead; the URL is then in each camera's `stream_url` attribute. The
first entrance is served at `/comelit` and every other one at
`/comelit/<its ViP address>`. Nothing else is served: the relay cannot be made
to dial an address the installer never named, and while a call to one entrance
is up a request for another is answered `503`.

The relay has no password, and a `DESCRIBE` starts a call, so any device that
can reach the port can keep the panel in a call for as long as it stays
connected. That does not block the doorbell, but it does block any other
client's calls and the ring captures above.

## Notifications and the intercom view

Two blueprints and a dashboard view are shipped. They are yours to change.

- [`ring_notification.yaml`](blueprints/automation/comelit_vip/ring_notification.yaml):
  one notification per ring, updated in place from text to picture to clip,
  for Android and iOS. The bell at the flat door gets a text of its own,
  with nothing to tap. Buttons: **Annehmen**, **Tür öffnen** (the phone asks
  to be unlocked first), one per quick reply, and **Live**. A tap goes to
  `comelit_vip.ring_action` with the ring's id. The integration does each
  action once and only for that ring, so an old notification opens nothing
  and a restart of Home Assistant loses nothing. Android shows three buttons.
- [`responder.yaml`](blueprints/automation/comelit_vip/responder.yaml): see
  [Responder mode](#responder-mode-the-satellite-answers-for-you).
- [`docs/intercom-view-generic.yaml`](docs/intercom-view-generic.yaml): a
  dashboard of two views. "Türklingel" has a section for the entrance door
  ("Haustür") and one for the flat door ("Wohnungstür"). The entrance shows
  video, sound and microphone through the WebRTC Camera card, at 4:3, only
  while somebody rings, a call is up or the live view runs. At rest it
  shows the last still, and a tap on it switches the live view on. Below
  are a status line, Annehmen, Auflegen, Tür öffnen, the live view switch
  and its duration, the quick replies as their button entities, an
  announcement field, the record of door releases and the transcript. "Technik" has what is measured: the times of
  the last live view, the bus guard, the capture, the timing experiments.
  [`docs/intercom-view.yaml`](docs/intercom-view.yaml) is the same with the
  German entity ids of one installation.
- Timing experiments: [`docs/experiment-plan-audio-start.md`](docs/experiment-plan-audio-start.md).
  The microphone needs Home Assistant opened over `https://`.

Import a blueprint under **Settings > Automations > Blueprints > Import
blueprint** with its GitHub address.

## History across restarts

The last 50 calls, the last 20 door presses, the times of the last ring and
the last missed call, the timings of the last ring and the last picture of
each entrance are kept in Home Assistant's storage. After a restart the
sensors, the list of recent calls and the camera's still are there at once.
No sound is kept there, and nothing anybody said unless the live transcript
is on. The action
`comelit_vip.clear_history` forgets it.

## Debugging

Everything needed to find out what happened is switched from the UI. No YAML.

### Which toggle for which symptom

| Symptom | Do this | Look at |
|---|---|---|
| It reconnected, and you want to know why | nothing: the default level already logs it | log lines of `custom_components.comelit_vip.link`: `connected: <cause>`, `connection ... lost (...)`, `recycling: ...`. The same in the diagnostics under `history.link_events`. |
| A door press was slow or needed repeating | nothing | `history.door_presses` in the diagnostics: path and the ms of each step. For more, **Log level** debug with the part `door`. |
| A ring did not show, or showed late | **Log level** debug, parts `call` and `link` | `ring from ...`, `call from ... ended: cause ...` |
| No picture, no sound | **Log level** debug, parts `media` and `rtsp`; then **Protocol trace** | `media on handle ...`, and the frames in the trace |
| The stream answers 503 | nothing | `binary_sensor.*_bus_guard` and the log of `bus_guard` |
| The responder did something odd | **Log level** debug, part `satellite` | turns and decisions; never the words |
| Anything on the wire | **Protocol trace**, repeat the problem, **Capture debug bundle** | the zip |

### The controls

The log level select, the protocol trace switch, the debug capture switch,
its size sensor and the debug bundle button are disabled by default on a
new installation. Enable them on the device page first.

- `select.*_log_level`: warning, info or debug. Info is the default: at info
  every change of state and every reconnect is logged with its cause. The
  option **Parts the log level applies to** narrows it; the other parts stay
  at info. The choice is an option and survives a restart.
- `switch.*_protocol_trace`: records every protocol frame, in hex, into
  memory: the last 2000. It does not write into the Home Assistant log. It
  switches itself off after 30 minutes (option). With the option **Protocol
  trace also to a file** it also writes `comelit_vip/trace-<time>.log` in the
  configuration folder, at most three files of 10 MB.
- `switch.*_debug_capture`: see [The long debug capture](#the-long-debug-capture).
- `button.*_capture_debug_bundle`: writes one zip into `debug/` in the clip
  folder: `diagnostics.json`, `history.json` (link events with causes, door
  presses with timings, calls, calls of our own, bus guard, ring timings,
  satellite turns as lengths), and `trace.log`.

### The long debug capture

For what takes days to catch: a silent drop, the panel's behaviour after a
call, traffic nobody asked for. Option **Debug capture (days)**, 1 to 14, or
`switch.*_debug_capture`, which runs it for the days of the option, or for
one day if that is 0. It goes on after a restart and switches itself off
when its time is up.

- It writes JSON Lines, compressed, one file an hour:
  `comelit_vip/capture/YYYY-MM-DD/HH.jsonl.gz` in the configuration folder.
- Recorded: every protocol frame in and out, also unknown ones, with channel,
  connection, sequence numbers, opcode, what is known of its fields, and the
  bytes in hex; every debug line of every logger; rings, call ends, door
  presses with timings; the figures of each call.
- Not recorded: the content of sound and video, which is reduced to length,
  payload type, sequence number, timestamp and source; the token; passwords;
  what anybody said, unless the live transcript is on.
- It holds at most 2 GB (option); the oldest hours are deleted first. It
  pauses while less than 5 GB of the disk are free.
- `sensor.*_debug_capture_size` shows the size, with `state`, `until` and
  the folder as attributes.
- The debug bundle takes the last 24 hours of it along (option).
- The Home Assistant log stays as the log level sets it.

Frames carry ViP addresses, also those of other flats if the panel should
ever send such. Keep the files to yourself. To read them:

```sh
python3 tools/capture_summary.py /config/comelit_vip/capture
```

It prints, per day, counts and patterns only: frames by channel and opcode,
frames of unknown kinds, link events, what was reported, the calls, and how
many frames were not addressed to this flat. Addresses of others are printed
only with `--addresses`.

### The loggers

All under `custom_components.comelit_vip`: `link`, `call`, `door`, `media`,
`rtsp`, `bus_guard`, `satellite` (the responder too), `speaker_id`, and
`viper.wire` for the trace.

### What never appears

In logs, in the trace and in a bundle:

- the user token and the installer password;
- the monitor's cloud settings (`viper-p2p`); a message that carries
  credentials is logged by name and length only;
- sound and video: a media frame is its length, payload type and sequence
  number;
- what a visitor or the responder said: a turn is logged as its length.
  Transcripts exist only as the files you opted into;
- in a bundle also MAC addresses and anything shaped like a token.

Look through a bundle before you share it all the same. It does contain your
panel's ViP addresses and the names of your doors.

## Layout

```
custom_components/comelit_vip/        the Home Assistant integration
custom_components/comelit_vip/viper/  the protocol library, no Home Assistant imports
tools/capture_summary.py              reads a debug capture, needs only Python
```

## Development

```bash
uv venv --python 3.14
uv pip install --group dev
.venv/bin/python -m pytest tests -q
.venv/bin/ruff check .
```

Python 3.14.2 is the minimum, as required by Home Assistant 2026.3.1, the
oldest release named in `hacs.json`. CI runs the tests on 3.14 and once more
against Home Assistant 2026.3.1.

pytest and pytest-asyncio are pinned by the Home Assistant test harness and
are not listed separately.

## Credit

Comelit does not document the ViP protocol. This work builds on public reverse
engineering by others:

- [madchicken/comelit-client](https://github.com/madchicken/comelit-client) for channel framing, door open, and where the token lives
- [grdw/viper-client](https://github.com/grdw/viper-client) and [the write-up](https://grdw.nl/2023/01/28/my-intercom-part-1.html) for channel names and UDP discovery
- [ttmx/comelit-vip](https://github.com/ttmx/comelit-vip) for the CTP transport model and the video call
- [antoiba86/hass-comelit-intercom-local](https://github.com/antoiba86/hass-comelit-intercom-local) and Michael Nestrud's protocol reference for registration, renewals and ring events

What this fork added, and where each protocol detail comes from and under
which licence, is in [NOTICE](NOTICE). No GPL code was used.

## Security

- The token travels in clear text on TCP 64100, and whoever has it can open
  the door. Keep the monitor off guest networks and never forward that port.
- The token is stored in the config entry and nowhere else. The diagnostics
  hide it, and hide the monitor's cloud settings.
- The integration contacts the monitor and nothing else. No cloud, no
  telemetry.
- The RTSP relay listens on loopback unless you turn on **Let other devices
  reach the stream**. It has no password.

## Licence

MIT, see [LICENSE](LICENSE).

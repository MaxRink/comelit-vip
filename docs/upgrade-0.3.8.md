# Upgrading to 0.3.8

For an installation that runs 0.3.7. On a 6741W in Kit mode (S3-1 ON) with
one entrance, as this fork is tested on, nothing changes on the wire and no
call behaves differently. What can differ elsewhere is in section 3.

## 1. Update

Update the integration to `v0.3.8` and restart Home Assistant.

What changes by itself:

- One event entity is new: **Panel message** (`event.*_panel_message`,
  German `event.*_meldung_der_anlage`). It fires when the panel sends a
  message outside a call (door status, fire alert, virtual input, a door
  release or output command of another unit, a stored message). The bodies
  are not decoded; the event carries them in hex. Whether a 6741W sends any
  of them is not known: before 0.3.8 they were acknowledged and counted
  under `unsolicited` in the diagnostics, nothing more.
- The doorbell event knows `switchboard_call`, for a call from an address of
  the switchboard address book (the porter, user code `*240`). An
  automation that lists the event types of `event.*_doorbell` sees one more.
- `call_ended` carries `outcome` (`answered`, `answered_elsewhere`,
  `missed`) and `reason` (the release cause in words). `cause` stays.
- The link sensor has the attributes `registration`,
  `registration_failures` and `reachable`; the always-on sensor has
  `reachable` (`always` in Kit mode, `around calls` in Building mode).
- The mode option reads **Kit mode (S3-1 ON)** and **Building mode (S3-1 OFF)**.
- A panel of a model other than the 6741W (`MSVF`) gets one warning in the
  log at the first connect, naming the model.

## 2. Options and actions

No new field in the form. The line **Experiment switches for calls of our
own** knows one more switch:

| Switch | Default | What it does |
|---|---|---|
| `follow_panel_voice` | off | A voice status "off" from the panel (the talk key of the handset) silences what Home Assistant says until the panel says "on" again; what waited is dropped. Also on an answered ring. Off, the panel's voice status is only noted (`debug.panel_voice`). |

| Action | What it does |
|---|---|
| `comelit_vip.report_capability` | Writes what the panel showed of itself under `comelit_vip/reports`, as JSON and as a short text. Sends nothing to the panel. See `docs/hardware-matrix.md`. |

With more than one entrance in the address book there is a select
**Entrance** (`select.*_entrance`): the entrance the live view and a call
of our own go to. Without a choice it is the first, as before.

## 3. What behaves differently, and where

- **A monitor whose Building mode is only inferred** (`pm-always-on` off,
  mode option on Automatic): a live view is no longer refused by Home
  Assistant. The call is placed and the panel answers. If it refuses, the
  error names its cause and says that Building mode is the likely reason.
  A refusal counts for the bus guard as any refused call does. With the
  option set to **Building mode (S3-1 OFF)** the refusal is immediate and
  nothing is sent, as before. To keep the old behaviour on such a monitor,
  set the option.
- Nothing else sends a frame that 0.3.7 did not send.

## 4. On the panel

Nothing has to be tested for this release to be as safe as 0.3.7 on a
6741W in Kit mode. Worth a look after a day: the diagnostics field
`messages_outside_a_call`, and the state of `event.*_panel_message`. If it
fired, the body in its attributes is the first recording of such a message;
attach it to issue 34.

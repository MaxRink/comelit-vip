# Hardware and firmware matrix

Version 0.3.7, 2026-12-01. Describes the integration as of 0.3.6.

Which Comelit devices this integration was run against, which it only
claims by family, and which it cannot serve at all. One row per model id.
The [feature matrix](feature-matrix.md) is per capability; this one is per
device and firmware.

The short version: **one combination is tested by this fork, a 6741W with
model id `MSVF` on firmware 2.1.3, in Kit mode (S3-1 ON), on a Simplebus2
system with one entrance panel.** Everything else is untested here.

## How to read it

The model id is the four character id a device reports in its discovery
reply on UDP 24199 and in `server-info`. The diagnostics show it under
`device.model_id`.

Status values:

- **tested**: run by the authors of this fork on real hardware.
- **untested**: the vendor's app names the model and uses the same engine
  for it, so the same protocol is expected. Nobody has reported a run of
  this integration on it. Expect differences by firmware.
- **hearsay**: a claim found in other projects that no source available to
  this fork backs.
- **out of scope**: not a device this integration can or wants to serve.

Sources:

- **app**: the model list of the Comelit app 7.5.0, read by static analysis
  on 2026-11-30. The app carries an enumeration of 107 model ids and names
  only some of them.
- **datasheet**: the Comelit datasheet or manual of that article.
- **report**: a report by a user of another project, named in the row.
- **here**: seen by this fork on its own panel.

## Monitors

| Model id | Product | Connectivity | Firmware tested | Status | Source |
|---|---|---|---|---|---|
| `MSVF` | 6741W Mini hands-free Wi-Fi monitor, Simplebus2 and ViP ("6741W - Mini SBC/ViP/Extender handsfree" in the app) | Wi-Fi only: IEEE 802.11 b/g/n, 2.4 GHz, 13 channels. No Ethernet. Supplied from the door entry bus. | 2.1.3 | **tested**, Kit mode, Simplebus2 entrance: connection, a ring and an answered ring, live view with picture and sound. The measured figures are in [video settings](video-settings.md) and the [experiment plan](experiment-plan-audio-start.md); the steps still open are in the [live test plan](live-test-plan.md). Building mode is not tested. | here; datasheet 11979; manual MT_6741 |
| `MSVU` | 6741W, a second id the app gives the same name | as `MSVF`, not checked | none | untested | app |
| `MnWi` | 6742W Mini ViP hands-free Wi-Fi monitor | Wi-Fi; the datasheet also lists RJ45 and PoE | none here. One report on 2.4.1, see below. | untested | app; datasheet 14151; report |
| `MxWi` | 6842W Maxi ViP 7 inch Wi-Fi monitor | Wi-Fi; the datasheet also lists RJ45 and PoE | none | untested | app; datasheet 14300 |
| `Vist` | Visto Wi-Fi ViP | Wi-Fi | none | untested | app |
| `VstE`, `VSSE` | Visto Ethernet ViP | Ethernet | none | untested | app |
| not read | LS8741 | not checked | none | untested | app, by name only |
| not read | PL6741 | not checked | none | untested | app, by name only |
| not read | PL6741BM | not checked | none | untested | app, by name only |
| not read | CR7741 | not checked | none | untested | app, by name only |
| not read | TP6842 | not checked | none | untested | app, by name only |
| none | 6701W | Two-wire Simplebus2 only. No RJ45, no Wi-Fi, no IP interface of any kind. | does not apply | **out of scope**: it cannot be a peer on port 64100. See below. | datasheet 13578 |

"Not read" means the app names the product, and its four character id was
not taken from the app. This integration shows such a device with its raw
model id.

Not every id has a name in `viper/discovery.py` either. It knows `MSVF`,
`MSVU`, `MnWi`, `MxWi`, `Vist`, `Extd`, `ExtS` and `HSrv`; any other id is
shown as it is. The name is a label only: no behaviour depends on the
model.

### The 6701W

Earlier versions of the README said that ring events and video were
"confirmed on the Mini and 6701W". That sentence came with the upstream
README and is withdrawn. The 6701W datasheet (13578) describes a two-wire
Simplebus2 monitor without any data port. A device without an IP stack
cannot have been the peer of a TCP connection. Two things can be true
instead, and this fork does not know which:

1. The unit tested back then was a 6741W or a 6742W, and the model name was
   written down wrong. The same claim appears in other projects in the same
   words.
2. A 6701W sat behind a 1456 gateway or a 1469 bridge, and the peer of the
   connection was that gateway, not the monitor.

`viper/discovery.py` still labels `MSVU` as "6741W/6701W". The app gives
`MSVU` the name of the 6741W and nothing ties it to a 6701W.

### Reports that depend on the firmware

Firmware decides behaviour as much as the model does. Two reports from
[simllll/hass-comelit-icona](https://github.com/simllll/hass-comelit-icona),
a different integration for the same protocol:

| Device | Firmware | What was reported | Where |
|---|---|---|---|
| 6742W | 2.4.1 | The web interface calls itself "Extender". Reading the tokens through `/do-login.html` and `/config-backup.html` with the installer password `comelit` fails. This integration's setup uses the same two pages, so expect to paste a token by hand. | issue 73 |
| 1456S | 1.6.2 | Authentication, configuration, registration and the keep-alive work, video and the door work. Rings never arrive on the local connection; only the vendor's push path delivers them. | issue 79 |

Neither was reproduced here. When you report a device, quote the firmware
string exactly as the diagnostics show it.

## Gateways and bridges

A gateway is a different kind of peer from a monitor. It answers the
registration and the door commands. It is not a monitor that takes a call
at a flat, and whether it delivers rings to a local client depends on the
model and the firmware.

| Model id | Product | Role | Firmware tested | Status | Source |
|---|---|---|---|---|---|
| `Extd`, `ExBM` | 1456 gateway | riser gateway between a ViP network and the units behind it | none | untested | app |
| `ExtS`, `ExBS` | 1456S gateway | as the 1456 | none here. One report on 1.6.2, see above: video and door work, rings do not arrive locally. | untested | app; report |
| none | 1456B | not established | none | **hearsay**. The app has no name for a 1456B, so a client cannot identify one. The upstream README said one "is reported to open doors but not to stream"; no source for that is known. | none |
| none | 1469 Simplebus interface for the ViP system | the one bridge Comelit publishes between a ViP system and two-wire Simplebus units: two-wire phones receive calls from a ViP entrance and send their commands to ViP devices | none | untested and **not supported directly**. The 1469 is not in the app's model list, so it never appears as a model id, and it is not known what it presents to a client on port 64100, if anything. | Comelit product description |
| `SB2V`, `V2Sb`, `V2Sg` | ids the app knows and gives no name; by their letters they belong to Simplebus and ViP bridging | not established | none | untested | app |
| `HSrv` | Comelit Hub | home automation hub | none | **out of scope**. This integration is for door entry. | `viper/discovery.py` |

## Two-wire systems

A two-wire Simplebus2 endpoint, a phone, a monitor such as the 6701W, or an
entrance panel, has no IP stack. It has no socket, so it cannot be a peer on
port 64100, and this integration cannot address it. It is reached only
through a device that has both sides:

- a monitor with a network side, such as the 6741W, which bridges its own
  flat's calls from the bus (the tested case);
- a riser port of a 1456 gateway (untested);
- the 1469 bridge (untested, not supported directly).

For a home that has two-wire units only and none of these, two community
projects work on the bus itself and do not need this integration:

- [Elektroarzt/simplebus2-mqtt-bridge](https://github.com/Elektroarzt/simplebus2-mqtt-bridge):
  an ESP32 bridge from Simplebus2 to MQTT, with the bell of the main
  entrance and of the flat door, door opening, ring-to-open and Home
  Assistant discovery. No video.
- [andrea-zanetti/comeunlit](https://github.com/andrea-zanetti/comeunlit):
  a Simplebus protocol reference built from bus captures, for anybody who
  builds on the bus.

Neither is part of this project and neither was tried by its authors.

## Firmware reality

There is no firmware to download for a 6741W, and this integration does not
update firmware. What is known, as of 2026-11-30:

| Question | Finding |
|---|---|
| Can a 6741W be updated locally? | No local path is documented. The manual lists "Firmware updating via Comelit Cloud: Yes" for the 6741W and the 6741W/BM, and nothing else. |
| Is there a public image? | No. Comelit's public ViP firmware index lists 76 archives, and none is named for a 6741, a 6742 or a 6842. |
| What do the published archives look like? | A zip file that wraps `.vpk` images. For example the archive for the 6814W holds `vip-MaxiVenice-6814-2.4.3.vpk` and `vip-MaxiVenice-BootFw-6814-1.0.2.vpk`. The payload of a `.vpk` is encrypted, and no password is published. |
| How does the vendor's app find an update? | It posts a query to `servicerest/fir/pol` on `https://api.comelitgroup.com/` with the model id, the hardware version and the current versions. The answer names an image address, a version, a size and a SHA-1. The query needs the login token of a Comelit account. |
| Was that query made? | No. Only its existence was checked without credentials: the address answers 405 to a GET and 400 to a malformed request. Whether it returns an image for a 6741W is not known. |

Per model:

| Model | Firmware seen | Update path | Public image |
|---|---|---|---|
| 6741W (`MSVF`) | 2.1.3, the tested one | Comelit Cloud only | none |
| 6742W (`MnWi`) | 2.4.1 in one report | not checked | none named for it in the public index |
| 6842W (`MxWi`) | none | not checked | none named for it in the public index |
| 1456S (`ExtS`) | 1.6.2 in one report | not checked | not checked |

What follows for this integration:

- It has no updater and offers no firmware file.
- It stores no Comelit cloud credentials and contacts no Comelit service.
  The firmware version it shows is the string the panel reports.
- Should an updater ever be added, it has to be opt-in, it may only fetch
  and inspect an image, and it must never flash one unless the owner
  supplies the expected hash of that image. Guessing an image format on a
  door entry monitor risks a device that no longer starts.

## Reporting a device

To move a row from untested to tested, open an issue with:

1. the model id and the firmware string from the diagnostics (`device`);
2. the mode of the monitor, Kit or Building, and what the entrance is
   (Simplebus2 or ViP);
3. the `server_info` block of the diagnostics;
4. whether rings arrive, whether the door opens, whether a ring shows a
   picture, and whether sound works after an answer;
5. a debug bundle if something fails. Look through it first: it holds your
   ViP addresses and door names.

## Reporting another model

From 0.3.8 the action `comelit_vip.report_capability` writes what the
connected panel showed of itself to
`/config/comelit_vip/reports/capability-<date>-<time>.json` and a short
`.md` next to it: model id, firmware, the capability bytes of the last call
(`0x0003`, sent and received), whether a media offer (`0x0012`) arrived and
what it named, what video was granted against what was asked for, the mode
and where it comes from, and how many messages came outside a call. It
sends nothing to the panel. It holds no token and no address of the
installation; a media offer names an address of the panel's own network.

To add a row here: place one live view with sound (or take one ring), run
the action, and attach the `.md` to an issue together with the exact
firmware string.

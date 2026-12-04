# Protocol reference

Version 0.3.7, 2026-12-01. The status columns describe the integration as
of 0.3.6; where 0.3.7 changed a row, the row says so.

What is known of the ViP protocol on TCP 64100, in one place: the framing,
the CTP packet, every known opcode, the release causes, and the event codes
of the vendor's engine. Comelit publishes none of this.

Every fact carries one of two marks:

- **wire**: sent or parsed by the code in
  `custom_components/comelit_vip/viper/`. The layouts come from public
  reverse engineering (see [NOTICE](../NOTICE)) and are in use against one
  panel, a 6741W (`MSVF`, firmware 2.1.3, Kit mode). A note says so where a
  detail was only seen on other hardware.
- **engine**: read from the vendor's native engine `libvipcomelit.so` of the
  Comelit app 7.5.0 by static analysis on 2026-11-30. Nothing of it was run
  against a panel. It says what the vendor's client can send and handle, not
  what a 6741W on a given firmware does.

A fact with both marks was found in both places and agrees.

## Transport

One TCP connection to port 64100 of the monitor. Everything travels inside
it: JSON requests, CTP packets and the media. UDP port 24199 is used for
discovery only (see [Discovery](#discovery)).

The engine has a second transport, `ViperTunnel`, with ICE and an MQTT path,
and the app has a cloud path with JSON-RPC over WebRTC (engine). This
integration uses neither.

### Frame (wire)

Every message on the TCP stream is one frame (`viper/frames.py`):

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | `00 06` |
| 2 | 2 | length of the payload, u16 little endian |
| 4 | 2 | channel handle, u16 little endian |
| 6 | 2 | `00 00` |
| 8 | length | payload |

Handle 0 is the management channel. A channel is opened by a four character
name with a handle the client picks; the first handle this integration
uses is `0x7474`.

| Management payload | Bytes |
|---|---|
| open | `cd ab 01 00`, u32le 7 (the channel type the app uses), the name in ASCII, handle u16le, `00`; for CTPP then `00`, u32le length, the client's own 10 byte logical address |
| open acknowledged | `cd ab 02 00`, u32le 4, handle u16le, `00 00` |
| close | `ef 01 03 00`, u32le 2, handle u16le |
| close acknowledged | `ef 01 04 00`, u32le 2, handle u16le |

The panel opens channels too, for its media, and expects the
acknowledgement.

### Channels

| Name | Carries | Status |
|---|---|---|
| `UAUT` | JSON: `access` with the user token | used (wire) |
| `UCFG` | JSON: `get-configuration` | used (wire) |
| `INFO` | JSON: `server-info`; also the keep-awake probe | used (wire) |
| `CTPP` | CTP packets: registration, calls, door and actuator commands | used (wire) |
| `CSPB` | opened next to CTPP, as the app does; nothing is sent on it | opened (wire) |
| `UDPM` | opened for a call, as the app does; nothing is sent on it | opened (wire) |
| `RTPC` | RTP: one channel for sound, one for video; the panel opens its own for the media it sends | used (wire) |
| `FACT` | issues a token without authentication | not used, on purpose (see README) |
| `FRCG` | face recognition notifications | not implemented |
| `PUSH` | registration for cloud push | not used, on purpose |

A JSON request is `{"message": <name>, "message-type": "request",
"message-id": <n>, ...}`; the response carries the same `message-id` and a
`response-code`, 200 for success (wire).

### Media (wire)

RTP version 2 inside frames on the media handles, never over UDP in this
integration. Video is H.264. Sound is G.711 A-law, payload type 8, 8 kHz,
160 bytes every 20 ms; payload type 0 is accepted too. The panel sends its
video on a handle of its own choice, on a 6741W the one after the video
handle the client offered. The engine agrees on the sound format: PCMU 0
and PCMA 8, 8000 Hz, 160 samples a packet (engine).

## CTP packet (wire)

A CTP packet is the payload of one frame on the CTPP channel
(`viper/ctp.py`).

| Offset | Size | Field |
|---|---|---|
| 0 | 1 | flags |
| 1 | 1 | version, `0x18` |
| 2 | 2 | connection id |
| 4 | 1 | sequence number |
| 5 | 1 | acknowledgement number |
| 6 | 2 | length of the body, u16 big endian |
| 8 | length | body; its first two bytes are the opcode, big endian |
| | 0 to 3 | zero padding to a multiple of four |
| | 4 | `ff ff ff ff` |
| | 10 | source logical address |
| | 10 | destination logical address |

A logical address is a ViP address in ASCII, padded with zero bytes to 10.
The shortest packet is 32 bytes.

### Flags (wire)

| Value | Meaning |
|---|---|
| `0xC0` | opens a connection |
| `0x40` | data |
| `0x00` | acknowledgement |
| `0x20` | closes a connection |
| `0x60` | data that also closes; the panel uses it on connections it owns, and this integration sends its release with it |

The code tests bit `0x80` for "opens" and bit `0x20` for "closes".

### Connections and sequence numbers (wire)

- The connection id is a 15 bit number picked by whoever opens the
  connection. The peer uses the same id with bit 15 set.
- A 6741W picks ids with the top bit clear for the calls it raises.
- On a call the panel raised, the acknowledgement field of its INVITE is the
  sequence number it expects from the client next. Frames with another
  number are acknowledged and then dropped.
- Data is acknowledged with the peer's connection id and sequence numbers.
  The panel repeats a frame until that happens, also on a connection the
  client already gave up.
- The panel sends an empty data frame as a keep-alive probe during a ring.
  It has to be acknowledged. The client must never send an empty data frame
  itself: after one a 6741W refuses the voice status.

## Opcodes

The opcode is the first two bytes of the body, read big endian: the bytes
`00 0e` are opcode `0x000E`. The engine builds the same field as a little
endian word, so its literal for `0x0050` is `0x5000` (engine).

Direction: **C>P** client to panel, **P>C** panel to client. Status, as of
0.3.6:

- **sent**: this integration sends it.
- **handled**: this integration acts on a received one.
- **only logged**: a received one is acknowledged, written to the debug log
  and the debug capture with its body in hex, and otherwise ignored. On a
  connection nobody opened it also counts in `history.unsolicited`.
- **not implemented**: never sent. A received one would be only logged.

| Opcode | Engine name | Name here (`ctp.py`) | Direction | Status in 0.3.6 | Source |
|---|---|---|---|---|---|
| `0x0001` | `start`, also `start_memo`, `start_slave`, `start_tech_message`, `start_user` | `OP_INVITE` | both | sent for a call of our own; handled as a ring | wire, engine |
| `0x0003` | `capab_report` | `OP_CAPABILITIES` | both | sent; a received one is waited for in the setup of our own call, its content is not read | wire, engine |
| `0x0007` | `proceeding` | none | both in the engine | not implemented | engine |
| `0x000A` | `alerting` | none | both in the engine | not implemented | engine |
| `0x000C` | `connect` | `OP_SETUP_ACK`, sent as `ANSWER` | both | sent to answer a ring; handled as "call accepted" and as the confirmation of an answer | wire, engine |
| `0x000E` | `release` | `OP_RELEASE` | both | sent to hang up; handled with its cause | wire, engine |
| `0x0011` | `mediareq` | `OP_MEDIA_REQUEST` | both | sent for video and sound; the panel's own request for sound is handled | wire, engine |
| `0x0012` | `mediaoffer` | `OP_MEDIA_OFFER` | both in the engine | from 0.3.7: received ones are parsed, logged and timed; sent only by the experiment switches `send_offer` and `answer_offer` | engine |
| `0x0020` | `setoutput` | `OP_OPEN_ACTUATOR` | C>P | sent for an actuator button | wire, engine |
| `0x002D` | `opendoor_onconn`, `opendoor_bcast` | `OP_OPEN_DOOR` | C>P; the engine also handles a received one | sent, on a connection of its own and inside an answered call | wire, engine |
| `0x0035` | `doorstatus` | none | P>C expected | from 0.3.8: outside a call it fires the event `door_status` with the body in hex; not decoded | engine |
| `0x0040` | `register_req` | `OP_REGISTER` | C>P | sent | wire, engine |
| `0x0041` | `register_res` | `OP_REGISTER_RESPONSE` | P>C | handled; a repeated one is taken as a renewal and answered by closing | wire, engine |
| `0x0044` | `register_renew` | none | not established | not implemented | engine |
| `0x0050` | `capture_add` | none | C>P in the engine | not implemented | engine |
| `0x0051` | `capture_update` | none | not established | not implemented | engine |
| `0x0052` | `capture_res` | none | not established | not implemented | engine |
| `0x0060` | `svc_action_simple` | none | not established | not implemented | engine |
| `0x0061` | `svc_status_simple` | none | not established | not implemented | engine |
| `0x0070` | `voicestatus` | `OP_VOICE_STATUS` | both in the engine | sent; a received one is noted per call, and from 0.3.8 followed (our sound goes quiet) with the switch `follow_panel_voice` | wire, engine |
| `0x0080` to `0x0085` | the lift messages: `liftland`, `liftcall` and `liftstatus`, each as request and response; which code is which was not read | none | not established | not implemented | engine |
| `0x0086` | `fire_alert` | none | P>C expected | from 0.3.8: outside a call it fires the event `fire_alert`; not decoded | engine |
| `0x0087` | `set_virtinp` | none | not established | from 0.3.8: outside a call it fires the event `virtual_input`; not decoded | engine |

The engine also has the senders `svc_action_additional_addr` and further
`svc_status_*` variants; their opcodes were not read. It has thirty-nine
senders in all.

Two names in `ctp.py` are narrower than the engine's: `0x0020` sets an
output and is not only an actuator, and `0x0011` and `0x0012` are a request
and an offer, two messages with two handlers.

### Body layouts

All offsets are from the start of the body, opcode included.

**`0x0001` start, INVITE (wire).** Forty bytes as observed:

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | opcode |
| 2 | 10 | origin address |
| 12 | 10 | destination address |
| 22 | 2 | flags; `01 20` in the INVITE this integration sends |
| 24 | 4 | call id; random in ours, and the panel echoes our INVITE back |
| 28 | 10 | origin address again |
| 38 | 2 | tag: `PP` entrance panel, `FF` floor call, `II` sent by a client that activates a camera |

On a two-wire system bridged by the monitor, a floor call and an entrance
call carry the same addresses and differ only in the tag. The engine sends
memo, technical message, user and slave starts with the same opcode, so
those differ inside the body; their layouts are not known (engine).

**`0x0003` capabilities (wire).** Eight bytes. The app's, and ours:
`00 03 49 00 27 00 00 00`. The engine stores a capability word from the
received report and tests two of its bits: bit 1 before it starts receiving
sound, bit 4 before it sends a door release inside a call (engine). Where
that word sits in the body, and what the other bits mean, is not
established.

**`0x000C` connect (wire).** Eight bytes: `00 0c 00 00 00 00 00 00`.

**`0x000E` release (wire).** Opcode and one cause byte at offset 2. See
[Release causes](#release-causes).

**`0x0011` media request (wire).**

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | opcode |
| 2 | 1 | medium: `0x14` video, `0x18` sound; with bit `0x80` set the medium is stopped |
| 3 | 1 | transport: `0x32` in our video request, `0x02` in our sound request |
| 4 | 4 | an address; zero in ours |
| 8 | 2 | channel handle, u16 little endian: where the sender wants that medium |
| 10 | | sound: `00 00`. Video: the settings block below |

The settings block of a video request, little endian: largest payload u16
(`0xFFFF`), rate u32, largest accepted width and height u16 each (800,
480), requested width and height u16 each, frame rate u16. The panel's own
sound request names the handle it wants the client's sound on.

**`0x0012` media offer (engine).** Same layout as the request up to offset
8: medium at offset 2, an IPv4 address at offset 4, and at offset 8 a 16 bit
port where the request has its handle. The engine's handler takes a medium
with low nibble 8 as sound, and starts reception when the high nibble is
`0x10`, else stops it; that agrees with `0x18` above. The byte order of the
port, and whether a 6741W sends an offer at all, are not established.

**`0x0020` set output (wire).** Opcode, module u8, output u8. Sent on a
connection of its own to the actuator's address.

**`0x002D` open door (wire).** Opcode, the door's address (10), relay u8.
Thirteen bytes. On a connection of its own the panel answers with a release
whose cause tells success. Inside an answered call the panel confirms
nothing; a refusal ends the call with a cause.

**`0x0040` register request (wire).** Opcode, the client's connection id
(2), the client's address (10), `10 0e 00`. Sent with the "opens" flag to
the flat's own address. The lease lasts about an hour; this integration
registers again every 15 minutes.

**`0x0041` register response (wire).** Only the opcode is read.

**`0x0050` capture add (engine).** Forty-two bytes: opcode, a word, source
address (10) at offset 4, destination address (10) at offset 14, a 16 byte
address range at offset 24, a word at offset 40. It names addresses and
carries no content.

**`0x0070` voice status (wire).** Opcode, a ViP address (10), flag u8 (1
on, 0 off), `00`. Fourteen bytes, which the packet builder pads to sixteen.
A 6741W drops the frame without that padding.

No layout is known for `0x0007`, `0x000A`, `0x0035`, `0x0044`, `0x0051`,
`0x0052`, `0x0060`, `0x0061` and `0x0080` to `0x0087`.

## Release causes

The cause is the byte at offset 2 of a release.

| Cause | Meaning | Source |
|---|---|---|
| 0 | normal; also "command accepted" for a door or an output | wire |
| 8 | busy: a ring or another call is up | wire |
| 10 | answered elsewhere | wire, seen on a wired monitor and on a 6741W (firmware 2.1.3, Kit mode, five rings 2026-11-30 to 2026-12-04) when the wall monitor took the call, 10 to 27 s after the ring |

These three are the only causes with a confirmed number in this repository.
The engine and the app know fifteen release causes; their numbers were not
read, so none is listed here. Any other cause is logged as `unknown` with
its number.

An unanswered ring is never released by a 6741W: the integration reports
its end with no cause after 120 s.

## Event codes of the engine

The engine's call state machine routes received messages by a 16 bit event
code that is `0xA00` or-ed with the wire opcode (engine). The relation was
checked on both sides: the handlers in the state machine, and the opcode
each sender builds.

| Event code | Handler or log string | Wire opcode |
|---|---|---|
| `0xA03` | `CAPAB_REPORT` | `0x0003` |
| `0xA0E` | `handle_csp_release` | `0x000E` |
| `0xA11` | `handle_mediareq`, `MEDIAREQ` | `0x0011` |
| `0xA12` | `handle_mediaoffer`, `MEDIAOFFER` | `0x0012` |
| `0xA2D` | `handleInOpendoorRequest`, `EV_CSPMSG_OPENDOOR` | `0x002D` |
| `0xA70` | the voice status branch | `0x0070` |
| `0xA86` | the fire alert branch | `0x0086` |
| `0xA87` | the virtual input branch | `0x0087` |

Event names found in the binary: `EV_CSPMSG_ALERTING`, `EV_CSPMSG_CONNECT`,
`EV_CSPMSG_MEDIAOFFER`, `EV_CSPMSG_OPENDOOR`, `EV_CSPMSG_PROCEEDING`,
`EV_CSPMSG_RELEASE`, `EV_CSPMSG_START`.

### Codes that are not on the wire

These codes appear in the state machine and in no sender. They are internal
events of the engine and never opcodes. Do not look for them in a capture.

| Code | What is known |
|---|---|
| `0xB03` | `EV_CALL_OPENDOOR_REQ`: the local request to open a door; sends `0x002D` inside the call if capability bit 4 is set |
| `0xBAE` | logged as `MSGASS_ENDED`: the panel's message or announcement has ended; the engine then starts receiving sound if capability bit 1 and a configuration bit allow it |
| `0xB0E`, `0xBAF`, `0xBC0`, `0xBE0` | call control branches; meaning not established |
| `0x0909` | a transport event, dropped when the connection id differs |
| `0x1000` | `KEY_SPK`, the speaker key of a local user interface: stops and starts receiving sound |

## Discovery

A UDP datagram to port 24199 with `INFO` and eight zero bytes
(`viper/discovery.py`, wire). This integration sends it to the address of
the monitor, not as a broadcast. The reply starts with `info`, is at least 160
bytes long and holds, as zero padded ASCII unless noted:

| Offset | Size | Field |
|---|---|---|
| 4 | 10 | ViP address |
| 14 | 6 | MAC address, binary |
| 20 | 4 | hardware id |
| 24 | 4 | application id |
| 32 | 80 | firmware version |
| 112 | 4 | system id |
| 156 | 4 | model id, for example `MSVF` |

The model ids and what is known of each model are in the
[hardware matrix](hardware-matrix.md).

## What this integration does not speak

- The cloud path of the app: JSON-RPC over WebRTC, with methods such as
  `answer-call`, `set-video-resolution` and `switch-to-next-stream`
  (engine).
- The tunnel transport of the engine.
- The firmware query of the app. See
  [Firmware reality](hardware-matrix.md#firmware-reality).

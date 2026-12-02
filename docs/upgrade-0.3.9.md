# Upgrading to 0.3.9

For an installation that runs 0.3.8. Nothing changes on the wire and no call
behaves differently unless one of the three new switches is set.

## 1. Update

Update the integration to `v0.3.9` and restart Home Assistant. Nothing
changes by itself: no new entity, no new field in the form, no option moves.

## 2. Options

The line **Experiment switches for calls of our own** (`experiment`) knows
three more switches. All three are for the options line only, not for a run.

| Switch | Default | What it does |
|---|---|---|
| `stt_noise` | 0 | Noise suppression on the visitor's sound before speech-to-text (the conversation and the transcript), 0 to 4, on the scale of Home Assistant's voice pipeline and with its library. 0: untouched. |
| `stt_gain` | 0 | Automatic gain on that sound, 0 to 31 dBFS, same scale. 0: untouched. |
| `building_no_actuators` | off | With the mode option on **Building mode (S3-1 OFF)**, an actuator command is refused by Home Assistant and nothing is sent. Without the mode option, or in Kit mode, it changes nothing. Doors are not touched by it. |

`stt_noise` and `stt_gain` change only what speech-to-text hears. What the
card plays and what is recorded is the panel's sound as it came. A steady
tone counts as noise and is taken out; a high gain lifts the hiss of the
entrance with the voice. Try `stt_noise=2,stt_gain=10` and compare the
transcripts of a day; the vendor's own app has both stages and ships them
switched off.

Several switches go in one line, as before:
`talk_200,stt_resample=filtered,stt_noise=2`.

## 3. What was measured on the panel

The runs of 2026-12-02 are in
[the experiment plan](experiment-plan-audio-start.md#results-2026-12-02).
In short: the sound of a call starts about 5.5 s after its start and nothing
we send changes that; the panel sends no media offer; `video_first` makes
sound and picture worse and stays a variant of a run only.

For a slightly smoother picture set **Ask for a key frame every** to 1.
The default stays 0.

## 4. What is still open, and what would settle it

Checked on 2026-12-02 against the owner's reports of 2026-11-30 and
2026-12-01 (the app and its engine, read statically) and against the public
projects that speak this protocol. None of them has the bytes for these;
where a recording of the panel can settle one, the recording is named.

| Item | State | What settles it |
|---|---|---|
| Release causes beyond 0, 8, 10; call diversion | no numbers anywhere: the app has fifteen names, every public project has the same three | a call that ends another way; `call_ended` already carries the number as `cause` |
| Actuator on, off, automatic | the output set (0x0020) is `module, output` in every project; a state byte is known by the name of an app argument only | nothing here: the app's encoder has to be read first |
| Door sensor from 0x0035 | no project has the opcode at all | open and close the door with a door contact wired; `event.*_panel_message` records the body |
| A key frame message of its own; "frame rate too high"; `flow_id` | names in the engine, no bytes; every project asks for the video again, as we do | nothing here: the engine's encoder has to be read first |
| HD by `set-video-resolution`, the panel's call buttons | JSON-RPC on the app's cloud WebRTC data channel, not on port 64100 | not possible locally |
| A picture larger than 640x240 | two other projects report that a 6741W gives 320x240 or 640x240 only, whatever is asked | settled: the panel's limit |
| 0xBAE `MSGASS_ENDED`, 0x1000 key presses | events inside the app's engine, never sent | not possible |
| The panel's Wi-Fi signal | no message and no page of the panel carries it, in any project | the access point knows it |
| Firmware and update check (issue 30) | needs a Comelit account kept by Home Assistant; not approved | the owner's decision |
| A firmware archive for the 6742W | the public index of 2026-12-02 has `fw-6813w`, `fw-6814w` and `fw-6944w` for monitors, and nothing for 6741, 6742 or 6842 | settled: there is none |
| The talk buffer of 200 ms (issue 33) | a switch since 0.3.7, not yet measured | half a minute of talking with `talk_200`, then `debug.talk` (section 10e of the plan) |

Where the bytes of other projects were compared: the video request
(`ttmx/comelit-vip`, `jfmlima/comelit-vip`), the output set
(`jfmlima/comelit-vip`, `madchicken/comelit-client`,
`zmanuel1234/homebridge-comelit-doorbell`), the release causes
(`baes-cloud/comelit-vip-no-wifi-bridge`), the picture sizes of a 6741W
(`simllll/hass-comelit-icona`, `ttmx/comelit-vip`), and the cloud data
channel (`jorgefspereira/home_assistant_comelit_intercom`). No code was
taken from any of them.

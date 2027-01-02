# Changelog

This fork starts from `jfmlima/comelit-vip` at commit `787d1af` (version 0.1.0).

## Unreleased

### Fixed

- Stills and the ring clip drop the panel's first three frames, which can
  still be the last picture of its previous session, before choosing the
  still or encoding the clip (#68).

## 0.3.14 - 2026-12-31

Pictures and clips of a ring arrive again when the panel closes the
connection with the ring. Nothing changes on the wire; no option changes.

### Fixed

- A connection lost during a ring left ffmpeg waiting on a stream that was
  over. It was killed 135 s later, and the notification got a clip without an
  index that no phone plays (seen 2026-12-19, 12-23 and 12-24 on HA1). The
  relay now ends its viewers with the call, so the clip is finished at once.
- A clip whose ffmpeg had to be stopped is no longer announced.
- `call_ended` carries `snapshot_url` of its ring. The notification blueprint
  replaces the whole notification when the ring ends, and lost the picture.
- The still is the most typical of the first five frames, not the first one,
  which the panel can send blank (seen 2026-12-24).
- The picture of a ring comes earlier: ffmpeg looks at the stream for half a
  second, not for up to five (0.7 s less in a lab run with ffmpeg 9.1).
- The example views give the WebRTC card the camera entity. WebRTC Camera 3.7
  refuses `url:` to users who are not administrators, so a wall tablet with a
  user of its own had no video.

## 0.3.13 - 2026-12-08

Where a call was answered stays visible, and the takeover shows in both
directions. Nothing changes on the wire. See `docs/upgrade-0.3.13.md`.

### Added

- `taken_over_here` on the timeline: a live view of our own that gets sound
  while another station was taken to hold the entrance ends that hold; the
  holder becomes `live_view` at once instead of `elsewhere` for 90 s (seen
  2026-12-07 on HA1, sound 30 s after the wall monitor took the ring).

### Fixed

- The call timeline (`recent` of the holder sensor) is kept across restarts;
  before, every restart emptied the "Verlauf" card.
- An answer that loses the ring to another station in the same moment
  (cause 10 right after our answer, seen 2026-11-30 on HA1) fails with a
  reason and an `action_failed` entry instead of looking answered.
- A door release refused as busy during a live view of our own no longer
  sets "another station holds a call": the panel is busy with us (both busy
  refusals of 2026-12-04 on HA1 came during our own live view).
- Ring notification blueprint: a ring taken elsewhere says "Am Wandgerät oder
  in der App angenommen."; a ring that ends with cause 0 well before the
  panel gives up says "Klingeln nach N s beendet, hier nicht angenommen."
  instead of "Niemand hat geöffnet.".
- The example views render in the frontend's strict template mode: `by` and
  `reason` are optional per timeline entry.

## 0.3.12 - 2026-12-05

Who holds the call, and everything that happens to it, in one timeline. No
command changes on the wire. See `docs/upgrade-0.3.12.md`.

### Added

- `sensor.*_call_holder`: nobody, ringing, Home Assistant, another station,
  or a live view. "Another station" follows cause 10 and a door release
  refused as busy, and is kept for 90 s, since the panel does not say when
  the other station hangs up. Attribute `recent`: the timeline.
- `event.*_call_activity` and the bus event `comelit_vip_activity`: ring,
  answered (with who), answered elsewhere, taken over, hung up (which side,
  who), ended elsewhere, missed, live view started and ended, no sound, door
  released or refused, door messages of the panel, failed commands.
- No silent line: a call that should have sound and has none after 10 s is
  reported (`no_sound`), with the likely reason when another station holds
  the entrance.
- The ring notification blueprint: optional switch for the sound at night
  (inputs `night_sound`, `night_start`, `night_end`); and the end of a call
  taken over by another station is said as such.
- The example views show the holder in the status line and a "Verlauf" card.

### Changed

- `answered` on `comelit_vip_event` carries `ring_id` and `by`;
  `call_ended` carries `hung_up_here` and `hung_up_by`.

## 0.3.11 - 2026-12-04

Keeping more of a ring, each part an option that is off by default. Nothing
changes on the wire. See `docs/upgrade-0.3.11.md`.

### Added

- `record_answered`: a ring answered in Home Assistant is recorded with
  picture and sound until the call ends, at most 3 minutes, as
  `ring-<time>-call.mp4` next to the ring's picture and clip. Event
  `call_recording`.
- `call_transcripts`: with the live transcript on, each call's transcript is
  written to `transcripts/<date>/`; the file of a ring is named like its
  picture and clip and lists them. Event `call_transcript`. The live
  transcript and its history are unchanged.
- `media_days`: pictures, clips and recordings older than this are deleted,
  at the start and every hour; the days of transcripts older than
  `transcript_days` too. 0 keeps the last 40 ring files, as before.
- `auto_answer_seconds`: answer a ring from an entrance that no other station
  took in this time. Not while the responder mode is on.
- README section "Recording a ring", with a note that these options record
  people and that the law where you live decides whether and how long.

### Changed

- `preview_clip_seconds` goes up to 90 s (was 30). The clip ends with the
  ring, so a long value covers the whole ring. The default stays 5.
- With `transcripts` on, the description no longer says that calls you take
  are never transcribed: `call_transcripts` can keep them.

### Documentation

- Cause 10 (answered elsewhere) is sent by a 6741W too: five rings on
  2026-11-30 to 2026-12-04 ended with it when the wall monitor took them.

## 0.3.10 - 2026-12-04

One capability on the camera entity. Nothing changes on the wire and no
default moves.

### Added

- The entrance camera declares two-way audio (Home Assistant 2026.11 or
  newer). From Home Assistant 2026.12, with the Labs feature "Two-way audio"
  on and Home Assistant opened over HTTPS, the built-in camera player shows a
  talk button. The microphone
  goes through Home Assistant's go2rtc to the relay's ONVIF backchannel, the
  same path the WebRTC Camera card uses. Older releases are unchanged.
- `docs/two-way-talk.md`: the built-in player as the talk path, and a
  camera orientation other than the default drops the backchannel.

## 0.3.9 - 2026-12-02

The measurements of 2026-12-02 on the 6741W, written down, and two things
the owner's reports support that put nothing new on the wire. Every default
is as in 0.3.8. See `docs/upgrade-0.3.9.md`.

### Added

- `stt_noise` (0 to 4) and `stt_gain` (0 to 31) in the options line: noise
  suppression and automatic gain on the visitor's sound before
  speech-to-text, with the library and the scale of Home Assistant's voice
  pipeline. Off by default (#33, #57).
- `building_no_actuators` in the options line: with the mode option on
  Building mode an actuator command is refused and nothing is sent. The
  6741W manual gives actuators to Kit mode alone. Off by default.
- "Results 2026-12-02" in `docs/experiment-plan-audio-start.md`: the sound
  starts about 5.5 s after the start of a call whatever is sent, the panel
  sends no media offer, `video_first` is never to be the default, a key
  frame every second gives a slightly smoother picture (#27, #28, #32).

### Not done, and why

- Everything in the table of section 4 of `docs/upgrade-0.3.9.md`: release
  causes, actuator states, a door sensor, a key frame message, HD by
  `set-video-resolution`, the panel's Wi-Fi signal. Neither the owner's
  reports nor any public project has the bytes.
- The firmware check from the vendor's cloud (#30): keeping an account is
  not approved.

## 0.3.8 - 2026-12-02

The panel beyond the one call: several entrances, the porter's switchboard,
a mode that is asked and not guessed, messages outside a call, and a report
for owners of other models. Tested against the fake panel only. See
`docs/upgrade-0.3.8.md`.

### Added

- With several entrances a select **Entrance** chooses the one the live
  view and a call of our own go to; with one, nothing changes (#42).
- A call from an address of the switchboard address book is
  `switchboard_call`; the origin of every call that is not from an entrance
  is in the log (#41, #58).
- `call_ended` carries `outcome` and `reason` (#35).
- The switch `follow_panel_voice`: a voice status "off" from the panel
  silences what we say. Off by default; the status is always noted (#35).
- Messages of the panel outside a call (door status 0x0035, fire alert
  0x0086, virtual input 0x0087, door and output commands of other units,
  capture 0x0050 to 0x0052, anything else) fire `event.*_panel_message` and
  `comelit_vip_event` with the body in hex, and are counted in the
  diagnostics (#29, #31, #34).
- The action `comelit_vip.report_capability` (#56).
- One warning in the log for a model this integration was never run on
  (#47, #51). Model names for `ExBM`, `ExBS`, `VstE`, `VSSE`.
- `reachable`, `registration` and `registration_failures` on the link
  sensors and in the diagnostics (#36, #58).

### Changed

- A Building mode that is only inferred from `pm-always-on` no longer
  refuses a live view before the panel was asked; the panel's cause is
  reported. A Building mode set in the options refuses at once, as before
  (#43, #45).
- The mode option reads Kit mode (S3-1 ON) and Building mode (S3-1 OFF) (#54).
- `MSVU` is no longer called 6701W: that is a two-wire monitor (#46, #52).

### Not done, and why

- More release causes than 0, 8 and 10: the app has fifteen names, their
  numbers are not known. Call diversion: no message for it is known.
- Actuators on, off and automatic, and the panel's own call buttons: the
  body of an output set with a state, and the transport of
  `get-call-buttons-actions`, are not established.
- The monitor's own key presses (0x1000): internal to the engine, never on
  the wire.
- A door sensor from 0x0035: its body is not known; the event carries it.
- Refusing door and actuator commands in Building mode: the vendor's
  statement is not verified, and the panel's own answer is reported already.

## 0.3.7 - 2026-12-01

What the reading of the vendor app and its engine (2026-11-30) gave, as
switches and measurements. Nothing about a call changes unless a switch is
set; two fixes are the exception and are listed as such. Tested against the
fake panel only. See `docs/upgrade-0.3.7.md` and section 10 of
`docs/experiment-plan-audio-start.md`.

### Added

- The panel's media offer (0x0012) is read, logged and timed
  (`media_offer_ms`, `debug.media_offers`), and so is a voice status of the
  panel's own (`panel_voice_status_ms`). The capability bytes sent and
  received are in `debug.capabilities` and our own in the debug log (#27, #28).
- Experiment switches, all off by default: `answer_offer` and `send_offer`
  (a media offer of our own for the sound), the preset `capab_bit1`
  (capability bit 1), `max_payload` with the preset `payload_1300` (#27,
  #28, #32).
- `talk_buffer_ms` (800 as before; presets `talk_200`, `talk_200_prebuffer`)
  and `talk_prebuffer_ms` for the sound of a microphone, also on an answered
  ring, with what the buffer cost in `debug.talk` (#33, #57).
- For the options line only: `stt_resample=filtered` and `tts_8k=on` (#33).
- Every message type of the vendor engine has a name in the wire timeline
  and the capture.
- German and Italian have every text English has, and a test fails when a
  key is missing (#38).
- Documents: protocol reference, hardware matrix, the way from upstream,
  Kit mode and Building mode, network and firmware facts (#37, #39, #44,
  #46, #48 to #50, #52 to #55).

### Changed

- The frame rate may be asked for from 1 picture a second, in the options
  and in a variant; the engine takes 1 to 30 (#32).

### Fixed

- A viewer that reads too slowly: all that waited is thrown away and the
  stream starts again at the next key frame. Before, only the oldest packet
  went, which left a picture that did not decode at the head of the queue (#32).
- `docs/intercom-view.yaml` matches the dashboard in use: four quick-reply
  buttons by entity, live picture only during a live view or a ring.

### Not done, and why

- `set-video-resolution` HD: it is a call of the app's cloud path (JSON-RPC
  over WebRTC), with no known way on port 64100. Locally the same wish is
  the video request's size, which is sent already.
- A key-frame request and the "frame rate too high" message: their opcodes
  are not established (0x000A is `alerting` in the engine's senders).

## 0.3.6 - 2026-11-30

An experiment build. On a 6741W the sound of a live view starts 5.7 s after
the switch, 2.4 s after the picture, and nothing in 0.3.5 moved that. This
release changes nothing about a call unless it is told to, and brings the
switches and the measurements to find out on the panel what does move it.
Tested against the fake panel only. See `docs/upgrade-0.3.6.md` and
`docs/experiment-plan-audio-start.md`.

### Added

- Experiment switches for calls of our own. Each changes one thing on the
  wire and is off by default: the order of the voice and the video request
  (`order`: together, voice_first with `video_delay_ms`, video_first,
  voice_only), our own answer frame as on an answered ring (`send_answer`),
  the UDPM channel opened with the media channels as on a ring
  (`udpm_late`), no asking again for the sound (`nudges`), when our own
  sound starts (`backchannel`: on_request, after_first_audio, off), silence
  or two seconds of very low noise (`fill`), other capability bytes
  (`capabilities`). The option **Experiment switches for calls of our own**
  sets them for every live view; a timing experiment sets them per call.
- The action `comelit_vip.run_timing_experiment`. It places live views one
  after another, each as one of the variants given, and writes one JSON file
  per run under `comelit_vip/experiments` in the configuration folder: every
  call with its times, its frames and how its sound started, and the median
  and 90th percentile per variant. It fires `comelit_vip_experiment_done`.
  At most 20 calls of at most 45 s. It waits for the pause after each call
  and for the bus guard, and counts its calls for the guard. It ends at the
  first refusal, guard trip or ring, and does not start during a ring, a
  call or a live view, or outside the hours given. Only silence goes to the
  entrance and what a card or an automation would say meanwhile is dropped.
  `comelit_vip.stop_timing_experiment` ends a run.
- The frames of each call of our own and of each ring in the diagnostics,
  under `history.wire_timelines`: every frame sent and received with its ms
  from the start, opcode, handle and meaning. Media is its first packets and
  a count per stream. The last eight are kept.
- How the sound of a call started, in `calls_of_our_own.recent[].debug`: the
  level of each of its first 50 frames, how long they were silence, and the
  RTP sequence number and timestamp of the first. With it the video rate
  before the sound and with it, every key frame, and how long after each
  video request the next key frame came.
- More times per call: when the panel asked for our sound, when the voice
  status went out, when our first frame of sound went out.
- How soon after a call the next one was tried and whether the panel took
  it: `after_last_call` and `accepted` in each call record.
- What the clients of the RTSP relay did and when, in
  `history.rtsp_clients`: connect, DESCRIBE, its answer, SETUP per track,
  PLAY, the first packet sent per track. That is the part between the relay
  and go2rtc, apart from the panel's.
- What the voice detector decided, in `history.live_transcript`: per
  utterance its length, the ms of voice in it and the verdict; per second of
  a call the ms of voice, the detector's highest answer and the level.
  Figures only, never a word.
- The sensor **Last live view** with all of that as attributes, for a
  dashboard.
- `experiments` in the diagnostics: the switches of the options, the run in
  progress, the last ten result files with their summaries.
- The debug capture records all of it (`timeline`, `rtsp`, `vad`,
  `experiment`, and the larger `call`), and `tools/capture_summary.py`
  prints it.
- `docs/intercom-view.yaml` is a dashboard of two views now, "Türklingel"
  and "Technik", in the sections layout. `docs/intercom-view-generic.yaml`
  is the same with the integration's default entity ids.

### Changed

- The options form is in collapsible groups: Live view, Picture, Talking and
  speech, Door, Ring, Recording and troubleshooting, Connection. Only the
  first is open. What a normal owner never needs is in groups called
  Advanced. Every field is explained, in English and in German, with what
  was measured on a 6741W where that is known. The options are stored as
  before. Home Assistant's advanced mode is not used: it is deprecated and
  goes in 2027.6.
- An error of the options form is shown at the top of the form, not at the
  field.
- On a new installation the switches **Protocol trace** and **Debug
  capture**, the sensor **Debug capture size**, the button **Capture debug
  bundle** and the select **Log level** are disabled until enabled. An
  installation that has them keeps them as they are. **Responder mode** is a
  configuration entity.

### Not changed

- A call without a switch set puts the frames of 0.3.5 on the wire, in the
  order of 0.3.5. A test holds that order.

## 0.3.5 - 2026-11-30

Answers what 0.3.4 showed on a 6741W in one evening. Tested against the fake
panel, with the voice detector Home Assistant 2026.11 ships, and with
recordings from that 6741W. Not yet run on the panel itself.

### Fixed

- The live transcript wrote down "Yeah." when nobody spoke. The sound level
  alone decided where an utterance starts, the line of a 6741W hisses, and
  the engine made a word of some of the noise. Now the voice detector of
  Home Assistant's Assist pipeline (microVAD) decides, and the sound level
  only if that detector is not there, fails, or is switched off. An
  utterance starts after 100 ms of voice in a row, its text is dropped if it
  had less than 200 ms of voice in it, and a text that is a filler word
  alone ("Yeah", "Okay", "Ja", "Hm", "Thank you", "Vielen Dank",
  "Untertitel ...", punctuation) is dropped. The `transcribed` debug line
  says how much voice there was and what was decided.
- An RTSP client that was refused stayed connected. A card that asks again
  every second on a new connection was counted as one more client each
  time. A refused client is disconnected now.
- The development environment installed pymicro-vad 2, whose calls Home
  Assistant does not use. It is pinned to the version Home Assistant pins.

### Changed

- The slider **Live view timeout** acts on a live view that is up: its end
  is its start plus the new value, earlier or later, and a value below the
  time it has been up ends it at once. `sensor.*_live_view_ends` and the
  switch follow at once.
- One call carries at most the seconds of call per minute of the bus guard,
  45 by default, and the panel takes no second call while one is up. So a
  longer live view is not chained: it ends where the call has to, and the
  sensor and the switch say so in `requested_seconds`, `granted_seconds` and
  `limited_by`. Up to 0.3.4 it was cut without a word.
- The pause after a call of our own follows the panel. A 6741W closes its
  side of the call 0.3 s after the hang-up; from its last frame on that call
  the next live view waits 5 s (new option **Pause once the panel has closed
  the call**), not the 20 s of **Pause after a call of our own**, which stays
  as the longest. `sensor.*_live_view_possible_again` has `ends_by`.
- A call refused as busy right after a call of our own is tried again after
  2 s and 4 s inside the switch-on, before the user is refused. It is still
  no strike for the bus guard, and the guard's seconds of call per minute
  are as before.

### Added

- Option **Ask for a key frame every** (0 to 10 s, 0 is off). A 6741W sends
  a key frame every four seconds, and one half a second after a video
  request that is sent again. With the option at 1 or 2 a browser that joins
  late, or lost a packet, has its picture back sooner.
- Each entry of `calls_of_our_own.recent`: `answer_ms`, `video_request_ms`,
  `first_video_packet_ms`, `voice_request_ms` next to `first_video_ms` and
  `first_audio_ms`, and `busy_retries`; `video.video_requests`.
- Diagnostics, `history.live_transcript`: `voice_detector` and
  `utterances_dropped`.
- [Video settings](docs/video-settings.md): what size, frame rate and rate do
  on a 6741W, measured, with two stills.

### Notes

- The time to the first picture, 2.4 to 3.0 s, and to the first sound, 5.6 s,
  is the panel's: the video request is out 1.2 s after the switch-on, and
  asking for the sound again does not bring it sooner. Nothing was changed
  in the order of the requests.
- The offer of the sound track in the RTSP description was not changed.

## 0.3.4 - 2026-11-29

### Fixed

- 0.3.3 did not start on Home Assistant 2026.11: the new device lookup
  `async_get_device_by_identifier` needs the config entry id as a second
  argument. A test now calls it with the real signature; before, the test
  environment had no such method, so the code path never ran.

## 0.3.3 - 2026-11-29

Tested against the fake panel and a fake speech-to-text engine. Not yet
tested with a real engine or a real panel. The fixes answer what 0.3.2
showed on a 6741W.

### Fixed

- A call of our own was not let go by the panel for about a minute, and the
  next one was refused as busy and tripped the bus guard. The release now
  carries the FIN, as the hang-up of an answered ring does, and the frames
  the panel still sends on the call are acknowledged and its end is closed.
- The options form showed the quick replies as a suggestion, so a client that
  saved the form as shown wiped them. They are a default now; a list is read
  as well as text; a single `-` means none.
- The deprecated `device_registry.async_get_device` is no longer called where
  the newer lookup exists.
- A channel the panel closes (`ef010300`, logged as an unknown management
  frame) is acknowledged.
- Refused RTSP viewers are logged once a minute at info, the rest at debug.
- A key frame sent as several slices was counted as several key frames.

### Changed

- After a call of our own the next one is refused for 20 s (option), in
  words and with the seconds left, instead of being placed. A frame on the
  old call puts it off further. "Busy" within 90 s of our own call is no
  strike for the bus guard. New `sensor.*_live_view_possible_again`, and
  `cooldown_until` on the switch.
- Sound of a call of our own: the audio request is sent once before the
  voice status, and repeated after 0.5 s, 1.5 s and 3.5 s while no sound has
  come. Untested on a panel.
- The ring preview starts 0.4 s after the ring, not 1 s.
- Speech is converted while it arrives when it comes as WAV, without ffmpeg.
  Quick replies are rendered once, kept, and rendered ahead after the start.
- **Ask for the larger picture** became **Picture size to ask for**; a stored
  "on" becomes 800x480.

### Added

- `sensor.*_last_door_release` with result, door, path, who and latency, the
  last 20 releases, kept across restarts; one logbook entry a press.
- Holding the door open: releases repeated for up to 30 s after a press, with
  a number entity, a stop button, and the hold in the record. Off by default.
- The long debug capture: every frame and event to disk for up to 14 days,
  hourly files, a size limit, no media content and no token. A switch, a
  size sensor, `tools/capture_summary.py`, and the last hours in the bundle.
- Video request options: picture size, frame rate, rate. The video stats
  show what was asked for next to what came, `half_height_fields` and
  `withheld_after_loss_s`.
- Diagnostics: `history.latency` with p50 and p95 of door releases by path,
  first picture and first sound of a live view, speech; the steps of the
  last ring; `history.unsolicited`, traffic nobody asked for, without
  addresses.
- `ring_preview` events carry `ring_at` and `since_ring_ms`.

- Live transcript, opt-in. While a call has its sound open, what the visitor
  says is cut into utterances and streamed to Home Assistant's speech-to-text
  as it is spoken. `sensor.*_live_transcript` holds the latest utterance, the
  turns of the call and interim text; `sensor.*_last_transcript` the last
  call and previews of earlier ones. Bus event `transcript_segment`.
- What Home Assistant says is added to the transcript from its known text.
- Transcripts of the last 50 calls are kept with the history, for the days
  set for transcripts. `delete_transcripts` and `clear_history` remove them.
- An engine that is not known to run locally is refused unless allowed, in
  the options form and at run time.
- Options: the engine, the pause that ends an utterance (500 ms), interim
  text, and the permission for a non-local engine.
- Diagnostics: time from the end of speech to the text and from sound to
  interim text, as p50 and p95. No words.
- A transcript card in `docs/intercom-view.yaml`.

### Notes

- Home Assistant's speech-to-text has no partial results. Interim text is the
  utterance so far, transcribed again every 1.5 s.
- The history store now holds words, if and only if the live transcript is on.

## 0.3.2 - 2026-11-29

Tested against the fake panel. Not yet tested against a real one.

### Added

- Sound in the live view. The switch **Live view** opens the sound with its
  call, in the order of an answered ring: audio request, voice status on,
  audio request, video request. You hear the entrance, and the card's
  microphone, the quick replies, `comelit_vip.speak` and
  `assist_satellite.announce` are heard there. New option **Sound in the live
  view**, on by default. A snapshot and a grabbed video stay silent.
- Speaking is refused only when no call is up at all, and the error says what
  is needed.
- The log of calls of our own carries `sound`, `audio_frames`,
  `first_audio_ms` and `talk_back_frames_sent`.

- History survives a restart. The last 50 calls, the last 20 door presses,
  the times of the last ring and the last missed call, the timings of the
  last ring and the last picture of each entrance are kept in Home
  Assistant's storage and are there again before the panel answers. The
  camera shows the last visitor, not a placeholder. No sound and no words
  are stored. Action `comelit_vip.clear_history`.
- `number.*_tts_volume`, 0 to 200 %, for everything said at the entrance. It
  applies from the next utterance and is kept across a restart. The option is
  its starting value. `comelit_vip.speak` takes `volume` for one utterance.
- A limiter after the gain, before the A-law encoding, so that loud is
  compressed instead of clipped.

### Changed

- The option **Volume of spoken text and sounds** goes from 0 to 200 %. A
  value above 200 from 0.3.0 is read as 200.

### Fixed, picture quality

- Video of two sources was mixed into one stream. The call takes video on any
  channel since 0.2.0; if a panel sends two streams, they were interleaved,
  which shows as blocks and smears. One source is shown now.
- A viewer that joined a running call got video from the middle of a group of
  pictures. Every viewer now starts at a key frame, with the parameter sets
  in front.
- After a missing or reordered packet the rest of the group was passed on,
  and the renumbering for each viewer hid the gap from the decoder. It is
  held back until the next key frame now.
- Video thrown away by a full queue left a hole nobody saw. It closes the
  stream until the next key frame and is counted.

### Added, picture quality

- Per call: picture size, profile, fields or frames, frames per second, bit
  rate, key frame interval, gaps, packets held back, other streams. In the
  diagnostics and in a debug line of the logger `media`.
- The video request is sent again when a viewer joins and after a loss, to
  get a key frame sooner.
- Option **Ask for the larger picture**, off and experimental.

### Unchanged on purpose

- A conversation of the satellite, and with it the responder, needs a ring.
  It is never held on a live view.

## 0.3.1 - 2026-11-29

Tested against the fake panel and, for the blueprints, as real automations
in Home Assistant with mocked phones. Not yet tested against a real panel.

### Added

- Switch **Live view**: on calls the entrance, off hangs up, and it goes off
  by itself at the timeout, on a ring, on a panel release and when the bus
  guard steps in. Number **Live view timeout** sets the timeout per use, 10
  to 120 s, capped by the bus guard. Sensor **Live view ends** for a
  countdown. The switch needs the option **Live view without a ring**.
- Notification blueprint: the bell at the flat door gets a text of its own.
- `call_ended`, `missed_call` and `answered_elsewhere` carry `ring_id`,
  `seconds_since_last_ring` and `call_type`.

### Fixed, notification blueprint

- "Niemand hat geöffnet." was sent for every call that ended: the flat door
  bell, calls from other flats, and rings that were never announced. It is
  now sent only for an entrance ring that this automation announced.
- A ring taken at the wall monitor was reported as "Niemand hat geöffnet.".
  It now says "Am Monitor angenommen.", and an answered call "Gespräch
  beendet.".
- The picture, the clip and the end of a ring that was not announced, because
  it followed another too soon, were still sent.
- Each update of the notification alerted the phone again. Updates are now
  quiet (`alert_once`, passive on iOS). Only the ring alerts.
- A second ring replaced the notification of the first, and the end of the
  first then overwrote the second. The tag is now per ring.
- The clip was attached for iOS with a content type that does not exist. The
  `image` and `video` keys are used, which both apps read.
- An empty intercom view path produced a notification that opened nothing and
  a Live button without a target. Both are left out now.
- A camera that is unavailable was still given to iOS as the preview.
- A picture or clip event without a URL, when the clip folder is not a media
  folder, sent an update with nothing new.
- With more than one intercom a tap could not name its intercom. The button
  ids carry the config entry now. Buttons of notifications sent by 0.3.0 no
  longer work.
- A ring delivered late said "Es klingelt" as if it were now.
- An empty quick reply title made a button without text.

### Fixed, responder blueprint

- The category from the picture never reached the agent: it was set inside a
  block and gone after it. It is read back from the integration now.
- The AI task was asked about the camera's still even when that was a
  placeholder or the picture of an earlier visitor. It is asked only if the
  still is from the last minute.
- The switch is checked again after the classification.

## 0.3.0 - 2026-11-29

Tested against the project's fake panel, a fake Assist pipeline and a fake
speaker service. Not yet tested against a real panel. See
`docs/live-test-plan.md` and `docs/upgrade-0.3.0.md`.

### Added

- Blueprints `ring_notification.yaml` and `responder.yaml`, the dashboard
  view `docs/intercom-view.yaml`, and `docs/architecture.md` with state and
  sequence diagrams of every flow. CI renders the diagrams.
- A logger per part of the integration (`link`, `call`, `door`, `media`,
  `rtsp`, `bus_guard`, `satellite`, `speaker_id`, `viper.wire`). At info, the
  default, every change of state and every reconnect is logged with its
  cause.
- Select **Log level**, switch **Protocol trace** (into memory, optionally a
  rotating file, off by itself after 30 minutes) and button **Capture debug
  bundle**. No YAML needed.
- Tokens, passwords, cloud settings, media content and spoken words are kept
  out of logs, trace and bundle.
- Diagnostics: the last 50 link events with causes, and the satellite's turn
  metadata.

- Responder mode. A switch, off by default, that lets the Assist satellite
  answer a ring for a conversation. While the satellite converses, door and
  actuator commands are refused unless a person pressed the button in Home
  Assistant.
- Transcripts of the satellite's conversations, opt-in, with retention and a
  delete action. Bus event `conversation_transcript`.
- Speaker identification, experimental and opt-in: an interface, a backend
  for a local HTTP service, a reference service in `contrib/speaker-id`, and
  the actions `enroll_voice` and `delete_voices`. Bus event
  `speaker_identified`.
- `comelit_vip.ring_action`: one action for one ring, once, for notification
  buttons. Ring events carry `ring_id` and `seconds_since_last_ring`.
- `comelit_vip.note_visitor`, for what an automation found out about who
  rings.

- The entrance panel is an Assist satellite. `assist_satellite.announce`,
  `start_conversation` and `ask_question` work inside the call of a ring. The
  pipeline select decides speech-to-text, agent and voice. The visitor's
  sound is decoded to 16 kHz PCM for the pipeline; replies go to the panel as
  talk-back. New option for the longest conversation.
- Quick replies from the options, each as a button and through
  `comelit_vip.quick_reply`. `comelit_vip.speak` wraps the satellite's
  announcement. Options for the replies, whether speaking answers the ring,
  and the volume. Bus event `spoken`.
- Actions `comelit_vip.answer` and `comelit_vip.hangup`.

- Preview on ring, on by default. A ring from an entrance is joined without
  answering. Its first picture is saved and becomes the camera's still. A
  short clip follows, as H.264 baseline MP4 with the index in front. New
  options **Preview on ring** and **Preview clip**. Bus event `ring_preview`
  with paths, media URLs and the time to the first frame.
- Answering during a preview opens the sound on the preview's channels. No
  channel is closed and opened again, and the viewers stay connected.
- After an explicit answer the call is kept for 30 s without a viewer.
- `last_ring_timing` in the diagnostics and on the call sensor.

- A door press is one command however often the button is pressed. A second
  press while one is on its way joins it and gets its result.
- On a ring from an entrance the integration replies at once, without
  answering (INVITE echo and capabilities). A press then only has to answer
  and release.
- Bus event `door_released` with `ok`, `path`, `ms` and `steps_ms`. The last
  20 presses are in the diagnostics as `door_presses`.
- Diagnostics count `planned_recycles`: the fresh connection taken every 50
  minutes for a fresh registration lease. These were the reconnects without
  a disconnect.

### Fixed

- The planned connection recycle no longer starts while a door press is on
  its way.
- A stream stopped in the moment its call ended could leave the call half
  closed, with its timers still running.

### Changed

- **Take a picture when somebody rings** is covered by **Preview on ring**.
- Background work of the integration no longer delays unloading it.
- A door press during a ring returns when the release is out, about 4 s
  sooner than before. The hang-up follows by itself 1.5 s later.
- A press while that hang-up is under way waits for the call to end and then
  releases. It used to send a command the panel may drop the connection on.
- An explicit answer after a door press keeps the call up.

## 0.2.0 - 2026-11-28

Tested against the project's fake panel. Not yet tested against a real one.
See `docs/live-test-plan.md`.

### Fixed

- Frames sent on a call the panel raised used a random sequence number. The
  panel acknowledges such frames and then drops them. They now continue from
  the acknowledgement number of the panel's INVITE.

- Ending a stream while its call was up could leave the call open on the
  panel: the close was cut short and no release was sent.

- Video of a call was dropped as "frame on unknown handle". The panel picks
  the handle its media arrives on. The call now listens before it asks for
  media and takes RTP on any handle nobody else claimed.
- The relay no longer calls the entrance again and again while a viewer is
  connected. Seen on a 6741W in Kit mode: the panel released each call, the
  relay called again at once, and the shared bus stayed busy.
- A call released by the panel is answered with a FIN, not with a second
  release. Frames the panel still sends on a call that is closed are
  acknowledged in its own terms, and late media of a closed call is dropped
  for 5 s instead of being logged or reaching the next call.

### Added

- Events `floor_call`, `answered`, `answered_elsewhere` and `missed_call`.
  `call_ended` carries `answered` and `duration`.
- Sensors **Call**, **Last ring** and **Last missed call**. **Call** lists the
  last 20 calls.
- Door and actuator buttons carry the category *configuration*, which keeps
  them away from voice assistants and generated dashboards by default.

- Picture of a ring before anybody answers. The relay joins the ring's own
  call. No option, no call of our own, no answer.
- Sound of the entrance after **Answer**, as a G.711 A-law track on the RTSP
  relay.
- Talk-back. The relay takes the viewer's microphone on an ONVIF backchannel,
  as go2rtc sends it, and plays it at the entrance in 20 ms frames over TCP.
  Silence is sent while nobody talks.
- The voice status `0x0070` is sent padded, and no empty data frame is ever
  sent before it: a 6741W needs both.
- Answering while watching keeps the viewer: the preview gives way to the
  call with sound.
- The last viewer leaving an answered call hangs it up.
- The still on a ring is taken from the ring itself.
- `docs/two-way-talk.md`: go2rtc, WebRTC, the microphone, a dashboard.

- Wake probe. While the link is down and the monitor is not in Kit mode, its
  port is tried every 3 s (option) instead of backing off. A try sends
  nothing. Not during a storm of closes by the panel.
- On a reconnect the registration for calls comes before the configuration
  is read again.
- Ring events carry `late`: true if the call came within 10 s of a wake.
- New event entity **Panel woke** and bus event type `panel_woke`.
- Diagnostics: wakes, the length of the last outage, and the time from the
  port answering to the registration.

- A door button pressed during a ring from an entrance answers the ring,
  releases the door inside the call and hangs up, as the Comelit app does. A
  release on a connection of its own is never sent during a ring: a 6741W
  closed the whole session on it.
- Buttons **Answer** and **Hang up**. Nothing answers by itself.
- An actuator, and a door during a floor call, are refused during a ring with
  a clear error. Nothing is sent.
- The log and the diagnostics name the last command sent before the panel
  closed the connection.
- The panel's keep-alive probe during a ring is acknowledged.

- Calls of Home Assistant's own to the entrance are off by default. New option
  **Live view without a ring**. With it on, only an explicit action places a
  call. Opening the camera stream never does.
- New button **Start live view** per entrance: allows one call for a viewer
  who opens the camera within 20 seconds.
- A call of our own is hung up after 30 s (option, 10 to 120), ends at once
  when a ring comes in, and is not placed while a call is up.
- New action `comelit_vip.grab_video`, button **Grab video** and event
  `video_grabbed`: record a clip on demand, hang up, return the paths.
- The camera shows a placeholder until a still exists.
- Diagnostics count the calls of our own and name who started each.

- Bus guard. A call that brings no video, or cannot be placed, is not
  repeated. A call that ended is restarted at most twice per viewer. The
  relay's calls may hold the bus 45 s per minute (option, 5 to 60). Each
  failure starts a cool-down of 30 s that doubles up to 10 minutes. A trip is
  logged as a warning, shown by the **Bus guard** binary sensor and counted in
  the diagnostics, with the handles and the release cause of the last call.
- A call that brings no media within 5 s is hung up and its viewers are
  dropped.
- The debug log puts releases (`0x000E`, with the cause) and media requests
  (`0x0011`, with medium, transport and handle) in words.

- Monitor mode. The integration reads the monitor's `pm-always-on` flag and
  infers Building mode (the monitor sleeps between calls) or Kit mode from it.
  New option **Monitor mode** to override. New binary sensor **Power management
  always on**.
- Keep-awake. In Kit mode the monitor is probed with `server-info` after 30 s
  of silence. New option **Keep-awake interval**, 10 to 240 s.
- Fast recovery. Reconnect waits are 5, 10, 20, then 30 s. New option for the
  longest wait.
- A door or actuator press with the link down reconnects at once, ignoring the
  backoff. It fails with an error and a persistent notification if the panel
  cannot be reached. Nothing is queued.
- Door and actuator buttons stay available while the link is down, so a press
  is not dropped by Home Assistant.
- Start without the monitor. The address books of the last connection are
  kept in the config entry. If the monitor is off the network when Home
  Assistant starts, the entities are created from them and the link comes up
  when the monitor is back.
- The log tells a storm of closes by the panel from a rejected token.
- New entities: **Connection** binary sensor, **Last connected** sensor,
  **Reconnect** button.
- Diagnostics: time since the last word from the monitor, counts of connects,
  disconnects and keep-awake probes, the monitor's `server-info`.
- TCP keep-alive timers: a dead connection is noticed in about a minute.
- `docs/feature-matrix.md` and `NOTICE`.
- German texts for the new entities and for the "panel asleep" error.

### Changed

- A floor call (tag `FF`) now fires `floor_call`. It used to fire
  `internal_call`. Adjust automations that waited for `internal_call`.

- Clips are written with AAC sound, because MP4 does not take G.711.

- The camera stream no longer starts a call by itself. Press **Start live
  view** first. The options for a still or a clip after a ring now also need
  **Live view without a ring**.

- The reconnect backoff no longer climbs to 600 s. Set the option to get the
  old behaviour.
- Diagnostics hide the monitor's cloud relay settings (`viper-p2p`).

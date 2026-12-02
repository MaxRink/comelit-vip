# Experiment plan: can the sound of a live view start sooner?

Measured on a 6741W in Kit mode with 0.3.5, a live view with sound, on
2026-11-29, in ms from the switch:

| Step | ms |
|---|---|
| The panel answers | 109 |
| Video request and voice request, sent together | 1219 |
| The panel asks for our sound (0x0011, audio) | about 1240 |
| First video packet | 3303 |
| First sound | 5659 |

The sound was asked for again three times and that changed nothing. With
sound the video came at 10.9 pictures a second and 746 kbit/s, without at
15.5 and 1080. An answered ring took 5.5 to 6.2 s to its first sound too.

This plan finds out which of these it is:

- **A.** The panel needs that long for sound, whatever we send. Nothing to gain.
- **B.** The video request holds the sound back. Asking for the voice first helps.
- **C.** The panel waits for something of ours: our sound, or our own answer frame.
- **D.** Asking again for the sound restarts something and costs time.
- **E.** The sound is there earlier and is silence at first.
- **F.** Part of the delay heard in the browser is behind the relay, not at the panel.

Everything here is a service call. No step opens a door. Every step sends
only silence to the entrance, except step 6b, which says so.

## What a run does to the panel

- Each call is a live view: the camera of the entrance switches on, the
  shared bus is held, and the wall monitor cannot be used for those seconds.
  The entrance speaker is opened for calls with sound; what it gets is
  digital silence. A faint click or hiss when it opens is possible and is
  the same as with any live view with sound.
- 12 s per call is enough. After each call the run waits for the pause the
  panel needs (5 s after the panel closed the call, 20 s if it did not say)
  and 5 s more. Twelve calls take about six minutes.
- The run ends by itself at the first refusal, at a bus guard trip, when a
  call brings no media, when somebody rings, and when
  `comelit_vip.stop_timing_experiment` is called. A ring is never held up:
  the call of the run is hung up at once.
- Never more than 20 calls per run. Leave a few minutes between runs.

## 0. Before

1. 0.3.6 is installed. **Live view without a ring** is on. The monitor is in
   Kit mode. `sensor.*_ruf` is `idle`. No live view is up.
2. Switch the debug capture on: `switch.*_debug_aufzeichnung`.
3. Listen for the event, to see when a run is over: Developer tools >
   Events > listen to `comelit_vip_experiment_done`.
4. Pick an hour when nobody is expected at the door.

Each run writes `/config/comelit_vip/experiments/<date>-<time>.json`. The
event and the sensor **Letzte Live-Ansicht** name the file. To read a
summary on the command line:

```sh
jq '.stopped, (.summary.variants | map_values({n: .calls, failed, answer: .answer_ms.median, video: .first_video_ms.median, audio: .first_audio_ms.median, audio_p90: .first_audio_ms.p90, after_voice: .audio_after_voice_status_ms.median, quiet: .leading_quiet_ms.median, fps: .video_fps.median, kbps: .video_kbps.median}))' /config/comelit_vip/experiments/<file>.json
```

`"stopped": null` means the run reached its end. Anything else is the
reason it ended early; fix that before the next step.

## 1. One quiet call

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline]
  calls_per_variant: 1
  seconds: 12
```

Expect: one file, `stopped: null`, one call with `first_audio_ms` near 5600
and `first_video_packet_ms` near 3300. Stand at the entrance for this one
call, or have somebody there: nothing may be heard from its speaker but, at
most, a click.

If it is refused: the message says why (live view off, a call in progress,
the bus guard, the pause after a call).

## 2. The baseline, and the price of sound for the video

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, no_sound]
  calls_per_variant: 3
  seconds: 12
```

Six calls. Read:

- `summary.variants.baseline.first_audio_ms`: the figure to beat. Note the
  median and the p90; the difference is the noise of the measurement.
- `summary.with_sound.video_fps` and `video_kbps` against
  `summary.without_sound`: the price of sound for the video.
- In one call, `calls[0].debug.video_rate`: `before_sound` against
  `with_sound`. If the rate drops in the moment the sound starts, the panel
  shares one budget between the two. If it is low from the first picture,
  the request for sound alone sets the lower rate.
- `calls[0].debug.audio_start` (hypothesis E): `first_frame_dbfs` near -72
  and `leading_quiet_ms` above 200 mean the panel sends silence first; the
  sound that can be heard starts that much later than `first_audio_ms`.
  `arrival_span_ms` much below `rtp_span_ms` means the first sound came in a
  burst: the panel had it waiting.
- `calls[1].after_last_call`: how soon after the call before it this one was
  tried, and `accepted`. With `busy_retries` 0 in every call the pause is
  long enough.

## 3. The order of the requests (hypothesis A against B)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants:
    - baseline
    - voice_only
    - voice_first
    - "voice_first,video_delay_ms=1500"
    - video_first
  calls_per_variant: 3
  seconds: 12
```

Fifteen calls, about eight minutes.

| Variant | On the wire |
|---|---|
| `baseline` | audio request, panel's audio request, voice status, audio request, video request |
| `voice_only` | the same without the video request |
| `voice_first` | the same, the video request 500 ms later (or `video_delay_ms`) |
| `video_first` | audio request, panel's audio request, video request; after the first video packet: audio request, voice status, audio request |

Read `audio_after_voice_status_ms` (from our voice status to the first
sound: the panel's own share) and `first_audio_ms` per variant.

- `voice_only` as slow as `baseline` (within the p90 spread of step 2):
  **A**. The panel needs its 4.4 s for sound alone. No order can help.
  Skip to step 5.
- `voice_only` clearly faster (500 ms or more at the median): **B**. Then
  look at `voice_first`: the sound should start as early as in `voice_only`
  and `first_video_ms` should be later by about the delay. The best delay is
  the smallest that still has the fast sound.
- `video_first`: `audio_after_voice_status_ms` much shorter than baseline
  means the panel starts sound fast once the video runs, and the sum
  (`first_audio_ms`) decides. Note: a viewer that connects before the voice
  is open is not offered the sound track, so this variant cannot become the
  default without a change to the relay.

## 4. Like an answered ring (hypothesis C and D)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, no_nudges, send_answer, udpm_late, ring_like]
  calls_per_variant: 3
  seconds: 12
```

| Variant | On the wire |
|---|---|
| `no_nudges` | the sound is not asked for again at 0.5 s, 1.5 s and 3.5 s |
| `send_answer` | our own 0x000C (`000c000000000000`) after the panel's, as when a ring is answered |
| `udpm_late` | the UDPM channel is opened after the panel's 0x000C, with the two RTPC channels, not before the capabilities |
| `ring_like` | all three: what an answered ring looks like, apart from the INVITE echo |

In code and on the wire a call of our own with sound and an answered ring
already send the same audio request, voice status, audio request and video
request in the same order, with the same bytes. These three are every
difference that is left. The voice status carries the entrance's address in
both.

- `no_nudges` faster than `baseline`: **D**. Make it the default.
- `no_nudges` the same: the nudges do nothing; they can go.
- `send_answer` or `ring_like` faster: **C**. The panel treats the call as
  answered only with our frame.
- A variant with a call refused or without media ends the run. That variant
  is out; run the others again without it.

For comparison with a real ring: ring at the entrance, answer it in Home
Assistant, hang up, download the diagnostics. `history.wire_timelines` has
one entry of kind `ring` and the entries of kind `live_view`. Put the two
side by side: the frames between the answer and the first sound.

## 5. Our own sound (hypothesis C)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, backchannel_late, backchannel_off]
  calls_per_variant: 3
  seconds: 12
```

| Variant | On the wire |
|---|---|
| `baseline` | our silence goes out every 20 ms from the moment the voice is open (`first_backchannel_ms`) |
| `backchannel_late` | nothing of ours until the panel's first sound |
| `backchannel_off` | nothing of ours at all |

- All three the same: the panel does not wait for our sound.
- `backchannel_late` or `backchannel_off` slower, or without sound: the
  panel does wait. Then our sound is already as early as it can be, and
  only step 6b is left to try.

## 6. Rate and key frames

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants:
    - baseline
    - low_rate
    - "bitrate=512"
    - key_frames
  calls_per_variant: 3
  seconds: 15
```

`low_rate` asks for 8 pictures a second at rate 256; `bitrate=512` for the
rate field 512; `key_frames` repeats the video request every 2 s. The audio
request has no field for a rate: it is `0011 18 02 00000000 <handle> 0000`
and nothing else.

- Does a lower video rate bring the sound sooner, or keep the picture
  smoother with sound? Compare `first_audio_ms`, `video_fps`, `video_kbps`.
- `calls[].debug.key_frames.after_video_request_ms`: how long after each
  video request the next key frame came. About 500 ms each time means the
  request brings one; values spread up to 4000 mean it does not.
  `gaps_ms` are the distances between key frames.

### 6b. The low noise (audible, in principle)

Only if step 5 says the panel waits for our sound.

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, noise]
  calls_per_variant: 3
  seconds: 12
  allow_noise: true
```

`noise` sends two seconds of the quietest sound A-law has that is not
silence (samples of 8 and 24 of 32768, about -66 dBFS) to the entrance
speaker, then silence. It should not be heard; stand there for the first
call.

## 7. Other capability bytes (speculative, last)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [panel_capabilities]
  calls_per_variant: 1
  seconds: 12
```

We send `0003490027000000`, the app's bytes; the panel answers with
`000350033b000000`. This sends the panel's own bytes back. Nobody knows
what the bits mean. One call first. If it is refused the bus guard trips
and no call is possible for 30 s; that is the whole damage.

## 8. Behind the relay (hypothesis F)

1. Open the dashboard on the device that showed the 3 s between picture and
   sound. Switch **Kamera live** on, wait for the sound, switch it off.
2. Download the diagnostics. `history.rtsp_clients.recent`, the entry with
   go2rtc's `user_agent`:
   - `describe_ms` to `describe_answered_ms`: the call being set up.
   - `play_ms` to `first_video_sent_ms`: the wait for a key frame.
   - `first_audio_sent_ms` minus `first_video_sent_ms`: how much later the
     relay had sound to send than picture.
   - `setup_track1_ms` missing: the client was not offered or did not take
     the sound track.
3. Compare with the same call in `calls_of_our_own.recent`:
   `first_audio_ms` minus `first_video_ms`. If the relay's difference is the
   same as the call's, the browser adds nothing; what is heard later than
   that is buffering in go2rtc or the browser.

## 9. Deciding

A variant becomes the default if all of these hold:

1. Its median `first_audio_ms` is at least 500 ms below the baseline's of
   the same run, and its p90 is below the baseline's median.
2. That held in two runs on two days.
3. No call of it failed, was refused or needed a busy retry.
4. Its median `first_video_ms` is not more than 500 ms above the
   baseline's, and its `video_fps` is not below it.
5. It was tried by hand as the option **Experiment switches for calls of
   our own** for a day of normal use, with the card and its microphone.

If no variant passes: it is the panel (**A**). Then what is left is to show
it honestly, and to look at `leading_quiet_ms` and step 8 for the part that
is not the panel's.

Send the result files, or a debug bundle made after the runs: it holds the
capture, and `python3 tools/capture_summary.py /config/comelit_vip/capture`
prints every run, every call and every timeline in it.

## 10. What the vendor app does (0.3.7)

The Comelit app's native engine was read statically on 2026-11-30 (never
run against a panel). Three things in it bear on the start of the sound.
Each is a switch here. A call that no switch touches is still the call of
0.3.5, frame for frame.

What 0.3.7 measures on every call, with no switch, in `calls[]` and in the
sensor **Letzte Live-Ansicht**:

- `media_offer_ms`: when the panel's first media offer (0x0012) came, or
  null. `debug.media_offers` lists each with medium, address and port.
- `panel_voice_status_ms`: when the panel sent a voice status (0x0070) of
  its own, or null.
- `debug.capabilities`: the bytes we sent and the bytes the panel sent, and
  bit 1 of the first byte of each.
- `timeline.frames`: every frame with its opcode, as before. A frame with an
  opcode not seen so far, shortly before `first_audio_ms`, is the thing to
  look for: the engine starts its sound on an event it calls `MSGASS_ENDED`
  (0xBAE). That code is internal to the engine and never on the wire, so it
  cannot be waited for; what causes it might be.

### 10a. Look first, send nothing new

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline]
  calls_per_variant: 2
  seconds: 12
```

Read with:

```sh
jq '.calls[] | {media_offer_ms, panel_voice_status_ms, first_audio_ms, caps: .debug.capabilities, offers: .debug.media_offers, ops: [.timeline.frames[] | select(.dir == "rx" and .op != null) | [.ms, .op, .what]]}' /config/comelit_vip/experiments/<file>.json
```

- `media_offer_ms` null in both calls: a 6741W sends no 0x0012 on a call of
  our own. Skip 10c; `answer_offer` has nothing to answer.
- `media_offer_ms` set: note the medium, address and port, and how long
  before `first_audio_ms` it came.

### 10b. The capability bit (issue #28)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, capab_bit1]
  calls_per_variant: 3
  seconds: 12
```

`capab_bit1` sends `00034b0027000000`: the app's bytes with bit 1 of the
first byte set. The engine starts its sound only when bit 1 of a capability
byte it received is set; which byte of the message that is, is not
established, and the panel may not use this gate at all. For another byte
write the eight bytes out, for example `capabilities=0003490227000000`.

Risk: unknown capability bits. One call first if you want to be careful
(`calls_per_variant: 1`). A refusal trips the bus guard for 30 s and ends
the run; nothing else was seen to follow from other capability bytes on the
fake panel, and nothing is known about the real one.

- `capab_bit1` at least 500 ms faster at the median of `first_audio_ms`:
  the gate is real. Run it again on another day (step 9).

### 10c. The media offer (issue #27)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, send_offer, answer_offer]
  calls_per_variant: 3
  seconds: 12
```

| Variant | On the wire |
|---|---|
| `send_offer` | after voice status and audio request: `0012 18 02 00000000 <our audio handle> 0000`, once |
| `answer_offer` | the same frame, once, and only as the answer to an audio offer of the panel |

Risk: 0x0012 is a message type this integration never sent before. Its
body is the audio request's body under the offer's opcode; what the panel
expects in an offer from a client is not established. The panel may ignore
it, or release the call. Run `send_offer` alone with one call first:

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [send_offer]
  calls_per_variant: 1
  seconds: 12
```

### 10d. The payload limit of the video request (issue #32)

```yaml
action: comelit_vip.run_timing_experiment
data:
  variants: [baseline, payload_1300]
  calls_per_variant: 3
  seconds: 15
```

`payload_1300` names 1300 bytes as the largest RTP payload in the video
request, the engine's own default, where we send 65535. Compare
`video_kbps`, `video_fps`, `first_video_ms` and, in `calls[].video`, the
losses. Low risk: the field is one the panel already reads.

### 10e. The talk buffer (issue #33), by hand

A run sends only silence, so this is not for a run. Set the option
**Experiment switches for calls of our own** to one of:

| Line | What it does |
|---|---|
| `talk_200` | at most 200 ms of the microphone's sound wait, not 800 |
| `talk_200_prebuffer` | the same, and after the sound ran out 40 ms gather before it goes on |
| `talk_buffer_ms=300,talk_prebuffer_ms=60` | any other pair: 100 to 2000 and 0 to 200 |

These two switches also hold on an answered ring; no other switch does.
Talk through the card for half a minute, hang up, and read the attribute
`talk` of **Letzte Live-Ansicht** (after a live view), or
`calls_of_our_own.recent[-1].debug.talk` in the diagnostics:
`waiting_ms_mean` and `waiting_ms_max` are the delay the buffer added,
`dropped_ms` what it threw away as too old, `underruns` how often the sound
ran out in the middle. Lower `waiting_ms_mean` with `dropped_ms` near 0 and
no stutter heard at the entrance is the better setting.

Two more for the same option line, for speech and for speech-to-text, with
nothing to measure in a run: `stt_resample=filtered` (the visitor's sound is
interpolated to 16 kHz, not doubled) and `tts_8k=on` (speech is asked for
at 8 kHz, so the speech engine brings the rate down, with its filter).
Several go in one line: `talk_200,stt_resample=filtered,tts_8k=on`.

## Results 2026-12-02

Run on the 6741W in Kit mode (entrance SB100001) with 0.3.8, 01:23 to
01:34, 23 calls in all. The files are
`/config/comelit_vip/experiments/20261202-0023*.json` to
`20261202-0031*.json` on the Home Assistant host. No call was refused and
the bus guard never tripped.

Median of `first_audio_ms` per variant, in ms from the start of the call:

| Variant | First sound | Against the baseline | Video |
|---|---|---|---|
| `baseline` (two runs) | 5481 and 5634 | | 12 pictures a second |
| `voice_first` | 6049 | slower | |
| `video_first` | 6565 | slower by about a second | drops to 2 pictures a second |
| `ring_like` | 5640 | the same | |
| `capab_bit1` (two runs) | 5555 and 6222 | the same to slower | |
| `payload_1300` | 5554 | the same | |
| `key_frames` | 5754 | the same | 14 pictures a second |
| `backchannel_late` | 5606 | the same | |

The first picture came 2.9 to 3.8 s after the start of the call in every
variant. An empty cell was not part of what was reported; the files have it.

What this settles:

- **A.** The sound starts about 5.5 s after the start of the call whatever
  is sent: the two baselines differ by 150 ms, and no variant is below
  either by the 500 ms that section 9 asks for. The delay is the panel's.
  No variant becomes the default and the call stays the call of 0.3.5.
- **B, C, D are out.** The order of the requests (`voice_first`,
  `video_first`), our own answer and the late channels (`ring_like`), and
  our own sound (`backchannel_late`) change nothing for the better.
- **The capability bit (10b, issue 28) does nothing here.** `capab_bit1`
  is as slow as the baseline or slower. The gate of the vendor engine is
  the app's own, not the panel's.
- **No media offer (10a, issue 27).** The panel sent no 0x0012 on any call
  of our own. `answer_offer` has nothing to answer on a 6741W, and there is
  no offered address to wait for.
- **`video_first` must never be the default.** It costs the sound a second
  and the picture falls to 2 a second. It stays a variant of a run and
  nothing else.
- **The payload limit (10d, issue 32) changes nothing** that was measured.
  65535 stays.
- **A key frame asked for every second or two makes the picture a little
  smoother**: 14 pictures a second against 12, for a sound 100 to 300 ms
  later, which is inside the spread of the baseline. Whoever wants that
  sets **Ask for a key frame every** (`video_key_frame_seconds`) to 1 in
  the options; the default stays 0.

Not measured in these runs: E (silence at first, `leading_quiet_ms`), F
(behind the relay, section 8), and the talk buffer of 10e, which needs a
person at the microphone and not a run.

# Upgrading to 0.3.5

For an installation that runs 0.3.3 or 0.3.4.

## 1. Update

Update the integration to `v0.3.5` and restart Home Assistant. No entity is
new and none was renamed. The blueprints did not change.

What changes by itself:

- The live transcript no longer starts an utterance on noise. It uses the
  voice detector of Home Assistant's Assist pipeline.
- The slider **Kamera live Dauer** (`number.*_live_view_timeout`) acts on a
  live view that is up. The end is the start plus the slider.
- `sensor.*_live_view_ends` (German: `sensor.*_kamera_live_endet`) and the live view switch have
  `requested_seconds`, `granted_seconds` and `limited_by`.
- After a live view the next one is possible about 5 s after the panel has
  closed the call, not 20 s after. `sensor.*_live_view_possible_again` has
  `ends_by`.
- A refused RTSP client is disconnected.

## 2. Options

**Settings > Devices & services > Comelit ViP Intercom > Configure.** Three
are new. None has to be set.

| Option | Default | Set it when |
|---|---|---|
| Tell a voice from noise with the voice detector of Assist (`transcript_voice_detector`) | on | Off if a visitor who speaks is not written down. |
| Pause once the panel has closed the call (`call_cooldown_min`) | 5 s | Longer if the next live view is refused as busy; 0 for the old fixed pause. |
| Ask for a key frame every (`video_key_frame_seconds`) | 0, off | 1 or 2 if the picture in the browser stands still for seconds at the start. |

**Frame rate to ask for**: leave it at 16. A 6741W does not honour 5.
**Picture size to ask for**: 640x480 and 800x480 give 640x240. See
[video settings](video-settings.md).

## 3. The card

For 640x240 the card needs
`style: "video {aspect-ratio: 4/3; object-fit: fill}"`. The WebRTC Camera
card plays the sound only if the player is not muted: `muted: false` on the
card, and the speaker symbol of the player not crossed out. With that the
sound of 0.3.4 was there; nothing was changed for it in 0.3.5.

## 4. Check, and send back

The steps are in the [live test plan](live-test-plan.md), section 13. After
them, download the diagnostics and send from `history`:

- `live_transcript`: `voice_detector`, `utterances`, `utterances_dropped`;
- `calls_of_our_own.recent`: `answer_ms`, `video_request_ms`,
  `first_video_packet_ms`, `first_video_ms`, `first_audio_ms`,
  `busy_retries`, and `video.video_requests`, `video.key_frames`;
- from the debug log of `satellite`: the lines with `transcribed` and
  `sound of the call`;
- from the debug log of `bus_guard`: `the panel closed our last call` and
  `still busy with our last call`.

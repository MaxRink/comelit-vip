# Upgrading to 0.3.7

For an installation that runs 0.3.6. A call that no switch touches is the
call of 0.3.6, frame for frame, with one exception: a viewer that reads too
slowly now loses all that waited for it and starts again at the next key
frame, where before it got a picture that did not decode.

## 1. Update

Update the integration to `v0.3.7` and restart Home Assistant.

What changes by itself:

- German and Italian are complete. With German the camera is now called
  **Eingang** and the setup dialog and the actions are in German. Entity ids
  that exist do not change.
- **Letzte Live-Ansicht** and the diagnostics have new fields:
  `media_offer_ms`, `panel_voice_status_ms`, and under `debug`:
  `capabilities`, `media_offers`, `talk`.
- The option **Frame rate** takes 1 to 30.

## 2. Options

No new option. The line **Experiment switches for calls of our own**
(`experiment`) knows more switches:

| Switch | Default | What it does |
|---|---|---|
| `talk_buffer_ms` | 800 | How much sound of a microphone may wait; older sound is dropped. Also on an answered ring. Preset `talk_200`. |
| `talk_prebuffer_ms` | 0 | After that sound ran out, how much gathers before it goes on. Also on an answered ring. Preset `talk_200_prebuffer` (200 and 40). |
| `stt_resample` | `repeat` | `filtered` interpolates the visitor's sound to 16 kHz for speech-to-text. Options line only. |
| `tts_8k` | off | Speech is asked for at 8 kHz. Options line only. |
| `max_payload` | 65535 | The largest RTP payload named in the video request. Preset `payload_1300`. |
| `answer_offer`, `send_offer` | off | A media offer (0x0012) of our own for the sound. New on the wire: read section 10c of the experiment plan first. |
| `capabilities` | the app's | Preset `capab_bit1` sets bit 1 of the first byte. |

## 3. What to try on the panel

[Section 10 of the experiment plan](experiment-plan-audio-start.md#10-what-the-vendor-app-does-037)
has the service calls, in this order: 10a (look only), 10b `capab_bit1`,
10c `send_offer` and `answer_offer`, 10d `payload_1300`, 10e the talk
buffer by hand.

## 4. Dashboard

[`intercom-view.yaml`](intercom-view.yaml) was brought in line with the
dashboard in use; see the head of the file.

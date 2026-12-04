# Upgrading to 0.3.11

For an installation that runs 0.3.10. Nothing changes on the wire, and no
ring is handled differently unless one of the new options is set. Every new
option is off by default.

## 1. Update

Update the integration to `v0.3.11` and restart Home Assistant. No entity is
added or removed.

## 2. Options

| Group | Option | Key | Default |
|---|---|---|---|
| Ring | Preview clip in seconds: the limit is now 90 s, and the clip ends with the ring | `preview_clip_seconds` | 5, as before |
| Ring | Record a ring answered here, with sound | `record_answered` | off |
| Ring | Days to keep pictures, clips and recordings (0: the last 40 ring files) | `media_days` | 0 |
| Ring | Answer a ring nobody took after (0: never) | `auto_answer_seconds` | 0 |
| Talking and speech | Keep a transcript file of each call | `call_transcripts` | off |

See [Recording a ring](../README.md#recording-a-ring) for what each one
does. They record or store the picture and the words of the people at the
entrance. Check the law where you live before you switch one on.

## 3. Replacing a cleanup of your own

If an automation or a `shell_command` deleted old ring files, set **Days to
keep pictures, clips and recordings** to the same number of days and remove
it. The integration checks at the start and every hour, and deletes only the
files it names itself (`ring-*`, `ring_*`, `grab-*`) in the clip folder, and
the days of `transcripts/` older than **Days to keep transcripts**.

## 4. Events

Two new types on `comelit_vip_event`, on the bus only:

- `call_recording`: `ring_id`, `video`, `video_url`. After an answered ring
  was recorded.
- `call_transcript`: `call_id`, `ring_id` (for a ring), `turns`, `json`,
  `text_file`, `video`, `recording`. After a call's transcript was written.

## 5. Cause 10 on a 6741W

`answered_elsewhere` was documented for a wired monitor only. A 6741W
(firmware 2.1.3, Kit mode) sends it too, 10 to 27 s after the ring, when the
wall monitor takes the call. Home Assistant's part of the ring ends then; no
sound reaches it.

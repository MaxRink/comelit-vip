# Upgrading to 0.3.3

For an installation that runs 0.3.2.

## 1. Update

Update the integration to `v0.3.3` and restart Home Assistant. The blueprints
did not change.

## 2. Turn the live transcript on

It is off until you do.

1. **Settings > Devices & services > Comelit ViP Intercom > Configure.**
2. Turn on **Live transcript of what the visitor says**.
3. **Speech-to-text engine for the live transcript**: pick your local engine,
   for example `stt.faster_whisper`. Empty uses the engine of the entrance's
   Assist pipeline.
4. Leave **Allow a speech-to-text engine that is not local** off.
5. **Pause that ends an utterance**: 500 ms. Lower shows text sooner and cuts
   sentences at short pauses.
6. **Days to keep transcripts**: as you want; 30 by default.

New entities: `sensor.*_live_transcript` and `sensor.*_last_transcript`. In a
German installation their ids end in `_live_transkript` and
`_letztes_transkript`.

## 3. The card

Take the last card of [`intercom-view.yaml`](intercom-view.yaml), the one
titled Transkript, and add it to your intercom view. Replace the two entity
ids at its top with yours.

## 4. Check, and send back

1. Switch the live view on, or answer a ring, and have somebody speak at the
   entrance. Text appears on the card about a second after they stop.
2. Press a quick reply: it appears as "Wir".
3. End the call. The card shows it as the last call. Restart Home Assistant:
   it is still there.
4. Download the diagnostics and send `history.live_transcript`: it holds the
   time from the end of speech to the text, p50 and p95, and no words.
5. If nothing appears: the log of `custom_components.comelit_vip.satellite`
   says whether the engine was refused as not local, or failed.

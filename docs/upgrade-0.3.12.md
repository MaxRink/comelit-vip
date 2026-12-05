# Upgrading to 0.3.12

For an installation that runs 0.3.11. No option moves and no command
changes on the wire.

## 1. Update

Update the integration to `v0.3.12` and restart Home Assistant. Two entities
are added: `sensor.*_call_holder` (who holds the call) and
`event.*_call_activity` (the timeline). See
[Who holds the call](../README.md#who-holds-the-call-and-what-happened).

## 2. Events

- A new bus event, `comelit_vip_activity`, with one event per entry of the
  timeline and `call_holder` when the holder changes. `comelit_vip_event`
  keeps its types.
- `answered` carries `ring_id` and `by`. `call_ended` carries `hung_up_here`
  and `hung_up_by`.

## 3. Dashboards

The views in `docs/intercom-view*.yaml` show the holder in the status line
and a "Verlauf" card. Copy the two cards into your own view if you use one.

## 4. Ring notification blueprint

Optional inputs `night_sound` (an input_boolean or switch), `night_start` and
`night_end`. While the switch is off, a ring is announced without sound in
that window. Without a switch nothing changes. A call taken over by another
station ends with "Von einer anderen Station übernommen.".

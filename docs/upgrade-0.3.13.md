# Upgrading to 0.3.13

For an installation that runs 0.3.12. No option moves and no command
changes on the wire.

## 1. Update

Update the integration to `v0.3.13` and restart Home Assistant. No entity is
added. The timeline of `sensor.*_call_holder` starts empty once and is kept
across restarts from then on.

## 2. Events

- `comelit_vip_activity` and `event.*_call_activity` have one more type,
  `taken_over_here`. Automations that list the types they expect may add it.
- An answer (button, notification, quick reply, auto-answer) that loses the
  ring to another station now fails with a reason, and the timeline gets an
  `action_failed` entry.

## 3. Dashboards

The "Verlauf" card of `docs/intercom-view*.yaml` has a label for
`taken_over_here` and reads `by` and `reason` with `get()`, so it renders in
the frontend's strict template mode. Copy the card again if you use one.

## 4. Ring notification blueprint

Re-import the blueprint for the new end texts: "Am Wandgerät oder in der App
angenommen." for cause 10, and "Klingeln nach N s beendet, hier nicht
angenommen." for a ring that ends with cause 0 before 50 s.

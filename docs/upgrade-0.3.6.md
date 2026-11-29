# Upgrading to 0.3.6

For an installation that runs 0.3.5. This is an experiment build: it adds
ways to measure and switches to try. A call that no switch touches is the
call of 0.3.5, frame for frame.

## 1. Update

Update the integration to `v0.3.6` and restart Home Assistant.

What changes by itself:

- The options form is in groups. Only **Live view** is open; click a group to
  open it. Groups called **Advanced** hold what a normal owner never needs.
  Nothing has to be entered again: the options are stored as before.
- One sensor is new: **Last live view** (`sensor.*_last_live_view`, German
  `sensor.*_letzte_live_ansicht`), a diagnostic entity. Its attributes are
  the figures of the last call of our own.
- **Responder mode** moves to the configuration entities of the device page.
- The diagnostics are larger: they hold the frames of the last eight calls
  and rings.
- An existing installation keeps all its entities enabled. Only a new one
  starts with the debug entities disabled (protocol trace, debug capture and
  its size, debug bundle, log level).

## 2. Options

One is new, in **Advanced: troubleshooting and experiments**.

| Option | Default | Set it when |
|---|---|---|
| Experiment switches for calls of our own (`experiment`) | empty | A timing experiment showed a variant that starts the sound sooner, and you want every live view to use it. For example `voice_first,video_delay_ms=300`. Empty it to go back. |

## 3. Actions

| Action | What it does |
|---|---|
| `comelit_vip.run_timing_experiment` | Places live views one after another, each as one of `variants`, and writes a result file. Fields: `variants` (list), `calls_per_variant` (1), `seconds` (12, at most 45), `gap` (5), `not_before`, `not_after`, `allow_noise` (false), `wait` (false). |
| `comelit_vip.stop_timing_experiment` | Ends the run before its next call and hangs up the call that is up. |

A run needs **Live view without a ring** switched on and Kit mode, as a live
view does. It never opens a door and sends only silence to the entrance.

## 4. Dashboard

[`intercom-view.yaml`](intercom-view.yaml) is a whole dashboard of two views
now, with the entity ids of the installation it was written for (German
names, prefix `wohnzimmer_comelit_intercom_`).
[`intercom-view-generic.yaml`](intercom-view-generic.yaml) is the same with
the integration's default ids. Both need the two helpers named at the top of
the file for the announcement field.

Ids in `intercom-view.yaml` that were derived from the German entity names
and not read from the installation: check them on the device page.
`button.*_annehmen`, `button.*_auflegen`, `sensor.*_kamera_live_endet`,
`number.*_sprechlautstarke`, `binary_sensor.*_bus_schutz`,
`binary_sensor.*_verbindung`, `sensor.*_zuletzt_verbunden`,
`sensor.*_letztes_klingeln`, `sensor.*_letzter_verpasster_ruf`,
`sensor.*_debug_aufzeichnung_grosse`, `switch.*_protokoll_trace`,
`select.*_log_level`, `button.*_debug_paket_erstellen`,
`button.*_neu_verbinden`, `event.*_turklingel`, `camera.*_entrance`,
`sensor.*_letzte_live_ansicht`.

## 5. What to test

[`experiment-plan-audio-start.md`](experiment-plan-audio-start.md), step by
step.

## 6. Going back

Install `v0.3.5`. The option `experiment` is ignored by it. The options form
of 0.3.5 reads the stored options as they are.

# Upgrading from upstream jfmlima/comelit-vip

Version 0.3.7, 2026-12-01.

For an installation that runs the upstream integration
[jfmlima/comelit-vip](https://github.com/jfmlima/comelit-vip) at version
0.1.0. The other upgrade notes start at 0.2.0 of this fork, a version an
upstream user never had; this note covers the step before them.

What this note rests on: the fork started from upstream commit `787d1af`
(version 0.1.0), and everything below was derived by comparing that commit
with this fork and from [the changelog](../CHANGELOG.md). Two limits:

- An upstream version later than `787d1af` was not compared. If upstream
  changed its stored data after that commit, this note does not cover it.
- The migration was not run on a real upstream installation by the authors
  of this fork. Take a backup first.

## What stays

- The domain is `comelit_vip`. The config entry, its token and the chosen
  user slot are kept. The config entry version is 2 in both, so nothing is
  migrated.
- The unique ids of the entities have the same form, so the door and
  actuator buttons, `event.*_doorbell`, `camera.*_entrance` and
  `button.*_update_snapshot` keep their entity ids and their history.
- The seven upstream options keep their keys and values: RTSP port, the two
  stream exposure options, picture and clip on ring, clip length, folder.
- `comelit_vip_event` on the bus with `type: ring`, `internal_call` and
  `call_ended`.

## What behaves differently after the update

Check your automations and dashboards against this list.

| Upstream 0.1.0 | This fork | What to do |
|---|---|---|
| Opening the camera stream calls the entrance. | The stream never places a call by itself. A call of our own needs the option **Live view without a ring**, Kit mode, and an explicit action. | Turn the option on if you want live video without a ring, then use the switch **Live view**. |
| **Update snapshot**, **Take a picture when somebody rings** and **Record on ring** place a call. | They still do, and that call is refused unless **Live view without a ring** is on. | Turn the option on, or use **Preview on ring**, which is on by default and takes the picture from the ring itself without a call. |
| The bell at the flat door fires `internal_call`. | It fires `floor_call`. | Change automations that waited for `internal_call` for that bell. |
| `call_ended` is the only end of a call. | `answered`, `answered_elsewhere` and `missed_call` are fired too; `call_ended` still comes last. | Nothing, unless an automation reacts to every event of the doorbell entity. |
| A door release during a ring is sent as it is and refused as busy. | A door button pressed during a ring from an entrance answers the ring, releases the door inside the call and hangs up. Answering stops the ringing at the wall monitor and the phones. | Know it before you press. |
| Door and actuator buttons have no category. | They carry the category *configuration*: not exposed to voice assistants and not on generated dashboards by default. | Put them on a dashboard yourself. |
| A live view runs for as long as a viewer watches, in cycles of about a minute. | A call of our own ends after 30 s (option), and the bus guard limits calls to 45 s a minute. | Raise the options if you need longer, with the shared bus in mind. |
| Reconnect waits climb to 600 s. | 5, 10, 20, then 30 s in Kit mode; a probe every 3 s otherwise. | Nothing. The option **Kit mode: longest wait between reconnect attempts** restores the old cap. |
| Clips have no sound. | Clips are written with an AAC sound track. | Nothing. |
| No dependencies beyond `ffmpeg` and `stream`. | Needs Home Assistant's `assist_pipeline` and `assist_satellite`, both part of a default installation. | Nothing on a default installation. |

New entities appear on the device page: the Assist satellite, answer and
hang up, quick replies, the live view switch and its sensors, the call
sensors, the connection sensors and more. See the README. Preview on ring is
on by default: a ring from an entrance saves a picture and a five second
clip in the clip folder. Turn it off in the options if you do not want that.

## Steps

1. Take a backup of Home Assistant.
2. In HACS remove the custom repository of upstream, or leave it and do not
   update from it. Do **not** remove the integration from **Devices &
   services**: that would delete the config entry.
3. Add `https://github.com/MaxRink/comelit-vip` as a custom repository of
   type **Integration** and install **Comelit ViP Intercom** from it. It
   replaces the files in `custom_components/comelit_vip`.
4. Restart Home Assistant.
5. Open **Settings > Devices & services > Comelit ViP Intercom >
   Configure** and look at the options. The form is in groups; the defaults
   are safe for a shared bus.
6. Read the upgrade notes in order for what each release added:
   [0.3.0](upgrade-0.3.0.md), [0.3.1](upgrade-0.3.1.md),
   [0.3.2](upgrade-0.3.2.md), [0.3.3](upgrade-0.3.3.md),
   [0.3.5](upgrade-0.3.5.md), [0.3.6](upgrade-0.3.6.md). There is no note
   for 0.3.4 on purpose: it only fixed the start on Home Assistant 2026.11.

A new installation of 0.3.6 or later starts with five debug entities
disabled. Coming from upstream none of them existed, so they are created
disabled; enable them on the device page when you need them.

## Going back

Install upstream again over the files and restart. Upstream ignores the
options this fork added. The entities this fork added stay in the registry
as unavailable until you delete them.

Not verified: whether upstream 0.1.0 reads a config entry that this fork
has written to in every case. This fork keeps the address books of the last
connection in the entry (`panel_cache`), a key upstream does not know. The
backup of step 1 is the safe way back.

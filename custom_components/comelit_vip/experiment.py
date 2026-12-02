"""Timing experiments: live views placed one after another, each set up a little differently, and measured.

A variant is a set of switches. Those of the call itself are in
``viper.call.EXPERIMENT_DEFAULTS``; ``sound``, ``fps``, ``bitrate`` and
``key_seconds`` are what the options set otherwise. A variant is written as a
name from ``PRESETS``, as ``key=value,key=value``, or as both: ``voice_first,video_delay_ms=1000``.

A run never opens a door and never says anything: what would be spoken is
dropped, and only silence goes to the entrance unless a variant asks for the
low noise and the run allows it.
"""

from __future__ import annotations

import asyncio
import json
import math
import statistics
from datetime import UTC, datetime, time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .viper.call import BACKCHANNELS, EXPERIMENT_DEFAULTS, FILLS, ORDERS
from .viper.session import ViperError

if TYPE_CHECKING:
    from .hub import ComelitVipHub

MAX_CALLS = 20
MAX_SECONDS = 45
DEFAULT_SECONDS = 12
DEFAULT_GAP = 5.0
PAUSE_WAIT = 300.0  # how long the pause after a call may take before the run gives up
VERSION = json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8"))["version"]
EVENT_DONE = f"{DOMAIN}_experiment_done"
KEPT_RUNS = 10

PRESETS: dict[str, dict] = {
    "baseline": {},
    "no_sound": {"sound": False},
    "voice_first": {"order": "voice_first"},
    "video_first": {"order": "video_first"},
    "voice_only": {"order": "voice_only"},
    # A call of our own set up as an answered ring is: our own answer, the channels after it, no asking again.
    "ring_like": {"send_answer": True, "udpm_late": True, "nudges": False},
    "send_answer": {"send_answer": True},
    "udpm_late": {"udpm_late": True},
    "no_nudges": {"nudges": False},
    "backchannel_late": {"backchannel": "after_first_audio"},
    "backchannel_off": {"backchannel": "off"},
    "noise": {"fill": "noise"},
    "panel_capabilities": {"capabilities": "000350033b000000"},
    "low_rate": {"fps": 8, "bitrate": 256},
    "key_frames": {"key_seconds": 2},
    # 0.3.7, from the vendor engine. Bit 1 of the first capability byte, which the app's 0x49 does not have.
    "capab_bit1": {"capabilities": "00034b0027000000"},
    "answer_offer": {"answer_offer": True},
    "send_offer": {"send_offer": True},
    "payload_1300": {"max_payload": 1300},
    "talk_200": {"talk_buffer_ms": 200},
    "talk_200_prebuffer": {"talk_buffer_ms": 200, "talk_prebuffer_ms": 40},
}
_BOOLS = (
    "send_answer",
    "udpm_late",
    "nudges",
    "mute",
    "sound",
    "answer_offer",
    "send_offer",
    "tts_8k",
    "follow_panel_voice",
    "building_no_actuators",
)
_CHOICES = {"order": ORDERS, "backchannel": BACKCHANNELS, "fill": FILLS, "stt_resample": ("repeat", "filtered")}
_NUMBERS = {
    "video_delay_ms": (0, 5000),
    "fps": (1, 30),  # the vendor engine takes 1 to 30
    "bitrate": (0, 4000),
    "key_seconds": (0, 60),
    "max_payload": (500, 0xFFFF),
    "talk_buffer_ms": (100, 2000),
    "talk_prebuffer_ms": (0, 200),
    "stt_noise": (0, 4),  # the scales of Home Assistant's voice pipeline
    "stt_gain": (0, 31),
}
# Switches of the options only, for the sound outside the call itself: how the visitor's sound is brought
# to 16 kHz for speech-to-text (repeat: every sample twice, as 0.3.6), and speech asked for at 8 kHz.
# 0.3.9: noise suppression and automatic gain on that sound, and no actuator command when the options
# say Building mode (the 6741W manual: only Kit mode controls actuators).
HUB_ONLY = ("stt_resample", "tts_8k", "stt_noise", "stt_gain", "building_no_actuators")
# What the options set for every call; a variant of a run may set them for its calls.
RUN_ONLY = ("sound", "fps", "bitrate", "key_seconds", "label")


def parse_variant(spec: Any, *, option: bool = False) -> dict:
    """Return the switches a variant names. Raises ValueError, in words, for anything it does not know.

    ``option``: the variant is the one of the options, for every call of our
    own; what the options set elsewhere may not be in it.
    """
    given: dict[str, Any] = {}
    if isinstance(spec, dict):
        given = dict(spec)
        spec = given.pop("preset", "")
    label = str(spec or "").strip()
    for part in filter(None, (part.strip() for part in label.split(","))):
        key, found, value = part.partition("=")
        if found:
            given.setdefault(key.strip(), value.strip())
        elif part in PRESETS:
            given = {**PRESETS[part], **given}
        else:
            raise ValueError(f"no variant is called {part!r}; there are {', '.join(PRESETS)}")
    variant: dict[str, Any] = {}
    for key, value in given.items():
        if key in _BOOLS:
            if str(value).lower() not in ("true", "false", "on", "off", "1", "0", "yes", "no"):
                raise ValueError(f"{key} is on or off, not {value!r}")
            variant[key] = str(value).lower() in ("true", "on", "1", "yes")
        elif key in _CHOICES:
            if value not in _CHOICES[key]:
                raise ValueError(f"{key} is one of {', '.join(_CHOICES[key])}, not {value!r}")
            variant[key] = value
        elif key in _NUMBERS:
            low, high = _NUMBERS[key]
            try:
                number = int(value)
            except (TypeError, ValueError) as err:
                raise ValueError(f"{key} is a number, not {value!r}") from err
            if not low <= number <= high:
                raise ValueError(f"{key} is between {low} and {high}, not {number}")
            variant[key] = number
        elif key == "capabilities":
            try:
                raw = bytes.fromhex(str(value))
            except ValueError as err:
                raise ValueError("capabilities are eight bytes in hex") from err
            if raw and (len(raw) != 8 or raw[:2] != b"\x00\x03"):
                raise ValueError("capabilities are eight bytes in hex and start with 0003")
            variant[key] = raw.hex()
        elif key == "label":
            variant[key] = str(value)[:40]
        else:
            known = ", ".join((*EXPERIMENT_DEFAULTS, *RUN_ONLY, *HUB_ONLY))
            raise ValueError(f"a variant has no switch {key!r}; there are {known}")
    if not option and (extra := [key for key in variant if key in HUB_ONLY]):
        raise ValueError(f"{', '.join(extra)} cannot be set for one call; the options set them")
    if option and (extra := [key for key in variant if key in RUN_ONLY]):
        raise ValueError(f"{', '.join(extra)} cannot be set here; the options and a timing experiment set them")
    if variant.get("order") == "voice_only" and variant.get("sound") is False:
        raise ValueError("voice_only without sound is a call that asks for nothing")
    if not option:
        variant.setdefault("label", label or ",".join(f"{key}={value}" for key, value in variant.items()) or "baseline")
    return variant


def _spread(values: list) -> dict | None:
    known = sorted(value for value in values if value is not None)
    if not known:
        return None
    return {"median": round(statistics.median(known)), "p90": known[math.ceil(0.9 * len(known)) - 1], "n": len(known)}


def _figures(calls: list[dict]) -> dict:
    def of(key: str) -> list:
        return [call.get(key) for call in calls]

    return {
        "calls": len(calls),
        "failed": sum(1 for call in calls if call.get("error")),
        "answer_ms": _spread(of("answer_ms")),
        "first_video_packet_ms": _spread(of("first_video_packet_ms")),
        "first_video_ms": _spread(of("first_video_ms")),
        "first_audio_ms": _spread(of("first_audio_ms")),
        # From our voice status to the panel's first sound: the panel's own share.
        "audio_after_voice_status_ms": _spread(
            [
                call["first_audio_ms"] - call["voice_status_ms"]
                if call.get("first_audio_ms") is not None and call.get("voice_status_ms") is not None
                else None
                for call in calls
            ]
        ),
        "audio_after_video_ms": _spread(
            [
                call["first_audio_ms"] - call["first_video_packet_ms"]
                if call.get("first_audio_ms") is not None and call.get("first_video_packet_ms") is not None
                else None
                for call in calls
            ]
        ),
        "leading_quiet_ms": _spread(
            [((call.get("debug") or {}).get("audio_start") or {}).get("leading_quiet_ms") for call in calls]
        ),
        "video_fps": _spread([(call.get("video") or {}).get("fps") for call in calls]),
        "video_kbps": _spread([(call.get("video") or {}).get("kbps") for call in calls]),
    }


def summarise(calls: list[dict]) -> dict:
    """Return the median and the 90th percentile of what was measured: per variant, and with and without sound."""
    labels = list(dict.fromkeys(call.get("variant") for call in calls))
    done = [call for call in calls if not call.get("error")]
    return {
        "variants": {label: _figures([call for call in calls if call.get("variant") == label]) for label in labels},
        "with_sound": _figures([call for call in done if call.get("sound")]),
        "without_sound": _figures([call for call in done if not call.get("sound")]),
    }


def in_window(now: time, not_before: time | None, not_after: time | None) -> bool:
    """Return whether ``now`` is inside the hours a run is allowed in. A window may go over midnight."""
    if not_before is None or not_after is None:
        return (not_before is None or now >= not_before) and (not_after is None or now <= not_after)
    if not_before <= not_after:
        return not_before <= now <= not_after
    return now >= not_before or now <= not_after


def _write(path: Path, result: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1, default=str, ensure_ascii=False), encoding="utf-8")


def list_runs(folder: Path) -> list[dict]:
    """Return the last runs on disk, newest first: when, how they ended, their summary. Blocking."""
    runs = []
    for path in sorted(folder.glob("*.json"), reverse=True)[:KEPT_RUNS] if folder.is_dir() else []:
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            continue
        runs.append(
            {
                "file": str(path),
                **{key: result.get(key) for key in ("run_id", "started", "ended", "stopped", "request", "summary")},
            }
        )
    return runs


class _StopError(Exception):
    """The run ends here; the message says why."""


class ExperimentRun:
    """One run: ``calls`` live views per variant, in turns, so that what drifts over the run meets every variant."""

    def __init__(
        self,
        hub: ComelitVipHub,
        variants: list[dict],
        *,
        calls: int = 1,
        seconds: float = DEFAULT_SECONDS,
        gap: float = DEFAULT_GAP,
        not_before: time | None = None,
        not_after: time | None = None,
    ) -> None:
        if not variants:
            raise ValueError("name at least one variant")
        if len(variants) * calls > MAX_CALLS:
            raise ValueError(
                f"{len(variants)} variants times {calls} calls is more than the {MAX_CALLS} calls a run may place"
            )
        if not 1 <= seconds <= MAX_SECONDS:
            raise ValueError(f"a call of a run lasts between 1 and {MAX_SECONDS} s")
        self.hub = hub
        self.variants = variants
        self.calls = calls
        self.seconds = seconds
        self.gap = gap
        self.window = (not_before, not_after)
        self.started = datetime.now(UTC)
        self.run_id = f"{self.started:%Y%m%d-%H%M%S}"
        self.path = hub.experiment_folder / f"{self.run_id}.json"
        self.stop = ""  # set to end the run before its next call
        self.results: list[dict] = []
        self._timelines: list[Any] = []

    def refusal(self) -> str | None:
        """Return why no call of the run may be placed now, for a reason that ends the run; None if one may."""
        hub = self.hub
        if self.stop:
            return self.stop
        if hub.session.calls_active or hub.call_state != "idle":
            return "a ring or a call is in progress"
        if hub.relay is None:
            return "the video relay is not running"
        if hub.relay.guard.tripped(asyncio.get_running_loop().time()):
            return f"the bus guard is tripped ({hub.relay.guard.last_trip})"
        if not in_window(dt_util.now().time(), *self.window):
            return "it is outside the hours the run is allowed in"
        return None

    async def _wait_for_slot(self) -> None:
        """Wait until the pause after the last call is over and the bus guard has room for one more call."""
        hub, loop = self.hub, asyncio.get_running_loop()
        guard = hub.relay.guard
        deadline = loop.time() + PAUSE_WAIT
        gap = self.gap if self.results else 0.0
        while True:
            if (refusal := self.refusal()) is not None:
                raise _StopError(refusal)
            now = loop.time()
            if now >= hub._cooldown_until + gap and guard.remaining(now) >= min(self.seconds, guard.budget):
                return
            if now > deadline:
                raise _StopError(f"the pause after a call did not end within {PAUSE_WAIT:.0f} s")
            await asyncio.sleep(0.2)

    async def _one_call(self, variant: dict, number: int) -> None:
        hub, loop = self.hub, asyncio.get_running_loop()
        guard = hub.relay.guard
        trips, busy, counted, last = guard.trips, hub.busy_retries, guard.calls, hub.live_log[-1] if hub.live_log else None
        record: dict[str, Any] = {"variant": variant["label"], "call": number, "switches": variant}
        self.results.append(record)
        # Nothing of a run is heard at the entrance: what a card or an automation would say meanwhile is dropped.
        hub._experiment_once = {**variant, "mute": True}
        timeline = hub._timeline
        started = loop.time()
        try:
            await hub.async_live_view_on("the timing experiment")
        except ViperError as err:
            record["error"] = str(err)
        finally:
            hub._experiment_once = None
        call = hub.last_call
        self._timelines.append(hub._timeline if hub._timeline is not timeline else None)
        if "error" not in record and call is not None:
            try:
                await asyncio.wait_for(call.done.wait(), self.seconds)
            except TimeoutError:
                pass
            finally:
                await hub.async_live_view_off()
            if guard.calls == counted:
                # A call that is hung up is not counted by the relay; a run counts its own, so that it keeps to the budget.
                guard.record(started, loop.time(), good=bool(call.frames or call.audio_frames))
        entry = hub.live_log[-1] if hub.live_log else None
        if entry is not None and entry is not last:
            record.update(entry)
        if "error" in record:
            raise _StopError(f"a call was refused: {record['error']}")
        if guard.trips > trips:
            raise _StopError(f"the bus guard tripped ({guard.last_trip})")
        if hub.busy_retries > busy:
            raise _StopError("the panel refused a call as busy")
        if record.get("ended_by") == "a call came in":
            raise _StopError("a ring came in")
        if self.stop:
            # Asked to stop during this call: that it was cut short is no finding about the panel.
            raise _StopError(self.stop)
        if not record.get("video_frames") and not record.get("audio_frames"):
            raise _StopError("a call brought no picture and no sound")

    async def run(self) -> dict:
        """Place the calls, write the result file, fire the event. Returns the result."""
        hub = self.hub
        stopped: str | None = None
        try:
            for number in range(self.calls):
                for variant in self.variants:
                    await self._wait_for_slot()
                    await self._one_call(variant, number + 1)
        except _StopError as stop:
            stopped = str(stop)
        finally:
            # Also when Home Assistant stops in the middle of a run: the call is hung up.
            # ponytail: a run that is cancelled writes no file; write one per call if that is ever missed.
            hub.experiment_run = None
            if hub._live is not None:
                await hub.async_live_view_off()
        for record, timeline in zip(self.results, self._timelines, strict=False):
            record["timeline"] = timeline.report() if timeline is not None else None
        result = {
            "run_id": self.run_id,
            "version": VERSION,
            "started": self.started.isoformat(timespec="seconds"),
            "ended": datetime.now(UTC).isoformat(timespec="seconds"),
            "stopped": stopped,
            "request": {
                "variants": self.variants,
                "calls_per_variant": self.calls,
                "seconds": self.seconds,
                "gap": self.gap,
                "not_before": str(self.window[0]) if self.window[0] else None,
                "not_after": str(self.window[1]) if self.window[1] else None,
            },
            "summary": summarise(self.results),
            "calls": self.results,
        }
        await hub.hass.async_add_executor_job(_write, self.path, result)
        brief = {key: value for key, value in result.items() if key != "calls"}
        hub.capture.note("experiment", file=str(self.path), **brief)
        hub.last_experiment = {"file": str(self.path), "calls_placed": len(self.results), **brief}
        hub._notify("experiment", {})
        hub.hass.bus.async_fire(
            EVENT_DONE,
            {
                "entry_id": hub.entry_id,
                "run_id": self.run_id,
                "file": str(self.path),
                "stopped": stopped,
                "calls_placed": len(self.results),
                "summary": result["summary"],
            },
        )
        return result

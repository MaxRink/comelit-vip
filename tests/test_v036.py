"""0.3.6: experiment switches for the start of the sound, a timing experiment, and what there is to look at afterwards."""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import json
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
import voluptuous as vol
from fake_panel import until
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from options_form import grouped, shown
from pytest_homeassistant_custom_component.common import async_capture_events
from test_live_sound import SPEECH, _spoken, _switch
from test_live_transcript import _on as _transcript_on
from test_live_transcript import engine, heard  # noqa: F401
from test_live_view import UNIQUE_ID, _setup, off, on, panel  # noqa: F401
from test_relay import FakeWriter

from custom_components.comelit_vip.capture import TIMELINE_FRAMES, TIMELINE_MEDIA_FIRST, Capture, WireTimeline
from custom_components.comelit_vip.config_flow import SECTIONS, ComelitVipOptionsFlow
from custom_components.comelit_vip.const import CONF_EXPERIMENT, CONF_LIVE_VIEW, CONF_RTSP_PORT, DOMAIN
from custom_components.comelit_vip.diagnostics import async_get_config_entry_diagnostics
from custom_components.comelit_vip.experiment import EVENT_DONE, MAX_CALLS, PRESETS, in_window, parse_variant, summarise
from custom_components.comelit_vip.viper.call import EXPERIMENT_DEFAULTS, TALK_NOISE, TALK_SILENCE, alaw_dbfs
from custom_components.comelit_vip.viper.rtp import RtpPacket, parse_rtp_packet
from custom_components.comelit_vip.viper.rtsp import _Client

KEY = b"\x65picture"
QUIET = b"\xd5" * 160
LOUD = b"\x2a" * 160
BASE = Path(__file__).parent.parent / "custom_components" / "comelit_vip"
TOOL = Path(__file__).parent.parent / "tools" / "capture_summary.py"
# What 0.3.5 puts on the wire for a live view with sound, in the order the panel sees it.
WIRE_0_3_5 = [
    "invite",
    "open UDPM",
    "capabilities 0003490027000000",
    "open RTPC",
    "open RTPC",
    "audio",
    "voice 1",
    "audio",
    "video",
]


def _wire(panel, *, talk: bool = False) -> list[str]:  # noqa: F811
    """Return the steps of the last call the client placed, as the panel saw them."""
    steps = panel.wire[len(panel.wire) - 1 - panel.wire[::-1].index("invite") :]
    return [step for step in steps if talk or step != "talk"]


def _variant(hub, spec) -> None:
    hub.experiment = parse_variant(spec, option=True)


@contextlib.asynccontextmanager
async def _media(panel):  # noqa: F811
    """Send picture and sound whenever a call is up, as an entrance does."""

    async def _send() -> None:
        number = 0
        while True:
            number += 1
            with contextlib.suppress(RuntimeError):
                await panel.push_video(KEY, sequence=number, timestamp=number * 3000, payload_type=99)
                await panel.push_audio(LOUD, sequence=number, timestamp=number * 160)
            await asyncio.sleep(0.01)

    task = asyncio.create_task(_send())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _read(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _captured(folder: Path) -> tuple[set[str], str]:
    """Return the kinds of record in a capture, and what the summary tool prints of it."""
    kinds: set[str] = set()
    for path in folder.glob("*/*.jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as file:
            kinds |= {json.loads(line)["k"] for line in file}
    run = subprocess.run([sys.executable, str(TOOL), str(folder)], capture_output=True, text=True, check=True)
    return kinds, run.stdout


async def _run(hass, variants, **data) -> dict:
    return await hass.services.async_call(
        DOMAIN,
        "run_timing_experiment",
        {"variants": variants, "wait": True, "gap": 0, "seconds": 1, **data},
        blocking=True,
        return_response=True,
    )


# ------------------------------------------------------------------ the switches, on the wire
async def test_without_a_switch_the_wire_is_that_of_0_3_5(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    assert hub.experiment == {}

    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)

    assert _wire(panel) == WIRE_0_3_5
    assert _wire(panel, talk=True)[-1] == "talk"  # our silence starts once the voice is open
    assert hub.last_call.x == EXPERIMENT_DEFAULTS
    await _switch(hass, "off")
    assert hub.live_log[-1]["debug"]["experiment"] == {} and hub.live_log[-1]["variant"] is None


async def test_voice_first_sends_the_video_request_later(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "voice_first,video_delay_ms=150")

    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    assert _wire(panel) == WIRE_0_3_5[:-1]  # no video request yet
    hub.last_call.request_key_frame()  # a viewer that joins must not bring the request forward
    await until(lambda: "video" in _wire(panel))

    call = hub.last_call
    assert _wire(panel) == WIRE_0_3_5
    assert call.video_asked_at - call.voice_status_at >= 0.14 and call.video_requests == 1
    await _switch(hass, "off")
    assert hub.live_log[-1]["debug"]["experiment"] == {"order": "voice_first", "video_delay_ms": 150}


async def test_video_first_opens_the_voice_after_the_first_video_packet(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "video_first")

    await _switch(hass, "on")
    await until(lambda: "video" in _wire(panel))
    await asyncio.sleep(0.05)
    assert _wire(panel) == [*WIRE_0_3_5[:6], "video"] and not panel.voice_on

    await panel.push_video(KEY, payload_type=99)
    await until(lambda: panel.voice_on and panel.talk_frames)

    assert _wire(panel) == [*WIRE_0_3_5[:6], "video", "audio", "voice 1", "audio"]
    assert hub.last_call.voice and hub.relay._sound_open()
    await _switch(hass, "off")


async def test_video_first_opens_the_voice_anyway_if_no_video_comes(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.call.VIDEO_FIRST_WAIT", 0.05)
    _variant(on.runtime_data, "video_first")

    await _switch(hass, "on")
    await until(lambda: panel.voice_on)

    await _switch(hass, "off")


async def test_voice_only_asks_for_no_video_at_all(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "voice_only")

    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    call = hub.last_call
    call.request_key_frame()
    await call._request_video()
    await panel.push_audio(LOUD)
    await until(lambda: call.audio_frames == 1)

    assert _wire(panel) == WIRE_0_3_5[:-1] and call.video_requests == 0 and call.video_asked_at is None
    assert call.media_start_timeout == 10.0  # the sound of a 6741W took 4.4 s from its request
    await _switch(hass, "off")
    entry = hub.live_log[-1]
    assert entry["video_request_ms"] is None and entry["first_audio_ms"] is not None


async def test_ring_like_sets_the_call_up_as_an_answered_ring_is(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.call.AUDIO_NUDGES", ((0.05, False), (0.05, True)))
    hub = on.runtime_data
    _variant(hub, "ring_like")

    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    await asyncio.sleep(0.2)

    assert _wire(panel) == [
        "invite",
        "capabilities 0003490027000000",
        "answer",  # our own 0x000C, after the panel's
        "open UDPM",  # with the media channels, not before the capabilities
        "open RTPC",
        "open RTPC",
        "audio",
        "voice 1",
        "audio",
        "video",
    ]  # and nothing after it: a ring never asks for the sound again
    assert hub.last_call.audio_nudges == 0
    await _switch(hass, "off")


async def test_each_difference_to_a_ring_is_a_switch_of_its_own(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.call.AUDIO_NUDGES", ((0.05, False), (0.05, True)))
    hub = on.runtime_data
    for spec, wanted in (
        ("send_answer", [*WIRE_0_3_5[:3], "answer", *WIRE_0_3_5[3:]]),
        ("udpm_late", ["invite", WIRE_0_3_5[2], "open UDPM", *WIRE_0_3_5[3:]]),
        ("panel_capabilities", [*WIRE_0_3_5[:2], "capabilities 000350033b000000", *WIRE_0_3_5[3:]]),
        ("no_nudges", WIRE_0_3_5),
        ("", WIRE_0_3_5),
    ):
        _variant(hub, spec)
        await _switch(hass, "on")
        await until(lambda: panel.talk_frames)
        await asyncio.sleep(0.2)

        # Without no_nudges the sound is asked for again while none comes: the request, then the voice status with it.
        assert _wire(panel) == (wanted if spec == "no_nudges" else [*wanted, "audio", "voice 1", "audio"]), spec
        assert hub.last_call.audio_nudges == (0 if spec == "no_nudges" else 2), spec
        await _switch(hass, "off")
        await until(lambda: hub._live is None and hub.relay.serving is None)
        panel.talk_frames.clear()


async def test_our_sound_can_wait_for_the_panels_or_stay_away(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "backchannel_late")
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    await asyncio.sleep(0.1)
    assert panel.talk_frames == [] and hub.last_call.first_talk_at is None

    await panel.push_audio(LOUD)
    await until(lambda: panel.talk_frames)

    assert hub.last_call.first_talk_at >= hub.last_call.first_audio_at
    await _switch(hass, "off")
    entry = hub.live_log[-1]
    assert entry["first_backchannel_ms"] >= entry["first_audio_ms"] and entry["panel_audio_request_ms"] is not None

    panel.talk_frames.clear()
    _variant(hub, "backchannel_off")
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    await panel.push_audio(LOUD)
    await asyncio.sleep(0.1)
    assert panel.talk_frames == [] and hub.live_log[-1]["first_backchannel_ms"] is not None
    await _switch(hass, "off")
    assert hub.live_log[-1]["first_backchannel_ms"] is None and hub.live_log[-1]["talk_back_frames_sent"] == 0


async def test_the_low_noise_is_short_and_very_quiet(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.call.NOISE_FRAMES", 3)
    _variant(on.runtime_data, "noise")

    await _switch(hass, "on")
    await until(lambda: len(panel.talk_frames) >= 6)

    sent = [parse_rtp_packet(frame).payload for frame in panel.talk_frames[:6]]
    assert all(set(frame) <= {0xD5, 0x55, 0xD4, 0x54} and frame != TALK_SILENCE for frame in sent[:3])
    assert sent[3:] == [TALK_SILENCE] * 3
    assert alaw_dbfs(TALK_NOISE) < -60 and alaw_dbfs(TALK_SILENCE) == -72.2 and alaw_dbfs(LOUD) > -1
    await _switch(hass, "off")


async def test_muted_nothing_but_the_fill_goes_to_the_entrance(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    hub.experiment = {"mute": True}
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)

    hub.last_call.talk(SPEECH)
    hub.last_call.say(SPEECH)
    await until(lambda: len(panel.talk_frames) >= 5)

    assert _spoken(panel) == b"" and hub.last_call.speech_left == 0
    await _switch(hass, "off")


def test_variants_are_names_pairs_or_both():
    assert parse_variant("baseline") == {"label": "baseline"}
    assert parse_variant("voice_first,video_delay_ms=300") == {
        "order": "voice_first",
        "video_delay_ms": 300,
        "label": "voice_first,video_delay_ms=300",
    }
    assert parse_variant({"preset": "ring_like", "nudges": True, "label": "x"}) == {
        "send_answer": True,
        "udpm_late": True,
        "nudges": True,
        "label": "x",
    }
    assert parse_variant({"sound": "off", "fps": "8"}) == {"sound": False, "fps": 8, "label": "sound=False,fps=8"}
    assert parse_variant("", option=True) == {} and parse_variant("no_nudges", option=True) == {"nudges": False}
    assert parse_variant("capabilities=000350033B000000")["capabilities"] == "000350033b000000"
    for name in PRESETS:
        variant = parse_variant(name)
        assert variant.pop("label") == name
        assert all(key in EXPERIMENT_DEFAULTS or key in ("sound", "fps", "bitrate", "key_seconds") for key in variant)
    for bad in (
        "nonsense",
        "order=sideways",
        "nudges=maybe",
        "fps=fast",
        "fps=99",
        "capabilities=0011",
        "capabilities=zz",
        "volume=11",
        "voice_only,sound=off",
    ):
        with pytest.raises(ValueError):
            parse_variant(bad)
    for hub_level in ("no_sound", "low_rate", "label=x"):
        with pytest.raises(ValueError, match="cannot be set here"):
            parse_variant(hub_level, option=True)


async def test_the_option_sets_the_switches_and_a_bad_one_changes_nothing(hass, panel, caplog):  # noqa: F811
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True, CONF_EXPERIMENT: "voice_first,video_delay_ms=20"})
    hub = entry.runtime_data
    assert hub.experiment == {"order": "voice_first", "video_delay_ms": 20}

    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_EXPERIMENT: "no_sound"})
    await hass.async_block_till_done()

    assert entry.runtime_data.experiment == {} and "experiment switches of the options are ignored" in caplog.text
    await hass.config_entries.async_unload(entry.entry_id)


# ------------------------------------------------------------------ the timing experiment
async def test_a_run_places_its_calls_measures_them_and_writes_a_file(hass, on, panel, tmp_path):  # noqa: F811
    hub = on.runtime_data
    hub.experiment_folder = tmp_path / "experiments"
    hub.capture.folder, hub.capture.min_free = tmp_path / "capture", 0
    await hub.async_set_capture(True)
    done = async_capture_events(hass, EVENT_DONE)

    async def _talk_into_it() -> None:
        await until(lambda: panel.voice_on)
        hub.last_call.talk(SPEECH)  # a card's microphone, meanwhile

    async with _media(panel):
        talker = asyncio.create_task(_talk_into_it())
        result = await _run(hass, ["baseline", "no_sound", {"preset": "voice_first", "video_delay_ms": 50, "label": "vf"}])
        await talker

    assert result["stopped"] is None and [call["variant"] for call in result["calls"]] == ["baseline", "no_sound", "vf"]
    assert [call["sound"] for call in result["calls"]] == [True, False, True] and panel.calls == 3
    first = result["calls"][0]
    assert first["started_by"] == "the timing experiment" and first["accepted"] and first["video_frames"] > 0
    assert first["first_audio_ms"] is not None and first["debug"]["audio_start"]["first_frame_dbfs"] > -1
    assert 0.5 < first["seconds"] < 3 and first["switches"]["label"] == "baseline"
    sent = [frame["what"] for frame in first["timeline"]["frames"] if frame["ch"] == "ctpp" and frame["dir"] == "tx"]
    assert sent[0] == "invite" and "voice status" in sent and sent[-1].startswith("release")
    assert result["calls"][1]["first_audio_ms"] is None and result["calls"][2]["debug"]["experiment"]["order"] == "voice_first"
    summary = result["summary"]
    assert (
        summary["variants"]["baseline"]["first_audio_ms"]["n"] == 1
        and summary["variants"]["no_sound"]["first_audio_ms"] is None
    )
    assert summary["with_sound"]["calls"] == 2 and summary["without_sound"]["calls"] == 1
    assert (
        summary["with_sound"]["first_video_ms"]["n"] == 2
        and summary["variants"]["vf"]["audio_after_voice_status_ms"]["median"] >= 0
    )
    # Nothing to hear at the entrance, and no door.
    assert _spoken(panel) == b"" and panel.opened == [] and panel.opened_in_call == [] and panel.fired == []
    # The calls count for the bus guard, though they were hung up.
    assert hub.relay.guard.calls == 3 and hub.relay.guard.used(asyncio.get_running_loop().time()) > 2
    # The file, the event, the diagnostics, the capture.
    on_disk = _read(done[0].data["file"])
    assert on_disk["run_id"] == result["run_id"] and len(on_disk["calls"]) == 3 and on_disk["request"]["seconds"] == 1
    assert done[0].data["calls_placed"] == 3 and done[0].data["stopped"] is None and "summary" in done[0].data
    report = (await async_get_config_entry_diagnostics(hass, on))["experiments"]
    assert report["running"] is None and report["last_runs"][0]["run_id"] == result["run_id"]
    assert "calls" not in report["last_runs"][0] and report["last_runs"][0]["summary"] == on_disk["summary"]
    await hub._capture_flush()
    kinds, out = _captured(tmp_path / "capture")
    assert {"experiment", "call", "timeline"} <= kinds
    assert f"timing experiment {result['run_id']}" in out and "baseline: 1 call(s), 0 failed" in out
    assert "wire timelines:" in out and "variant vf" in out
    await hub.async_set_capture(False)


async def test_a_run_has_hard_limits(hass, on, panel):  # noqa: F811
    assert MAX_CALLS == 20
    with pytest.raises(vol.Invalid):
        await _run(hass, ["baseline"] * 21)
    with pytest.raises(HomeAssistantError, match="more than the 20 calls"):
        await _run(hass, ["baseline", "no_sound", "voice_only"], calls_per_variant=7)
    with pytest.raises(vol.Invalid):
        await _run(hass, ["baseline"], seconds=46)
    with pytest.raises(ServiceValidationError, match="allow_noise"):
        await _run(hass, ["noise"])
    with pytest.raises(ServiceValidationError, match="no variant is called"):
        await _run(hass, ["quick"])
    now = dt_util.now()
    with pytest.raises(HomeAssistantError, match="outside the hours"):
        await _run(
            hass, ["baseline"], not_before=(now + timedelta(hours=2)).time(), not_after=(now + timedelta(hours=3)).time()
        )

    assert panel.calls == 0 and on.runtime_data.experiment_run is None


def test_the_hours_of_a_run_may_go_over_midnight():
    at = dt_util.parse_time
    assert in_window(at("03:00"), None, None) and in_window(at("03:00"), at("01:00"), at("05:00"))
    assert not in_window(at("06:00"), at("01:00"), at("05:00")) and not in_window(at("00:30"), at("01:00"), None)
    assert in_window(at("23:30"), at("23:00"), at("05:00")) and in_window(at("04:00"), at("23:00"), at("05:00"))
    assert not in_window(at("12:00"), at("23:00"), at("05:00")) and not in_window(at("06:00"), None, at("05:00"))


async def test_no_run_while_somebody_rings_or_a_live_view_is_up(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    with pytest.raises(HomeAssistantError, match="a live view is up"):
        await _run(hass, ["baseline"])
    await _switch(hass, "off")
    await until(lambda: hub.relay.serving is None)

    await panel.ring()
    await until(lambda: hub._ring() is not None)
    with pytest.raises(HomeAssistantError, match="a call is in progress"):
        await _run(hass, ["baseline"])

    assert panel.calls == 1


async def test_no_run_with_calls_of_our_own_switched_off(hass, off, panel):  # noqa: F811
    with pytest.raises(HomeAssistantError, match="switched off"):
        await _run(hass, ["baseline"])
    assert panel.calls == 0


async def test_a_run_ends_at_the_first_refusal(hass, on, panel, tmp_path):  # noqa: F811
    hub = on.runtime_data
    hub.experiment_folder = tmp_path
    panel.refuse_call_cause = 8

    result = await _run(hass, ["baseline", "no_sound"], calls_per_variant=3)

    assert result["stopped"].startswith("a call was refused") and panel.calls == 1
    assert len(result["calls"]) == 1 and result["calls"][0]["accepted"] is False and "error" in result["calls"][0]
    assert result["summary"]["variants"]["baseline"]["failed"] == 1 and hub.experiment_run is None
    with pytest.raises(HomeAssistantError, match="bus guard"):  # tripped by the refusal: no second run on top
        await _run(hass, ["baseline"])


async def test_a_run_ends_when_a_call_brings_nothing(hass, on, panel, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.call.MEDIA_START_TIMEOUT", 0.2)
    on.runtime_data.experiment_folder = tmp_path

    result = await _run(hass, ["no_sound", "baseline"])

    # Whoever sees it first, the run or the relay's own guard, for which a call without video is a strike.
    assert result["stopped"] == "a call brought no picture and no sound" or "brought no video" in result["stopped"]
    assert panel.calls == 1 and len(result["calls"]) == 1


async def test_a_run_gives_way_to_a_ring(hass, on, panel, tmp_path):  # noqa: F811
    hub = on.runtime_data
    hub.experiment_folder = tmp_path
    async with _media(panel):
        run = asyncio.create_task(_run(hass, ["baseline", "no_sound"], seconds=20))
        await until(lambda: panel.voice_on)
        assert hub.experiment_run is not None
        await panel.ring()
        result = await run

    assert result["stopped"] == "a ring came in" and panel.calls == 1
    assert result["calls"][0]["ended_by"] == "a call came in" and result["calls"][0]["seconds"] < 5


async def test_a_run_can_be_stopped_and_a_second_one_waits(hass, on, panel, tmp_path):  # noqa: F811
    hub = on.runtime_data
    hub.experiment_folder = tmp_path
    async with _media(panel):
        run = asyncio.create_task(_run(hass, ["baseline", "no_sound"], seconds=20))
        await until(lambda: panel.voice_on)
        with pytest.raises(HomeAssistantError, match="still running"):
            await _run(hass, ["baseline"])
        stopped = await hass.services.async_call(DOMAIN, "stop_timing_experiment", {}, blocking=True, return_response=True)
        result = await run

    assert stopped == {"stopped": True, "run_id": result["run_id"]}
    assert result["stopped"] == "stopped by request" and panel.calls == 1 and panel.call_releases == [0]
    again = await hass.services.async_call(DOMAIN, "stop_timing_experiment", {}, blocking=True, return_response=True)
    assert again == {"stopped": False}


async def test_a_run_started_without_waiting_says_where_the_result_will_be(hass, on, panel, tmp_path):  # noqa: F811
    hub = on.runtime_data
    hub.experiment_folder = tmp_path
    done = async_capture_events(hass, EVENT_DONE)
    async with _media(panel):
        started = await _run(hass, ["no_sound"], wait=False)
        assert started["calls_planned"] == 1 and hub.experiment_run.run_id == started["run_id"]
        report = (await async_get_config_entry_diagnostics(hass, on))["experiments"]
        assert report["running"]["run_id"] == started["run_id"]
        await until(lambda: done, passes=1000)

    assert done[0].data["file"] == started["file"] and _read(started["file"])["stopped"] is None


async def test_unloading_during_a_run_hangs_the_call_up(hass, panel, tmp_path):  # noqa: F811
    entry = await _setup(hass, panel, **{CONF_LIVE_VIEW: True})
    entry.runtime_data.experiment_folder = tmp_path
    async with _media(panel):
        await _run(hass, ["baseline", "no_sound"], wait=False, seconds=20)
        await until(lambda: panel.voice_on)

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

    assert panel.calls == 1 and panel.call_releases == [0] and panel.voice_statuses[-1][1] == 0


def test_the_summary_tool_prints_clients_and_voice_decisions(tmp_path):
    capture = Capture(tmp_path / "capture")
    capture.active, capture.min_free = True, 0
    capture.note("rtsp", connected_at="2026-11-30T20:00:00.000+00:00", user_agent="go2rtc/1.9", describe_ms=3, play_ms=40)
    capture.note("vad", detector="microvad", decided="dropped, too little voice", voice_ms=80)
    capture.note("vad", call_id="x", sound_ms=4000, seconds=[])
    capture.note("experiment", run_id="20261130-200000", stopped="a ring came in", file="/config/x.json", summary={})
    capture.write(capture.take())

    _kinds, out = _captured(tmp_path / "capture")

    assert "RTSP clients: 1" in out and "go2rtc/1.9: describe 3 ms" in out
    assert "voice detector decisions: 1" in out and "microvad: dropped, too little voice: 1" in out
    assert "timing experiment 20261130-200000: stopped a ring came in" in out


def test_the_summary_is_median_and_ninetieth_percentile():
    calls = [
        {"variant": "a", "sound": True, "first_audio_ms": ms, "voice_status_ms": 1000, "video": {"fps": 11.0, "kbps": 700}}
        for ms in (5000, 5200, 5400, 5600, 9000)
    ]
    calls.append({"variant": "a", "error": "busy"})
    calls.append({"variant": "b", "sound": False, "first_video_ms": 3300, "video": {"fps": 15.5, "kbps": 1080}})

    summary = summarise(calls)

    assert summary["variants"]["a"]["first_audio_ms"] == {"median": 5400, "p90": 9000, "n": 5}
    assert summary["variants"]["a"]["audio_after_voice_status_ms"]["median"] == 4400
    assert summary["variants"]["a"]["calls"] == 6 and summary["variants"]["a"]["failed"] == 1
    assert summary["with_sound"]["video_fps"]["median"] == 11 and summary["without_sound"]["video_kbps"]["median"] == 1080
    assert summary["variants"]["b"]["first_audio_ms"] is None


# ------------------------------------------------------------------ what there is to look at
async def test_the_timeline_of_a_call_is_in_the_diagnostics(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    for number in range(1, 7):
        await panel.push_video(KEY, sequence=number, timestamp=number * 3000, payload_type=99)
    await until(lambda: hub.last_call.frames == 6)
    await _switch(hass, "off")
    await until(lambda: panel.call_releases == [0])

    timeline = (await async_get_config_entry_diagnostics(hass, on))["history"]["wire_timelines"][-1]

    assert timeline["kind"] == "live_view" and timeline["note"].startswith("started by") and timeline["frames_not_kept"] == 0
    frames = timeline["frames"]
    assert [frame["ms"] for frame in frames] == sorted(frame["ms"] for frame in frames)
    sent = [frame for frame in frames if frame["ch"] == "ctpp" and frame["dir"] == "tx" and frame["op"]]
    assert [frame["what"].split(",")[0] for frame in sent[:5]] == [
        "invite",
        "capabilities",
        "media request",
        "voice status",
        "media request",
    ]
    assert sent[2]["what"].startswith("media request, audio, transport 0x02, handle 0x") and sent[0]["op"] == "0x0001"
    assert sent[-1]["what"] == "release, cause 0 (normal)" and sent[-1]["flags"] == "0x60"
    assert any(frame["ch"] == "mgmt" and frame["what"].startswith("open RTPC 0x") for frame in frames)
    received = [frame for frame in frames if frame["ch"] == "ctpp" and frame["dir"] == "rx" and frame["op"] == "0x0011"]
    assert received and "audio" in received[0]["what"]  # the panel asks for our sound
    # Media is figures: the first packets one by one, the rest counted. No content anywhere.
    video = next(stream for stream in timeline["media_streams"] if stream["dir"] == "rx" and stream["pt"] == 99)
    assert video["packets"] == 6 and video["first_ms"] <= video["last_ms"]
    kept = [frame for frame in frames if frame["ch"] == "media" and frame["dir"] == "rx" and frame["pt"] == 99]
    assert len(kept) == TIMELINE_MEDIA_FIRST and set(kept[0]) == {"ms", "dir", "h", "ch", "pt", "len", "seq", "ts"}
    assert any(stream["dir"] == "tx" and stream["pt"] == 8 for stream in timeline["media_streams"])  # our silence
    assert KEY.hex() not in json.dumps(timeline)


async def test_a_ring_has_a_timeline_too_and_the_tap_is_off_when_nothing_wants_it(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.hub.TIMELINE_TAIL", 0.05)
    hub = on.runtime_data
    assert hub.session.tap is None

    connection = await panel.ring()
    await until(lambda: panel.capabilities_received)
    timeline = hub.timelines[-1]
    assert timeline.kind == "ring" and hub.session.tap is not None
    assert next(frame["what"] for frame in timeline.frames if frame["dir"] == "rx" and frame["ch"] == "ctpp") == "invite"

    await panel.release(connection)
    await until(lambda: timeline.until is not None)
    await asyncio.sleep(0.06)
    await hub.session.server_info()  # the next frame after the tail closes it

    assert hub._timeline is None and hub.session.tap is None and hub.timelines[-1] is timeline


def test_a_timeline_is_capped():
    timeline = WireTimeline("live_view")
    for _ in range(TIMELINE_FRAMES + 100):
        timeline.frame("tx", 0x7474, b"\x00" * 40, False, True)  # not a CTP packet: kept as that, never raised
    for number in range(50):
        timeline.frame("rx", 0x7480, bytes((0x80, 8)) + number.to_bytes(2, "big") + b"\x00" * 168, True, False)
    timeline.frame("rx", 0x7474, b'{"message":"access","user-token":"secret"}', False, False)
    timeline.frame("rx", 0x7481, b"\x01\x02", False, False)

    report = timeline.report()

    assert len(report["frames"]) == TIMELINE_FRAMES and report["frames_not_kept"] == 100 + TIMELINE_MEDIA_FIRST + 2
    assert report["frames"][0]["what"] == "not a CTP packet"
    assert (
        report["media_streams"]
        == [{"dir": "rx", "h": "0x7480", "pt": 8, "packets": 50, "bytes": 8600, "first_ms": 0, "last_ms": 0}]
        or report["media_streams"][0]["packets"] == 50
    )
    assert "secret" not in json.dumps(report)


async def test_how_the_sound_started_is_measured(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    for number in range(1, 4):
        await panel.push_video(KEY, sequence=number, timestamp=number * 3000, payload_type=99)
        await asyncio.sleep(0.02)
    for number in range(1, 4):
        await panel.push_audio(QUIET, sequence=700 + number, timestamp=5000 + number * 160)
    await panel.push_audio(LOUD, sequence=704, timestamp=5000 + 4 * 160)
    for number in range(4, 8):
        await panel.push_video(KEY, sequence=number, timestamp=number * 3000, payload_type=99)
        await asyncio.sleep(0.02)
    await until(lambda: hub.last_call.frames == 7)
    await _switch(hass, "off")

    entry = hub.live_log[-1]
    sound = entry["debug"]["audio_start"]
    assert sound["rtp_first_sequence"] == 701 and sound["rtp_first_timestamp"] == 5160
    assert sound["first_frame_dbfs"] == -72.2 and sound["leading_quiet_frames"] == 3 and sound["leading_quiet_ms"] == 60
    assert sound["all_quiet"] is False and sound["rtp_span_ms"] == 60 and len(sound["frames"]) == 4
    assert sound["frames"][0]["ms"] == entry["first_audio_ms"] and sound["frames"][3]["dbfs"] > -1
    # The video rate before the sound and with it, and what the video requests brought.
    rate = entry["debug"]["video_rate"]
    assert rate["before_sound"]["fps"] > 0 and rate["with_sound"]["fps"] > 0 and rate["with_sound"]["kbps"] > 0
    keys = entry["debug"]["key_frames"]
    assert keys["count"] == 7 and len(keys["gaps_ms"]) == 6 and keys["after_video_request_ms"][0] >= 0
    assert entry["voice_status_ms"] <= entry["first_backchannel_ms"]
    report = (await async_get_config_entry_diagnostics(hass, on))["calls_of_our_own"]["recent"][-1]
    assert report["debug"]["audio_start"]["leading_quiet_ms"] == 60


async def test_a_call_without_sound_reports_none(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    hub.live_view_sound = False
    await _switch(hass, "on")
    await until(lambda: panel.media_requests >= 2)
    await _switch(hass, "off")

    debug = hub.live_log[-1]["debug"]
    assert debug["audio_start"] is None and debug["video_rate"] == {"before_sound": None, "with_sound": None}
    assert debug["key_frames"]["count"] == 0 and debug["key_frames"]["after_video_request_ms"] == [None]


async def test_how_soon_after_a_call_the_next_one_was_taken(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.hub.LATE_FRAME_COOLDOWN", 0.05)
    hub = on.runtime_data
    hub.call_cooldown_min = 0
    panel.teardown_frames = True
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    await _switch(hass, "off")
    await until(lambda: hub._panel_closed)
    assert hub.live_log[-1]["after_last_call"] is None and hub.live_log[-1]["accepted"] is True
    await asyncio.sleep(0.1)  # the pause after the panel's last frame

    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    await _switch(hass, "off")

    pause = hub.live_log[-1]["after_last_call"]
    assert 0 <= pause["since_panel_closed_ms"] <= pause["since_our_release_ms"]
    assert hub.live_log[-1]["accepted"] is True and hub.live_log[-1]["busy_retries"] == 0


async def test_what_the_clients_of_the_relay_did_and_when(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    reader, writer = await asyncio.open_connection("127.0.0.1", hub.relay._server.sockets[0].getsockname()[1])

    async def _ask(method: str, url: str = "rtsp://127.0.0.1/comelit", extra: str = "") -> bytes:
        writer.write(f"{method} {url} RTSP/1.0\r\nCSeq: 1\r\nUser-Agent: go2rtc/1.9\r\n{extra}\r\n".encode())
        await writer.drain()
        return await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)

    await _ask("OPTIONS")
    described = await _ask("DESCRIBE", extra="Require: www.onvif.org/ver20/backchannel\r\n")
    await reader.readexactly(int(described.split(b"Content-Length: ")[1].split(b"\r\n")[0]))
    await _ask("SETUP", "rtsp://127.0.0.1/comelit/trackID=0", "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n")
    await _ask("SETUP", "rtsp://127.0.0.1/comelit/trackID=1", "Transport: RTP/AVP/TCP;unicast;interleaved=2-3\r\n")
    await _ask("PLAY")
    await panel.push_video(KEY, payload_type=99)
    await panel.push_audio(LOUD)
    await asyncio.wait_for(reader.readexactly(4), 5)

    clients = (await async_get_config_entry_diagnostics(hass, on))["history"]["rtsp_clients"]
    client = clients["connected"][0]
    assert client["user_agent"] == "go2rtc/1.9" and client["asked_for_backchannel"] and client["local"] and client["playing"]
    steps = ["options_ms", "describe_ms", "describe_answered_ms", "setup_ms", "setup_track0_ms", "setup_track1_ms", "play_ms"]
    assert [client[step] for step in steps] == sorted(client[step] for step in steps)
    assert client["first_video_sent_ms"] >= client["play_ms"] and client["video_packets_sent"] >= 1
    await until(lambda: hub.relay.clients_report()["connected"][0]["audio_packets_sent"] == 1)

    writer.close()
    await until(lambda: hub.relay.client_log)
    gone = hub.relay.clients_report()["recent"][-1]
    assert gone["gone_ms"] >= gone["first_video_sent_ms"] and gone["first_audio_sent_ms"] is not None
    assert hub.relay.clients_report()["connected"] == []
    await _switch(hass, "off")


def test_a_client_that_only_connected_is_not_logged():
    client = _Client(FakeWriter(), "s")
    assert set(client.report()) >= {"connected_at", "local", "user_agent", "playing", "video_packets_sent"}
    assert "first_video_sent_ms" not in client.report() and len(client.times) == 1

    client.rtp_frame(RtpPacket(True, 99, 1, 3000, 1, KEY), 0)

    assert client.report()["first_video_sent_ms"] >= 0 and client.report()["video_packets_sent"] == 1


async def test_what_the_voice_detector_decided_is_kept_without_a_word(hass, on, panel, engine):  # noqa: F811
    hub = on.runtime_data
    live = _transcript_on(hub)
    live.begin("ring-1", "ring")
    for _ in range(60):
        hub._on_call_audio(LOUD)
    for _ in range(40):
        hub._on_call_audio(QUIET)
    await until(lambda: live.decisions)

    decision = live.decisions[-1]
    assert decision["decided"] == "kept" and decision["detector"] == "energy" and decision["voice_ms"] >= 1000
    assert decision["characters"] == len("Guten Tag, ein Paket für Sie.") and decision["call_id"] == "ring-1"
    seconds = live.seconds_of("ring-1")
    assert [second["second"] for second in seconds] == [1, 2] and seconds[0]["voice_ms"] == 1000 and seconds[0]["peak"] == 1.0
    assert seconds[1]["voice_ms"] == 200 and seconds[0]["level"] > 30000 and seconds[0]["in_utterance"] is True
    report = (await async_get_config_entry_diagnostics(hass, on))["history"]["live_transcript"]
    assert report["decisions"][-1] == decision and len(report["seconds"]) == 2
    assert "Paket" not in json.dumps(report)
    await live.finish()


# ------------------------------------------------------------------ the options form, in groups
def test_every_field_of_the_form_is_in_one_group_and_explained():
    grouped_keys = [key for _name, _collapsed, keys in SECTIONS for key in keys]
    assert len(grouped_keys) == len(set(grouped_keys))
    assert [name for name, collapsed, _keys in SECTIONS if not collapsed] == ["group_live_view"]
    assert all(collapsed for name, collapsed, _keys in SECTIONS if name.endswith("_advanced"))
    for file in ("strings.json", "translations/en.json", "translations/de.json"):
        sections = json.loads((BASE / file).read_text(encoding="utf-8"))["options"]["step"]["init"]["sections"]
        assert set(sections) == {name for name, _collapsed, _keys in SECTIONS}, file
        for name, _collapsed, keys in SECTIONS:
            assert sections[name]["name"] and sections[name]["description"], (file, name)
            assert set(sections[name]["data"]) == set(keys), (file, name)
            assert set(sections[name]["data_description"]) == set(keys), (file, name)
            assert all(len(text) > 15 for text in sections[name]["data_description"].values()), (file, name)
    strings, english = ((BASE / file).read_text(encoding="utf-8") for file in ("strings.json", "translations/en.json"))
    assert json.loads(strings)["options"] == json.loads(english)["options"]
    german = json.loads((BASE / "translations/de.json").read_text(encoding="utf-8"))["options"]
    assert set(german["error"]) == set(json.loads(english)["options"]["error"])
    assert "640x240" in german["step"]["init"]["sections"]["group_picture"]["data_description"]["video_size"]


async def test_the_form_is_in_groups_and_stores_flat(hass, on, panel):  # noqa: F811
    form = await hass.config_entries.options.async_init(on.entry_id)

    schema = form["data_schema"].schema
    assert [str(key) for key in schema] == [name for name, _collapsed, _keys in SECTIONS]
    assert {str(key): group.options["collapsed"] for key, group in schema.items()}["group_live_view"] is False
    fields = ComelitVipOptionsFlow._fields(hass.config_entries.options._progress[form["flow_id"]], on.options)
    assert {str(key) for key in fields} == {key for _name, _collapsed, keys in SECTIONS for key in keys}

    values = {**shown(form), CONF_EXPERIMENT: "sideways", CONF_RTSP_PORT: 18996}
    result = await hass.config_entries.options.async_configure(form["flow_id"], grouped(values))
    assert result["errors"] == {"base": "bad_experiment"}
    # The form comes back with what was typed, in its groups.
    assert shown(result)[CONF_EXPERIMENT] == "sideways" and shown(result)[CONF_LIVE_VIEW] is True

    values[CONF_EXPERIMENT] = "voice_first,video_delay_ms=300"
    result = await hass.config_entries.options.async_configure(form["flow_id"], grouped(values))
    await hass.async_block_till_done()

    assert result["type"].value == "create_entry"
    assert not any(key.startswith("group_") for key in result["data"]) and result["data"][CONF_LIVE_VIEW] is True
    assert result["data"][CONF_RTSP_PORT] == 18996 and isinstance(result["data"][CONF_RTSP_PORT], int)
    assert on.runtime_data.experiment == {"order": "voice_first", "video_delay_ms": 300}


# ------------------------------------------------------------------ a tidy device page
DEBUG_ENTITIES = {
    ("switch", "protocol_trace"),
    ("switch", "debug_capture_switch"),
    ("sensor", "debug_capture"),
    ("button", "debug_bundle"),
    ("select", "log_level"),
}


@pytest.mark.new_install
async def test_a_new_installation_has_the_debug_entities_disabled(hass, panel):  # noqa: F811
    entry = await _setup(hass, panel)
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)

    disabled = {(item.domain, item.unique_id.removeprefix(f"{UNIQUE_ID}_")) for item in entities if item.disabled_by}

    assert disabled == DEBUG_ENTITIES and len(entities) > 25
    by_key = {(item.domain, item.unique_id.removeprefix(f"{UNIQUE_ID}_")): item for item in entities}
    assert by_key[("switch", "responder_mode")].entity_category is EntityCategory.CONFIG
    assert by_key[("switch", "live_view")].entity_category is None and by_key[("sensor", "call_state")].entity_category is None
    assert all(by_key[key].entity_category is not None for key in DEBUG_ENTITIES)
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.new_install
async def test_an_upgrade_leaves_the_entities_that_are_there_enabled(hass, panel):  # noqa: F811
    registry = er.async_get(hass)
    for domain, key in DEBUG_ENTITIES:
        registry.async_get_or_create(domain, DOMAIN, f"{UNIQUE_ID}_{key}")

    entry = await _setup(hass, panel)

    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert not [item.entity_id for item in entities if item.disabled_by]
    assert hass.states.get(registry.async_get_entity_id("switch", DOMAIN, f"{UNIQUE_ID}_debug_capture_switch")) is not None
    await hass.config_entries.async_unload(entry.entry_id)


# ------------------------------------------------------------------ the dashboard
def _dashboard(name: str) -> tuple[dict, set[str]]:
    import yaml

    text = (BASE.parent.parent / "docs" / name).read_text(encoding="utf-8")
    return yaml.safe_load(text), set(re.findall(r"\b[a-z_]+\.(?:wohnzimmer_)?comelit_intercom_\w+", text))


async def test_the_dashboard_names_entities_that_exist(hass, on, panel):  # noqa: F811
    generic, ids = await hass.async_add_executor_job(_dashboard, "intercom-view-generic.yaml")
    ours, german = await hass.async_add_executor_job(_dashboard, "intercom-view.yaml")

    registry = er.async_get(hass)
    assert len(ids) > 25 and not [entity_id for entity_id in ids if registry.async_get(entity_id) is None]
    assert [view["title"] for view in generic["views"]] == ["Türklingel", "Technik"]
    assert all(view["type"] == "sections" for view in generic["views"])
    # The variant for HA1 is the same dashboard with its own entity ids, the ones named for it among them.
    assert len(german) == len(ids) and all(entity_id.split(".")[1].startswith("wohnzimmer_") for entity_id in german)
    assert {
        "switch.wohnzimmer_comelit_intercom_kamera_live",
        "number.wohnzimmer_comelit_intercom_kamera_live_dauer",
        "sensor.wohnzimmer_comelit_intercom_ruf",
        "button.wohnzimmer_comelit_intercom_entrance_lock",
        "number.wohnzimmer_comelit_intercom_tur_offen_halten",
        "button.wohnzimmer_comelit_intercom_tur_offen_halten_beenden",
        "sensor.wohnzimmer_comelit_intercom_letzte_turoffnung",
        "sensor.wohnzimmer_comelit_intercom_live_transkript",
        "sensor.wohnzimmer_comelit_intercom_letztes_transkript",
        "sensor.wohnzimmer_comelit_intercom_live_ansicht_wieder_moglich",
        "switch.wohnzimmer_comelit_intercom_debug_aufzeichnung",
    } <= german
    text = json.dumps(ours)
    assert "input_text.gegensprechanlage_durchsage" in text and "script.gegensprechanlage_durchsage_senden" in text
    lock = next(row for row in _rows(ours) if isinstance(row, dict) and row.get("entity") == "lock.wohnzimmer_wohnungstur")
    assert lock["type"] == "simple-entity"  # shown, never operated
    door = next(card for card in _cards(ours) if card.get("name") == "Tür öffnen")
    assert door["tap_action"]["confirmation"]["text"]


def _cards(dashboard: dict) -> list[dict]:
    return [card for view in dashboard["views"] for section in view["sections"] for card in section["cards"]]


def _rows(dashboard: dict) -> list:
    return [row for card in _cards(dashboard) for row in card.get("entities", [])]


async def test_the_last_live_view_is_a_sensor_for_the_dashboard(hass, on, panel, tmp_path):  # noqa: F811
    hub = on.runtime_data
    hub.experiment_folder = tmp_path
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{UNIQUE_ID}_last_live_view")
    assert hass.states.get(entity_id).state == "unknown"
    assert hass.states.get(entity_id).attributes["last_experiment"] is None

    async with _media(panel):
        result = await _run(hass, ["baseline"])

    state = hass.states.get(entity_id)
    assert state.state != "unknown" and state.attributes["first_audio_ms"] == result["calls"][0]["first_audio_ms"]
    assert state.attributes["audio_start"]["first_frame_dbfs"] > -1 and "frames" not in state.attributes["audio_start"]
    assert "debug" not in state.attributes and state.attributes["variant"] == "baseline"
    assert state.attributes["last_experiment"]["run_id"] == result["run_id"]
    assert state.attributes["last_experiment"]["summary"]["variants"]["baseline"]["calls"] == 1
    assert state.attributes["experiment_running"] is None and "live_view_first_audio" in state.attributes["latency"]

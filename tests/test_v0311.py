"""0.3.11: the whole ring as a clip, an answered ring recorded with its sound, a transcript file per call, retention, auto-answer."""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fake_panel import ENTRANCE, until
from test_ring_preview import _events, _fake_ffmpeg, _setup, _Viewer, panel  # noqa: F401

from custom_components.comelit_vip.const import (
    CONF_AUTO_ANSWER_SECONDS,
    CONF_CALL_TRANSCRIPTS,
    CONF_MEDIA_DAYS,
    CONF_PREVIEW_CLIP_SECONDS,
    CONF_RECORD_ANSWERED,
    MAX_PREVIEW_CLIP_SECONDS,
    RING_FILES_KEPT,
)
from custom_components.comelit_vip.hub import _prepare_folder, _sweep


@pytest.fixture
async def setup(hass, panel, tmp_path, monkeypatch):  # noqa: F811
    entries = []

    async def _make(**options):
        entry = await _setup(hass, panel, tmp_path, monkeypatch, **options)
        entries.append(entry)
        return entry

    yield _make
    for entry in entries:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_defaults_on_a_hub(hass, setup):
    hub = (await setup()).runtime_data
    assert (hub.record_answered, hub.call_transcripts, hub.media_days, hub.auto_answer_seconds) == (False, False, 0, 0)


async def test_the_clip_can_cover_the_whole_ring(hass, setup, panel):  # noqa: F811
    entry = await setup(**{CONF_PREVIEW_CLIP_SECONDS: 90})
    hub = entry.runtime_data
    ffmpeg = _fake_ffmpeg(hub, panel)
    await panel.ring()
    await until(lambda: ffmpeg and ENTRANCE in hub.snapshots, passes=800)

    args = ffmpeg[0]
    assert MAX_PREVIEW_CLIP_SECONDS == 90
    assert args[args.index("-t") + 1] == "90.0"
    assert hub.ring_files["ring_id"] == hub.ring_id
    assert (
        hub.ring_files["video"].endswith(".mp4")
        and Path(hub.ring_files["snapshot"]).stem == Path(hub.ring_files["video"]).stem
    )


async def _answer_and_record(hass, hub, panel):  # noqa: F811
    hold = asyncio.Event()
    ffmpeg = _fake_ffmpeg(hub, panel, hold=hold)
    hub.relay._clients.add(_Viewer())
    events = _events(hass)
    await panel.ring()
    await until(lambda: ENTRANCE in hub.snapshots)
    await hub.async_answer()
    await until(lambda: panel.voice_on)
    await panel.push_audio()
    return ffmpeg, events, hold


async def test_an_answered_ring_is_recorded_with_its_sound(hass, setup, panel, tmp_path):  # noqa: F811
    entry = await setup(**{CONF_RECORD_ANSWERED: True})
    hub = entry.runtime_data
    ffmpeg, events, hold = await _answer_and_record(hass, hub, panel)
    hold.set()
    await until(lambda: any(event["type"] == "call_recording" for event in events), passes=800)

    record = next(args for args in ffmpeg if "aac" in args)
    assert record[record.index("-map") + 1] == "0"  # picture and sound
    assert record[record.index("-c:v") + 1] == "copy"
    assert "-an" not in record
    video = Path(record[-1])
    assert video.name.startswith("ring-") and video.name.endswith("-call.mp4")
    assert video.parent == tmp_path / "comelit_vip"
    assert Path(hub.ring_files["snapshot"]).stem + "-call" == video.stem
    assert hub.ring_files["recording"] == str(video)
    done = next(event for event in events if event["type"] == "call_recording")
    assert done["ring_id"] == hub.ring_id and done["video_url"].endswith("-call.mp4")
    assert hub.relay.holds == 0
    await hub.async_hang_up()


async def test_no_recording_unless_the_options_ask(hass, setup, panel):  # noqa: F811
    hub = (await setup()).runtime_data
    ffmpeg, _events_seen, hold = await _answer_and_record(hass, hub, panel)
    await asyncio.sleep(0.3)
    hold.set()

    assert not any("aac" in args for args in ffmpeg)
    await hub.async_hang_up()


async def test_a_call_transcript_is_written_next_to_its_ring(hass, setup, panel, tmp_path):  # noqa: F811
    entry = await setup(**{CONF_CALL_TRANSCRIPTS: True})
    hub = entry.runtime_data
    events = _events(hass)
    hub.ring_id = "abcd1234"
    hub.ring_files = {
        "ring_id": "abcd1234",
        "name": "ring-20261204-125553",
        "snapshot": str(tmp_path / "comelit_vip" / "ring-20261204-125553.jpg"),
        "video": str(tmp_path / "comelit_vip" / "ring-20261204-125553.mp4"),
        "recording": str(tmp_path / "comelit_vip" / "ring-20261204-125553-call.mp4"),
    }
    live = hub.transcript
    live.enabled = True
    live.begin("abcd1234", "ring")
    live.add("visitor", "Paket für Sie")
    live.add("resident", "Bitte in den 5. Stock.")
    await live.finish()
    await hass.async_block_till_done(wait_background_tasks=True)

    day = datetime.now(UTC).date().isoformat()
    text = (tmp_path / "comelit_vip" / "transcripts" / day / "ring-20261204-125553.txt").read_text(encoding="utf-8")
    assert "video: " + hub.ring_files["video"] in text
    assert "recording: " + hub.ring_files["recording"] in text
    assert "visitor: Paket für Sie" in text
    record = json.loads((tmp_path / "comelit_vip" / "transcripts" / day / "ring-20261204-125553.json").read_text())
    assert record["call_id"] == record["ring_id"] == "abcd1234" and len(record["turns"]) == 2
    event = next(event for event in events if event["type"] == "call_transcript")
    assert event["ring_id"] == "abcd1234" and event["text_file"].endswith("ring-20261204-125553.txt")
    # The live transcript itself is kept as before.
    assert hub.transcript.history[-1]["call_id"] == "abcd1234"


async def test_no_call_transcript_file_unless_the_options_ask(hass, setup, tmp_path):
    hub = (await setup()).runtime_data
    live = hub.transcript
    live.enabled = True
    live.begin("abcd1234", "ring")
    live.add("visitor", "Hallo")
    await live.finish()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert not (tmp_path / "comelit_vip" / "transcripts").exists()
    assert hub.transcript.history[-1]["turns"][0]["text"] == "Hallo"


async def test_a_live_view_transcript_gets_a_name_of_its_own(hass, setup, tmp_path):
    hub = (await setup(**{CONF_CALL_TRANSCRIPTS: True})).runtime_data
    live = hub.transcript
    live.enabled = True
    live.begin("live-20261204-130000", "live_view")
    live.add("visitor", "Hallo")
    await live.finish()
    await hass.async_block_till_done(wait_background_tasks=True)

    files = sorted(path.name for path in (tmp_path / "comelit_vip" / "transcripts").rglob("*.txt"))
    assert len(files) == 1 and files[0].startswith("live_view-")


def _age(path: Path, days: float) -> None:
    then = time.time() - days * 86400
    os.utime(path, (then, then))


def test_retention_deletes_by_age_and_keeps_the_rest(tmp_path):
    old = ["ring-20261101-100000.jpg", "ring-20261101-100000.mp4", "ring-20261101-100000-call.mp4", "ring_x_0001.mp4"]
    for name in [*old, "grab-old.mp4", "ring-20261203-100000.jpg", "notes.txt"]:
        (tmp_path / name).write_bytes(b"x")
    for name in [*old, "grab-old.mp4", "notes.txt"]:
        _age(tmp_path / name, 20)
    transcripts = tmp_path / "transcripts"
    for day in (datetime.now(UTC).date() - timedelta(days=20), datetime.now(UTC).date()):
        (transcripts / day.isoformat()).mkdir(parents=True)
        (transcripts / day.isoformat() / "ring-x.txt").write_text("x")

    assert _sweep(tmp_path, 14, 14) == len(old) + 2  # and the old day of transcripts

    assert sorted(path.name for path in tmp_path.iterdir()) == ["notes.txt", "ring-20261203-100000.jpg", "transcripts"]
    assert [path.name for path in transcripts.iterdir()] == [datetime.now(UTC).date().isoformat()]


def test_no_retention_by_age_keeps_the_count_limit(tmp_path):
    (tmp_path / "ring-20261101-100000.jpg").write_bytes(b"x")
    _age(tmp_path / "ring-20261101-100000.jpg", 400)
    assert _sweep(tmp_path, 0, 30) == 0
    assert (tmp_path / "ring-20261101-100000.jpg").exists()


def test_with_days_set_the_count_limit_is_lifted(tmp_path):
    for number in range(RING_FILES_KEPT + 6):
        (tmp_path / f"ring-20261129-{number:06d}.jpg").write_bytes(b"x")

    _prepare_folder(tmp_path, 14)

    assert len(list(tmp_path.iterdir())) == RING_FILES_KEPT + 6


async def test_the_sweep_runs_at_the_start(hass, panel, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "comelit_vip"
    folder.mkdir()
    (folder / "ring-20261101-100000.jpg").write_bytes(b"x")
    _age(folder / "ring-20261101-100000.jpg", 20)
    entry = await _setup(hass, panel, tmp_path, monkeypatch, **{CONF_MEDIA_DAYS: 14})
    try:
        await until(lambda: not (folder / "ring-20261101-100000.jpg").exists())
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_a_ring_nobody_took_is_answered_after_the_wait(hass, setup, panel):  # noqa: F811
    hub = (await setup(**{CONF_AUTO_ANSWER_SECONDS: 1})).runtime_data
    hub.auto_answer_seconds = 0.2
    _fake_ffmpeg(hub, panel)
    hub.relay._clients.add(_Viewer())
    await panel.ring()

    await until(lambda: panel.answered, passes=800)
    assert hub._ring().answered
    await hub.async_hang_up()


async def test_a_ring_that_ended_is_not_answered(hass, setup, panel):  # noqa: F811
    hub = (await setup()).runtime_data
    hub.auto_answer_seconds = 0.3
    _fake_ffmpeg(hub, panel)
    connection = await panel.ring()
    await until(lambda: hub._ring() is not None)
    await panel.release(connection, 10)  # taken at the wall monitor
    await until(lambda: hub._ring() is None)
    await asyncio.sleep(0.5)

    assert not panel.answered


@pytest.mark.parametrize("responder", [True, False])
async def test_auto_answer_leaves_the_ring_to_the_responder_or_is_off(hass, setup, panel, responder):  # noqa: F811
    hub = (await setup()).runtime_data
    hub.auto_answer_seconds = 0.2 if responder else 0
    hub.responder_mode = responder
    _fake_ffmpeg(hub, panel)
    await panel.ring()
    await until(lambda: hub._ring() is not None)
    await asyncio.sleep(0.5)

    assert not panel.answered


async def test_a_second_answer_records_nothing_again(hass, setup, panel):  # noqa: F811
    hub = (await setup(**{CONF_RECORD_ANSWERED: True})).runtime_data
    ffmpeg, events, hold = await _answer_and_record(hass, hub, panel)
    await hub.async_answer()  # the dashboard button after a notification, say
    hold.set()
    await until(lambda: any(event["type"] == "call_recording" for event in events), passes=800)
    await asyncio.sleep(0.2)

    assert sum("aac" in args for args in ffmpeg) == 1
    await hub.async_hang_up()


async def test_the_sound_is_opened_once_whoever_asks(hass, setup, panel):  # noqa: F811
    hub = (await setup()).runtime_data
    hold = asyncio.Event()
    _fake_ffmpeg(hub, panel, hold=hold)
    hub.relay._clients.add(_Viewer())
    await panel.ring()
    await until(lambda: ENTRANCE in hub.snapshots)
    call = hub.last_call
    opened = []
    real = call._voice_on

    async def _count(conn, **kwargs):
        opened.append(conn)
        await real(conn, **kwargs)

    call._voice_on = _count
    await hub.session.answer(hub._ring())
    await asyncio.gather(call.open_voice(), call.open_voice())

    assert len(opened) == 1 and call.voice
    hold.set()
    await hub.async_hang_up()


async def test_a_new_ring_during_the_end_of_a_transcript_keeps_its_own(hass, setup, tmp_path):
    hub = (await setup(**{CONF_CALL_TRANSCRIPTS: True})).runtime_data
    live = hub.transcript
    live.enabled = True
    live.begin("first", "ring")
    live.add("visitor", "Hallo")
    stall = asyncio.Event()

    async def _slow() -> None:
        await stall.wait()

    live._task(_slow())
    ending = asyncio.ensure_future(live.finish())
    await asyncio.sleep(0.05)
    live.begin("second", "ring")  # the next ring, while the first one is being finished
    stall.set()
    await ending

    assert live.call_id == "second"
    assert live.history[-1]["call_id"] == "first" and live.history[-1]["turns"][0]["text"] == "Hallo"


def test_giving_back_a_hold_lets_the_call_go_idle():
    from custom_components.comelit_vip.viper.rtsp import RtspRelay

    relay = RtspRelay.__new__(RtspRelay)
    relay.holds = 1
    relay._clients = set()
    relay._idle = asyncio.Event()
    relay.release()
    assert relay.holds == 0 and relay._idle.is_set()

"""0.3.7: the panel's media offer, the capability bit, the talk buffer, and the other switches from the vendor engine."""

from __future__ import annotations

import asyncio
import struct

import pytest
from fake_panel import ENTRANCE, until
from test_live_sound import _switch
from test_live_view import on, panel  # noqa: F401
from test_ring_media import _no_ffmpeg, _ringing, _Viewer
from test_ring_media import entry as ring_entry  # noqa: F401
from test_v036 import _media, _run, _variant, _wire

from custom_components.comelit_vip.assist_satellite import alaw_to_pcm16k
from custom_components.comelit_vip.capture import _OPCODES
from custom_components.comelit_vip.experiment import PRESETS, parse_variant
from custom_components.comelit_vip.speech import Upsampler
from custom_components.comelit_vip.viper.call import EXPERIMENT_DEFAULTS, TALK_FRAME, TALK_SILENCE, TALK_SWITCHES
from custom_components.comelit_vip.viper.ctp import (
    FLAG_DATA,
    MEDIUM_AUDIO,
    OP_MEDIA_OFFER,
    OP_VOICE_STATUS,
    build_media_offer,
    describe_body,
    parse_media_offer,
)
from custom_components.comelit_vip.viper.rtp import build_rtp_packet, parse_rtp_packet

OFFER = bytes.fromhex("0012 1802 c0a80117 3412".replace(" ", ""))  # audio, start, 192.168.1.23, port 0x1234
MIC = b"\x2a" * TALK_FRAME


def _offers(panel) -> list[bytes]:  # noqa: F811
    return [body for body in panel.call_bodies if body[:2] == b"\x00\x12"]


# ------------------------------------------------------------------ the media offer (#27)
def test_a_media_offer_is_read_as_the_engine_reads_it():
    assert parse_media_offer(OFFER) == (MEDIUM_AUDIO, "192.168.1.23", 0x1234)
    assert describe_body(OFFER) == "media offer, start audio, address 192.168.1.23, port 4660 (0x1234)"
    assert describe_body(bytes.fromhex("00129802000000000000")).startswith("media offer, stop ")
    assert parse_media_offer(OFFER[:9]) is None and parse_media_offer(b"\x00\x11" + OFFER[2:]) is None
    ours = build_media_offer(MEDIUM_AUDIO, 0x747A)
    assert ours == bytes.fromhex("0012180200000000") + b"\x7a\x74\x00\x00"
    assert parse_media_offer(ours) == (MEDIUM_AUDIO, "0.0.0.0", 0x747A)
    assert _OPCODES[OP_MEDIA_OFFER] == "media offer" and _OPCODES[0x0035] == "door status"


async def test_an_offer_from_the_panel_is_logged_and_timed_and_not_answered(hass, on, panel, caplog):  # noqa: F811
    hub = on.runtime_data
    caplog.set_level("DEBUG", logger="custom_components.comelit_vip.media")
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    await panel._send_ctp(panel.call_connection, OFFER, FLAG_DATA)
    await panel._send_ctp(panel.call_connection, struct.pack(">H", OP_VOICE_STATUS) + b"\x00" * 12, FLAG_DATA)
    await until(lambda: hub.last_call.media_offers and hub.last_call.panel_voice_at)
    await _switch(hass, "off")

    assert "the panel offers media (0x0012): medium 0x18, address 192.168.1.23, port 4660" in caplog.text
    assert "our capabilities (0x0003): 0003490027000000, bit 1 of the first byte clear" in caplog.text
    live = hub.live_log[-1]
    assert live["media_offer_ms"] is not None and live["panel_voice_status_ms"] >= live["media_offer_ms"]
    assert live["debug"]["media_offers"] == [
        {"at": None, "ms": live["media_offer_ms"], "medium": 0x18, "address": "192.168.1.23", "port": 0x1234}
    ]
    assert _offers(panel) == []  # by default nothing new goes on the wire
    assert live["debug"]["capabilities"] == {
        "sent": "0003490027000000",
        "received": "000350033b000000",
        "sent_bit1": False,
        "received_bit1": False,
    }


async def test_answer_offer_answers_the_first_audio_offer_once(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "answer_offer")
    await _switch(hass, "on")
    await until(lambda: panel.voice_on)
    assert _offers(panel) == []  # not unasked
    await panel._send_ctp(panel.call_connection, bytes.fromhex("00121402000000000000"), FLAG_DATA)  # video: not answered
    await panel._send_ctp(panel.call_connection, OFFER, FLAG_DATA)
    await panel._send_ctp(panel.call_connection, OFFER, FLAG_DATA)
    await until(lambda: _offers(panel))
    await until(lambda: len(hub.last_call.media_offers) == 3)
    await asyncio.sleep(0.05)

    assert _offers(panel) == [build_media_offer(MEDIUM_AUDIO, panel.audio_handle)]
    await _switch(hass, "off")
    assert hub.live_log[-1]["debug"]["experiment"] == {"answer_offer": True}


async def test_send_offer_sends_ours_after_the_voice_status(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "send_offer")
    await _switch(hass, "on")
    await until(lambda: panel.media_requests >= 3)

    assert _wire(panel)[5:] == ["audio", "voice 1", "audio", "opcode 18", "video"]
    assert _offers(panel) == [build_media_offer(MEDIUM_AUDIO, panel.audio_handle)]
    await _switch(hass, "off")


# ------------------------------------------------------------------ capabilities and the video request (#28, #32)
async def test_capab_bit1_and_payload_1300_are_on_the_wire(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    panel.kit_sequence = True
    _variant(hub, "capab_bit1,payload_1300")
    await _switch(hass, "on")
    await until(lambda: panel.media_requests >= 3)
    await _switch(hass, "off")

    assert "capabilities 00034b0027000000" in _wire(panel)
    video = next(body for body in panel.call_bodies if body[:3] == b"\x00\x11\x14")
    assert struct.unpack_from("<H", video, 10)[0] == 1300
    capabilities = hub.live_log[-1]["debug"]["capabilities"]
    assert capabilities["sent_bit1"] is True and capabilities["received"] == "000350033b000000"
    assert capabilities["received_bit1"] is False


async def test_without_a_switch_the_payload_limit_is_as_before(hass, on, panel):  # noqa: F811
    await _switch(hass, "on")
    await until(lambda: panel.media_requests >= 3)
    await _switch(hass, "off")
    video = next(body for body in panel.call_bodies if body[:3] == b"\x00\x11\x14")
    assert struct.unpack_from("<H", video, 10)[0] == 0xFFFF


def test_the_new_switches_are_checked():
    assert EXPERIMENT_DEFAULTS["talk_buffer_ms"] == 800 and EXPERIMENT_DEFAULTS["max_payload"] == 0xFFFF
    assert not EXPERIMENT_DEFAULTS["answer_offer"] and not EXPERIMENT_DEFAULTS["send_offer"]
    for name in ("capab_bit1", "answer_offer", "send_offer", "payload_1300", "talk_200", "talk_200_prebuffer"):
        assert parse_variant(name)["label"] == name and PRESETS[name]
    assert parse_variant("fps=1")["fps"] == 1
    assert parse_variant("talk_200_prebuffer", option=True) == {"talk_buffer_ms": 200, "talk_prebuffer_ms": 40}
    assert parse_variant("stt_resample=filtered,tts_8k=on", option=True) == {"stt_resample": "filtered", "tts_8k": True}
    for bad in ("talk_buffer_ms=50", "talk_prebuffer_ms=500", "max_payload=100", "stt_resample=best", "answer_offer=2"):
        with pytest.raises(ValueError):
            parse_variant(bad, option=True)
    with pytest.raises(ValueError, match="the options set them"):
        parse_variant("tts_8k=on")


async def test_a_run_takes_the_new_presets(hass, on, panel, tmp_path):  # noqa: F811
    on.runtime_data.experiment_folder = tmp_path
    async with _media(panel):
        result = await _run(hass, ["capab_bit1", "send_offer", "answer_offer"])
    assert result["stopped"] is None and len(result["calls"]) == 3
    assert [call["debug"]["capabilities"]["sent_bit1"] for call in result["calls"]] == [True, False, False]
    assert len(_offers(panel)) == 1  # send_offer sent one; answer_offer had nothing to answer
    assert result["calls"][0]["media_offer_ms"] is None


# ------------------------------------------------------------------ the talk buffer (#33)
async def test_the_talk_buffer_is_800_ms_and_its_delay_is_measured(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    call = hub.last_call
    call.talk(MIC * 60)  # 1200 ms in one burst

    assert len(call._talk_buffer) == 800 * 8 and call.talk_dropped == 400 * 8
    await until(lambda: call._talk_depth[0] >= 3)
    report = call.talk_report()
    assert report["buffer_ms"] == 800 and report["dropped_ms"] == 400 and report["waiting_ms_max"] == 800
    assert report["waiting_ms_mean"] > 700 and report["underruns"] == 0
    await _switch(hass, "off")
    assert hub.live_log[-1]["debug"]["talk"]["dropped_ms"] == 400
    last = hub.last_live_report()
    assert last["talk"]["dropped_ms"] == 400 and last["capabilities"]["sent"] and last["media_offers"] == []


async def test_talk_200_keeps_200_ms_and_drops_the_rest(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "talk_200")
    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)
    call = hub.last_call
    call.talk(MIC * 60)

    assert len(call._talk_buffer) == 200 * 8 and call.talk_dropped == 1000 * 8
    await until(lambda: call._talk_depth[0] >= 10)
    assert call.talk_report()["waiting_ms_max"] == 200
    await _switch(hass, "off")


async def test_the_prebuffer_gathers_after_the_sound_ran_out(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    _variant(hub, "talk_buffer_ms=200,talk_prebuffer_ms=60")
    await _switch(hass, "on")
    await until(lambda: panel.talk_frames)  # silence went out: the microphone's sound has to gather first
    call = hub.last_call

    call.talk(MIC * 2)  # 40 ms: below the prebuffer, nothing of it goes out
    await asyncio.sleep(0.1)
    assert call._talk_depth[0] == 0 and len(call._talk_buffer) == 2 * TALK_FRAME
    call.talk(MIC)  # 60 ms: now it starts, and runs to its end
    await until(lambda: call._talk_depth[0] == 3)
    await until(lambda: call.talk_underruns == 1)
    await until(lambda: parse_rtp_packet(panel.talk_frames[-1]).payload == TALK_SILENCE)
    sent = [parse_rtp_packet(frame).payload for frame in panel.talk_frames]
    assert sent.count(MIC) == 3 and sent[-1] == TALK_SILENCE
    assert call.talk_report()["prebuffer_ms"] == 60 and call.talk_report()["waiting_ms_max"] == 60
    await _switch(hass, "off")


async def test_on_a_ring_only_the_talk_switches_hold(hass, ring_entry, panel):  # noqa: F811
    hub = ring_entry.runtime_data
    hub._run_ffmpeg = _no_ffmpeg
    hub.relay._clients.add(_Viewer())
    hub.experiment = parse_variant("talk_200,send_offer,capab_bit1", option=True)
    await _ringing(hub.session, panel)

    await hub.relay._ensure_call(ENTRANCE)

    call = hub.last_call
    assert call.inbound is not None and call.x["talk_buffer_ms"] == 200
    assert {key: call.x[key] for key in EXPERIMENT_DEFAULTS if key not in TALK_SWITCHES} == {
        key: value for key, value in EXPERIMENT_DEFAULTS.items() if key not in TALK_SWITCHES
    }
    await call.close()


# ------------------------------------------------------------------ a viewer that is too slow (#32)
async def test_a_full_queue_is_emptied_not_holed(hass, on, panel, monkeypatch):  # noqa: F811
    monkeypatch.setattr("custom_components.comelit_vip.viper.call.VIDEO_QUEUE_SIZE", 4)
    hub = on.runtime_data
    hub.live_view_sound = False
    await _switch(hass, "on")
    await until(lambda: panel.media_requests >= 2)
    call = hub.last_call
    # In one go, so that the relay does not read in between: four packets wait, and a fifth comes.
    for number in range(1, 6):
        packet = build_rtp_packet(payload_type=99, sequence=number, timestamp=number * 3000, ssrc=1, payload=b"\x65key")
        if number == 5:
            assert call._video_q.full() and call.queue_drops == 0 and call.gate.resyncs == 0
        call._on_media(call.video_handle, packet)

    assert call._video_q.empty() and call.queue_drops == 4 and call.gate.resyncs == 1
    assert call.video_requests == 1
    await until(lambda: call.video_requests == 2)  # the key frame is asked for
    await _switch(hass, "off")


# ------------------------------------------------------------------ speech-to-text and speech (#33)
def test_the_filtered_upsampler_keeps_its_state_and_the_default_repeats():
    alaw = bytes(range(256)) * 5
    up = Upsampler(alaw_to_pcm16k)
    assert up(alaw, filtered=False) == alaw_to_pcm16k(alaw)  # 0.3.6, bit for bit
    whole = Upsampler(alaw_to_pcm16k)(alaw, filtered=True)
    pieces = Upsampler(alaw_to_pcm16k)
    joined = b"".join(pieces(alaw[start : start + 160], filtered=True) for start in range(0, len(alaw), 160))
    assert len(alaw) * 4 - 2 <= len(whole) <= len(alaw) * 4 and joined == whole  # no step where two frames meet
    assert whole != alaw_to_pcm16k(alaw)


async def test_the_options_choose_the_upsampler_and_the_rate_of_speech(hass, on, panel):  # noqa: F811
    hub = on.runtime_data
    satellite = hub.satellite
    assert satellite.tts_options["preferred_sample_rate"] == 16000
    satellite._on_audio(b"\x2a\xd5" * 80)
    plain = satellite._audio.get_nowait()
    assert plain == alaw_to_pcm16k(b"\x2a\xd5" * 80)

    hub.experiment = parse_variant("stt_resample=filtered,tts_8k=on", option=True)
    assert satellite.tts_options["preferred_sample_rate"] == 8000
    satellite._on_audio(b"\x2a\xd5" * 80)
    filtered = satellite._audio.get_nowait()
    assert len(plain) - 2 <= len(filtered) <= len(plain) and filtered != plain
    hub.transcript.enabled = True
    hub.transcript.begin("t", "live_view")
    hub.transcript.feed(b"\x2a\xd5" * 80)  # the transcript takes the same path
    assert hub.transcript._upsample._state is not None
